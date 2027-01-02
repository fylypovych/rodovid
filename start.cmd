@echo off
cd /d "%~dp0"
start "" http://127.0.0.1:8765
if exist trees.local.json (
  py -3 app.py --trees trees.local.json
) else (
  py -3 app.py --data data
)
pause
