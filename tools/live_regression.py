#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 NAS 上运行的真机只读自检（标准库，无第三方依赖）。

用法（在 NAS 上，root）:
  python3 tools/live_regression.py                 # 自动读 /run/songloft-token
  SONGLOFT_TOKEN=... python3 tools/live_regression.py

干跑/真机验收都可；只发 GET，不会播放或停止音乐。
"""
import json, os, sys, urllib.request

BASE = os.environ.get("SONGLOFT_BASE", "http://127.0.0.1:58091")
ACCOUNT = os.environ.get("MIOT_ACCOUNT_ID", "YOUR_ACCOUNT_ID")
DEVICE = os.environ.get("MIOT_DEVICE_ID", "YOUR_DEVICE_ID")


def token():
    t = os.environ.get("SONGLOFT_TOKEN", "").strip()
    if t:
        return t
    for p in ("/run/songloft-token",):
        if os.path.exists(p):
            return open(p).read().strip()
    raise SystemExit("no Songloft token; set SONGLOFT_TOKEN")


def get(path, auth=True):
    req = urllib.request.Request(BASE + path)
    if auth:
        req.add_header("Authorization", "Bearer " + token())
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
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
    miot = next((p for p in plugins if p.get("id") == "miot" or p.get("name") == "miot"), None)
    if miot is None and plugins:
        miot = plugins[0]
    chk("plugin active", bool(miot and miot.get("status") == "active" and not miot.get("error")),
        str({k: (miot or {}).get(k) for k in ("status", "entry_hash", "error")}))
    auth = get("/api/v1/jsplugin/miot/auth/status").get("data", [])
    a0 = auth[0] if auth else {}
    chk("auth", a0.get("logged_in") is True and a0.get("is_valid") is True,
        f"logged_in={a0.get('logged_in')} is_valid={a0.get('is_valid')}")
    dev = get(f"/api/v1/jsplugin/miot/mina/devices?account_id={ACCOUNT}")
    data = dev.get("data", dev) if isinstance(dev, dict) else dev
    found = []
    def walk(x):
        if isinstance(x, dict):
            if "device_id" in x or "did" in x or "name" in x and "presence" in str(x):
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
    online = sum(1 for d in devices if d.get("presence") == "online" or d.get("online") is True or d.get("is_online") is True)
    chk("devices online", online == 3 and len(devices) == 3, f"online={online} total={len(devices)}")
    ps = get(f"/api/v1/jsplugin/miot/player/status?account_id={ACCOUNT}&device_id={DEVICE}")
    d = ps.get("data") or {}
    chk("player api", ps.get("success") is True,
        f"state={d.get('state')} mode={d.get('play_mode')} index={d.get('current_index')} song={(d.get('current_song') or {}).get('title')}")
    expected = ""
    if os.path.exists("/etc/songloft-expected-entry"):
        expected = open("/etc/songloft-expected-entry").read().strip()
    if expected:
        chk("entry hash matches expected", bool(miot and miot.get("entry_hash") == expected),
            f"got={(miot or {}).get('entry_hash', '')[:16]} expected={expected[:16]}")
    print("RESULT:", "PASS" if not errs else "FAIL " + ",".join(errs))
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())