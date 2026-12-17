<#
.SYNOPSIS
  Windows 에서 CRIME FILE(백엔드 + Caddy HTTPS)을 실행한다. Ctrl+C 로 함께 종료한다.
.DESCRIPTION
  시스템 설정(방화벽·인증서 저장소·서비스·작업 스케줄러)은 바꾸지 않는다.
  데이터(DB·비밀키·로그·Caddy 내부 CA)는 -DataDir 아래에만 만든다.
  기본은 이 PC 에서만 접속(127.0.0.1). 같은 Wi-Fi 의 휴대폰은 -Bind 0.0.0.0 -LanHost <이 PC 의 IPv4>.
  -Domain 을 주면 -Bind·-LanHost·-HttpsPort 는 무시되고 Caddy 가 모든 인터페이스의 80·443 에서 듣는다.
  -DataDir 가 %LOCALAPPDATA% 밖이면 비밀키 파일의 권한을 현재 사용자로 제한한다 (DB·로그·내부 CA 키는 폴더 권한을 따른다).
.EXAMPLE
  .\Start-CrimeFile.ps1 -CaddyPath C:\tools\caddy.exe
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$CaddyPath,
    [string]$LanHost = 'localhost',
    [string]$Bind = '127.0.0.1',
    [int]$HttpsPort = 8443,
    [int]$BackendPort = 8000,
    [string]$Domain = '',
    [string]$DataDir = (Join-Path $env:LOCALAPPDATA 'CrimeFile'),
    [string]$WebRoot = '',
    [string]$PythonPath = '',
    [string]$ScenarioDir = '',
    [ValidateSet('DEBUG', 'INFO', 'WARNING', 'ERROR')][string]$LogLevel = 'INFO'
)
$ErrorActionPreference = 'Stop'
if ((Test-Path Env:DATABASE_URL) -or (Test-Path Env:DIRECT_DATABASE_URL)) {
    throw 'SQLite launcher: clear DATABASE_URL and DIRECT_DATABASE_URL first.'
}

$deploy = Split-Path -Parent $PSScriptRoot
$repo = Split-Path -Parent $deploy
if (-not $WebRoot) { $WebRoot = Join-Path $repo 'frontend\dist' }
if (-not $PythonPath) { $PythonPath = Join-Path $repo 'backend\.venv\Scripts\python.exe' }

foreach ($p in @($CaddyPath, $PythonPath, (Join-Path $WebRoot 'index.html'))) {
    if (-not (Test-Path -LiteralPath $p)) { throw "파일이 없습니다: $p  (프런트는 frontend 폴더에서 npm.cmd run build)" }
}
foreach ($port in @($BackendPort, $HttpsPort)) {
    $listen = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($listen) {
        $owners = foreach ($id in ($listen.OwningProcess | Sort-Object -Unique)) { "PID $id ($((Get-Process -Id $id -ErrorAction SilentlyContinue).ProcessName))" }
        throw "포트 $port 를 이미 사용 중입니다: $($owners -join ', '). 창을 닫아 남은 이전 실행(python·caddy)이면 확인한 뒤: taskkill /PID <PID> /T /F"
    }
}

