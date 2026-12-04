# 聊天记录小站 · Chat Journal

把一段微信聊天，变成一页能看懂的图和一句话结论。**全部在你自己的电脑上完成**，不上传、不联网。

> 只分析你自己参与的对话。

![界面](docs/screenshot.png)

## 三步出报告

1. **打开工具**：拿到 [Windows 便携版 EXE](#windows-便携版-exe) 后直接双击。从源码运行时，可双击 `启动聊天小站.bat`，或执行 `wechat-insight serve --open`。启动窗口会显示本机网址并自动打开浏览器，关闭窗口即可停止服务。
2. **选人和日期**：在下拉列表选择联系人，按需填写日期，再点「查看记录」。
3. **保存报告**：点「生成报告」，再选择「保存 HTML」或「打开报告 / 打印」。默认只保存互动结论，可展开「选择报告内容」加入图表。

点页面上的「查看演示」即可试用合成数据。也可运行 `wechat-insight serve --demo --open`。

Windows 启动器直接使用当前目录的源码，依次查找 `WECHAT_INSIGHT_PYTHON` 指定的解释器、项目 `.venv`、已激活的 Conda 环境、`analysis` 环境和现有 WorkBuddy Python。所选环境须具备项目的运行依赖。

## 页面上有什么

| 你会看到 | 它回答的问题 |
| --- | --- |
| 聊了多少、谁多谁少 | 这段时间总共多少条，两边各占多少 |
| 哪天聊得多 | 每天的量，以及最近一周的平均；空档会原样留着 |
| 日历上的记录 | 哪几天连着聊、哪几天完全安静 |
| 每月变化 | 哪个月突然变热，是“天天聊”还是“偶尔聊很多” |
| 最热闹的几天 | 峰值日，以及它比平常高多少 |
| 回消息速度 | 多久会回下一条；5 分钟、30 分钟内接上的比例 |
| 对话怎么开始 | 谁更常先开口，一段对话通常能聊多久 |
| **聊天节奏的随机性** | 是均匀地聊，还是一次连着好几条再安静一阵（0 = 均匀，越接近 1 = 越扎堆） |
| **作息默契度** | 两人是否在同样的时段活跃；比“随机错开日期”高多少 |
| 这段时间的状态变化 | 聊得多的阶段，节奏是更紧凑还是更零散 |
| 常用词与词云 | 高频词、表情，以及按月份变化的词云 |
| 统计明细 | 完整表格、指标定义与参考文献 |

页面上的文字结论由这些数字直接生成，每个数都能在“统计明细”里找到对应表格。

## 命令行

```bash
pip install wechat_chat_insight-0.2.2-py3-none-any.whl

wechat-insight serve --open                          # 网页工具，自动找密钥
wechat-insight serve --demo --open                   # 合成数据
wechat-insight contacts -q 一鸿                       # 看哪些人能分析
wechat-insight export --contact 一鸿 --out report    # 直接导出离线报告
wechat-insight export --contact 一鸿 --sections overview,daily,words
```

密钥目录不用手填：工具会依次找 `~/.wechat-cli`、桌面、下载、文档；找不到时页面上可以手动指定。

## 隐私

- 数据库解密和统计都在本机进程里完成，不联网。
- 网页只监听 `127.0.0.1`，局域网其他设备也打不开。
- 消息正文只用于分词和算相似度，不落盘；导出的报告只有统计数字、图表和词云图片。

## 局限

- 只统计本机已同步的记录。手机上有、电脑上没同步的消息，会让日总量和空档失真。
- “回消息”只表示对方又发了消息，不代表读到了或回了同一件事。
- 词频和“说话方式接近程度”会被“最近在聊同一件事”带偏，不能当成感情好坏的证据。
- 样本只有一段关系、几个月，结论是描述，不是因果。

## Android 版本

安装 `ChatJournal-*-android.apk` 后，可以先点「查看演示」。分析自己的对话时，在电脑端小站先分析所需日期范围，再点「导出 Android 导入文件」，把生成的 JSON 传到手机，在 Android 小站中点「导入聊天记录」。这个文件包含联系人显示名、消息时间及发送方，不包含聊天正文或密钥。手机端支持重选日期和查看互动结论。

Android 使用系统文件选择器。受 Android 应用存储隔离限制，微信私有数据库和普通微信备份不能直接作为导入文件。在手机端点「保存报告」并选择位置，即可写入离线 HTML。

如需自行生成导入文件，格式为 `{"format":"chat-journal-timing-v1","contact":"联系人","messages":[[1777597200,0],[1777597380,1]]}`。时间用 Unix 秒，发送方 `0` 表示我，`1` 表示对方。最多 25 万条。

从源码构建 APK，使用已配置 Android SDK 和 JDK 17 的 Python 3.11+ 环境执行 `python packaging/build_android.py`。默认使用平台 `android-37.0` 和构建工具 `36.0.0`，可分别用 `--platform` 和 `--build-tools` 指定本机已安装版本。生成的 APK 使用本地测试签名，Android 8.0 以上可安装。

## Windows 便携版 EXE

将 `ChatJournal-*-windows-x64.exe` 发给其他 Windows x64 用户即可使用。双击会启动本地服务并打开默认浏览器。首次启动会把内置运行时解包到当前用户的 `%LOCALAPPDATA%\ChatJournal\runtimes`，需要对该目录有写入权限。

收到 EXE 后可点击「查看演示」立即试用。使用自己的微信记录时，需提供本人已有的 `config.json`、`all_keys.json` 和对应本机数据库。分发文件只包含程序、运行时与合成演示数据。关闭启动窗口即可停止服务。

如需从源码重建，在装有项目依赖和 `packaging` 的完整 Windows x64 Python 3.11+ 环境中运行 `python packaging/build_windows.py`。构建使用 Windows .NET Framework 的 C# 编译器，默认从 Windows 系统目录收集 x64 Microsoft C++ 运行库，也可以用 `--vc-runtime` 指定其目录。构建结果默认输出到 `dist/` 并打印 SHA-256。

## 开发

```bash
pip install -e ".[dev]"
pytest
python -m wechat_insight serve --demo
```

发版：打 `v*` 标签后，GitHub Actions 会跑测试、构建并附到 Release；也可以本地 `python -m build`。

## 许可

MIT。数据库结构可能随微信版本变化；请自行备份，并只分析你自己参与的对话。
