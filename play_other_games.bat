@echo off
cd /d "%~dp0"
.venv\Scripts\python main.py --profile any_game.toml
if errorlevel 1 pause
