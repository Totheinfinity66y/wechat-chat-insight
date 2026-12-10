# 故事区三张图重设计（每日对话河流 / 消息间隔分布 / 回复速度）

- 版本：Chat Journal 0.2.4（`a458901` 之后的未提交工作区）
- 阶段：第 1 阶段——审查与设计。**未修改任何源码，未执行 git add / commit。**
- 主题范围：`chart-daily-line`、`chart-gaps`、`chart-reply-bars`，以及它们的图注（`river-caption` / `gap-caption` / `reply-caption`）、`conclusions.story` 中与这三图相关的句子、相邻的 story 卡片（`rhythm` / `reply`）。
- 硬约束：不换 ECharts（现为 5.6.0）、不加新框架、不动绿/玫瑰/纸张配色与排版系统、不改任何统计定义与筛选条件。

---

## 0. 不可协商的不变量

1. **信息只增不减**：现有每一个数据系列、每一个图注读数、每一个 tooltip 字段、每一个模式，在改版后都必须有等价或更强的落点（图内 / 图注 / 相邻读数行）。
2. **不缩小轴域**：河流图纵轴仍用现有取整规则；间隔图的条数轴仍 `min: 0`；回复图仍 0–100%。
3. **新增读数必须来自真实数据**，且能在 `analysis.py` 或同一份 payload 上重算。
4. 图注中的每个数字都来自 payload，不写死、不四舍五入后再加修饰。
5. 不删除零桶、不隐藏分布、不只留结论。

---

## 1. 依据与规则映射

### 1.1 `C:\Users\Totheinfinity\Desktop\AGENTS.md`（数据可视化执行规范）

| 规则 | 在本主题的落点 |
|---|---|
| I01 | 回复图的三档比例不是一个孤立标量（有两人、三档、区间），保留图；新增的读数行只是补充，不替代图。 |
| I02 | 新增的 1/5/30、P25/P75、机会数/删失数用紧凑读数行（文字），不另画图。 |
| I03 | 三图回答三个不同问题（日×人的量、全部间隔的分布、换人接话的速度），保留三图；拒绝再画第四张总量图（与附录 `chart-daily-bar` 重复）。 |
| I04 | 诊断信息（删失数、机会数、桶样本量）与主图同卡但分区，不混入主编码。 |
| C01 | 河流图是时间序列，保留折线/面积；零值日保留，不跨缺口暗示连续观测（数据本身按自然日补全，见 `analysis.py:46`）。 |
| C02 | 间隔图为区间（有固有顺序），不按大小重排；回复图为分组比较。 |
| C04 | 分布图：样本量、分箱可追踪；新增累计占比线补足“小于某时长的比例”。 |
| C09 | 回复比例加 Wilson 区间；样本单位与误差定义写进图注。 |
| D01 | 绘图数据与分析数据同源（同一 payload），不新增筛选。 |
| D02 | 零机会、零桶、删失的处理显式化（见 §5.5、§4.5）。 |
| D03 | 间隔区间保持自然顺序；回复阈值 1→5→30 保持自然顺序。 |
| D04 | 三条图的数值轴都从零起；河流图是镜像发散编码，保留对称零轴。 |
| D05 | 新增的累计轴明确标注 0–100%；主/副轴单位在图上与图注同时声明。 |
| D06 | 不引入新色相：总量/CDF/区间须用 ink（`#373c37`）或 muted（`#676b62`），两人仍是绿/玫瑰。 |
| D07 | 回复图不再只靠红绿区分：加斜纹 + 直接标注姓名。 |
| D08 | 所有新图注数字来自 payload；Wilson 区间注明方法与独立样本假设。 |
| D09 | 新增标记（峰值线、空档带、累计线、区间须）都要在实际成品里检查遮挡与溢出。 |
| D10 | 图表由 payload + 函数重建；验收包含重载两次结果一致。 |
| R01 | Wilson 95% 区间的样本单位是“接话机会”，并注明同段对话内可能相关。 |
| R02 | 本主题不新增显著性标注；不把区间与 p 值混写。 |

### 1.2 `chart-agents` 15 条

- 规则 11（色盲）：回复图两人目前只靠颜色，必须补第二通道（斜纹 + 姓名标签）；河流图已有位置（上下）区分；间隔图只有一条系列。
- 规则 12（排序）：区间与阈值都保持固有顺序，不按数值排序。
- 规则 14（零基线）：三图数值轴显式 `min: 0`（河流的对称轴保留）。
- 规则 15（图注）：每图至少一句带数字、来自数据的读数——现有已满足，改版后数字更多。

### 1.3 现状复查文档

`docs/chart-rules-audit.md` 已记录三条图的基础处理（零基线、固有顺序、图注读数），本设计不推翻，只在其上做增量。

---

## 2. 公共机制（三图共享，改版不能破坏）

| 机制 | 位置 | 影响 |
|---|---|---|
| `mount(id, option)` | `app.js:24-43` | 统一默认色、字体、tooltip 样式；隐藏 `details` 内的图会延迟挂载。故事区图是可见的，不受影响。 |
| 颜色常量 | `app.js:2` | `me #52786b`、`peer #a56c78`、`ink #373c37`、`muted #676b62`、`line #e3e1d8`。 |
| 数值与时长格式化 | `app.js:12,14-21` | `fmt`（千分位）、`duration`（秒/分/时/天）。新增读数沿用。 |
| 离线报告 | `report.py:149-178` | 直接把 `index.html` + `style.css` + `app.js` 内联进 HTML。**新增 DOM 必须写进 `index.html`，新增样式必须写进 `style.css`**，否则离线报告缺元素。 |
| 报告章节 | `report.py:17-35` | Web 默认只含 `story`；`sections=story` 的离线报告里，附录的 `chart-daily-bar` 会被移除，河流图是该报告里唯一的逐日视图。 |
| 渲染失败可见 | `app.js:574-594` | 任一图抛错会在页面顶部显示“部分图表无法显示：…”，验收时必须检查该行不存在。 |

---

## 3. 图 1 · 每日对话河流 `chart-daily-line`

### 3.1 现有信息清单

| 项目 | 现状 | 数据来源 |
|---|---|---|
| 图型 | 上下镜像折线 + 面积（`origin:0`）；只有一天时改为对称柱 | `renderRiver` `app.js:186-201` |
| 数据系列 | 「我」向上、「对方」向下，每日一个点 | `data.daily[].me/peer` |
| 分母与单位 | 每个自然日（含 0 条日），单位=条/日 | `daily_series` `analysis.py:43-57`（`date_range` 补全） |
| x 轴 | 类目日期，标签 `MM/DD`，`interval=floor(n/7)`，`hideOverlap` | `baseTimeAxis` `app.js:131-139` |
| y 轴 | 数值，对称 `[-lim, +lim]`；`lim = ceil(max/10^⌊log10(max)⌋)·10^⌊log10(max)⌋`；标签取绝对值；name「条」；轴线隐藏 | `app.js:194-200` |
| 模式 | 「每日」/「7 日均值」；均值侧要求窗口内有 7 个完整自然日，前 6 天为 null | `rolling` `app.js:181-185` |
| 图内注释 | 无 | — |
| tooltip | 日期 + 我/对方（均值模式 1 位小数，否则 0 位） | `app.js:200` |
| 图例 | 我 / 对方 | — |
| 图注 | 动态：峰值日 + 总量，或单日总量；静态：「纵轴按对数宽度取整。」 | `river-caption`，`index.html:35-36` |
| 相邻卡片/表格 | **无**。`PEAK HOUR` 卡片讲的是小时峰值（H5），不是河流图的峰值日；`overview` KPI（最长空档、活跃天数）在折叠的 `report-details` 内；附录 `chart-daily-bar`（总量 + ma7）也被折叠两层 | `conclusions.story:265-277` |
| 缺失/删失/不确定性 | 无。0 条日是真实 0，不是缺失；数据没有删失概念 | — |

