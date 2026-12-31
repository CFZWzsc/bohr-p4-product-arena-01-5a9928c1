# -*- coding: utf-8 -*-
"""Domain data structures, regex inventories, and work-file conventions for academic bilingual translation."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

SKILL_NAME = "academic-bilingual-weaver"
WORK_PREFIX = "bt4_"

# Work directory filenames (all strictly scoped under bt4_* namespace)
WORK_MANIFEST_NAME = "bt4_toc_manifest.md"
WORK_META_NAME = "bt4_pipeline_meta.json"
WORK_CHUNK_PATTERN = "bt4_src_chunk_{idx:02d}.md"
WORK_ENRICHMENT_NAME = "bt4_enrichment.json"
WORK_ENRICHMENT_MD = "bt4_enrichment.md"
WORK_GLOSSARY_NAME = "bt4_glossary_audit.json"
WORK_EVIDENCE_NAME = "bt4_evidence_notes.json"
WORK_PART_GLOB = "bt4_bilingual_part_*.md"
WORK_QA_NAME = "bt4_qa_metrics.json"

# Output directory companion filenames
OUT_RESULT_JSON = "result.json"
OUT_BILINGUAL_MD = "bilingual-translation.md"
OUT_GLOSSARY_CSV = "terminology-glossary.csv"
OUT_GLOSSARY_JSON = "glossary.json"
OUT_QA_REPORT_MD = "translation-qa-report.md"

# Byte budgets
MAX_SRC_CHUNK_BYTES = 6800
HARD_SRC_CHUNK_CAP = 8500
MAX_MANIFEST_BYTES = 7300
MAX_RESULT_JSON_BYTES = 18800
MIN_RESULT_JSON_BYTES = 120

# Forbidden residues that must never appear in final deliverables
FORBIDDEN_RESIDUE_TOKENS: tuple[str, ...] = (
    "\u3010\u5f85\u7cbe\u8bd1\u951a\u70b9\u3011",
    "baseline_scaffold",
    "No defect-driven entries",
    '"c11_state":"fallback"',
    '"c11_state": "fallback"',
    "O:\\1_SocietyProject",
    "o:\\1_SocietyProject",
    "C:\\Users\\",
)

PLACEHOLDER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\[(?:TBD|TODO|UNTRANSLATED|OMITTED|PLACEHOLDER)\]", re.IGNORECASE),
    re.compile(r"\b(?:TODO|FIXME)\s*[:：]"),
    re.compile(r"\u3010(?:\u5f85\u8bd1|\u5f85\u8865\u5145|\u7565|\u5f85\u7cbe\u8bd1[^\u3011]*)\u3011"),
    re.compile(r"<\s*(?:insert|translate|placeholder)[^>]{0,40}>", re.IGNORECASE),
)

# Quantitative, formula, unit, citation, and polarity extraction patterns
NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?:[<>≤≥≈~±]\s*)?"
    r"-?\d+(?:,\d{3})*(?:\.\d+)?"
    r"(?:\s*[×xX]\s*10(?:\^?\{?-?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|[eE][+-]?\d+)?"
    r"(?:\s*%)?"
    r"(?![A-Za-z0-9_])"
)

SI_UNIT_RE = re.compile(
    r"(?<![A-Za-z])"
    r"(?:"
    r"(?:kDa|MDa|Da|mOsm|mmol|µmol|μmol|umol|nmol|pmol|mol|kg|mg|µg|μg|ug|ng|pg|km|cm|mm|µm|μm|um|nm|pm|"
    r"kPa|MPa|GPa|Pa|mmHg|bar|atm|mbar|mL|µL|μL|uL|nL|dL|kHz|MHz|GHz|THz|Hz|"
    r"mV|µV|μV|uV|kV|mA|µA|μA|uA|nA|mW|µW|μW|uW|kW|MW|GW|mS|µS|μS|uS|eV|keV|MeV|GeV|kJ|MJ|kcal|cal|"
    r"ms|µs|μs|us|ns|ps|fs|min|hr|rpm|ppm|ppb|wt%|vol%|mol%|°C|℃|Ω|kΩ|MΩ|Ohm|ohms|S/m|m/s|km/h)"
    r"(?:(?:/|·|\*|\^-?\d+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)[A-Za-z0-9°µμ\-^⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]*|\s+cm2|\s+cm\^2)*"
    r"|(?:(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹]\s)|(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹]))(?:K|h|s)(?![A-Za-z])"
    r"|(?:g|h|s|m|L)(?:[⁻⁺][⁰¹²³⁴⁵⁶⁷⁸⁹]+|\^-\d+)"
    r")"
    r"(?![A-Za-z])"
)

INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)([^$\n]{1,200}?)(?<!\$)\$(?!\$)")
DISPLAY_MATH_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\begin\{equation\*?\}(.+?)\\end\{equation\*?\}", re.DOTALL)

# Strict verbatim ASCII cross-reference pattern (balanced parentheses so '(Eq. 1)' yields 'Eq. 1')
ASCII_XREF_RE = re.compile(
    r"\b(?:Supplementary\s+(?:Figs?\.?|Figures?|Tables?|Notes?)|"
    r"Figs?\.?|Figures?|Tables?|Tabs?\.?|Eqs?\.?|Equations?)\s*"
    r"(?:\(\s*S?\d+[A-Za-z]?\s*\)|S?\d+[A-Za-z]?)(?![0-9A-Za-z])",
    re.IGNORECASE,
)

EQ_LABEL_RE = re.compile(
    r"\b(?:Eqs?\.?|Equations?|Formula)\s*(?:\(\s*\d+[A-Za-z]?\s*\)|\d+[A-Za-z]?)"
    r"|(?:\u516c\u5f0f|\u5f0f)\s*(?:\(\s*\d+[A-Za-z]?\s*\)|\d+[A-Za-z]?)",
    re.IGNORECASE,
)

CITATION_RE = re.compile(
    r"\[\d+(?:\s*[-–—,]\s*\d+)*\]"
    r"|\((?:[A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|and\s+[A-Z][A-Za-z\-]+|&\s+[A-Z][A-Za-z\-]+))?,?\s*(?:19|20)\d{2}[a-z]?(?:;\s*)?)+\)"
    r"|\b(?:Supplementary\s+(?:Figs?\.?|Figures?|Tables?|Notes?)|Figs?\.?|Figures?|Tables?|Tabs?\.?|Eqs?\.?|Equations?)\s*"
    r"(?:\(\s*S?\d+[A-Za-z]?\s*\)|S?\d+[A-Za-z]?)(?![0-9A-Za-z])"
    r"|(?:\u56fe|\u8868|\u9644\u56fe|\u9644\u8868|\u516c\u5f0f|\u5f0f)\s*(?:\(\s*S?\d+[A-Za-z]?\s*\)|S?\d+[A-Za-z]?)(?![0-9A-Za-z])",
    re.IGNORECASE,
)

EN_POLARITY_RE = re.compile(
    r"\b(?:not\s+significantly|no\s+significant|did\s+not|does\s+not|do\s+not|cannot|can\s+not|"
    r"failed\s+to|unable\s+to|neither|nor|never|none|nothing|without|absence\s+of|lack\s+of|"
    r"except(?:\s+for|\s+when)?|unless|only\s+if|only\s+when|only\s+occurs\s+when|exclusively|hardly|rarely|scarcely|"
    r"nevertheless|nonetheless|however|whereas|although|though|despite|in\s+contrast|"
    r"suggests?|indicates?|appears?\s+to|may|might|could|potentially|preliminary|tentative|"
    r"not\s+necessarily|at\s+most|at\s+least|no\s+longer|no\s+more\s+than)\b",
    re.IGNORECASE,
)

ZH_POLARITY_RE = re.compile(
    r"(?:\u65e0\u7edf\u8ba1\u5b66?\u663e\u8457|\u5e76\u672a|\u672a\u80fd|\u672a\u89c1|\u672a\u53d1\u73b0|\u672a\u68c0\u6d4b\u5230|\u4e0d\u663e\u8457|\u4e0d\u5b58\u5728|\u4e0d\u4f1a|\u65e0\u6cd5|\u4e0d\u80fd|\u7f3a\u4e4f|\u7f3a\u5931|"
    r"\u9664\u975e|\u9664\u4e86|\u4ec5\u5f53|\u53ea\u6709\u5728|\u552f\u6709|\u65e2\u4e0d|\u4e5f\u4e0d|\u5e76\u975e|\u800c\u975e|"
    r"\u7136\u800c|\u4f46\u662f|\u5c3d\u7ba1|\u867d\u7136|\u76f8\u53cd|\u800c|\u63d0\u793a|\u53ef\u80fd|\u4f3c\u4e4e|\u521d\u6b65|\u5c1a\u672a|\u4e0d\u4e00\u5b9a|\u81f3\u591a|\u81f3\u5c11)"
)

EN_STRONG_NEGATION_RE = re.compile(
    r"\b(?:not\s+significantly|no\s+significant|did\s+not|does\s+not|do\s+not|cannot|can\s+not|"
    r"failed\s+to|unable\s+to|neither|never|without|absence\s+of|lack\s+of|except|unless|only\s+if|only\s+when|only\s+occurs\s+when|no\s+evidence|not\s+observed)\b",
    re.IGNORECASE,
)

ZH_STRONG_NEGATION_RE = re.compile(
    r"(?:\u65e0|\u672a|\u4e0d|\u975e|\u6ca1\u6709|\u7f3a\u4e4f|\u7f3a\u5931|\u9664\u975e|\u9664\u4e86|\u4ec5\u5f53|\u4ec5\u5728|\u53ea\u6709|\u5c1a\u65e0|\u5e76\u672a|\u672a\u80fd|\u65e0\u6cd5|\u4e0d\u5b58\u5728|\u5426)"
)

# Structured 4-axis logical/polarity inventories (negation, restriction, contrast, hedge)
POLARITY_4AXIS_EN: dict[str, re.Pattern[str]] = {
    "negation": re.compile(
        r"\b(?:not\s+significantly|no\s+significant|did\s+not|does\s+not|do\s+not|cannot|can\s+not|"
        r"failed\s+to|unable\s+to|neither|nor|never|without|absence\s+of|lack\s+of|"
        r"no\s+evidence|not\s+observed|negligible)\b",
        re.IGNORECASE,
    ),
    "restriction": re.compile(
        r"\b(?:only\s+if|only\s+when|only\s+occurs\s+when|unless|except(?:\s+for|\s+when)?|"
        r"exclusively|at\s+most|at\s+least|no\s+more\s+than|no\s+longer)\b",
        re.IGNORECASE,
    ),
    "contrast": re.compile(
        r"\b(?:however|whereas|in\s+contrast|although|though|despite|nevertheless|nonetheless|rather\s+than)\b",
        re.IGNORECASE,
    ),
    "hedge": re.compile(
        r"\b(?:suggests?|indicates?|appears?\s+to|may|might|could|potentially|preliminary|tentative|not\s+necessarily)\b",
        re.IGNORECASE,
    ),
}

POLARITY_4AXIS_ZH: dict[str, re.Pattern[str]] = {
    "negation": re.compile(
        r"(?:\u65e0|\u672a|\u4e0d|\u975e|\u6ca1\u6709|\u7f3a\u4e4f|\u7f3a\u5931|\u5e76\u672a|\u672a\u80fd|\u65e0\u6cd5|\u4e0d\u5b58\u5728|\u53ef\u5ffd\u7565|\u5fae\u4e4e\u5176\u5fae)"
    ),
    "restriction": re.compile(
        r"(?:\u4ec5\u5f53|\u4ec5\u5728|\u4ec5|\u53ea\u6709|\u552f\u6709|\u9664\u975e|\u9664\u4e86|\u9664.{0,10}\u5916|\u81f3\u591a|\u81f3\u5c11|\u4e0d\u518d|\u4e0d\u8d85\u8fc7)"
    ),
    "contrast": re.compile(
        r"(?:\u7136\u800c|\u800c|\u76f8\u6bd4\u4e4b\u4e0b|\u76f8\u53cd|\u4e0e.{0,14}\u76f8\u53cd|\u76f8\u5bf9|\u76f8\u8f83|\u4e0e.{0,14}\u76f8\u6bd4|\u4e0e\u4e4b\u5bf9\u7167|\u53cd\u89c2|\u53cd\u4e4b|\u5c3d\u7ba1|\u867d\u7136|\u4f46\u662f|\u4f46|\u800c\u975e|\u800c\u4e0d\u662f)"
    ),
    "hedge": re.compile(
        r"(?:\u63d0\u793a|\u8868\u660e|\u53ef\u80fd|\u4f3c\u4e4e|\u521d\u6b65|\u6f5c\u5728|\u503e\u5411\u4e8e|\u672a\u5fc5|\u4e0d\u4e00\u5b9a)"
    ),
}

SOURCE_BOUNDARY_RE = re.compile(
    r"(?:raster\s+schematic|without\s+numerical\s+axis|incomplete\s+citation|volume\s+and\s+page\s+numbers\s+omitted|"
    r"pages?\s+omitted|bitmap\s+only|illegible\s+figure|no\s+selectable\s+text)",
    re.IGNORECASE,
)

ACRONYM_DEF_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-]{2,}(?:\s+[A-Za-z][A-Za-z0-9\-]{1,}){1,5})\s*\(([A-Z][A-Z0-9\-]{1,10})\)")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")


@dataclass
class SegmentRecord:
    pid: str
    source_file: str
    page: int | None
    section_path: str
    block_kind: str
    text: str
    char_count: int = 0
    numbers: list[str] = field(default_factory=list)
    units: list[str] = field(default_factory=list)
    formulas: list[str] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    polarity_hedges: list[str] = field(default_factory=list)
    has_strong_negation: bool = False
    anomalies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContractFieldSpec:
    name: str
    declared_type: str = "string"
    expected_path: str = ""
    description: str = ""
    required: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GlossaryRecord:
    concept_id: str
    source_term: str
    target_term: str
    domain: str = "general_science"
    domain_rationale: str = ""
    occurrences: list[str] = field(default_factory=list)
    admitted_variants: list[str] = field(default_factory=list)
    forbidden_variants: list[str] = field(default_factory=list)
    source_aliases: list[str] = field(default_factory=list)
    acronym: str = ""
    status: str = "preferred"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_script_profile(text: str) -> dict[str, Any]:
    cjk_cnt = len(CJK_CHAR_RE.findall(text))
    lat_words = len(LATIN_WORD_RE.findall(text))
    total = max(1, cjk_cnt + lat_words)
    cjk_ratio = cjk_cnt / total
    if cjk_ratio >= 0.45:
        dominant = "zh"
    elif cjk_ratio <= 0.12:
        dominant = "en"
    else:
        dominant = "mixed"
    return {
        "dominant": dominant,
        "cjk_chars": cjk_cnt,
        "latin_words": lat_words,
        "cjk_ratio": round(cjk_ratio, 4),
    }


def strip_forbidden_residues(text: str) -> tuple[str, list[str]]:
    """Remove forbidden residue tokens deterministically and report any hits."""
    hits: list[str] = []
    cleaned = text
    for tok in FORBIDDEN_RESIDUE_TOKENS:
        if tok in cleaned:
            hits.append(tok)
            cleaned = cleaned.replace(tok, "")
    return cleaned, hits


def scan_forbidden_residues(text: str) -> list[str]:
    hits: list[str] = []
    for tok in FORBIDDEN_RESIDUE_TOKENS:
        if tok in text:
            hits.append(tok)
    for pat in PLACEHOLDER_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(m.group(0))
    return hits
