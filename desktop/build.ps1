param([string]$Python = '', [string]$Output = 'release-desktop')
$ErrorActionPreference = 'Stop'
if (-not $Python) {
    $Python = Join-Path $env:LOCALAPPDATA 'Jaika/venvs/rv02-rc/Scripts/python.exe'
}
if (!(Test-Path -LiteralPath $Python)) { throw 'Run desktop/setup-rc.ps1 first.' }
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $build = Join-Path ([IO.Path]::GetTempPath()) 'jaika-pyinstaller'
    & $Python -c "import sys, importlib.metadata as m; assert sys.prefix!=sys.base_prefix and sys.version_info[:2]==(3,13); assert all(m.version(k)==v for k,v in (l.strip().split('==') for l in open(sys.argv[1]) if l.strip()))" "$PSScriptRoot/requirements-rc.lock"
    if ($LASTEXITCODE) { throw "Use the pinned Jaika RC environment." }
    & $Python -c "import z3, hypothesis, psutil; print(z3.get_version_string(), psutil.__version__, psutil.Process().memory_info().rss)"
    if ($LASTEXITCODE) { throw "Install rattel_be[smt] in the build environment." }
    & $Python -m PyInstaller --collect-all z3 --collect-all psutil --collect-all hypothesis --noconfirm --windowed --onedir --name Jaika --icon "$PWD/desktop/jaika.ico" --distpath $Output --workpath $build --specpath $build --paths tools --paths haness_be --paths rattel_be --add-data "$PWD/skills/jaika-rattel/references:skills/jaika-rattel/references" --add-data "$PWD/desktop/jaika.ico:desktop" --add-data "$PWD/desktop/jaika.png:desktop" desktop/jaika.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
    & $Python -c "import shutil, sys; from pathlib import Path; p=Path(sys.argv[1]); shutil.make_archive(str(p/'Jaika-Windows-x64'),'zip',p,'Jaika')" $Output
    if ($LASTEXITCODE -ne 0) { throw 'ZIP failed.' }
} finally { Pop-Location }
