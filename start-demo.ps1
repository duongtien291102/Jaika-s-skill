param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
$demoArgs = @('-X', 'utf8', (Join-Path $PSScriptRoot 'tools/start_demo.py'))
if ($CheckOnly) { $demoArgs += '--check-only' }
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 @demoArgs
} else {
    & python @demoArgs
}
exit $LASTEXITCODE
