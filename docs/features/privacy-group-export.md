# 脱敏报告与分组导出（设计 + 验收）

状态：实现中 · 目标版本 0.2.4
适用范围：单个联系人分析页、离线 HTML/JSON/CSV 导出、新增的分组导出接口与 CLI。
硬约束：不破坏现有单联系人流程与 45 项测试；所有统计仍在本地进程内完成。

## 1. 目标

1. **脱敏报告**：勾选「脱敏」后，导出的 HTML / JSON / 文件名不含联系人姓名、备注、昵称、wxid、分库名；在「追加隐藏词」中填写的敏感词，不进入词频表、词差异表、词云、结论 / 故事 / 假设叙述。
2. **分组导出**：选择 A / B 两组联系人，下载 ZIP，内含逐个个例统计行、组汇总、列定义与复算说明；默认只用伪名（A-01 / B-01），可选附带姓名映射文件。

## 2. 演示数据

`sample.contacts()` 扩为 7 人，第一个仍是 `demo_contact / 演示好友`（既有测试依赖）：

| wxid | 备注 / 昵称 | seed | 组别示例 |
| --- | --- | --- | --- |
| `demo_contact` | 演示好友 | 11（默认） | — |
| `demo_peer_1` | 小林 | 21 | A |
| `demo_peer_2` | 阿岚 | 22 | A |
| `demo_peer_3` | 小周 | 23 | A |
| `demo_elder_1` | 王姨 | 31 | B |
| `demo_elder_2` | 李叔 | 32 | B |
| `demo_elder_3` | 陈伯 | 33 | B |

`State.conversation()` 在演示模式下按 wxid / 备注 / 昵称匹配到对应的 `sample.frame(seed=…)`；`sample.frame` 的统计形状与签名不变。

## 3. 脱敏（服务端为准，前端 WYSIWYG）

### 3.1 参数

- `State.bundle(contact, start, end, mask=False, redact=())`；缓存键为
  `(contact, start, end, mask, sha256(排序后的敏感词)[:16])`，**不含敏感词原文**。
- `State.html(...)`、`State.cloud(...)` 同样透传。
- HTTP：`mask=1`、`redact=<urlencoded>`，支持 `/api/analysis`、`/api/report`、`/api/report/prepare`、`/api/wordcloud`、`/api/mobile`。
- CLI：`export --mask --redact "词1,词2"`；`export-group` 接受 `--redact`。

### 3.2 元信息替换

| 字段 | 脱敏后 |
| --- | --- |
| `meta.contact` / `nickname` / `remark` | `联系人 A` |
| `meta.wxid` | `masked` |
| `meta.shards` | `["已隐藏"]` |
| `notes` 分库行 | `分库信息已隐藏。` |
| 离线 HTML `<title>` / 文件名 | `聊天洞察报告-已脱敏` |
| `/api/mobile` 的 `contact` | `联系人 A` |

### 3.3 敏感词

- 输入按逗号 / 换行 / 分号分隔，去空、去重、NFKC + casefold。
- 在 `words.analyse` 之后、`conclusions / hypothesis / story` 之前过滤：
  `words.top`、`words.log_odds`、`words.per_month[*].top/me/peer`。
- 为满足“payload 全文不出现敏感词”，`words.phrases`（含敏感词的双词组合）与 `words.emoji`（名称命中）也一并删除；这是比最低要求更严格的处理。
- 匹配规则：token 等于敏感词，或敏感词长度 ≥ 2 且是 token 的子串（宁可多删）。
- payload 只增加 `words.redacted_count`（整数），**不回传敏感词原文**。
- 词云在分词计数阶段过滤（`words.cloud(..., exclude=…)`）；若过滤后无词，返回「已脱敏：词云未导出」占位图，绝不回退到未过滤词频。
- 脱敏模式下 `/api/analysis` 不返回 `/api/wordcloud?contact=…` 链接（否则 wxid 会回显在“已脱敏”payload 里），而是把过滤后的词云直接以 `data:image/png;base64,…` 嵌入 `clouds['全部']`；`/api/wordcloud` 路由仍保留 `mask/redact` 参数，供直接请求使用。
- 敏感词只在请求内使用，不写日志、不落盘；离线 HTML 不嵌入敏感词列表。

### 3.4 前端

报告面板新增：

```
┌ 保存报告 ────────────────────────────────────────────┐
│ 联系人 A · 2026-08-24 — 2026-12-11                  │
│ [✓] 脱敏导出（联系人显示为“联系人 A”）              │
│ 追加隐藏词 [ 毕业, 宿舍            ]（逗号或换行分隔）│
│ ▸ 选择报告内容                                       │
│ [生成报告] [保存 HTML] [打开报告 / 打印]             │
│ 已脱敏：联系人 A · 敏感词过滤 3 项                   │
└──────────────────────────────────────────────────────┘
```

