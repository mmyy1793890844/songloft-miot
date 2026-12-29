# 更新日志（CHANGELOG）

本项目版本号遵循 `YYYY.MM.DD.N` 形式，所有对外发布均对应 Git tag 与 GitHub Release。上游基线为 `2026.12.23.0`。

> 说明：内部迭代号 `.13` 与 `.15` 未单独对外发布；`.13` 的节假日数据功能并入 `.14`，`.15` 的续播护栏补强并入 `.16`。

---

## [2026.12.29.16] - 2026-12-29

### 修复

- **语音续播护栏：播放证据过期判定（29.15 补强）**
  - `PlaylistManager` 记录设备观测序号 `__slVrOwnSeq`、外来媒体接管序号 `__slVrForeignSeq` 与最近一次确认本流在播的时间 `__slVrLastOwnAt`。
  - 四个语音续播排程入口统一调用 `getVoiceResumeGuardReason()`；当设备已外停但尚待二次确认、已被外来媒体接管、或距离最近一次本流在播证据超过 35 秒时，跳过 `smartResume()` 并记录 `[MusicCommandService] Skip … smart resume: <reason>`。
  - 保留对无法上报可用状态设备的兼容；正常在播时被语音/TTS 打断仍按原逻辑恢复。

### 测试

- `tests/test_source.py` 新增 29.15/29.16 不变量：四个续播入口检查、三个 guard reason、35 秒窗口。
- `tests/unit_logic.mjs` 新增 6 项护栏断言。

---

## [2026.12.29.14] - 2026-12-29

### 新增

- **节假日数据运行时联网刷新**
  - 调度器启动时与之后每 6 小时异步拉取 `NateScarlet/holiday-cn` 的当年及次年 JSON。
  - 镜像顺序：`fastly.jsdelivr.net` → `cdn.jsdelivr.net` → `raw.githubusercontent.com`，单次超时约 9 秒。
  - 校验通过后写入 `holiday_cache_v1`；远程年份数据为权威来源，未覆盖年份或网络失败时回退缓存与内置 2026/2027 年节假日表。
  - 新增压缩源码全局变量统一使用 `SL_HOL_*` 前缀，避免与 esbuild 压缩变量冲突。

---

## [2026.12.29.12] - 2026-12-29

### 新增 / 增强

- **内置定时播放（音乐闹钟）增强**
  - 定时器检查周期 30 秒 → 10 秒。
  - 错过任务时间点 10 分钟内自动补播；超过 10 分钟不补。
  - 新增 `schedule_runs_v1` 持久化执行记录，同一任务同一分钟只执行一次，重启不重复。
  - 播放类任务起播前等待 8 秒并检查目标设备是否已在播放，避免重启前后双跑重复起播。
  - 执行失败自动重试最多 3 次，间隔 10 秒。
  - 执行日志持久化，最多保留 200 条，可在「设置 → 定时」查看。
  - 定时任务配置界面与后端持久化（`scheduled_tasks`、`schedule_logs`）。

---

## [2026.12.29.11] - 2026-12-29

### 变更

- `plugin.json` 的 `updateUrl` 指向本地不可达地址 `http://127.0.0.1:9/songloft-plugin-miot-local-no-auto-update.json`，禁用宿主自动更新，防止上游分包覆盖本地增强补丁。
- `tests/test_source.py` 增加不变量：`updateUrl` 必须以 `http://127.0.0.1:9/` 开头。

---

## [2026.12.29.10] - 2026-12-29

### 新增

- **随机播放历史持久化**：`play_history_v1` 按「设备 + 歌单」作用域保存最近 50 条历史，随机起播避开最近 20 首（歌单长度允许时）。
- **随机模式「上一首」**：按历史游标回退到上一首实际播放过的歌曲，而非列表索引减一；顺序模式保持索引回退。
- **随机播放组合意图**：支持「随机播放 / 随机来点 / 随机放 / 随机听 / 随机播 + 歌单名」，一条语音完成歌单匹配与随机起播，并排除纯模式切换话术。
- **歌单别名**：`老薛`、`谦谦`、`薛之谦的歌`、`薛之谦歌单`、`薛之谦的歌单`、`薛的歌`、`老薛的歌`、`老薛歌单` 解析为「薛之谦」。

