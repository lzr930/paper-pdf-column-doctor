# PDF 解析报告（pdf-column-doctor）

case_id: `reading01-demo-two-column` | status: `pending-audit` | backend: `pdfminer.six`

## 标题（证据 p01-b01）

> Reading Order Recovery for Two-Column Scientific PDFs

## 摘要（证据 p01-b04）

> We present a layout-aware extraction pipeline that recovers the reading order of two-column scientific PDFs. Blocks are grouped into full-width bands and columns; repeated header and footer bands are separated from the body; every retained block keeps a page number and a bounding box so each statement can be traced back to its origin. On a two-page mixed-layout article the pipeline accounts for 100 percent of extracted characters and never interleaves columns. Missing pieces, such as pages without a text layer, are reported as uncertainty instead of being guessed.

## 正文（按阅读顺序，含跨栏/跨页续接标记）

# [p01-b01] Reading Order Recovery for Two-Column Scientific PDFs

[p01-b02] A. Curator, B. Verifier and C. Auditor

## [p01-b03] Abstract

[p01-b04] We present a layout-aware extraction pipeline that recovers the reading order of two-column scientific PDFs. Blocks are grouped into full-width bands and columns; repeated header and footer bands are separated from the body; every retained block keeps a page number and a bounding box so each statement can be traced back to its origin. On a two-page mixed-layout article the pipeline accounts for 100 percent of extracted characters and never interleaves columns. Missing pieces, such as pages without a text layer, are reported as uncertainty instead of being guessed.

## [p01-b05] 1 Introduction

[p01-b06] ->p01-b07 Scientific papers are usually typeset in two columns. A naive

[p01-b07] ->p01-b08 extractor concatenates text in draw order or visual order and

[p01-b08] produces sentences that splice the two columns together.

[p01-b09] ->p01-b10 Downstream tasks such as translation, question answering and

[p01-b10] ->p01-b11 knowledge extraction then read broken sentences. The first

[p01-b11] step of reliable parsing is therefore a correct reading order.

[p01-b12] ->p01-b13 We keep three invariants. First, no character is dropped

[p01-b13] ->p01-b14 silently: everything the backend extracts is either placed in

[p01-b14] ->p01-b15 the body, kept as a header or footer band, or reported as

[p01-b15] unresolved. Second, columns never interleave inside one band.

[p01-b16] Third, every block carries a page and a bounding box.

## [p01-b17] 2 Methods

[p01-b18] ->p01-b19 The pipeline works in five steps. Discover reads the case

[p01-b19] ->p01-b20 metadata and locates the PDF. Probe selects an extraction

[p01-b20] ->p01-b21 backend and records its name and version. Extract turns the

[p01-b21] ->p01-b22 page into text lines with boxes. Order detects the column

[p01-b22] ->p01-b23 layout, separates repeated bands and sorts blocks. Audit

[p01-b23] ->p01-b24 replays every claim against the raw extraction before the

[p01-b24] ->p01-b25 result is assembled, so a broken run fails loudly rather than

[p01-b25] shipping a smooth-looking guess.

[p01-b26] ->p01-b27 Cross-page continuation is recorded, not merged: when a

[p01-b27] ->p01-b28 column ends mid-sentence we link the two blocks and let the

[p01-b28] reader join them with one click; hyphenation like theoretical models is re-joined inside a block and counted.

[p01-b29] ->p02-b01 Every backend reports the repair

*[header p01-h01] Proc. Workshop on Scientific Document Parsing -- 2026*

*[footer p01-f02] 1*

[p02-b01] counts are reported to the run log for every backend and every round.

## [p02-b02] 3 Results

[p02-b03] ->p02-b04 Table 1 lists the coverage of the demo run. The whole article

[p02-b04] is recovered with no interleaving.

[p02-b05] Table 1: Coverage of the demo run.

[p02-b06] ->p02-b07 source chars placed

[p02-b07] ->p02-b08 body 3180 3180 header/footer 116 116

[p02-b08] captions 67 67

[p02-b09] Figure 1: Reading order recovery on the two-column demo article.

## [p02-b10] 4 Conclusion

[p02-b11] ->p02-b12 Order first, then structure, then claims: with page-level

[p02-b12] ->p02-b13 evidence attached to every block, downstream agents can quote

[p02-b13] ->p02-b14 the source instead of trusting a fluent forgery. The demo run

[p02-b14] ->p02-b15 leaves nothing unresolved, which the audit verifies

[p02-b15] explicitly.

## [p02-b16] References

[p02-b17] [1] R. Smith. An overview of the PDF file format. 1995. [2] pdfminer.six: PDF parsing with layout analysis. 2026.

[p02-b18] [3] T. Reader. Column detection heuristics for academic layout. 2024.

*[header p02-h03] Proc. Workshop on Scientific Document Parsing -- 2026*

*[footer p02-f04] 2*

## 图表题注

- Table 1: Coverage of the demo run.（p02-b05，p.2）
- Figure 1: Reading order recovery on the two-column demo article.（p02-b09，p.2）

## 参考文献条目

- [1] R. Smith. An overview of the PDF file format. 1995. [2] pdfminer.six: PDF parsing with layout analysis. 2026.（p02-b17，p.2）
- [3] T. Reader. Column detection heuristics for academic layout. 2024.（p02-b18，p.2）

## 覆盖账目

- 原始提取行 62，落入块 62，缺失 0，多出 0
- 字符覆盖率 100.0%
