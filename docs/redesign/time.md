# 「时间节律与总量」图表重设计（阶段 1：审查与设计）

> **目标**：审查并重设计 `chart-hourly`、`chart-weekday`、`chart-monthly-avg`、`chart-calendar`、`chart-daily-bar`、`chart-balance`、`chart-landscape`、`peak-timeline` 及其图注，保证重设计后**信息只增不减**，并给出可执行的实现与验收计划。
>
> **本阶段约束**：只写本文件，不修改源码，不 `git add` / `git commit`。未得到确认前不进入第 2 阶段。本文写作期间，工作区里的 `analysis.py`、`app.js`、`index.html`、`style.css`、`tests/test_analysis.py` 已有其他并行会话的未提交改动；本主题只新增了 `docs/redesign/time.md`（同目录的 `story.md`、`evidence.md` 来自其他会话），没有触碰源码。
>
> **行号说明**：文中的 `app.js:...` / `analysis.py:...` / `index.html:...` 行号是写作时读取到的版本。并行会话会把行号整体下移；阶段 2 请以**函数名、DOM id、代码片段**定位，行号只作近似参考。
>
> **主题边界**：只覆盖上述图表与图注。`chart-daily-line`（每日对话河流）、`chart-sync-null`、`chart-gaps`、`chart-reply-bars`、`chart-language`、`chart-words` 属于其他并行会话，本文只说明依赖关系，不提出修改。

---

## 0. 阅读与基线证据

已完整阅读：

- `C:\Users\Totheinfinity\Desktop\AGENTS.md`（数据可视化执行规范，I/C/D/R 规则与 T01–T15 验收用例）
- `README.md`、`docs/chart-rules-audit.md`
- `src/wechat_insight/static/index.html`（365 行）
- `src/wechat_insight/static/app.js`（1090 行）
- `src/wechat_insight/analysis.py`（425 行）
- `src/wechat_insight/conclusions.py`（297 行）
- 为确认字段来源，另读了 `src/wechat_insight/server.py`（`bundle` / `notes`）、`src/wechat_insight/report.py`（离线报告如何嵌入页面）、`src/wechat_insight/style.css`、`tests/test_analysis.py`。

基线（2026-12-10）：

- 读取原始版本时 `./.venv/Scripts/python.exe -m pytest -q`：**33 项通过**；写作期间并行会话加入新测试后，当前工作区为 **37 项通过**（仍 0 failed）。阶段 2 以当前工作区的通过数为起点，本主题新增 4 项后应在该数量上 +4。
- 演示数据：`sample.frame()` 默认 110 天、实际 `meta.days = 109`（2026-08-23 至 2026-12-09）、`meta.messages = 2280`、活跃日 58 天。
- 月度：`2026-08` 仅覆盖 9 天（`calendar_days = 9`，当月 31 天），`2026-12` 仅覆盖 9 天；中间三个月为整月。
- 热力图当前最大格：周六 23 时，`n = 113`，后端返回 `avg = 0.28`；按“平均每天”应为 `113 / 15 = 7.53`（该范围有 15 个周六）。见 1.3。
- 逐日 `ma7` 前 8 个值：`25.0, 12.5, 8.33, 6.25, 5.0, 4.17, 3.57, 0.0`。前 6 个是 `min_periods=1` 的部分窗口均值，不是 7 日完整窗口。见 1.4。

---

## 1. 共同数据口径与三个必须先处理的事实

### 1.1 本主题使用的 payload 字段

| 字段 | 内容 | 来源 |
|---|---|---|
| `meta` | `contact`、`first`、`last`、`days`（自然日跨度）、`messages`、`me`、`peer`、`text`、`types`、`source`、`timezone` | `analysis.build` / `server.bundle` |
| `daily[]` | `date`、`total`、`me`、`peer`、`text`、`system`、`ma7` | `analysis.daily_series`（`analysis.py:43-57`） |
| `monthly[]` | `month`、`total`、`me`、`peer`、`text`、`active_days`、`calendar_days`、`avg_active`、`avg_day`、`peak_date`、`peak_total`、`top5_share` | `analysis.monthly_series`（`analysis.py:60-76`） |
| `circadian.hourly[]` | `hour`、`me`、`peer`、`me_pct`、`peer_pct` | `analysis.circadian`（`analysis.py:280-283`） |
| `circadian.totals` | 我 / 对方各自消息总数（百分比分母） | 同上 |
| `circadian.heat[]` | `dow`（0=周一）、`hour`、`n`、`avg` | `analysis.py:284-288` |
| `circadian.peak` | 双方各自小时计数最大的小时，或 `null` | `analysis.py:321-322` |
| `overview` | `peak`、`active_days`、`longest_active`、`longest_gap`、`gap_start`、`gap_end`、`busiest_month` | `analysis.py:418-421` |
| `story` / `conclusions` | 文字读数，不新增统计量 | `conclusions.py` |

> 所有时间均按 `Asia/Shanghai` 自然日；`daily` 从第一条消息日期到最后一条消息日期逐日补齐，**没有消息的日期也会出现，`total = 0`**。这是所有日/月/日历图能显示空档的基础。

### 1.2 主题内图表与函数/容器对照

| 图 | 渲染函数 | 容器 id | 所在位置 | 相邻表格/图注 |
|---|---|---|---|---|
| 24 小时分布 | `renderHourly`（`app.js:330-339`） | `chart-hourly` | H5「一天里的活跃时段」 | `hourly-caption` + 静态归一化说明 |
| 星期 × 小时热力图 | `renderCircadian` 内的 heat 段（`app.js:372-397`） | `chart-weekday` | H5「一周里的活跃分布」 | `weekday-caption` |
| 月度图 | `renderMonthlyChart`（`app.js:249-260`） | `chart-monthly-avg` | H6「每月聊天量」 | `monthly-caption` + 静态说明；`monthly-table`（附录） |
| 日历热力图 | `renderCalendar`（`app.js:232-247`） | `calendar-months`、`chart-calendar` | D「日历、峰值与词云」 | `calendar-range`、`.calendar-legend`、`calendar-detail`、`note-form` |
| 逐日总量 + 7 日均线 | `renderDaily` 的 `chart-daily-bar` 段（`app.js:209-213`） | `chart-daily-bar` | 附录「时间与月度明细」 | `monthly-table`、`peak-table` |
| 每日我方占比 | `renderBalance`（`app.js:202-208`） | `chart-balance` | H1「每天谁说得更多」 | 上方 `story-balance` 总体占比卡 |
| 14 日窗口日均—突发性散点 | `renderLandscape`（`app.js:412-420`） | `chart-landscape` | H4 延伸诊断 | `landscape-note` |
| 最热闹的几天 | `renderPeaks`（`app.js:266-271`） | `peak-timeline` | D「最热闹的几天」 | `peak-table`、`peak-notes`（附录） |

### 1.3 事实 A：星期热力图的 `avg` 分母不是“天”，而是“该星期几的消息条数”

`analysis.py:285-288`：

```python
weekday_days = frame.date.dt.dayofweek.value_counts()
...
'avg': round(float(grid.loc[dow, hour] / max(1, weekday_days.get(dow, 1))), 2)
```

`frame` 每条消息一行，因此 `value_counts()` 得到的是**每个星期几的消息条数**，不是该星期几在日期范围内的自然日数。演示数据中周六 23 时：

- `n = 113`
- 当前 `avg = 0.28`（`113 ÷ 404`，404 是全部周六消息数）
- 按图注「这个星期几的这个小时平均条数」应为 `113 ÷ 15 = 7.53`（范围含 15 个周六）

后果：

1. 图注 `weekday-caption` 的「平均每天 0.28 条」与单位和事实不符。
2. 不同星期几的分母不同，导致“消息多的星期几”整体被抬高；例如周六消息总数 404、周四 260，当前热力图会把周末的相对强度额外放大。
3. `heat` 的 `n` 是真实计数，但没有展示；分母也无法从图上读出。

**处理建议**：这是实现与字段语义/图注不一致的纠正，不是新增统计口径。重设计默认按“该星期几在所选范围内的自然日数”作分母，并在 `heat` 行增加 `days`、`active_days`。若你要求冻结现有数值，退化为方案 B：保留原 `avg`，但把图注改成“该星期几消息占比”，并另加 `n`；信息价值明显降低。见第 7 节决策问题 1。

### 1.4 事实 B：`daily[].ma7` 前 6 天是部分窗口，但图上按完整 7 日均值呈现

`analysis.daily_series` 使用 `total.rolling(7, min_periods=1).mean()`（`analysis.py:53`），因此：

- 第 1 天 `ma7 = 当天总量`（演示 25.0）
- 第 2 天 `ma7 = 前两天平均`（12.5）
- ……
- 第 7 天才第一次得到完整 7 天窗口（3.57）

而 `renderDaily` 的图例直接叫「7 日均值」，`chart-daily-bar` 的 tooltip 也只显示数值，读者会把最前面的高值误读为“早期聊得更多”。另外，同一页 `renderRiver` 的 7 日模式使用 `rolling()`（`app.js:181-185`）严格要求完整 7 天并从第 7 天开始，所以页面里存在两种“7 日均值”定义。重设计不删除前 6 个值，而是增加 `ma7_n` 并把前 6 天标为“部分窗口”。

### 1.5 事实 C：首尾月覆盖不足整月，但月度图没有标记

`monthly_series` 的 `calendar_days = len(part)`（`analysis.py:71`）是“该月在所选范围内覆盖的天数”，不是当月天数。演示数据：

