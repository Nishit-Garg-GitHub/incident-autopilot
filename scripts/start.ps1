param(
    [string]$Python,
    [switch]$Install,
    [switch]$Operational,
    [int]$Port = 8010
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (!(Test-Path '.env')) { Copy-Item '.env.example' '.env' }

$candidates = if ($Python) { @($Python) } else { @('.\.venv\Scripts\python.exe', '.\.venv-1\Scripts\python.exe') }
$interpreter = $null
foreach ($candidate in $candidates) {
    if (!(Test-Path -LiteralPath $candidate)) { continue }
    & $candidate -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $interpreter = $candidate
        break
    }
}
if (!$interpreter) { throw 'No usable Python 3.12 virtual environment. Pass -Python with the interpreter path.' }

if ($Install) {
    $env:TEMP = Join-Path (Get-Location) 'data'
    $env:TMP = $env:TEMP
    New-Item -ItemType Directory -Force $env:TEMP | Out-Null
    & $interpreter -m pip install --no-cache-dir -r backend/requirements.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $interpreter -c "import fastapi, uvicorn, sklearn, dotenv"
if ($LASTEXITCODE -ne 0) { throw 'Backend dependencies are missing. Run this script with -Install.' }

$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:IA_DEMO_MODE = if ($Operational) { '0' } else { '1' }
& $interpreter -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port $Port
exit $LASTEXITCODE
