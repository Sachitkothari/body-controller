@echo off
cd /d "%~dp0"
..\.venv\Scripts\python hand_mouse.py --teach
if errorlevel 1 pause