| 月份 | total | active_days | calendar_days | 说明 |
|---|---:|---:|---:|---|
| 2026-08 | 38 | 2 | 9 | 仅 8/23–8/31，当月 31 天 |
| 2026-12 | 341 | 6 | 9 | 仅 12/1–12/9，当月 31 天 |

当前 `monthly-caption` 给“最高月份”读数，静态说明写「首尾月份可能不满整月」，但柱子上没有任何标记；`总量` 模式下首尾月天然偏低，读者容易误读为趋势。

### 1.6 事实 D：其他信息缺口（重设计要补的）

- 日历图的颜色分档（0、1–10、11–50、51–150、151–300、301+）只在图例里以无数字的色块出现，读者无法从图上反解颜色对应的条数。
- 每日占比散点用同样大小的点表示 1 条可归属消息和 100 条可归属消息；低样本日的 0%/100% 与高样本日视觉权重相同。
- 14 日窗口散点只报告“跳过几个”，不报告跳过窗口的日期、日均与原因；被跳过的窗口在图上完全消失。
- 极坐标小时图的“对方”系列只靠颜色区分（折线模式已有虚线）；热力图/日历靠顺序色阶是可接受的，但极坐标柱需要补充非颜色编码。

### 1.7 规则适用性（AGENTS.md）

| 规则 | 本主题适用性 | 落实位置 |
|---|---|---|
| I01 | 不适用 | 本主题没有“单个标量独立成图”；峰值日等读数用卡片/表格/图注 |
| I02 | 适用 | `monthly-table`、`peak-table` 保留精确值；图只负责模式/趋势/分布 |
| I03 | 适用 | 第 4 节信息分工；同一信息不在多图重复编码 |
| I04 | 不适用 | 本主题没有诊断日志/失败实验图 |
| C01 | 适用 | 日/月/窗口均按时间自然顺序；缺口不连线（7 日线、14 日窗口） |
| C04 | 适用 | `chart-balance` 保留每日原始点；不只用 7 日线替代分布 |
| C05 | 适用 | `chart-landscape` 散点保留配对；不添加拟合/因果标注 |
| C06 | 适用 | 星期热力图：行列含义、色条、缺失单元、分母明确 |
| C07 | 适用 | 50% 对等线、30–70% 带、B=0 线、月度全期参考线 |
| D01 | 适用 | 所有图使用同一 `daily/monthly/circadian` 数据；不另建筛选 |
| D02 | 适用 | 0 与缺失分开；7 日部分窗口、跳过窗口、无归属日、范围外日期均有标记 |
| D03 | 适用 | 月份自然顺序、星期一到星期日、0–23 时、日期升序；不按数值重排 |
| D04 | 适用 | 所有柱/条形零基线；`hourly` 折线显式 `min: 0`；`landscape` y 保留 -1…1 |
| D05 | 适用 | 单位、分母、轴域写进轴名/legend/图注；不同单位不共轴 |
| D06 | 适用 | 顺序量用现有绿阶；50% 上下用现有双色；时间用顺序绿阶；不引入彩虹色 |
| D07 | 适用 | 我/对方在跨图保持绿/玫；对方折线虚线；极坐标对方加纹理（可选） |
| D08 | 适用 | 图注数字全部来自 payload；不写死演示值；不夸大因果/显著性 |
| D09 | 适用 | 不新增装饰性 3D/阴影；新增图例/参考线均承担读数或区分功能 |
| D10 | 适用 | 所有图可由 `analysis.build` + `app.js` 重建；固定种子逻辑不变 |
| R01/R02 | 不适用 | 本主题不画误差线、不做显著性标注；不虚构区间或星号 |
| R03/R04 | 不适用 | 不涉及训练/验证/测试或多次运行聚合 |
| R05 | 适用 | 7 日平滑、14 日窗口、`ma7_n` 均在 tooltip/图注标明方法与窗口 |
| R06 | 适用 | 被跳过窗口、缺失日、部分月、零消息日不被删除或隐藏 |

---

## 2. 逐图审查与重设计

> 每张图先列「现有信息清单」，再给 after 设计、before → after 映射和实现落点。
>
> 共同不变量：**旧信息不得删除、不得缩小轴域、不得隐藏分布、不得只留结论**。新增信息必须来自 `daily` / `monthly` / `circadian` / `meta` 等真实字段，或由这些字段做不改变筛选条件的简单派生。

---

### 2.1 `chart-hourly`：一天里的活跃时段

#### 2.1.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 我 `me_pct`、对方 `peer_pct`；极坐标柱状 / 直角折线两种模式 |
| 聚合口径与分母 | 按小时 × 发送方计数；`me_pct = 我该小时条数 ÷ 我的总条数 × 100`，对方同理；分母来自 `circadian.totals` |
| 单位 | % |
| 轴域/排序 | 角度轴 24 个小时，0→23 自然顺序，`startAngle: 90` 顺时针；半径轴 `min: 0`，`max: ceil(max/2)*2`；折线模式 x 轴 24 个小时，y 轴自动，**没有显式 `min: 0`** |
| 图内注释 | 无 |
| tooltip | 仅百分比；极坐标 `trigger: item`，折线 `trigger: axis` |
| 图注读数 | `hourly-caption`：双方各自峰值小时及该小时占比；静态「按各自的消息总量归一化，便于比较形状」 |
| 相邻表格 | 无；下方是 `circadian` 结论段落 |
| 缺失/删失/不确定性 | 24 个小时始终存在；无消息小时画 0；一方总数为 0 时该方所有占比为 0、`peak` 为 `null`，图注直接省略该方；没有显示双方总条数、没有提示低样本占比不稳定 |
| 规则风险 | D05（分母/单位未标出）、D07（极坐标只靠颜色）、D08（图注未给样本量） |

#### 2.1.2 After 设计

保留两种模式和两条系列不变，补充“读数所需的分母与样本量”，不改归一化方式：

1. **折线模式显式 `min: 0`**，半径轴保持 `min: 0`；不改变上界。
2. **tooltip 增加绝对条数**：小时、我方条数与占比、对方条数与占比、合计条数。绝对条数只进 tooltip，不新增第二根数值轴，避免把“条”和“%”强行共轴。
3. **`hourly-caption` 增加双方总条数与峰值条数**：例如「我 ${fmt(totals['我'])} 条、对方 ${fmt(totals['对方'])} 条参与归一化；我最活跃在 ${HH}:00（${me_pct}%，${fmt(me)} 条），对方最活跃在 ${HH}:00（${peer_pct}%，${fmt(peer)} 条）；0 点表示该小时无消息，不是缺失。」所有占位符都由 `data.circadian.totals/hourly/peak` 填充；一方总数为 0 时明确写「该方无消息，占比不适用」。
4. **极坐标的对方柱加细纹理（ECharts `decal`）**，折线模式继续用虚线；不改变颜色系统。若你反对纹理，可退化为“图例 + 图注明确说明”，但 D07 的“不只靠颜色”只能部分满足。
5. **峰值标记（可选）**：折线模式下在各自峰值小时画一个无标签的 `markPoint`，hover 显示数值；极坐标不加标记，峰值仍由图注给出。避免两个峰值同小时时标签重叠。
6. 不新增合计系列，不把双方合计画进同一张图；合计小时峰值由 DATA STORY 的 PEAK HOUR 卡片承担，避免重复编码。

#### 2.1.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 我/对方 24 小时 `me_pct` / `peer_pct` | 极坐标柱 / 折线 | 原样保留，两种模式都在 | 不删除任何模式或系列 |
| 各自峰值小时与占比 | `hourly-caption` | 保留，并补峰值条数 | 读数更完整 |
| 按各自总量归一化 | 静态图注 | 保留，动态图注补双方总条数 | 分母显式 |
| 无消息小时 = 0 | 图上 0 值 | 保留 0，图注说明“0 = 无消息，不是缺失” | 区分缺失与零 |
| 无绝对条数 | 无 | tooltip 增加 `me`、`peer`、合计 | 新增真实计数 |
| 一方无消息时图注省略 | 图注缺失 | 明确写“该方无消息，占比不适用” | 不再静默 |
| 极坐标只靠颜色 | 柱色 | 对方柱加纹理；折线继续虚线 | 非颜色编码 |
| y 轴自动下限 | 折线 y 轴 | 显式 `min: 0` | D05 |

#### 2.1.4 实现

- 函数：`renderHourly(data)`（`app.js:330-339`）。
- 容器/图注：`chart-hourly`、`hourly-caption`（均在 `index.html:236-239`）。
- 后端：无需新增字段，`circadian.hourly[].me/peer`、`circadian.totals`、`circadian.peak` 已存在。
- 具体改动：
  - `series` 的极坐标分支给 `itemStyle` 加 `decal`（仅对方）。
  - `yAxis` 折线分支改为 `{...yAxis('%'), min: 0}`。
  - `tooltip.formatter` 读取 `rows[dataIndex]`，输出 `hour`、`me`、`me_pct`、`peer`、`peer_pct`、`me+peer`。
  - `caption('hourly-caption', ...)` 拼接 `data.circadian.totals` 与 `data.circadian.peak`。
  - 可选 `markPoint`：折线系列 `data` 不变，增加 `markPoint.data` 为峰值点；不显示 label。
- 规则落点：D01（同一 `circadian` 数据）、D05（显式百分比/下限）、D07（纹理/虚线）、D08（图注含真实计数）。

---

### 2.2 `chart-weekday`：星期 × 小时热力图