**演示数据实测（`sample.frame(seed=11)`，2,280 条 / 109 个自然日）**：峰值日 2026-12-08，116 条（我 63 / 对方 53）；单方最大 63 → `lim = 70`；末 7 日合计均值 42.43；活跃 58 天、无消息 51 天；最长空档 7 天（2026-08-24 → 2026-08-30）。

### 3.2 只列证据的问题

- P1：峰值只存在于文字里，图上没有定位标记。
- P2：tooltip 只有两方条数；「合计」与「纯文本」在故事区不可见（`daily.total/text` 字段存在）。
- P3：「最长空档」只在折叠的总览 KPI 与结论里，故事区没有任何视觉对应；河流图上 0 值折线无法读出空档长度。
- P4：静态图注「纵轴按对数宽度取整」与实际规则不符——实际是“向上取整到首位数字×10 的整数倍”（本图上限 70，不是对数带宽）。
- P5（既有，记录不改）：河流图的 7 日均值要求 7 个完整日，附录 `chart-daily-bar` 的 `ma7` 用 `min_periods=1`，同页两套口径。

### 3.3 重设计

保持镜像编码与全部现状，只做增量：

```
┌ 每天谁说了多少 ───────────────────────── [每日 | 7 日均值] ┐
│  我    ▁▂▅▂▁        ┃ 峰值线（竖虚线，标签）             │
│  0 ──────────────────────────────────────────────────   │
│  对方  ▁▂▅▂▁        ░ 最长空档底纹（浅暖灰）             │
│  ── 读数行：观测天数 / 无消息天数 / 活跃日占比 /          │
│             单日峰值 / 末 7 日合计均值 / 最长空档 ──      │
│  ── river-caption（保留峰值句，补空档与轴域）──            │
└──────────────────────────────────────────────────────────┘
```

**图内新增**
1. 峰值日竖虚线（`markLine`，x = `overview.peak.date`）。每日模式标签「峰值 MM/DD · N 条」；均值模式标签改为「峰值日 MM/DD」（均值轴上不适合写日总量，避免单位混淆）。
2. 最长空档底纹（`markArea`，x ∈ `[overview.gap_start, overview.gap_end]`，浅暖灰 `rgba(162,141,107,.10)`）。仅当 `longest_gap ≥ 1` 时画；只有带宽足够（≥14 天）才在图内显示「空档 N 天」标签，否则只保留底纹，数字由读数行承担（防溢出，D09/T14）。

**tooltip 新增**（不删旧字段）
- 合计：`daily.total`；纯文本：`daily.text`；7 日合计均值：前端 `rolling(rows,'total',i)`（与本图均值模式同口径，前 6 天不显示）。

**新增读数行 `river-readout`**（图下、`river-caption` 上）

| 读数 | 来源 |
|---|---|
| 观测天数 | `daily.length` |
| 无消息天数 | `daily.length − overview.active_days` |
| 活跃日占比 | 上两项相除 |
| 单日峰值 | `overview.peak.total` + 日期 |
| 末 7 日合计均值 | `rolling(rows,'total',last)`；不足 7 天显示「不足 7 天」 |
| 最长空档 | `overview.longest_gap` 天 + `gap_start–gap_end` |

**图注调整**（只增不减）
- `river-caption` 保留原峰值/单日句，追加：「共 N 个自然日，其中 M 天没有消息。纵轴 ±lim 条。」；均值模式追加「前 6 天不足 7 日，不画均值。」
- 静态图注改为：「纵轴上下对称，刻度按最大单方条数向上取整。」（比原文准确，不丢信息）。

### 3.4 before → after 映射

| 旧信息 | after 落点 | 等价性 |
|---|---|---|
| 我/对方每日条数，镜像面积 | 同一 series，不变 | 完全保留 |
| 0 条日保留在时间轴上 | 不变；读数行另给无消息天数 | 更强 |
| `lim` 取整规则与对称轴 | 不变（同一函数） | 完全保留 |
| 每日/7 日均值切换 | 不变（同一 `rolling`） | 完全保留 |
| 单日柱形回退 | 不变 | 完全保留 |
| tooltip 日期 + 两方条数 | 不变，追加合计/纯文本/7 日合计均值 | 更强 |
| 峰值日句 | 保留 + 图上竖线定位 | 更强 |
| 「纵轴按…取整」 | 改写到动态图注/静态图注，数值更准 | 更强 |
| 图例 我/对方 | 不变 | 完全保留 |
| （无）最长空档 | 底纹 + 读数行 | 新增 |
| （无）活跃日占比 | 读数行 | 新增 |

### 3.5 实现要点

- 函数：`renderRiver(data)`（`app.js:186-201`）内部增量；新增小工具 `readout(id, items)`。
- DOM：`index.html:34-36` 之间插入 `<div class="story-readout" id="river-readout"></div>`；`chart-daily-line`、`river-caption` id 不变。
- 峰值 `markLine` 挂在 `series[0]`（我）上，`silent:true`；若峰值日位于最后 10% 日期，标签 `align:'right'` 防右溢出。
- 空档 `markArea` 同样挂在 `series[0]`；`data:[[{xAxis:gap_start},{xAxis:gap_end}]]`。
- tooltip formatter 内用 `items[0].dataIndex` 取行，保留原有的 `i.marker + seriesName` 结构。
- 占位/空数据分支要同时清空 `river-readout`。

### 3.6 边界情况

- 单日：保留柱形；读数行只显示观测 1 天、峰值；7 日均值显示「不足 7 天」。
- 不足 7 天：均值模式与前 6 天保持一致（全为 null 的部分不画），图注已说明。
- `longest_gap = 0`：不画底纹，读数行显示 0 天。
- 峰值日与空档带重叠：两者都是浅色/虚线，不遮挡数据系列（`silent`，不响应事件）。

---

## 4. 图 2 · 消息间隔分布 `chart-gaps`

### 4.1 现有信息清单

