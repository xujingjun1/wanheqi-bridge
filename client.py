#!/usr/bin/env python3
"""Local test client for Wanheqi Bridge.

Usage:
  BRIDGE_URL=http://127.0.0.1:18791 BRIDGE_TOKEN=... python3 client.py health
  ... list [path]
  ... read <path>
  ... write <path> <local-file>
  ... mkdir <path>

For real use, Muse calls the bridge through a custom connector whose
credential lives in the secure vault - the token is never stored in a file.
"""

import base64
import json
import os
import sys
import urllib.request


def call(method: str, path: str, body: dict | None = None) -> dict:
    url = os.environ["BRIDGE_URL"].rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Bearer " + os.environ["BRIDGE_TOKEN"])
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "health"
    if cmd == "health":
        print(json.dumps(call("GET", "/health"), ensure_ascii=False, indent=2))
    elif cmd == "list":
        rel = sys.argv[2] if len(sys.argv) > 2 else ""
        print(json.dumps(call("GET", f"/list?path={rel}"), ensure_ascii=False, indent=2))
    elif cmd == "read":
        result = call("GET", f"/read?path={sys.argv[2]}")
        sys.stdout.buffer.write(base64.b64decode(result["content_base64"]))
    elif cmd == "write":
        data = open(sys.argv[3], "rb").read()
        print(json.dumps(call("POST", "/write", {
            "path": sys.argv[2],
            "content_base64": base64.b64encode(data).decode(),
        }), ensure_ascii=False, indent=2))
    elif cmd == "mkdir":
        print(json.dumps(call("POST", "/mkdir", {"path": sys.argv[2]}),
                         ensure_ascii=False, indent=2))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
