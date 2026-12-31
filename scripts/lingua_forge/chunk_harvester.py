# -*- coding: utf-8 -*-
"""Stage-1 deterministic corpus harvester, segmenter, and chunk packager."""
from __future__ import annotations

import csv
import html.parser
import io
import json
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from pathlib import Path
from typing import Any

from .schema_types import (
    ACRONYM_DEF_RE,
    CITATION_RE,
    DISPLAY_MATH_RE,
    EN_POLARITY_RE,
    EN_STRONG_NEGATION_RE,
    EQ_LABEL_RE,
    HARD_SRC_CHUNK_CAP,
    INLINE_MATH_RE,
    MAX_MANIFEST_BYTES,
    MAX_SRC_CHUNK_BYTES,
    NUMBER_TOKEN_RE,
    SI_UNIT_RE,
    SOURCE_BOUNDARY_RE,
    WORK_CHUNK_PATTERN,
    WORK_ENRICHMENT_NAME,
    WORK_MANIFEST_NAME,
    WORK_META_NAME,
    ZH_POLARITY_RE,
    ZH_STRONG_NEGATION_RE,
    ContractFieldSpec,
    SegmentRecord,
    detect_script_profile,
)

SKIP_TOP_FILES = {"case.json", "task.md"}
SUPPORTED_TEXT_EXTS = {".md", ".txt", ".rst", ".tex", ".latex"}
SUPPORTED_DOC_EXTS = SUPPORTED_TEXT_EXTS | {".pdf", ".html", ".htm", ".xml", ".docx", ".csv", ".tsv", ".json"}
CAPTION_RE = re.compile(
    r"^(?:Fig(?:ure|\.)?|Table|Tab\.?|Scheme|Box|Supplementary\s+(?:Fig(?:ure|\.)?|Table)|"
    r"\u56fe|\u8868|\u9644\u56fe|\u9644\u8868)\s*S?\d+[A-Za-z]?(?:[\s.:：\-\u2014])",
    re.IGNORECASE,
)
NUMBERED_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+){0,3}\.?\s+[A-Z\u4e00-\u9fff][^\n]{1,110}|"
    r"(?:Abstract|Introduction|Background|Methods?|Materials?\s+and\s+Methods?|Results?|"
    r"Discussion|Conclusions?|Acknowledgments?|Acknowledgements?|References?|Appendix|Supplementary|"
    r"\u6458\u8981|\u5f15\u8a00|\u65b9\u6cd5|\u6750\u6599\u4e0e\u65b9\u6cd5|\u7ed3\u679c|\u8ba8\u8bba|\u7ed3\u8bba|\u81f4\u8c22|\u53c2\u8003\u6587\u732e)\s*)$",
    re.IGNORECASE,
)
FOOTNOTE_RE = re.compile(r"^(?:\[\^\w+\]:|\*+\s+|\u2020\s+|Footnote\s+\d+[:.]|\u6ce8\s*\d*[:：])", re.IGNORECASE)
REF_ITEM_RE = re.compile(r"^(?:\[\d+\]\s+|\d+\.\s+[A-Z][a-z]+,\s+[A-Z])")
STOP_PHRASES = {
    "in this study", "in addition", "on the other hand", "for example", "as shown",
    "these results", "our results", "the present study", "in contrast", "in particular",
    "at the same time", "as a result", "moreover", "furthermore", "however",
    "supplementary information", "supporting information", "et al",
}


