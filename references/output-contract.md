# 输出契约

## result.json 必备字段

| 字段 | 来源 | 完成标准 |
|---|---|---|
| `case_id` | case.json | 与输入一致 |
| `status` | 审计推导 | success 当且仅当审计 0 error 且无 uncertainty；否则 partial |
| `output_contract` | case.json | 原样回填 |
| `<contract 字段…>` | 管线计算 | 已知字段（title/abstract/sections/captions/references/reading_order/full_text）填计算值；未知字段标 unreported |
| `uncertainty` | 管线 | 无后端/无文字层页/顺序未验证/未放置行——每条具体可行动 |
| `sources` | 管线 | 指向 extraction.txt / blocks.json / diagnosis.json |

## 证据定位规则

- 块 id：`p<页码两位>-b<阅读序两位>`（band 块为 `h`/`f` 前缀）
- 每个块：page、bbox、band（body/header/footer）、col（full/left/right）、
  kind（title/abstract/heading/caption/reference/body）、continuation_to
- 引用（标题/摘要/题注/参考文献）必须与块文本逐字一致（QUOTE_VERBATIM 强制）

## 运行状态语义

| status | 条件 | 人工接管位置 |
|---|---|---|
| success | 审计 0 error 且 uncertainty 空 | — |
| partial | 任一 gap | uncertainty 逐条给出原因；无后端 → 安装依赖重跑；扫描页 → 人工 OCR |

## 禁止事项

- 不编造提取不到的文字（NO_FABRICATED + COVERAGE 双向锁定）
- 不把页眉页脚混进正文（BAND_SEPARATION）
- 不宣称未经验证的阅读顺序（plain 模式必须声明）
- 不虚构软件状态：无后端就是 partial，不假装解析成功
