@echo off
setlocal
cd /d "%~dp0..\.."
call scripts\desktop\env.cmd
call scripts\desktop\preflight.cmd
if errorlevel 1 exit /b 1
call npm.cmd --prefix frontend ci
if errorlevel 1 exit /b 1
call npm.cmd --prefix frontend run build
if errorlevel 1 exit /b 1
call npm.cmd --prefix desktop ci
if errorlevel 1 exit /b 1
if /I "%~1"=="local" (
  if not exist ".venv\Scripts\python.exe" (echo Project Python environment missing & exit /b 1)
  .venv\Scripts\python.exe -m pip install -r requirements-desktop-build.txt
  if errorlevel 1 exit /b 1
  .venv\Scripts\python.exe scripts\build_desktop_backend.py
  if errorlevel 1 exit /b 1
  pushd desktop
  call npm.cmd run build -- --config src-tauri\tauri.local.conf.json -- --locked
) else (
  pushd desktop
  call npm.cmd run build -- -- --locked
)
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
