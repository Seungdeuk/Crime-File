$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path "$PSScriptRoot\..\..").Path
$python = Join-Path $repo 'backend\.venv\Scripts\python.exe'
$cloud = Join-Path $env:LOCALAPPDATA 'CrimeFile\Cloud'
$wheels = Join-Path $cloud ('wheels-' + (New-Guid))
Push-Location "$repo\frontend"
try {
    npm.cmd run build
    if ($LASTEXITCODE) { throw 'Build failed' }
} finally { Pop-Location }
& $python -I -B -m pip download --disable-pip-version-check --index-url https://pypi.org/simple --only-binary=:all: --platform manylinux_2_28_aarch64 --platform manylinux_2_17_aarch64 --platform manylinux2014_aarch64 --python-version 3.12 --implementation cp --abi cp312 --dest $wheels -c "$repo\deploy\requirements.lock" fastapi pydantic uvicorn websockets
if ($LASTEXITCODE) { throw 'Wheel download failed' }
& $python -I -B "$PSScriptRoot\package.py" $wheels "$cloud\releases"
if ($LASTEXITCODE) { throw 'Packaging failed' }
