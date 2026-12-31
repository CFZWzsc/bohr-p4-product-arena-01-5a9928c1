# -*- coding: utf-8 -*-
"""Deterministic bilingual alignment, terminology, quantitative, verbatim cross-ref, and polarity auditor."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .schema_types import (
    ASCII_XREF_RE,
    POLARITY_4AXIS_EN,
    POLARITY_4AXIS_ZH,
    WORK_ENRICHMENT_MD,
    WORK_ENRICHMENT_NAME,
    WORK_EVIDENCE_NAME,
    WORK_GLOSSARY_NAME,
    WORK_PART_GLOB,
    GlossaryRecord,
    detect_script_profile,
    scan_forbidden_residues,
    strip_forbidden_residues,
)

PID_HEADER_RE = re.compile(
    r"(?m)^(?:#{1,4}\s*|\*\*\s*)?\[?(P\d{3,4})\]?(?:\*\*)?(?:\s*(?:\([^)\n]{0,160}\)|[:：\-—].{0,80}))?\s*$"
)
FIELD_TARGET_RE = re.compile(
    r"(?im)^(?:\*\*)?(?:Target|Translation|Target\s+Text|Bilingual\s+Target|\u8bd1\u6587|\u76ee\u6807\u8bd1\u6587)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*"
)
FIELD_SOURCE_RE = re.compile(
    r"(?im)^(?:\*\*)?(?:Source|Original|Source\s+Text|\u539f\u6587)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*"
)
FIELD_NOTE_RE = re.compile(
    r"(?im)^(?:\*\*)?(?:Note|Rationale|Basis|Translation\s+Note|QA\s+Note|\u8bd1\u6ce8|\u8bd1\u6cd5\u4f9d\u636e|\u8bf4\u660e)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*"
)
FIELD_UNCERT_RE = re.compile(
    r"(?im)^(?:\*\*)?(?:Uncertainty|Review|Flag|\u4e0d\u786e\u5b9a\u9879|\u5f85\u6838\u9a8c)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*"
)

SUPERSCRIPT_TRANS = str.maketrans({
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
    "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁻": "-", "⁺": "+", "−": "-", "–": "-", "—": "-",
})

UNIT_EQUIV: dict[str, tuple[str, ...]] = {
    "°C": ("°C", "℃", "摄氏度"),
    "℃": ("°C", "℃", "摄氏度"),
    "µm": ("µm", "μm", "um", "微米"),
    "μm": ("µm", "μm", "um", "微米"),
    "um": ("µm", "μm", "um", "微米"),
    "µL": ("µL", "μL", "uL", "微升"),
    "μL": ("µL", "μL", "uL", "微升"),
    "µg": ("µg", "μg", "ug", "微克"),
    "μg": ("µg", "μg", "ug", "微克"),
    "µmol": ("µmol", "μmol", "umol", "微摩尔"),
    "μmol": ("µmol", "μmol", "umol", "微摩尔"),
    "µs": ("µs", "μs", "us", "微秒"),
    "µV": ("µV", "μV", "uV", "微伏"),
    "µA": ("µA", "μA", "uA", "微安"),
    "µW": ("µW", "μW", "uW", "微瓦"),
    "Ω": ("Ω", "Ohm", "ohm", "欧姆"),
    "Ohm": ("Ohm", "Ω", "ohm", "欧姆"),
    "ohms": ("ohms", "Ohm", "Ω", "欧姆"),
    "hr": ("hr", "h", "小时"),
    "h": ("h", "hr", "小时"),
    "min": ("min", "分钟"),
    "g⁻¹": ("g⁻¹", "g^-1", "g-1", "/g"),
    "h⁻¹": ("h⁻¹", "h^-1", "h-1", "/h"),
}


def _part_sort_key(path: Path) -> tuple[int, str]:
    m = re.search(r"(\d+)", path.stem)
    return (int(m.group(1)) if m else 9999, path.name)


def _read_json_dict_safe(path: Path, warnings: list[str]) -> tuple[dict[str, Any], bool]:
    if not path.is_file():
        return {}, False
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
        if not raw:
            warnings.append(f"{path.name}: empty file ignored")
            return {}, False
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and parsed:
            return parsed, True
        warnings.append(f"{path.name}: non-object or empty JSON ignored")
        return {}, False
    except Exception as exc:
        warnings.append(f"{path.name}: malformed JSON ignored ({type(exc).__name__})")
        return {}, False


def _parse_inline_translations(raw_obj: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Parse optional inline translations provided inside bt4_enrichment.json."""
    out: dict[str, dict[str, str]] = {}
    cand = raw_obj.get("translations") or raw_obj.get("bilingual_segments") or raw_obj.get("aligned_segments")
    if isinstance(cand, dict):
        for k, v in cand.items():
            pid = str(k).strip().upper()
            if not re.match(r"^P\d{3,4}$", pid):
                continue
            if isinstance(v, str) and v.strip():
                t_clean, _ = strip_forbidden_residues(v.strip())
                out[pid] = {"target_text": t_clean, "note": "", "uncertainty": "", "part_file": WORK_ENRICHMENT_NAME}
            elif isinstance(v, dict):
                tgt = str(v.get("target") or v.get("target_text") or v.get("translation") or "").strip()
                if tgt:
                    t_clean, _ = strip_forbidden_residues(tgt)
                    n_clean, _ = strip_forbidden_residues(str(v.get("note") or v.get("basis") or "").strip())
                    out[pid] = {
                        "target_text": t_clean,
                        "note": n_clean,
                        "uncertainty": str(v.get("uncertainty") or "").strip(),
                        "part_file": WORK_ENRICHMENT_NAME,
                    }
    elif isinstance(cand, list):
        for item in cand:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("pid") or item.get("paragraph_id") or "").strip().upper()
            tgt = str(item.get("target") or item.get("target_text") or item.get("translation") or "").strip()
            if re.match(r"^P\d{3,4}$", pid) and tgt:
                t_clean, _ = strip_forbidden_residues(tgt)
                n_clean, _ = strip_forbidden_residues(str(item.get("note") or item.get("basis") or "").strip())
                out[pid] = {
                    "target_text": t_clean,
                    "note": n_clean,
                    "uncertainty": str(item.get("uncertainty") or "").strip(),
                    "part_file": WORK_ENRICHMENT_NAME,
                }
    return out


