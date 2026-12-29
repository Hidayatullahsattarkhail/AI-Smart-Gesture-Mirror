@echo off
echo Installing Smart Mirror Dependencies...
echo.
py -3.11 -m pip install --upgrade pip
py -3.11 -m pip install -r requirements.txt
echo.
if not exist config.json (
    copy config.example.json config.json
    echo Created config.json from config.example.json - add your API keys to it.
)
echo.
echo Installation complete! Run run.bat to start the mirror.
pause
