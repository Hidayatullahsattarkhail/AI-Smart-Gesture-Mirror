@echo off
REM Start the Smart Mirror on Windows. First run installs everything.
setlocal
cd /d "%~dp0\.."

where py >nul 2>&1 && (set PY=py -3) || (set PY=python)

if not exist .venv (
  echo Creating virtual environment...
  %PY% -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat

if not exist .venv\.installed (
  echo Installing Python dependencies (this takes a few minutes the first time)...
  python -m pip install --upgrade pip >nul
  python -m pip install -r requirements.txt || goto :fail
  echo ok> .venv\.installed
)

if not exist mirror\server\static\index.html (
  where npm >nul 2>&1
  if errorlevel 1 (
    echo Node.js not found. Install Node 20+ from https://nodejs.org and run this again to build the UI.
  ) else (
    echo Building web UI...
    pushd web
    if not exist node_modules call npm install || goto :fail
    call npm run build || goto :fail
    popd
  )
)

if not exist config.json (
  copy config.example.json config.json >nul
  echo Created config.json - add your API keys to it.
)

python -m mirror %*
goto :eof

:fail
echo.
echo Something went wrong. See the messages above.
pause
exit /b 1