# 상대 경로는 지금 위치 기준 절대 경로로 (백엔드는 backend 폴더에서 실행된다)
$DataDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($DataDir)
$logDir = Join-Path $DataDir 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$secretFile = Join-Path $DataDir 'server_secret.txt'
$newSecret = -not (Test-Path -LiteralPath $secretFile)
if ($newSecret) { [System.IO.File]::WriteAllText($secretFile, '') }
# 사용자 프로필 밖의 폴더는 다른 계정이 읽을 수 있으므로, 내용을 쓰기 전에 파일 권한을 현재 사용자만으로 좁힌다
$localRoot = [System.IO.Path]::GetFullPath($env:LOCALAPPDATA).TrimEnd('\') + '\'
if (-not [System.IO.Path]::GetFullPath($secretFile).StartsWith($localRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls.exe $secretFile /inheritance:r /grant:r "*${sid}:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Warning "비밀키 파일 권한을 제한하지 못했습니다. 다른 사용자가 읽을 수 있는지 확인하세요: $secretFile" }
}
if ($newSecret) {
    $bytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [System.IO.File]::WriteAllText($secretFile, [Convert]::ToBase64String($bytes))
}

if ($Domain) {
    Write-Warning "-Domain 모드: -Bind 는 무시되고 Caddy 가 모든 인터페이스의 80·443 에서 듣습니다."
    $publicUrl = "https://$Domain"
    $caddyfile = Join-Path $deploy 'Caddyfile'
} else {
    $publicUrl = "https://${LanHost}:$HttpsPort"
    $caddyfile = Join-Path $deploy 'Caddyfile.lan'
}

# 앱·uvicorn 로그: 5MB x 5개 순환 파일
$logJson = Join-Path $DataDir 'logging.json'
$config = @{
    version = 1
    disable_existing_loggers = $false
    formatters = @{ plain = @{ format = '%(asctime)s %(levelname)s %(name)s %(message)s' } }
    handlers = @{ file = @{ class = 'logging.handlers.RotatingFileHandler'; filename = (Join-Path $logDir 'app.log'); maxBytes = 5242880; backupCount = 5; encoding = 'utf-8'; formatter = 'plain' } }
    root = @{ level = 'WARNING'; handlers = @('file') }
    loggers = @{
        uvicorn = @{ level = 'WARNING'; handlers = @('file'); propagate = $false }
    }
}
[System.IO.File]::WriteAllText($logJson, ($config | ConvertTo-Json -Depth 5))

$vars = @{
    SERVER_SECRET   = [System.IO.File]::ReadAllText($secretFile).Trim()
    PUBLIC_BASE_URL = $publicUrl
    DB_PATH         = (Join-Path $DataDir 'crimefile.db')
    TRUSTED_PROXY   = '1'
    LOG_LEVEL       = $LogLevel
    WEB_CONCURRENCY = $null   # uvicorn 이 워커 수로 읽는다. 단일 프로세스만 지원
    CF_DOMAIN       = $Domain
    CF_ADMIN        = 'off'   # 이 스크립트는 reload 를 쓰지 않으므로 Caddy 관리 API 를 끈다
    CF_LAN_HOST     = $LanHost
    CF_BIND         = $Bind
    CF_HTTPS_PORT   = "$HttpsPort"
    CF_BACKEND      = "127.0.0.1:$BackendPort"
    CF_WEB_ROOT     = $WebRoot.Replace('\', '/')
    CF_LOG_DIR      = $logDir.Replace('\', '/')
    XDG_DATA_HOME   = (Join-Path $DataDir 'caddy-data')
    XDG_CONFIG_HOME = (Join-Path $DataDir 'caddy-config')
}
if ($ScenarioDir) { $vars['SCENARIO_DIR'] = $ScenarioDir }

$saved = @{}
$procs = @()
try {
    foreach ($k in $vars.Keys) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
        [Environment]::SetEnvironmentVariable($k, $vars[$k], 'Process')
    }
    foreach ($n in @('backend.err', 'caddy.err')) {
        $f = Join-Path $logDir "$n.log"
        if (Test-Path -LiteralPath $f) { Move-Item -LiteralPath $f -Destination "$f.1" -Force }
    }
    # 단일 프로세스만 지원한다
    $uv = "-m uvicorn app.main:create_app --factory --host 127.0.0.1 --port $BackendPort --workers 1 --ws-max-size 4096 --no-proxy-headers --no-access-log --log-config `"$logJson`""
    $backend = Start-Process -FilePath $PythonPath -ArgumentList $uv -WorkingDirectory (Join-Path $repo 'backend') -NoNewWindow -PassThru -RedirectStandardError (Join-Path $logDir 'backend.err.log')
    $procs += $backend
    # 백엔드만 비밀키가 필요하다. 이후에 띄우는 Caddy 가 상속하지 않게 지운다 (원래 값은 finally 에서 되돌린다)
    [Environment]::SetEnvironmentVariable('SERVER_SECRET', $null, 'Process')
    $ok = $false
    for ($i = 0; $i -lt 100 -and -not $ok; $i++) {
        if ($backend.HasExited) { break }
        try { $ok = (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$BackendPort/api/health" -TimeoutSec 15).StatusCode -eq 200 } catch { Start-Sleep -Milliseconds 200 }
    }
    if (-not $ok) { throw "백엔드가 시작되지 않았습니다. 로그: $logDir" }
    $caddy = Start-Process -FilePath $CaddyPath -ArgumentList "run --config `"$caddyfile`" --adapter caddyfile" -NoNewWindow -PassThru -RedirectStandardError (Join-Path $logDir 'caddy.err.log')
    $procs += $caddy
    Start-Sleep -Seconds 2
    if ($caddy.HasExited) { throw "Caddy 가 시작되지 않았습니다. 로그: $(Join-Path $logDir 'caddy.err.log')" }

    Write-Host "실행 중: $publicUrl"
    Write-Host "데이터·로그: $DataDir"
    Write-Host "종료: Ctrl+C"
    while (-not $backend.HasExited -and -not $caddy.HasExited) { Start-Sleep -Seconds 1 }
    Write-Warning "프로세스 하나가 종료되어 함께 멈춥니다. 로그: $logDir"
}
finally {
    foreach ($p in $procs) {
        if ($p -and -not $p.HasExited) { & taskkill.exe /PID $p.Id /T /F | Out-Null }
    }
    foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k], 'Process') }
}
