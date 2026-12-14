# Wanheqi Bridge installer (Windows, PowerShell)
# - Downloads nothing. Installs nothing system-wide.
# - Writes one config file to %USERPROFILE%\.wanheqi-bridge\config.json
# - The token is shown ONCE below. Only its SHA-256 hash is saved.
#   Paste the token into the secure card Muse sends you. Never into chat.

$ErrorActionPreference = "Stop"

function Find-Python {
    foreach ($cmd in @("py", "python", "python3")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found) {
            if ($cmd -eq "py") { return @($found.Source, "-3") }
            return @($found.Source)
        }
    }
    return $null
}

$python = Find-Python
if (-not $python) {
    Write-Host "Python 3.10+ was not found on this PC." -ForegroundColor Yellow
    Write-Host "Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again."
    exit 1
}

$defaultRoot = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "WanheqiBridge"
$rootInput = Read-Host "Folder Muse may access (Enter for $defaultRoot)"
$root = if ([string]::IsNullOrWhiteSpace($rootInput)) { $defaultRoot } else { $rootInput.Trim('"') }
if (-not (Test-Path -LiteralPath $root)) {
    New-Item -ItemType Directory -Path $root -Force | Out-Null
    Write-Host "Created folder: $root"
}
$root = (Resolve-Path -LiteralPath $root).Path

$writeInput = Read-Host "Allow Muse to WRITE files in that folder? First time, choose N [y/N]"
$readOnly = -not ($writeInput -match '^[Yy]')

# Generate a 256-bit token; save only its hash.
$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$sha = [System.Security.Cryptography.SHA256]::Create()
$hashBytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($token))
$tokenHash = -join ($hashBytes | ForEach-Object { $_.ToString("x2") })

$dataDir = Join-Path $env:USERPROFILE ".wanheqi-bridge"
New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
$config = [ordered]@{
    root         = $root
    root_label   = Split-Path $root -Leaf
    port         = 18791
    read_only    = $readOnly
    backup       = $true
    token_sha256 = $tokenHash
    audit_log    = (Join-Path $dataDir "audit.log")
}
$configPath = Join-Path $dataDir "config.json"
$config | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding UTF8

Write-Host ""
Write-Host "Done. Authorized folder: $root"
Write-Host ("Mode: " + $(if ($readOnly) { "READ-ONLY" } else { "READ-WRITE" }))
Write-Host ""
Write-Host "Your one-time token (shown only now, save it somewhere safe):" -ForegroundColor Cyan
Write-Host $token
Write-Host ""
Write-Host "Next: run .\start-bridge.ps1 in this folder, keep that window open,"
Write-Host "then tell Muse the tunnel address. Paste the token ONLY into"
Write-Host "the secure card Muse sends - never into the chat."
