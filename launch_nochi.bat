@echo off
chcp 65001 >nul
setlocal DisableDelayedExpansion

set "RAW_DIR=%~dp0"
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"

setlocal EnableDelayedExpansion

if exist "!RAW_DIR!Nochi.exe" (
  start "" /D "!APP_DIR!" "!RAW_DIR!Nochi.exe" %*
  exit /b 0
)

if exist "!RAW_DIR!dist\Nochi.exe" (
  start "" /D "!APP_DIR!" "!RAW_DIR!dist\Nochi.exe" %*
  exit /b 0
)

if exist "!RAW_DIR!.venv\Scripts\pythonw.exe" (
  "!RAW_DIR!.venv\Scripts\python.exe" -c "import tkinter, PIL, pystray" >nul 2>&1
  if not errorlevel 1 (
    start "" /D "!APP_DIR!" "!RAW_DIR!.venv\Scripts\pythonw.exe" "!RAW_DIR!nochi.pyw" %*
    exit /b 0
  )
)

set "PYW_EXE="
set "PY_EXE="

where pyw.exe >nul 2>&1
if not errorlevel 1 (
  for /f "usebackq delims=" %%P in (`pyw -3 -c "import sys; print(sys.executable)" 2^>nul`) do (
    if not defined PYW_EXE call :check_py "%%~P"
  )
)

if not defined PYW_EXE (
  for /f "usebackq delims=" %%P in (`where.exe pythonw.exe 2^>nul`) do (
    if not defined PYW_EXE call :check_py "%%~P"
  )
)

if not defined PYW_EXE (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if not defined PYW_EXE if exist "%%~D\pythonw.exe" call :check_py "%%~D\pythonw.exe"
  )
)

if defined PYW_EXE (
  for %%F in ("!PYW_EXE!") do set "PY_EXE=%%~dpFpython.exe"
  if exist "!PY_EXE!" (
    "!PY_EXE!" -c "import tkinter, PIL, pystray" >nul 2>&1
    if not errorlevel 1 (
      start "" /D "!APP_DIR!" "!PYW_EXE!" "!RAW_DIR!nochi.pyw" %*
      exit /b 0
    )
  )
)

echo [INFO] Valid Python/PIL environment not found. Running 1-click installer...
call "!RAW_DIR!install_nochi.bat" %*
exit /b %ERRORLEVEL%

:check_py
if defined PYW_EXE exit /b 0
set "CAND=%~1"
if not defined CAND exit /b 1
if not exist "!CAND!" exit /b 1
if /i not "!CAND:\WindowsApps\=!"=="!CAND!" exit /b 1
set "PYW_EXE=!CAND!"
exit /b 0
