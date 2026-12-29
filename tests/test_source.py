#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""源码不变量 + 构建产物单元测试（不接触真机，不需要任何凭据）。

用法:
  python tests/test_source.py
  python tests/test_source.py --skip-build   # 只检查源码不重新构建
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true")
    args = ap.parse_args()

    # 默认先构建，确保 plugin.json/entryHash 与 main.js 同步，再检查产物
    if not args.skip_build:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build.py")],
                           capture_output=True, text=True)
        require(r.returncode == 0, "build 失败:\n" + r.stdout + r.stderr)

    main_path = os.path.join(SRC, "main.js")
    main_text = open(main_path, "r", encoding="utf-8").read()
    main_bytes = main_text.encode("utf-8")
    pj = json.load(open(os.path.join(SRC, "plugin.json"), encoding="utf-8"))
    version_line = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()

    require(pj["version"] == version_line, "VERSION 与 src/plugin.json version 不一致")
    require(pj["entryHash"] == hashlib.sha256(main_bytes).hexdigest(), "entryHash 与 main.js 不一致")
    require(str(pj.get("updateUrl", "")).startswith("http://127.0.0.1:9/"),
            "本地补丁分支必须禁用上游自动更新（updateUrl 指向本地不可达地址），避免宿主自动更新覆盖补丁")

    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", main_path], capture_output=True, text=True)
        require(r.returncode == 0, "node --check 失败: " + r.stderr)
        unit = os.path.join(ROOT, "tests", "unit_logic.mjs")
        if os.path.exists(unit):
            r = subprocess.run([node, unit], capture_output=True, text=True)
            require(r.returncode == 0, "unit_logic 失败:\n" + r.stdout + r.stderr)
            print(r.stdout.strip())
    else:
        print("WARN: node not installed, skip syntax check")

    # 历史补丁不变量（确保回退/重建不会悄悄丢失关键修复）
    invariants = {
        "29.1 双指令 Promise+await": ["return this.dispatch(e,t,r).catch", "await Nt.submit(s)"],
        "29.8 随机首曲": ["pickRandomStartIndex", "randomStart:!0", "avoidSongId"],
        "29.9 登录自愈": ["scheduleLoginRetry", "logged_in:s,is_valid:s", "startTokenRefresh(e),{state:\"success\""],
    }
    for name, needles in invariants.items():
        for n in needles:
            require(n in main_text, f"缺少不变量[{name}]: {n}")

    def ver_tuple(v):
        return tuple(int(x) for x in v.split("."))

    if ver_tuple(pj["version"]) >= (2026, 12, 29, 10):
        invariants_2910 = {
            "随机历史持久化": ["play_history_v1", "recordPlayHistory", "getRecentPlayHistoryIndices"],
            "随机模式上一首历史栈": ["getPreviousIndex(){", "getPlaylistHistoryEntry"],
            "随机组合指令": ["parseRandomPlaylistCommand", "tryExecuteRandomPlaylistCombo"],
            "歌单别名": ["resolvePlaylistAlias", "老薛"],
        }
        for name, needles in invariants_2910.items():
            for n in needles:
                require(n in main_text, f"缺少不变量[{name}]: {n}")

    if ver_tuple(pj["version"]) >= (2026, 12, 29, 12):
        invariants_2912 = {
            "内置定时增强：持久化去重": ["schedule_runs_v1", "loadRuns()", "saveRuns("],
            "内置定时增强：双跑去重": ["isAnyTargetPlaying", "目标设备已在播放，跳过本次起播（防重复）", "new qa(E,i,oe)"],
            "内置定时增强：失败重试": ["attempt<=3", "10 秒后重试"],
            "内置定时增强：日志持久化": ["r=await t.getScheduleLogs()"],
        }
        for name, needles in invariants_2912.items():
            for n in needles:
                require(n in main_text, f"缺少不变量[{name}]: {n}")

    if ver_tuple(pj["version"]) >= (2026, 12, 29, 13):
        invariants_2913 = {
            "节假日运行时刷新": ["holiday_cache_v1", "[Holiday] 节假日数据已更新", "refreshHolidays()"],
            "节假日数据源镜像": ["fastly.jsdelivr.net/gh/NateScarlet/holiday-cn@master/"],
            "节假日缓存优先查询": ["function yc(a){", "SL_HOL_CACHE_MAP.has(t)", "SL_HOL_CACHE_YEARS&&SL_HOL_CACHE_YEARS.has(a.getFullYear())"],
        }
        for name, needles in invariants_2913.items():
            for n in needles:
                require(n in main_text, f"缺少不变量[{name}]: {n}")

    if ver_tuple(pj["version"]) >= (2026, 12, 29, 15):
        invariants_2915 = {
            "语音复活护栏：观测序号与判定": [
                "getVoiceResumeGuardReason(){",
                "external-stop-pending",
                "foreign-media-takeover",
                "__slVrForeignSeq",
                "__slVrOwnSeq",
            ],
            "语音复活护栏：全部续播入口": [
                "Skip unmatched smart resume",
                "Skip non-playback smart resume",
                "Skip feedback smart resume",
            ],
        }
        for name, needles in invariants_2915.items():
            for n in needles:
                require(n in main_text, f"缺少不变量[{name}]: {n}")
        require(main_text.count("getVoiceResumeGuardReason?.()") == 4,
                "29.15 四个语音续播排程入口都必须先检查 getVoiceResumeGuardReason")

    if ver_tuple(pj["version"]) >= (2026, 12, 29, 16):
        invariants_2916 = {
            "语音复活护栏：播放证据过期": [
                "stale-play-evidence",
                "__slVrLastOwnAt=Date.now()",
                "Date.now()-this.__slVrLastOwnAt>35e3",
            ],
        }
        for name, needles in invariants_2916.items():
            for n in needles:
                require(n in main_text, f"缺少不变量[{name}]: {n}")

    # 不应包含任何已知的本机凭据明文（凭据只在运行时/系统文件里）
    # 注意：不要在测试源码里写入任何真实凭据字面量，只检查敏感字段形态。
    for bad in ["serverchan_url:", "pass_token\":\"", "SendKey=", "ghp_", "github_pat_"]:
        require(bad not in main_text, "源码疑似包含敏感串: " + bad[:8])

    if not args.skip_build:
        info = json.load(open(os.path.join(ROOT, "dist", "build_info.json"), encoding="utf-8"))
        zpath = os.path.join(ROOT, "dist", "miot.jsplugin.zip")
        require(info["entry_hash"] == pj["entryHash"], "build_info entry_hash 不一致")
        require(info["zip_sha256"] == hashlib.sha256(open(zpath, "rb").read()).hexdigest(), "zip sha 不一致")
        z = zipfile.ZipFile(zpath)
        names = z.namelist()
        for need in ["main.js", "plugin.json", "static/icon.svg", "static/index.html",
                     "static/main.lynx.bundle", "static/main.web.bundle"]:
            require(need in names, "zip 缺少 " + need)
        require(hashlib.sha256(z.read("main.js")).hexdigest() == pj["entryHash"], "zip 内 main.js 校验失败")
        zj = json.loads(z.read("plugin.json"))
        require(zj["version"] == pj["version"] and zj["entryHash"] == pj["entryHash"], "zip 内 plugin.json 错误")
        # 静态资源必须与 upstream 一致（除非有意升级 UI）
        for n in ["static/icon.svg", "static/index.html", "static/main.lynx.bundle", "static/main.web.bundle"]:
            up = os.path.join(ROOT, "vendor", "upstream", n)
            require(z.read(n) == open(up, "rb").read(), "静态资源与 upstream 不一致: " + n)
    print(f"OK: miot-plugin {pj['version']} 源码/构建测试通过")


if __name__ == "__main__":
    main()