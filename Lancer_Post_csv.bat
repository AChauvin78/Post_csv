@echo off
rem Double-cliquer pour lancer l'outil. Au premier lancement, installe les dependances dans .venv
setlocal
cd /d "%~dp0"
if exist ".venv\installation_ok" goto lancer
echo Premiere utilisation : installation des dependances, quelques minutes...
py -3 -m venv .venv || goto erreur
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto erreur
echo ok> ".venv\installation_ok"
:lancer
start "" ".venv\Scripts\pythonw.exe" -m post_csv %*
exit /b 0
:erreur
echo.
echo L'installation a echoue. Verifiez que Python 3.11 ou plus recent est installe et que le PC est connecte a Internet.
pause
exit /b 1
