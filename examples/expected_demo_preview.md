# Illustrative Example Output Preview (Demo Only — Not a Formal Test Output)

This file illustrates the expected CLI invocation and output structure when running `academic-bilingual-weaver` on `examples/demo-case/`.

## 1. CLI Invocation Sequence

```bash
# Step 1: Harvest source, pack bt4_toc_manifest.md + chunks, and emit complete status="answered" baseline
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py run \
  --input examples/demo-case --work /app/work --out /app/output

# Step 2: Agent reads /app/work/bt4_toc_manifest.md (and chunks if needed), then writes:
#   - /app/work/bt4_enrichment.json (<= 9,500 B)
#   - /app/work/bt4_bilingual_part_01.md (<= 9,500 B)

# Step 3: Losslessly merge deliverables, run 6-axis QA audit, emit final status="answered" result.json
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix \
  --input examples/demo-case --work /app/work --out /app/output
```

## 2. Sample Paragraph-Aligned Excerpt (`bilingual-translation.md`)

### [P003] (sample_excerpt.md:p.1:P003) — `PASS`
- **Locator**: `sample_excerpt.md:p.1:P003` | **Kind**: `abstract`

**Source (Verbatim):**
Single-cluster ruthenium catalysts anchored on nitrogen-doped carbon (Ru-NC) have emerged as promising electrocatalysts for the alkaline hydrogen evolution reaction (HER) [1, 2]. However, unmodified Ru nanoparticles did not sustain low overpotential beyond 100 h at 10 mA/cm^2, and turnover frequency failed to exceed $4.6 \text{ s}^{-1}$ unless compressive lattice strain exceeded 1.8% (Fig. 1).

**Target (Academic Translation):**
锚定于氮掺杂碳上的单团簇钌催化剂（Ru-NC）已成为碱性析氢反应（HER）极具潜力的电催化剂 [1, 2]。然而，未改性的钌纳米颗粒在 10 mA/cm^2 下未能于超过 100 h 后维持低过电位，且除非压缩晶格应变超过 1.8%，否则其转换频率未能超过 $4.6 \text{ s}^{-1}$（Fig. 1）。

**Translation Basis:** Locked seed glossary (`hydrogen evolution reaction` -> `析氢反应`, `overpotential` -> `过电位`); preserved exact negation/conditional polarity (`did not sustain`, `failed to exceed`, `unless`), verbatim ASCII `Fig. 1`, and LaTeX expression.

## 3. Sample Turn-4 Stdout Receipt

```json
{"ok": true, "status": "answered", "case_id": "demo_cryo_catalyst_excerpt", "result_bytes": 6980, "paragraphs_covered": "7/7", "term_consistency_rate": 1.0, "residue_hits": 0, "next_action": "DONE_STOP_NOW"}
```