| 项目 | 现状 | 数据来源 |
|---|---|---|
| 图型 | 横向条形直方图，区间为类目 | `renderGaps` `app.js:478-504` |
| 数据系列 | 16 个固定桶的计数 `n`；**只画 `n>0` 的桶**（演示数据 14 个） | `rhythm.hist` `analysis.py:122-125` |
| 分母与单位 | 相邻消息间隔总数 `rhythm.gaps`；无删失；含双方、含同一人连发、含同日跨小时 | `rhythm` `analysis.py:113-137` |
| 区间定义 | `<10 秒 … >30 天` 共 16 桶，`[low, high)` 半开区间；桶宽不等 | `GAP_BUCKETS` `analysis.py:103-110` |
| x 轴 | 条数，`min:0`，网格线浅色 | `app.js:491` |
| y 轴 | 区间类目，`inverse:true`（短间隔在上），自然顺序 | `app.js:492-494` |
| 图内注释 | 中位区间柱染玫瑰色（按标签字符串查找） | `app.js:486-487,499` |
| tooltip | 区间名、条数、占比 | `app.js:490` |
| 图注 | 中位间隔 + 「X% 的间隔在 30 分钟内结束」 | `gap-caption` `app.js:503` |
| 相邻卡片 | story `rhythm` 卡：中位、`p10/p90`、`within_1`；「查看依据」里有 `p10/50/90` 与 `within_1/5/30`；`conclusions.story` 节奏句含 `p99` | `conclusions.py:218-234,232-234` |
| 缺失/删失/不确定性 | 无删失；分位数 `p25/p75/p90/within_5/within_60/longest` 已计算但未在图或图注出现；零桶被过滤 | `rhythm` 返回字典 |

**演示数据实测**：2,279 个间隔；P25 = 2.6 分，中位 = 7.4 分，P75 = 19.6 分，P90 = 1.3 时，P99 = 1.4 天；≤1 分 11.5%、≤5 分 40.1%、≤30 分 83.0%、≤60 分 87.5%；最长 7.5 天。桶计数合计 2,279（与 `gaps` 一致）。

### 4.2 只列证据的问题

- P1：零桶被 `filter(n>0)` 过滤，「12–24 时」「>30 天」在演示数据里消失，区间序列不完整（D03/D02）。
- P2：只有中位被强调；P25/P75/P90、≤5/≤30/≤60、最长间隔都未出现在图上。
- P3：桶宽不等却只按个数编码，读者无法回答“多大比例的间隔很短”；图注只给了一个 ≤30 分的点值。
- P4：中位区间用标签字符串查找（`hist[median_bucket].label` → `findIndex`），标签重复或改写即失效。

### 4.3 重设计

```
┌ 消息间隔的分布 ───────────────────────────────┐
│ 累计占比 0% ─────────────────────── 100%（上轴）│
│  ┊ 灰色阶梯线 = 累计占比（从短到长）           │
│ <10 秒   ███                                  │
│ 10–30 秒 █████                                │
│ …                                             │
│ 中位桶   ██████████（玫瑰）                    │
│ …                                             │
│ >30 天   ▏                                    │
│ 读数：间隔数 / P25 / 中位 / P75 / P90 / 最长   │
│ 图注：中位 + 各阈值累计 + 桶宽与累计口径        │
└───────────────────────────────────────────────┘
```

**图内新增/修正**
1. 恢复全部 16 个桶（含 `n=0` 的空柱），保留 `inverse` 与自然顺序。
2. 中位高亮改用 `rhythm.median_bucket` 索引（不再按标签查找）。
3. 新增**累计占比阶梯线**：数据 = 逐桶累计 `Σn / gaps`，画在上方第二 x 轴（0–100%），ink 虚线、无点、`silent:true`、不参与 tooltip。它补的是“到本区间为止，多少比例的间隔已经结束”，也是不等宽桶的可比读数。

**tooltip 新增**：本区间累计占比；本区间以上剩余占比。保留原有的区间名/条数/占比。

**新增读数行 `gap-readout`**

| 读数 | 来源 |
|---|---|
| 间隔数 | `rhythm.gaps` |
| P25 / 中位 / P75 / P90 | `rhythm.p25 / median_sec / p75 / p90`（`duration` 格式化） |
| 最长间隔 | `rhythm.longest_min` |

**图注调整**
- 保留「中位间隔 …；深色柱是它所在的区间。」
- 追加：「共 N 个间隔；≤1 分 X%、≤5 分 Y%、≤30 分 Z%、≤60 分 W%。累计线按各区间上界累加，恰好落在 60/300/1800 秒的间隔计入下一区间；读数使用精确的 ≤ 口径。」
- 追加桶宽说明：「区间宽度不等，柱长是条数而非密度；跨区间的比较请看累计线。」（D05/C04，避免读者把宽桶读成高密度）

### 4.4 before → after 映射

| 旧信息 | after 落点 | 等价性 |
|---|---|---|
| 16 桶中 `n>0` 的计数柱 | 同一编码；现在 16 桶全画（零桶以空柱存在） | 更强（不丢任何原柱） |
| 区间自然顺序（短→长） | 不变 | 完全保留 |
| `min:0` 条数轴 | 不变 | 完全保留 |
| 中位区间高亮 | 不变，改为索引匹配 | 更强（更稳） |
| tooltip 区间名/条数/占比 | 不变 + 累计 | 更强 |
| 图注中位 + ≤30 分 | 不变 + P25/75/90、≤1/5/60、间隔数、最长 | 更强 |
| （无）累计/ECDF | 阶梯线（上轴）+ tooltip | 新增 |
| （无）分位数与样本量 | 读数行 | 新增 |

### 4.5 实现要点

- 函数：`renderGaps(data)`（`app.js:478-504`）内部增量。
- DOM：`index.html:40-41` 之间插入 `<div class="story-readout" id="gap-readout"></div>`。
- 第二个 x 轴：`position:'top'`，`min:0, max:100`，`axisLabel.formatter:'{value}%'`，`splitLine.show:false`，轴线/刻度隐藏，muted 小字；`grid.top` 从 8 调到 26。
- 累计系列：`type:'line'`，`xAxisIndex:1`，`yAxisIndex:0`，`step:'end'`，`symbol:'none'`，`lineStyle:{type:'dashed', color:COLORS.muted}`，`silent:true`，`tooltip:{show:false}`。
- `rows` 不再过滤；`if (!rhythm.gaps || !rows.length)` 走占位分支并清空读数行。
- 高度：`.story-charts .chart.tall` 360 → 400；600px 断点 300 → 360。
- 累计必须用整数 `n` 累加后再除以 `gaps`，不要累加 `share`（避免 0.1 的四舍五入漂移）。

### 4.6 边界情况

- 单个间隔：16 桶中 1 个非零；累计线在最后跳到 100%；读数行正常。
- 全部间隔都落在同一桶：累计线只有一段；中位高亮该桶。
- `gaps=0`（只有一条消息）：占位「消息太少，无法估计间隔分布。」并清空读数行（现状已有占位逻辑）。

---

## 5. 图 3 · 回复速度：概率视角 `chart-reply-bars`

### 5.1 现有信息清单

