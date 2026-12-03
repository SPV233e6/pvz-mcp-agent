@echo off
if defined PVZ_NODE goto custom
if exist "%~dp0runtime\node\node.exe" goto bundled
node.exe "%~dp0launch-mcp.mjs"
exit /b
:custom
"%PVZ_NODE%" "%~dp0launch-mcp.mjs"
exit /b
:bundled
"%~dp0runtime\node\node.exe" "%~dp0launch-mcp.mjs"
