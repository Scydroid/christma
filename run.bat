@echo off
cd /d %~dp0
if not exist .env (echo Copy .env.example to .env and add your bot token. & pause & exit /b 1)
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe bot.py
) else (
  python bot.py
)
pause
