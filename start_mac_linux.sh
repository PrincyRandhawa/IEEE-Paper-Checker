#!/usr/bin/env bash
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Python 3 is not installed. Please install Python 3.10+ and run this again."; exit 1; }
if [ ! -d .venv ]; then
  echo "First-time setup: installing the small libraries this tool needs..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || { echo "Setup failed. Check your internet connection for this one-time step."; exit 1; }
fi
exec .venv/bin/python app.py
