@echo off
cd /d "%~dp0"
set RATTEL_PORT=8765
curl.exe --silent --fail --max-time 2 http://127.0.0.1:%RATTEL_PORT%/api/health >nul 2>nul
if not errorlevel 1 (
  echo rattel_be is already running on http://127.0.0.1:%RATTEL_PORT%
  exit /b
)
python -c "import sys" >nul 2>nul
if not errorlevel 1 (
  python -m rattel_verify serve --port %RATTEL_PORT%
  exit /b %ERRORLEVEL%
)
py -c "import sys" >nul 2>nul
if not errorlevel 1 (
  py -m rattel_verify serve --port %RATTEL_PORT%
  exit /b %ERRORLEVEL%
)
python3 -m rattel_verify serve --port %RATTEL_PORT%