| 项目 | 现状 | 数据来源 |
|---|---|---|
| 图型 | 横向分组条形，2 个阈值（5/30 分钟）× 2 人 | `renderReplyBars` `app.js:506-532` |
| 数据系列 | 每人的 `within_5`、`within_30`（Kaplan–Meier 累计接话比例） | `response.by_person` `analysis.py:171-203` |
| 分母与单位 | 「接话机会」：每次说话人切换的起点；12 小时无下一条按右删失；单位 % | `_opportunities` `analysis.py:150-160` |
| x 轴 | 0–100%，`min:0`，标签 % | `app.js:516-518` |
| y 轴 | 类目 `['5 分钟内','30 分钟内']`，`inverse:true` | `app.js:519-521` |
| 图内注释 | 柱端标签 `{c}%` | `app.js:526` |
| tooltip | axis 触发 + `valueFormatter %` | `app.js:515` |
| 图注 | 每人中位等待；没有跨过 50% 时说「观察期内没有降到一半」 | `app.js:529-531` |
| 相邻卡片 | story `reply` 卡：中位、5 分钟概率与「我」的对比；「查看依据」里有机会数/删失数；`conclusions.story` 有中位与 5 分钟句。H3 的 `response-highlights` 与附录 `response-table` 在折叠区内 | `conclusions.py:236-263`、`app.js:280-284` |
| 缺失/删失/不确定性 | 删失数不在故事区显示；无区间；`within_1`、`alt_within_5` 已计算但故事区不用；仅靠颜色区分两人；机会数为 0 时仍画 0% 柱 | payload 与 `app.js:512-531` |

**演示数据实测**：我 570 次机会 / 18 次删失 / 中位 15.22 分，1/5/30 分钟 = 6.1% / 24.9% / 65.8%，替代口径 5 分钟 = 39.3%；对方 570 / 11 / 16.33 分，6.7% / 23.0% / 66.0%，替代口径 = 40.5%。删失时间唯一值为 43,200 秒（12 小时），因此 60/300/1800 秒处的 KM 值等于直接比例（已数值核对）。

### 5.2 只列证据的问题

- P1：只有 5/30 两档；`within_1` 已计算却不出现在故事区。
- P2：没有不确定性；机会数/删失数只在折叠的「查看依据」里。
- P3：两人只靠颜色区分（规则 11 违规）。
- P4：`opportunities = 0` 时 `within_5 = 0.0`，图上画 0% 柱，图注说「观察期内没有降到一半」——事实错误（根本没有机会）。
- P5：5 分钟口径敏感性 `alt_within_5`（同一人连发的最后一条起算）已计算，却只出现在折叠的附录表。

### 5.3 重设计

```
┌ 回复速度：概率视角 ─────────────────────────────┐
│ 1 分钟内  我   █ 6.1%  ⊢┤                       │
│           对方 ◆ █ 6.7% ⊢──┤                    │
│ 5 分钟内  我   ██████ 24.9%  ⊢──┤               │
│           对方 ▨ █████ 23.0% ⊢─┤                │
│ 30 分钟内 我   █████████████ 65.8% ⊢──┤         │
│           对方 ▨ ████████████ 66.0% ⊢─┤         │
│ 读数：我 机会/删失/中位 · 对方 机会/删失/中位 ·   │
│       敏感性 5 分钟（按连发最后一条起算）        │
│ 图注：中位 + 区间定义 + 独立样本假设的警示        │
└─────────────────────────────────────────────────┘
（█ 实心 = 我，▨ 斜纹 = 对方；⊢┤ = Wilson 95% 区间须）
```

**图内新增/修正**
1. 阈值由 2 档扩到 3 档：`1 分钟内 / 5 分钟内 / 30 分钟内`（自然顺序，`inverse:true`）。
2. 每个柱加 **Wilson 95% 区间须**（自定义系列：横线 + 两端短帽，ink 色）。只有后端返回 `within_*_ci` 时才画。
3. 柱端标签改为 `{a} {c}%`（例如「我 24.9%」），直接标注系列名；对方柱加白色斜纹 `decal`。两处同时提供非颜色通道。
4. 机会数 0 的人：该阈值数据为 `null`（不画柱、不画须、不显示标签），tooltip 显示「无接话机会」。

**tooltip 新增**：`百分比（k/n）· Wilson 95% [lo, hi]%`。保留原有的 axis 触发与百分比。

**新增读数行 `reply-readout`**

| 读数 | 来源 |
|---|---|
| 我：机会数 / 删失数 / 中位等待 | `opportunities / censored / median_min` |
| 对方：机会数 / 删失数 / 中位等待 | 同上 |
| 敏感性：按连发最后一条起算的 5 分钟比例 | `alt_within_5`（两人并列） |

**图注调整**
- `reply-caption` 保留每人中位句；把「没有机会」与「没有降到一半」分开表述。
- 新增静态说明（`reply-ci-note`，由 JS 写入，只有存在区间字段时显示）：「区间为 Wilson 95%；把每次接话机会视为独立观测，同一段对话内的多次机会可能相关，区间会偏窄。删失：12 小时内没有下一条。」
- 顶部 figcaption 的「在 5 / 30 分钟内」改为「在 1 / 5 / 30 分钟内接上的比例（Kaplan–Meier 估计，12 小时无下文算删失）」——原句因新增 1 分钟档而变得不完整，属于必要的准确性修正。

### 5.4 before → after 映射

| 旧信息 | after 落点 | 等价性 |
|---|---|---|
| 5 分钟 / 30 分钟两档 × 两人 | 同一 series、同一数值；新增 1 分钟档 | 完全保留 + 新增 |
| 0–100% 轴、`min:0` | 不变 | 完全保留 |
| 柱端 `{c}%` | 改为 `{a} {c}%`（数值不变，多了姓名） | 更强 |
| axis tooltip 百分比 | 不变 + k/n + 区间 | 更强 |
| 每人中位等待句 | 不变 | 完全保留 |
| 图例两人 | 不变 | 完全保留 |
| （无）不确定性 | Wilson 须 + tooltip 区间 + 图注方法 | 新增 |
| （无）机会数/删失数 | 读数行 | 新增 |
| （无）1 分钟档 | 新类别 | 新增 |
| （无）口径敏感性 | 读数行 `alt_within_5` | 新增 |

### 5.5 实现要点

- 函数：`renderReplyBars(data)`（`app.js:506-532`）。
- DOM：`index.html:45-46` 之间插入 `<div class="story-readout" id="reply-readout"></div>`，其后插入 `<p class="caption" id="reply-ci-note"></p>`。
- 区间须：每人一个 `type:'custom'` 系列，`encode:{x:[0,1], y:2}`，`renderItem` 用 `api.coord` 画横线 + 两端 5px 竖帽（与 `renderSessionChart` 的哑铃图同套路，`app.js:294`）；`silent:true`、`z:5`；颜色 `COLORS.ink`，`opacity:.6`。
- 斜纹：`itemStyle.decal = {symbol:'rect', dashArrayX:[1,0], dashArrayY:[2,4], rotation:-Math.PI/4, color:'rgba(255,255,255,.45)'}`（ECharts 5.6 支持）。
- tooltip：`trigger:'axis'`，formatter 内按 `items[0].dataIndex` 与 series 名查 person，输出 `p%（k/n）· [lo, hi]%`。
- 0 机会：`const v = person.opportunities ? num(person[key]) : null;`；`label.show` 对 null 自动不显示。
- 若 `within_*_ci` 缺失（未做后端改动），`reply-ci-note` 不显示，柱与读数照常——保证可灰度。

