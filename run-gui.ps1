# Launch the MetaClean desktop interface (Windows PowerShell).
$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$gui = Join-Path $projectRoot "gui_main.py"

if (-not (Test-Path $python)) {
    Write-Error "MetaClean is not installed. Run .\install.ps1 first."
    exit 1
}

Push-Location $projectRoot
try {
    & $python -c "import PySide6" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Error "The desktop GUI dependency is missing. Run: .\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt"
        exit 1
    }
    & $python $gui @args
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}

exit $code