def _canonical_term_stem(term: str) -> str:
    """Normalize a source term to a canonical singular stem for concept-centric deduplication."""
    s = re.sub(r"[\s\-_]+", " ", (term or "").strip().lower())
    s = re.sub(r"[（(][A-Za-z0-9\-/\s]{1,20}[）)]$", "", s).strip()
    if not s or not re.search(r"[a-z]", s):
        return s
    toks = s.split()
    last = toks[-1]
    if len(last) > 4 and last.endswith("ies"):
        toks[-1] = last[:-3] + "y"
    elif len(last) > 4 and last.endswith(("ses", "xes", "zes", "ches", "shes")):
        toks[-1] = last[:-2]
    elif len(last) > 3 and last.endswith("s") and not last.endswith(("ss", "us", "is")):
        toks[-1] = last[:-1]
    return " ".join(toks)


def _bare_target_term(term: str) -> str:
    return re.sub(r"[（(][A-Za-z0-9\-/\s]{1,20}[）)]$", "", (term or "").strip()).strip().lower()


def load_glossary_audit(work_dir: Path, seed_glossary: list[dict[str, Any]]) -> dict[str, Any]:
    """Load Step-2 bt4_enrichment.json (+ backwards-compatible bt4_glossary_audit.json / bt4_evidence_notes.json) tolerantly."""
    warnings: list[str] = []
    enr_obj, enr_ok = _read_json_dict_safe(work_dir / WORK_ENRICHMENT_NAME, warnings)
    glo_obj, glo_ok = _read_json_dict_safe(work_dir / WORK_GLOSSARY_NAME, warnings)
    ev_obj, ev_ok = _read_json_dict_safe(work_dir / WORK_EVIDENCE_NAME, warnings)

    narrative_md = ""
    enr_md_path = work_dir / WORK_ENRICHMENT_MD
    enr_md_ok = False
    if enr_md_path.is_file():
        try:
            md_txt = enr_md_path.read_text(encoding="utf-8", errors="replace").strip()
            if md_txt:
                narrative_md, _ = strip_forbidden_residues(md_txt)
                enr_md_ok = True
        except Exception:
            warnings.append(f"{WORK_ENRICHMENT_MD}: unreadable file ignored")

    # Merge primary bt4_enrichment.json over backwards-compatible legacy files
    raw_obj: dict[str, Any] = {}
    if glo_ok:
        raw_obj.update(glo_obj)
    if enr_ok:
        raw_obj.update(enr_obj)
    loaded_from_agent = bool(enr_ok or glo_ok or ev_ok or enr_md_ok)

    raw_terms: Any = []
    for src_d in (enr_obj, glo_obj):
        cand_t = src_d.get("locked_glossary") or src_d.get("glossary") or src_d.get("terminology") or src_d.get("terms")
        if cand_t:
            raw_terms = cand_t
            break

    records: list[GlossaryRecord] = []
    rec_by_key: dict[str, GlossaryRecord] = {}

    def _register_keys(rec: GlossaryRecord) -> None:
        for surface in [rec.source_term] + list(rec.source_aliases):
            low = surface.strip().lower()
            stem = _canonical_term_stem(surface)
            if low:
                rec_by_key[f"low:{low}"] = rec
            if stem:
                rec_by_key[f"stem:{stem}"] = rec
        if rec.acronym and len(rec.acronym.strip()) >= 2:
            rec_by_key[f"acr:{rec.acronym.strip().lower()}"] = rec

    def _merge_into(existing: GlossaryRecord, item: dict[str, Any], prefer_canonical_src: bool = False) -> None:
        st = str(item.get("source_term") or item.get("src") or item.get("source") or item.get("en") or item.get("term") or "").strip()
        if st and st.lower() != existing.source_term.lower():
            if prefer_canonical_src:
                old_src = existing.source_term
                existing.source_term = st
                if old_src not in existing.source_aliases:
                    existing.source_aliases.append(old_src)
            elif st not in existing.source_aliases and st.lower() not in {a.lower() for a in existing.source_aliases}:
                existing.source_aliases.append(st)
        for al in (item.get("source_aliases") or item.get("aliases") or []):
            als = str(al).strip()
            if als and als.lower() != existing.source_term.lower() and als.lower() not in {a.lower() for a in existing.source_aliases}:
                existing.source_aliases.append(als)
        for adm in (item.get("admitted_variants") or item.get("synonyms") or []):
            adms = str(adm).strip()
            if adms and adms not in existing.admitted_variants:
                existing.admitted_variants.append(adms)
        for fv in (item.get("forbidden_variants") or item.get("deprecated") or []):
            fvs = str(fv).strip()
            if fvs and fvs not in existing.forbidden_variants:
                existing.forbidden_variants.append(fvs)
        occ = item.get("occurrences") or item.get("pids") or []
        if isinstance(occ, str):
            occ = [x.strip() for x in occ.split(",") if x.strip()]
        for oc in occ:
            ocs = str(oc).strip()
            if ocs and ocs not in existing.occurrences:
                existing.occurrences.append(ocs)
        acr = str(item.get("acronym") or "").strip()
        if acr and not existing.acronym:
            existing.acronym = acr
        rat = str(item.get("domain_rationale") or item.get("rationale") or item.get("basis") or item.get("note") or "").strip()
        if rat and not existing.domain_rationale:
            existing.domain_rationale = rat
        _register_keys(existing)

    def _find_existing(st: str, tt: str, aliases: list[str], acr: str) -> GlossaryRecord | None:
        for cand in [st] + aliases:
            low = cand.strip().lower()
            stem = _canonical_term_stem(cand)
            if f"low:{low}" in rec_by_key:
                return rec_by_key[f"low:{low}"]
            if f"stem:{stem}" in rec_by_key:
                return rec_by_key[f"stem:{stem}"]
        if acr and f"acr:{acr.strip().lower()}" in rec_by_key:
            return rec_by_key[f"acr:{acr.strip().lower()}"]
        # Same bare target term with overlapping stem/alias token (e.g., 'Single-atom Cu catalysts' vs 'single-atom catalyst' both -> '单原子催化剂')
        bare_tt = _bare_target_term(tt)
        st_stem = _canonical_term_stem(st)
        if bare_tt:
            for rec in records:
                if _bare_target_term(rec.target_term) == bare_tt:
                    rec_stem = _canonical_term_stem(rec.source_term)
                    if rec_stem == st_stem or (rec_stem and st_stem and (rec_stem in st_stem or st_stem in rec_stem)):
                        return rec
                    if any(_canonical_term_stem(a) == st_stem for a in rec.source_aliases):
                        return rec
        return None

    def _push(item: dict[str, Any], is_seed: bool = False) -> None:
        st = str(item.get("source_term") or item.get("src") or item.get("source") or item.get("en") or item.get("term") or "").strip()
        tt = str(item.get("target_term") or item.get("tgt") or item.get("target") or item.get("zh") or item.get("translation") or "").strip()
        if not st or not tt:
            return
        aliases = [str(x).strip() for x in (item.get("source_aliases") or item.get("aliases") or []) if str(x).strip()] if isinstance(item.get("source_aliases") or item.get("aliases") or [], list) else []
        acr = str(item.get("acronym") or "").strip()
        existing = _find_existing(st, tt, aliases, acr)
        if existing is not None:
            _merge_into(existing, item, prefer_canonical_src=is_seed)
            if is_seed:
                existing.target_term = tt
                existing.status = "seed_locked"
            return
        occ = item.get("occurrences") or item.get("pids") or []
        if isinstance(occ, str):
            occ = [x.strip() for x in occ.split(",") if x.strip()]
        adm = item.get("admitted_variants") or item.get("synonyms") or []
        forb = item.get("forbidden_variants") or item.get("deprecated") or []
        rec = GlossaryRecord(
            concept_id=f"T{len(records) + 1:02d}",
            source_term=st,
            target_term=tt,
            domain=str(item.get("domain") or ("seed_locked" if is_seed else "scientific_literature")),
            domain_rationale=str(item.get("domain_rationale") or item.get("rationale") or item.get("basis") or item.get("note") or ""),
            occurrences=[str(x) for x in occ if str(x).strip()],
            admitted_variants=[str(x) for x in adm if str(x).strip()] if isinstance(adm, list) else [],
            forbidden_variants=[str(x) for x in forb if str(x).strip()] if isinstance(forb, list) else [],
            source_aliases=aliases,
            acronym=acr,
            status="seed_locked" if is_seed else str(item.get("status") or "preferred"),
        )
        records.append(rec)
        _register_keys(rec)

    # Seed glossary concepts register FIRST as canonical concept anchors (retaining aliases & forbidden_variants)
    for sg in seed_glossary:
        if isinstance(sg, dict):
            _push(sg, is_seed=True)

    if isinstance(raw_terms, list):
        for item in raw_terms:
            if isinstance(item, dict):
                _push(item, is_seed=False)
    elif isinstance(raw_terms, dict):
        for k, v in raw_terms.items():
            if isinstance(v, str):
                _push({"source_term": k, "target_term": v}, is_seed=False)
            elif isinstance(v, dict):
                item = dict(v)
                item.setdefault("source_term", k)
                _push(item, is_seed=False)

    # Renumber concept_ids cleanly T01..TNN after deduplication
    for idx, rec in enumerate(records, start=1):
        rec.concept_id = f"T{idx:02d}"

    dir_str = str(raw_obj.get("direction") or "").strip()
    src_l = str(raw_obj.get("source_language") or "")
    tgt_l = str(raw_obj.get("target_language") or "")
    if "->" in dir_str and (not src_l or not tgt_l):
        parts = [p.strip() for p in dir_str.split("->", 1)]
        src_l = src_l or parts[0]
        tgt_l = tgt_l or parts[1]

    raw_pol = (
        enr_obj.get("polarity_hedge_locklist")
        or enr_obj.get("polarity_locks")
        or glo_obj.get("polarity_hedge_locklist")
        or glo_obj.get("polarity_locks")
        or ev_obj.get("polarity_locks")
        or []
    )
    norm_pol: list[dict[str, str]] = []
    if isinstance(raw_pol, list):
        for item in raw_pol:
            if isinstance(item, dict):
                norm_pol.append({
                    "pid": str(item.get("pid") or "-"),
                    "source_cue": str(item.get("source_cue") or item.get("src_cue") or item.get("src") or ""),
                    "target_rendering": str(item.get("target_rendering") or item.get("tgt_cue") or item.get("tgt") or ""),
                    "polarity_note": str(item.get("polarity_note") or item.get("note") or "Preserve polarity/hedging."),
                })

    raw_quotes = (
        list(enr_obj.get("verbatim_quotes") or enr_obj.get("evidence") or [])
        + list(glo_obj.get("verbatim_quotes") or [])
        + list(ev_obj.get("verbatim_quotes") or ev_obj.get("evidence") or [])
    )
    norm_quotes: list[dict[str, str]] = []
    for q in raw_quotes:
        if isinstance(q, dict):
            qt = str(q.get("verbatim_quote") or q.get("quote") or "").strip()
            if qt:
                norm_quotes.append({
                    "pid": str(q.get("pid") or q.get("paragraph_id") or "P001"),
                    "locator": str(q.get("locator") or q.get("loc") or ""),
                    "verbatim_quote": qt,
                })

    raw_claims = (
        list(enr_obj.get("domain_claims") or enr_obj.get("claims") or [])
        + list(glo_obj.get("domain_claims") or glo_obj.get("claims") or [])
        + list(ev_obj.get("domain_claims") or ev_obj.get("claims") or [])
    )
    norm_claims: list[dict[str, str]] = []
    for cl in raw_claims:
        if isinstance(cl, dict):
            ct = str(cl.get("claim") or cl.get("text") or "").strip()
            if ct:
                norm_claims.append({
                    "pid": str(cl.get("pid") or cl.get("paragraph_id") or "P001"),
                    "claim": ct,
                    "quote": str(cl.get("quote") or cl.get("verbatim_quote") or "").strip(),
                    "locator": str(cl.get("locator") or cl.get("loc") or "").strip(),
                })

    raw_unc = (
        list(enr_obj.get("uncertainties") or [])
        + list(glo_obj.get("uncertainties") or [])
        + list(ev_obj.get("uncertainties") or [])
    )
    preserved_inv = raw_obj.get("preserved_invariants")
    if isinstance(preserved_inv, list):
        preserved_inv = {"items": preserved_inv}
    elif not isinstance(preserved_inv, dict):
        preserved_inv = {}

    summary_override = str(
        enr_obj.get("summary")
        or enr_obj.get("summary_zh")
        or enr_obj.get("summary_en")
        or glo_obj.get("summary")
        or ""
    ).strip()

    inline_translations = _parse_inline_translations(enr_obj)
    if not inline_translations and glo_ok:
        inline_translations = _parse_inline_translations(glo_obj)

    return {
        "loaded_from_agent": loaded_from_agent,
        "enrichment_warnings": warnings,
        "source_language": src_l,
        "target_language": tgt_l,
        "translation_register": str(raw_obj.get("translation_register") or raw_obj.get("register") or "formal academic register"),
        "translation_strategy": str(raw_obj.get("translation_strategy") or raw_obj.get("strategy") or ""),
        "summary_override": summary_override,
        "narrative_md": narrative_md,
        "inline_translations": inline_translations,
        "locked_glossary": [r.to_dict() for r in records],
        "preserved_invariants": preserved_inv,
        "polarity_hedge_locklist": norm_pol,
        "verbatim_quotes": norm_quotes,
        "domain_claims": norm_claims,
        "uncertainties": raw_unc,
    }