- `report-mask`（复选框）与 `report-redact`（文本框）变化时，用当前联系人与日期重跑 `/api/analysis`，保持输入框内容；图表 / 图注 / 报告所见即所得。
- 状态栏追加 `· 已脱敏：联系人 A`；`words.redacted_count > 0` 时追加过滤项数。
- 敏感词为空时行为与现在一致。

## 4. 分组导出

### 4.1 UI 线框

报告面板下方：

```
▸ 分组导出（课程数据收集）
   A 组名称 [A 组]        B 组名称 [B 组]
   日期沿用当前筛选：2026-08-24 — 2026-12-11
   搜索 [        ]  [全选 A] [清空 A]   [全选 B] [清空 B]
   A 组                    B 组
   ☑ 小林                  ☑ 王姨
   ☑ 阿岚                  ☑ 李叔
   ☐ 小周                  ☐ 陈伯
   [✓] 导出联系人姓名（额外生成 names.csv）
   [生成分组 ZIP]  状态：已生成 6 个个例
```

### 4.2 接口

`GET /api/group/export`

| 参数 | 说明 |
| --- | --- |
| `a=<wxid>`（可重复） | A 组成员，至少 1 人 |
| `b=<wxid>`（可重复） | B 组成员，至少 1 人 |
| `a_name` / `b_name` | 组名，默认「A 组」「B 组」 |
| `start` / `end` | 日期范围，沿用筛选 |
| `names=1` | 额外生成 `names.csv` |
| `redact=` | 敏感词；命中显示名时替换为「已脱敏」并计入 `redacted_count` |

校验：两组各至少 1 人、互不重叠、总人数 ≤ 50；错误通过 `_error` 返回中文原因，**不回显联系人姓名或敏感词**。

分组清单通过 `/api/contacts?limit=50` 加载（服务端把 `limit` 限制在 1–50，默认仍为 40），因此与 50 人上限一致。

### 4.3 逐案轻量路径

`analysis.prepare` → `daily_series` → `rhythm` → `response` → `sessions`。
不跑 burst / sync / language / words，避免为每个联系人做 400 次模拟。

`cases.csv`（UTF-8 BOM）列固定：

```
group,case_id,messages_total,me_messages,peer_messages,me_share_pct,observed_days,
active_days,active_share_pct,median_gap_min,reply_me_5_pct,reply_peer_5_pct,
reply_me_30_pct,reply_peer_30_pct,reply_me_opportunities,reply_peer_opportunities,
sessions_30,median_session_min,balance_index
```

- `reply_peer_30_pct` = 对方在 30 分钟内接我话的 Kaplan–Meier 比例（`response.by_person[对方].within_30`）。
- `balance_index = 1 − 2 × |me_share − 0.5|`。
- 某一方从未获得接话机会（`reply_*_opportunities = 0`）时，对应的 `reply_*_pct` 留空而不是写 0，组汇总也只统计有效个例；`median_session_min` 在 30 分钟阈值下没有完整会话时同样留空。
- 组汇总的 `sd` 在有效个例少于 2 个时留空（样本标准差无定义），不写 0。

### 4.4 组汇总

`groups.csv`：每个「组 × 指标」一行。

```
group,n,metric,mean,sd,median,min,max,pooled_k,pooled_n,pooled_pct,ci_low,ci_high,definition
```

比例类指标（`*_pct`、`me_share_pct`、`active_share_pct`）额外给合并 `k/n` 与 Wilson 95%（复用 `analysis.wilson_ci`）；其余指标 pooled 列留空。

### 4.5 ZIP 内容

| 文件 | 内容 |
| --- | --- |
| `cases.csv` | 逐个个例统计行（只有伪名 case_id） |
| `groups.csv` | 组 × 指标汇总 |
| `summary.json` | schema_version、生成时间、版本、日期范围、组名与 case_id、列定义、隐私设置、公式 |
| `README.txt` | 列含义、隐私边界、SPSS/R 建议；**应用内不做显著性检验** |
| `names.csv` | 仅 `names=1`：`case_id,group,display_name` |

- 默认 ZIP 不含姓名 / wxid；ZIP 名 `分组统计-YYYYMMDD-HHMM.zip`。
- 统计学建议：小样本用 Welch t 或 Mann–Whitney；比例差异可用卡方 / Fisher，但样本很小时区间更可靠。

## 5. 验收

- 既有 45 项测试全绿；新增 ≥10 项：脱敏 meta / 文件名 / payload、叙述过滤、词云过滤、分组行数与合计、汇总复算、默认 ZIP 无姓名、names.csv 开关、空组 / 重叠组报错、脱敏离线 HTML。
- 浏览器（演示 7 人）：脱敏前后对比；A 组 3 人 / B 组 3 人导出 ZIP 并解压核对；离线脱敏 HTML `grep` 原名为 0。
- 记录写入本文件末尾「实测记录」；README 增加使用说明。