#### 2.2.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 7×24 = 168 个格子；`n` 是该格消息数，`avg` 是当前后端值（错误分母，见 1.3） |
| 聚合口径与分母 | `grid[dow,hour]` 计数 ÷ `weekday_days[dow]`；`weekday_days` 实际是**该星期几的消息条数**，不是天数 |
| 单位 | 图注称「平均每天条数」，实际不是 |
| 轴域/排序 | x 轴 0–23 自然顺序；y 轴周一→周日，`inverse: true`；`visualMap` 0–`max`，顺序 5 色 |
| 图内注释 | 无；`visualMap` 有 0–max 的 2 位小数刻度 |
| tooltip | 星期几、小时、`avg` |
| 图注读数 | `weekday-caption`：最活跃格子的 `avg` 与颜色说明 |
| 相邻表格 | 无 |
| 缺失/删失/不确定性 | 网格用 `reindex` 补满 168 格；没有该星期几的短范围也会显示 0；零消息与“无该星期几”不可区分；没有分母、没有原始 `n` |
| 规则风险 | D01（实现与图注不一致）、D02（缺失与 0 混淆）、D06（顺序色阶正确但缺分母说明）、D08 |

#### 2.2.2 After 设计

1. **修正分母**：`avg = n ÷ 该星期几在所选范围内的自然日数`；新增 `days`（自然日数）与 `active_days`（其中有消息的天数）。
2. **tooltip**：星期几 + 小时 + `avg` 条/天 + 该格合计 `n` + 分母 `days` + 有消息天数 `active_days`。
3. **缺失格**：`days === 0` 的星期几不画 0，数据中置 `null`（不进入 `values`），并在 `weekday-note` 明确「空白 = 范围内没有该星期几」。这样短日期范围不会伪造“0 条/天”。
4. **`weekday-note`**：列出每个星期几的分母，例如「分母（自然日/其中有消息）：周一 16/10、周二 16/8、周三 16/8、周四 15/7、周五 15/8、周六 15/10、周日 16/7」。
5. **`weekday-caption`**：最活跃格读数改为「周六 23 时：平均 7.53 条/天（该格合计 113 条；分母 15 个周六）」，并说明颜色是顺序色阶。
6. **visualMap**：保持顺序色阶与 `min: 0`；`max` 用有效格子的最大值，不因 `null` 变成 `NaN`。
7. 不新增第二张热力图；不在图上叠加原始点（168 格已经足够密），原始 `n` 放 tooltip。

#### 2.2.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 168 格的 `n` | 后端字段，图上未用 | 全部保留；tooltip 显示 | 原始计数不丢失 |
| 168 格的 `avg` | 颜色 + tooltip + 图注 | 保留，但分母纠正为自然日数 | 同一信息放回正确单位 |
| 最活跃格读数 | `weekday-caption` | 保留，补 `n` 与分母 | 可复核 |
| 顺序色阶 | `visualMap` | 原样保留，`min: 0` | 不换色板 |
| 短范围没有该星期几 | 显示 0 | 显示空白 + `weekday-note` | 不再把缺失伪装成 0 |
| 无分母/无原始计数 | 无 | tooltip + `weekday-note` | 新增真实统计量 |

> 说明：修正后颜色和读数会变化，但 `n` 全部保留，读者仍能通过 tooltip 读取原始计数；这是把错误分母改为图注声明的分母，不是删除信息。若你选择方案 B（冻结 `avg`），则必须把图注改名为“该星期几消息占比”，并另加 `n`。

#### 2.2.4 实现

- 函数：`renderCircadian(data)` 的 heat 段（`app.js:372-397`）；**不要改**同一函数里的 `renderSyncNull(data)`（`app.js:373-374`），它属于其他主题。
- 容器/图注：`chart-weekday`、`weekday-caption`（`index.html:246-250`）；新增 `weekday-note` 放在 `weekday-caption` 之后。
- 后端（`analysis.py:273-288`）：
  - 用 `calendar_dates = pd.date_range(frame.date.min(), frame.date.max(), freq='D', tz='Asia/Shanghai')` 计算每个 `dow` 的自然日数；
  - 用 `frame.date.drop_duplicates()` 计算 `active_days`；
  - `heat` 行增加 `'days': int(calendar_days.get(dow, 0))`、`'active_days': int(active_days.get(dow, 0))`；
  - `avg` 改为 `round(n / days, 2) if days else None`；
  - 不改变 `frame` 的筛选、`prepare`、`daily` 或任何假设检验。
- 前端：
  - `values = data.circadian.heat.filter(r => r.days > 0).map(r => [r.hour, r.dow, r.avg])`；
  - `tooltip.formatter` 读取 `params.data`（把 `n/days/active_days` 挂在数据项上）；
  - `caption` 从有效格中取最大 `avg`，并带上 `n` 与 `days`；
  - `weekday-note` 用 `dowNames` 和每个 `dow` 的 `days/active_days` 生成。
- 规则落点：D01、D02、D06、D08。

---

### 2.3 `chart-monthly-avg`：每月聊天量

#### 2.3.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 三种模式：`avg` = 活跃日日均 `avg_active` + 自然日日均 `avg_day` 双柱；`total` = `total` 单柱；`active` = `active_days / calendar_days × 100` 单柱 |
| 聚合口径与分母 | 活跃日日均 = 月总条数 ÷ 有消息天数；自然日日均 = 月总条数 ÷ 覆盖自然日数；活跃比例 = 有消息天数 ÷ 覆盖自然日数；总量 = 月合计 |
| 单位 | 日均两条系列都是“条/天”，但分母不同（活跃日 vs 自然日）；总量“条”；活跃比例“%” |
| 轴域/排序 | x 轴月份字符串，按 `groupby('month')` 自然升序；y 轴 `min: 0`；活跃比例 `max: 100`；总量/日均上界自动 |
| 图内注释 | 无；`legend` 只写“活跃日日均”“自然日日均” |
| tooltip | 月总量、活跃日 `active_days/calendar_days`、`avg_active`、`avg_day`（三种模式都显示全部字段） |
| 图注读数 | `monthly-caption`：当前模式下最高月份的读数；静态「比例按你选的日期范围计算；首尾月份可能不满整月」 |
| 相邻表格 | `monthly-table`（附录）：月份、总量、我、对方、活跃天数、活跃日日均、单日峰值、前五占比 |
| 缺失/删失/不确定性 | 零消息月份会保留为 0 柱；首尾月覆盖不足整月，但图上无标记；没有参考线；双日均系列的分母差异只在图注括号里出现 |
| 规则风险 | D04（零基线已满足）、D05（双分母未在 legend 标明）、D08（静态说明“比例”不适用于所有模式）、C01（月份是区间，不适合折线） |

#### 2.3.2 After 设计

1. **保留三种模式和全部系列**；`avg` 模式仍是双柱，不删除 `avg_day`。
2. **首尾不完整月标注**：
   - 后端 `monthly[]` 增加 `partial: bool` 与 `month_days: int`（当月天数）。
   - 图上只对 `partial` 的柱子加斜纹理（`itemStyle.decal`），x 轴标签加 `*`。
   - `monthly-note` 列出不完整月：「`* 2026-08（覆盖 9/31 天）、2026-12（覆盖 9/31 天）；总量与日均不可与整月直接比较。`」
3. **legend 带分母/单位**：
   - `avg`：`活跃日日均（条/活跃日）`、`自然日日均（条/自然日）`；
   - `total`：`消息总数（条）`；
   - `active`：`活跃日占比（%）`。
4. **tooltip**：保留现有全部字段，增加 `覆盖 calendar_days/month_days 天（是否部分月）`；不增加年度或跨月比较。
5. **参考线**（真实、可复算）：
   - `avg` 模式：整体自然日日均 = `meta.messages / meta.days`，画水平虚线并标「全期自然日日均 X 条」；
   - `active` 模式：整体活跃日占比 = `Σactive_days / Σcalendar_days × 100`，画水平虚线并标「全期活跃日占比 X%」；
   - `total` 模式：不加参考线（首尾部分月会让“月均总量”误导），只用纹理和 `monthly-note` 提示。
6. **`monthly-caption`**：保留“最高月份”读数，并补该月 `total`、`active_days/calendar_days`、是否部分月；`avg` 模式同时说明两条柱的分母差异。
7. **`monthly-note`**：替换静态说明，按模式写口径；不再用“比例”一词覆盖所有模式。
8. 不把 `monthly-table` 的内容画进图里（`peak_total`、`top5_share` 留在表格），避免同一信息重复编码。

#### 2.3.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| `avg` 双柱 `avg_active` + `avg_day` | 图 | 原样保留，legend 补分母 | 不删除任一序列 |
| `total` 单柱 | 图 | 原样保留 | 不删除 |
| `active` 比例 | 图 | 原样保留 | 不删除 |
| 三种模式切换 | 按钮 | 原样保留 | — |
| tooltip 五个字段 | tooltip | 保留并加覆盖天数 | 信息更完整 |
| 最高月份读数 | `monthly-caption` | 保留并补总量/覆盖 | 可复核 |
| 首尾月可能不满整月 | 静态说明 | 纹理 + `*` + `monthly-note` | 从文字提示升级为图上标记 |
| 双日均分母差异 | legend 未标 | legend 明确写“条/活跃日”“条/自然日” | 不把不同分母藏在同一标签下 |
| 无参考值 | 无 | 全期日均/全期活跃占比虚线 | 新增真实参照 |
| 月份自然顺序 | x 轴 | 保留，不按数值排序 | D03 |

#### 2.3.4 实现

