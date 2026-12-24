@echo off
cd /d "%~dp0"
where ffmpeg >nul 2>&1 || goto missing
where ffprobe >nul 2>&1 || goto missing
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || python -m venv .venv || goto missing
)
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,10)" || goto missing
".venv\Scripts\python.exe" -c "import PIL,numpy; assert tuple(map(int,PIL.__version__.split('.')[:2])) >= (10,1)" 2>nul || ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto missing
".venv\Scripts\python.exe" -m ridecut.studio
pause
exit /b
:missing
echo Check Python 3.10+, pip, FFmpeg and ffprobe on PATH.
pause
exit /b 1
