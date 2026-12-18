# Oatmeal server installer for Windows. Usage: install.ps1 [-DryRun] [-Uninstall]
param([switch]$DryRun, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Src = Split-Path -Parent $PSScriptRoot
$Root = Join-Path $env:LOCALAPPDATA 'Oatmeal'
$Venv = Join-Path $Root 'venv'
$Data = if ($env:OATMEAL_HOME) { $env:OATMEAL_HOME } else { Join-Path $env:USERPROFILE 'Oatmeal' }
$Port = if ($env:OATMEAL_PORT) { $env:OATMEAL_PORT } else { '8765' }
$OllamaUrl = if ($env:OATMEAL_OLLAMA_URL) { $env:OATMEAL_OLLAMA_URL } else { 'http://127.0.0.1:11434' }
$TaskName = 'Oatmeal Server'

function Say($msg) { Write-Host "==> $msg" }
function Run([scriptblock]$cmd) {
    if ($DryRun) { Write-Host "  would run: $($cmd.ToString().Trim())" } else { & $cmd }
}
function Have($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

if ($Uninstall) {
    Say "Removing scheduled task and venv (recordings in $Data are kept)"
    Run { Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue }
    Run { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue }
    Run { Remove-Item -Recurse -Force $Venv -ErrorAction SilentlyContinue }
    exit 0
}

# --- hardware ---
$Extra = 'cpu'
if (Have 'nvidia-smi') {
    & nvidia-smi -L *> $null
    if ($LASTEXITCODE -eq 0) { $Extra = 'cuda' }
}
$RamGb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
Say "Hardware: $env:PROCESSOR_ARCHITECTURE, $RamGb GB RAM -> backend extra [$Extra]"

# --- uv ---
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
if (Have 'uv') { Say "uv: $((Get-Command uv).Source)" }
else {
    Say 'Installing uv'
    Run { powershell -ExecutionPolicy ByPass -NoProfile -c 'irm https://astral.sh/uv/install.ps1 | iex' }
}

# --- venv + package ---
$Py = Join-Path $Venv 'Scripts\python.exe'
$Exe = Join-Path $Venv 'Scripts\oatmeal-server.exe'
if (Test-Path $Py) { Say "venv exists: $Venv" }
else { Say "Creating venv $Venv"; Run { uv venv --python 3.12 $Venv } }
Say "Installing oatmeal-server[$Extra]"
Run { uv pip install --python $Py --reinstall-package oatmeal-server "$Src[$Extra]" }

# --- Ollama ---
if ((Have 'ollama') -or (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")) { Say 'Ollama: installed' }
else {
    Say 'Installing Ollama (winget)'
    Run { winget install -e --id Ollama.Ollama --silent --accept-source-agreements --accept-package-agreements }
    $env:Path = "$env:LOCALAPPDATA\Programs\Ollama;$env:Path"
}
if (-not $DryRun) {
    foreach ($i in 1..30) {
        try { Invoke-RestMethod "$OllamaUrl/api/tags" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 }
    }
}

# --- detection ---
if (Test-Path $Exe) { $DetectJson = & $Exe detect }
else {
    $env:PYTHONPATH = $Src
    $DetectJson = uv run --no-project --python 3.12 python -m oatmeal_server detect
    Remove-Item Env:PYTHONPATH
}
$Detect = ($DetectJson -join "`n") | ConvertFrom-Json
Say "Detected: backend=$($Detect.backend) whisper=$($Detect.whisper_model) llm=$($Detect.llm) (pulled: $($Detect.llm_pulled))"

if (-not $Detect.llm_pulled) {
    Say "Pulling $($Detect.llm)"
    Run { ollama pull $Detect.llm }
}

Say 'Whisper model'
Run { & $Exe prefetch }

# --- config (keeps an existing token) ---
$Cfg = Join-Path $Data 'config.toml'
$Token = $null
if (Test-Path $Cfg) {
    $m = Select-String -Path $Cfg -Pattern '^token\s*=\s*"(.*)"' | Select-Object -First 1
    if ($m) { $Token = $m.Matches[0].Groups[1].Value }
}
$Lines = @(
    '# Written by install.ps1; OATMEAL_* env vars override.',
    "backend = `"$($Detect.backend)`"",
    "llm = `"$($Detect.llm)`"",
    "port = $Port",
    "ollama_url = `"$OllamaUrl`""
)
if ($Token) { $Lines += "token = `"$Token`"" }
if ($env:OATMEAL_WHISPERCPP_MODEL) { $Lines += "whispercpp_model = `"$($env:OATMEAL_WHISPERCPP_MODEL -replace '\\','/')`"" }
if ($DryRun) { Write-Host "  would write ${Cfg}:"; $Lines | ForEach-Object { Write-Host "    | $_" } }
else {
    New-Item -ItemType Directory -Force -Path $Data | Out-Null
    [IO.File]::WriteAllLines($Cfg, $Lines)  # UTF-8 without BOM (tomllib rejects a BOM)
}

# --- Scheduled Task at logon, hidden (pythonw has no console) ---
$Pyw = Join-Path $Venv 'Scripts\pythonw.exe'
Say "Registering scheduled task '$TaskName'"
Run {
    $action = New-ScheduledTaskAction -Execute $Pyw -Argument '-m oatmeal_server serve' -WorkingDirectory $Data
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal -Force | Out-Null
    [Environment]::SetEnvironmentVariable('OATMEAL_HOME', $Data, 'User')
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $TaskName
}

# --- Tailscale URL ---
$Ts = Get-Command tailscale -ErrorAction SilentlyContinue
if (-not $Ts -and (Test-Path "$env:ProgramFiles\Tailscale\tailscale.exe")) { $Ts = "$env:ProgramFiles\Tailscale\tailscale.exe" }
if ($Ts) {
    Say 'Server URL for the apps:'
    try { $name = ((& $Ts status --json | ConvertFrom-Json).Self.DNSName).TrimEnd('.'); if ($name) { Write-Host "  http://${name}:$Port" } } catch {}
    try { $ip = (& $Ts ip -4 | Select-Object -First 1); if ($ip) { Write-Host "  http://${ip}:$Port" } } catch {}
}
else { Say "Tailscale not found. Server URL: http://$($env:COMPUTERNAME):$Port" }
Say "Notes: $Data   Log: $Data\server.log"
