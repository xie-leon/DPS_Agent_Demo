#!/bin/zsh
cd "$(dirname "$0")"
if [ -x ".venv/bin/python" ]; then
  exec ".venv/bin/python" "启动OEE系统.py"
else
  exec python3 "启动OEE系统.py"
fi
