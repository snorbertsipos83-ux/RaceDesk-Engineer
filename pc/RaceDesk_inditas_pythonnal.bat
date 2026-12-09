@echo off
chcp 65001 >nul
where python >nul 2>nul || (
  echo Nincs Python telepitve. Hasznald inkabb a RaceDesk-Engineer.exe-t, vagy telepitsd: https://www.python.org/downloads/
  pause
  exit /b
)
python "%~dp0pitwall.py" %*
pause
