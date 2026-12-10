---
name: chart-agents-data-viz
description: Chart-selection and rendering rules distilled from streamlit/chart-agents-for-data-viz. Use BEFORE writing or revising any chart, graph, dashboard tile, or figure, and when auditing existing charts for wrong chart type, truncated axes, unsorted categories, rainbow palettes, red/green-only encoding, or missing captions.
---

# Chart agent 决策规则

来源：[streamlit/chart-agents-for-data-viz](https://github.com/streamlit/chart-agents-for-data-viz)（Apache-2.0）。
本文件把仓库里 `cortex_project/CHARTIFY_AGENT.agent.yaml` 的 15 条规则与 `app/chart_style.py` 的渲染约束，整理成可直接执行的检查表。原仓库是 Snowflake/Streamlit/Vega-Lite 演示，不依赖其服务即可使用；**只取规则，不取它的数据或 Agent**。

## 使用方式

画图或改图前，先写下三行再动代码：

```text
chart_type: <类型>
rule_ids: <决定该类型的规则编号>
reason: <这张图说明了什么：趋势方向 / 最大项 / 离群点 / 相关性>
```

没有 reason 的图不允许提交。图下方（或 `<figcaption>`）要放同一句话作为 caption。

## 一、选图（按优先级，命中即停）

| # | 数据情形 | 图表 |
|---|---|---|
| 1 | 日期/时间列 × 数值列 | `line_chart` |
| 2 | 超过 2 个类别的排名比较 | `horizontal_bar_chart`，按值降序；类别有固有顺序（周一…周日、区间）时用 `bar_chart` + 自然顺序 |
| 3 | 部分与整体，≤3 类 | `pie_chart`；4–5 类 | `stacked_bar_chart`。**永远不要** >5 类的饼图/堆叠 |
| 4 | 单个数值列跨多行的分布 | `histogram` |
| 5 | 两个数值变量的关系 | `scatter_chart` |
| 6 | 三个及以上数值变量同时相关 | `heatmap` + 以 0 为中心的 divergence 色阶 |
| 7 | 相对基线/目标/零点的变化（方差、盈亏、同比） | `diverging_bar_chart`，不要用普通柱状图 |
| 8 | 恰好两个时间点的排名变化（前/后） | `slope_chart`；更多时间点用 `line_chart` |
| 9 | 只有一个系列需要被强调 | 高亮该系列（其他置灰），不是新增颜色 |

用户明确要“表格 / 原始清单”时用 `table`，不要硬画图。

## 二、坐标轴、排序、颜色

- **14 零基线**：凡是以柱长/条长编码大小的图（bar、horizontal bar、stacked、diverging、histogram），数值轴必须从 0 开始。截断轴会放大差异，制造 Lie Factor。
- **12 排序**：柱状类默认按值降序，除非类别有固有顺序（时间、星期、尺寸档位、间隔区间）——有固有顺序就保持自然顺序，不要重排。
- **10 色阶**：有序/连续数据只用顺序色阶（sequential）或发散色阶（diverging）；定性分类才用 qualitative。**有序数据永不使用彩虹色**。
- **11 色盲安全**：只有当区分不只依赖红/绿时，才能说 `color_blind_safe: true`。仅靠色相区分两个系列时，补上第二条通道：虚线/点线、点形状（● / ◆）、直接标注。
- **6/7 发散**：热力图与 diverging bar 的色阶必须以 0 为中心，红蓝对称。

## 三、数据墨水比（13）

- 不要重网格线、3D、装饰边框、渐变阴影。
- 能直接在数据旁标注的，不要另设图例。
- 网格线只用极浅的中性色；坐标轴刻度线能省则省。
- 参考线/标记线只在有解释意义时保留（目标、中位数、观测值），并且必须带标签。

## 四、图注（15）

- reason 不是复述图表类型，必须指出：趋势方向、最大类别、离群点、相关性强度，或“没什么可说的”。
- 每个图都要有 caption；caption 用具体数字，避免“如图所示”。

## 五、渲染后自检（提交前逐条过）

1. 类型是否命中上表？有没有把时间趋势画成柱状、把排名画成饼？
2. 柱长图的轴是否含 0？显式写 `min: 0`，不依赖库的默认行为。
3. 排名是否按值排序？固有顺序类别是否保持原序？
4. 色阶是否与数据类型匹配？有没有彩虹色用在有序数据上？
5. 系列区分是否不依赖红/绿单通道？
6. 是否删掉了图例可直接标注、双层网格、装饰边框？
7. 每张图是否有一句带数字的 caption？

## 六、ECharts 落地速查

| 规则 | ECharts 写法 |
|---|---|
| 14 零基线 | 柱图的 value 轴显式 `min: 0`（横向柱图设 xAxis，纵向设 yAxis）；发散图用对称 `min: -lim, max: lim` |
| 12 排序 | 类别轴直接按序传入 `data`（降序时反转后传入，因 y 轴首项在底部）；`inverse: true` 时注意方向 |
| 10 色阶 | 顺序用 `visualMap.inRange.color` 单色相明度带；发散用红蓝对称 `inRange` |
| 11 色盲 | 第二系列加 `lineStyle.type: 'dashed'` 或 `symbol: 'diamond'`；关键点直接 `label` |
| 13 墨水比 | `splitLine.lineStyle.color` 用浅中性色；`axisTick.show: false`；去掉 `shadow`、`borderRadius` 仅保留 2–4px |
| 15 图注 | `<figcaption>` 或图下 `<p class="caption">`，文案由数据计算，不写死 |
| 7 发散 | 以 0 为界，正负用两种色相；`bar` 的中性项置灰 |

## 七、边界

- 这套规则只管**编码是否成立**，不判断 caption 与事实是否一致、数据是否可信、标签是否重叠。
- 原生组件解析出的最终尺寸无法仅凭配置确认；交付前必须实际渲染看一眼。
- 不必为了符合规则而牺牲既有设计系统：颜色、字体、间距沿用项目变量，规则约束的是**类型、轴、排序、通道**。
