@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto update
set PY=py -3
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && goto create
set PY=python
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && goto create
echo Treba Python 3.10 alebo novsi: https://www.python.org/downloads/
echo Pri instalacii zaskrtni "Add python.exe to PATH".
pause
exit /b 1
:create
%PY% -m venv .venv
:update
echo Kontrolujem aktualizacie...
.venv\Scripts\python.exe -m pip install -q -U --disable-pip-version-check -r requirements.txt
.venv\Scripts\python.exe app.py
pause
