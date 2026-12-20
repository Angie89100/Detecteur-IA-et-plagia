@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" demarrer-cap.py
  goto fin
)
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto python
py -3 demarrer-cap.py
goto fin
:python
python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto manquant
python demarrer-cap.py
goto fin
:manquant
echo Python 3.10 ou plus recent est necessaire.
echo Telechargez Python : https://www.python.org/downloads/windows/
echo Puis relancez ce fichier.
:fin
echo.
pause
