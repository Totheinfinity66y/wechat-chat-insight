# 聊天记录小站 · Chat Journal

把一段微信或 QQ 聊天，变成一页能看懂的图和一句话结论。**全部在你自己的电脑上完成**，不上传、不联网。

> 只分析你自己参与的对话。

![界面](docs/screenshot.png)

## 三步出报告

1. **打开工具**：拿到 [Windows 便携版 EXE](#windows-便携版-exe) 后直接双击。从源码运行时，可双击 `启动聊天小站.bat`，或执行 `wechat-insight serve --open`。启动窗口会显示本机网址并自动打开浏览器，关闭窗口即可停止服务。
2. **选人和日期**：页面顶部会显示本机找到的数据源。微信和 QQ 都可用时，在「数据源」处点选切换；再选择联系人、按需填写日期，点「查看记录」。
3. **保存报告**：点「生成报告」，再选择「保存 HTML」或「打开报告 / 打印」。默认保存数据故事与核心图表，可展开「选择报告内容」增减章节。

如需先熟悉界面，可运行 `wechat-insight serve --demo --open` 查看合成示例；演示数据只用于练习，不代表真实记录。

Windows 启动器直接使用当前目录的源码，依次查找 `WECHAT_INSIGHT_PYTHON` 指定的解释器、项目 `.venv`、已激活的 Conda 环境、`analysis` 环境和现有 WorkBuddy Python。所选环境须具备项目的运行依赖。

## 页面上有什么

页面顶部先给出一组具体的描述性读数：两条消息之间的间隔中位数、对方回复的中位等待与 5 分钟内接上的概率、最常出现的小时、出现最多的词。下面紧跟三张图——每日对话河流、消息间隔分布、回复速度概率；这些内容不需要展开，打开页面就能看到。统计假设退到第二层：点开「逐项统计检验与更多图表」后，每一部分仍写出 H₀ 与 H₁（KaTeX 渲染），列出检验方法、前提、样本量、统计量、p 值、效应量与 95% 区间，然后把支撑这条假设的图表放在一起，最后给出一句人话读数。

| 编号 | 假设 | 检验 | 一起看的图 |
| --- | --- | --- | --- |
| H1 | 双方发言量是否对等 | 二项检验（正态近似 + 连续性校正） | 消息占比条、每日占比散点 |
| H2 | 谁更常发起一段对话 | 二项检验 + 15/30/60 分钟敏感性分析 | 会话发起比例哑铃图 |
| H3 | 谁的回应更快 | 两样本对数秩检验 | Kaplan–Meier 累计接话曲线、分位点 |
| H4 | 聊天是否成串发生 | 置换检验（同时刻重排，B = 400） | 零分布直方图、状态变化散点 |
| H5 | 两人的作息是否同步 | 分层置换检验（同月 × 周末） | 24 小时时钟、星期热力图、零分布 |
| H6 | 聊天量是否有单调趋势 | Mann–Kendall + Theil–Sen | 每日河流图、月度柱状图 |
| H7 | 说话方式是否越来越像 | Theil–Sen + 分块自助法 | 三面板语言相似度分面图 |
| H8 | 双方用词是否有差异 | 信息先验对数几率 + BH-FDR | 词频镜像图、差异词表 |

族错误率：8 个检验同页报告，Bonferroni 阈值为 α′ = 0.05 / 8 = 0.00625，正文会标注每项是否越过该阈值。描述性的日历、峰值日与词云单独成节，不承担假设检验。

页面上的文字结论由这些数字直接生成，每个数都能在“统计附录”里找到对应表格与符号说明。

## 脱敏与分组导出

- **脱敏报告**：在「保存报告」里勾选「脱敏导出」，联系人在页面、HTML、JSON 与文件名里统一显示为「联系人 A」，wxid 与分库名一并隐藏；在「追加隐藏词」里填词（逗号或换行分隔）后，词频表、词差异表、词云、结论 / 故事 / 假设都不再出现这些词。状态栏会显示「已脱敏：联系人 A」和过滤项数。
- **分组导出**：展开「分组导出（课程数据收集）」，填写 A / B 组名称并从两列里勾选联系人，点「生成分组 ZIP」。ZIP 里 `cases.csv` 是每个个例一行（伪名 A-01 / B-01），`groups.csv` 是组 × 指标汇总（比例类附合并 k/n 与 Wilson 95% 区间），`summary.json` 记录参数、组名、列定义与公式，`README.txt` 说明口径与隐私边界。默认不含姓名；勾选「导出联系人姓名」才会额外生成 `names.csv`。
- 分组导出只做描述统计，**应用内不做显著性检验**；建议把 `cases.csv` 带到 SPSS / R 里做 Welch t 或 Mann–Whitney，小样本时优先看区间。`groups.csv` 的 `pooled_pct` 是合并 k/n 的粗比例，逐案的 `reply_*_pct` 是 Kaplan–Meier 估计，两者可能略有差异。
- 脱敏不等于匿名化：行为组合仍可能被熟悉的人推断；`names.csv` 请与统计文件分开保管。
- 给统计课同学的完整操作步骤、字段字典与 R / Python 起步代码见 [docs/course-guide.md](docs/course-guide.md)。

## 命令行

```bash
pip install wechat_chat_insight-0.2.9-py3-none-any.whl

wechat-insight wechat-key                           # 首次：定位微信数据并从运行中的微信提取密钥
wechat-insight serve --open                          # 网页工具，自动找密钥
wechat-insight serve --demo --open                   # 合成数据
wechat-insight contacts -q 一鸿                       # 看哪些人能分析
wechat-insight export --contact 一鸿 --out report    # 直接导出离线报告
wechat-insight export --contact 一鸿 --sections symmetry,response,words
wechat-insight export --contact 一鸿 --mask --redact "毕业,宿舍"
wechat-insight export-group --demo --a demo_peer_1 --b demo_elder_1 --names
wechat-insight diagnose --out diag.json             # 脱敏诊断包（路径/计数/日志，无密钥）
```

密钥目录不用手填：工具会依次找 `~/.wechat-cli`、桌面、下载、文档、每个 OneDrive 根与本地化「文档」、微信自己的 ini 配置，以及 `xwechat_files\<wxid>\db_storage`；找不到密钥时，页面顶部可点击「提取微信密钥」，从已登录并运行的电脑版微信只读提取密钥并写入 `~/.wechat-cli`，也可以手动指定 `db_storage` 目录。

## QQ 数据源

同一个工具可以直接读本机 QQ NT（QQ 9.x）的加密数据库，统计分析、页面与报告完全共用：

![数据源切换](docs/screenshot-qq.png)

```bash
wechat-insight --qq serve --open            # 网页工具（自动定位账号与数据库）
wechat-insight --qq contacts -q 孙          # 列出可分析的联系人
wechat-insight --qq export --contact 孙乐涵 --out report
python -m wechat_insight qq-key             # 首次：从运行中的 QQ 提取数据库密钥
```

- **自动定位**：数据根目录读 `C:\Users\Public\Documents\Tencent\QQ\UserDataInfo.ini` 的 `UserDataSavePath`；该路径已过期（旧用户名、被 OneDrive 重定向、本地化成「文档」）时会继续查找所有文档目录下的 `Tencent Files`，账号取 `<QQ号>\nt_qq\nt_db\nt_msg.db`（多账号按历史最多者，可用 `--qq-uin` 指定）。已保存密钥在加载前会用 `nt_msg.db` 页 1 校验，失效时提示重新提取。
- **界面切换**：普通启动（`启动聊天小站.bat` 或 `wechat-insight serve`）后，页面「数据源」处会同时列出微信和 QQ，可随时点选热切换，无需重启；`--qq` 只是把 QQ 设为默认来源。未配置密钥的 QQ 也可以点击查看原因，并直接在页面顶部点「提取QQ密钥」。
- **自动取密钥**：依次查 `QQ_INSIGHT_KEY` 环境变量、`--qq-key-file`、`~/.qq-insight/key.txt`、`~/qq-work/qq_key.txt`；都没有时在页面顶部点「提取QQ密钥」，或运行一次 `qq-key`（只读扫描运行中的 QQ 进程内存，不注入、不修改，密钥只保存到本机 `~/.qq-insight/key.txt`）。
- **解密**：纯 Python SQLCipher（KDF SHA512/4000、页 HMAC SHA1、reserve 48），在内存中完成，密钥与正文不落盘、不出网。
- **联系人**：自动按 qq 备注/昵称搜索，选中即分析；`启动聊天小站.bat --qq` 也可直接启动。
- 目前覆盖 **1:1 私聊**（`c2c_msg_table`）。群聊消息发送者字段齐全，但本工具的 `我 / 对方` 双人模型不适合直接套用到群，需要单独的「我 vs 群友」措辞，暂未并入。

## 隐私

- 数据库解密和统计都在本机进程里完成，不联网。
- 网页只监听 `127.0.0.1`，局域网其他设备也打不开。
- 消息正文只用于分词和算相似度，不落盘；导出的报告只有统计数字、图表和词云图片。

## 局限

- 只统计本机已同步的记录。手机上有、电脑上没同步的消息，会让日总量和空档失真。
- 微信 4.x 可能把私聊消息存在多个分库（`message_0.db`、`message_1.db`、`message_2.db`……）；工具会自动发现并合并全部编号分库，但每个分库都需要密钥文件里有可用密钥。缺少密钥或密钥失效时会跳过该分库，并在页面、CLI 与报告备注里提示；此时统计只覆盖可读分库，请点击「刷新微信密钥」或运行 `wechat-insight wechat-key` 后重跑。自动提取需要 Windows 上已登录并运行的电脑版微信；若微信版本结构变化导致找不到密钥，仍可手动指定已有的密钥目录。
- “回消息”只表示对方又发了消息，不代表读到了或回了同一件事。
- 词频和“说话方式接近程度”会被“最近在聊同一件事”带偏，不能当成感情好坏的证据。
- 样本只有一段关系、几个月，结论是描述，不是因果。

## Android 版本

安装 `ChatJournal-*-android.apk` 后，请先在电脑端小站选择要分析的数据源（微信或 QQ）、打开对应对话、选好所需日期范围，再点「导出 Android 导入文件」，把生成的 JSON 传到手机，在 Android 小站中点「导入聊天记录」。文件会带上来源标记（微信 / QQ），手机端按来源分别保存并显示在「数据源」处：导入微信与 QQ 的记录后，点选按钮即可来回切换，重开应用仍保留；未导入的来源点击会说明如何导出。这个文件包含联系人显示名、消息时间、发送方及来源，不包含聊天正文或密钥。手机端支持重选日期和查看互动结论；也可点「演示」查看内置合成示例（仅练习用）。

Android 使用系统文件选择器。受 Android 应用存储隔离限制，微信私有数据库和普通微信备份不能直接作为导入文件。在手机端点「保存报告」并选择位置，即可写入离线 HTML。

如需自行生成导入文件，格式为 `{"format":"chat-journal-timing-v1","source":"wechat","contact":"联系人","messages":[[1777597200,0],[1777597380,1]]}`。时间用 Unix 秒，发送方 `0` 表示我，`1` 表示对方；`source` 为 `wechat` 或 `qq`（旧文件缺少该字段时按微信处理）。最多 25 万条。

从源码构建 APK，使用已配置 Android SDK 和 JDK 17 的 Python 3.11+ 环境执行 `python packaging/build_android.py`。默认使用平台 `android-37.0` 和构建工具 `36.0.0`，可分别用 `--platform` 和 `--build-tools` 指定本机已安装版本。生成的 APK 使用本地测试签名，Android 8.0 以上可安装。

## Windows 便携版 EXE

将 `ChatJournal-*-windows-x64.exe` 发给其他 Windows x64 用户即可使用。双击会启动本地服务并打开默认浏览器。首次启动会把内置运行时解包到当前用户的 `%LOCALAPPDATA%\ChatJournal\runtimes`（启动窗口会显示解包进度），需要对该目录有写入权限。

使用自己的微信记录时，先登录并保持电脑版微信运行，双击 EXE 打开页面后，在页面顶部点击「提取微信密钥」：工具会自动查找本机微信数据目录（如 `Documents\xwechat_files\*\db_storage`），只读扫描微信进程内存提取各数据库密钥，逐个校验后保存到 `~/.wechat-cli`，页面随即刷新为可用。已有有效的 `config.json`、`all_keys.json` 时也可以直接使用或「手动指定」密钥目录；「手动指定」也可填写微信的 `db_storage` 数据目录（例如 `Documents\xwechat_files\wxid_...\db_storage`）。密钥只保存在本机用户目录，不随分发文件外传。关闭启动窗口即可停止服务。演示数据不是真实数据的替代品，只作为练习模式保留。

0.2.11 起，自动查找会同时参考 OneDrive 根目录与本地化「文档」、微信 / QQ 自己的 ini 配置、Windows 文档 Known Folder 和 Store 版路径；页面会列出查过哪些路径、各自为什么不可用。仍然找不到或提取密钥失败时，点「导出诊断」得到一个脱敏 JSON（路径、计数、进程、日志末尾，不含密钥或消息正文），发给维护者即可定位。命令行也可运行 `python -m wechat_insight diagnose --out diag.json`；日志在 `%LOCALAPPDATA%\ChatJournal\logs\chat-journal.log`。

如需从源码重建，在装有项目依赖和 `packaging` 的完整 Windows x64 Python 3.11+ 环境中运行 `python packaging/build_windows.py`。构建使用 Windows .NET Framework 的 C# 编译器，默认从 Windows 系统目录收集 x64 Microsoft C++ 运行库，也可以用 `--vc-runtime` 指定其目录。构建结果默认输出到 `dist/` 并打印 SHA-256。

发布前必须通过 `python packaging/pre_release.py`（pytest → 构建 → `--diagnose` → demo 健康检查）、`windows-smoke` CI 与 Windows Sandbox 验证，详见 [docs/release-checklist.md](docs/release-checklist.md)。EXE 支持 `--diagnose`（输出脱敏 JSON 后退出）和 `--no-open`（不打开浏览器）。

## 开发

```bash
pip install -e ".[dev]"
pytest
python -m wechat_insight serve --demo
```

发版：打 `v*` 标签后，GitHub Actions 会跑测试、构建并附到 Release；也可以本地 `python -m build`。

## 许可

MIT。数据库结构可能随微信版本变化；请自行备份，并只分析你自己参与的对话。