### 5.6 边界情况

- 单人零机会（`test_response_with_only_one_sender_has_an_empty_series` 已有）：不画该人的柱，读数行显示 0 次机会，图注不写「没有降到一半」。
- 机会数很少（如 3 次）：Wilson 区间很宽，须会明显展开——这是预期行为（R01），不是错误。
- 两人数值接近：分组柱 + 姓名标签避免误读。

---

## 6. 三图如何互补，什么留在文字里

| 图 | 回答的问题 | 分母 | 方向 | 删失 |
|---|---|---|---|---|
| 每日河流 | 每天各说了多少，量在什么时候起落 | 自然日 | 分人 | 无 |
| 间隔分布 | 相邻两条消息之间等了多久 | 相邻间隔 | 不区分 | 无 |
| 回复速度 | 收到消息后，对方（或我）多快接上 | 换人机会 | 有方向 | 12 小时右删失 |

- 三者不可互相替代：间隔分布把双方、连发、跨小时都混在一起；回复图只取说话人切换，且必须处理删失。河流图提供量级背景（哪几天贡献了大部分间隔）。
- **只留在文字里、不画图**：口径定义（12 小时删失、机会=说话人切换、桶边界）、Wilson 的独立样本假设、「回消息 ≠ 读到」、样本只覆盖本机已同步记录、H3 的 log-rank 结果与 p 值、替代口径敏感性（放读数行文字，不画第二套柱）。
- **不新增的图**：逐日总量条带——与附录 `chart-daily-bar`（总量 + 7 日均线）重复，且会迫使河流图引入第二纵轴；间隔累计不另设第三个面板——用同一图的上轴表达；不做把两人 1/5/30 画成误差带以外的装饰性图形。

---

## 7. 后端字段核对与最小改动

### 7.1 河流图

所需字段全部存在：`daily[].date/total/me/peer/text/ma7`、`overview.peak/active_days/longest_gap/gap_start/gap_end`、`meta.days`。**无需后端改动。**

### 7.2 间隔图

所需字段全部存在：`rhythm.gaps/p10/p25/median_sec/median_min/p75/p90/p99/within_1/within_5/within_30/within_60/longest_min/median_bucket/hist[{label,n,share}]`。累计占比由 `hist[].n` 在前端整数累加，**无需后端改动。**

### 7.3 回复图

已有：`opportunities/censored/median_min/within_1/within_5/within_30/alt_within_5/risk/km`。

缺：每个阈值处**精确的分子计数**与 **Wilson 95% 区间**。最小改动（只加字段，不改任何现有定义）：

```python
import math  # analysis.py 顶部新增

def wilson_ci(k: int, n: int, z: float = 1.959963984540054):
    """Wilson score interval for k successes out of n, returned in percent."""
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * max(0.0, center - half), 2),
            round(100 * min(1.0, center + half), 2)]
```

在 `response()` 的每人结果里追加（零机会分支同样补 `None/0`，保持键稳定）：

```python
counts = {t: int((part.time <= t).sum()) for t in (60, 300, 1800)}
# ...
'within_1_n': counts[60],  'within_1_ci': wilson_ci(counts[60], len(part)),
'within_5_n': counts[300], 'within_5_ci': wilson_ci(counts[300], len(part)),
'within_30_n': counts[1800],'within_30_ci': wilson_ci(counts[1800], len(part)),
```

**为什么 Wilson 在这里成立**（写进图注/测试，不是口头约定）：
- `_opportunities` 的删失只发生在 `horizon = 12h`（`analysis.py:157-160`），演示数据实测删失时间唯一值为 43,200 秒。
- 因此 60/300/1800 秒之前没有任何删失，KM 估计 `1−S(t)` 等于 `#(time ≤ t) / n`（已数值核对：35/570=6.1%，142/570=24.9%，375/570=65.8%）。
- 若未来改动 horizon，使删失早于阈值，Wilson 不再等价。**必须加一条测试**锁定 `time[~event]` 全等于 horizon；不满足时该字段返回 `None`，前端自动不画须。

口径边界：`within_*` 用 `≤`（含恰好 60/300/1800 秒）；分桶用 `[low, high)`。两者可能在边界秒上差 0.1 个百分点（演示数据 ≤5 分为 40.1% vs 桶累计 40.02%），属口径差异，图注已有说明。

### 7.4 不改的文件

`server.py`、`report.py`、`conclusions.py`、`hypothesis.py` 不需要改（payload 透传，HTML 内联静态资源）。`conclusions.story` 的句子保留原文。

---

## 8. 实现清单（第 2 阶段）

### 8.1 DOM（`src/wechat_insight/static/index.html`）

| 位置 | 改动 |
|---|---|
| `:34-36` | 在 `#chart-daily-line` 与 `#river-caption` 之间加 `<div class="story-readout" id="river-readout"></div>`；静态图注改为准确表述 |
| `:40-41` | 加 `<div class="story-readout" id="gap-readout"></div>` |
| `:44` | figcaption 改为「1 / 5 / 30 分钟内接上的比例…」 |
| `:45-46` | 加 `<div class="story-readout" id="reply-readout"></div>` 与 `<p class="caption" id="reply-ci-note"></p>` |

### 8.2 JS（`src/wechat_insight/static/app.js`）

| 函数 | 改动 |
|---|---|
| 新增 `readout(id, items)` | 渲染读数行；`items = [[label, value], …]`；null → 「—」；同时负责清空 |
| `renderRiver` `:186-201` | 峰值 `markLine`、空档 `markArea`、tooltip 扩展、`river-readout`、图注扩展 |
| `renderGaps` `:478-504` | 全 16 桶、按索引高亮、第二 x 轴 + 累计阶梯线、tooltip 累计、`gap-readout`、图注扩展 |
| `renderReplyBars` `:506-532` | 3 档、Wilson 须、`{a} {c}%` 标签、`decal`、tooltip k/n、0 机会处理、`reply-readout`、`reply-ci-note` |
| `renderStory` `:534-551` | 不删句子；只在必要时清空新增读数行 |

### 8.3 CSS（`src/wechat_insight/static/style.css`）

```css
.story-readout{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:8px 14px;margin:12px 0 0}
.story-readout .readout{border-top:1px solid var(--line);padding-top:9px;min-width:0}
.story-readout small{display:block;color:var(--muted);font-size:11.5px;line-height:1.5}
.story-readout strong{display:block;font:500 16px/1.4 Georgia,var(--serif);font-variant-numeric:tabular-nums;margin-top:3px;overflow-wrap:anywhere}
@media(max-width:600px){.story-readout{grid-template-columns:repeat(2,minmax(0,1fr))}}
```

