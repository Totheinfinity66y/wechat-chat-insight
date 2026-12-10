# 汇总审计：全部图表的信息只增不减（三个主题合并后）

审计对象：`d83c218`（重设计前基线）→ `59816e2`（story / time / evidence 三个主题合并并修复后）。
主题文档：`docs/redesign/story.md`、`docs/redesign/time.md`、`docs/redesign/evidence.md`。

## 0. 结论

- 19 个图表/读数单元逐一对照：**旧有的系列、轴、tooltip 字段、图注信息、相邻表格列全部保留**；每个单元至少新增 1 个真实数据读数。
- 数据契约只增不删：新增字段见 §4，未删除或重命名任何既有字段。
- 4 处数值/措辞被**修正**（星期热力图分母、7 日均线部分窗口、月度部分月、词云字号措辞）。旧值本身是错的或过度断言，修正后在同一位置给出了更精确的信息；逐项见 §3。
- 跨图一致性抽查：`Σdaily=2,280`、`我+对方=2,280`、`meta.days=109`、`active_days=58`、`Σheat.days=109`、`Σmonthly.calendar_days=109`、`calendar` 109 格、`balance` 109 点（58 有效 + 51 无归属）、`landscape` 候选 14 / 有效 13 / 跳过 1。各图使用的总量、分母与图注一致。

## 1. 方法

1. 从基线 `git show d83c218:src/wechat_insight/static/app.js` 与 `index.html` 列出每个 `mount('chart-…')` 的 series / 轴 / tooltip / markLine / markArea / 图注 / 相邻表格。
2. 在最终提交上读取同一批函数与 DOM，逐项标注「旧信息 → 新位置」；只接受“等价或更强”的替代，不接受仅换形式。
3. 浏览器（演示数据 109 天 / 2,280 条）读取 ECharts `getOption()`、图注 `textContent`、表格行，核对新读数可由 payload 复算。
4. 离线导出 `wechat_insight export --demo …`，确认新增字段与元素进入 `analysis.json` 与离线 HTML。
5. 测试：`./.venv/Scripts/python.exe -m pytest -q` → **45 passed，0 failed**。

## 2. 逐图对照

“旧”只列会被误删风险最高的信息；“新”列新增项，未列的旧项均原样保留。

### 2.1 故事主题

| 图 | 旧信息（基线） | 新增/增强（最终） |
|---|---|---|
| `chart-daily-line` | 我/对方镜像面积、每日/7 日均值切换、单日柱回退、tooltip 双方条数、峰日图注 | 峰值 `markLine`、最长空档 `markArea`（08/24–08/30）、6 项读数（109 天 / 51 天空档 / 53.2% / 116 条 / 42.4 条 / 7 天）、tooltip 增加合计与 7 日均值 |
| `chart-gaps` | 16 个间隔区间、条数、中位所在区间高亮、tooltip、2,279 个间隔图注 | 上轴累计占比阶梯线（0–100%）、P25/P75/P90/最长读数、≤1/5/30/60 分占比、口径说明；16 个区间一个未删 |
| `chart-reply-bars` | 1/5/30 分钟 Kaplan–Meier 柱、双方系列、tooltip | Wilson 95% 须与端点标签、机会数 570/570、删失 18/11、中位 15.22/16.33、5 分钟敏感性 39.3/40.5、区间口径注 |

### 2.2 时间主题

| 图 | 旧信息（基线） | 新增/增强（最终） |
|---|---|---|
| `chart-hourly` | 双方归一化百分比（时钟/折线）、峰时图注 | 双方总条数 1,158/1,122、每小时绝对条数与合计、tooltip 四行、折线 y 从 0 起、对方纹理、0 点含义说明 |
| `chart-weekday` | 7×24 平均条数热力图、tooltip | 分母改为所选范围的自然日数（周六 23 时 113÷15=7.53）；tooltip 增加 `n/days/active_days`；`weekday-note` 列出 7 个分母；无该星期几时留空 |
| `chart-monthly-avg` | 总量/活跃日占比/日均三模式、tooltip 总量+活跃日+两种日均、最佳月图注 | 部分月 `*`/斜纹（2026-08、2026-12 各 9/31）、覆盖天数、单位写进 legend、参考线 20.92 条与 53.2%、`monthly-note` 分母说明 |
| `chart-calendar` | 月历/年度热力图、日期点击明细、颜色图例（无数值）、tooltip 日期+总数 | 数值阈值图例、每月标题含覆盖/合计/活跃天数、日格 tooltip/aria 含我/对方/文本、`calendar-note`（109 天 / 2,280 条）、空白与 0 条区分 |
| `chart-daily-bar` | 每日总量柱 + 7 日均线、默认 tooltip | 前 6 天部分窗口区带、51 个 0 条日灰点、tooltip 总量/我/对方/文本/`ma7_n`、图注 109 天 / 58 活跃（53.2%） |
| `chart-balance` | 每日比例散点、7 日加权线、30–70% 灰带、50% 参考线（无标签）、百分比 tooltip | 点大小=可归属条数、51 天无归属浅绿竖带、50% 标签、tooltip 我/对方/可归属/两种比例、`balance-note` |
| `chart-landscape` | 14 日窗口散点、首末窗口标签、日均/B 值 tooltip | B=0 参照线、tooltip 增加总量/活跃日/间隔数、候选 14/有效 13/跳过 1、跳过窗口表、重叠与非独立说明、顺序色阶与按周连线 |
| `peak-timeline` | 前 5 日卡片（日期/总数/我/对方）、`peak-table` | 每卡增加名次与占全部比例（如 101 条 = 4.4%）；表格原列保留 |

