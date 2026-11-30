@echo off
setlocal
call "%~dp0env.cmd"
set "FAILED=0"
where node >nul 2>nul
if errorlevel 1 (echo [MISSING] Node.js & set "FAILED=1") else (echo [OK] Node.js)
where cargo >nul 2>nul
if errorlevel 1 (echo [MISSING] Rust/Cargo: install the MSVC toolchain & set "FAILED=1") else (echo [OK] Cargo)
if exist "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" (
  set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
  call :find_visual_studio
) else (
  echo [MISSING] Visual Studio C++ Build Tools and Windows SDK
  set "FAILED=1"
)
if "%FAILED%"=="1" exit /b 1
echo Tool discovery passed. A real cargo build is still required.
exit /b 0

:find_visual_studio
set "VSFOUND="
for /f "usebackq delims=" %%I in (`"%VSWHERE%" -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSFOUND=%%I"
if not defined VSFOUND (
  echo [MISSING] Visual Studio installation with C++ tools
  set "FAILED=1"
) else (
  echo [OK] Visual Studio C++ tools: %VSFOUND%
)
exit /b 0