高度：`.story-charts .chart.tall` 360 → 400；`@media(max-width:600px)` 下 300 → 360。其他尺寸不变。

### 8.4 Python（`src/wechat_insight/analysis.py`）

- 顶部 `import math`。
- 新增 `wilson_ci(k, n)`。
- `response()` `:171-203`：追加 `within_*_n` / `within_*_ci`；零机会分支补齐键。

### 8.5 测试（`tests/test_analysis.py`）

- `test_wilson_ci_known_value`：k=142, n=570 → `[21.54, 28.62]`（容差 0.01）。
- `test_within_counts_reproduce_percentages`：`round(100*k/n,1) == within_*`。
- `test_censoring_happens_only_at_horizon`：所有删失时间 == 43,200。
- `test_gap_hist_covers_every_gap`：`sum(hist.n) == rhythm.gaps`。

---

## 9. 验收清单

### 9.1 自动

1. `pytest -q`：全部通过（含新增 4 项）。
2. 演示渲染：`python -m wechat_insight serve --demo --open` → 选「演示好友」→ 状态应为「完成 · 2,280 条消息」，且页面顶部**没有**「部分图表无法显示」。
3. 重载两次，比较三张图的 `getOption()` 序列化结果（D10：确定性）。

### 9.2 浏览器逐图检查（控制台断言）

在线页面用 `currentData`，离线报告用 `window.__INSIGHT__.data`：

```js
const opt = id => echarts.getInstanceByDom(document.getElementById(id)).getOption();
const D = window.__INSIGHT__ ? window.__INSIGHT__.data : currentData;

// 河流：所有日期都在轴上，两系列都在，轴域覆盖数据
const river = opt('chart-daily-line');
river.xAxis[0].data.length === D.daily.length;
river.series.map(s => s.name);                       // 含 我 / 对方
river.yAxis[0].min <= -Math.max(...D.daily.map(r => r.peer));
river.yAxis[0].max >=  Math.max(...D.daily.map(r => r.me));

// 间隔：16 个桶，计数合计 == gaps
const gaps = opt('chart-gaps');
gaps.yAxis[0].data.length === 16;
gaps.series[0].data.map(d => typeof d === 'object' ? d.value : d)
  .reduce((a, b) => a + b, 0) === D.rhythm.gaps;

// 回复：三档、两人、0–100
const reply = opt('chart-reply-bars');
reply.yAxis[0].data.join('|') === '1 分钟内|5 分钟内|30 分钟内';
reply.series.filter(s => s.type === 'bar').length === 2;
reply.xAxis[0].min === 0 && reply.xAxis[0].max === 100;
```

人工逐项核对（打开实际成品，D09/T14）：
- 峰值竖线标签在首/中/末日期都不越界；空档底纹不遮数据。
- 间隔图 16 行在 1120px 与 600px 下都完整可见；上轴 0/25/50/75/100 不重叠；中位高亮正确。
- 回复图 6 根柱 + 6 条须 + 姓名标签不重叠；斜纹在浅色柱上可辨；图例与柱色一致。
- 读数行在 1120 / 900 / 600px 三档换行正常，无溢出。
- 图注数字与工具提示一致（抽查：峰值、中位、≤30 分、5 分钟比例）。

### 9.3 边界用例

| 用例 | 操作 | 期望 |
|---|---|---|
| 单日 | 开始=结束=2026-12-08 | 河流柱形；读数「观测 1 天」；均值显示「不足 7 天」 |
| 短窗口 | 起止相差 5 天 | 均值模式前 6 天无点；图注说明 |
| 只有一条消息 | 极窄日期范围 | 三图各自占位，读数行清空，无 JS 报错 |
| 单方发言 | 用已有单测的数据路径 | 回复图该人 0 机会，不画 0% 柱 |
| 无正文 | 合成数据 | 河流/间隔/回复不受影响（词图不属本主题） |

### 9.4 离线报告

1. 全量：`/api/report?demo=1&contact=演示好友` → 打开 HTML → 三图 + 读数行 + KaTeX 正常。
2. 仅故事：同 URL 加 `&sections=story` → 非故事章节被移除后，三图仍渲染（`bootOffline` 在 `renderAll` 之后删节点，图表已挂载）。
3. 打印/PDF 预览：图不被截断，读数行不跨页断裂。

### 9.5 如何证明“信息不减少”

- 以 §3.4 / §4.4 / §5.4 的三张映射表为清单，逐行勾选，并在「证据」列记录：`getOption()` 里的字段、截图路径、或控制台断言结果。
- 对照“改版前清单”（§3.1 / §4.1 / §5.1）逐项签名：每一行的“旧信息”在 after 表里必须有且仅有一条落点。
- 对新增读数抽查重算：在 Python 里用同一 payload 重算峰值、中位、≤30 分、Wilson 区间，与页面显示比对（D01）。
- 任何 NOT_CHECKED 项不得记为通过（AGENTS §6）。

---

## 10. 已发现但不在本主题内修的问题（记录）

1. 河流图 7 日均值（7 个完整日）与附录 `ma7`（`min_periods=1`）两套口径，同页并存。
2. `daily.system` 恒为 0（系统消息在 `prepare` 已剔除），字段实际是死数据。
3. `PEAK HOUR` story 卡是小时峰值，与河流图的峰值日不是同一统计量，卡片标题容易误读。
4. `renderReplyBars` 对 0 机会的人画 0% 并称「没有降到一半」（本设计已修）。
5. 间隔图中位高亮按标签字符串匹配（本设计已改为索引）。
6. 静态图注「纵轴按对数宽度取整」表述不准确（本设计已改）。

---

## 11. 待决策

1. **是否允许在第 2 阶段改 `analysis.py`**（新增 6 个计数 + 6 个区间字段 + `wilson_ci`）。推荐允许：精确、可单测；否则前端只能用四舍五入后的百分比反推分子，区间会略有偏差。
2. **是否保留间隔图的累计阶梯线（第二 x 轴）**。推荐保留：它是不等宽桶下唯一可比的比例视图；若想去掉，读数行与 tooltip 仍完整，信息不减，只是少一个连续视图。
3. **是否同意 `conclusions.py` 零改动**（只改图注与读数行）。推荐零改动，避免与其他子会话的文案改动冲突。

---

## 12. 可追溯记录（AGENTS §6）

```yaml
id: fig_river
question: 每天双方各说了多少，量在什么时候起落，空档有多长
display: chart
source: /api/analysis → data.daily（analysis.daily_series）
transform: 自然日补全，0 条日保留；7 日均值为前端 7 个完整自然日窗口
chart: 上下镜像折线+面积（单日柱）
encoding: x=自然日；y=条/日；我=绿上、对方=玫瑰下；纵轴对称 ±lim，lim 向上取整到首位×10
uncertainty: 不适用（描述性计数，无抽样/删失）
rules: [C01, D01, D03, D04, D05, D07, D09, D10]
output: chart-daily-line + river-readout + river-caption
```

