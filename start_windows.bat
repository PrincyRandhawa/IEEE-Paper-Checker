@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Please install Python 3.10 or newer from python.org, then run this again. & pause & exit /b 1)
if not exist .venv (
  echo First-time setup: installing the small libraries this tool needs...
  python -m venv .venv
  .venv\Scripts\python -m pip install -q -r requirements.txt || (echo Setup failed. Check your internet connection for this one-time step. & pause & exit /b 1)
)
.venv\Scripts\python app.py
pause