### 测试

- 新增随机历史持久化、随机上一首历史栈、随机组合指令、歌单别名不变量断言。

---

## [2026.12.29.9] - 2026-12-29

### 修复

- **登录与 token 刷新自愈加固**
  - 启动自动登录失败时按 15 秒起指数退避重试（上限 300 秒），不再只尝试一次。
  - 登录状态同时检查 `logged_in` 与 `is_valid`。
  - passToken 刷新失败自动重登；重登成功后重启 token 刷新定时器。
  - 优化 `handleTokenExpired` 流程，刷新失败进入重试调度。

---

## [2026.12.29.8] - 2026-12-29

### 修复

- **随机模式首曲随机**
  - 随机起播传入 `randomStart: true`，不再无条件读取上次播放进度。
  - 新增 `pickRandomStartIndex`，起播时通过 `avoidSongId` 避开上次进度所在歌曲。

---

## [2026.12.29.7] - 2026-12-29

### 优化

- `URLBuilder` 增加 token 缓存（120 秒），减少重复请求与小爱播放入口等待。

---

## [2026.12.29.6] - 2026-12-29

### 优化

- 在播设备的对话轮询不再退避延迟，缩短切歌与语音指令响应时间。

---

## [2026.12.29.5] - 2026-12-29

### 优化

- `RemoteCallerIntercom` 精确控制词（如「下一首」「上一首」）免去多余的 storage 读取等待（原约 0.5 秒）。

---

## [2026.12.29.4] - 2026-12-29

### 优化

- **「下一首 / 上一首」固定控制快路径**：播放中收到固定控制词时优先取消旧 TTS 对话并直接下发切歌，减少等待。
- 顺带修复切歌前旧对话状态可能干扰响应的问题。

---

## [2026.12.29.3] - 2026-12-29

### 优化

- **语音点歌链路加速（第一批）**
  - 空闲对话轮询上限由 5 秒缩短到 2 秒（与默认轮询间隔对齐）。
  - 新增匹配命令缓存（5 秒 → 300 秒，并随版本失效）。
  - 播放/停止类指令提前执行 stop，不再排在建立会话之后。

---

## [2026.12.29.1] - 2026-12-29

### 修复

- **同批双语音指令只处理最后一条**
  - `VoiceDispatcher.submit` 返回 Promise，调用方 `await submit(...)`，同一批「播放歌单」与「随机播放模式」按顺序全部执行，避免后一条覆盖前一条导致闹钟不放歌。
- 增加对应不变量测试。

---

## [2026.12.23.0] - 2026-12-23（上游基线）

### 基线能力

- 上游 `songloft-org/songloft-plugin-miot` 初始基线（commit `aaf060e`）。
- 功能包含：MIoT 协议投放歌曲到小爱音箱、扫码/账号密码/手动 Token 登录、设备管理与分组、歌单播放与播放模式、语音点歌与规则指令、AI 指令分析（可选）、TTS 与对话监听、DLNA 接收器、定时任务基础框架等。

[2026.12.29.16]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.16
[2026.12.29.14]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.14
[2026.12.29.12]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.12
[2026.12.29.11]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.11
[2026.12.29.10]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.10
[2026.12.29.9]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.9
[2026.12.29.8]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.8
[2026.12.29.7]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.7
[2026.12.29.6]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.6
[2026.12.29.5]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.5
[2026.12.29.4]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.4
[2026.12.29.3]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.3
[2026.12.29.1]: https://github.com/mmyy1793890844/songloft-miot/releases/tag/v2026.12.29.1
[2026.12.23.0]: https://github.com/songloft-org/songloft-plugin-miot/releases/tag/v2026.12.23.0