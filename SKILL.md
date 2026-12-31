---
name: academic-bilingual-weaver
description: Performs verifiable, terminology-locked, paragraph-aligned bilingual translation of scientific literature via a Turn-1-complete 4-step workflow (4-6 turns total) with strict verbatim cross-reference, quantitative, formula, and 4-axis polarity auditing.
---

# Academic Bilingual Weaver — Fast 4-Step Execution Protocol

Produces publication-grade, 1:1 paragraph-aligned bilingual translations of scientific manuscripts (PDF, Markdown, HTML, XML, DOCX, LaTeX, JSON, CSV/TXT) with locked terminology, numeric/SI/formula conservation, verbatim ASCII cross-references, and 4-axis polarity fidelity.

## Fast 4-Step Execution Protocol (Target 4–6 Turns Total)

| Turn | Action | Target | Budget |
| :--- | :--- | :--- | :--- |
| **Turn 1** | **Immediate first command** | `run_skill.py run --input /input --work /app/work --out /app/output` | 1 CLI call |
| **Turn 2** | **One read only** | `/app/work/bt4_toc_manifest.md` (contract, seed glossary & inline text) | 1 read |
| **Turn 3** | **One parallel write** | `/app/work/bt4_bilingual_part_01.md` + `/app/work/bt4_enrichment.json` | `<= 10,500 B` each |
| **Turn 4** | **Finalize & STOP** | `run_skill.py finalize --autofix --input /input --work /app/work --out /app/output` | Stop immediately |

### Step 1 — Immediate First Action (`run_skill.py run`)
Run immediately after reading `SKILL.md` — skip inspecting `/input/*`, `SUBMISSION.md`, `references/*`, or `/skills/weekly-skill/scripts/*` (`run` loads all sources, `output_contract`, and `seed_glossary` into `/app/work/bt4_toc_manifest.md` and writes complete `status="answered"` `/app/output/` deliverables):
```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py run --input /input --work /app/work --out /app/output
```
- `extract` is accepted as an alias for `run`.

### Step 2 — One Read (`/app/work/bt4_toc_manifest.md`)
Read **ONLY** `/app/work/bt4_toc_manifest.md` (`<= 7,300 B`, loads untruncated in one read) for `output_contract`, `Seed Glossary` (or `NONE`), template, and inline `P001..PNNN`.
- When `inline_source_complete: true`, inline paragraphs are 100% verbatim — skip other `/app/work/*`, `/input/*`, `/skills/weekly-skill/scripts/*`, or `/app/output/result.json`, and go straight to Step 3. (Read `/app/work/bt4_src_chunk_NN.md` only if `false`.)

### Step 3 — One Parallel Write (`bt4_bilingual_part_01.md` + `bt4_enrichment.json`)
Write BOTH `/app/work/bt4_bilingual_part_01.md` and `/app/work/bt4_enrichment.json` in ONE parallel turn immediately after reading `bt4_toc_manifest.md` (concise JSON; any file `<= 10,500 B` is accepted immediately — NEVER spend a turn trimming or rewriting once written; run Step 4 `finalize --autofix` on the very next turn!).
- The inline source paragraphs in `bt4_toc_manifest.md` are already exact UTF-8 — skip inspecting `/input/*` or running pre-finalize quote-check scripts; `finalize --autofix` validates all quotes automatically!

**(A) `/app/work/bt4_bilingual_part_01.md` (`<= 10,500 B` per part)** — 1:1 translation for EVERY `P001..PNNN`:
```markdown
### [P001]
Target: <Academic translation preserving locked terms, tables, numbers, SI units, LaTeX math, citations, verbatim ASCII Fig./Table/Eq., and 4-axis polarity.>
Note: <Concise line citing locked terms, anaphora resolution, or polarity/reference anchors.>
```
- `Target:` natively supports multi-line blocks (including full Markdown tables starting on the line after `Target:` up to `Note:` or the next `### [PNNN]`) — skip inspecting `/skills/weekly-skill/scripts/*` or `/app/work/*.json`; write both Step-3 files immediately! Omit source echoes.

