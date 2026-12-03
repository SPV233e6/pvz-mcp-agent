@echo off
if defined PVZ_PYTHON goto custom
if exist "%~dp0runtime\python\python.exe" goto bundled
python.exe -X utf8 "%~dp0agent_cli.py" %*
exit /b
:custom
"%PVZ_PYTHON%" -X utf8 "%~dp0agent_cli.py" %*
exit /b
:bundled
"%~dp0runtime\python\python.exe" -X utf8 "%~dp0agent_cli.py" %*
