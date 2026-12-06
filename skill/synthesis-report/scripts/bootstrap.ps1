param([switch]$Replay, [switch]$AmideReview)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$cache = if ($env:REPORT_TOOLS_DIR) { $env:REPORT_TOOLS_DIR } else { Join-Path $env:LOCALAPPDATA 'hsd1-report-tools' }
$null = New-Item -ItemType Directory -Force -Path $cache
$uvDir = Join-Path $cache 'uv-0.13.12'
$uv = Join-Path $uvDir 'uv.exe'
function Install-ReportBootstrap {
    if (Test-Path -LiteralPath $uv) { return }
    Write-Host 'Preparing the report environment (first run)...'
    $tmp = Join-Path $cache ([Guid]::NewGuid().ToString())
    $null = New-Item -ItemType Directory -Path $tmp
    $archive = Join-Path $tmp 'uv.zip'
    $url = 'https://files.pythonhosted.org/packages/d0/f8/2782c12c27d15b14952c2a203d08b2bb82d95b61ff59b7a3d24f1735afd5/uv-0.13.12-py3-none-win_amd64.whl'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        & $curl.Source -fsSL --retry 2 --connect-timeout 15 --max-time 180 -o $archive $url
        if ($LASTEXITCODE) { throw 'Could not download the pinned report bootstrap.' }
    } else {
        (New-Object Net.WebClient).DownloadFile($url, $archive)
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne '6122dd1196dc2fcd236c4d13a327eeae995ec62bf3b85428c8aef7c72ccf0808') {
        throw 'The uv download checksum did not match.'
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $tmp
    $binary = Get-ChildItem -Path $tmp -Recurse -File -Filter uv.exe | Select-Object -First 1
    if (-not $binary) { throw 'Missing uv executable in the package.' }
    $null = New-Item -ItemType Directory -Force -Path $uvDir
    Copy-Item -LiteralPath $binary.FullName -Destination $uv
}
$env:UV_CACHE_DIR = Join-Path $cache 'uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $cache 'python'
$env:UV_MANAGED_PYTHON = '1'
$env:UV_NO_PROGRESS = '1'
$env:PYTHONUTF8 = '1'
$env:REPORT_TOOLS_DIR = $cache
$runner = Join-Path $PSScriptRoot 'fresh_report.py'
$deps = Join-Path $PSScriptRoot 'report-requirements.txt'
[string[]]$argsForRunner = @()
if ($Replay) { $argsForRunner = @('--replay') }
if ($AmideReview) { $runner = Join-Path $root 'methods/amide_review_snapshot.py' }
Set-Location -LiteralPath $root
Write-Host 'Checking pinned Python and report packages...'
$dependencyId = (Get-FileHash -LiteralPath $deps -Algorithm SHA256).Hash.Substring(0,12)
$venv = Join-Path $cache "report-3.11.18-$dependencyId"
$python = Join-Path $venv 'Scripts/python.exe'
# A dedicated venv avoids UTF-8 absolute paths in overlay .pth files on Korean Windows.
$lockPath = Join-Path $cache 'prepare-environment.lock'
$deadline = (Get-Date).AddMinutes(10)
while ($true) {
    try {
        $lock = [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        break
    } catch [IO.IOException] {
        if ((Get-Date) -ge $deadline) { throw }
        Start-Sleep -Seconds 1
    }
}
try {
    Install-ReportBootstrap
    if (-not (Test-Path -LiteralPath $python)) {
        & $uv venv --no-config --python 3.11.18 $venv
        if ($LASTEXITCODE) { throw 'Could not prepare the pinned Python environment.' }
    }
    & $uv pip sync --no-config --require-hashes --python $python $deps
    if ($LASTEXITCODE) { throw 'Could not install the pinned report packages.' }
} finally {
    $lock.Dispose()
}
& $python $runner @argsForRunner
exit $LASTEXITCODE