```yaml
id: fig_gaps
question: 相邻两条消息之间等了多久，多大比例的间隔很短
display: chart
source: /api/analysis → data.rhythm（analysis.rhythm）
transform: 相邻 ts 差分，保留 >=0；16 个 [low, high) 固定桶；无删失
chart: 横向直方图 + 累计占比阶梯线
encoding: x=条数（下轴，min 0）；x2=累计占比（上轴 0–100%）；y=区间自然顺序；中位桶玫瑰
uncertainty: 不适用（全量间隔，无抽样）
rules: [C04, D01, D02, D03, D04, D05, D09, D10]
output: chart-gaps + gap-readout + gap-caption
```

```yaml
id: fig_reply
question: 收到消息后，双方在 1/5/30 分钟内接上的比例是多少，不确定性多大
display: chart
source: /api/analysis → data.response.by_person（analysis.response）
transform: 说话人切换起点；12 小时右删失；Kaplan–Meier 累计接话
chart: 横向分组条形 + Wilson 95% 区间须
encoding: x=%；y=1/5/30 分钟；我=绿实心、对方=玫瑰斜纹；直接标注姓名
uncertainty: Wilson 95%，样本单位=接话机会，n=opportunities；同段对话内可能相关（区间偏窄）
rules: [C09, D01, D05, D07, D09, R01, R02]
output: chart-reply-bars + reply-readout + reply-caption + reply-ci-note
```

---

## 13. 第 2 阶段验收记录（2026-12-10）

验收环境：仓库 `.venv`（Python 3.12 / pandas 2.x）、`python -m wechat_insight serve --demo --port 8771`、无头 Chromium 1200×900（另有 600×900 移动检查）。演示数据 = `sample.frame()` 默认参数（110 天、seed 11、结束于验收当天），与服务器实际返回一致；下文 Python 重算均用同一份 `analysis.build` payload。

### 13.1 自动项

| 项 | 结果 | 证据 |
|---|---|---|
| `pytest` | 通过 | `37 passed, 84 warnings in 16.25s`，退出码 0（84 条均为既有的 pandas `dayofweek` 弃用警告，不属本主题） |
| 新增 4 项测试 | 通过 | `test_wilson_ci_known_value`（142/570 → [21.54, 28.62]）、`test_within_counts_reproduce_percentages`（`100·n/opp` 与 `within_*` 相差 ≤0.06pp）、`test_censoring_happens_only_at_horizon`（删失时间全部 = 43,200s）、`test_gap_hist_covers_every_gap`（16 桶合计 = `gaps`） |
| 演示渲染 | 通过 | 状态 `完成 · 2280 条消息 · 演示数据`；`currentData.failures` 不存在（无失败项）；页面无「部分图表无法显示」 |
| 确定性 | 通过 | 连续两次重载，三图 `getOption()` 序列化的 djb2 哈希均为 `2916672729` |

### 13.2 控制台断言（§9.2 原样执行）

| 断言 | 期望 | 实测 | 结论 |
|---|---|---|---|
| 河流 x 轴日期数 | = `daily.length` | 109 = 109 | PASS |
| 河流系列 | 含 我 / 对方 | `['我','对方']` | PASS |
| 河流轴域覆盖数据 | `min ≤ -peer`、`max ≥ me` | `[-70, 70]`，me 63、peer 53 | PASS |
| 峰值 markLine | 峰值日 | `[{xAxis:'2026-12-08'}]` | PASS |
| 空档 markArea | `gap_start–gap_end` | `2026-08-24 – 2026-08-30` | PASS |
| 间隔桶数 | 16 | 16 | PASS |
| 间隔计数合计 | = `rhythm.gaps` | 2279 = 2279 | PASS |
| 累计线末端 | 100% | `[100, 15]` | PASS |
| 上轴范围 | 0–100 | `[0, 100]` | PASS |
| 回复类别 | 1/5/30 分钟 | `['1 分钟内','5 分钟内','30 分钟内']` | PASS |
| 回复系列 | 2 柱 + 2 须，各 3 点 | `bar×2(3)`、`custom×2(3)` | PASS |
| 回复轴 | 0–100 | `[0, 100]` | PASS |
| 回复柱值 | 5/30 档与原值一致 | 我 `[6.1, 24.9, 65.8]`、对方 `[6.7, 23, 66]` | PASS |

### 13.3 读数行 / 图注与 Python 重算对照

同一次加载，页面读数 vs 同一 payload 的 Python 重算（`analysis.build(sample.frame())`）：

| 图 | 读数项 | 页面 | 重算 | 一致 |
|---|---|---|---|---|
| 河流 | 观测天数 | 109 天 | 109 | ✓ |
| 河流 | 无消息天数 | 51 天 | 51 | ✓ |
| 河流 | 活跃日占比 | 53.2% | 58/109 = 53.2% | ✓ |
| 河流 | 单日峰值 | 116 条（12/08） | 2026-12-08 / 116 | ✓ |
| 河流 | 末 7 日合计均值 | 42.4 条 | 42.4（截至 12-09） | ✓ |
| 河流 | 最长空档 | 7 天（08/24–08/30） | 7 / 2026-08-24–08-30 | ✓ |
| 间隔 | 间隔数 | 2,279 | 2279 | ✓ |
| 间隔 | P25 / 中位 / P75 / P90 | 2.5 分 / 7.4 分 / 19.6 分 / 1.3 时 | 153s / 442s / 1178s / 4826s | ✓ |
| 间隔 | 最长间隔 | 7.5 天 | 10735.3 分钟 | ✓ |
| 间隔 | 中位桶 | 「5–10 分」加深 | `median_bucket = 5` | ✓ |
| 回复 | 机会 / 删失 | 570/18、570/11 | 570/18、570/11 | ✓ |
| 回复 | 中位等待 | 15.22 / 16.33 分 | 15.22 / 16.33 | ✓ |
| 回复 | 5 分钟 Wilson 区间 | tooltip `[21.54, 28.62]` / `[19.72, 26.61]` | 同 | ✓ |
| 回复 | 敏感性 5 分钟 | 39.3% / 40.5% | 39.3 / 40.5 | ✓ |

图注实测（原文）：
- `river-caption`：「聊得最多的一天是 2026-12-08（116 条），其余日子按日期排列。 共 109 个自然日，其中 51 天没有消息。纵轴 ±70 条。」
- `gap-caption`：「中位间隔 7.4 分钟；深色柱是它所在的区间。 共 2,279 个间隔；≤1 分 11.5%、≤5 分 40.1%、≤30 分 83%、≤60 分 87.5%。 上轴是累计占比（灰色阶梯线），下轴是条数；累计按各区间上界累加（边界秒数计入下一区间），读数使用精确的 ≤ 口径；区间宽度不等，柱长是条数而非密度。」
- `reply-caption`：「我中位等待 15.22 分钟 · 对方中位等待 16.33 分钟」；`reply-ci-note`：「区间为 Wilson 95%，把每次接话机会视为独立观测；同一段对话内的多次机会可能相关，区间会偏窄。删失：12 小时内没有下一条。」

