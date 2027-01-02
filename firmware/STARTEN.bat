@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist .venv\bereit.txt goto start
echo Erster Start: richte die Python-Umgebung ein, das dauert kurz ...
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))"
if errorlevel 1 (
  echo.
  echo Python 3.10 oder neuer fehlt. Bitte von https://www.python.org/downloads/ installieren und erneut starten.
  pause
  exit /b 1
)
py -3 -m venv .venv
if errorlevel 1 goto fehler
.venv\Scripts\python.exe -m pip install --disable-pip-version-check "esptool==5.3.1" "pyserial==3.5"
if errorlevel 1 goto fehler
echo ok> .venv\bereit.txt
:start
.venv\Scripts\python.exe -X utf8 bruecke.py
pause
exit /b 0
:fehler
echo.
echo Einrichtung fehlgeschlagen. Bitte den Text oben kopieren und in den Chat schicken.
pause
exit /b 1
