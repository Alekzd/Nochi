@echo off
chcp 65001 >nul
setlocal DisableDelayedExpansion

set "RAW_DIR=%~dp0"
set "VENV_PY=%~dp0.venv\Scripts\python.exe"

setlocal EnableDelayedExpansion

pushd "!RAW_DIR!" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Cannot access directory: "!RAW_DIR!"
  exit /b 1
)

if not exist "!VENV_PY!" (
  echo [INFO] .venv not found. Running install_nochi.bat -NoLaunch first...
  call "!RAW_DIR!install_nochi.bat" -NoLaunch
  if errorlevel 1 (
    echo [ERROR] Environment setup failed. Cannot build Nochi.exe.
    popd
    exit /b 1
  )
)

if not exist "!VENV_PY!" (
  echo [ERROR] Expected virtual environment Python at "!VENV_PY!" was not created.
  popd
  exit /b 1
)

"!VENV_PY!" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
  echo [INFO] Installing PyInstaller into .venv...
  "!VENV_PY!" -m pip install --disable-pip-version-check --no-input "pyinstaller>=6.0.0"
  if errorlevel 1 (
    echo [ERROR] Failed to install PyInstaller.
    popd
    exit /b 1
  )
)

if not exist "!RAW_DIR!nochi.ico" (
  echo [INFO] Generating nochi.ico...
  "!VENV_PY!" -c "import os, nochi_ui; nochi_ui.ensure_app_icon(os.path.abspath('nochi.ico'))"
)

echo [INFO] Building standalone dist\Nochi.exe ...
"!VENV_PY!" -m PyInstaller --onefile --windowed --clean --icon=nochi.ico --name=Nochi --hidden-import=pystray._win32 --hidden-import=PIL._tkinter_finder --hidden-import=nochi_media_ext --hidden-import=winrt.windows.media.control --hidden-import=winrt.windows.storage.streams --hidden-import=winrt.windows.foundation --hidden-import=winrt.windows.foundation.collections --add-data "assets\material-symbols;assets\material-symbols" --add-data "browser_bridge;browser_bridge" --add-data "spicetify_bridge;spicetify_bridge" nochi.pyw
if errorlevel 1 (
  echo [ERROR] PyInstaller build failed.
  popd
  exit /b 1
)

if exist "!RAW_DIR!dist\Nochi.exe" (
  echo [SUCCESS] Portable executable created: "!RAW_DIR!dist\Nochi.exe"
  popd
  exit /b 0
) else (
  echo [ERROR] Build completed without producing dist\Nochi.exe.
  popd
  exit /b 1
)