- 函数：`renderMonthlyChart(data)`（`app.js:249-260`）；`renderMonthly(data)` 的表格（`app.js:261-264`）可保持不变。
- 容器/图注：`chart-monthly-avg`、`monthly-caption`（`index.html:280-282`）；新增 `monthly-note` 替换 `index.html:282` 的静态 `<p class="caption">`。
- 后端（`analysis.py:60-76`）：
  - `month_days = pd.Timestamp(month + '-01').days_in_month`；
  - `partial = (part.date.iloc[0][8:10] != '01') or (part.date.iloc[-1][8:10] != str(month_days).zfill(2))`（按日字符串比较；也可用 `pd.Timestamp` 计算月末）；
  - 增加 `'month_days': int(month_days)`、`'partial': bool`；
  - 不改变 `total`、`avg_active`、`avg_day` 的计算。
- 前端：
  - `configs` 改为带 `label/unit` 的对象；
  - `data` 用对象项 `{value, itemStyle: r.partial ? {decal} : undefined}`；
  - `xAxis.axisLabel.formatter` 根据 `rows[index].partial` 加 `*`；
  - `markLine` 仅 `avg`/`active` 模式加到第一根系列；
  - `monthly-note` 按 `mode` 拼接。
- 规则落点：D03（月份自然顺序）、D04（零基线）、D05（单位/分母）、D06（顺序色阶/纹理不是数据色）、D08。

---

### 2.4 `chart-calendar`：日历热力图（月历 + 年度）

#### 2.4.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 月历：`calendar-months` 内的 HTML 日格；年度：ECharts `calendar` + heatmap，数据为 `[date, total]` |
| 聚合口径与分母 | 每格是自然日 `total`（我+对方+系统等全部消息）；没有分母，日历本身按天 |
| 单位 | 条/日；颜色分档固定：0、1–10、11–50、51–150、151–300、301+ |
| 轴域/排序 | 月历：周一在左、周日在右，3 个月一页；年度：ECharts 日历，`firstDay: 1`，按年 |
| 图内注释 | 月历：月份标题 `YYYY / MM`；年度：ECharts 月份标签；无分档数字 |
| tooltip | 月历：`title`/`aria-label` 仅「日期 + 总条数」；年度：`日期：N 条` |
| 图注读数 | `.calendar-legend`：无消息色块→高，没有数字阈值；`空白 = 无观测`；`calendar-range` 显示当前月份/年份；`calendar-detail` 点击后显示日期、总数、我/对方/纯文本 |
| 相邻表格 | `peak-timeline`/`peak-table` 是同日期的“峰值日”摘要；`monthly-table` 在附录 |
| 缺失/删失/不确定性 | 范围内 0 条 = 最浅色；范围外（首尾月的前后、年份外） = 空白；两者没有文字区分；分档非线性且无数字图例；没有同步完整性提示（只在总览 `notes`） |
| 规则风险 | D02（0 与范围外缺失）、D05（颜色分档未标数字）、D06（顺序色阶正确但阈值不可读）、D08 |

#### 2.4.2 After 设计

1. **保留月历/年度两种模式、分档色板、点击明细、日期注记表单**。
2. **图例数字化**：把 `.calendar-legend` 改成「条/日：0、1–10、11–50、51–150、151–300、301+」；保留「浅灰 = 范围内 0 条；空白 = 范围外无观测」。不改色值。
3. **月份标题带覆盖与合计**：
   - 整月：`2026 / 09 · ${calendar_days} 天 · ${fmt(total)} 条 · ${active_days}/${calendar_days} 天有消息`；
   - 部分月：`2026 / 08 · 覆盖 9/31 天（部分月）· 38 条 · 2/9 天有消息`（演示数据示例；数字由 `monthly` 字段填充）。
   - 数据来自 `data.monthly`（按 `month` 建 Map），无需新后端。
4. **日格 tooltip/aria 增加我/对方/纯文本**：`date · 总 N 条（我 a / 对方 b / 文本 t）`；年度模式的数据项改为对象 `{value:[date,total], me, peer, text}`，tooltip 读 `p.data`。
5. **`calendar-note`**：新增在 legend 后，说明分档、0/空白、当前范围、总天数/总条数、周一在左。例：「色阶为固定阈值（非线性）；浅灰 = 范围内 0 条，空白 = 范围外无观测；当前 2026-08 至 2026-12，共 109 天、2,280 条；周一在左。」
6. **年度模式**：保留 ECharts 日历；`calendar-note` 在年度模式也可见；`calendar-range` 显示年份；点击仍进入 `calendar-detail`。
7. 不把 `peak-timeline` 的“前 5 天”标记叠加到日历上；峰值日由相邻卡片承担，避免重复编码。
8. `note-form` 与 `dateNotes` 原样保留。

#### 2.4.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 月历 3 个月一页、周一开头 | HTML 网格 | 原样保留 | — |
| 年度 ECharts 日历 | `chart-calendar` | 原样保留 | — |
| 固定分档色板 | `.calendar-legend` + `heatLevel` | 原样保留，图例加数字阈值 | 颜色可反解 |
| 每格 `total` | 格子颜色/标题 | 保留；标题/aria/tooltip 补我/对方/文本 | 明细更完整 |
| 点击日期明细 | `calendar-detail` | 原样保留 | — |
| 日期注记 | `note-form` | 原样保留 | — |
| 空白 = 无观测 | 图例末尾 | 保留并明确“范围外”；浅灰 = 范围内 0 条 | 区分缺失与零 |
| 月份标题 | `YYYY / MM` | 增加覆盖天数、合计、活跃天数 | 首尾部分月可见 |
| 无数字阈值 | 色块 | 数字图例 | 新增可读性 |
| 无范围汇总 | 无 | `calendar-note` | 新增真实汇总 |

#### 2.4.4 实现

- 函数：`renderCalendar(data)`（`app.js:232-247`）；`chooseDay`（`app.js:225-231`）可保留，仅扩展标题/aria。
- 容器/图注：`calendar-months`、`chart-calendar`、`calendar-range`、`calendar-detail`、`note-form` 均在 `index.html:359-360`；修改 `.calendar-legend`，新增 `calendar-note`。
- 数据：`data.daily` 已有 `total/me/peer/text`；`data.monthly` 已有 `active_days/calendar_days/total`；**无需后端改动**（`month_days/partial` 若按 2.3 增加，可直接用于月份标题）。
- 前端：
  - 建 `monthMap = new Map(data.monthly.map(r => [r.month, r]))`；
  - 月份标题用 `${m.replace('-',' / ')}` + `monthMap.get(m)`；
  - `day-cell` 的 `title`/`aria-label` 加 `me/peer/text`；
  - 年度 `series.data` 用对象项，tooltip 读 `p.data`；
  - `caption('calendar-note', ...)` 拼接范围、天数、总条数、分档说明。
- CSS：`.month-title small`（若采用两行标题）与 `.calendar-legend` 的 `flex-wrap` 已存在；只加字号/间距，不换设计系统。
- 规则落点：D02、D05、D06、D08、D09（图例承担读数功能）。

---

### 2.5 `chart-daily-bar`：逐日总量与 7 日均线

#### 2.5.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 柱：`daily.total`；线：`daily.ma7` |
| 聚合口径与分母 | 柱 = 当日全部消息；线 = `rolling(7, min_periods=1).mean()`，前 6 天为部分窗口 |
| 单位 | 条/日；y 轴标签只写「条」 |
| 轴域/排序 | x 轴日期自然顺序（逐日补齐）；y 轴 `min: 0`，上界自动 |
| 图内注释 | 图例「当日消息」「7 日均值」；无部分窗口标记 |
| tooltip | 默认 axis tooltip，只显示两条系列数值；没有 `me/peer/text`，没有窗口天数 |
| 图注读数 | 无独立图注；附录标题「逐日总量与 7 日均线」 |
| 相邻表格 | 同属附录的 `monthly-table`、`peak-table` |
| 缺失/删失/不确定性 | 0 条日期的柱高为 0（不可见）；没有标记“这一天没有消息”；7 日均线前 6 天没有“部分窗口”提示；没有活跃日/空档率 |
| 规则风险 | D02（0 与缺失）、D04（零基线已满足）、D05（单位不精确）、R05（平滑窗口未标参数） |

#### 2.5.2 After 设计

1. **保留柱 + `ma7` 线**；`ma7` 的所有值（包括前 6 个部分窗口）都保留，不删除。
2. **部分窗口标记**：
   - 后端 `daily[]` 增加 `ma7_n`（1–7，窗口内实际天数）；`ma7` 计算不变。
   - 在图上用浅色 `markArea` 覆盖前 6 天，标「部分窗口（<7 天）」；如果总天数 ≤7，标记整个范围。
   - tooltip 显示「7 日均值（n/7 天）」。
3. **零消息日可见**：新增一个小的灰色点系列「无消息日」，在 `total === 0` 的日期于 y=0 画 3–4px 点；tooltip 写「0 条（当日无消息）」。不改变柱/线。
4. **`daily-caption`**：新增在图下，写「共 D 个自然日，A 天有消息（Z%）；前 N 天为不足 7 天的部分窗口；0 点表示当日无消息。」
5. **tooltip**：日期、`total`、`me/peer/text`、`ma7`（带 `ma7_n/7`）。
6. y 轴名称改为「条/日」；x 轴保持日期自然顺序；不加上界裁剪。
7. 不新增“严格 7 日线”第二条线；现有 `ma7` 加部分窗口标记已经能同时保留早期信息和方法透明度。也**不把前 6 天直接断线**：断线会删除现有 6 个值，违反“信息不减少”；改用浅色区带 + tooltip `n/7` 标注。

#### 2.5.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 每日 `total` 柱 | 图 | 原样保留 | — |
| `ma7` 全部值 | 图 | 原样保留（含前 6 个部分值） | 不删除早期信息 |
| 「7 日均值」图例 | legend | 保留；另加部分窗口区带/tooltip n/7 | 方法透明 |
| 0 条日期 | 不可见柱 | 保留柱，另加 0 点 | 空档可见 |
| y 轴「条」 | 轴名 | 改「条/日」 | 单位明确 |
| 无图注 | 无 | `daily-caption` | 新增天数/活跃日/窗口说明 |
| 无 me/peer | tooltip | tooltip 增加 | 明细更完整 |