### 2.3 证据主题

| 图 | 旧信息（基线） | 新增/增强（最终） |
|---|---|---|
| `chart-km` | 双方 KM 曲线、对数时间轴、tooltip 分钟+比例 | 删失方块（我 18 / 对方 11，12 小时终点）、5 分钟/12 小时/50% 参照、中位标记、风险集表（570/18/535/428/195/15.22）、删失口径图注 |
| `chart-sessions` | 发起/有回应/持续时间三模式、点线图、附录表 | 精确 `k/n` 与 Wilson 95% 须、阈值标签带 `n`、tooltip 计数+区间、50% 参照、图注逐个阈值列 `k/n` 与 CI |
| `chart-burst` | 400 次重排直方图、观测线、95% 参照区 | 零分布均值线、横轴扩展至 `null_min–null_max`、图注观测/均值/SD/95% 分位/范围/单侧 p/重排次数、tooltip 计数 |
| `chart-sync-null` | 分箱直方图、观测标记落在箱索引、分箱标签 | 值轴 + custom 矩形，观测线精确落在 0.727；95% 参照区；tooltip 箱区间+次数；图注 58 天/均值/2.5–97.5%/p/重排次数 |
| `chart-language` | 三面板（功能词、字面、语义+错配基线）、tooltip、中位数表 | 第四面板 `excess = semantic − baseline`（零线、对称轴）；每块 tooltip 加双方文本量；`language-note` 候选 37/合格 12/未画 25/1,539 条；横轴按真实天数 |
| `chart-words` | 镜像柱、每系列次数 tooltip、最高词图注、每千词切换 | 占比 5.07%、出现消息数、双方有效词次 1,397/1,288、每千词分母注、tooltip 四行、按词补齐合计/消息数 |
| `word-odds-table` | 词/我/对方/z/q 五列 | 增加 δ 列；表注 BH-FDR 受检 39、返回 39、q<0.05 为 0、按 |z| 前 8、δ 为点估计无区间 |
| 词云 | 图注“字号与词频成正比” | 改为“字号随词频增大”（视觉算法未动）；旧断言本身不成立，修正不构成信息减少 |

## 3. 修正项（旧值有误，不是信息删除）

| 位置 | 旧值 | 新值 | 依据 |
|---|---|---|---|
| 星期热力图 | 周六 23 时 `0.28`（113 ÷ 109 天） | `7.53`（113 ÷ 15 个周六） | 分母应为该星期几在范围内的自然日数；`heat.days` 合计 109 |
| 7 日均线 | 前 6 天与完整 7 日窗口无区别 | 前 6 天标为部分窗口，tooltip 显示 `n/7` | `ma7_n=1…6`；第 7 天起 `ma7_n=7` |
| 月度 | 2026-08/12 与整月同尺度比较 | `partial=true`、9/31 天、斜纹/`*` | 首末月只覆盖 9 个自然日 |
| 词云 | “字号与词频成正比” | “字号随词频增大” | `relative_scaling` 非线性，旧断言过强 |

## 4. 数据契约（只增不删）

新增字段：

- `daily[].ma7_n`
- `monthly[].month_days`、`monthly[].partial`
- `circadian.heat[].days`、`circadian.heat[].active_days`
- `response.by_person[].censor`（分钟）、`within_1_n/5_n/30_n`、`within_1_ci/5_ci/30_ci`
- `sessions.thresholds[].init_me_ci/init_peer_ci/me_both_ci/peer_both_ci`、`me_both_n/peer_both_n`
- `burstiness.null_min/null_max/simulations`
- `circadian.sync.simulations`
- `language.candidates/blocks_with_text/skipped/skipped_empty`、`language.blocks[].me_messages/peer_messages`

既有字段（`meta/daily/monthly/overview/response/sessions/burstiness/circadian/language/rhythm/words/story`）未删除、未改名；`response()` 中 story 主题加入的 Wilson 字段与 evidence 主题加入的 `censor` 共存。

## 5. 验收证据

- `pytest`：45 passed，0 failed（story +4、time +4、evidence +4，基线 33）。
- 演示数据浏览器：15 个已挂载的 ECharts 实例（另有月历 DOM 网格与峰值卡片）全部正常；`renderAll` 无失败；图注/读数与 payload 复算一致（7.53=113/15、20.92=2280/109、53.2%=58/109、4.4%=101/2280）。
- 离线导出：`analysis.json` 含 §4 全部字段；离线 HTML 中 KM/会话/突发/同步/语言/词频/日历等图表均渲染，`word-odds-table` 含 δ 列。
- 修复提交：`c4070aa` 修复 balance 空值渲染与色带说明；`59816e2` 修复 KM/突发/同步标签旋转与词表 δ 列。

## 6. 未检查项（NOT_CHECKED）

- 打印预览 `@media print` 的像素级分页；ECharts canvas 内部的屏幕阅读器朗读（仅核对 `aria-label`/`title`）。
- 真实 QQ 数据的短范围、单方无消息、极端空档下的全部组合；仅用演示数据与 3 天短范围抽查。
- `chart-balance` 的 50% 标签在极窄视口可能与末点轻微重叠；桌面 1440/900/600 未见遮挡数据。

## 7. 复现

```bash
cd C:/Users/Totheinfinity/WorkBuddy/2026-12-03-21-32-07/wechat-chat-insight
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m wechat_insight serve --demo --port 8899
./.venv/Scripts/python.exe -m wechat_insight export --demo --contact 演示好友 \
  --out <临时目录> --sections story,overview,symmetry,initiation,response,burst,sync,trend,convergence,words,descriptive,appendix
```
