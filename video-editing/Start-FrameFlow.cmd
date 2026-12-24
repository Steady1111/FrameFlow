@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || python -m venv .venv || goto missing
)
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,10)" || goto missing
".venv\Scripts\python.exe" -c "import PIL,numpy; assert tuple(map(int,PIL.__version__.split('.')[:2])) >= (10,1)" 2>nul || ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto missing
rem FFmpeg is detected at runtime or configured in the web UI (no hard PATH block).
".venv\Scripts\python.exe" -m ridecut.studio
pause
exit /b
:missing
echo Check Python 3.10+ and pip. FFmpeg can be configured in the web UI.
pause
exit /b 1