#### 2.5.4 实现

- 函数：`renderDaily(data)` 中的 `chart-daily-bar`（`app.js:212`）；不要改同函数的 `renderRiver` / `renderBalance` 调用（`app.js:210`）。
- 容器/图注：`chart-daily-bar`（`index.html:364`）；新增 `daily-caption`。
- 后端（`analysis.py:43-57`）：`daily_series` 的列表推导改为 `enumerate(index)`，增加 `'ma7_n': min(7, position + 1)`；`ma7` 不变。
- 前端：
  - 柱/线数据不变；
  - `markArea` 加到线系列，范围 `rows[0].date` 到 `rows[Math.min(6, rows.length - 1)].date`；
  - 零点系列 `data: rows.map((r, i) => r.total === 0 ? [i, 0] : null)`，`symbolSize: 3`，`itemStyle.color` 用中性灰；
  - `tooltip.formatter` 用 `items[0].dataIndex` 取行；
  - `caption('daily-caption', ...)`。
- 规则落点：D02、D04、D05、R05（平滑窗口与参数）、D08。

---

### 2.6 `chart-balance`：每日我方占比散点 + 7 日均线

#### 2.6.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 散点：每天 `100 × me / (me + peer)`；线：7 日加权比例（7 日 `me` 合计 ÷ 7 日 `me+peer` 合计） |
| 聚合口径与分母 | 每日可归属消息 `me+peer`；没有可归属消息的日期为 `null`，不计算比例；7 日线要求连续 7 天且完整，从第 7 天开始 |
| 单位 | % |
| 轴域/排序 | x 轴日期自然顺序；y 轴 0–100%；30–70% 浅色带；50% 虚线 |
| 图内注释 | 50% 线、30–70% 带；没有图例解释点色 |
| tooltip | axis tooltip，`valueFormatter` 只显示百分比；没有 `me/peer/n` |
| 图注读数 | 静态说明「参考线为 50%，浅色带为 30%–70%（仅视觉参考）。无可归属消息的日子不计算比例。」；图上方 `story-balance` 卡显示总体占比与条数 |
| 相邻表格 | `story-balance` 总体占比卡；H1 的检验读数与结论 |
| 缺失/删失/不确定性 | 无可归属消息的日期没有点，但图上没有标记；点大小不区分 1 条与 100 条；7 日线缺口不解释；点色（≥50 绿 / <50 玫）没有图例说明 |
| 规则风险 | D02（缺失日不可见）、D05（点大小/分母未标）、D06（发散色未解释）、D08 |

#### 2.6.2 After 设计

1. **保留散点、7 日加权线、30–70% 带、50% 线**。
2. **点大小编码样本量**：`symbolSize = 4 + 8 × sqrt(n / maxN)`，`n = me + peer`（当日可归属条数）。tooltip 显示 `n`。不改变点的位置。
3. **缺失日可视化**：计算 `me + peer === 0` 的连续日期段，用浅灰 `markArea` 覆盖（`silent: true`），并在 `balance-note` 写「灰带 = 无可归属消息的自然日；系统消息不计入比例」。若缺失段很多，仍保留带，不加文字标签。
4. **tooltip**：日期、`me`、`peer`、`n`、每日占比、7 日加权比例（若 null 显示「—」）、是否无归属。
5. **`balance-note`**：替换静态说明，写「点大小 = 当日可归属条数；灰带 = 无可归属消息；7 日加权比例 = 7 日双方条数合计之比，从第 7 天开始，缺口不补；点色：≥50% 我方色，<50% 对方色。」
6. **50% 线加直接标签**「50%（对等）」；30–70% 带保留，图注说明是视觉参考。
7. **不新增总体占比水平线**：总体占比已在上方 `story-balance` 卡显示，避免重复编码；图的职责是“日间波动与 7 日趋势”。
8. 保留 `connectNulls: false`，不插值。

#### 2.6.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 每日占比散点 | 图 | 原样保留 | 不删除任何点 |
| 7 日加权线 | 图 | 原样保留，缺口规则写入图注 | 方法透明 |
| 30–70% 带 | `markArea` | 原样保留 | — |
| 50% 线 | `markLine` | 保留，加标签 | 更易读 |
| 无可归属消息日不计算 | 静态图注 | 保留，并加灰带 + `balance-note` 计数 | 缺失可见 |
| 点色 ≥50/<50 | 颜色 | 保留，图注解释 | 颜色语义明确 |
| 总体占比/条数 | `story-balance` 卡 | 原样保留，不在图里重复 | 分工清晰 |
| 无样本量 | 无 | 点大小 + tooltip n | 新增真实权重 |
| 无 me/peer | tooltip | 增加 | 明细更完整 |

#### 2.6.4 实现

- 函数：`renderBalance(data)`（`app.js:202-208`）。
- 容器/图注：`chart-balance`（`index.html:102`）；把 `index.html:103` 的静态 `<p class="caption">` 改为 `id="balance-note"` 并由 JS 更新。
- 数据：`data.daily[].me/peer/total/system` 已存在；无需后端。
- 前端：
  - 散点 `data` 改为对象项 `{value:[r.date, pct], n, itemStyle:{color: pct>=50?COLORS.me:COLORS.peer}}`；
  - `symbolSize` 用 `params.data.n`；
  - 计算缺失连续段 `runs`，加到散点系列的 `markArea.data`；
  - `tooltip.formatter` 用 `items[0].dataIndex`；
  - `markLine` 50% 加 `label:{show:true, formatter:'50%（对等）'}`；
  - `caption('balance-note', ...)`。
- 规则落点：D02、D05、D06（发散色以 50% 为中心）、D08、C07。

---

### 2.7 `chart-landscape`：14 日窗口日均—突发性散点

#### 2.7.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 每个点是一个 14 日窗口：x = 14 日总条数 / 14（日均），y = 活跃日间隔的突发性 `Bₙ`；点按时间顺序着色；相邻有效窗口用细线连接 |
| 聚合口径与分母 | 窗口宽 14 天、步长 7 天；只保留活跃日（`total > 0`）的间隔；`gaps.length < 3` 或窗口日期不连续则跳过；`Bₙ = (√(n+1)r − √(n−1)) / ((√(n+1)−2)r + √(n−1))`，`r` 为活跃日间隔的总体变异系数 |
| 单位 | x：条/天；y：无量纲 Bₙ，范围 -1…1 |
| 轴域/排序 | x `min: 0`、上界自动；y `min: -1`、`max: 1`；时间顺序由颜色和连线表达；首末点有文字标签 |
| 图内注释 | 首点「最早有效窗口」、末点「最近有效窗口」；无 B=0 参考线 |
| tooltip | 窗口起止、日均、`Bₙ` |
| 图注读数 | `landscape-note`：14 日窗口、每 7 天取样、有效窗口数、跳过数、与逐消息突发性的区别、不作关系分类 |
| 相邻表格 | 无；H4 的零分布直方图与结论是不同指标 |
| 缺失/删失/不确定性 | 跳过窗口只给总数，不给日期/日均/原因；窗口重叠 7 天但图注未说明；`Bₙ` 在活跃日少时不稳定，但没有 `n`；颜色是自定义棕色渐变，不属于现有顺序色板 |
| 规则风险 | D02（跳过窗口消失）、D06（时间顺序色阶应使用现有顺序色板）、D08（图注未给重叠/样本量）、C05（散点关系只在真实计算后标注） |

#### 2.7.2 After 设计

1. **保留散点、连线、首末标签、x/y 轴域**；不删除任何有效窗口。
2. **tooltip 增加窗口样本信息**：起止、14 日总条数、日均、活跃日数、间隔数 `n`、`Bₙ`。
3. **B=0 参考线**：`markLine` 在 y=0 画虚线，标签「B=0：与随机间隔水平相当」。说明负值更均匀、正值更成串；不把它说成显著性检验。
4. **跳过窗口表**：新增 `landscape-skipped` 容器/表格，列出每个被跳过窗口的起止、14 日总条数、活跃日数、原因（「活跃日少于 4（间隔 <3）」或「日期不连续」）。候选窗口数、有效数、跳过数写进 `landscape-note`。
5. **`landscape-note` 增加**：
   - 候选窗口 N（从第 14 天起每 7 天）、有效 V、跳过 S 及分原因计数；
   - 「相邻窗口重叠 7 天，点之间不独立；连线只表示时间顺序，不是趋势拟合」；
   - 「颜色浅→深 = 窗口时间从早到晚」。
6. **颜色改用现有顺序绿阶**（`heatPalette`，`app.js:215`），按时间排名映射到 5–6 档；首末标签保留。不引入新的棕色渐变。
7. **不新增趋势线/拟合线**：14 日窗口重叠、样本不独立，拟合会暗示不存在的独立性；H4/H6 已有各自检验。
8. 若没有有效窗口，保留 `placeholder`；若只有 1 个有效窗口，不画连线，只画点。

