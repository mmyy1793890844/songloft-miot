# 架构与实现说明

本文说明 `songloft-miot`（增强维护版）的运行位置、模块职责、关键数据流、状态存储与补丁维护方法。所有描述均以当前版本 `2026.12.29.16` 的源码为准。

---

## 1. 运行位置

```mermaid
flowchart LR
    subgraph Home["家庭局域网 / NAS"]
        subgraph Host["Songloft 宿主容器（NAS 上常驻）"]
            Core["Songloft Core\n账号/歌单/索引/API"]
            Plugin["miot 插件\nmain.js 单文件 bundle"]
            Data["插件数据目录\naccounts / config / 历史 / 定时"]
            Core --- Plugin
            Plugin --- Data
        end
        Browser["浏览器 / 管理端\n插件设置页（Lynx / Web）"]
        Speaker["小爱音箱\nMIoT 协议播放"]
        Browser --> Core
        Core --> Plugin
    end

    Xiaomi["小米云端\n登录 / 设备 / 对话事件 / 播放接口"]
    Holiday["holiday-cn 镜像\njsDelivr / GitHub Raw"]

    Plugin --> Xiaomi
    Xiaomi --> Speaker
    Plugin -. 播放 URL HTTP 拉流 .-> Core
    Plugin --> Holiday
```

- **插件运行在 NAS 上的 Songloft 宿主进程内**，随宿主容器常驻；不需要个人电脑开机。
- 浏览器只负责渲染插件设置页并通过宿主读写配置；页面关闭不影响定时任务、语音监听或播放。
- 小爱音箱通过小米云端接收播放指令并从 Songloft 拉取音频流；语音识别与对话事件同样经过小米云端。

---

## 2. 模块与职责

| 模块 / 关键对象 | 职责 | 主要外部交互 |
|---|---|---|
| 配置与账号存储（`ConfigManager` 等） | 读写 `config`、`accounts`（含 passToken）、`scheduled_tasks`、`schedule_logs`、`play_history_v1` 等 | `songloft.storage` |
| 账号管理 / 登录自愈 | 扫码、账号密码、手动 Token；自动登录、passToken 刷新、指数退避重试（15s → 300s） | 小米登录接口 |
| 对话监听（`ConversationMonitor`） | 轮询设备最新对话事件；空闲退避上限 2 秒，在播设备不延迟 | 小米云端对话事件 |
| 语音分发（`VoiceDispatcher`） | 固定控制词快路径、规则匹配、命令缓存、AI 指令分析或自定义指令；同批指令按顺序 `await` | 规则引擎 / AI Analyzer |
| 歌单与播放管理（`PlaylistManager`） | 当前曲目、播放模式、播放/暂停/切歌；随机起播与历史；随机「上一首」；语音续播护栏状态 | 索引管理器、`URLBuilder`、播放执行器 |
| URL 构建器（`URLBuilder`） | 构建小爱可访问的播放 URL；缓存 token 120 秒 | Songloft 公共路径、小米接口 |
| 语音续播协调器（`VoiceResumeCoordinator`） | 小爱说话 / TTS 打断后在合适时机恢复；受护栏检查 | `PlaylistManager`、TTS / 对话状态 |
| 定时调度器（`Scheduler`） | 10 秒 tick；任务到点 / 10 分钟内补播；时段去重；8 秒双跑保护；重试；日志 | `TaskExecutor`、节假日服务、存储 |
| 任务执行器（`TaskExecutor`） | 解析目标设备与任务参数；执行播放歌单、停止、音量、播放模式、播放时长 | `PlaylistManager`、`VoiceEngine`、设备分组 |
| 节假日服务（`SL_HOL_*`） | 启动与每 6 小时联网刷新；三镜像拉取、校验、缓存、内置 2026/2027 兜底 | `holiday-cn` 镜像、`holiday_cache_v1` |
| DLNA 接收器（上游） | 通过宿主公共路径 `/dlna` 暴露 UPnP/DLNA 接收端，供小爱发现播放 | 局域网 SSDP/HTTP |
| 设置页前端（上游静态资源） | Lynx（默认）与 Web 两套渲染资源 | 宿主插件 API |

> `src/main.js` 是压缩后的单文件 bundle，内部类名与变量名大多被压缩；定位逻辑时优先用日志前缀（如 `[Scheduler]`、`[MusicCommandService]`、`[VoiceDispatcher]`、`[PlaylistManager]`、`[Holiday]`、`[TaskExecutor]`）与测试中的不变量锚点。

---

## 3. 关键数据流

### 3.1 定时播放 / 音乐闹钟

