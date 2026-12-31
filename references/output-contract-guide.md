# Working Schemas, Deliverables & Parity Audit Specification

## Contents
1. Working Directory Namespace (`/app/work/bt4_*`)
2. Step-2 Enrichment Schema: `/app/work/bt4_enrichment.json`
3. Step-2 Bilingual Part Schema: `/app/work/bt4_bilingual_part_NN.md`
4. Output Artifacts (`/app/output/*`)
5. Automated 6-Axis Parity Metrics

---

## 1. Working Directory Namespace (`/app/work/bt4_*`)
All intermediate files live strictly under `/app/work/` with the `bt4_` prefix:
- `/app/work/bt4_toc_manifest.md` — Step-1 navigation brief (`<= 7.3 KB`) embedding parsed `output_contract`, full `seed_glossary` details, and verbatim `P001..PNNN` segments directly when compact (`inline_source_complete: true`), or listing chunk files when longer.
- `/app/work/bt4_pipeline_meta.json` — Step-1 structured inventory of segments `P001..PNNN`, source files, detected direction, and normalized `output_contract` descriptors.
- `/app/work/bt4_src_chunk_01.md` .. `bt4_src_chunk_KK.md` — Step-1 untruncated source chunks (`<= 6.8 KB` soft target, hard cap `8.5 KB`).
- `/app/work/bt4_enrichment.json` — Step-2 structured terminology lock, Chinese summary (for `zh-CN` targets), polarity anchors, verbatim quotes, domain claims, and uncertainties (`<= 6,500 B` target, `<= 8,500 B` hard cap).
- `/app/work/bt4_bilingual_part_01.md` .. `bt4_bilingual_part_KK.md` — Step-2 complete 1:1 academic segment translations (`<= 9,500 B` per file).
- `/app/work/bt4_qa_metrics.json` — Machine-readable 6-axis QA verification log.

## 2. Step-2 Enrichment Schema: `/app/work/bt4_enrichment.json`
Keep each write `<= 9,500 B`:
- `direction` (e.g., `"en-US->zh-CN"`) or `source_language` / `target_language`
- `register` (string), `strategy` (concise string), and `summary` (concise Chinese summary when `target_language == "zh-CN"`)
- `locked_glossary` (array of `{"src", "tgt", "note"}` or full objects with `concept_id`, `source_term`, `target_term`, `domain_rationale`, `admitted_variants`, `forbidden_variants`, `source_aliases`) — include only terms appearing in the source text
- `preserved_invariants` (array of strings such as `Fig. 1`, `Table 1`, `Eq. (1)`, `298 K`)
- `polarity_locks` (array of `{"pid", "src_cue", "tgt_cue"}`)
- `verbatim_quotes` (`{"pid", "loc": "file:p.1:P003", "quote"}` without ellipsis), `domain_claims` (`{"pid", "claim", "quote"}`), `uncertainties` (`{"pid", "issue", "handling", "needs_human_review"}`)

## 3. Step-2 Bilingual Part Schema: `/app/work/bt4_bilingual_part_NN.md`
Every source segment ID `P001..PNNN` appears once across `bt4_bilingual_part_*.md` (`<= 9,500 B` per file) using:
```markdown
### [P001]
Target: <Full academic translation of P001 preserving ASCII Fig./Table/Eq. labels verbatim>
Note: <Brief terminology/locator/polarity rationale>
```
Optional field when a source anomaly or ambiguous term exists:
```markdown
Uncertainty: <Exact issue and recommended human verification point>
```
Because Step 3 stitches the verbatim source from `/app/work/bt4_pipeline_meta.json`, omitting redundant source copies inside `bt4_bilingual_part_NN.md` keeps each write compact (`<= 9,500 B`) and prevents transcription errors.

## 4. Output Artifacts (`/app/output/*`)
Both Step 1 (`run`) and Step 3 (`finalize --autofix`) emit a complete `status="answered"` artifact bundle:
1. `/app/output/result.json`:
   - `"status": "answered"`, byte size strictly `120..19,500 B`.
   - Orders `"case_id"`, `"status"`, and 100% of declared `output_contract` fields first as non-null structured values; uses Chinese `summary` for `zh-CN` targets, compact `file:p.1:P003` locators, and `"pid"` + `"paragraph_id"` + `"source_id"` on `evidence` and `claims[*].evidence`.
   - Any contract entry with `type == "path"` is automatically materialized under `/app/output/`.
2. `/app/output/bilingual-translation.md`: Complete 1:1 aligned document pairing verbatim source, academic target, compact locator, rationale, and segment parity badge (`PASS` / `REVIEW`).
3. `/app/output/terminology-glossary.csv` & `/app/output/glossary.json`: Locked bilingual glossary separating source-verified terms from 0-occurrence terms.
4. `/app/output/translation-qa-report.md`: Executive 6-axis scorecard, terminology audit table, polarity locklist, and synchronized manual-review checklist.

## 5. Automated 6-Axis Parity Metrics
`python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input /input --work /app/work --out /app/output` computes six deterministic metrics across `P001..PNNN`:
1. **Paragraph Coverage**: `covered / total`, checking missing IDs, duplicates, empty blocks, untranslated copy-paste, and forbidden placeholders.
2. **Terminology Consistency**: Checks every occurrence of every source-verified `source_term` (plus aliases) against its `target_term` and excludes 0-occurrence terms (`unmatched_glossary_terms`) from both numerator and denominator.
3. **Numeric Conservation**: Verifies exact numbers, decimals, scientific notation (including Unicode superscripts), confidence intervals, and percentages.
4. **SI Unit & Symbol Conservation**: Checks physical units including `Ohm`/`Ω`, `mS/cm`, `µmol`, `g⁻¹`, `h⁻¹`, `°C`/`℃`, and `K`.
5. **Verbatim Citation & Cross-Reference Conservation**: Strictly verifies verbatim ASCII `Fig.` / `Figure` / `Table` / `Eq.` tokens (never accepting localized `图`/`表`/`式` substitutes), bracket citations `[1, 2]`, and author-year references.
6. **Negation & Polarity Retention + Synchronized Review Count**: Verifies strong negation/restriction polarity retention and synchronizes `review_segment_count` with both auto-QA flags and unique `pid`s marked `needs_human_review: true` in `uncertainties`.