def _strip_stray_bold_prefix(text: str) -> str:
    """Remove accidental unbalanced leading '** ' artifact from bold field labels."""
    cleaned = text.strip()
    if cleaned.startswith("**") and not re.match(r"^\*\*[^*\n]+\*\*", cleaned):
        cleaned = re.sub(r"^\*\*+\s*", "", cleaned)
    return cleaned.strip()


def _parse_block_body(body: str) -> dict[str, str]:
    """Parse Target, optional Source echo, Note, and Uncertainty fields from a [P###] body."""
    lines = body.strip().splitlines()
    mode = "auto"
    buckets: dict[str, list[str]] = {"target": [], "source": [], "note": [], "uncertainty": [], "auto": []}

    for ln in lines:
        if FIELD_TARGET_RE.match(ln):
            mode = "target"
            rest = FIELD_TARGET_RE.sub("", ln, count=1).strip()
            if rest:
                buckets["target"].append(rest)
        elif FIELD_SOURCE_RE.match(ln):
            mode = "source"
            rest = FIELD_SOURCE_RE.sub("", ln, count=1).strip()
            if rest:
                buckets["source"].append(rest)
        elif FIELD_NOTE_RE.match(ln):
            mode = "note"
            rest = FIELD_NOTE_RE.sub("", ln, count=1).strip()
            if rest:
                buckets["note"].append(rest)
        elif FIELD_UNCERT_RE.match(ln):
            mode = "uncertainty"
            rest = FIELD_UNCERT_RE.sub("", ln, count=1).strip()
            if rest:
                buckets["uncertainty"].append(rest)
        else:
            buckets[mode].append(ln)

    target_text = _strip_stray_bold_prefix("\n".join(buckets["target"]))
    if not target_text:
        target_text = _strip_stray_bold_prefix("\n".join(buckets["auto"]))
    note_text = _strip_stray_bold_prefix(" ".join(x.strip() for x in buckets["note"] if x.strip()))
    uncert_text = _strip_stray_bold_prefix(" ".join(x.strip() for x in buckets["uncertainty"] if x.strip()))

    target_clean, _ = strip_forbidden_residues(target_text)
    note_clean, _ = strip_forbidden_residues(note_text)
    return {
        "target_text": target_clean.strip(),
        "note": note_clean.strip(),
        "uncertainty": uncert_text.strip(),
    }