## 6. 与既有行为的兼容

- 不传 `mask` / `redact` 时，payload 与文件名与 0.2.4 一致；仅新增 `words.redacted_count=0` 与 `meta.masked=false` 两个字段。
- `sample.frame` 形状不变；`demo_contact` 仍是第一个联系人。
- 分组导出是新增路由，不改变任何既有路由。

## 7. 实测记录

### 7.1 自动化测试

`./.venv/Scripts/python.exe -m pytest -q -p no:warnings` → **61 passed**（既有 45 + 新增 16）：

- 演示 7 人、seed 与 wxid 映射；
- 脱敏 meta / shards / notes / `masked`；
- 敏感词从 `top`、`log_odds`、`per_month`、`phrases`、`emoji` 与整个 payload 文本中消失；
- 解析去重 / casefold / 子串匹配 / 缓存签名不含原文；
- 词云在计数前排除（含占位图路径）；
- 分组 `cases.csv` 6 行、`groups.csv` 2×17 行、均值与合并 k/n 可由逐案复算；
- `summary.json` 列定义 / 隐私设置 / README 建议；
- 默认 ZIP 无姓名与 wxid、`names.csv` 开关；
- 空组 / 重叠 / >50 / 未知联系人中文报错且不回显 wxid；
- 脱敏离线 HTML 无原名、标题与文件名正确；
- 脱敏 `/api/analysis` 整包文本不含 wxid / 原名 / 敏感词，词云改为内嵌 data URL；非脱敏路径的词云 URL 仍携带 `contact/redact`，`/api/wordcloud` 直连返回 PNG；
- 单向对话（无接话机会）的 `reply_*_pct` 留空、组汇总 `n=0`，单例组的 `sd` 留空；
- `/api/contacts?limit=50` 为分组清单返回最多 50 人，`limit` 越界被夹到 1–50。

### 7.2 浏览器实测（演示 7 人，1440×1000）

1. 打开 `/?demo=1&contact=演示好友` → `完成 · 2,280 条消息 · 演示数据`，报告面板正常。
2. 勾选「脱敏导出」→ 状态栏变为 `完成 · 2,280 条消息 · 演示数据 · 已脱敏：联系人 A`；`report-scope` 与页面范围标签均为「联系人 A」；`window.__INSIGHT__` 中 `wxid=masked`、`shards=["已隐藏"]`。
3. 在「追加隐藏词」填入 `复习, 图书馆` → 状态追加 `敏感词过滤 19 项`；词表首词从「复习」变为「不错」，`phrases` 中也无「复习 / 图书馆」；故事结论不含这些词。
4. 展开分组导出：加载 7 位联系人；勾选 A 组 小林 / 阿岚 / 小周、B 组 王姨 / 李叔 / 陈伯；A 组选中后 B 组同名勾选框自动禁用；生成后状态 `已生成 6 个个例，下载 分组统计-YYYYMMDD-HHMM.zip`。

### 7.3 导出核对

- `curl /api/group/export`（A 3 人 / B 3 人）→ ZIP 仅 `cases.csv`、`groups.csv`、`summary.json`、`README.txt`；cases 6 行、groups 34 行；全文件 grep 姓名 / wxid 为 0；`privacy.masked=true`、`names_included=false`。
- `names=1` → 额外 `names.csv`（6 行，`case_id,group,display_name`），cases 仍只有伪名。
- `export --demo --contact 演示好友 --mask --redact 复习` → 文件名 `聊天洞察报告-已脱敏.html`；HTML 中 `演示好友`、`demo_contact`、`复习` 计数均为 0。
- 脱敏离线报告（全章节）：`/api/report` 生成的 HTML 外部 `<script src>` 与 `<link rel=stylesheet>` 均为 0；浏览器打开后 13 个 ECharts canvas 正常渲染，标题为「聊天洞察报告-已脱敏」，正文无原名与敏感词，页面不含报告 / 分组面板；整份 HTML 中 `演示好友`、`demo_contact`、`复习`、`图书馆` 计数均为 0。
- 脱敏 `/api/analysis` 整包 JSON 中 `demo_contact`、`演示好友`、敏感词计数均为 0，`clouds['全部']` 为过滤后的 PNG data URL（约 200 KB base64）。

### 7.4 NOT_CHECKED

- 真实微信 / QQ 数据的脱敏导出（只用演示数据与合成词验证）。
- 50 人上限时的导出耗时与内存；演示仅 6 人。
- 敏感词为单个西文字母 / 极短词时的误删范围；规则按“长度 ≥2 才做子串匹配”。
- 打印预览分页、移动端窄视口下的两列分组清单排版（桌面 1440px 已检查，窄屏使用单列断点但未逐像素核对）。
- 非中文系统字体缺失时词云占位图的表现；测试在有中文字体的 Windows 环境通过。

