# 部署与运维参考

本文面向在 NAS（Docker / fnOS / 群晖等）上运行 Songloft 的部署者，给出安装增强版 miot 插件、回滚、容器护栏、日志治理、登录自愈与闹钟巡检的参考做法。

> **范围说明**：本仓库只包含 miot 插件本体、构建/测试脚本与文档。容器限额、看门狗、日志轮转、开机重登、Server酱告警与自检面板属于部署环境运维配套脚本，需按你的环境自行配置；下面给出经过验证的参数与接口建议，不包含任何密钥或个人配置。
>
> 以下命令中的 `<songloft-data>`、`<backup-dir>`、`<container>` 请替换为实际路径与容器名。

---

## 1. 前置检查

| 项目 | 要求 / 建议 |
|---|---|
| Songloft 宿主 | **>= 2.13.14**；实测 `2.13.17`。宿主 `2.13.1` 缺少插件页 `web-core` 资源，可能导致插件设置页空白 |
| 插件版本 | 当前 `2026.12.29.16` |
| 容器资源 | 建议内存上限 512 MB–1 GB（实测 768 MB、swap 1536 MB、CPU 2 核、pids 512） |
| 数据权限 | 插件数据目录 `700`；`accounts`、`config` 等敏感文件 `600` |
| 健康检查 | `GET /api/v1/health` 返回 `status=ok` |
| 时区 | 容器与调度器使用同一时区（`Asia/Shanghai`），否则定时任务会偏移 |
| 网络 | NAS 能访问小米云端与 `holiday-cn` 镜像；音箱能访问 Songloft 的局域网地址 |

---

## 2. 安装与升级

### 2.1 备份

升级前至少备份：

```bash
# 1) 现有插件包
cp "<songloft-data>/jsplugins/miot.jsplugin.zip" "<backup-dir>/miot.jsplugin.<旧版本>.zip"

# 2) 插件运行数据（含账号、配置、定时任务、随机历史）
tar -czf "<backup-dir>/miot-data.<旧版本>.tar.gz" \
  -C "<songloft-data>" jsplugins_data/miot
```

同时记录：

- 旧版 `dist/build_info.json` 的 `entry_hash` 与 `zip_sha256`；
- 旧版 `plugin.json` 的 `version`；
- 当前宿主版本与容器镜像 tag。

### 2.2 安装

**方式 A：管理端上传（推荐）**

在 Songloft 管理端「插件」页替换/安装「智能音箱」插件，选择 `dist/miot.jsplugin.zip`，等待加载完成（约 30–45 秒热重载，必要时重启容器）。

**方式 B：文件替换**

```bash
cp dist/miot.jsplugin.zip "<songloft-data>/jsplugins/miot.jsplugin.zip"
# 等待宿主热重载；或按部署计划重启容器
docker restart <container>
```

### 2.3 验证

1. **指纹一致**：`/api/v1/jsplugins` 中 `miot` 插件 `status=active`、`error` 为空，`entry_hash` 等于 `dist/build_info.json` 的 `entry_hash`；
2. **账号正常**：`GET /api/v1/jsplugin/miot/auth/status` 返回中 `logged_in=true` 且 `is_valid=true`；
3. **设备在线**：设备列表全部为在线（或至少目标音箱在线）；
4. **页面可用**：打开插件页 →「设置」，确认「设备 / 播放 / 语音 / AI / 定时 / 工具箱」可正常进入；
5. **定时任务**：进入「定时」确认总开关开启、任务启用、时间与歌单正确；
6. **真机验证**：分别口述一次「下一首」与一次随机点歌，确认切歌与起播正常。

或运行只读巡检：

```bash
SONGLOFT_BASE=http://127.0.0.1:<api端口> \
SONGLOFT_TOKEN="$(cat /run/songloft-token)" \
python3 tools/live_regression.py --help
```

### 2.4 回滚