#### 2.7.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 有效窗口散点 | 图 | 原样保留 | 不删除 |
| 相邻有效窗口连线 | 图 | 原样保留，图注说明“仅时间顺序” | 避免误读为拟合 |
| 首/末窗口标签 | 图 | 原样保留 | — |
| x 日均、y Bₙ | 轴 | 原样保留 | — |
| 窗口起止/日均/Bₙ | tooltip | 保留，加总条数/活跃日/n | 更完整 |
| 有效/跳过计数 | `landscape-note` | 保留，加候选数与分原因 | 更完整 |
| 被跳过窗口 | 消失 | `landscape-skipped` 表 | 不再隐藏 |
| 时间颜色 | 自定义棕色 | 现有顺序绿阶 + 图注 | 与设计系统一致 |
| 无参考线 | 无 | B=0 虚线 | 新增真实参照 |
| 重叠 7 天未说明 | 无 | 图注 | 方法透明 |

#### 2.7.4 实现

- 函数：`renderLandscape(data)`（`app.js:412-420`）。
- 容器/图注：`chart-landscape`、`landscape-note`（`index.html:205-206`）；新增 `landscape-skipped`（放在 `landscape-note` 之后）。
- 数据：全部由 `data.daily` 计算；无需后端。
- 前端：
  - 循环中记录 `candidates` 与 `skipped[]`（`{start,end,total,active,reason}`），把 `active/gaps/total` 追加到点数组；
  - `colors` 改用 `heatPalette[Math.round(t * (heatPalette.length - 1))]`；
  - `markLine` 加到散点系列 `data:[{yAxis:0}]`；
  - `table('landscape-skipped', ['窗口起','窗口止','14 日总量','活跃日数','跳过原因'], ...)`，无跳过时 `hidden`；
  - `caption('landscape-note', ...)` 拼接候选/有效/跳过/重叠说明。
- 规则落点：D02、D06、D08、C05、R05（不把连线当拟合）。

---

### 2.8 `peak-timeline`：最热闹的几天

#### 2.8.1 现有信息清单

| 项 | 现状 |
|---|---|
| 数据系列 | 按 `total` 降序取前 5 个活跃日，再按日期升序排列；每张卡片显示日期、总条数、我/对方条数 |
| 聚合口径与分母 | 单日 `total`；没有排名、没有占全部消息比例 |
| 单位 | 条 |
| 轴域/排序 | 卡片网格，无坐标轴；日期升序 |
| 图内注释 | 无排名；无纯文本条数 |
| tooltip | 无（卡片直接显示） |
| 图注读数 | 标题「最热闹的几天」；说明「按消息量排序的前五日，按日期排列」 |
| 相邻表格 | `peak-table`：日期、总数、我、对方、纯文本；`peak-notes`：月度前 5 天占比、活跃日日均、自然日日均 |
| 缺失/删失/不确定性 | 少于 5 个活跃日时卡片变少；没有空状态以外的说明；没有占比/排名 |
| 规则风险 | D08（读数只有绝对值）、I02（精确值可读，适合卡片/表格） |

#### 2.8.2 After 设计

1. **保留 5 张卡片、按日期升序、日期/总数/我/对方**。
2. **增加排名与占比**：卡片小字改为「第 N 名 · 我 a / 对方 b · 占全部 X%」；`X = total / meta.messages × 100`。排名按 `total` 降序计算，显示时仍按日期升序。
3. **纯文本条数留在 `peak-table`**，不重复到卡片；卡片负责“哪几天最热闹”，表格负责“每天各类型明细”。
4. 少于 5 天时保留现有行为；没有活跃日时保留空状态。
5. 不加条形/迷你图：总数已经是大号数字，再画长度是重复编码。

#### 2.8.3 Before → After 映射

| 旧信息 | 旧位置 | 新位置 | 等价/更强理由 |
|---|---|---|---|
| 前 5 活跃日 | 卡片 | 原样保留 | 不删除 |
| 日期/总数/我/对方 | 卡片 | 原样保留 | — |
| 按日期排列 | 卡片顺序 | 原样保留 | 自然顺序 |
| 无排名 | 无 | 小字「第 N 名」 | 新增 |
| 无占比 | 无 | 小字「占全部 X%」 | 新增真实比例 |
| 纯文本条数 | `peak-table` | 保留在表格 | 分工，不重复 |

#### 2.8.4 实现

- 函数：`renderPeaks(data)`（`app.js:266-271`）。
- 容器：`peak-timeline`（`index.html:360`）；`peak-table`、`peak-notes` 不变。
- 数据：`data.daily`、`data.meta.messages` 已存在；无需后端。
- 前端：先按 `total` 降序生成 `rankMap`（`date -> rank`），再按日期升序渲染；计算 `share = 100 * total / meta.messages`。
- 规则落点：D08、I02、D09。

---

## 3. 图注与静态说明的 after 文案

| id | 现状 | after |
|---|---|---|
| `hourly-caption` | 双方峰值小时 + 占比 | 双方总条数 + 各自峰值小时/占比/条数 + 0 值说明；一方无消息时明确写“占比不适用” |
| `weekday-caption` | 最活跃格 `avg` + 颜色说明 | 最活跃格 `avg` 条/天 + 合计 `n` + 分母 `days` + 顺序色阶说明 |
| `weekday-note`（新） | 无 | 每个星期几的分母（自然日/有消息日）；空白 = 范围内无该星期几 |
| `monthly-caption` | 当前模式最高月读数 | 最高月 + 总量 + `active_days/calendar_days` + 是否部分月；`avg` 模式说明双分母 |
| `monthly-note`（新，替换静态说明） | 「比例按你选的日期范围计算；首尾月份可能不满整月。」 | 按模式写口径；列出部分月；说明 `*` 与纹理 |
| `calendar-note`（新） | 无 | 固定分档数字、0/空白、当前范围、总天数/总条数、周一在左 |
| `daily-caption`（新） | 无 | 自然日数、活跃日、空档率、部分窗口天数、0 点说明 |
| `balance-note`（新，替换静态说明） | 「参考线为 50%……无可归属消息的日子不计算比例。」 | 点大小、灰带、7 日加权口径、从第 7 天开始、点色含义 |
| `landscape-note` | 有效/跳过计数 + 区别说明 | 候选/有效/跳过 + 分原因 + 重叠 7 天 + 颜色时间顺序 + 连线非拟合 |
| `peak-timeline` 卡片 | 日期/总数/我/对方 | 加排名与占全部比例；纯文本留表格 |

所有数字必须由 `circadian.totals`、`circadian.heat[].n/days`、`monthly[].*`、`daily[].*`、`meta.messages/days` 直接生成；不得写死演示值。

---

## 4. 多张图之间的信息分工

| 读者问题 | 主要落点 | 单位/分母 | 不应重复到 |
|---|---|---|---|
| 一天里什么时候活跃？ | `chart-hourly` 形状（各自归一化） | % of 各自总条数 | 不在小时图里再画“合计条数”系列；合计峰值在 DATA STORY 卡片 |
| 星期几 × 小时的日常强度？ | `chart-weekday` | 条/天，分母 = 该星期几自然日数 | 不把 `hourly` 的 24 小时总量再画一遍；热力图增加的是星期维度 |
| 每天总量与空档？ | `chart-daily-line`（其他主题）、`chart-daily-bar`、`chart-calendar` | 条/日；`daily-bar` 加 7 日均线 | `daily-bar` 不重复拆我/对方（河流图负责）；日历不重复 7 日均线 |
| 每月总量/日均/活跃比例？ | `chart-monthly-avg` | 条、条/活跃日、条/自然日、% | `monthly-table` 保留精确值、峰值、前五占比；图不重复这些表格列 |
| 时间趋势是否单调？ | H6 检验文字（Mann–Kendall + Theil–Sen） | 条/30 天 | 不在月度柱上叠趋势斜率；月度图只负责月度水平/覆盖 |
| 每天谁说得更多？ | `chart-balance` | % of 当日可归属 | 总体占比在 `story-balance` 卡；图不重复总体水平线 |
| 聊天的成串程度？ | H4 零分布（逐消息/小时内间隔） vs `chart-landscape`（活跃日间隔） | 无量纲 B | 两者指标不同，图注明确区分；不共用 y 轴/不互相替代 |
| 哪几天最热闹？ | `peak-timeline` + `peak-table` | 条、占比 | 卡片给排名/占比；表格给纯文本等明细；日历不重复前 5 标记 |
| 数据完整性/同步缺口？ | 总览 `#notes`、README | — | 不在每张图重复“仅本机同步”；图内只处理各自可计算的缺失/样本量 |

**不同单位不共轴**：

- `hourly` 的“条”只进 tooltip，不进第二根轴。
- `monthly` 的 `avg_active`/`avg_day` 都是“条/天”，但分母不同；通过 legend 明确写“条/活跃日”“条/自然日”，不把“总量（条）”和“日均（条/天）”放同一模式。
- `balance` 的百分比轴固定 0–100；不把条数叠加到同一轴。
- `landscape` 的 x 是条/天、y 是无量纲 B；不把窗口总数直接当 y。

---

## 5. 实现计划汇总

### 5.1 后端（最小改动，不改筛选/统计定义）

| 文件:行 | 改动 | 理由 | 是否改变现有数值 |
|---|---|---|---|
| `analysis.py:43-57` | `daily_series` 增加 `ma7_n = min(7, position + 1)` | 标记部分窗口 | 不改 `ma7` |
| `analysis.py:60-76` | `monthly_series` 增加 `month_days`、`partial` | 标记首尾部分月 | 不改 `total/avg_*` |
| `analysis.py:284-288` | `circadian` 的 `heat`：分母改为该星期几的自然日数；增加 `days`、`active_days`；`days=0` 时 `avg=None` | 修正与图注不一致的分母 | **会改变 `avg` 的显示值**（见决策 1） |
| 其他 | 无 | — | — |

> 不修改 `prepare` 的日期筛选、发送方筛选、系统消息过滤，不修改 `daily/monthly` 的合计，不修改 `response/sessions/burstiness/language` 或任何假设检验。

