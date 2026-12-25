@echo off
rem Double-cliquer pour lancer l'outil. Au premier lancement, installe les dependances dans .venv
setlocal
cd /d "%~dp0"
if not exist ".venv\installation_ok" goto installer

rem Une mise a jour de l'outil peut demander un composant de plus. Sans Internet, on lance quand meme.
fc /b requirements.txt ".venv\installation_ok" >nul 2>&1 && goto lancer
echo Mise a jour des composants...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --retries 1 --timeout 10 -r requirements.txt && copy /y requirements.txt ".venv\installation_ok" >nul
goto lancer

:installer

rem Cherche un Python 64 bits, 3.11 ou plus recent : "py -3" peut designer une version trop ancienne.
set "PYTHON="
for %%P in ("py -3.14-64" "py -3.13-64" "py -3.12-64" "py -3.11-64" "python") do if not defined PYTHON call :tester %%P
if not defined PYTHON goto sans_python

echo Premiere utilisation : installation des dependances, quelques minutes...
%PYTHON% -m venv --clear .venv || goto erreur
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto erreur
copy /y requirements.txt ".venv\installation_ok" >nul

:lancer
start "" ".venv\Scripts\pythonw.exe" -m post_csv %*
exit /b 0

:tester
%~1 -c "import sys; sys.exit(sys.version_info < (3, 11) or sys.maxsize < 2**32)" >nul 2>&1 && set "PYTHON=%~1"
exit /b 0

:sans_python
echo Python 3.11 ou plus recent, en 64 bits, est introuvable. A installer depuis https://www.python.org/downloads/
pause
exit /b 1

:erreur
echo.
echo L'installation a echoue. Verifiez que le PC est connecte a Internet puis relancez.
pause
exit /b 1
