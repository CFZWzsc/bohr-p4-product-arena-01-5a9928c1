# Illustrative Demo Task — Scientific Literature Bilingual Translation

Translate `sample_excerpt.md` from English (`en-US`) into formal peer-reviewed Chinese (`zh-CN`).

Requirements:
1. Lock core electrocatalysis terminology across title, abstract, body, table headers, and figure caption, honoring the seed glossary in `case.json`.
2. Preserve 1:1 paragraph alignment (`P001..PNNN`) with zero skipped sentences or placeholder text.
3. Conserve all numerical values, confidence intervals, SI units, LaTeX formulas, citation markers, and negation/hedging polarity.
4. Emit `/app/output/result.json`, `/app/output/bilingual-translation.md`, `/app/output/terminology-glossary.csv`, and `/app/output/translation-qa-report.md`.
