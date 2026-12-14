#!/usr/bin/env python3
"""Wanheqi Bridge: minimal, auditable file access to ONE whitelisted folder.

Security boundaries (by design):
- Binds to 127.0.0.1 only. Reach it through a tunnel you control.
- Every request needs a bearer token; only its SHA-256 hash is stored.
- All paths are relative to the single configured root folder.
  Absolute paths, "..", and symlink escapes are rejected.
- No delete endpoint. No command execution. Ever.
- Read-only unless the config explicitly enables writes.
- Overwrites keep a timestamped backup inside .wanheqi-backups/.
- Every operation is appended to an audit log (no file contents logged).

Python 3.10+ standard library only. No third-party dependencies.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

VERSION = "0.1.1"
MAX_READ_BYTES = 5 * 1024 * 1024
MAX_WRITE_BYTES = 10 * 1024 * 1024
MAX_BODY_BYTES = 16 * 1024 * 1024
MAX_LIST_ENTRIES = 5000
WINDOWS_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Bridge:
    def __init__(self, config: dict):
        self.root = Path(config["root"]).expanduser().resolve()
        if not self.root.is_dir():
            raise SystemExit(f"Root folder does not exist: {self.root}")
        self.root_label = config.get("root_label") or self.root.name
        self.port = int(config.get("port", 18791))
        self.read_only = bool(config.get("read_only", True))
        self.backup = bool(config.get("backup", True))
        self.token_sha256 = str(config["token_sha256"]).lower()
        audit = config.get("audit_log")
        self.audit_log = Path(audit).expanduser() if audit else None

    def audit(self, action: str, path: str, ok: bool, detail: str = "") -> None:
        if not self.audit_log:
            return
        record = {
            "time": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "path": path,
            "ok": ok,
            "detail": detail,
        }
        try:
            self.audit_log.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def resolve(self, rel: str) -> Path:
        """Resolve a client-supplied relative path inside the root, or raise."""
        if rel is None:
            rel = ""
        rel = rel.replace("\\", "/").strip()
        if rel in ("", ".", "/"):
            return self.root
        if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel) or rel.startswith("//"):
            raise PermissionError("absolute paths are not allowed")
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise PermissionError("parent traversal is not allowed")
        for part in parts:
            stem = part.split(".")[0].lower()
            if stem in WINDOWS_RESERVED:
                raise PermissionError(f"reserved name: {part}")
        candidate = self.root.joinpath(*parts)
        # Resolve symlinks in the existing portion and verify containment.
        resolved = candidate.resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise PermissionError("path escapes the authorized folder")
        if candidate.is_symlink():
            raise PermissionError("symlinks are not followed")
        return candidate

    def rel_of(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


BRIDGE: Bridge | None = None


class Handler(BaseHTTPRequestHandler):
    server_version = f"WanheqiBridge/{VERSION}"

    def log_message(self, *args):  # keep console quiet; audit log has details
        pass

    # -- helpers ---------------------------------------------------------
    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return False
        token = header[len("Bearer "):].strip()
        return hmac.compare_digest(sha256_hex(token.encode("utf-8")), BRIDGE.token_sha256)

    def read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    # -- routes ----------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        rel = (query.get("path") or [""])[0]
        try:
            if not self.authorized():
                return self.send_json(401, {"error": "unauthorized"})
            if parsed.path == "/health":
                return self.send_json(200, {
                    "ok": True,
                    "version": VERSION,
                    "root_label": BRIDGE.root_label,
                    "read_only": BRIDGE.read_only,
                })
            if parsed.path == "/list":
                return self.handle_list(rel)
            if parsed.path == "/read":
                return self.handle_read(rel)
            return self.send_json(404, {"error": "not found"})
        except PermissionError as exc:
            BRIDGE.audit(parsed.path, rel, False, str(exc))
            return self.send_json(403, {"error": str(exc)})
        except FileNotFoundError:
            return self.send_json(404, {"error": "not found"})
        except (ValueError, json.JSONDecodeError) as exc:
            return self.send_json(400, {"error": str(exc)})

    def do_POST(self):
        parsed = urlparse(self.path)
        rel = ""
        try:
            if not self.authorized():
                return self.send_json(401, {"error": "unauthorized"})
            body = self.read_body()
            rel = str(body.get("path", ""))
            if parsed.path == "/write":
                return self.handle_write(body, rel)
            if parsed.path == "/mkdir":
                return self.handle_mkdir(rel)
            return self.send_json(404, {"error": "not found"})
        except PermissionError as exc:
            BRIDGE.audit(parsed.path, rel, False, str(exc))
            return self.send_json(403, {"error": str(exc)})
        except FileExistsError as exc:
            return self.send_json(409, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            return self.send_json(400, {"error": str(exc)})

    def handle_list(self, rel: str):
        target = BRIDGE.resolve(rel)
        if not target.is_dir():
            raise FileNotFoundError(rel)
        entries = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if child.name == ".wanheqi-backups":
                continue
            stat = child.stat()
            entries.append({
                "name": child.name,
                "path": BRIDGE.rel_of(child),
                "type": "dir" if child.is_dir() else "file",
                "size": stat.st_size if child.is_file() else None,
                "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            })
            if len(entries) >= MAX_LIST_ENTRIES:
                break
        BRIDGE.audit("list", rel, True, f"{len(entries)} entries")
        self.send_json(200, {"path": rel, "entries": entries,
                             "truncated": len(entries) >= MAX_LIST_ENTRIES})

    def handle_read(self, rel: str):
        target = BRIDGE.resolve(rel)
        if not target.is_file():
            raise FileNotFoundError(rel)
        size = target.stat().st_size
        if size > MAX_READ_BYTES:
            return self.send_json(413, {"error": f"file exceeds {MAX_READ_BYTES} byte read limit"})
        data = target.read_bytes()
        BRIDGE.audit("read", rel, True, f"{size} bytes")
        self.send_json(200, {
            "path": rel,
            "size": size,
            "sha256": sha256_hex(data),
            "content_base64": base64.b64encode(data).decode("ascii"),
        })

    def handle_write(self, body: dict, rel: str):
        if BRIDGE.read_only:
            raise PermissionError("bridge is in read-only mode")
        if not rel:
            raise ValueError("path is required")
        target = BRIDGE.resolve(rel)
        if target.is_dir():
            raise ValueError("path is a directory")
        try:
            data = base64.b64decode(str(body.get("content_base64", "")), validate=True)
        except Exception as exc:
            raise ValueError("content_base64 is not valid base64") from exc
        if len(data) > MAX_WRITE_BYTES:
            return self.send_json(413, {"error": f"content exceeds {MAX_WRITE_BYTES} byte write limit"})

        expected = body.get("expected_sha256")
        if expected == "absent" and target.exists():
            raise FileExistsError("file already exists")
        if expected and expected != "absent":
            current = sha256_hex(target.read_bytes()) if target.is_file() else None
            if current != expected:
                return self.send_json(409, {
                    "error": "file changed since it was read",
                    "current_sha256": current,
                })

        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-verify containment after creating parent directories.
        BRIDGE.resolve(rel)

        backup_path = None
        if BRIDGE.backup and target.is_file():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup_path = BRIDGE.root / ".wanheqi-backups" / f"{rel}.{stamp}.bak"
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_path)

        tmp = target.with_name(f".{target.name}.tmp-{os.getpid()}")
        tmp.write_bytes(data)
        os.replace(tmp, target)
        BRIDGE.audit("write", rel, True, f"{len(data)} bytes")
        self.send_json(200, {
            "ok": True,
            "path": rel,
            "size": len(data),
            "sha256": sha256_hex(data),
            "backup": BRIDGE.rel_of(backup_path) if backup_path else None,
        })

    def handle_mkdir(self, rel: str):
        if BRIDGE.read_only:
            raise PermissionError("bridge is in read-only mode")
        if not rel:
            raise ValueError("path is required")
        target = BRIDGE.resolve(rel)
        target.mkdir(parents=True, exist_ok=True)
        BRIDGE.audit("mkdir", rel, True)
        self.send_json(200, {"ok": True, "path": rel})


def load_config(path: Path) -> dict:
    # utf-8-sig: Windows PowerShell 5.1 writes config.json with a UTF-8 BOM
    # (Set-Content -Encoding UTF8); plain utf-8 would make json.loads fail.
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Wanheqi Bridge file server")
    parser.add_argument("--config", default=str(Path.home() / ".wanheqi-bridge" / "config.json"))
    args = parser.parse_args()

    global BRIDGE
    config_path = Path(args.config).expanduser()
    if not config_path.is_file():
        print(f"Config not found: {config_path}\nRun install.ps1 first.", file=sys.stderr)
        return 2
    BRIDGE = Bridge(load_config(config_path))

    server = ThreadingHTTPServer(("127.0.0.1", BRIDGE.port), Handler)
    mode = "READ-ONLY" if BRIDGE.read_only else "READ-WRITE"
    print(f"Wanheqi Bridge {VERSION} listening on http://127.0.0.1:{BRIDGE.port}")
    print(f"Authorized folder: {BRIDGE.root}  [{mode}]")
    print("Press Ctrl+C to stop. Closing this window disconnects Muse.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
