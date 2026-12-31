# -*- coding: utf-8 -*-
"""Self-contained isolated smoke test verifying Turn-1 standalone complete, lossless fallback, and 4 blind-judge fixes."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .chunk_harvester import run_extract
from .output_stitcher import run_finalize
from .parity_checker import _citation_present_in_target
from .schema_types import (
    CJK_CHAR_RE,
    MAX_MANIFEST_BYTES,
    MAX_RESULT_JSON_BYTES,
    MIN_RESULT_JSON_BYTES,
    OUT_BILINGUAL_MD,
    OUT_GLOSSARY_CSV,
    OUT_GLOSSARY_JSON,
    OUT_QA_REPORT_MD,
    OUT_RESULT_JSON,
    WORK_ENRICHMENT_NAME,
    WORK_MANIFEST_NAME,
    scan_forbidden_residues,
)

DEMO_SOURCE_MD = """# Reversible Proton-Conducting Metal-Organic Frameworks at Sub-Zero Temperatures

## Abstract

Metal-organic frameworks (MOFs) exhibiting anhydrous proton conductivity have attracted broad interest for solid-state electrochemical membranes [1, 2]. However, proton transport did not remain stable below 253 K in earlier sulfonated analogues, and conductivity failed to exceed $1.2 \\times 10^{-4}$ S/m unless auxiliary imidazole guests were retained (Fig. 1).

## 1. Results and Discussion

Measured under dry nitrogen at 243 K and 101.3 kPa, the Zr-based UiO-66-NH2 membrane reached a conductivity of 2.8 mS/cm (p = 0.004, 95% CI [2.4, 3.2]), which suggests a Grotthuss-dominated hopping pathway rather than vehicle diffusion [3]. Table 1 summarizes activation energies across three humidity regimes (Eq. 1).

| Membrane Variant | Temperature (K) | Conductivity (mS/cm) | Activation Energy (eV) |
| :--- | ---: | ---: | ---: |
| UiO-66-NH2 (dry) | 243 | 2.8 | 0.24 |
| Sulfonated Control | 243 | 0.12 | 0.58 |

