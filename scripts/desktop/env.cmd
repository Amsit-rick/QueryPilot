@echo off
rem Export only into the calling CMD process. Honor the user's configured homes.
if not defined CARGO_HOME (
  for /f "tokens=2,*" %%A in ('reg.exe query "HKCU\Environment" /v CARGO_HOME 2^>nul') do if /I "%%A"=="REG_SZ" set "CARGO_HOME=%%B"
)
if not defined RUSTUP_HOME (
  for /f "tokens=2,*" %%A in ('reg.exe query "HKCU\Environment" /v RUSTUP_HOME 2^>nul') do if /I "%%A"=="REG_SZ" set "RUSTUP_HOME=%%B"
)
where cargo >nul 2>nul
if not errorlevel 1 exit /b 0
if defined CARGO_HOME if exist "%CARGO_HOME%\bin\cargo.exe" set "PATH=%CARGO_HOME%\bin;%PATH%"
if not defined CARGO_HOME if exist "%USERPROFILE%\.cargo\bin\cargo.exe" set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"
exit /b 0