```bash
cp "<backup-dir>/miot.jsplugin.<旧版本>.zip" "<songloft-data>/jsplugins/miot.jsplugin.zip"
# 等待热重载或重启容器
```

回滚后核对 `entryHash` 等于旧版本记录值，并重新验证账号与定时任务。若同时需要恢复数据：

```bash
docker stop <container>   # 仅在确认需要恢复数据时停止
tar -xzf "<backup-dir>/miot-data.<旧版本>.tar.gz" -C "<songloft-data>"
docker start <container>
```

> 恢复数据会覆盖账号、定时任务与随机历史，请确认备份时间点。恢复后建议检查文件权限为 `600`。

---

## 3. 容器护栏（建议）

### 3.1 资源上限

```bash
docker update \
  --memory=768m --memory-swap=1536m --cpus=2 --pids-limit=512 \
  <container>
```

- 内存上限不宜过低：压缩 `main.js` 首次加载、歌单索引与语音监听峰值需要余量；768 MB 是已验证值，低配设备可从 512 MB 试起并观察 OOM。
- 若使用 Docker Compose，请同步写入 `deploy.resources.limits`，避免容器重建后限额丢失。

### 3.2 健康检查

```yaml
healthcheck:
  test: ["CMD-SHELL", "curl -fsS http://127.0.0.1:58091/api/v1/health || exit 1"]
  interval: 30s
  timeout: 5s
  retries: 3
  start_period: 30s
```

端口与路径以实际 Songloft API 为准；健康检查超时/失败阈值可按 NAS 负载调整。

### 3.3 宿主看门狗

容器自身可能被误停或异常退出；建议在 NAS 宿主机配置轻量看门狗（每 2 分钟）：

- 检查容器处于 Running；
- 请求 `/api/v1/health`；
- 连续 2 次异常才 `docker restart`，避免偶发慢响应引发重启风暴；
- 重启后等待健康接口恢复，并记录一次日志。

---

## 4. 日志治理

### 4.1 应用日志轮转

Songloft 核心日志常见为单文件 20 MB 切片但没有按天清理，长期运行可能堆积数百 MB。建议：

- 只保留最近 **3 天**日志；
- 每日低峰时段（例如 03:15）执行清理；
- 清理动作记录到独立日志文件（如 `/var/log/songloft-log-prune.log`）；
- 关闭 debug 日志（debug 会显著放大日志量与磁盘写入）；
- 清理前先统计文件数与占用，清理后输出保留结果。

示例策略：

```bash
# 示意：按修改时间清理 3 天前的 songloft 日志（请先确认实际日志目录与命名）
find /var/log/songloft -type f -name '*.log*' -mtime +3 -print -delete \
  >> /var/log/songloft-log-prune.log 2>&1
```

> 首次清理前请确认文件确实属于 Songloft 日志，避免误删其它服务日志；不要使用未限定目录的 `find /`。

### 4.2 插件运行日志

- 插件日志通过 `songloft.log` 写入宿主日志，关键前缀包括 `[Scheduler]`、`[MusicCommandService]`、`[VoiceDispatcher]`、`[PlaylistManager]`、`[Holiday]`、`[auth]`；
- 排查时先按前缀与时间点过滤；提交 Issue 前务必脱敏账号 ID、设备 ID、内网地址与播放记录。

---

## 5. 数据权限

```bash
chmod 700 "<songloft-data>/jsplugins_data/miot"
chown -R <songloft运行用户>:<songloft运行组> "<songloft-data>/jsplugins_data/miot"
find "<songloft-data>/jsplugins_data/miot" -type f -exec chmod 600 {} \;
```

- `accounts` 内含小米 passToken；`config` 可能含外部服务地址或密钥；`play_history_v1`、`scheduled_tasks`、`schedule_logs` 含使用习惯；
- 不要把 `jsplugins_data/`、日志文件、备份包提交到 Git 或上传到公开网盘；
- 若插件设置页或 API 暴露外网，务必加反向代理鉴权与 HTTPS，不要直接暴露 `/api/v1`。

