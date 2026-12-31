# Academic Bilingual Weaver — 可核验科研文献双语翻译 Skill 提交说明

## 一、好任务：科研文献翻译的四个核心痛点

通用大语言模型在直接翻译真实科研论文（尤其是跨页、含表格/公式/引用与复杂限定条件的长文献）时，经常出现四类高代价失误：

1. **术语漂移**：同一核心科学概念在标题、摘要、正文方法段、图注与结论中译法前后不一；即便在提示词里写了术语表，缺乏执行期检查仍容易漏改或混用同义译名。
2. **长文漏段与错位**：面对多页 PDF、双栏折行断词或超长正文，单轮长输出容易触发截断、跳段、合并段落或概括改写，破坏原文与译文的逐段回溯能力。
3. **逻辑极性与定量失真**：科研句中的否定词、限定条件与认知谨慎词（如 `not significantly`、`failed to`、`only if`、`unless`、`suggests`）一旦被误译为肯定或过度断言，以及数字、有效位数、SI 单位、公式编号和文献引文发生错漏，会直接扭曲科学结论。
4. **残缺材料隐性脑补**：当真实 PDF 出现扫描页无文字层、OCR 噪声、图片公式或混杂语种时，基础流程往往含糊带过甚至编造内容，缺少明确的人工复核接管坐标。

本作品围绕“术语稳、段落全、关系准、可核验”四个目标，构建了一个不依赖预制答案、纯文本轻量可复用、以分轮协作与确定性六维核验为核心的科研文献双语翻译 Skill（`academic-bilingual-weaver`）。

---

## 二、好作品：分轮清洁室架构与可执行闭环

### 1. 架构设计（首轮完备的三步确定性协作流程）

本 Skill 将“确定性文档解析、首轮完备基线生成与六维核验”交给纯 Python 工具链（`/skills/weekly-skill/scripts/run_skill.py` + `scripts/lingua_forge/`），将“概念术语锁定与高水准学术精译”交给 Agent 在受控字节预算内高效完成：

- **第 1 步（`run` 首轮确定性抽取与完备基线生成，`extract` 为兼容别名）**：
  - 自动读取 `/input/case.json`、`/input/task.md` 及全部真实文献（支持 `.pdf`、`.md`、`.txt`、`.html`、`.xml`、`.docx`、`.tex`、`.csv`/`.tsv`、`.json`；PDF 采用 `try/except ImportError` 保护的 `pypdf` / `pdfplumber` / `pdftotext` / `fitz` / 标准库流解码多级回退，并在无文字层页面检测可选 OCR 回退与残缺标注）。
  - 修复跨行软连字符，识别标题、摘要、正文、Markdown 表格、LaTeX 公式、图表题注、脚注与参考文献，赋予唯一段号 `P001..PNNN` 及紧凑定位（`file:p.1:P003`）。
  - 自动提取数值、SI 单位、公式、引文与 ASCII `Fig./Table/Eq.` 标记、强否定/限定词及候选术语，生成紧凑清单 `/app/work/bt4_toc_manifest.md`（`<= 4.2 KB`，短文直接内联全部原文段，长文按 `<= 3.4 KB` 切分为 `/app/work/bt4_src_chunk_NN.md`），并**立即产出终态可交付的 `/app/output/result.json`（`status="answered"`）与全套伴随文件**（`bilingual-translation.md`、`terminology-glossary.csv`、`glossary.json`、`translation-qa-report.md` 及契约路径文件）。
- **第 2 步（`bt4_enrichment.json` + `bt4_bilingual_part_NN.md` 术语锁定与 1:1 学术精译）**：
  - Agent 阅读 `/app/work/bt4_toc_manifest.md`（长文同步批量读取分块），并行写入 `/app/work/bt4_enrichment.json`（`<= 9.5 KB`，锁定全文统一术语、中文总结、极性锚点、逐字无省略引证、可核验结论与真实边界）及 `/app/work/bt4_bilingual_part_NN.md`（每片 `<= 9.5 KB`，完整覆盖 `P001..PNNN`，并在中文译文中原样保留 ASCII 编号 `Fig. 1`、`Table 1`、`Eq. (1)`）。
- **第 3 步（`finalize --autofix` 无损合并、六维严格核验与终态交付）**：
  - 当第 2 步增强文件有效时，自动拼装 1:1 学术双语对照文档、更新术语表 CSV/JSON 与 QA 审计报告；若增强文件缺失、为空或 JSON 损坏，**无损保留首轮完备基线并正常退出（exit 0）**。
  - 执行六维严格核验：段落 1:1 覆盖率、仅计入原文命中术语的术语一致率（零出现术语单列 `unmatched_glossary_terms` 并从分母剔除）、数值守恒率、SI 单位守恒率、引文及 ASCII `Fig./Table/Eq.` 原样守恒率、强否定极性保留率，并将 `review_segment_count` 与 `uncertainties` 中 `needs_human_review: true` 的唯一段号严格同步。
  - 输出契约字段前置的 `/app/output/result.json`（`status="answered"`，`120..19,500 B`，目标语为 `zh-CN` 时输出中文 `summary`，`evidence` 与 `claims[*].evidence` 同时提供 `pid`、`paragraph_id`、`source_id` 与紧凑 `locator`）。

### 2. 运行依赖与异常处置

- **零强外部依赖**：核心模块仅依赖 Python 3.10+ 标准库；所有可选 PDF 解析库均包裹在 `try/except ImportError` 中，确保在精简容器与完整科研镜像中均能稳定运行；主入口双层异常保护，保证非阻塞退出与结构化回退。
- **异常与残缺输入策略**：面对扫描件无文字层、OCR 噪声、编码异常或非标准契约格式，工具自动记录精确页码/段号异常标记并列入人工复核清单，既不伪造数据也不因局部缺损导致整篇任务崩溃。

---

## 三、好效果：可复现验证与对比优势

本作品严格遵守平台评测规范，不编造正式测试集分数；三道正式案例的实际对照增益由平台在统一白板与同口径条件下运行产生。在工程可核验层面，作品提供独立内置自检（`python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py --selftest`）与 `examples/demo-case/` 最小可复现示例，体现以下相对基础 Agent 的确定性能力增量：

| 对比维度 | 基础 Agent 单轮直译常见短板 | 本 Skill（`academic-bilingual-weaver`）确定性保障 |
| :--- | :--- | :--- |
| **术语一致性** | 长文跨章节/表头/图注易发生同词异译 | 第 2 步 `bt4_enrichment.json` 锁定概念词表 + 第 3 步 `finalize --autofix` 剔除零出现项并逐段回查一致率 |
| **段落完整性** | 长文易漏译、合并段落或触发输出截断 | 第 1 步 `run` 内联/分块索引 `P001..PNNN` + 第 2 步 `bt4_bilingual_part_NN.md`（`<=9.5KB`）+ 第 3 步 100% 覆盖审计 |
| **定量与逻辑保真** | 易漏数字/单位/引文或误改否定与谨慎语气 | 第 1 步自动标注高风险守恒锚点 + 第 3 步六维核验（含 ASCII `Fig./Table/Eq.` 原样核验）与 `PASS/REVIEW` 标记 |
| **溯源与可复用性** | 缺少统一结构化产出与人工复核接管位 | 标准输出 `bilingual-translation.md`、`terminology-glossary.csv`、`glossary.json`、`translation-qa-report.md` 及契约前置 `result.json` |
