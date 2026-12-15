# Chat Journal 发布闸门（0.2.11 起）

打 tag 之前，下面四道闸门必须全部为绿。任何一道失败都不发布，先修根因再重跑。

## 1. 单元测试 + 发现矩阵（本机）

```bat
.venv\Scripts\python.exe -m pytest
```

- 期望：`tests/test_discovery_matrix.py` 的 12 类外部环境全部通过，其余测试不回归。
- 0.2.11 基线：97 passed。

## 2. 本机预发布脚本

```bat
.venv\Scripts\python.exe packaging\pre_release.py
```

脚本依次：pytest → 构建 EXE → `EXE --diagnose --no-open`（stdout 必须是合法 JSON，
版本必须是 `pyproject.toml` 的版本，stderr 不得出现 jieba / `SyntaxWarning`）→
`EXE --demo --no-open --port 0` 轮询 `/api/health`。

- 只重跑已构建的 EXE：`python packaging\pre_release.py --skip-pytest --skip-build`
- 产物：`pre-release-report.json`，`passed` 必须为 `true`。

## 3. Windows CI（不同机器）

`windows-latest` 的 `windows-smoke` 工作流（push master / PR / 手动）。

- 必须绿；下载 `pre-release-report` artifact，确认 `passed: true`。
- 这一步覆盖“本机没有的目录布局”：干净 profile、没有微信/QQ 安装、不同 Documents 路径。

## 4. Windows Sandbox（干净环境）

宿主生成配置并启动沙箱：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\sandbox_smoke.ps1 -WriteConfig
```

双击 `ChatJournalSandbox.wsb`，沙箱内会自动运行 `--diagnose` + demo 健康检查，
结果写到映射目录的 `sandbox-report.json`。

- `passed` 必须为 `true`，且 `diagnose` 的 `version` 与本次 tag 一致。

## 发布步骤

1. `git tag v0.2.11 && git push origin v0.2.11`（四道闸门全绿之后）。
2. `release.yml` 产出 wheel/sdist；Windows EXE 需手动上传：
   `dist\ChatJournal-0.2.11-windows-x64.exe` + `SHA256SUMS-v0.2.11.txt`。
3. 用 Release 资产的 `digest` 核对本地 SHA-256。
4. 同学机器验收：无需换 EXE 时，点「手动指定」填
   `...\xwechat_files\<wxid>\db_storage` 或 `...\OneDrive\文档\Tencent Files` 即可；
   换新 EXE 后应自动发现。失败时点「导出诊断」把 JSON 发回。

## 回滚

- 保留上一版 `v0.2.10` 的 EXE 与源码 tag；若新 EXE 发现逻辑导致回归，先让用户退回
  `v0.2.10`，同时用诊断包定位候选路径，再发 0.2.11.x。
