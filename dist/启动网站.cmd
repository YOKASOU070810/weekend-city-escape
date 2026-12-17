@echo off
setlocal
cd /d "%~dp0"
python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if errorlevel 1 (
  py -3 serve.py %*
) else (
  python serve.py %*
)
if errorlevel 1 pause