### 5.2 前端（`app.js`）

| 函数 | 改动 | DOM id |
|---|---|---|
| `renderHourly`（330-339） | tooltip 计数、图注总数、折线 y `min:0`、可选峰值点、极坐标对方纹理 | `chart-hourly`、`hourly-caption` |
| `renderCircadian` heat 段（372-397） | 过滤 `days=0`、tooltip `n/days/active`、图注读数、`weekday-note`；**不碰 `renderSyncNull`** | `chart-weekday`、`weekday-caption`、`weekday-note` |
| `renderMonthlyChart`（249-260） | legend 单位、部分月纹理/`*`、参考线、tooltip 覆盖、`monthly-note` | `chart-monthly-avg`、`monthly-caption`、`monthly-note` |
| `renderCalendar`（232-247） | 月份标题覆盖/合计、日格 tooltip/aria、年度对象数据、`calendar-note`、数字图例 | `calendar-months`、`chart-calendar`、`calendar-note`、`.calendar-legend` |
| `renderDaily` 的 daily-bar 段（209-213） | `markArea` 部分窗口、零点系列、tooltip、`daily-caption` | `chart-daily-bar`、`daily-caption` |
| `renderBalance`（202-208） | 点大小、缺失灰带、tooltip、50% 标签、`balance-note` | `chart-balance`、`balance-note` |
| `renderLandscape`（412-420） | 跳过表、B=0 线、颜色改绿阶、tooltip、`landscape-note` | `chart-landscape`、`landscape-note`、`landscape-skipped` |
| `renderPeaks`（266-271） | 排名、占全部比例 | `peak-timeline` |

> `renderAll` 的 `safe(...)` 调用顺序不变；不新增图表容器，只在已有 figure/card 内增加图注或表格容器。`rerenders`（596-597）保持不变。

### 5.3 HTML / CSS

| 文件:行 | 改动 |
|---|---|
| `index.html:239` | `hourly-caption` 已存在；无需新增 |
| `index.html:249-250` | 在 `weekday-caption` 后加 `<p class="caption" id="weekday-note"></p>` |
| `index.html:282` | 把静态 `<p class="caption">比例按……</p>` 改为 `<p class="caption" id="monthly-note"></p>` |
| `index.html:359` | `calendar-legend` 改为带数字阈值的结构；其后加 `<p class="caption" id="calendar-note"></p>` |
| `index.html:364` | 在 `chart-daily-bar` 后加 `<p class="caption" id="daily-caption"></p>` |
| `index.html:103` | 静态 balance 说明改为 `<p class="caption" id="balance-note"></p>` |
| `index.html:206` | 在 `landscape-note` 后加 `<div id="landscape-skipped" class="spaced"></div>` |
| `style.css` | 仅加 `.month-title small`、`.calendar-legend` 数字标签的间距/字号；不换色板、不引入新框架 |

### 5.4 测试

新增/更新断言（不改变现有测试的语义）：

1. `test_weekday_heat_uses_calendar_days`：
   - `sum(row['days'] for row in heat if row['hour']==0) == meta.days`（每个 dow 的 days 之和 = 自然日跨度）；
   - 对任意 `days > 0` 的格子，`avg == round(n / days, 2)`；
   - `days == 0` 的格子 `avg is None`；
   - 用演示数据断言周六 23 时 `n=113, days=15, avg=7.53`（或按 fixture 的日期范围重算）。
2. `test_ma7_window_length`：
   - `daily[0]['ma7_n'] == 1`，`daily[6]['ma7_n'] == 7`；
   - 前 6 个 `ma7` 等于累计均值；
   - 第 7 个起等于连续 7 天均值。
3. `test_monthly_partial_flags`：
   - 演示 `2026-08`/`2026-12` 的 `partial is True`，中间月份 `False`；
   - `calendar_days <= month_days`；
   - `partial` 不影响 `total`。
4. `test_theme_payload_fields`（server）：
   - `/api/analysis?demo=1&contact=%E6%BC%94%E7%A4%BA%E5%A5%BD%E5%8F%8B` 返回 `daily[0].ma7_n`、`monthly[0].partial`、`circadian.heat[0].days`。
5. 现有 `test_monthly_totals_match_daily`、`test_daily_series_is_calendar_complete` 继续通过。

---

## 6. 验收清单

### 6.1 pytest

```bash
cd C:/Users/Totheinfinity/WorkBuddy/2026-12-03-21-32-07/wechat-chat-insight
./.venv/Scripts/python.exe -m pytest -q
```

- 当前工作区基线：**37 passed**（含并行会话新增测试）。
- 第 2 阶段完成后：在当前通过数上 **+4**（本主题新增 4 项断言），0 failed。
- 若更新了现有断言，必须在 PR/提交说明中写明原因；不得用 `-k` 跳过失败项。

### 6.2 演示数据渲染

```bash
./.venv/Scripts/python.exe -m wechat_insight serve --demo --open
```

或在页面点「查看演示」，联系人「演示好友」，点「查看记录」。

检查：

- 页面状态显示「完成 · 2280 条消息 · 演示数据」，无 `renderAll` 失败项。
- 打开「逐项统计检验与更多图表」后，H1/H4/H5/H6、D 日历、附录 daily-bar 均渲染。
- 浏览器控制台无 ECharts 报错、无 `NaN`/`null` 轴。
- 用演示数据核对：
  - 热力图周六 23 时图注应为 `7.53 条/天`（修正后），tooltip 显示 `n=113, days=15`。
  - 月度 2026-08、2026-12 有部分月纹理/`*`，`monthly-note` 列出 `9/31 天`。
  - 附录 daily-bar 前 6 天有部分窗口区带，tooltip 显示 `n/7`。
  - 日历图例显示数字阈值；2026-08 标题含 `覆盖 9/31 天`。

### 6.3 浏览器逐图检查

| 图 | 操作 | 通过标准 |
|---|---|---|
| `chart-hourly` | 点「时钟」/「折线」 | 两种模式都显示两条系列；折线 y 从 0 起；tooltip 有条数+百分比；图注有双方总条数与峰值条数；对方折线虚线/极坐标纹理 |
| `chart-weekday` | 默认 | 最活跃格图注与 tooltip 的 `avg/n/days` 一致；`weekday-note` 列出 7 个分母；短日期范围（如 3 天）下没有该星期几的格子为空白而非 0 |
| `chart-monthly-avg` | 依次点「日均」/「总量」/「活跃比例」 | 三种模式都能切换；`日均` 两条系列 legend 带分母；部分月纹理/`*`；`monthly-note` 随模式变化；`avg`/`active` 有参考线且数值可复算；总量模式无参考线 |
| `chart-calendar` | 月历翻页、切年度、点日期 | 数字图例；月份标题含覆盖/合计/活跃天数；点日期显示总数/我/对方/纯文本；年度 tooltip 同样有明细；空白与 0 条可区分；日期注记仍可保存/清除 |
| `chart-daily-bar` | 打开附录 | 柱+线都在；前 6 天有部分窗口标记；0 条日期有灰点；tooltip 有 total/me/peer/text/`ma7 n/7`；图注有自然日/活跃日/空档率 |
| `chart-balance` | 默认 | 点大小随可归属条数变化；无归属日期有灰带；tooltip 有 me/peer/n；50% 标签可见；7 日线从第 7 天开始且缺口不连线 |
| `chart-landscape` | 默认 | B=0 虚线；首/末标签；tooltip 有总条数/活跃日/间隔数；`landscape-note` 有候选/有效/跳过/重叠说明；`landscape-skipped` 表列出被跳过窗口与原因 |
| `peak-timeline` | 默认 | 5 张卡片按日期升序；每张有排名和占全部比例；与 `peak-table` 的日期/总数/我/对方一致 |

补充：

- 三种月度模式 × 两种小时模式 × 月历/年度 × 桌面/移动宽度（1120/900/600）至少各走一遍。
- 用 `?demo=1&start=2026-08-23&end=2026-08-25` 这类 3 天范围检查：热力图缺失星期几、月度只有部分月、日历空白、daily-bar 全为部分窗口。
- 检查 `aria-label`/`title`：日格、点、图例均可读出日期/数值/分母。

### 6.4 离线报告导出

```bash
./.venv/Scripts/python.exe -m wechat_insight export --demo --contact 演示好友 --out report-demo --sections story,overview,symmetry,burst,sync,trend,descriptive,appendix
```

`report-demo/` 是验收产物，验证后删除或加入 `.gitignore`，不要提交。

检查：

- 生成的 HTML 在断网/无本地服务时打开，ECharts 仍渲染（内嵌 `echarts.min.js`）。
- 本主题的 `chart-hourly`、`chart-weekday`、`chart-monthly-avg`、`chart-calendar`、`chart-daily-bar`、`chart-balance`、`chart-landscape`、`peak-timeline` 全部出现；新增图注/表格也在。
- 三种月度模式、polar/line、月历/年度在离线页仍可切换（`app.js` 已内嵌）。
- 打印预览不截断轴标签/图注；`@media print` 下不出现交互按钮。
- 离线页控制台无错误；`window.__INSIGHT__` 中新增字段存在。

### 6.5 「信息不减少」逐图对照表

