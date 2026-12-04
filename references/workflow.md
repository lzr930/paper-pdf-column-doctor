# 工作流：从 PDF 到可复核结构

## 1. 发现与探测（discover → probe）

- `discover` 在输入目录找 `case.json`（必需）、`task.md`、PDF（`.pdf` 或
  随包 `.pdf.txt` 形式自动还原运行时真名）。
- `probe` 按序尝试后端并记录每次尝试（成功与否、错误信息）到
  `diagnosis.backend_attempts`——即使全部失败也能看出试过什么。

## 2. 提取（extract）

layout 模式下每行携带：text、bbox `[x0,y0,x1,y1]`（1 位小数）、font_size。
行是后续一切的地基；**没有任何字符在这一步被改写**（连空格规范化都保留
原始行于 `raw_lines`）。

## 3. 顺序恢复（order）

1. **band 分离**：顶部带（y > 0.92H）且文本跨页重复的行 → 页眉；底部带
   （y1 < 60pt）→ 页脚；页 1 独有的顶部行（如标题）保留在正文。
2. **位置排序**：行按 `(-y1, x0)` 排序——绘制顺序不是阅读顺序。
3. **分块**：相邻行满足「行中线距离 < 1.45×max(行高, 9pt) 且 x 区间重叠
   > -6pt」时并入同块；行中线距离比 bbox gap 稳健（不因字号差异粘连）。
4. **栏位判定**：块宽 > 0.6×可用宽 → full；完全在页中线左/右 → left/right；
   双侧各 ≥2 块 → two-column。
5. **阅读顺序**：full 块按 y 切分纵向区带；带内左栏自上而下、再右栏。
6. **续接链接**：前块句末无终结标点且后块以小写开头 →
   `continuation_to`（跨栏/跨页续接），记录而不合并。

## 4. 结构识别（structure）

纯文本形状证据：`^\d+(\.\d+)*\s` → 编号章节；`^(Abstract|References|…)$`
→ 特殊标题；`^(Figure|Table|…)\s*\d+\s*:` → 题注（要求冒号，避免
"Table 1 lists..." 这类正文误判）；页 1 最大字号块 → 标题；Abstract 标题
后继块 → 摘要；References 标题后的 `[N]` 块 → 参考文献条目。

## 5. 组装与审计（assemble → audit）

- result.json：case_id + output_contract 逐字段填充；未知字段一律
  "unreported for this run"，绝不编造。
- full_text：阅读顺序 + 每段 `[pNN-bMM]` 证据前缀。
- 审计 16 项全部离线：extraction.txt（地面真值）↔ blocks.json（证据层）↔
  result.json（结论）三方互证；任何一方被篡改都会 FAIL（见 selfcheck）。
