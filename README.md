# miot-plugin（Songloft 小爱音箱插件本地工程）

本目录是 Songloft 官方插件 `songloft-plugin-miot` 的**本地可维护分支**：上游基线为 `2026.12.23.0`（commit `aaf060e`，tag `v2026.12.23.0`），之后以逐版本 commit/tag 叠加了 29.1～29.14 的修复补丁（29.12 启用并增强上游内置的定时任务/音乐闹钟；29.14 增加节假日数据运行时刷新+本地缓存+内置兜底），避免再直接手改 950 KB 压缩 `main.js`。

## 目录

- `vendor/upstream/`：上游原始 `2026.12.23.0` 的 `main.js`、`plugin.json`、`static/`（只读基线，用于升级时三分比对）。
- `src/`：当前线上源码（`main.js` 为压缩产物，`plugin.json`、`static/` 与上游相同的 UI 资源）。
- `tools/build.py`：**唯一构建入口**。做 `node --check` → 更新 `entryHash`/`VERSION` → 打包 `dist/miot.jsplugin.zip` → 写 `dist/build_info.json`。
- `tests/test_source.py`：自动构建 + 语法检查 + 历史不变量检查 + 调用 Node 单测 + 校验 zip 内容。
- `tests/unit_logic.mjs`：从真实 `src/main.js` 抽取方法（不复制代码）单测歌单别名、随机指令解析、随机起始排除逻辑。
- `tools/live_regression.py`：在 NAS 上运行的真机只读自检（health / 插件 active / entry_hash 与 `/etc/songloft-expected-entry` 比对 / 登录双 true / 3 台设备 presence=online / 播放接口）。
- `dist/`：构建产物（不入库，可随时重建）。

## 常用命令

```powershell
cd <path-to-repo>
# 改完 src/main.js 后发布新版本（自动改 plugin.json + VERSION + 打包 + 校验）
python tools\build.py --version 2026.12.29.11
python tests\test_source.py
```

改动规则：每次只做唯一字符串替换并 `assert count == 1`（脚本保留在 `..\_审查_20261229\` 或后续审查目录）；先本地构建/单测通过，再部署到 NAS。

## NAS 部署流程（热重载）

1. 备份线上 `<songloft-data>/data/jsplugins/miot.jsplugin.zip`（以及需要的 `jsplugins_data/miot/cache/main.jsc*`）到 `<backup-dir>/`（带版本号后缀）。
2. 覆盖 `miot.jsplugin.zip`，等约 30–35 秒热重载（或 `docker restart songloft` 后等待 10 秒）。
3. 验证：
   - `/api/v1/jsplugins` 中 `status=active`、`entry_hash` 等于 `dist/build_info.json` 的 `entry_hash`、`error=null`；
   - `/api/v1/jsplugin/miot/auth/status` 为 `logged_in=true` 且 `is_valid=true`；
   - 真机发指令回归（随机起播 / 随机组合指令 / 上一首 / 下一首 / 闹钟）。
4. 任何容器重启后执行 `/usr/local/sbin/songloft-relogin.sh --check`。

## 版本历史

见 `../版本与补丁台账.md` 与 `git log --oneline --decorate`；每个发布版本均有 `v<版本>` tag。回退：
`git show v2026.12.29.9:src/main.js > src/main.js` 后按旧版 `plugin.json`/`build_info.json` 重新打包上传。

## 上游升级步骤

1. 解包新上游到 `vendor/upstream/<新版本>/`（保留旧基线）。
2. 用 `git diff v2026.12.23.0..main -- src/main.js` 的思路对照本分支每个 commit 的改动（`git log --oneline` 含每个修复说明）；新上游若重命名压缩变量，按不变量/功能逐条重新移植。
3. 更新 `src/static`、`src/plugin.json` 上游字段（保留本地 `version`/`entryHash` 由 build.py 写），核对 `minHostVersion` 与宿主机版本（见台账兼容性记录）。
4. 单测 + NAS 真机回归 + 备份后部署。

## 备注

- 源码中不包含任何 NAS/小米/Server酱 凭据；真机脚本只从运行环境或系统文件读取。
- 上游 `minHostVersion=2.13.14`，当前宿主已升级到 v2.13.17，满足要求；升级宿主前按 `../宿主版本兼容性核对_20261229.md` 与版本台账的清单核对。
- `plugin.json` 内的 `zipHash` 是上游发布清单字段（不能自包含当前 zip 的哈希），本地构建产物哈希以 `dist/build_info.json` 的 `zip_sha256` 和 `entry_hash` 为准；宿主加载也是以 `entryHash` 为主。
- **29.11 起 `updateUrl` 指向本地不可达地址** `http://127.0.0.1:9/...`，用于阻止宿主自动更新（此前日志出现 `auto-update ... failed=1`，GitHub 一旦可达就会用上游包覆盖本地补丁）。`tests/test_source.py` 已加不变量；需要升级上游时必须人工拉取新上游、重放补丁并按 `../宿主版本兼容性核对_20261229.md` 回归后部署，不能走自动更新。
- **29.14 节假日运行时刷新**：调度器启动时及每 6 小时异步拉取 `holiday-cn` 当年/次年 JSON（优先 `fastly.jsdelivr.net`），校验后缓存到 storage `holiday_cache_v1`；查询时远程成功年份为权威数据，未覆盖年份或网络失败回退插件内置 2026/2027 表。新增压缩源码变量统一用 `SL_HOL_*` 前缀，避免与 esbuild 压缩变量冲突。