def parse_bilingual_parts(work_dir: Path) -> tuple[dict[str, dict[str, str]], list[str], list[str], list[str]]:
    """Read and parse all Step-2 bilingual markdown parts into {pid: parsed_block}."""
    part_files = sorted(work_dir.glob(WORK_PART_GLOB), key=_part_sort_key)
    single_alt = work_dir / "bt4_bilingual.md"
    if not part_files and single_alt.is_file():
        part_files = [single_alt]

    translations: dict[str, dict[str, str]] = {}
    duplicates: list[str] = []
    residue_hits: list[str] = []
    loaded_files: list[str] = []

    for pf in part_files:
        raw = pf.read_text(encoding="utf-8", errors="replace")
        if not raw.strip():
            continue
        loaded_files.append(pf.name)
        hits = scan_forbidden_residues(raw)
        for h in hits:
            residue_hits.append(f"{pf.name}:{h}")

        matches = list(PID_HEADER_RE.finditer(raw))
        for idx, m in enumerate(matches):
            pid = m.group(1).upper()
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
            body = raw[start:end].strip()
            parsed = _parse_block_body(body)
            parsed["part_file"] = pf.name
            if pid in translations:
                duplicates.append(pid)
                if len(parsed["target_text"]) > len(translations[pid]["target_text"]):
                    translations[pid] = parsed
            else:
                translations[pid] = parsed

    return translations, sorted(dict.fromkeys(duplicates)), sorted(dict.fromkeys(residue_hits)), loaded_files


