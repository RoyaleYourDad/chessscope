@echo off
title ChessScope
cd /d "%~dp0"
python -m chessprof serve
if errorlevel 1 (
  echo.
  echo ChessScope exited with an error. Make sure Python 3.11+ and "pip install -r requirements.txt" are available.
  pause
)
