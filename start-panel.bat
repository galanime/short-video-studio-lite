@echo off
setlocal
cd /d "%~dp0"
start "" http://127.0.0.1:8788/
py -m uvicorn short_video_studio.main:app --host 127.0.0.1 --port 8788