**(B) `/app/work/bt4_enrichment.json` (`<= 10,500 B`)** — copy-ready template:
```json
{
  "direction": "en-US->zh-CN",
  "register": "formal academic",
  "strategy": "Concise domain translation strategy.",
  "summary": "中文交付总结（目标语为 zh-CN 时填写，简述覆盖段数、术语锁定与六维核验结果）。",
  "locked_glossary": [
    {"src": "solid-state electrolyte", "tgt": "固态电解质", "note": "全篇统一译名"}
  ],
  "preserved_invariants": ["Fig. 1", "Table 1", "Eq. 1", "298 K"],
  "polarity_locks": [
    {"pid": "P003", "src_cue": "no significant difference / without", "tgt_cue": "未检测到显著差异 / 未经..."}
  ],
  "verbatim_quotes": [
    {"pid": "P003", "loc": "paper.md:p.1:P003", "quote": "Exact verbatim substring (no ellipsis)"}
  ],
  "domain_claims": [
    {"pid": "P002", "claim": "Concise claim (include both compared rows/clauses).", "quote": "Exact verbatim substring"}
  ],
  "uncertainties": [
    {"pid": "P005", "issue": "Log genuine boundaries only", "handling": "How handled", "needs_human_review": false}
  ]
}
```
- **Enrichment Depth Caps (`<= 10,500 B`, write ONCE)**: `locked_glossary <= 14` (single exact phrases only, no `"A / B"`, `note <= 25 chars`, source terms only); `domain_claims <= 8` (both compared clauses); `verbatim_quotes <= 10` (no ellipsis); `preserved_invariants <= 12`; `polarity_locks <= 8`; `uncertainties <= 5` (`needs_human_review: true` only for genuine review items).
- **Mandatory Fidelity Rules**:
  - **Verbatim ASCII `Fig.` / `Table` / `Eq.`**: Keep `Fig. 1`, `Fig. 1a`, `Figure 1`, `Table 1`, `Eq. 1`, `Eq. (1)` **verbatim in ASCII** in Chinese translations (`如 Fig. 1 与 Table 1 所示`、`（Eq. 1）`). **Never** convert to `图 1` / `表 1` / `式 (1)`.
  - **Precision, Contiguous Terms & Anaphora**: Never expand shortened nouns (`retention` -> `保持率`, NOT `容量保持率`); keep locked CJK terms contiguous (`Single-Atom Cu Catalysts -> Cu 单原子催化剂`, NOT `单原子 Cu 催化剂`); resolve anaphora in `Note:` (`This stability -> P005 60 h stability`).
  - **Seed Glossary & 4-Axis Polarity**: Honor `/input` seed glossaries (aliases & forbidden_variants); introduce acronyms on first mention (`固态电解质（SSE）`); preserve numbers, CIs, $p$-values, SI units, LaTeX math, tables, citations, and 4 polarity axes (`negation`, `restriction`, `contrast`, `hedge`). No placeholders (`TODO`/`[TBD]`) or fabricated text.

### Step 4 — Finalize Immediately & Stop (`run_skill.py finalize --autofix`)
Call finalization **immediately** after Step 3 — skip pre-finalize checks (`finalize --autofix` validates JSON, quotes, contract, and 6 axes automatically, preserving Step-1 outputs losslessly if invalid):
```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input /input --work /app/work --out /app/output
```
- Stdout returns `"contract_verified": true`, `"all_companions_written": true`, `"residue_hits": 0`, `"next_action": "DONE_STOP_NOW — ..."`. **STOP IMMEDIATELY** with **zero** follow-up tool calls.

## Deliverables in `/app/output/` (Namespace `/app/work/bt4_*`)
1. `/app/output/result.json` — `status: "answered"`, `120..19,500 B`, Byte-0 contract keys, Chinese `summary` (`zh-CN`), compact `file:p.1:P003` locators, `"pid"` + `"paragraph_id"` + `"source_id"` on evidence.
2. `/app/output/bilingual-translation.md` (clean target manuscript when separate `bilingual-alignment.md` exists, else 1:1 aligned), `terminology-glossary.csv`, `glossary.json`, `translation-qa-report.md`.
