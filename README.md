# Wanheqi Bridge

Let your Muse assistant read and write files in **one folder you choose**
on your Windows PC, over your own Tailscale private network.

让你的 Muse 助手通过你自己的 Tailscale 私人网络，读写你 Windows
电脑上**一个你指定的文件夹**。

Pure Python 3.10+ standard library. Zero third-party dependencies.
No telemetry. A few hundred lines you can read end to end.

纯 Python 3.10+ 标准库，零第三方依赖，无遥测，代码几百行，可逐行审查。

![Wanheqi Bridge architecture: Muse reaches one whitelisted folder on your Windows PC through your Tailscale private network](docs/images/architecture.svg)

## Why

Muse runs on a cloud computer, so it cannot touch files on your PC.
Community bridges exist, but they are new, single-maintainer projects.
This one is deliberately minimal: if a feature could hurt you, it is
not in here.

## Security boundaries

- Binds `127.0.0.1` only. LAN and internet cannot reach it directly;
  you expose it through a tunnel you control (Tailscale Serve).
- Serves exactly **one whitelisted folder**. Absolute paths, `..`
  traversal and symlink escapes are refused.
- **No delete endpoint. No command execution.** On purpose.
- Read-only by default. Writes require opting in at install time.
- Every request needs a bearer token. Only the token's SHA-256 hash
  is stored on disk.
- Overwrites back up the old version into `.wanheqi-backups/` first.
- Every access is written to an audit log (no file contents logged).
- Read limit 5 MB per file, write limit 10 MB. Built for scripts,
  documents and configs, not for moving large videos.

Never authorize a whole drive. One folder, backed up, is the deal.

## Quick start (Windows, about 3 minutes)

Prerequisite: Python 3.10+ from python.org, with "Add python.exe to
PATH" ticked.

1. Download this repo and unzip it anywhere, e.g. `D:\wanheqi-bridge`.
2. In that folder, right-click and open a terminal, then run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

3. Pick the folder Muse may access. First time, accept the default
   test folder `Documents\WanheqiBridge` and choose read-only (`N`).
   The script shows a **one-time token**. Save it somewhere safe.
   Never paste it into chat; it goes into the secure card Muse sends.
4. Start the bridge and keep the window open:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\start-bridge.ps1
   ```

   Closing the window disconnects Muse.

## Connect Muse (Tailscale Serve, recommended)

The bridge only listens locally, so Muse needs a private path in:

1. Install [Tailscale](https://tailscale.com/download/windows) on the
   PC and sign in. This creates your private network (tailnet).
2. Ask Muse to join your tailnet. It will give you an approval
   link; approve the device named `muse`.
3. On the PC, expose the bridge inside your tailnet only:

   ```powershell
   tailscale serve --bg 18791
   ```

   First run prints a link to enable HTTPS certificates for your
   tailnet. Open it, enable **HTTPS certificates**, and leave
   **Funnel** off (Funnel would expose the service to the public
   internet; you do not want that). Then run the command again.
4. Tell Muse the address it prints, like
   `https://your-pc.your-tailnet.ts.net`. Muse sends a secure card;
   paste the bridge token there. Muse then runs a read-only test:
   health check, list the folder, read a test file.
5. Once verified, switch to your real folder and enable writes by
   rerunning `install.ps1` with that folder and `Y`. Rerunning rotates
   the token, so paste the new one into a fresh secure card.

Alternative for a quick trial: a Cloudflare quick tunnel
(`cloudflared tunnel --url http://127.0.0.1:18791`). The address is
public but token-gated, and changes on restart. Prefer Tailscale for
anything long-term.

## API

All endpoints require `Authorization: Bearer <token>`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Version, folder label, read-only state |
| GET | `/list?path=<rel>` | List a folder (relative path, empty = root) |
| GET | `/read?path=<rel>` | Read a file: size, sha256, content_base64 |
| POST | `/write` | `{path, content}` or `{path, content_base64}`, optional `expected_sha256` guard |
| POST | `/mkdir` | `{path}` |

`client.py` is a small local test client using `BRIDGE_URL` and
`BRIDGE_TOKEN` environment variables.

## Change settings / revoke

- Change folder or read-only: edit
  `%USERPROFILE%\.wanheqi-bridge\config.json` (`root`, `read_only`),
  restart the bridge.
- Rotate the token: rerun `install.ps1`. The old token dies instantly.
- Stop entirely: close the bridge window, delete
  `%USERPROFILE%\.wanheqi-bridge`, delete the program folder. Your
  files and backups are untouched.
- Stop the Serve proxy: `tailscale serve --https=443 off`.

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md), including the
Tailscale Windows client getting stuck on "Switching..." and the
`503 Service Unavailable: no backend` state-reset fix.

## Tests

```powershell
python tests/test_bridge.py
```

Covers listing, reading, writing, overwrite backups, stale-write
conflict rejection, path-traversal blocking and read-only rejection.

## License

MIT. See [LICENSE](LICENSE).
