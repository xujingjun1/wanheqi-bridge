# Start Wanheqi Bridge in the foreground. Close the window / Ctrl+C to stop.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$server = Join-Path $here "server.py"

$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) {
    & $py.Source -3 $server
} else {
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) { throw "Python not found. Run install.ps1 first." }
    & $python.Source $server
}
