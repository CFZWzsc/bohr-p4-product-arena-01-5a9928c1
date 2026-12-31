# Scientific Translation & Fidelity Standards

## Contents
1. Concept-Centered Terminology Locking (ISO 1087 / ISO 30042)
2. Quantitative, Formula, SI Unit & Citation Conservation
3. Negation, Conditionality & Epistemic Hedging Fidelity
4. Coreference Disambiguation & Academic Register
5. Handling Degraded, Scanned, or Mixed-Language Sources

---

## 1. Concept-Centered Terminology Locking (ISO 1087 / ISO 30042)
- **Concept unity**: Assign exactly one preferred target equivalent (`target_term`) per unique scientific concept (`concept_id`) and enforce that exact rendering across titles, abstracts, prose paragraphs, table headers, figure captions, equations, and conclusions.
- **Homonym splitting**: If one lexical surface form denotes distinct scientific concepts in different sections (e.g., *resolution* as optical spatial resolution `空间分辨率` vs. chemical chiral resolution `手性拆分`), register two separate `concept_id` records with explicit `domain_rationale` and paragraph scopes.
- **Acronym discipline**: On first occurrence in the manuscript, render full target term followed by the original Latin acronym in full-width parentheses, e.g., `单细胞 RNA 测序（scRNA-seq）`. Subsequent occurrences may retain the acronym consistently with source style.
- **Seed glossary precedence**: When `/input/` supplies a case glossary (in `case.json` or `.csv`/`.tsv`/`.json`), treat its term mappings as mandatory overrides unless an explicit typographical conflict is documented in `uncertainties`.

## 2. Quantitative, Formula, SI Unit & Citation Conservation
- **Exact numeric parity**: Never round, silently re-scale, or drop confidence intervals, exact $p$-values (`p = 0.004`, never collapse to vague prose), sample sizes (`n = 48`), or uncertainty ranges (`12.4 ± 0.8`).
- **SI units & symbols**: Preserve international SI symbols (`kPa`, `µm`, `mM`, `°C`, `K`, `eV`, `mol·L^-1`) and mathematical symbols (`α`, `β`, `ΔG`, `η`). Do not convert metric units to imperial or alter exponent signs.
- **Formulas & equation numbering**: Retain inline `$...$` and display `$$...$$` LaTeX expressions verbatim. Keep equation labels (`Eq. 1`, `Eq. (1)`), figure labels (`Fig. 1`, `Fig. 1a`, `Figure 1`), table labels (`Table 1`, `Table 2`), and bracket/author-year citations (`[1, 2]`, `[3–5]`, `(Smith et al., 2024)`) **verbatim in ASCII** inside Chinese translations (never replace `Fig. 1` with `图 1`, `Table 1` with `表 1`, or `Eq. (1)` with `式 (1)`).
- **Markdown tables**: Translate header labels and text cells cell-by-cell while preserving column count, pipe syntax (`|`), alignment rows, and numeric cells.

## 3. Negation, Conditionality & Epistemic Hedging Fidelity
- **Hard polarity locks**: Never invert or soften negation and restriction operators:
  - `not significantly different` -> `无统计学显著差异` (never `略有差异`)
  - `failed to observe` / `did not exhibit` -> `未观察到` / `未表现出`
  - `only if` / `unless` / `except when` -> `仅当` / `除非` / `除……情形外`
  - `neither A nor B` -> `既非 A 亦非 B`
- **Epistemic hedging conservation**: Academic hedging marks inferential boundaries (Hyland epistemic stance). Preserve cautious modality faithfully:
  - `suggests` / `indicates` / `is associated with` -> `提示` / `表明` / `与……相关` (never inflate to `证明` or `决定`)
  - `may` / `might` / `potentially` -> `可能` / `潜在地`
  - `preliminary` / `under linear assumptions` -> `初步` / `在线性假设条件下`

## 4. Coreference Disambiguation & Academic Register
- Resolve ambiguous English pronouns (`it`, `this`, `the former`, `these variants`) to their explicit scientific antecedent when target syntax would otherwise create ambiguity, noting the resolution briefly in `**Note:**`.
- Write concise, objective, peer-reviewed academic prose; avoid colloquialisms, filler phrasing, and summary-style compression that drops clauses.

## 5. Handling Degraded, Scanned, or Mixed-Language Sources
- **Missing PDF text layer (`scanned_page_no_text`)**: Do not invent unread paragraphs. State the exact file name and page number requiring visual/OCR takeover in `Uncertainty:` and `bt4_enrichment.json -> uncertainties`.
- **OCR-recovered spans (`ocr_recovered`) or garbled glyphs (`garbled_glyphs`)**: Translate all recoverable clauses faithfully and explicitly flag uncertain symbols, broken equations, or illegible table cells for human verification.
- **Image-only tables/equations or unparseable references**: Preserve exact reference numbering and caption anchors, explicitly note non-text visual objects, and avoid extrapolating unprinted numerical values.
- **Mixed-language passages**: Preserve embedded proper nouns, gene/protein symbols, chemical IUPAC codes, and software identifiers while translating surrounding academic discourse consistently into the requested target language.
