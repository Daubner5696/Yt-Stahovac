#!/bin/sh
# Spustenie na macOS a Linuxe
cd "$(dirname "$0")" || exit 1
PY=python3
$PY -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || {
  echo "Treba Python 3.10 alebo novší: https://www.python.org/downloads/"; exit 1; }
[ -x .venv/bin/python ] || $PY -m venv .venv || exit 1
echo "Kontrolujem aktualizácie..."
.venv/bin/python -m pip install -q -U --disable-pip-version-check -r requirements.txt || echo "Aktualizácia zlyhala, skúšam spustiť aj tak."
exec .venv/bin/python app.py