```mermaid
flowchart TD
    A["每 10 秒 tick"] --> B{"任务启用？\n时间匹配？"}
    B -- 否 --> A
    B -- 是，或 10 分钟内补播 --> C{"schedule_runs_v1\n该时段已执行？"}
    C -- 是 --> A
    C -- 否 --> D["先写入去重记录"]
    D --> E{"播放类任务？"}
    E -- 是 --> F["等待 8 秒\n检查目标设备是否已在播放"]
    F -- 已在播放 --> G["记录跳过并结束"]
    F -- 未播放 --> H["执行任务"]
    E -- 否 --> H
    H --> I{"成功？"}
    I -- 是 --> J["写入执行日志（保留 200 条）"]
    I -- 否，且尝试 < 3 --> K["等待 10 秒重试"]
    K --> H
    I -- 否，达 3 次 --> J
```

- **星期 / 月份匹配**：`weekly` 按 `weekdays`（0=周日）匹配，`monthly` 按 `monthdays` 匹配。
- **节假日模式**（仅 `weekly` 使用）：
  - `ignore`：不查询节假日，按星期匹配；
  - `only_holiday`：目标日期为法定放假日时执行；无数据时退回按星期；
  - `exclude_holiday`：目标日期为法定放假日则跳过；调休补班日为工作日则执行；无数据时退回按星期。
- **补播窗口**：`now - 计划时间` 在 0～600,000 ms 内且调度日匹配，使用计划时间所在分钟作为 slot 标识。
- **播放时长**：`stop_after_minutes`（1–999 的整数）调用 `VoiceEngine.setSleepTimer(accountId, deviceId, "time", minutes)`；留空不设置停止定时。
- **音量**：`volume`（0–100）在起播前应用。
- **目标设备**：`target.devices[]` 或 `all_managed`；同组设备由 `groupCoordinator.getGroupPeers` 去重，避免一台触发同组重复起播。

### 3.2 随机播放与历史

```mermaid
flowchart LR
    A["随机播放歌单 / 随机组合指令"] --> B["解析歌单（含别名）"]
    B --> C["载入 play_history_v1\n设备+歌单作用域"]
    C --> D["构造候选索引\n排除上次进度歌曲 + 最近 20 首"]
    D --> E["随机选起始索引\nrandomStart=true"]
    E --> F["播放并记录历史\n上限 50 条 + 更新游标"]
    G["随机模式 上一首"] --> H["历史游标回退"]
    H --> F
```

- `play_history_v1` 结构为 `{ version, scopes }`，每个 scope 对应「设备 + 歌单」，记录历史条目与游标；最多保留 50 条。
- 若歌单长度不足以排除 20 首，会按实际可用候选收缩，不会出现空候选。
- 历史异步落盘做串行化（`_playHistorySave`），失败记录警告但不阻塞播放。

### 3.3 语音点歌 / 控制

```mermaid
sequenceDiagram
    participant U as 用户
    participant X as 小爱 / 小米云
    participant M as ConversationMonitor
    participant D as VoiceDispatcher
    participant P as PlaylistManager
    participant R as URLBuilder / 播放接口
    participant S as 音箱

    U->>X: 下一首 / 播放歌单，薛之谦
    X-->>M: 最新对话事件（轮询）
    M->>D: 文本
    D->>D: 固定控制词快路径 / 命令缓存 / 规则或 AI
    D->>P: next() / playPlaylist(...)
    P->>R: 获取播放 URL（token 缓存）
    R-->>P: URL
    P->>X: player_play_music（单曲 REPLACE_ALL）
    X->>S: 播放新曲
```

- 固定控制词（`下一首 / 切歌 / 换一首 / 下一曲 / 上一首 / 上一曲`）命中后不必等待规则引擎与 storage 完整链路；若小爱仍在 TTS 对话阶段，先取消旧对话再切歌。
- 同批多条指令：`VoiceDispatcher.submit` 返回 Promise，提交侧 `await`，不再丢指令。
- 命令匹配缓存减少重复规则匹配；缓存有版本号，指令开关或指令变更后可失效。
- 语音唤起（如「小爱同学，放首歌」「放一下薛之谦」）由小米内置技能处理时，插件可能只观察到对话事件而不接管；只有插件支持的规则指令或 AI 分析意图才进入插件播放链路。

### 3.4 语音续播与护栏

当语音交互或 TTS 打断正在播放的音乐时，`VoiceResumeCoordinator` 会在交互结束后尝试恢复。早期实现只检查本地 `isPlaying()`，可能出现「音乐早已停止但本地状态未同步，随后一句无关语音又把音乐放起来」。29.15/29.16 增加三道检查（任一命中即跳过续播）：

1. **`external-stop-pending`**：探测到设备外部停止，仍在确认窗口内；
2. **`foreign-media-takeover`**：设备播放已被外来媒体接管；
3. **`stale-play-evidence`**：最近一次确认本流在播距今超过 35 秒（仅对能上报可用状态的设备生效）。

正常在播时被语音 / TTS 打断仍按原逻辑恢复；无法上报可用状态的设备保留兼容路径。

### 3.5 登录自愈