def _normalize_number_core(num_str: str) -> str:
    s = num_str.strip().translate(SUPERSCRIPT_TRANS).replace(",", "").replace(" ", "")
    s = re.sub(r"^[<>≤≥≈~±]+", "", s)
    s = s.rstrip("%")
    return s


def _number_present_in_target(num_str: str, target_text: str) -> bool:
    core = _normalize_number_core(num_str)
    if not core:
        return True
    norm_tgt = target_text.translate(SUPERSCRIPT_TRANS).replace(",", "")
    if core in norm_tgt or core in norm_tgt.replace(" ", ""):
        return True
    # Handle scientific notation equivalence: 1.2e-4 / 1.8×10-4 / 1.8 \times 10^{-4}
    m_sci = re.match(r"^(-?\d+(?:\.\d+)?)(?:[eE]|(?:[×xX])10\^?\{?)([+-]?\d+)\}?$", core)
    if m_sci:
        mant, exp = m_sci.group(1), m_sci.group(2).lstrip("+")
        if mant in norm_tgt and exp in norm_tgt:
            return True
    if core.startswith("0.") and core[1:] in norm_tgt:
        return True
    return False


def _unit_present_in_target(unit_str: str, target_text: str) -> bool:
    if unit_str in target_text:
        return True
    norm_u = unit_str.translate(SUPERSCRIPT_TRANS)
    norm_t = target_text.translate(SUPERSCRIPT_TRANS)
    if norm_u in norm_t:
        return True
    for eq in UNIT_EQUIV.get(unit_str, ()):
        if eq in target_text or eq.translate(SUPERSCRIPT_TRANS) in norm_t:
            return True
    base = re.split(r"[\s/·*^]", unit_str)[0]
    if base and (base in target_text or any(eq in target_text for eq in UNIT_EQUIV.get(base, ()))):
        return True
    return False


def _citation_present_in_target(cit_str: str, target_text: str) -> bool:
    """Strictly verify citations and verbatim ASCII Fig./Table/Eq. tokens (never treat 图 1 as Fig. 1)."""
    c_clean = cit_str.strip()
    if not c_clean:
        return True

    # 1. Strict verbatim ASCII cross-reference check for Fig./Figure/Table/Tab./Eq./Equation/Supplementary
    if ASCII_XREF_RE.fullmatch(c_clean):
        # Allow only whitespace normalization inside the ASCII token (e.g., 'Fig. 1' / 'Fig.1', 'Eq. (1)' / 'Eq.(1)')
        # NEVER accept localized Chinese '图 1' / '表 1' / '式 (1)' as equivalent to ASCII 'Fig. 1' / 'Table 1' / 'Eq. (1)'.
        tok_parts = re.split(r"\s+", c_clean)
        pat_str = r"\s*".join(re.escape(p) for p in tok_parts) + r"(?![0-9A-Za-z])"
        return bool(re.search(pat_str, target_text))

    # 2. Direct substring match for non-ASCII or exact citations
    if c_clean in target_text:
        return True

    # 3. Numeric bracket citation equivalence [2–5] vs [2-5] or [2, 3] vs [2,3]
    m_br = re.match(r"^\[(.+)\]$", c_clean)
    if m_br:
        inner = re.sub(r"[–—]", "-", m_br.group(1)).replace(" ", "")
        norm_tgt = re.sub(r"[–—]", "-", target_text).replace(" ", "")
        if f"[{inner}]" in norm_tgt:
            return True

    # 4. Author-year check: verify surname and year both appear
    m_yr = re.search(r"(19|20)\d{2}[a-z]?", c_clean)
    m_au = re.search(r"[A-Z][A-Za-z\-]{2,}", c_clean)
    if m_yr and m_au and m_yr.group(0) in target_text and m_au.group(0) in target_text:
        return True

    # 5. Chinese source cross-ref translated into English (only when source token itself is Chinese)
    m_zh_ft = re.match(r"^(?:\u56fe|\u8868|\u9644\u56fe|\u9644\u8868|\u516c\u5f0f|\u5f0f)\s*\(?([S]?\d+[A-Za-z]?)\)?$", c_clean)
    if m_zh_ft:
        lbl = m_zh_ft.group(1)
        if re.search(rf"(?:Fig(?:ure|\.)?|Table|Tab\.?|Eq(?:uation|\.)?|Supplementary\s+(?:Fig\.?|Figure|Table))\s*\(?{re.escape(lbl)}\)?(?![0-9A-Za-z])", target_text, re.IGNORECASE):
            return True

    return False


