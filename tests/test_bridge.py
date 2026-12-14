#!/usr/bin/env python3
"""End-to-end smoke test: starts the server on a temp folder and probes it."""

import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TOKEN = "test-token-not-a-real-secret"
PORT = 18799
BASE = f"http://127.0.0.1:{PORT}"


def call(method, path, body=None, token=TOKEN):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "shared"
        root.mkdir()
        (root / "hello.txt").write_text("你好，钧", encoding="utf-8")
        (Path(tmp) / "secret.txt").write_text("outside", encoding="utf-8")
        config = {
            "root": str(root),
            "root_label": "shared",
            "port": PORT,
            "read_only": False,
            "backup": True,
            "token_sha256": hashlib.sha256(TOKEN.encode()).hexdigest(),
            "audit_log": str(Path(tmp) / "audit.log"),
        }
        config_path = Path(tmp) / "config.json"
        # utf-8-sig writes a BOM, exactly like Windows PowerShell 5.1's
        # Set-Content -Encoding UTF8 in install.ps1. Server must accept it.
        config_path.write_text(json.dumps(config), encoding="utf-8-sig")

        proc = subprocess.Popen(
            [sys.executable, str(HERE / "server.py"), "--config", str(config_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            for _ in range(50):
                try:
                    status, _ = call("GET", "/health")
                    break
                except Exception:
                    time.sleep(0.1)
            assert status == 200, "health failed"

            status, _ = call("GET", "/health", token="wrong")
            assert status == 401, f"bad token accepted: {status}"

            status, body = call("GET", "/list")
            assert status == 200 and body["entries"][0]["name"] == "hello.txt", body

            status, body = call("GET", "/read?path=hello.txt")
            assert base64.b64decode(body["content_base64"]).decode() == "你好，钧"

            for evil in ["../secret.txt", "..%2fsecret.txt", "/etc/passwd", "C:/Windows/win.ini"]:
                status, _ = call("GET", f"/read?path={evil}")
                assert status in (403, 404), f"traversal not blocked: {evil} -> {status}"

            payload = base64.b64encode("新内容".encode()).decode()
            status, body = call("POST", "/write",
                                {"path": "notes/a.txt", "content_base64": payload})
            assert status == 200, body
            assert (root / "notes" / "a.txt").read_text(encoding="utf-8") == "新内容"

            # Overwrite creates a backup and honors expected_sha256.
            status, body = call("POST", "/write", {
                "path": "notes/a.txt",
                "content_base64": base64.b64encode("第二版".encode()).decode(),
                "expected_sha256": hashlib.sha256("新内容".encode()).hexdigest(),
            })
            assert status == 200 and body["backup"], body
            assert (root / body["backup"]).read_text(encoding="utf-8") == "新内容"

            status, _ = call("POST", "/write", {
                "path": "notes/a.txt",
                "content_base64": payload,
                "expected_sha256": "0" * 64,
            })
            assert status == 409, f"stale write not rejected: {status}"

            status, _ = call("POST", "/mkdir", {"path": "newdir"})
            assert status == 200 and (root / "newdir").is_dir()

            print("ALL TESTS PASSED")
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    main()