class _HTMLBlockExtractor(html.parser.HTMLParser):
    BLOCK_TAGS = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "figcaption", "blockquote", "pre"}
    SKIP_TAGS = {"script", "style", "noscript"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._buf: list[str] = []
        self.blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if t in self.BLOCK_TAGS:
            self._flush()
            if t.startswith("h") and len(t) == 2 and t[1].isdigit():
                self._buf.append("#" * int(t[1]) + " ")
        elif t in {"td", "th"}:
            self._buf.append(" | ")
        elif t == "br":
            self._buf.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if t in self.BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        self._buf.append(data)

    def _flush(self) -> None:
        joined = re.sub(r"[ \t]+", " ", "".join(self._buf)).strip()
        if joined:
            self.blocks.append(joined)
        self._buf.clear()


def read_text_safely(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_output_contract(case_obj: dict[str, Any]) -> list[ContractFieldSpec]:
    """Normalize diverse output_contract structures into ContractFieldSpec entries."""
    specs: list[ContractFieldSpec] = []
    seen: set[str] = set()

    def _add(name: str, declared_type: str = "string", expected_path: str = "", desc: str = "", required: bool = True) -> None:
        key = str(name or "").strip()
        if not key or key in seen:
            return
        seen.add(key)
        specs.append(ContractFieldSpec(
            name=key,
            declared_type=str(declared_type or "string").strip().lower(),
            expected_path=str(expected_path or "").strip(),
            description=str(desc or "").strip(),
            required=bool(required),
        ))

    pure_path_re = re.compile(
        r"^(?:/app/output/)?[A-Za-z0-9_./-]+\.(?:md|csv|json|txt|yaml|yml|bib|tsv)$",
        re.IGNORECASE,
    )

    def _extract_dict_path(obj: dict[str, Any], dt_str: str) -> str:
        raw_ep = obj.get("path") or obj.get("file") or obj.get("output_path") or (obj.get("value") if dt_str == "path" else "") or ""
        return str(raw_ep).strip()

    oc = case_obj.get("output_contract")
    if isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                _add(item)
            elif isinstance(item, dict):
                nm = item.get("name") or item.get("field") or item.get("key") or ""
                dt = str(item.get("type") or "string").strip().lower()
                ep = _extract_dict_path(item, dt)
                _add(str(nm), dt, ep, str(item.get("description") or ""), bool(item.get("required", True)))
    elif isinstance(oc, dict):
        if isinstance(oc.get("properties"), dict):
            req_set = set(oc.get("required") or []) if isinstance(oc.get("required"), list) else set()
            for k, v in oc["properties"].items():
                if isinstance(v, dict):
                    dt = str(v.get("type") or "string").strip().lower()
                    ep = _extract_dict_path(v, dt)
                    _add(k, dt, ep, str(v.get("description") or ""), (k in req_set or not req_set))
                else:
                    _add(k, str(v))
        elif isinstance(oc.get("fields"), list):
            for item in oc["fields"]:
                if isinstance(item, str):
                    _add(item)
                elif isinstance(item, dict):
                    dt = str(item.get("type") or "string").strip().lower()
                    ep = _extract_dict_path(item, dt)
                    _add(
                        str(item.get("name") or item.get("key") or ""),
                        dt,
                        ep,
                        str(item.get("description") or ""),
                        bool(item.get("required", True)),
                    )
        else:
            nested_meta = {"required_fields", "artifacts", "files", "result_json", "schema", "description", "version"}
            for k, v in oc.items():
                if k == "required_fields" and isinstance(v, list):
                    for rf in v:
                        if isinstance(rf, str):
                            _add(rf)
                    continue
                if k == "result_json" and isinstance(v, dict):
                    rfs = v.get("required_fields") or v.get("fields") or []
                    if isinstance(rfs, list):
                        for rf in rfs:
                            if isinstance(rf, str):
                                _add(rf)
                    continue
                if k in {"artifacts", "files"} and isinstance(v, list):
                    for art in v:
                        if isinstance(art, str):
                            _add(Path(art).stem.replace("-", "_"), "path", art)
                        elif isinstance(art, dict):
                            ep = str(art.get("path") or art.get("file") or art.get("value") or art.get("name") or "")
                            nm = str(art.get("key") or art.get("field") or (Path(ep).stem.replace("-", "_") if ep else ""))
                            if nm:
                                _add(nm, "path", ep, str(art.get("description") or ""))
                    continue
                if k in nested_meta and isinstance(v, (str, int, float)):
                    continue
                if isinstance(v, str):
                    s_val = v.strip()
                    low = s_val.lower()
                    if pure_path_re.fullmatch(s_val):
                        _add(k, "path", s_val)
                    elif low in {"string", "array", "list", "object", "dict", "number", "integer", "boolean", "path"}:
                        _add(k, low, "", "")
                    else:
                        # Prose contract description: defer to semantic key dispatch in Turn 4
                        _add(k, "semantic", "", s_val)
                elif isinstance(v, dict):
                    dt = str(v.get("type") or "object").strip().lower()
                    ep = _extract_dict_path(v, dt)
                    if ep and dt == "object":
                        dt = "path"
                    _add(k, dt, ep, str(v.get("description") or ""), bool(v.get("required", True)))
                elif isinstance(v, list):
                    _add(k, "array")
                elif isinstance(v, bool):
                    _add(k, "boolean")
                elif isinstance(v, (int, float)):
                    _add(k, "number")
                else:
                    _add(k, "string")

    return specs


def _extract_pdf_stdlib_fallback(pdf_path: Path) -> list[tuple[int, str, list[str]]]:
    """Minimal stdlib PDF text-stream reader used only if all PDF backends are unavailable."""
    raw = pdf_path.read_bytes()
    chunks: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        body = m.group(1)
        data = body
        try:
            data = zlib.decompress(body)
        except Exception:
            pass
        text_ops = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|TJ|')", data)
        if text_ops:
            line_parts = []
            for tok in text_ops:
                s = tok.decode("latin-1", errors="ignore")
                s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
                line_parts.append(s)
            joined = " ".join(line_parts).strip()
            if joined:
                chunks.append(joined)
    if chunks:
        return [(1, "\n\n".join(chunks), ["pdf_stdlib_stream_fallback"])]
    return [(1, "", ["scanned_page_no_text"])]


def _try_ocr_pdf_page(pdf_path: Path, page_num: int) -> str:
    """Optional guarded CLI OCR fallback when a PDF page has no embedded text layer."""
    pdftoppm = shutil.which("pdftoppm")
    tesseract = shutil.which("tesseract")
    if not pdftoppm or not tesseract:
        return ""
    try:
        with tempfile.TemporaryDirectory(prefix="bt4_ocr_") as td:
            img_prefix = Path(td) / "pg"
            subprocess.run(
                [pdftoppm, "-png", "-r", "220", "-f", str(page_num), "-l", str(page_num), str(pdf_path), str(img_prefix)],
                capture_output=True,
                timeout=30,
                check=False,
            )
            pngs = sorted(Path(td).glob("pg*.png"))
            if not pngs:
                return ""
            cp = subprocess.run(
                [tesseract, str(pngs[0]), "stdout", "--psm", "6"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                check=False,
            )
            return (cp.stdout or "").strip()
    except Exception:
        return ""


def extract_pdf_pages(pdf_path: Path) -> list[tuple[int, str, list[str]]]:
    """Extract per-page text from PDF using guarded optional libraries and CLI fallbacks."""
    pages: list[tuple[int, str, list[str]]] = []

    # Backend 1: pypdf
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(pdf_path))
        for idx, pg in enumerate(reader.pages, start=1):
            txt = (pg.extract_text() or "").strip()
            pages.append((idx, txt, []))
    except ImportError:
        pass
    except Exception:
        pages = []

    # Backend 2: pdfplumber (if pypdf unavailable or yielded very sparse text)
    if not pages or sum(len(t) for _, t, _ in pages) < 40:
        try:
            import pdfplumber  # type: ignore

            alt_pages: list[tuple[int, str, list[str]]] = []
            with pdfplumber.open(str(pdf_path)) as doc:
                for idx, pg in enumerate(doc.pages, start=1):
                    txt = (pg.extract_text() or "").strip()
                    alt_pages.append((idx, txt, []))
            if sum(len(t) for _, t, _ in alt_pages) > sum(len(t) for _, t, _ in pages):
                pages = alt_pages
        except ImportError:
            pass
        except Exception:
            pass

    # Backend 3: poppler pdftotext CLI
    if not pages or sum(len(t) for _, t, _ in pages) < 40:
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            try:
                cp = subprocess.run(
                    [pdftotext, "-layout", str(pdf_path), "-"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                    check=False,
                )
                raw_out = cp.stdout or ""
                if raw_out.strip():
                    split_pgs = raw_out.split("\x0c")
                    alt_pages = [(i + 1, p.strip(), []) for i, p in enumerate(split_pgs) if p.strip() or i == 0]
                    if sum(len(t) for _, t, _ in alt_pages) > sum(len(t) for _, t, _ in pages):
                        pages = alt_pages
            except Exception:
                pass

    # Backend 4: PyMuPDF (fitz) guarded
    if not pages or sum(len(t) for _, t, _ in pages) < 40:
        try:
            import fitz  # type: ignore

            alt_pages = []
            with fitz.open(str(pdf_path)) as doc:
                for idx, pg in enumerate(doc, start=1):
                    txt = (pg.get_text("text") or "").strip()
                    alt_pages.append((idx, txt, []))
            if sum(len(t) for _, t, _ in alt_pages) > sum(len(t) for _, t, _ in pages):
                pages = alt_pages
        except ImportError:
            pass
        except Exception:
            pass

    if not pages:
        pages = _extract_pdf_stdlib_fallback(pdf_path)

    # Check scanned / missing-text-layer pages and attempt optional OCR recovery
    enriched: list[tuple[int, str, list[str]]] = []
    for pg_no, txt, flags in pages:
        pg_flags = list(flags)
        printable = re.sub(r"\s+", "", txt)
        if len(printable) < 25:
            ocr_txt = _try_ocr_pdf_page(pdf_path, pg_no)
            if len(re.sub(r"\s+", "", ocr_txt)) >= 25:
                txt = ocr_txt
                pg_flags.append("ocr_recovered")
            else:
                pg_flags.append("scanned_page_no_text")
        if txt.count("\ufffd") >= 3:
            pg_flags.append("garbled_glyphs")
        enriched.append((pg_no, txt, pg_flags))
    return enriched


def extract_docx_text(docx_path: Path) -> str:
    """Pure-stdlib DOCX text and table extractor via word/document.xml."""
    blocks: list[str] = []
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        body = root.find(f"{w_ns}body")
        if body is None:
            return ""
        for child in body:
            tag = child.tag.split("}")[-1]
            if tag == "p":
                txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                if txt:
                    blocks.append(txt)
            elif tag == "tbl":
                rows_md: list[str] = []
                for r_idx, tr in enumerate(child.findall(f"{w_ns}tr")):
                    cells = []
                    for tc in tr.findall(f"{w_ns}tc"):
                        ct = " ".join("".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip() for p in tc.findall(f"{w_ns}p")).strip()
                        cells.append(ct.replace("|", "/"))
                    if cells:
                        rows_md.append("| " + " | ".join(cells) + " |")
                        if r_idx == 0:
                            rows_md.append("| " + " | ".join(["---"] * len(cells)) + " |")
                if rows_md:
                    blocks.append("\n".join(rows_md))
    except Exception:
        return ""
    return "\n\n".join(blocks)


def extract_xml_text(xml_path: Path) -> str:
    """Extract paragraph/title/section blocks from XML (e.g., JATS/PubMed)."""
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except Exception:
        return read_text_safely(xml_path)
    blocks: list[str] = []
    interesting = {"article-title", "title", "p", "caption", "label", "fn", "mixed-citation"}
    for elem in root.iter():
        local = elem.tag.split("}")[-1].lower()
        if local in interesting:
            txt = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
            if txt and len(txt) >= 2:
                if local in {"article-title", "title"}:
                    blocks.append(f"## {txt}")
                else:
                    blocks.append(txt)
    if blocks:
        return "\n\n".join(blocks)
    return re.sub(r"\s+", " ", "".join(root.itertext())).strip()


def _csv_looks_like_glossary(headers: list[str]) -> bool:
    norm = {h.strip().lower() for h in headers if h}
    src_hits = norm & {"source", "source_term", "en", "english", "term", "original", "原文", "英文", "术语"}
    tgt_hits = norm & {"target", "target_term", "zh", "chinese", "translation", "译名", "中文", "译文"}
    return bool(src_hits and tgt_hits)


def _extract_csv_as_markdown_or_glossary(path: Path) -> tuple[str, list[dict[str, str]]]:
    raw = read_text_safely(path)
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.reader(io.StringIO(raw), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return "", []
    headers = [c.strip() for c in rows[0]]
    if _csv_looks_like_glossary(headers):
        seed: list[dict[str, str]] = []
        hlow = [h.lower() for h in headers]
        s_idx = next((i for i, h in enumerate(hlow) if h in {"source", "source_term", "en", "english", "term", "original", "原文", "英文", "术语"}), 0)
        t_idx = next((i for i, h in enumerate(hlow) if h in {"target", "target_term", "zh", "chinese", "translation", "译名", "中文", "译文"}), min(1, len(headers) - 1))
        d_idx = next((i for i, h in enumerate(hlow) if h in {"domain", "note", "rationale", "说明", "领域"}), -1)
        for row in rows[1:]:
            if s_idx < len(row) and t_idx < len(row):
                st, tt = row[s_idx].strip(), row[t_idx].strip()
                if st and tt:
                    seed.append({
                        "source_term": st,
                        "target_term": tt,
                        "domain_rationale": row[d_idx].strip() if 0 <= d_idx < len(row) else "Provided seed glossary",
                    })
        return "", seed
    md_lines = ["| " + " | ".join(c.replace("|", "/") for c in headers) + " |"]
    md_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for row in rows[1:]:
        padded = (row + [""] * len(headers))[: len(headers)]
        md_lines.append("| " + " | ".join(c.strip().replace("|", "/") for c in padded) + " |")
    return "\n".join(md_lines), []


def normalize_page_text(raw_text: str) -> str:
    """Repair soft PDF line-wrap hyphens while preserving tables, headings, and formulas."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    # Rejoin end-of-line soft hyphenation across prose wraps
    text = re.sub(r"([A-Za-z]{2,})-\n([a-z]{2,})", r"\1\2", text)
    return text.strip()


def _classify_block(text: str, current_section: str) -> tuple[str, str]:
    stripped = text.strip()
    if stripped.startswith("#"):
        heading = stripped.lstrip("#").strip()
        return "heading", heading
    if CAPTION_RE.match(stripped):
        return "caption", current_section
    if FOOTNOTE_RE.match(stripped):
        return "footnote", current_section
    lines = stripped.splitlines()
    if len(lines) >= 2 and all(ln.strip().startswith("|") and ln.strip().endswith("|") for ln in lines[:2]):
        return "table", current_section
    if stripped.startswith(("$$", "\\[", "\\begin{equation")):
        return "equation", current_section
    if len(stripped) <= 115 and "\n" not in stripped and NUMBERED_HEADING_RE.match(stripped):
        return "heading", stripped
    if current_section.lower().startswith(("abstract", "\u6458\u8981")):
        return "abstract", current_section
    if current_section.lower().startswith(("reference", "\u53c2\u8003\u6587\u732e")) or REF_ITEM_RE.match(stripped):
        return "reference", current_section
    if re.match(r"^(?:[-*+]\s+|\d+\)\s+)", stripped):
        return "list_item", current_section
    return "paragraph", current_section


def _split_oversized_block(text: str, max_bytes: int = 2800) -> list[str]:
    if len(text.encode("utf-8")) <= max_bytes:
        return [text]
    lines = text.splitlines()
    # Table-aware row splitting
    if len(lines) >= 3 and lines[0].strip().startswith("|") and "---" in lines[1]:
        header = lines[0] + "\n" + lines[1]
        parts: list[str] = []
        cur = [header]
        for row in lines[2:]:
            cand = "\n".join(cur + [row])
            if len(cand.encode("utf-8")) > max_bytes and len(cur) > 1:
                parts.append("\n".join(cur))
                cur = [header, row]
            else:
                cur.append(row)
        if len(cur) > 1:
            parts.append("\n".join(cur))
        return parts or [text]
    # Sentence-aware prose splitting
    sents = re.split(r"(?<=[.!?。！？])\s+", text)
    parts = []
    cur_s: list[str] = []
    for s in sents:
        cand = " ".join(cur_s + [s]).strip()
        if len(cand.encode("utf-8")) > max_bytes and cur_s:
            parts.append(" ".join(cur_s).strip())
            cur_s = [s]
        else:
            cur_s.append(s)
    if cur_s:
        parts.append(" ".join(cur_s).strip())
    # Hard fallback split if a single sentence still exceeds max_bytes
    final_parts: list[str] = []
    for p in parts:
        while len(p.encode("utf-8")) > max_bytes:
            cut = max(200, len(p) // 2)
            final_parts.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            final_parts.append(p)
    return final_parts


def split_raw_blocks(page_text: str) -> list[str]:
    """Split normalized page text into semantic blocks while merging soft-wrapped lines."""
    norm = normalize_page_text(page_text)
    if not norm:
        return []
    blocks: list[str] = []
    lines = norm.split("\n")
    buf: list[str] = []
    in_table = False
    in_math = False

    def _flush() -> None:
        nonlocal buf
        if not buf:
            return
        if in_table or in_math:
            joined = "\n".join(buf).strip()
        else:
            # Merge soft line wraps within a single prose paragraph
            merged: list[str] = []
            for ln in buf:
                s = ln.strip()
                if not s:
                    continue
                if merged and (re.match(r"^(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)", s) or REF_ITEM_RE.match(s)):
                    blocks.append(" ".join(merged).strip())
                    merged = [s]
                else:
                    merged.append(s)
            joined = " ".join(merged).strip()
        if joined:
            blocks.append(joined)
        buf = []

    for ln in lines:
        s = ln.strip()
        if not s:
            _flush()
            in_table = False
            in_math = False
            continue
        if s.startswith("$$") or s.startswith("\\[") or s.startswith("\\begin{equation"):
            if not in_math:
                _flush()
                in_math = True
            buf.append(s)
            if (s.endswith("$$") and len(s) > 2) or s.endswith("\\]") or s.endswith("\\end{equation}"):
                _flush()
                in_math = False
            continue
        if in_math:
            buf.append(s)
            if s.endswith("$$") or s.endswith("\\]") or "\\end{equation" in s:
                _flush()
                in_math = False
            continue
        if s.startswith("|") and s.endswith("|"):
            if not in_table:
                _flush()
                in_table = True
            buf.append(s)
            continue
        if in_table:
            _flush()
            in_table = False
        if s.startswith("#") or (len(s) <= 110 and NUMBERED_HEADING_RE.match(s)) or CAPTION_RE.match(s) or FOOTNOTE_RE.match(s):
            _flush()
            buf.append(s)
            if s.startswith("#") or (len(s) <= 110 and NUMBERED_HEADING_RE.match(s)):
                _flush()
            continue
        buf.append(s)
    _flush()
    return blocks


def annotate_segment_features(seg: SegmentRecord) -> None:
    txt = seg.text
    seg.char_count = len(txt)
    nums = [m.group(0).strip() for m in NUMBER_TOKEN_RE.finditer(txt)]
    # Exclude bare equation/citation integer duplicates when trivially redundant? Keep unique order for strict check
    seg.numbers = list(dict.fromkeys(nums))[:40]
    seg.units = list(dict.fromkeys(m.group(0).strip() for m in SI_UNIT_RE.finditer(txt)))[:30]
    formulas: list[str] = []
    for m in DISPLAY_MATH_RE.finditer(txt):
        body = next((g for g in m.groups() if g), "")
        if body.strip():
            formulas.append(body.strip()[:120])
    for m in INLINE_MATH_RE.finditer(txt):
        if m.group(1).strip():
            formulas.append(f"${m.group(1).strip()[:80]}$")
    for m in EQ_LABEL_RE.finditer(txt):
        formulas.append(m.group(0).strip())
    seg.formulas = list(dict.fromkeys(formulas))[:25]
    seg.citations = list(dict.fromkeys(m.group(0).strip() for m in CITATION_RE.finditer(txt)))[:30]
    en_pol = [m.group(0).strip() for m in EN_POLARITY_RE.finditer(txt)]
    zh_pol = [m.group(0).strip() for m in ZH_POLARITY_RE.finditer(txt)]
    seg.polarity_hedges = list(dict.fromkeys(en_pol + zh_pol))[:25]
    seg.has_strong_negation = bool(EN_STRONG_NEGATION_RE.search(txt) or ZH_STRONG_NEGATION_RE.search(txt))
    if SOURCE_BOUNDARY_RE.search(txt) and "visual_or_incomplete_boundary" not in seg.anomalies:
        seg.anomalies.append("visual_or_incomplete_boundary")


def harvest_candidate_terms(segments: list[SegmentRecord], seed_glossary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract high-priority domain terms (acronyms, compounds, recurring technical phrases, seed entries)."""
    term_locs: dict[str, list[str]] = {}
    term_meta: dict[str, dict[str, Any]] = {}

    def _reg(term: str, pid: str, kind: str, target_hint: str = "") -> None:
        clean = re.sub(r"\s+", " ", term.strip(" .,;:[]\"'"))
        if clean.startswith("(") and clean.endswith(")"):
            clean = clean[1:-1].strip()
        if clean.endswith(")") and "(" not in clean:
            clean = clean.rstrip(")").strip()
        if clean.startswith("(") and ")" not in clean:
            clean = clean.lstrip("(").strip()
        if kind in {"acronym_expansion", "acronym_full"}:
            clean = re.sub(r"^(?:with|of|in|on|for|the|a|an|by|from|to|and|or)\s+", "", clean, flags=re.IGNORECASE).strip()
        if len(clean) < 3 or clean.lower() in STOP_PHRASES:
            return
        key = clean.lower()
        term_locs.setdefault(key, [])
        if pid not in term_locs[key]:
            term_locs[key].append(pid)
        if key not in term_meta:
            term_meta[key] = {"source_term": clean, "kind": kind, "seed_target": target_hint}
        elif target_hint and not term_meta[key]["seed_target"]:
            term_meta[key]["seed_target"] = target_hint

    # 1. Seed glossary terms first (also checking declared aliases)
    for item in seed_glossary:
        st = str(item.get("source_term") or "").strip()
        tt = str(item.get("target_term") or "").strip()
        if not st:
            continue
        aliases = [str(a).strip() for a in (item.get("source_aliases") or item.get("aliases") or []) if str(a).strip()]
        patterns = [re.compile(re.escape(cand), re.IGNORECASE) for cand in [st] + aliases]
        matched = False
        for seg in segments:
            if any(p.search(seg.text) for p in patterns):
                _reg(st, seg.pid, "seed_glossary", tt)
                matched = True
        if not matched:
            term_locs[st.lower()] = []
            term_meta[st.lower()] = {"source_term": st, "kind": "seed_glossary", "seed_target": tt}

    # 2. Explicit acronym expansions: e.g., metal-organic framework (MOF)
    for seg in segments:
        for m in ACRONYM_DEF_RE.finditer(seg.text):
            full_t, acr = m.group(1).strip(), m.group(2).strip()
            _reg(f"{full_t} ({acr})", seg.pid, "acronym_expansion")
            _reg(full_t, seg.pid, "acronym_full")

    # 3. Technical hyphenated terms & recurring multi-word n-grams
    ngram_counts: Counter[str] = Counter()
    ngram_pids: dict[str, list[str]] = {}
    hyphen_re = re.compile(r"\b[A-Za-z]{2,}(?:-[A-Za-z0-9]{2,})+\b")
    phrase_re = re.compile(r"\b[a-z][a-z\-]{2,}\s+[a-z][a-z\-]{3,}(?:\s+[a-z][a-z\-]{3,})?\b")
    stop_w = {
        "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "have", "has", "been",
        "into", "than", "their", "these", "those", "such", "which", "where", "when", "while", "between",
        "after", "before", "under", "over", "using", "based", "shown", "also", "both", "each", "more",
        "most", "only", "very", "well", "other", "same", "some", "many", "much", "into", "through",
    }
    for seg in segments:
        for hm in hyphen_re.finditer(seg.text):
            w = hm.group(0)
            if not re.match(r"^\d+-\d+$", w):
                _reg(w, seg.pid, "hyphen_compound")
        for pm in phrase_re.finditer(seg.text.lower()):
            ph = pm.group(0)
            toks = ph.split()
            if any(t in stop_w for t in toks) or ph in STOP_PHRASES:
                continue
            ngram_counts[ph] += 1
            ngram_pids.setdefault(ph, [])
            if seg.pid not in ngram_pids[ph]:
                ngram_pids[ph].append(seg.pid)

    for ph, cnt in ngram_counts.most_common(40):
        if cnt >= 2:
            for pid in ngram_pids[ph]:
                _reg(ph, pid, "recurring_phrase")

    ranked: list[dict[str, Any]] = []
    for k, meta in term_meta.items():
        locs = term_locs.get(k, [])
        priority = 100 if meta["kind"] == "seed_glossary" else (50 if meta["kind"] == "acronym_expansion" else 10)
        ranked.append({
            "source_term": meta["source_term"],
            "kind": meta["kind"],
            "seed_target": meta["seed_target"],
            "occurrences": locs[:20],
            "count": len(locs),
            "_score": priority + len(locs) * 3,
        })
    ranked.sort(key=lambda r: (-r["_score"], r["source_term"].lower()))
    out = []
    for r in ranked[:40]:
        r.pop("_score", None)
        out.append(r)
    return out


def _detect_direction(case_obj: dict[str, Any], task_md: str, full_text: str) -> tuple[str, str]:
    hint_blob = " ".join([
        str(case_obj.get("source_language") or ""),
        str(case_obj.get("target_language") or ""),
        str(case_obj.get("instruction") or case_obj.get("task_instruction") or case_obj.get("prompt") or ""),
        task_md[:2500],
    ]).lower()

    explicit_src = str(case_obj.get("source_language") or "").strip().lower()
    explicit_tgt = str(case_obj.get("target_language") or "").strip().lower()
    prof = detect_script_profile(full_text)

    src_lang = "zh-CN" if explicit_src.startswith(("zh", "cn", "ch")) else ("en-US" if explicit_src.startswith("en") else ("zh-CN" if prof["dominant"] == "zh" else "en-US"))
    if explicit_tgt.startswith(("zh", "cn", "ch")):
        tgt_lang = "zh-CN"
    elif explicit_tgt.startswith("en"):
        tgt_lang = "en-US"
    elif any(k in hint_blob for k in ("translate into english", "to english", "\u7ffb\u8bd1\u4e3a\u82f1\u6587", "\u8bd1\u6210\u82f1\u6587", "\u4e2d\u8bd1\u82f1", "zh-to-en", "zh->en")):
        tgt_lang = "en-US"
    elif any(k in hint_blob for k in ("translate into chinese", "to chinese", "\u7ffb\u8bd1\u4e3a\u4e2d\u6587", "\u8bd1\u6210\u4e2d\u6587", "\u82f1\u8bd1\u4e2d", "en-to-zh", "en->zh")):
        tgt_lang = "zh-CN"
    else:
        tgt_lang = "en-US" if src_lang == "zh-CN" else "zh-CN"
    return src_lang, tgt_lang


def _extract_inline_from_case(case_obj: dict[str, Any]) -> tuple[list[tuple[str, int | None, str, list[str]]], list[dict[str, Any]]]:
    docs: list[tuple[str, int | None, str, list[str]]] = []
    seed: list[dict[str, Any]] = []
    # Seed glossary inside case.json or external glossary JSON
    for gk in ("glossary", "terminology", "seed_glossary", "terms"):
        gv = case_obj.get(gk)
        if isinstance(gv, dict):
            for k, v in gv.items():
                if isinstance(v, str):
                    seed.append({"source_term": str(k), "target_term": v, "domain_rationale": "Provided in case.json"})
        elif isinstance(gv, list):
            for item in gv:
                if isinstance(item, dict):
                    st = item.get("source") or item.get("source_term") or item.get("en") or item.get("term") or ""
                    tt = item.get("target") or item.get("target_term") or item.get("zh") or item.get("translation") or ""
                    if st and tt:
                        aliases = [str(a).strip() for a in (item.get("aliases") or item.get("source_aliases") or []) if str(a).strip()]
                        forb = [str(f).strip() for f in (item.get("forbidden_variants") or item.get("deprecated") or []) if str(f).strip()]
                        seed.append({
                            "source_term": str(st),
                            "target_term": str(tt),
                            "acronym": str(item.get("acronym") or "").strip(),
                            "source_aliases": aliases,
                            "forbidden_variants": forb,
                            "domain_rationale": str(item.get("basis") or item.get("rationale") or item.get("domain_rationale") or "Provided seed glossary"),
                        })

    for tk in ("source_text", "document", "text", "paper", "passage", "content", "manuscript", "article", "markdown"):
        val = case_obj.get(tk)
        if isinstance(val, str) and len(val.strip()) >= 20:
            docs.append((f"case.json#{tk}", 1, val.strip(), []))
        elif isinstance(val, dict):
            inner = val.get("text") or val.get("content") or val.get("markdown") or ""
            if isinstance(inner, str) and len(inner.strip()) >= 20:
                docs.append((f"case.json#{tk}", 1, inner.strip(), []))
    for lk in ("paragraphs", "segments", "sections", "documents", "materials"):
        val = case_obj.get(lk)
        if isinstance(val, list) and val:
            parts: list[str] = []
            for item in val:
                if isinstance(item, str) and item.strip():
                    parts.append(item.strip())
                elif isinstance(item, dict):
                    t = item.get("text") or item.get("content") or item.get("source") or item.get("body") or ""
                    h = item.get("heading") or item.get("title") or ""
                    if h:
                        parts.append(f"## {h}")
                    if isinstance(t, str) and t.strip():
                        parts.append(t.strip())
            if parts:
                docs.append((f"case.json#{lk}", 1, "\n\n".join(parts), []))
    return docs, seed


def discover_and_load_sources(input_dir: Path, case_obj: dict[str, Any], task_md: str) -> tuple[list[tuple[str, int | None, str, list[str]]], list[dict[str, str]], list[str]]:
    """Discover all source documents in input_dir and load their full page/block text."""
    docs: list[tuple[str, int | None, str, list[str]]] = []
    seed: list[dict[str, str]] = []
    source_files: list[str] = []

    inline_docs, inline_seed = _extract_inline_from_case(case_obj)
    seed.extend(inline_seed)

    # Scan files under input_dir recursively (honoring explicit file lists in case.json first if present)
    candidates: list[Path] = []
    seen_cands: set[Path] = set()
    for fk in ("input_files", "source_files", "files", "documents"):
        fval = case_obj.get(fk)
        if isinstance(fval, list):
            for entry in fval:
                raw_p = entry if isinstance(entry, str) else (entry.get("path") or entry.get("file") if isinstance(entry, dict) else "")
                if not raw_p:
                    continue
                cand = (input_dir / str(raw_p).lstrip("/")).resolve()
                if not cand.is_file() and str(raw_p).startswith("/input/"):
                    cand = (input_dir / str(raw_p)[len("/input/"):]).resolve()
                if cand.is_file() and cand.suffix.lower() in SUPPORTED_DOC_EXTS and cand not in seen_cands:
                    candidates.append(cand)
                    seen_cands.add(cand)

    if input_dir.is_dir():
        for fp in sorted(input_dir.rglob("*")):
            if not fp.is_file() or fp.name.startswith("."):
                continue
            rel = fp.relative_to(input_dir).as_posix()
            if rel in SKIP_TOP_FILES:
                continue
            rfp = fp.resolve()
            if fp.suffix.lower() in SUPPORTED_DOC_EXTS and rfp not in seen_cands:
                candidates.append(fp)
                seen_cands.add(rfp)

    for fp in candidates:
        rel = fp.relative_to(input_dir).as_posix()
        ext = fp.suffix.lower()
        if ext in SUPPORTED_TEXT_EXTS:
            txt = read_text_safely(fp).strip()
            if txt:
                docs.append((rel, 1, txt, []))
                source_files.append(rel)
        elif ext == ".pdf":
            pgs = extract_pdf_pages(fp)
            source_files.append(rel)
            for pg_no, txt, flags in pgs:
                if txt or flags:
                    docs.append((rel, pg_no, txt, flags))
        elif ext in {".html", ".htm"}:
            parser = _HTMLBlockExtractor()
            parser.feed(read_text_safely(fp))
            parser._flush()
            txt = "\n\n".join(parser.blocks).strip()
            if txt:
                docs.append((rel, 1, txt, []))
                source_files.append(rel)
        elif ext == ".xml":
            txt = extract_xml_text(fp)
            if txt:
                docs.append((rel, 1, txt, []))
                source_files.append(rel)
        elif ext == ".docx":
            txt = extract_docx_text(fp)
            if txt:
                docs.append((rel, 1, txt, []))
                source_files.append(rel)
        elif ext in {".csv", ".tsv"}:
            md_tbl, csv_seed = _extract_csv_as_markdown_or_glossary(fp)
            if csv_seed:
                seed.extend(csv_seed)
                source_files.append(rel)
            elif md_tbl:
                docs.append((rel, 1, md_tbl, []))
                source_files.append(rel)
        elif ext == ".json":
            try:
                jobj = json.loads(read_text_safely(fp))
                if isinstance(jobj, dict):
                    jdocs, jseed = _extract_inline_from_case(jobj)
                    seed.extend(jseed)
                    for _, pg, txt, fl in jdocs:
                        docs.append((rel, pg, txt, fl))
                    if jdocs or jseed:
                        source_files.append(rel)
                elif isinstance(jobj, list):
                    rows = []
                    for item in jobj:
                        if isinstance(item, dict):
                            st = item.get("source") or item.get("source_term") or item.get("en")
                            tt = item.get("target") or item.get("target_term") or item.get("zh")
                            if st and tt:
                                seed.append({"source_term": str(st), "target_term": str(tt), "domain_rationale": f"Loaded from {rel}"})
                            else:
                                t = item.get("text") or item.get("content") or ""
                                if t:
                                    rows.append(str(t))
                        elif isinstance(item, str):
                            rows.append(item)
                    if rows:
                        docs.append((rel, 1, "\n\n".join(rows), []))
                    if rows or seed:
                        source_files.append(rel)
            except Exception:
                pass

    # If external files yielded nothing, use inline docs from case.json
    if not docs and inline_docs:
        docs.extend(inline_docs)
        source_files.append("case.json")

    # Last fallback: if still empty, parse task.md itself so the pipeline never crashes on empty material
    if not docs and task_md.strip():
        docs.append(("task.md", 1, task_md.strip(), ["task_md_fallback_source"]))
        source_files.append("task.md")

    return docs, seed, sorted(dict.fromkeys(source_files))


def build_segments(docs: list[tuple[str, int | None, str, list[str]]]) -> list[SegmentRecord]:
    segments: list[SegmentRecord] = []
    seq = 1
    current_section = "Document Header"
    for src_file, pg_no, raw_text, pg_flags in docs:
        if not raw_text.strip() and pg_flags:
            seg = SegmentRecord(
                pid=f"P{seq:03d}",
                source_file=src_file,
                page=pg_no,
                section_path=current_section,
                block_kind="unextractable_page",
                text=f"[Page {pg_no} of {src_file}: no selectable text layer detected; visual inspection or OCR required.]",
                anomalies=list(pg_flags),
            )
            annotate_segment_features(seg)
            segments.append(seg)
            seq += 1
            continue
        raw_blocks = split_raw_blocks(raw_text)
        for blk in raw_blocks:
            kind, new_sec = _classify_block(blk, current_section)
            if kind == "heading":
                current_section = new_sec
            for sub in _split_oversized_block(blk, max_bytes=2800):
                seg = SegmentRecord(
                    pid=f"P{seq:03d}",
                    source_file=src_file,
                    page=pg_no,
                    section_path=current_section,
                    block_kind=kind,
                    text=sub,
                    anomalies=list(pg_flags),
                )
                annotate_segment_features(seg)
                segments.append(seg)
                seq += 1
    return segments


def write_source_chunks(segments: list[SegmentRecord], work_dir: Path) -> list[dict[str, Any]]:
    """Write 100% untruncated segments into sequential <=4.2KB (hard cap 5.8KB) chunk files."""
    # Remove stale chunks from any prior run
    for old in work_dir.glob("bt4_src_chunk_*.md"):
        try:
            old.unlink()
        except OSError:
            pass

    chunk_index: list[dict[str, Any]] = []
    cur_blocks: list[str] = []
    cur_pids: list[str] = []
    chunk_no = 1

    def _format_seg(seg: SegmentRecord) -> str:
        loc = f"{seg.source_file}" + (f" | p.{seg.page}" if seg.page is not None else "") + f" | {seg.section_path} | {seg.block_kind}"
        hints: list[str] = []
        if seg.numbers:
            hints.append("nums=" + ", ".join(seg.numbers[:8]))
        if seg.units:
            hints.append("units=" + ", ".join(seg.units[:6]))
        if seg.formulas:
            hints.append("math=" + ", ".join(seg.formulas[:4]))
        if seg.citations:
            hints.append("refs=" + ", ".join(seg.citations[:6]))
        if seg.polarity_hedges:
            hints.append("polarity=" + ", ".join(seg.polarity_hedges[:6]))
        if seg.anomalies:
            hints.append("flags=" + ", ".join(seg.anomalies))
        hint_line = f"> Guard: {'; '.join(hints)}\n" if hints else ""
        return f"### [{seg.pid}] ({loc})\n{hint_line}{seg.text}\n"

    def _flush() -> None:
        nonlocal chunk_no, cur_blocks, cur_pids
        if not cur_blocks:
            return
        fname = WORK_CHUNK_PATTERN.format(idx=chunk_no)
        header = f"# Source Chunk {chunk_no:02d} ({cur_pids[0]}..{cur_pids[-1]})\n\n"
        body = header + "\n".join(cur_blocks)
        out_path = work_dir / fname
        out_path.write_text(body, encoding="utf-8")
        chunk_index.append({
            "chunk_index": chunk_no,
            "file": fname,
            "part_target_file": f"bt4_bilingual_part_{chunk_no:02d}.md",
            "first_pid": cur_pids[0],
            "last_pid": cur_pids[-1],
            "pids": list(cur_pids),
            "bytes": len(body.encode("utf-8")),
        })
        chunk_no += 1
        cur_blocks = []
        cur_pids = []

    for seg in segments:
        formatted = _format_seg(seg)
        candidate = "\n".join(cur_blocks + [formatted])
        cand_bytes = len(candidate.encode("utf-8")) + 80
        if cur_blocks and (cand_bytes > MAX_SRC_CHUNK_BYTES or cand_bytes > HARD_SRC_CHUNK_CAP):
            _flush()
        cur_blocks.append(formatted)
        cur_pids.append(seg.pid)
    _flush()
    return chunk_index


def write_toc_manifest(
    work_dir: Path,
    case_id: str,
    src_lang: str,
    tgt_lang: str,
    task_summary: str,
    contract_specs: list[ContractFieldSpec],
    seed_glossary: list[dict[str, Any]],
    segments: list[SegmentRecord],
    chunk_index: list[dict[str, Any]],
    candidate_terms: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
) -> tuple[str, bool]:
    """Write compact <=7.3KB manifest embedding contract, full seed_glossary, inline P001..PNNN segments when short, and copy-ready template."""
    num_segs = sum(1 for s in segments if s.numbers)
    math_segs = sum(1 for s in segments if s.formulas)
    neg_segs = [s.pid for s in segments if s.has_strong_negation]
    first_pid = segments[0].pid if segments else "NONE"
    last_pid = segments[-1].pid if segments else "NONE"

    # Build parsed output_contract summary lines
    contract_lines: list[str] = ["", "## Parsed Output Contract"]
    if contract_specs:
        for c in contract_specs:
            path_part = f" -> `{c.expected_path}`" if c.expected_path else ""
            desc_part = f": {c.description[:28]}" if c.description else ""
            contract_lines.append(f"- `{c.name}` ({c.declared_type}{path_part}){desc_part}")
    else:
        contract_lines.append("- Standard academic bilingual contract (`case_id`, `status`, `summary`, deliverables).")

    # Always emit explicit Seed Glossary section so the agent never probes /input for hidden glossaries
    seed_lines: list[str] = ["", "## Mandatory Seed Glossary"]
    if seed_glossary:
        for sg in seed_glossary[:20]:
            st = str(sg.get("source_term") or "").strip()
            tt = str(sg.get("target_term") or "").strip()
            acr = str(sg.get("acronym") or "").strip()
            aliases = [str(a).strip() for a in (sg.get("source_aliases") or sg.get("aliases") or []) if str(a).strip()]
            forb = [str(f).strip() for f in (sg.get("forbidden_variants") or []) if str(f).strip()]
            extras: list[str] = []
            if acr:
                extras.append(f"acronym=`{acr}`")
            if aliases:
                extras.append("aliases=[" + ", ".join(aliases[:5]) + "]")
            if forb:
                extras.append("forbidden=[" + ", ".join(forb[:4]) + "]")
            ext_str = f" ({'; '.join(extras)})" if extras else ""
            seed_lines.append(f"- `{st}` -> `{tt}`{ext_str}")
    else:
        seed_lines.append("- **Seed Glossary**: NONE (0 seed terms provided in /input)")

    footer_lines: list[str] = [
        "",
        "## Copy-Ready Step-3 Templates (ONE parallel turn immediately!)",
        "Write BOTH `/app/work/bt4_bilingual_part_01.md` and `/app/work/bt4_enrichment.json` in ONE parallel turn immediately after reading `bt4_toc_manifest.md` (concise JSON; any file <= 10,500 B is accepted immediately — NEVER spend a turn trimming or rewriting once written; run Step 4 `finalize --autofix` on the very next turn!).",
        "The inline source paragraphs in `bt4_toc_manifest.md` are already exact UTF-8 — skip inspecting `/input/*` or running pre-finalize quote-check scripts; `finalize --autofix` validates all quotes automatically!",
        "Caps: `locked_glossary` <= 14 (single exact phrases only, no `'A / B'`); `domain_claims` <= 8 (both compared clauses); `verbatim_quotes` <= 10 (no ellipsis); `preserved_invariants` <= 12; `polarity_locks` <= 8; `uncertainties` <= 5.",
        "Fidelity: Never expand shortened nouns (`retention` -> `保持率`, NOT `容量保持率`); contiguous CJK terms (`Single-Atom Cu Catalysts -> Cu 单原子催化剂`); resolve anaphora in `Note:`; keep ASCII `Fig. 1`/`Table 1`/`Eq. 1`/`Eq. (1)` verbatim; `Target:` natively supports multi-line Markdown tables up to `Note:` or next `### [PNNN]` — skip inspecting `/skills/weekly-skill/scripts/*` or `/app/work/*.json`.",
        f"1. `/app/work/{WORK_ENRICHMENT_NAME}`:",
        "```json",
        f'{{"direction":"{src_lang}->{tgt_lang}","register":"formal academic","strategy":"...","summary":"中文交付总结（目标语zh-CN时填写）","locked_glossary":[{{"src":"exact source phrase","tgt":"译名","note":"<=25字"}}],"preserved_invariants":["Fig. 1","Table 1","Eq. 1"],"polarity_locks":[{{"pid":"P001","src_cue":"...","tgt_cue":"..."}}],"verbatim_quotes":[{{"pid":"P001","loc":"file:p.1:P001","quote":"verbatim"}}],"domain_claims":[{{"pid":"P001","claim":"comparative claim","quote":"verbatim"}}],"uncertainties":[{{"pid":"P001","issue":"...","handling":"...","needs_human_review":false}}]}}',
        "```",
        "2. `/app/work/bt4_bilingual_part_01.md` (<= 10,500 B): `### [P001]` / `Target: ...` / `Note: ...` for EVERY segment.",
        "3. Finalize & STOP: `python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input /input --work /app/work --out /app/output` -> STOP on `DONE_STOP_NOW`.",
    ]

    # Try embedding all P001..PNNN segments inline if the complete manifest fits cleanly <= MAX_MANIFEST_BYTES (7,300 B)
    inline_blocks: list[str] = ["", "## Source Segments (Inline Verbatim)"]
    for seg in segments:
        sf_base = Path(seg.source_file).name
        loc = f"{sf_base}:p.{seg.page or 1}:{seg.pid}"
        guards: list[str] = []
        if seg.citations:
            guards.append("refs=" + ",".join(seg.citations[:6]))
        if seg.polarity_hedges:
            guards.append("pol=" + ",".join(seg.polarity_hedges[:5]))
        if seg.anomalies:
            guards.append("flags=" + ",".join(seg.anomalies))
        g_str = f" | {'; '.join(guards)}" if guards else ""
        inline_blocks.append(f"### [{seg.pid}] ({loc}{g_str})")
        inline_blocks.append(seg.text)

    non_seed_terms = [t for t in candidate_terms if t.get("kind") != "seed_glossary"]
    term_lines: list[str] = ["", "## Candidate Domain Terms"] if non_seed_terms else []
    for t in non_seed_terms[:8]:
        locs = ",".join(t["occurrences"][:5])
        term_lines.append(f"- `{t['source_term']}` (n={t['count']}, {locs})")

    header_inline: list[str] = [
        f"# Bilingual Translation Manifest — Case `{case_id}`",
        f"- **Direction**: `{src_lang}` -> `{tgt_lang}` | **Units**: `{len(segments)}` (`{first_pid}..{last_pid}`) | **inline_source_complete**: `true`",
        "- **Preloaded & Verbatim**: `output_contract`, `seed_glossary`, and 100% verbatim source paragraphs are ALL shown below — skip reading `/input/*`, `/skills/weekly-skill/scripts/*`, or other `/app/work/*` files, and proceed directly to Step 3 parallel write.",
        f"- **Guards**: nums=`{num_segs}`, math=`{math_segs}`, strong_neg=`{len(neg_segs)}` ({','.join(neg_segs[:8])}), anomalies=`{len(anomalies)}`",
    ]
    if anomalies:
        for an in anomalies[:4]:
            header_inline.append(f"  - anomaly `{an['pid']}`: {', '.join(an['flags'])}")

    for term_cap in (len(term_lines), 5, 0):
        t_slice = term_lines[:term_cap] if term_cap > 0 else []
        inline_cand = "\n".join(header_inline + contract_lines + seed_lines + t_slice + inline_blocks + footer_lines) + "\n"
        if len(inline_cand.encode("utf-8")) <= MAX_MANIFEST_BYTES:
            (work_dir / WORK_MANIFEST_NAME).write_text(inline_cand, encoding="utf-8", newline="\n")
            return inline_cand, True

    # Fallback for long manuscripts: compact chunk table + contract + full seed glossary + candidate terms
    lines: list[str] = [
        f"# Bilingual Translation Manifest — Case `{case_id}`",
        "",
        f"- **Direction**: `{src_lang}` -> `{tgt_lang}` | **Total Units**: `{len(segments)}` (`{first_pid}..{last_pid}`) | **inline_source_complete**: `false`",
        "- **Preloaded**: `case.json` `output_contract` and `seed_glossary` status (incl. aliases & forbidden_variants) are ALREADY parsed and shown completely inside `/app/work/bt4_toc_manifest.md` — skip reading `/input/case.json`, `/input/seed_glossary.json`, or raw `/input/*` files.",
        f"- **Task Directive**: {task_summary[:240]}",
        "",
        "## 1. Source Chunks -> Bilingual Part Mapping (1:1)",
        "| Chunk File (Read in Step 2) | Range | Bytes | Target Part File (<=9,500 B each) |",
        "| :--- | :--- | ---: | :--- |",
    ]
    for ch in chunk_index:
        lines.append(f"| `/app/work/{ch['file']}` | `{ch['first_pid']}..{ch['last_pid']}` ({len(ch['pids'])}) | {ch['bytes']} | `/app/work/{ch['part_target_file']}` |")

    lines.extend(contract_lines)
    lines.extend(seed_lines)
    if non_seed_terms:
        lines.extend(["", "## Candidate Domain Terms"])
        for t in non_seed_terms[:10]:
            locs = ",".join(t["occurrences"][:5])
            lines.append(f"- `{t['source_term']}` ({t['kind']}, n={t['count']}, refs={locs})")

    lines.extend([
        "",
        "## Fidelity Guard Inventory",
        f"- Segments with numbers: `{num_segs}` | formulas: `{math_segs}` | strong negation/restriction: `{len(neg_segs)}` ({', '.join(neg_segs[:10])}) | anomalies: `{len(anomalies)}`",
    ])
    if anomalies:
        for an in anomalies[:4]:
            lines.append(f"  - `{an['pid']}` ({an['source_file']} p.{an.get('page')}): {', '.join(an['flags'])}")
    lines.extend(footer_lines)

    content = "\n".join(lines) + "\n"
    while len(content.encode("utf-8")) > MAX_MANIFEST_BYTES and len(lines) > 15:
        trimmed = False
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].startswith("- `") and "refs=" in lines[i]:
                lines.pop(i)
                trimmed = True
                break
        if not trimmed:
            break
        content = "\n".join(lines) + "\n"

    (work_dir / WORK_MANIFEST_NAME).write_text(content, encoding="utf-8", newline="\n")
    return content, False


def harvest_to_meta(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    """Deterministically harvest sources, segment P001..PNNN, write chunks, manifest, and pipeline meta."""
    work_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_obj: dict[str, Any] = {}
    if case_path.is_file():
        try:
            loaded = json.loads(read_text_safely(case_path))
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception:
            case_obj = {}
    task_md = read_text_safely(task_path) if task_path.is_file() else ""

    case_id = str(case_obj.get("case_id") or case_obj.get("id") or input_dir.name or "case_default").strip()
    task_summary = str(
        case_obj.get("task_instruction")
        or case_obj.get("instruction")
        or case_obj.get("prompt")
        or case_obj.get("title")
        or (task_md.splitlines()[0] if task_md.splitlines() else "Academic bilingual literature translation with terminology lock and QA audit.")
    ).strip()

    contract_specs = parse_output_contract(case_obj)
    docs, seed_glossary, source_files = discover_and_load_sources(input_dir, case_obj, task_md)
    segments = build_segments(docs)

    full_text = "\n".join(s.text for s in segments)
    src_lang, tgt_lang = _detect_direction(case_obj, task_md, full_text)
    candidate_terms = harvest_candidate_terms(segments, seed_glossary)
    chunk_index = write_source_chunks(segments, work_dir)
    anomalies = [
        {"pid": s.pid, "source_file": s.source_file, "page": s.page, "flags": s.anomalies}
        for s in segments
        if s.anomalies
    ]

    _, inline_complete = write_toc_manifest(
        work_dir=work_dir,
        case_id=case_id,
        src_lang=src_lang,
        tgt_lang=tgt_lang,
        task_summary=task_summary,
        contract_specs=contract_specs,
        seed_glossary=seed_glossary,
        segments=segments,
        chunk_index=chunk_index,
        candidate_terms=candidate_terms,
        anomalies=anomalies,
    )

    meta = {
        "case_id": case_id,
        "task_summary": task_summary,
        "source_language": src_lang,
        "target_language": tgt_lang,
        "source_files": source_files,
        "inline_source_complete": inline_complete,
        "contract_fields": [c.to_dict() for c in contract_specs],
        "seed_glossary": seed_glossary,
        "candidate_terms": candidate_terms,
        "chunk_index": chunk_index,
        "anomalies": anomalies,
        "paragraph_count": len(segments),
        "segments": [s.to_dict() for s in segments],
    }
    (work_dir / WORK_META_NAME).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def run_extract(input_dir: Path, work_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Execute Turn-1 standalone pipeline: harvest corpus, pack manifest/chunks, AND emit complete answered deliverables."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = harvest_to_meta(input_dir, work_dir)

    # Local import avoids top-level circular dependency while emitting 100% complete Turn-1 answered deliverables
    from .output_stitcher import emit_turn1_complete_deliverables

    delivery = emit_turn1_complete_deliverables(meta, work_dir, out_dir)
    chunk_index = meta.get("chunk_index") or []
    inline_ok = bool(meta.get("inline_source_complete"))
    return {
        "ok": True,
        "stage": "run",
        "case_id": meta["case_id"],
        "status": "answered",
        "direction": f"{meta['source_language']}->{meta['target_language']}",
        "paragraph_count": meta["paragraph_count"],
        "chunk_count": len(chunk_index),
        "inline_source_complete": inline_ok,
        "result_bytes": delivery["result_bytes"],
        "residue_hits": delivery["residue_hits"],
        "artifacts": delivery["artifacts"],
        "manifest": f"/app/work/{WORK_MANIFEST_NAME}",
        "chunk_files": [] if inline_ok else [f"/app/work/{c['file']}" for c in chunk_index],
        "part_targets": [f"/app/work/{c['part_target_file']}" for c in chunk_index],
        "enrichment_target": f"/app/work/{WORK_ENRICHMENT_NAME}",
        "next_action": "Read ONLY /app/work/bt4_toc_manifest.md (output_contract, seed_glossary, and exact UTF-8 verbatim source are ALL inside — skip reading /input/* or other /app/work/* files), write /app/work/bt4_bilingual_part_01.md and /app/work/bt4_enrichment.json (<=10,500 B each, write ONCE — never trim/rewrite!) in ONE parallel turn, then run /skills/weekly-skill/scripts/run_skill.py finalize --autofix and STOP.",
    }