---

## 6. 登录自愈与开机重登（参考）

插件内置 29.9 登录自愈：启动自动登录失败按 15 秒起指数退避重试（上限 300 秒），token 过期自动刷新，重登成功后重启刷新定时器。宿主机可再加一层保险：

1. **开机顺序**：等 Songloft API 就绪（最多 90 秒）再检查登录状态，避免开机时 DNS/网络未就绪造成假失败；
2. **巡检频率**：每 5 分钟检查 `auth/status` 的 `logged_in` 与 `is_valid`；
3. **自动重登**：若宿主提供管理 Token/凭据文件，可在 API 校验失败时调用管理端登录接口换取新的管理 Token，再调用插件重登接口；
4. **告警**：重登连续失败 3 次才告警，恢复时发送恢复通知；告警配置（如 Server酱 SendKey）只存在宿主机受限文件或环境变量，不写进脚本、仓库或日志；
5. **避免重复触发**：`@reboot` 与开机脚本不要同时执行同一套重登逻辑，否则可能撞车或产生假成功记录。

> 若小米侧使 passToken 失效（修改密码、账号安全策略、长期离线），任何自动重登都无法绕过，需要人工在插件设置页重新扫码或输入密码。

---

## 7. 闹钟起播巡检与告警（可选）

内置定时任务已包含失败重试与日志，但“到点是否真的开始播放”仍建议做端到端巡检：

- 在每个工作日闹钟时间点 **+3 分钟**检查目标设备播放状态（例如 `player/status` 返回 `state=playing` 或 `is_playing=true`）；
- 若未播放，读取定时执行日志区分三类原因：
  1. **未收到指令 / 任务未执行**：调度器总开关关闭、任务被停用、时间/节假日配置错误；
  2. **收到指令但未起播**：音箱离线、账号失效、歌单索引未就绪、MIoT 接口失败；
  3. **起播后中断**：音箱被其它语音/媒体打断、网络或供电异常；
- 失败通过已配置的通知通道（如 Server酱微信推送）发送，同一天同一时段去重，避免重复轰炸；
- 通知内容只发结论与排查提示，不包含 token、完整账号 ID 或内网地址；
- 节假日可跳过巡检或在任务配置中已由节假日模式处理。

> 若同时保留米家「闹钟」场景的语音点歌动作，请确保米家与插件内置定时任务不要在同一时间对同一台音箱重复起播；二者选其一作为主起播源。

---

## 8. 自检面板（可选）

可在局域网内提供一个只读状态页（例如由 cron 每 5 分钟生成静态 HTML，通过 NAS 内部 Web 端口访问），展示：

- 插件版本与 `entry_hash` 是否匹配预期；
- 账号 `logged_in` / `is_valid`；
- 设备在线数量与目标音箱曲目、播放模式；
- 最近随机历史与游标；
- 定时任务列表、最近执行记录与闹钟巡检结果；
- 容器限额、当前内存占用、看门狗与最近重登时间。

安全要求：

- 只监听局域网或加访问鉴权；
- 页面不输出任何 token、密码、passToken、完整账号/设备 ID 或精确家庭住址；
- 生成脚本只读查询，不修改播放状态或任务配置。

---

## 9. 升级发布检查清单

- [ ] 修改已提交并打 tag，`VERSION` 与 `src/plugin.json.version` 一致；
- [ ] `python tools/build.py` 成功，`node --check` 通过；
- [ ] `python tests/test_source.py` 全部通过；
- [ ] `python tools/live_regression.py` 真机只读通过；
- [ ] 人工验证随机点歌、固定「下一首」、定时任务与登录恢复；
- [ ] 已备份旧 zip 与插件数据目录；
- [ ] 发布 Release 附带 `miot.jsplugin.zip` 与 `build_info.json`，`CHANGELOG.md` 已更新；
- [ ] 仓库内无凭据、账号 ID、内网地址与真实播放记录。