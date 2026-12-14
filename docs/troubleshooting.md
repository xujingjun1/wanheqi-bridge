# Troubleshooting

## Tailscale Windows client stuck on "Switching..." / "Service problem"

Symptoms: the app never finishes logging in, account controls are
greyed out, `tailscale status` hangs, and `tailscale up` eventually
fails with `503 Service Unavailable: no backend`. The web admin
console works but the Machines list stays empty because the client
never registers.

First check the network is actually fine:

```powershell
nslookup controlplane.tailscale.com
curl.exe -I --max-time 10 https://controlplane.tailscale.com
```

If DNS returns a real address (not a `198.18.x.x` fake-IP from a
proxy tool) and curl returns `302`, the network path works and the
local client state is wedged. If you use a proxy such as Clash,
enabling its TUN / virtual-NIC mode lets the Tailscale service use
the proxy too; system-proxy mode alone does not cover services.

Reset the local state by renaming, not deleting, both state folders.
Run in an **admin** cmd:

```bat
taskkill /IM tailscale-ipn.exe /F
net stop Tailscale
ren "C:\ProgramData\Tailscale" Tailscale.bak
ren "%LocalAppData%\Tailscale" Tailscale.bak
net start Tailscale
```

Then relaunch the app from a normal terminal and log in again:

```bat
start "" "C:\Program Files\Tailscale\tailscale-ipn.exe"
"C:\Program Files\Tailscale\tailscale.exe" up
```

`up` prints an authorization link; open it in your browser and
approve. The device registers fresh. The `.bak` folders can be
deleted later once everything works.

Note: the in-app "Remove all accounts" reset may not clear this
state. The folder rename is what fixes it.

## `tailscale serve` says "Serve is not enabled on your tailnet"

Open the link it prints, enable **HTTPS certificates**, leave
**Funnel** unchecked, then rerun `tailscale serve --bg 18791`.

## Muse gets HTTP 502 from the Serve address

The Serve proxy is up but the bridge program is not running. Start
`start-bridge.ps1` on the PC and keep its window open.

## Muse gets HTTP 401

The token does not match. Rerunning `install.ps1` rotates the token;
paste the new one into a fresh secure card from Muse. Never paste
the token into chat, and if it ever appears in a screenshot, rotate
it before continuing.

## Muse gets HTTP 403 on write

The bridge is in read-only mode. Rerun `install.ps1`, choose your
folder and answer `Y` to writes, restart the bridge, and update the
token via secure card.
