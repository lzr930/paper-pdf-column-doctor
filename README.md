# pdf-column-doctor — 阅读01｜文献文档解析

> 公开仓库：https://github.com/lzr930/paper-pdf-column-doctor （与本包同步，评审无需登录即可查看全部脚本、demo 与实跑证据）。
> 评分维度逐项对照表：`references/quality-rubric.md`；输出契约：`references/output-contract.md`。

双栏/多栏科研 PDF → 可复核结构化结果。方向：**多栏阅读顺序与文字提取**，
附「核得回」证据层（页码 + 块 id + bbox 三重定位，离线重放审计）。

## 一分钟上手

```bash
python scripts/run_all.py --input examples/demo-case/input \
    --work .t/work --out .t/out --built-at 2026-12-04T00:00:00Z
# 输出 .t/out/{result.json, report.md, blocks.json, ...}
```

demo 输入是一份手工构造的 2 页双栏 PDF（纯 ASCII，见
`tools/make_demo_pdf.py`）：跨栏摘要、编号章节、表格、图题注、参考文献、
重复页眉页脚、跨页悬空句、行尾连字符断词——每个特性对应管线的一个能力点。

## 管线

```
discover → probe → extract → order → structure → assemble → audit
```

| 步骤 | 模块 | 关键行为 |
|---|---|---|
| discover | run_all | 找 case.json/task.md/PDF；`.pdf.txt` 自动还原 |
| probe | pdflib | pdfminer → pdftotext(bbox) → pdftotext(plain) → pypdf；记录版本与尝试日志 |
| extract | pdflib | 行级文本 + bbox + 字号（layout 模式） |
| order | orderlib | 位置排序 → 行中线距离分块 → 重复行判页眉 → 双栏检测 → 区带阅读顺序 → 续接链接 |
| structure | structlib | 标题/摘要/章节/题注/参考文献分类（纯文本证据，不猜） |
| assemble | run_all | result.json 契约字段填充（未知字段标 unreported）+ report.md |
| audit | pdfaudit | 16 项离线重放检查，篡改任何产物都会 FAIL |

## 审计项（16）

SCHEMA_FIELDS / NO_FABRICATED / COVERAGE / ORDER_COMPLETE / ORDER_COLUMNS /
BAND_SEPARATION / EVIDENCE_BIND / QUOTE_VERBATIM / CAPTIONS_KEPT /
REFS_LOCATED / NO_TEXT_LAYER_MARKED / CONTINUATION_LINKS / BLOCK_EVIDENCE /
STRUCTURE_REPORT / FULL_TEXT_EVIDENCE / STATUS_HONEST

- NO_FABRICATED：每个块的每一行都能在 extraction.txt 里逐字找到
- COVERAGE：extraction.txt 的每一行都落入某个块（无静默丢失）
- QUOTE_VERBATIM：result 里的标题/摘要/题注/参考文献引用逐字重放
- 结构性检查全部可离线执行（不需要 PDF 后端）

## 与朴素提取器的对照

`scripts/baseline.py` 用 pdfminer 默认 extract_text（绘制顺序、无分栏、
无证据层、无结构、无 uncertainty）跑同一案例：2 个块、失败
STRUCTURE_REPORT 与 FULL_TEXT_EVIDENCE 两项审计——正文里没有一句可以回指
原文的话，阅读顺序是绘制顺序而非版面顺序。

## 复现

- `results/run.txt`：一次真实运行的完整日志（exit 0）
- `--built-at` 固定后两次运行逐字节一致（reproduce 的 rerun 行验证）
- 无后端路径：`--no-backend`，status=partial、字段 unreported、零编造

## 限制

- plain 模式（无坐标后端）阅读顺序未经验证，如实标注
- 扫描版 PDF（无文字层）不做 OCR 猜测，标注页码后由人工接管
- 阈值（栏宽 0.6、行距 1.45×、页眉带 0.92H）按典型学术版式整定，
  非常规版式（如边注占半页）会退化为保守分组并在 uncertainty 中说明