- 启动时对每个账号 `autoLoginAll()`；若仍有账号 `is_valid` 为假，则以 15 秒初始延迟安排重试，指数退避至最大 300 秒。
- 自动登录 / 刷新使用持久化 passToken；token 过期触发刷新，刷新失败进入重登逻辑。
- 重登成功后调用 `startTokenRefresh(account)`，恢复周期刷新，并清除重试定时器。
- 账号 `accounts` 中存在 passToken 时，普通容器重启不需要重新扫码；若小米侧使 passToken 失效，则需要重新登录。

---

## 4. 状态存储与数据键

| 键 / 数据 | 保存内容 | 注意事项 |
|---|---|---|
| `config` | 插件全局配置（服务器地址、语音开关、轮询间隔、定时总开关、UI 偏好等） | 可能含外部服务地址；不放入仓库 |
| `accounts` | 小米账号、passToken、设备缓存 | 高敏感；建议目录 700、文件 600 |
| `scheduled_tasks` | 定时任务定义 | 由设置页或 API 维护 |
| `schedule_logs` | 定时执行日志 | 最多 200 条 |
| `schedule_runs_v1` | 任务 slot 去重记录 | 最多保留 100 个任务的最新 slot |
| `play_history_v1` | 每「设备 + 歌单」随机历史与游标 | 每作用域最多 50 条 |
| `holiday_cache_v1` | 节假日缓存与年份映射 | 记录 `fetchedAt` / `savedAt`；远程年份优先 |
| `voice_commands` / `custom_voice_commands` | 语音指令与自定义指令 | 指令变更应触发缓存失效 |

> 以上键由 `songloft.storage` 管理，实际物理文件位置由宿主部署决定。不同 Songloft 版本可能调整存储实现；升级宿主前请备份插件数据目录。

---

## 5. 版本与补丁维护策略

- **基线**：`vendor/upstream/` 保存上游 `2026.12.23.0` 的原始 `main.js`、`plugin.json` 与 `static/`；`src/static/` 必须与基线字节一致（测试强制校验）。
- **单文件事实**：`src/main.js` 是 esbuild 压缩后的 bundle，没有上游 source map 或 TypeScript 源码。本地改动通过顶部/锚点补丁层叠加，并用 `tests/test_source.py` 的关键字与行为断言锁定。
- **不可变清单**：`src/plugin.json` 的 `entryHash` 由 `tools/build.py` 根据 `main.js` 计算；`VERSION` 与 `plugin.json.version` 必须一致；`updateUrl` 必须以 `http://127.0.0.1:9/` 开头（禁用自动更新）。
- **静态资源**：`main.lynx.bundle`、`main.web.bundle`、`index.html`、`icon.svg` 等与上游保持字节一致，避免无意修改 UI。
- **测试即护栏**：`tests/test_source.py` 校验语法、单测、zip 内容、指纹、不变量；`tests/unit_logic.mjs` 从真实 `src/main.js` 抽取方法测试别名解析、随机组合指令与续播护栏。
- **开发流程**：
  1. 修改 `src/main.js`（必要时同步 `src/plugin.json` / 文档）；
  2. 更新 `tests/test_source.py` 不变量与 `tests/unit_logic.mjs` 单测；
  3. 运行 `python tests/test_source.py`；
  4. 需要发布时先提交源码并打新 tag，再运行 `python tools/build.py --version <版本>` 重新打包；
  5. 备份旧 zip，部署到测试环境/真机，执行 `tools/live_regression.py` 与必要的人工语音验证；
  6. 更新 `CHANGELOG.md`，创建 GitHub Release 并上传 zip 与 `build_info.json`。
- **回滚**：保留上一个 Release 的 zip；需要回滚时替换插件 zip 并等待热重载，确认 `entryHash` 与旧版一致，检查账号与定时任务。
- **上游升级注意**：上游若重新压缩或重命名变量，不能机械套用补丁；需按模块对照 `git log` 的版本说明逐条重新定位与移植，并重跑全部不变量与真机回归。

---

## 6. 已知边界与设计取舍

1. **不重写为模块化 TypeScript**：上游只提供压缩 bundle，当前优先保证补丁可重放、可测试、可回滚；长期方案是把补丁层抽为独立模块或推动上游合并，而不是维护渐行渐远的分叉。
2. **不切换到原生多曲队列**：小爱原生多曲队列协议不公开、风险高；保留单曲 `REPLACE_ALL`，通过快路径把切歌同曲重播从约 4.7 秒降到约 1.1 秒。
3. **不尝试绕过小米云端语音识别**：插件只能加速事件进入插件之后的链路；云端识别与对话下发延迟不可控。
4. **定时任务不替代高可靠硬件闹钟**：NAS 关机、容器故障或网络中断期间无法播放；依赖宿主 watchdog 与容器自启降低风险。
5. **运维脚本不在仓库内**：容器限额、看门狗、开机重登、Server酱告警、自检面板属于部署环境资产，见 `docs/DEPLOYMENT.md` 的建议。