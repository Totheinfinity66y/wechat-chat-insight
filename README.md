# 聊天洞察 · WeChat Chat Insight

把一段本机微信聊天记录，变成一份可核对的**行为与用词分析网页**：日统计、日历热力图、回复等待、会话结构、突发性、昼夜节律、语言相似度、按月词云。

全部计算都在你的电脑上完成。密钥只读进内存，正文不写盘、不上传。

> 只在**你自己已登录的微信**上使用，分析对象应是**你自己参与的对话**。请勿用于分析他人聊天记录。

![界面预览](docs/screenshot.png)

```bash
wechat-insight serve --demo --open     # 不读取真实数据，先看效果
```

## 功能

| 模块 | 内容 |
| --- | --- |
| 首页 | Chat Journal 日常记录：品牌头图、五章导航、观测窗口表单、消息数量平衡指数（`1 − |我方 − 对方| / 双方总数`，系统消息不计入） |
| 总览 | Bento 指标卡：累计消息、活跃天数、最长连续活跃、单日峰值、最长空档、纯文本占比 |
| 时间轨迹 | 双向河流图，我方向上、对方向下，可切换原始值与完整 7 日均值；零消息日保留 |
| 日历 | 月历网格与年度热图两种模式，可翻月、点选日期查看当日明细并添加临时注记（仅存于页面内存） |
| 跨月与峰值 | 月度消息量、活跃日/自然日日均与文字占比三种指标切换；峰值日期时间线 |
| 1 回复等待 | KM 累计接话曲线（`x = t + 1` 对数轴，显示真实分钟数，不做截断）+ 双向月度贡献 |
| 2 会话结构 | 发起比例 / 有回应比例 / 持续时间的哑铃图，对照 15 · 30 · 60 分钟阈值 |
| 3 突发性 | 同小时内间隔的突发性系数 B，对照“保留每小时条数、打散分钟内时刻”的随机基线 |
| 4 昼夜节律 | 24 小时极坐标与折线、星期 × 小时热图、同日小时分布相似度 |
| 5 语言相似度 | 功能词风格、字面相似度、潜在语义与错配基线的分面图 |
| 状态轨迹 | 14 日窗口、每 7 天取样：日均消息数 × 活跃日突发性，样本不足的窗口跳过 |
| 词频与词云 | 双向镜像条形图（次数 / 每千词），可按日期范围生成总体词云；方括号表情统计 |
| 统计附录 | 逐日柱状、月度明细、峰值、回复、会话、词频明细表可折叠查看 |

## 安装

需要 Python 3.10+。Windows、macOS、Linux 均可（中文字体需自行具备）。

```bash
pip install wechat-chat-insight
# 或从仓库安装
pip install "git+https://github.com/your-name/wechat-chat-insight.git"
```

先准备本地数据库密钥（本项目不提供提权或内存扫描功能）。常见做法是用开源工具在本机导出 `~/.wechat-cli/config.json` 与 `all_keys.json`：

```json
{ "db_dir": "C:/Users/you/Documents/xwechat_files/wxid_xxx/db_storage" }
```

`all_keys.json` 形如 `{"message\\message_0.db": {"enc_key": "...", "salt": "..."}}`。

## 使用

```bash
# 1. 看看有哪些联系人
wechat-insight contacts -q 一鸿

# 2. 启动本地网页工具
wechat-insight serve --open

# 3. 或直接指定联系人，自动打开
wechat-insight serve --contact 一鸿 --open

# 4. 不读取真实数据，先看演示
wechat-insight serve --demo --open

# 5. 导出单文件离线报告（可直接发给别人看）
wechat-insight export --contact 一鸿 --out report
```

`export` 会在 `report/` 下生成 `聊天洞察报告.html`（内联图表库、数据与词云图）、`analysis.json`、`日统计.csv`、`月统计.csv`、`词频.csv`。

其他参数：

```bash
wechat-insight --profile D:/keys serve --port 8771
wechat-insight serve --start 2026-10-01 --end 2026-12-03
```

## 图表与口径

- **时间**：统一按北京时间（UTC+8）划分自然日、自然月。消息去重按本地消息 ID。
- **零消息日**：日序列按完整日历补齐，日历热力图与折线图都不跳过空白日期；如果手机端有消息未同步到本机，空档会被高估。
- **接话**：同一发送者连续消息合并为一个话轮；主口径从话轮首条起算，到另一方下一条消息为事件，最长追踪 12 小时，超时或到窗口截止记右删失。另给出“末条起算”的敏感性结果。
- **会话**：静默超过阈值即切分；剔除窗口首尾两段以避免截断偏差。
- **突发性**：`B = (σ − μ) / (σ + μ)`；基线保留每个实际小时的条数、随机重排秒数，用于回答“扣掉忙闲差异后是否仍成串”。
- **同步**：以每日 24 小时计数向量为单位，在同月、同工作日/周末属性的组内做随机配对置换。
- **语言**：三日窗口，双方各需 ≥15 条文本、≥150 字符；TF–IDF 字符 2–3 元 + 8 维 SVD。基线为最邻近窗口的双向错配。
- **词频**：jieba 精确模式，仅保留 ≥2 字的中文或英文词，剔除虚词与真实姓名；方括号表情单独统计。

报告里每个数字都由 `analysis.json` 给出，可自行复核。

## 隐私

- 数据库解密与统计全部在本进程内完成，不启动外部服务、不联网。
- 服务默认只监听 `127.0.0.1`，不对外网开放。
- 正文只在内存中用于分词和相似度计算；落盘内容只有聚合后的统计与词频。
- 导出的 HTML 包含聚合数据与词云图片，**不含**原始消息正文。

## 局限（请如实阅读）

1. 单一会话、观察窗口短，结论是描述性的，不做因果推断。
2. 只覆盖本机已同步记录；换设备或清理缓存会改变样本。
3. 接话时间只表示“对方下一条消息何时出现”，不代表读到了或回复了具体内容。
4. 语言相似度会被共同话题、文本量和节日带动；分数上升不等于关系变好。
5. 分词依赖词典，谐音、缩写、单字词会被过滤，词频不宜当作情绪测量。
6. 统计依赖消息时间的连续性，转发、引用、撤回会带来噪声。

## 方法参考

- Kaplan & Meier (1958), *Nonparametric Estimation from Incomplete Observations*.
- Wu et al. (2010), *Evidence for a bimodal distribution in human communication*.
- Goh & Barabási (2008), *Burstiness and memory in complex systems*.
- Jo et al. (2012), *Circadian pattern and burstiness in mobile phone communication*.
- Brinberg & Ram (2021), *Do New Romantic Couples Use More Similar Language Over Time?*
- Monroe, Colaresi & Quinn (2008), *Fightin' Words*.
- Hyndman & Athanasopoulos, *Forecasting: Principles and Practice*（滚动均值与时间序列图形）.

## 开发

```bash
pip install -e ".[dev]"
pytest
python -m wechat_insight serve --demo
```

发布新版本：

```bash
git tag v0.1.0
git push origin v0.1.0
```

GitHub Actions 会构建 wheel/sdist 并附加到 Release。也可以本地打包：

```bash
python -m build
```

## 许可

MIT。微信数据库结构可能随版本变化；本项目按“现状”提供，使用者需自行确认合规与备份。