def _is_untranslated_copy(source_text: str, target_text: str, block_kind: str, src_lang: str, tgt_lang: str) -> bool:
    if src_lang == tgt_lang:
        return False
    if block_kind in {"equation", "reference", "unextractable_page"}:
        return False
    s_norm = re.sub(r"\s+", " ", source_text).strip()
    t_norm = re.sub(r"\s+", " ", target_text).strip()
    # Verbatim equation line such as 'Eq. (1): $...$' is intentionally kept intact
    if re.match(r"^(?:Eqs?\.?|Equation|Formula)\s*\(?\d+[A-Za-z]?\)?\s*[:：]?\s*\$.+\$$", s_norm, re.IGNORECASE):
        return False
    if len(s_norm) < 40 or not t_norm:
        return False
    if s_norm.lower() == t_norm.lower():
        return True
    if tgt_lang.startswith("zh") and src_lang.startswith("en"):
        prof = detect_script_profile(t_norm)
        if prof["cjk_chars"] == 0 and prof["latin_words"] >= 8:
            return True
    if tgt_lang.startswith("en") and src_lang.startswith("zh"):
        prof = detect_script_profile(t_norm)
        if prof["latin_words"] == 0 and prof["cjk_chars"] >= 12:
            return True
    return False


def _compile_inflected_term_regex(phrase: str) -> re.Pattern[str]:
    """Compile case-insensitive word-boundary regex supporting English plural/stem inflections."""
    clean = phrase.strip()
    if not re.search(r"[A-Za-z]", clean):
        return re.compile(re.escape(clean), re.IGNORECASE)
    tokens = [t for t in re.split(r"[\s\-]+", clean) if t]
    if not tokens:
        return re.compile(re.escape(clean), re.IGNORECASE)
    parts: list[str] = []
    for idx, tok in enumerate(tokens):
        is_last = idx == len(tokens) - 1
        if is_last and re.match(r"^[A-Za-z]{3,}$", tok):
            low = tok.lower()
            if low.endswith("ies") and len(low) > 4:
                parts.append(re.escape(tok[:-3]) + r"(?:y|ies)")
            elif low.endswith("y") and len(low) > 3 and low[-2] not in "aeiou":
                parts.append(re.escape(tok[:-1]) + r"(?:y|ies)")
            elif low.endswith(("ses", "xes", "zes", "ches", "shes")) and len(low) > 4:
                parts.append(re.escape(tok[:-2]) + r"(?:es)?")
            elif low.endswith("s") and not low.endswith(("ss", "us", "is")) and len(low) > 3:
                parts.append(re.escape(tok[:-1]) + r"(?:s|es)?")
            else:
                parts.append(re.escape(tok) + r"(?:s|es)?")
        else:
            parts.append(re.escape(tok))
    joined = r"[\s\-]+".join(parts)
    prefix = r"(?<![A-Za-z0-9])" if re.match(r"^[A-Za-z0-9]", clean) else ""
    suffix = r"(?![A-Za-z0-9])" if re.search(r"[A-Za-z0-9]$", clean) else ""
    return re.compile(prefix + joined + suffix, re.IGNORECASE)


def _split_slash_alternatives(term: str) -> list[str]:
    """Split slash-paired glossary entries (e.g., 'baseline LLZO / annealed LLZO') cleanly."""
    t = term.strip()
    if not t:
        return []
    parts = [p.strip() for p in re.split(r"\s*[/／]\s*", t) if p.strip()]
    if len(parts) >= 2 and all(len(p) >= 2 for p in parts):
        if not re.search(r"\d|\^", t):
            return parts
    return [t]


def _target_matches_any(target_text: str, candidates: list[str]) -> bool:
    low_tgt = target_text.lower()
    for cand in candidates:
        c = cand.strip()
        if not c:
            continue
        if c.lower() in low_tgt:
            return True
        bare = re.sub(r"[（(][A-Za-z0-9\-/\s]{1,20}[）)]$", "", c).strip()
        if bare and len(bare) >= 2 and bare.lower() in low_tgt:
            return True
        # Allow chemical/element modifier inserted inside a compound CJK locked term
        # e.g., '单原子 Cu 催化剂' or '单原子铜催化剂' matches locked '单原子催化剂'
        if bare and len(bare) >= 4 and re.fullmatch(r"[\u4e00-\u9fff]+", bare):
            for split_idx in range(2, len(bare) - 1):
                head, tail = bare[:split_idx], bare[split_idx:]
                mod_pat = (
                    rf"{re.escape(head)}\s*"
                    r"(?:[A-Za-z0-9+\-()（）·/]{1,12}|(?![不非无未的])[\u4e00-\u9fff]{1,2})"
                    rf"\s*{re.escape(tail)}"
                )
                if re.search(mod_pat, target_text):
                    return True
    return False


def _extract_review_pids_from_uncertainties(uncertainties: list[Any], valid_pids: set[str]) -> tuple[set[str], set[str]]:
    """Extract segment P### IDs and non-segment scopes flagged with needs_human_review=True."""
    seg_pids: set[str] = set()
    non_seg_scopes: set[str] = set()
    for u in uncertainties or []:
        if isinstance(u, dict):
            needs_rev = u.get("needs_human_review", True)
            if not bool(needs_rev):
                continue
            raw_pid = str(u.get("pid") or u.get("paragraph_id") or u.get("scope") or "general").strip()
            found_pids = [p.upper() for p in re.findall(r"\bP\d{3,4}\b", raw_pid.upper()) if p.upper() in valid_pids]
            if found_pids:
                seg_pids.update(found_pids)
            elif raw_pid and raw_pid.lower() != "scope":
                non_seg_scopes.add(raw_pid)
        elif isinstance(u, str) and u.strip():
            found_pids = [p.upper() for p in re.findall(r"\bP\d{3,4}\b", u.upper()) if p.upper() in valid_pids]
            if found_pids:
                seg_pids.update(found_pids)
            else:
                non_seg_scopes.add("general")
    return seg_pids, non_seg_scopes