| 图 | 旧信息（必须仍有落点） | 新落点 | 判定 |
|---|---|---|---|
| `chart-hourly` | 24 小时 × 2 系列的百分比；polar/line 两种模式；各自峰值读数；归一化说明；无消息小时为 0 | 原系列/模式全保留；峰值读数保留并补条数；归一化说明保留并补总条数；0 值说明保留；tooltip 新增计数 | 不减少，且分母/样本量更清楚 |
| `chart-weekday` | 168 格 `n`/`avg`；顺序色阶；最活跃格读数 | 168 格全保留（`n` 不变，`avg` 改正确分母）；色阶不变；读数保留并补 `n/days`；tooltip 有新分母；缺失格显式空白 | `n` 不减少；`avg` 纠正而非删除；缺失不再伪装为 0 |
| `chart-monthly-avg` | 三种模式；`avg_active` + `avg_day` 双柱；`total`；活跃比例；tooltip 五字段；最高月读数；首尾月提示；`monthly-table` 精确值 | 三种模式/全部系列保留；tooltip 全字段保留并补覆盖；最高月读数保留；首尾月从文字升级为纹理/`*`/note；表格保留 | 不减少 |
| `chart-calendar` | 月历/年度；固定分档色板；每格 total；点击明细；日期注记；空白/0 条 | 两模式/色板/点击/注记保留；total 保留并补 me/peer/text；图例数字阈值；月份覆盖标题；`calendar-note` | 不减少 |
| `chart-daily-bar` | 每日 total 柱；`ma7` 全部值；图例；零基线 | 柱/线全保留（含前 6 个部分值）；新增部分窗口标记、零点、tooltip 明细、图注 | 不减少 |
| `chart-balance` | 每日占比散点；7 日加权线；30–70% 带；50% 线；无归属日不计算；总体占比卡 | 全部保留；新增点大小、灰带、tooltip、50% 标签、图注；总体占比仍只在卡片 | 不减少 |
| `chart-landscape` | 有效窗口散点；连线；首末标签；x/y 轴；tooltip；有效/跳过计数；与逐消息 B 的区别 | 全部保留；新增跳过表、B=0 线、tooltip 样本量、重叠说明、绿阶颜色 | 不减少；被跳过窗口从“消失”变为可查 |
| `peak-timeline` | 前 5 活跃日；日期/总数/我/对方；按日期排列；空状态；`peak-table` 明细 | 全部保留；新增排名/占比；纯文本仍在表格 | 不减少 |

---

## 7. 需要你决策的问题

1. **是否批准修正星期热力图的分母？**
   - 推荐：是。把 `avg` 改为「该格消息数 ÷ 该星期几在范围内的自然日数」，并新增 `days/active_days`；图注才能兑现“平均每天”。
   - 若否：保留现有 `avg`，但必须把图注改成「该星期几消息占比」并另加 `n`；否则图注与数值不一致。两种方案都不删除 `n`。

2. **月度 `avg` 模式的双日均是否继续同轴？**
   - 推荐：继续同轴，但 legend 明确写「条/活跃日」「条/自然日」，并在 `monthly-note` 解释差值来自零消息日；这样保留两组信息且不增加面板。
   - 备选：拆成左右两个小面板（shared y），信息不变但布局变大；需要改 `chart-monthly-avg` 的 grid，不建议在 0.2.x 做。

3. **极坐标小时图的“对方”是否接受细纹理（decal）？**
   - 推荐：接受；这是不换色板的非颜色编码，满足 D07。
   - 备选：不加纹理，只在图注/图例说明颜色；D07 只能部分满足。

> 除上述三项外，其余改动按本文默认方案执行：不删除任何系列/模式/表格字段，不缩小轴域，不修改筛选条件，不引入新框架或新色板。

---

## 8. 阶段 2 实施顺序建议

1. 先做后端三个字段（`ma7_n`、`monthly.partial/month_days`、`heat.days/active_days`）并补测试；此时先不改前端，跑 `pytest` 确认当前基线 + 新增全部通过。
2. 再改 `renderCircadian` heat 段（只动 heat，不碰 `renderSyncNull`），在演示数据上核对周六 23 时 `7.53`。
3. 改 `renderMonthlyChart` + `monthly-note`，逐一检查三种模式。
4. 改 `renderCalendar` + 图例/`calendar-note`，检查月历/年度/点击。
5. 改 `renderDaily` daily-bar 段、`renderBalance`、`renderHourly`。
6. 最后改 `renderLandscape` + `landscape-skipped`、`renderPeaks`。
7. 全量浏览器逐图检查 + 离线导出 + 打印预览；把实际截图/控制台结果记录到提交说明或 `docs/redesign/time-verification.md`（阶段 2 再建）。

---

## 9. 阶段 2 验收（已完成项与实测）

验收环境：演示数据 2,280 条、109 个自然日（2026-08-23 至 2026-12-09）；Nimbalyst 内置浏览器，桌面 1440×1000、平板 900×900、移动 600×900；`pytest` 41 passed、0 failed。`renderAll` 返回失败项 `[]`；15 个已挂载图表的 option 中未出现 `NaN` / `Infinity`。

### 9.1 后端与测试

| 项 | 实测 |
|---|---|
| `daily[].ma7_n` | 首日 `1`，第 7 天 `7`；前 6 个 `ma7` 为累计均值，第 7 天起为完整 7 日窗口 |
| `monthly[].month_days/partial` | 2026-08 `9/31, partial=True`；2026-09、10、11 `partial=False`；2026-12 `9/31, partial=True` |
| `circadian.heat[].days/active_days` | 周六 23 时 `n=113, days=15, active_days=10, avg=7.53`；每个 dow 的 `days` 合计 = `meta.days` = 109 |
| 导出回归 | 新增字段导致 CSV `DictWriter` 报错，已把 `ma7_n`、`month_days`、`partial` 加进 `cli.py` 的导出字段；离线导出恢复成功 |

### 9.2 逐图检查（§6.3）

| 图 | 实测结果 | 判定 |
|---|---|---|
| `chart-hourly` | 时钟/折线均可切换；折线 `yAxis.min=0`；tooltip 显示 `23:00 / 我 295 条 25.47% / 对方 283 条 25.22% / 合计 578`；图注含双方总数 1,158 / 1,122 与峰值条数；极坐标对方柱有 decal，折线对方为虚线 | PASS |
| `chart-weekday` | 图注「周六 23 时：平均 7.53 条/天（该格合计 113 条；分母 15 个周六）」；tooltip 同值并含 `active_days=10`；`weekday-note` 列出周一 16/10 至周日 16/7；`visualMap.max=7.53`；短范围只保留有该星期几的行，其余 `days=0` 不画 | PASS |
| `chart-monthly-avg` | 日均/总量/活跃比例三种模式均可切换；日均 legend 为「条/活跃日」「条/自然日」；2026-08、2026-12 柱体有斜纹理且 x 标签带 `*`；`monthly-note` 列出 `9/31`；日均参考线 20.92 条，活跃比例参考线 53.2%，总量模式无参考线；tooltip 含 `覆盖 9/31 天（部分月）` | PASS |
| `chart-calendar` | 图例显示 0、1–10、11–50、51–150、151–300、301+；2026-08 标题「覆盖 9/31 天（部分月）· 38 条 · 2/9 天有消息」；日格 aria/title 含我/对方/文本；年度模式数据为对象且 tooltip 有明细；`calendar-note` 为 109 天、2,280 条；点击日期与注记保存/清除正常 | PASS |
| `chart-daily-bar` | 柱+线都在；前 6 天（08-23 至 08-28）有「部分窗口（<7 天）」区带；51 个 0 条日期有灰点；tooltip 含 total/me/peer/text 与 `ma7_n/7`；图注含 109 天、58 天有消息（53.2%） | PASS |
| `chart-balance` | 点大小按 `me+peer` 缩放（3/25/100 条对应约 5.3/7.7/11.4 px）；26 段无可归属灰带；tooltip 含 me/peer/n；散点数组与 `daily` 等长（无归属日保留 `null`，不 `filter`），`dataIndex` 与日期对齐（2026-08-24 显示 0/0，2026-09-02 显示 4/6）；50%（对等）标签可见；7 日线前 6 个为 null、第 7 天开始，`connectNulls=false`；图注说明点色 | PASS |
| `chart-landscape` | B=0 虚线及标签可见；首/末有效窗口标签保留；tooltip 含 14 日总量、日均、活跃日数、间隔数、Bₙ；图注含候选 14/有效 13/跳过 1 及重叠说明；跳过表列出 2026-08-23–09-05、48 条、3 个活跃日、原因；颜色改为顺序绿阶 | PASS |
| `peak-timeline` | 5 张卡片按日期升序；每张含「第 N 名」与占全部比例（如 2026-12-08 第 1 名、5.1%）；日期/总数/我/对方与 `peak-table` 一致 | PASS |

### 9.3 边界与离线

- 3 天查询 `2026-08-23` 至 `2026-08-25`：分析范围实际为 1 个有消息自然日；`weekday-note` 显示周一至周六 `0/0`、周日 `1/1`，热力图不伪造 0 值；月度仅 2026-08（`1/31` 部分月）；daily-bar 全为部分窗口；日历标题 `覆盖 1/31 天`。PASS。
- 响应式：600、900、1440 三种宽度均无页面横向溢出（文档 `scrollWidth` 分别为 585/885/1440 以下）；月度 legend、月份标题、数字图例均可见。PASS。
- 离线导出：`wechat_insight export --demo ... --out <temp>` 成功；离线 HTML 中 `chart-hourly`、`chart-weekday`、`chart-monthly-avg`、`chart-daily-bar`、`chart-balance`、`chart-landscape`、`peak-timeline` 均渲染，月度模式可切，年度日历可切（109 个数据项）。PASS。
- 未单独验收：精确 1120 px 视口（已用 1440/900/600 覆盖断点）、打印预览 `@media print` 的像素级分页、ECharts canvas 内部的屏幕阅读器朗读（仅核对了日格 `aria-label` 与 `title`）。**NOT_CHECKED**。