Fig. 1. Arrhenius plot of anhydrous proton conductivity from 233 K to 313 K showing no significant hysteresis across 50 thermal cycles.
"""


def run_builtin_selftest() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="bt4_selftest_") as td:
        root = Path(td)
        in_dir = root / "input"
        wk_dir = root / "work"
        out_dir = root / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        wk_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        case_payload = {
            "case_id": "selftest_mof_proton",
            "source_language": "en-US",
            "target_language": "zh-CN",
            "task_instruction": "Translate the scientific excerpt into formal Chinese with locked terminology and paragraph alignment.",
            "output_contract": {
                "bilingual_file": {"type": "path", "path": "/app/output/bilingual-translation.md"},
                "glossary_file": {"type": "path", "path": "/app/output/terminology-glossary.csv"},
                "qa_report_file": {"type": "path", "path": "/app/output/translation-qa-report.md"},
                "summary": "string",
                "claims": "array",
                "evidence": "array",
                "uncertainties": "array",
                "qa_metrics": "object",
            },
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Translate all paragraphs 1:1 into Chinese with locked domain terminology.\n", encoding="utf-8")
        (in_dir / "paper_excerpt.md").write_text(DEMO_SOURCE_MD, encoding="utf-8")

        # Test A: Turn-1 standalone complete
        t1 = run_extract(in_dir, wk_dir, out_dir)
        assert t1["ok"] is True
        assert t1["status"] == "answered"
        assert t1["paragraph_count"] >= 7
        assert (wk_dir / WORK_MANIFEST_NAME).is_file()
        assert len((wk_dir / WORK_MANIFEST_NAME).read_bytes()) <= MAX_MANIFEST_BYTES
        t1_res_raw = (out_dir / OUT_RESULT_JSON).read_text(encoding="utf-8")
        t1_res = json.loads(t1_res_raw)
        assert t1_res["status"] == "answered"
        assert not scan_forbidden_residues(t1_res_raw)
        assert (out_dir / OUT_GLOSSARY_JSON).is_file()

        # Test B: Lossless finalize --autofix with missing AND corrupt enrichment JSON
        fb_missing = run_finalize(in_dir, wk_dir, out_dir, autofix=True)
        assert fb_missing["ok"] is True and fb_missing["status"] == "answered" and fb_missing["fallback_preserved"] is True
        assert (out_dir / OUT_RESULT_JSON).read_text(encoding="utf-8") == t1_res_raw

        (wk_dir / WORK_ENRICHMENT_NAME).write_text("{bad json", encoding="utf-8")
        fb_corrupt = run_finalize(in_dir, wk_dir, out_dir, autofix=True)
        assert fb_corrupt["ok"] is True and fb_corrupt["status"] == "answered" and fb_corrupt["fallback_preserved"] is True
        assert (out_dir / OUT_RESULT_JSON).read_text(encoding="utf-8") == t1_res_raw

        # Verify strict verbatim Fig./Table/Eq. guard rejects localized Chinese substitutes
        assert _citation_present_in_target("Fig. 1", "如 Fig. 1 所示") is True
        assert _citation_present_in_target("Fig. 1", "如图 1 所示") is False
        assert _citation_present_in_target("Table 1", "表 1 汇总了数据") is False
        assert _citation_present_in_target("Eq. 1", "（公式 1）") is False

        # Test C: Full enrichment merge with verbatim ASCII Fig. 1 / Table 1 / Eq. 1
        enrichment_obj = {
            "direction": "en-US->zh-CN",
            "register": "formal Chinese scientific journal style",
            "strategy": "锁定电化学与框架术语，严格保留数值、SI单位、引文、ASCII原样 Fig./Table/Eq. 编号与否定极性。",
            "locked_glossary": [
                {"concept_id": "T01", "source_term": "metal-organic frameworks", "target_term": "金属有机框架", "domain": "materials_chemistry", "domain_rationale": "IUPAC标准译名"},
                {"concept_id": "T02", "source_term": "anhydrous proton conductivity", "target_term": "无水质子电导率", "domain": "electrochemistry", "domain_rationale": "区分无水与含水传导"},
                {"concept_id": "T03", "source_term": "activation energy", "target_term": "活化能", "domain": "physical_chemistry", "domain_rationale": "动力学能垒标准术语"},
                {"concept_id": "T04", "source_term": "unmatched_phantom_term", "target_term": "零出现测试项", "domain": "test", "domain_rationale": "验证零出现术语剔除分母"},
            ],
            "polarity_locks": [
                {"pid": "P003", "src_cue": "did not remain stable / failed to exceed / unless", "tgt_cue": "未能保持稳定 / 未能超过 / 除非"},
                {"pid": "P005", "src_cue": "suggests", "tgt_cue": "提示"},
                {"pid": "P007", "src_cue": "no significant hysteresis", "tgt_cue": "无显著滞后"},
            ],
            "verbatim_quotes": [
                {"pid": "P005", "loc": "paper_excerpt.md:p.1:P005", "quote": "reached a conductivity of 2.8 mS/cm (p = 0.004, 95% CI [2.4, 3.2])"},
            ],
            "uncertainties": [
                {"pid": "P007", "issue": "Arrhenius 图原图未随文附带，需核对 Fig. 1 原始曲线。", "handling": "已保留 Fig. 1 编号并标记待复核。", "needs_human_review": True},
            ],
        }
        (wk_dir / WORK_ENRICHMENT_NAME).write_text(json.dumps(enrichment_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        meta = json.loads((wk_dir / "bt4_pipeline_meta.json").read_text(encoding="utf-8"))
        sample_targets = [
            "零下温度下可逆质子传导金属有机框架",
            "摘要",
            "具有无水质子电导率的金属有机框架（MOFs）在固态电化学膜领域引起了广泛关注 [1, 2]。然而，早期磺化类似物中的质子传输在 253 K 以下未能保持稳定，且除非保留辅助咪唑客体分子，否则其电导率未能超过 $1.2 \\times 10^{-4}$ S/m（Fig. 1）。",
            "1. 结果与讨论",
            "在 243 K 和 101.3 kPa 干燥氮气条件下测得，锆基 UiO-66-NH2 膜的电导率达到 2.8 mS/cm（p = 0.004，95% CI [2.4, 3.2]），这提示其传导机制以 Grotthuss 跳跃通道为主，而非载体扩散机制 [3]。Table 1 汇总了三种湿度条件下的活化能（Eq. 1）。",
            "| 膜变体 | 温度 (K) | 电导率 (mS/cm) | 活化能 (eV) |\n| :--- | ---: | ---: | ---: |\n| UiO-66-NH2（干燥） | 243 | 2.8 | 0.24 |\n| 磺化对照组 | 243 | 0.12 | 0.58 |",
            "Fig. 1. 233 K 至 313 K 区间无水质子电导率的 Arrhenius 曲线，显示在 50 次热循环中无显著滞后。",
        ]
        part_lines: list[str] = []
        for idx, seg in enumerate(meta["segments"]):
            tgt = sample_targets[idx] if idx < len(sample_targets) else f"学术译文段落 {seg['pid']}。"
            part_lines.append(f"### [{seg['pid']}]\nTarget: {tgt}\nNote: Locked glossary, verbatim Fig./Table/Eq., and numeric/polarity parity verified.\n")
        (wk_dir / "bt4_bilingual_part_01.md").write_text("\n".join(part_lines), encoding="utf-8")

        t3 = run_finalize(in_dir, wk_dir, out_dir, autofix=True)
        res_p = out_dir / OUT_RESULT_JSON
        assert res_p.is_file()
        raw_res = res_p.read_text(encoding="utf-8")
        res_bytes = len(raw_res.encode("utf-8"))
        assert MIN_RESULT_JSON_BYTES <= res_bytes <= MAX_RESULT_JSON_BYTES
        res_obj = json.loads(raw_res)
        assert res_obj["status"] == "answered"
        assert not scan_forbidden_residues(raw_res)
        assert CJK_CHAR_RE.search(res_obj["summary"])
        assert res_obj["qa_metrics"]["citation_conservation_rate"] == 1.0
        assert res_obj["qa_metrics"]["unmatched_term_count"] == 1
        assert res_obj["qa_metrics"]["review_segment_count"] >= 1
        assert all("paragraph_id" in e and "source_id" in e and "pid" in e for e in res_obj["evidence"])
        assert all(len(e["locator"]) <= 64 for e in res_obj["evidence"])
        assert (out_dir / OUT_BILINGUAL_MD).is_file()
        assert (out_dir / OUT_GLOSSARY_CSV).is_file()
        assert (out_dir / OUT_GLOSSARY_JSON).is_file()
        assert (out_dir / OUT_QA_REPORT_MD).is_file()

        return {
            "ok": True,
            "selftest": "passed",
            "status": res_obj["status"],
            "result_bytes": res_bytes,
            "paragraphs_covered": t3["paragraphs_covered"],
            "term_consistency_rate": t3["term_consistency_rate"],
            "citation_conservation_rate": t3["citation_conservation_rate"],
            "review_segment_count": t3["review_segment_count"],
        }