### 13.4 §3.4 / §4.4 / §5.4 映射表逐行核对

**河流（§3.4）**

| 旧信息 | after 落点证据 | 结论 |
|---|---|---|
| 我/对方每日条数、镜像面积 | `series=['我','对方']` 不变，截图上下镜像 | PASS |
| 0 条日留在时间轴 | x 轴 109 天 = `daily` 行数；其中 51 天无消息 | PASS |
| `lim` 取整与对称轴 | max(63,53) → ±70，轴域 `[-70,70]` | PASS |
| 每日 / 7 日均值切换 | 切换后 `/daily` 与 `/mean` 均正常；均值模式 `rolling` 未改 | PASS |
| 单日柱形回退 | 起止=2026-12-08 时 `type:'bar'` | PASS |
| tooltip 日期 + 两方条数 | 实测「2026-12-08 / 我：63 条 / 对方：53 条 / 合计：116 条 / 纯文本：116 条 / 7 日合计均值：35.3 条」（35.3 为截至 12-08 的窗口，读数行 42.4 为截至 12-09，口径相同窗口不同） | PASS |
| 峰值日句 | 图注原句保留 + markLine 定位 12/08 | PASS |
| 「纵轴按…取整」 | 动态图注「纵轴 ±70 条」，数值由同一 `lim` 得出 | PASS |
| 图例 我/对方 | legend 两人，与系列名一致，截图可辨 | PASS |
| （新增）最长空档 | markArea 08-24–08-30（7 天 <14，按设计不显示带内标签）+ 读数行 | PASS |
| （新增）活跃日占比 | 读数 53.2% | PASS |

**间隔（§4.4）**

| 旧信息 | after 落点证据 | 结论 |
|---|---|---|
| 16 桶中 `n>0` 的计数柱 | 16 桶全画，条数合计 2279 = `gaps`；零桶为空柱不占视觉 | PASS |
| 区间短→长自然顺序 | y 轴 `inverse:true` + 原 `hist` 顺序，截图自上而下递增 | PASS |
| `min:0` 条数轴 | 下轴 `min:0` | PASS |
| 中位区间高亮 | `median_bucket=5`（「5–10 分」）加深，中位 7.4 分落该桶 | PASS |
| tooltip 区间名/条数/占比 | 实测「10–30 分：557 个间隔（24.4%）累计到本区间：83%」 | PASS |
| 图注中位 + ≤30 分 | 原句保留，另加间隔数与 ≤1/5/60 | PASS |
| （新增）累计阶梯线 | 末端 100，上轴 0–100，图注解释口径 | PASS |
| （新增）分位数与样本量 | 读数 6 项（间隔数/P25/中位/P75/P90/最长） | PASS |

**回复（§5.4）**

| 旧信息 | after 落点证据 | 结论 |
|---|---|---|
| 5 / 30 分钟两档 × 两人 | 柱值 `[24.9,65.8]`、`[23,66]` 与 `by_person` 完全一致 | PASS |
| 0–100% 轴、`min:0` | x 轴 `[0,100]` | PASS |
| 柱端 `{c}%` | 改为 `{a} {c}%`，截图「我 24.9%」等 | PASS |
| axis tooltip 百分比 | 实测「我：24.9%（142/570） · Wilson 95% [21.54, 28.62]%」 | PASS |
| 每人中位等待句 | 图注原文保留 | PASS |
| 图例两人 | legend = 两人 | PASS |
| （新增）不确定性 | 2 条 custom 须 × 3 点，颜色 ink；截图可见 | PASS |
| （新增）机会数/删失数 | 570/18、570/11 | PASS |
| （新增）1 分钟档 | y 轴三类 | PASS |
| （新增）口径敏感性 | 39.3% / 40.5% | PASS |

### 13.5 边界用例（§9.3）

| 用例 | 结果 | 结论 |
|---|---|---|
| 单日（2026-12-08） | 柱形；读数「观测 1 天」；末 7 日「不足 7 天」 | PASS |
| 短窗口 5 天 + 均值模式 | 原期望「前 6 天无点」；实测整张图全 null、轴 ±1，改为占位「记录不足 7 个自然日…」，切回「每日」后正常挂载 | PASS（行为见 13.6，优于原设计） |
| 只有一条消息 / `gaps=0` | 未在 UI 构造出该范围 | NOT_CHECKED（占位分支与清空读数行的代码保留） |
| 单方发言 0 机会 | 单测 `test_response_with_only_one_sender_has_an_empty_series` 通过；UI 未构造 | NOT_CHECKED（UI） |
| 无正文 | — | NOT_CHECKED（不属本主题渲染路径） |
| 1200px | 16 行间隔完整、上轴刻度不裁切、读数行单行 | PASS |
| 900px | — | NOT_CHECKED |
| 600px | 读数行 2 列 ×257.5px，文档宽 585 无横向溢出 | PASS |
| 离线 `sections=story` | 报告 token `puCyGieBOL848-QCFTUXH-srRKfi3xVh`：`sections=['story']`、`hypothesisCount=0`、附录移除后三图仍挂载，无失败 | PASS |
| 打印/PDF 预览 | — | NOT_CHECKED |

### 13.6 实现中修正的问题

1. 峰值 markLine 只定义了 `peakLabel` 未传 `formatter`，标签显示原始日期并默认旋转 90°、右侧越界。修正：`formatter: peakLabel` + `rotate: 0`，峰值在最后 3 类时 `align:'right'`。
2. 间隔图上轴 `name:'累计占比'` 在右缘被裁（只剩「累」）。修正：去掉轴名，说明移入 `gap-caption`。
3. 回复柱端标签与 Wilson 端帽重叠。修正：`distance:14` + 半透明纸色底 `padding/borderRadius`。
4. 均值模式不足 7 天时整图为空（全 null、轴 ±1）。修正：显式占位并提示切回「每日」，不再渲染空图。
5. 顺带把中位高亮从「标签字符串匹配」改为 `median_bucket` 索引匹配（§10 第 5 条）。

### 13.7 仍存问题与偏差

1. **NOT_CHECKED**：`gaps=0`、单方发言的 UI 路径、900px 断点、打印/PDF 预览——均未实测，不得记入通过。
2. `reply-ci-note` 未按 §5.5 的灰度设想做「CI 字段缺失则不显示」的闸门；当前前后端同版本发布，CI 恒存在，故未加判断。若将来跨版本混用（旧后端 + 新前端），说明会显示而须不出现。已知，未修。
3. 河流 7 日均值与附录 `ma7` 的两套口径、`daily.system` 恒 0、PEAK HOUR 卡与峰值日不是同一统计量——均为既有问题，按约束未改（§10）。
4. 接话机会在同一段对话内可能相关，Wilson 区间偏窄；已在 `reply-ci-note` 明示。
5. 间隔桶边界 `[low, high)` 与读数 `≤` 口径在 60/300/1800 秒处有约 0.1pp 差异（如 ≤5 分：累计边界 40.0% vs 精确 40.1%），图注已写明「边界秒数计入下一区间，读数使用精确的 ≤ 口径」。
