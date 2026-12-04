---
name: pdf-column-doctor
description: |
  把双栏/多栏科研 PDF 解析成可复核的结构化结果：按版面几何恢复阅读顺序
  （不串栏、不错行、跨栏跨页续接显式标记），页眉页脚与正文分离，标题/摘要/
  章节层级/图表题注/参考文献逐项识别，每个结论携带页码与块 id 证据并支持
  离线重放审计；提取不到的部分如实标注 uncertainty，绝不靠猜补齐。
---

# 文献文档解析（pdf-column-doctor）

## 用途

围绕「文献文档解析」的四个核心问题交付可核验的结果：

| 考察点 | 本 Skill 的做法 |
|---|---|
| 提得全 | 覆盖账目（diagnosis.accounting）：原始提取的每一行必须落入正文/页眉/页脚/不确定之一，缺失行数与字符覆盖率写进报告 |
| 排得对 | 行级 bbox → 检测双栏（x 流 + 几何）→ 全宽块切分纵向区带 → 栏内按 y 排序；跨栏/跨页续接（句末无标点 + 下块小写开头）显式链接 |
| 拆得清 | 标题（页 1 最大字号）、摘要（Abstract 标题后继）、编号章节（`^\d+(\.\d+)*`）、图表题注（`Figure N:`）、参考文献（References 后 `[N]` 项）逐块分类 |
| 核得回 | 每块携带 `pNN-bMM` id + 页码 + bbox + 栏位；full_text 每段前缀 `[p01-b04]`；16 项审计全部离线可重放（extraction.txt ↔ blocks.json ↔ result.json 三方互证） |

## 调用方式

```bash
python scripts/run_all.py --input <input-dir> --work <work-dir> --out <output-dir> \
    [--built-at 2026-01-01T00:00:00Z] [--no-backend]
```

输入目录（`/input`）应包含：

| 文件 | 必需 | 说明 |
|---|---|---|
| `case.json` | 是 | 案例元数据：`case_id`、`output_contract`（字段名列表或映射） |
| `task.md` | 否 | 任务说明 |
| `*.pdf` | 是 | 待解析 PDF；随包白名单要求以 `.pdf.txt` 形式提交时运行时自动还原真名 |

输出目录（`/app/output`）：

| 文件 | 内容 |
|---|---|
| `result.json` | 契约结果：case_id + output_contract 全部字段 + status + uncertainty + sources |
| `report.md` | 人类可读解析报告（阅读顺序正文 + 题注 + 参考文献 + 覆盖账目） |
| `blocks.json` | 全部块的证据层：id/page/bbox/band/kind/col/续接链接 |
| `extraction.txt` | 后端原始行级提取（审计重放的地面真值） |
| `diagnosis.json` | 栏位判定、band 分离、覆盖账目、续接清单 |
| `buildinfo.json` | 后端名+版本、页数、块数、built_at、pdf/extraction 哈希 |
| `qa-report.json` | 16 项审计逐项结果 |
| `SHA256SUMS` | 产物哈希（随包以 SHA256SUMS.txt 提交） |

## 提取后端探测顺序

`pdfminer.six`（layout 模式，行级 bbox，最佳）→ `pdftotext -bbox`（bbox 模式）
→ `pdftotext` 纯文本 → `pypdf`（plain 模式）。layout/bbox 模式启用几何阅读
顺序；plain 模式退化为绘制顺序，**必须**在 uncertainty 里声明顺序未经验证。
无任何后端时 status=partial 且全部契约字段标 unreported——绝不编造。

## 异常处理

- 加密/损坏 PDF：后端抛错 → 记录到 diagnosis.backend_attempts，status=partial
- 无文字层扫描页：0 行提取 → uncertainty 标注页码，绝不 OCR 猜测
- 未知契约字段：fill_contract 标 "unreported for this run"，不编造
- 结果 status 只有 success / partial 两种，与 uncertainty 一致性由 STATUS_HONEST 审计强制

## 自查

```bash
python scripts/selfcheck.py --input examples/demo-case/input   # 15/15 篡改负例
python src/reproduce.py                                        # 11 项包级体检
python scripts/baseline.py                                     # 朴素对照（2 项失败）
```
