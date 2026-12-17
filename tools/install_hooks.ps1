# git hooks 경로를 tools/hooks 로 설정한다 (idempotent).
$ErrorActionPreference = "Stop"
$root = (& git rev-parse --show-toplevel 2>$null)
if (-not $root) { Write-Error "git 저장소 안에서 실행하세요."; exit 1 }
Set-Location $root
$current = (& git config --local --get core.hooksPath 2>$null)
if ($current -eq "tools/hooks") {
    Write-Host "이미 설정됨: core.hooksPath = tools/hooks (변경 없음)"
} else {
    & git config core.hooksPath tools/hooks
    if ($LASTEXITCODE -ne 0) { exit 1 }
    if (-not $current) { $current = "없음" }
    Write-Host "설정함: core.hooksPath = tools/hooks (이전 값: $current)"
}
Write-Host "완료. 이제 커밋 때마다 tools/check_repo_hygiene.py 가 실행됩니다."
