param([string]$Destination = "$env:LOCALAPPDATA/Jaika/venvs/rv02-rc")
$ErrorActionPreference='Stop'
if (Test-Path $Destination) { throw "Use a new folder for this isolated environment." }
py -3.13 -m venv $Destination
if ($LASTEXITCODE) { throw 'Python 3.13 required.' }
$py=Join-Path $Destination 'Scripts/python.exe'
& $py -m pip install --only-binary=:all: -r "$PSScriptRoot/requirements-rc.lock"
if ($LASTEXITCODE) { throw 'Dependency install failed.' }
& $py -m pip check
if ($LASTEXITCODE) { throw 'Dependency conflict.' }
$root=Split-Path $PSScriptRoot -Parent
$site=& $py -c 'import site;print(site.getsitepackages()[-1])'
@("$root/rattel_be","$root/haness_be","$root/tools","$root/desktop") | Set-Content "$site/jaika-rc.pth" -Encoding ascii
& $py -c 'import z3,psutil,hypothesis,rattel_verify; print(z3.get_version_string(),psutil.__version__,hypothesis.__version__,psutil.Process().memory_info().rss)'
if ($LASTEXITCODE) { throw 'RC dependency check failed.' }
