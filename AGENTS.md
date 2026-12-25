# AlGS 开发约束

- Windows 使用 `toolkit/python.exe` 3.7.6，模拟器画面 1280×720。沙箱若回收 adb server，把 `adb connect` 与实机脚本放在同一命令。找原图默认先到 `C:\Users\14494\Documents\MuMu共享文件夹\Screenshots` 取无损 1280×720 原图并复制到 `screenshots/<ns>/` 再分析；对话上传图仅作理解参考，不拿压缩图裁剪素材或充当原图。
- 如有本机的 `.workbuddy/memory/MEMORY.md` 和 `alas-multigame-dev`，查相关历史记录和游戏参考。任务、包名、排期及发布状态从代码、配置和 README 核对。
- 页面在游戏包 `page.py` 定义，判据用带模板的 `Button`，加入 UI 的 `pages`，需要寻路时登记 `link`。纯坐标 Button 仅点击，局部检索用 `Button.match()`。
- 素材按 `asset_rename` → `button_extract --module <ns>` → `asset_check` 生成。用 `.AREA`、`.BUTTON`、`.COLOR` 源覆盖或既有 `asset_overrides.py` 保存手调值。检查目标模块 diff。保留已有未提交改动。
- 按画面状态循环。每次点击前有判据，点后核对结果。共享模态弹窗优先由 `ui_additional()` 处理。启动、加载、下载单独计时，每帧清看门狗，真超时抛 `GameStuckError`。用有界状态等待，避免串联 sleep。
- 正常收尾用 `return` 或 `task_stop()`。暂时失败按任务语义排期并抛 `TaskFailed`。不要抛 `ScriptEnd`。工具由 `TOOL_TASKS` 注册且不进排期。
- 新增游戏任务同步 `argument.yaml`、`task.yaml`、`SCHEDULER_PRIORITY`、i18n 源文案和 `algs.py`。通过 `config_updater` 和 `fill_i18n_<ns>` 生成，避免直接修改 `assets.py`、`args.json`、`config_generated.py` 和 i18n JSON。运行时状态/账本/缓存等非实例 JSON 放 `config/state/`，不要放 `config/` 顶层。
- 提交前运行 `toolkit/python.exe -m dev_tools.alas_lint --severity high`、`git diff --check` 和定向离线单测，再核对 `git status --short`。**每次改动或修复验证通过后立即 `git commit`（一次修复/适配一个提交，提交信息不带版本号），不要等用户说「提交」；只提交，不主动打 tag / 推送 / 发版。** 框架改动可显式传路径给 lint，`--all` 只覆盖 `module/`。CI 的离线检查清单见 `.github/workflows/offline-checks.yml`。单测跨游戏分进程。必需回归素材提交前去掉无关账号信息，放进 `dev_tools/fixtures/`。
- 实机只在测试范围需要时运行，确认设备和配置。正常 WebUI 启动可能恢复上次进程，`patrol_games` 会运行启用的任务并写排期。
