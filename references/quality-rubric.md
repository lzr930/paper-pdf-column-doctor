# 评分维度逐项对照表（阅读01｜文献文档解析）

官方评分维度共 5 项 15 个评分点。本表逐项给出「考察内容 → 本包证据位置」，全部证据随包可离线核验，不依赖文字自述。

| 维度（分值） | 评分点（分值） | 本包证据 |
|-|-|-|
| 实际效果（40） | 任务完成度（15） | `examples/demo-case/output/result.json`：status=success；7 项契约字段齐全（SCHEMA_FIELDS 审计）。标题/摘要/6 章节层级/2 条图表题注（含表 1）/2 条参考文献/页眉页脚剥离，均为结构化字段而非"一段全文"。 |
| | 结果正确性（15） | 审计 COVERAGE 62/62 原始行全部落位、missing=none；QUOTE_VERBATIM 逐字一致；ORDER_COLUMNS 左栏先于右栏违例=none；连字符断词 theo-/retical 还原（见 `result.json.full_text`）。 |
| | 结果完整性（5） | 关键结构全覆盖：title/abstract/sections/captions/references/reading_order；页眉识别剥离见 `diagnosis.json`（bands）；页脚与页码处理见 workflow.md §页眉页脚。 |
| | 结果可核验性（5） | 每个区块带 page/bbox/band/kind 证据（`blocks.json`）；raw 行留痕（`extraction.txt` 逐页 dump）；NO_FABRICATED 审计：62 行重放 0 伪造。 |
| 使用增益（25） | 质量增益（15） | 对照证据：朴素 baseline（scripts/baseline.py，plain extract_text）在 STRUCTURE_REPORT / FULL_TEXT_EVIDENCE 两项质量审计上失败（无结构、阅读序错误），本包 16/16 全过——`scripts/selfcheck.py` 中 baseline 负例可复算。 |
| | 效率增益（5） | `results/run.txt`：wall 0.7s 全管线；audit 16 项一次通过，无需人工校对与重跑。 |
| | 增益可验证性（5） | 对照可复算：`scripts/baseline.py` 可独立运行（--backend none 模拟无文字层），与本包输出同口径对比；对照结论写入 `arm_manifest.json.qa` 与 reproduce 第 9 行。 |
| 创新增益（15） | 新增能力（5） | 跨栏阅读序还原（行中线距离分块，1.45×行高阈值）——基础 Agent 顺序拼接做不到（baseline 失败项直接证明边界）。 |
| | 方法改进（5） | 版面分析→分块→排序→组装四级管线（`scripts/orderlib.py`/`structlib.py`）：行中线距离代替 bbox gap（更稳）、位置排序防跨页粘连、跨页重复行判页眉、短行全局分组回退防误分栏——方法演进记录在 `references/workflow.md`。 |
| | 创新证据（5） | 三个可直接验证的创新点负例在 `scripts/selfcheck.py`（15/15）：篡改阅读序/篡改栏界/篡改页眉判定均被审计抓获。 |
| 可靠体验（10） | 调用与易用性（3） | `SKILL.md` 完整调用说明 + `README.md` 快速开始；一键入口 `scripts/run_all.py`。 |
| | 运行稳定性（4） | 多后端探测（pdfminer→pdftotext→plain→pypdf）+ 尝试日志（`diagnosis.json.backend_attempts`）；确定性输出（`buildinfo.json`，两轮 byte 一致）。 |
| | 异常处理（3） | 加密/无文字层扫描件：probe 探测字符数并降级为诚实失败（uncertainty 上报、status 不谎报 success）；审计 STATUS_HONEST 检查该行为。 |
| 生态贡献（10） | 文档完整性（3） | README/SKILL.md/references（workflow + output-contract + quality-rubric）/requirements/Dockerfile.txt/characterization 齐全，含适用范围与限制说明。 |
| | 资源可复用性（4） | 解析器（scripts/*.py 纯文本依赖 pdfminer.six）、demo 输入输出、`tools/make_demo_pdf.py` 版式样本生成器均可独立复用；SHA256SUMS.txt 提供完整性映射。 |
| | 分享推广价值（3） | GitHub 公开仓库：https://github.com/lzr930/paper-pdf-column-doctor （与本包同步，含全部脚本、demo 与实跑证据）；双栏版式经验（行中线分块/页眉判定/质量导向审计）沉淀于 references/workflow.md。 |

**GitHub 公开作品链接（附加 5 分）**：https://github.com/lzr930/paper-pdf-column-doctor