def run_parity_audit(
    meta: dict[str, Any],
    glossary_data: dict[str, Any],
    translations: dict[str, dict[str, str]],
    duplicates: list[str],
    part_residues: list[str],
    explicit_missing_pids: list[str] | None = None,
) -> dict[str, Any]:
    """Execute 6-axis deterministic translation fidelity & alignment verification."""
    segments = meta.get("segments") or []
    src_lang = str(meta.get("source_language") or "en-US")
    tgt_lang = str(meta.get("target_language") or "zh-CN")
    locked_terms = glossary_data.get("locked_glossary") or []
    valid_pids = {s["pid"] for s in segments}
    explicit_missing_set = set(explicit_missing_pids or [])

    total_segs = len(segments)
    missing_pids: list[str] = []
    empty_pids: list[str] = []
    untranslated_pids: list[str] = []
    per_segment_map: dict[str, dict[str, Any]] = {}
    manual_review_items: list[dict[str, Any]] = []

    num_total = 0
    num_ok = 0
    unit_total = 0
    unit_ok = 0
    cit_total = 0
    cit_ok = 0
    src_axis_re = POLARITY_4AXIS_ZH if src_lang.startswith("zh") else POLARITY_4AXIS_EN
    tgt_axis_re = POLARITY_4AXIS_ZH if tgt_lang.startswith("zh") else POLARITY_4AXIS_EN
    axis_stats: dict[str, dict[str, Any]] = {
        ax: {"preserved": 0, "detected": 0, "pids": []}
        for ax in ("negation", "restriction", "contrast", "hedge")
    }

    for seg in segments:
        pid = seg["pid"]
        src_txt = seg["text"]
        bkind = seg.get("block_kind", "paragraph")
        tr_entry = translations.get(pid)
        issues: list[str] = []

        if tr_entry is None or pid in explicit_missing_set:
            missing_pids.append(pid)
            issues.append("missing_translation")
            tgt_txt = (tr_entry or {}).get("target_text", "").strip()
        else:
            tgt_txt = tr_entry.get("target_text", "").strip()
            if not tgt_txt:
                empty_pids.append(pid)
                issues.append("empty_translation")
            elif _is_untranslated_copy(src_txt, tgt_txt, bkind, src_lang, tgt_lang):
                untranslated_pids.append(pid)
                issues.append("untranslated_copy_detected")

        if tgt_txt:
            missed_nums: list[str] = []
            for n in seg.get("numbers") or []:
                num_total += 1
                if _number_present_in_target(n, tgt_txt):
                    num_ok += 1
                else:
                    missed_nums.append(n)
            if missed_nums:
                issues.append("missing_numbers:" + ",".join(missed_nums[:6]))

            missed_units: list[str] = []
            for u in seg.get("units") or []:
                unit_total += 1
                if _unit_present_in_target(u, tgt_txt):
                    unit_ok += 1
                else:
                    missed_units.append(u)
            if missed_units:
                issues.append("unit_check:" + ",".join(missed_units[:5]))

            missed_cits: list[str] = []
            for c in seg.get("citations") or []:
                cit_total += 1
                if _citation_present_in_target(c, tgt_txt):
                    cit_ok += 1
                else:
                    missed_cits.append(c)
            if missed_cits:
                issues.append("citation_check:" + ",".join(missed_cits[:5]))

            if bkind not in {"reference", "equation", "unextractable_page"}:
                is_pre_align = tgt_txt.startswith(("\u9884\u5bf9\u9f50\u8bd1\u6587", "Pre-translation alignment"))
                for ax in ("negation", "restriction", "contrast", "hedge"):
                    if src_axis_re[ax].search(src_txt):
                        axis_stats[ax]["detected"] += 1
                        axis_stats[ax]["pids"].append(pid)
                        preserved = bool(tgt_axis_re[ax].search(tgt_txt)) or (
                            is_pre_align and bool(src_axis_re[ax].search(tgt_txt))
                        )
                        if preserved:
                            axis_stats[ax]["preserved"] += 1
                        elif ax in {"negation", "restriction"}:
                            issues.append(f"polarity_{ax}_review")

        if seg.get("anomalies"):
            issues.append("source_anomaly:" + ",".join(seg["anomalies"]))

        if tr_entry and tr_entry.get("uncertainty"):
            manual_review_items.append({
                "pid": pid,
                "category": "translator_flagged_uncertainty",
                "detail": tr_entry["uncertainty"],
            })
            if "translator_flagged_uncertainty" not in issues:
                issues.append("translator_flagged_uncertainty")

        if issues:
            manual_review_items.append({
                "pid": pid,
                "category": "automated_parity_flag",
                "detail": "; ".join(issues),
            })

        per_segment_map[pid] = {
            "pid": pid,
            "status": "PASS" if not issues else "REVIEW",
            "issues": issues,
        }

    # Terminology consistency audit: exclude 0-occurrence source terms from numerator & denominator
    term_checks_total = 0
    term_checks_passed = 0
    term_drifts: list[dict[str, Any]] = []
    term_report_rows: list[dict[str, Any]] = []
    verified_terms: list[str] = []
    unmatched_glossary_terms: list[str] = []

    for term in locked_terms:
        st = term["source_term"]
        tt = term["target_term"]
        src_variants = _split_slash_alternatives(st)
        src_aliases = [str(a).strip() for a in (term.get("source_aliases") or term.get("aliases") or []) if str(a).strip()]
        all_src_forms = list(dict.fromkeys(src_variants + src_aliases))
        tgt_variants = _split_slash_alternatives(tt)
        admitted = list(dict.fromkeys([tt] + tgt_variants + list(term.get("admitted_variants") or [])))
        forbidden = list(term.get("forbidden_variants") or [])
        src_patterns = [_compile_inflected_term_regex(sv) for sv in all_src_forms]
        matched_pids: list[str] = []
        passed_pids: list[str] = []
        drift_pids: list[str] = []

        for seg in segments:
            if seg.get("block_kind") in {"reference", "equation", "unextractable_page"}:
                continue
            matched_idx = [i for i, pat in enumerate(src_patterns) if pat.search(seg["text"])]
            if not matched_idx:
                continue
            pid = seg["pid"]
            matched_pids.append(pid)
            tgt_txt = (translations.get(pid) or {}).get("target_text", "")
            if not tgt_txt:
                continue
            term_checks_total += 1
            forb_hit = next((fv for fv in forbidden if fv and fv in tgt_txt), "")
            if forb_hit:
                drift_pids.append(pid)
                term_drifts.append({
                    "pid": pid,
                    "source_term": st,
                    "expected_target": tt,
                    "issue": f"forbidden_variant_used:{forb_hit}",
                })
                continue
            local_admitted = list(admitted)
            if len(src_variants) == len(tgt_variants) and len(src_variants) > 1 and all(i < len(tgt_variants) for i in matched_idx):
                local_admitted = [tgt_variants[i] for i in matched_idx] + list(term.get("admitted_variants") or [])
            if _target_matches_any(tgt_txt, local_admitted):
                term_checks_passed += 1
                passed_pids.append(pid)
            else:
                drift_pids.append(pid)
                term_drifts.append({
                    "pid": pid,
                    "source_term": st,
                    "expected_target": tt,
                    "issue": "locked_target_term_not_found",
                })

        if matched_pids:
            verified_terms.append(st)
            match_status = "verified" if not drift_pids else "drift"
        else:
            unmatched_glossary_terms.append(st)
            match_status = "unmatched_in_source"

        term_report_rows.append({
            "concept_id": term["concept_id"],
            "source_term": st,
            "target_term": tt,
            "match_status": match_status,
            "occurrences_detected": matched_pids,
            "consistent_count": len(passed_pids),
            "drift_pids": drift_pids,
        })

    for td in term_drifts[:20]:
        manual_review_items.append({
            "pid": td["pid"],
            "category": "terminology_drift",
            "detail": f"{td['source_term']} -> expected '{td['expected_target']}' ({td['issue']})",
        })
        seg_rec = per_segment_map.get(td["pid"])
        if seg_rec is not None:
            seg_rec["status"] = "REVIEW"
            drift_tag = f"terminology_drift:{td['source_term']}"
            if drift_tag not in seg_rec["issues"]:
                seg_rec["issues"].append(drift_tag)

    # Sync review_segment_count with unique pids flagged needs_human_review=True in uncertainties
    unc_seg_pids, unc_non_seg_scopes = _extract_review_pids_from_uncertainties(
        glossary_data.get("uncertainties") or [],
        valid_pids,
    )
    for upid in sorted(unc_seg_pids):
        seg_rec = per_segment_map.get(upid)
        if seg_rec is not None:
            seg_rec["status"] = "REVIEW"
            if "uncertainty_needs_human_review" not in seg_rec["issues"]:
                seg_rec["issues"].append("uncertainty_needs_human_review")

    per_segment = [per_segment_map[s["pid"]] for s in segments]
    review_seg_pids = {r["pid"] for r in per_segment if r["status"] != "PASS"}
    all_review_ids = sorted(review_seg_pids | unc_non_seg_scopes)

    covered = max(0, total_segs - len(missing_pids) - len(empty_pids))
    cov_rate = round(covered / total_segs, 4) if total_segs else 1.0
    if term_checks_total > 0:
        term_rate = round(term_checks_passed / term_checks_total, 4)
    elif locked_terms:
        term_rate = 0.0
    else:
        term_rate = 1.0
    num_rate = round(num_ok / num_total, 4) if num_total else 1.0
    unit_rate = round(unit_ok / unit_total, 4) if unit_total else 1.0
    cit_rate = round(cit_ok / cit_total, 4) if cit_total else 1.0
    pol_ok = sum(v["preserved"] for v in axis_stats.values())
    pol_total = sum(v["detected"] for v in axis_stats.values())
    pol_rate = round(pol_ok / pol_total, 4) if pol_total else 1.0
    pol_locks_count = len(glossary_data.get("polarity_hedge_locklist") or [])
    polarity_axes: dict[str, Any] = {
        ax: {
            "preserved": v["preserved"],
            "detected": v["detected"],
            "rate": round(v["preserved"] / v["detected"], 4) if v["detected"] else 1.0,
        }
        for ax, v in axis_stats.items()
    }
    polarity_axes["polarity_locks_recorded"] = pol_locks_count

    return {
        "paragraph_total": total_segs,
        "paragraph_covered": covered,
        "coverage_rate": cov_rate,
        "missing_pids": missing_pids,
        "duplicate_pids": duplicates,
        "empty_pids": empty_pids,
        "untranslated_pids": untranslated_pids,
        "forbidden_residue_hits": part_residues,
        "locked_term_count": len(locked_terms),
        "verified_term_count": len(verified_terms),
        "verified_terms": verified_terms,
        "unmatched_term_count": len(unmatched_glossary_terms),
        "unmatched_glossary_terms": unmatched_glossary_terms,
        "term_checks_total": term_checks_total,
        "term_checks_passed": term_checks_passed,
        "term_consistency_rate": term_rate,
        "term_drifts": term_drifts[:30],
        "term_report_rows": term_report_rows,
        "numeric_checks": {"passed": num_ok, "total": num_total, "rate": num_rate},
        "unit_checks": {"passed": unit_ok, "total": unit_total, "rate": unit_rate},
        "citation_checks": {"passed": cit_ok, "total": cit_total, "rate": cit_rate},
        "polarity_checks": {"passed": pol_ok, "total": pol_total, "rate": pol_rate},
        "polarity_axes": polarity_axes,
        "pass_segment_count": sum(1 for s in per_segment if s["status"] == "PASS"),
        "review_segment_count": len(all_review_ids),
        "review_pids": all_review_ids,
        "per_segment": per_segment,
        "manual_review_items": manual_review_items[:60],
    }
