#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 src/ 构建 miot 插件 zip（唯一可靠构建入口）。

用法:
  python tools/build.py                 # 用 src/plugin.json 里的版本构建
  python tools/build.py --version 2026.12.29.10
  python tools/build.py --no-check      # 跳过 node --check（不推荐）

产物:
  dist/miot.jsplugin.zip   ← 上传/热重载用
  dist/build_info.json     ← entry_hash / zip_sha256 / 大小 / commit
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_node_check(main_path):
    node = shutil.which("node")
    if not node:
        print("WARN: node not found, skip `node --check`", file=sys.stderr)
        return
    r = subprocess.run([node, "--check", main_path], capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit("node --check FAILED")


def write_plugin_json(version=None):
    pj_path = os.path.join(SRC, "plugin.json")
    pj = json.load(open(pj_path, encoding="utf-8"))
    main_bytes = open(os.path.join(SRC, "main.js"), "rb").read()
    entry_hash = hashlib.sha256(main_bytes).hexdigest()
    if version:
        pj["version"] = version
        open(os.path.join(ROOT, "VERSION"), "w", encoding="utf-8", newline="\n").write(version + "\n")
    pj["entryHash"] = entry_hash
    with open(pj_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(pj, ensure_ascii=False, indent=2) + "\n")
    return pj, main_bytes, entry_hash


def build_zip(pj, main_bytes, out_zip):
    files = []
    files.append(("main.js", main_bytes))
    pj_bytes = (json.dumps(pj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    files.append(("plugin.json", pj_bytes))
    static_dir = os.path.join(SRC, "static")
    files.append(("static/", b""))
    for dirpath, dirnames, filenames in os.walk(static_dir):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, SRC).replace(os.sep, "/")
            files.append((rel, open(full, "rb").read()))
    if os.path.exists(out_zip):
        os.remove(out_zip)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zo:
        for name, data in files:
            zi = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            zi.external_attr = (0o40755 if name.endswith("/") else 0o100644) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            zo.writestr(zi, data)


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="更新 src/plugin.json 与 VERSION 后构建")
    ap.add_argument("--no-check", action="store_true")
    args = ap.parse_args()
    os.makedirs(DIST, exist_ok=True)
    if not args.no_check:
        run_node_check(os.path.join(SRC, "main.js"))
    pj, main_bytes, entry_hash = write_plugin_json(args.version)
    out_zip = os.path.join(DIST, "miot.jsplugin.zip")
    build_zip(pj, main_bytes, out_zip)
    info = {
        "version": pj["version"],
        "entry_hash": entry_hash,
        "zip_sha256": sha256_file(out_zip),
        "zip_size": os.path.getsize(out_zip),
        "main_size": len(main_bytes),
        "min_host_version": pj.get("minHostVersion"),
        "source_commit": git_commit(),
    }
    with open(os.path.join(DIST, "build_info.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()