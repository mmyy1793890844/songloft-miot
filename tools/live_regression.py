#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 Songloft 宿主机上运行的真机只读自检（标准库，无第三方依赖）。

用法:
  python3 tools/live_regression.py
  SONGLOFT_TOKEN=... python3 tools/live_regression.py
  python3 tools/live_regression.py --help

环境变量:
  SONGLOFT_BASE               Songloft API 地址，默认 http://127.0.0.1:58091
  SONGLOFT_TOKEN              API Token；未设置时尝试读取 /run/songloft-token
  MIOT_ACCOUNT_ID             可选，指定用于设备/播放状态查询的账号 ID；未设置时取首个已登录账号
  MIOT_DEVICE_ID              可选，指定播放状态设备 ID；未设置时取设备列表中首台在线设备
  SONGLOFT_EXPECTED_ENTRY_FILE  可选，期望的 entryHash 文件；默认 /etc/songloft-expected-entry

脚本只发送 GET 请求，不会播放、停止或修改任何任务与配置。
"""
import argparse
import json
import os
import sys
import urllib.request

BASE = os.environ.get("SONGLOFT_BASE", "http://127.0.0.1:58091").rstrip("/")
EXPECTED_ENTRY_FILE = os.environ.get(
    "SONGLOFT_EXPECTED_ENTRY_FILE", "/etc/songloft-expected-entry"
)


def token():
    t = os.environ.get("SONGLOFT_TOKEN", "").strip()
    if t:
        return t
    for path in ("/run/songloft-token",):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                value = f.read().strip()
                if value:
                    return value
    raise SystemExit("no Songloft token; set SONGLOFT_TOKEN or /run/songloft-token")


def get(path, auth=True):
    req = urllib.request.Request(BASE + path)
    if auth:
        req.add_header("Authorization", "Bearer " + token())
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    global BASE
    ap = argparse.ArgumentParser(
        description="Songloft MIoT 插件真机只读自检（只发 GET，不修改运行状态）"
    )
    ap.add_argument("--base", default=BASE, help="Songloft API 地址（默认读取 SONGLOFT_BASE）")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")

    errs = []
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, ok, detail))
        if not ok:
            errs.append(name)
        print(("OK   " if ok else "FAIL ") + name + (" | " + detail if detail else ""))

    health = get("/api/v1/health", auth=False)
    chk("health", health.get("status") == "ok", str(health))

    ver = get("/api/v1/version", auth=False)
    chk("version", bool(ver.get("version")), str(ver.get("version")))

    plugins = get("/api/v1/jsplugins").get("plugins", [])
    miot = next(
        (p for p in plugins if p.get("id") == "miot" or p.get("name") == "miot"), None
    )
    if miot is None and plugins:
        miot = plugins[0]
    chk(
        "plugin active",
        bool(miot and miot.get("status") == "active" and not miot.get("error")),
        str({k: (miot or {}).get(k) for k in ("status", "entry_hash", "error")}),
    )

    auth = get("/api/v1/jsplugin/miot/auth/status").get("data", [])
    a0 = auth[0] if auth else {}
    chk(
        "auth",
        a0.get("logged_in") is True and a0.get("is_valid") is True,
        f"logged_in={a0.get('logged_in')} is_valid={a0.get('is_valid')}",
    )

    account_id = (
        os.environ.get("MIOT_ACCOUNT_ID", "").strip()
        or str(a0.get("account_id") or a0.get("id") or "")
    )
    if not account_id:
        chk("account id", False, "no logged-in account; set MIOT_ACCOUNT_ID")
        print("RESULT: FAIL " + ",".join(errs))
        return 1

    dev = get(f"/api/v1/jsplugin/miot/mina/devices?account_id={account_id}")
    data = dev.get("data", dev) if isinstance(dev, dict) else dev
    found = []

    def walk(x):
        if isinstance(x, dict):
            if "device_id" in x or "did" in x or ("name" in x and "presence" in str(x)):
                found.append(x)
            for v in x.values():
                if isinstance(v, (list, dict)):
                    walk(v)
        elif isinstance(x, list):
            for y in x:
                walk(y)

    walk(data)
    # 去重（同一设备对象可能出现在多个账户包装层）
    uniq = {}
    for d in found:
        k = d.get("device_id") or d.get("did") or d.get("id") or id(d)
        uniq[k] = d
    devices = list(uniq.values())

    def is_online(d):
        return (
            d.get("presence") == "online"
            or d.get("online") is True
            or d.get("is_online") is True
        )

    online_devices = [d for d in devices if is_online(d)]
    chk(
        "devices online",
        len(devices) > 0 and len(online_devices) == len(devices),
        f"online={len(online_devices)} total={len(devices)}",
    )

    device_id = os.environ.get("MIOT_DEVICE_ID", "").strip()
    if not device_id and online_devices:
        d0 = online_devices[0]
        device_id = str(d0.get("device_id") or d0.get("did") or d0.get("id") or "")
    if device_id:
        ps = get(
            f"/api/v1/jsplugin/miot/player/status?account_id={account_id}&device_id={device_id}"
        )
        d = ps.get("data") or {}
        chk(
            "player api",
            ps.get("success") is True,
            f"state={d.get('state')} mode={d.get('play_mode')} index={d.get('current_index')}",
        )
    else:
        chk("player api", False, "no online device found; set MIOT_DEVICE_ID")

    expected = os.environ.get("SONGLOFT_EXPECTED_ENTRY", "").strip()
    if not expected and os.path.exists(EXPECTED_ENTRY_FILE):
        with open(EXPECTED_ENTRY_FILE, encoding="utf-8") as f:
            expected = f.read().strip()
    if expected:
        chk(
            "entry hash matches expected",
            bool(miot and miot.get("entry_hash") == expected),
            f"got={(miot or {}).get('entry_hash', '')[:16]} expected={expected[:16]}",
        )

    print("RESULT:", "PASS" if not errs else "FAIL " + ",".join(errs))
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())