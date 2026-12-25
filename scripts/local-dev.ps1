param([ValidateSet('start','check','restore')] [string]$Mode = 'start')
$ErrorActionPreference = 'Stop'
if ($Mode -eq 'restore') {
    docker start bisheng-backend bisheng-frontend
} else {
    & "$PSScriptRoot/../src/backend/.venv/Scripts/python.exe" "$PSScriptRoot/local_dev.py" $Mode
}
exit $LASTEXITCODE
