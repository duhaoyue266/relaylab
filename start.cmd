@echo off
cd /d "%~dp0"
set RELAYLAB_PORT=18787
echo http://127.0.0.1:18787
python desk.py
pause
