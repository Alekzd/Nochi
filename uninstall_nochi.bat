@echo off
chcp 65001 >nul
setlocal DisableDelayedExpansion

set "RAW_DIR=%~dp0"
set "NOCHI_UNINSTALL_DIR=%~dp0"

echo [INFO] Stopping running Nochi processes...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$d = [System.IO.Path]::GetFullPath($env:NOCHI_UNINSTALL_DIR).TrimEnd('\'); $p = $d + '\'; $m = [System.IO.Path]::Combine($d, 'nochi.pyw'); Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { ($_.Name -ieq 'Nochi.exe' -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($p, [System.StringComparison]::OrdinalIgnoreCase)) -or ($_.Name -imatch '^pythonw?\.exe$' -and $_.CommandLine -and ($_.CommandLine -like ('*' + $m + '*') -or ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($p, [System.StringComparison]::OrdinalIgnoreCase) -and $_.CommandLine -like '*nochi.pyw*'))) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

echo [INFO] Removing autostart registry entries...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "Nochi" /f >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" /v "Nochi" /f >nul 2>&1

echo [INFO] Removing shortcuts (Startup, Desktop, Start Menu)...
if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Nochi.lnk" (
  del /F /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Nochi.lnk" >nul 2>&1
  echo [OK] Removed Startup shortcut.
)

if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Nochi.lnk" (
  del /F /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Nochi.lnk" >nul 2>&1
  echo [OK] Removed Start Menu shortcut.
)

for /f "usebackq delims=" %%D in (`powershell.exe -NoProfile -Command "[Environment]::GetFolderPath('Desktop')" 2^>nul`) do (
  if exist "%%~D\Nochi.lnk" (
    del /F /Q "%%~D\Nochi.lnk" >nul 2>&1
    echo [OK] Removed Desktop shortcut: "%%~D\Nochi.lnk"
  )
)
if exist "%USERPROFILE%\Desktop\Nochi.lnk" (
  del /F /Q "%USERPROFILE%\Desktop\Nochi.lnk" >nul 2>&1
)

if exist "%RAW_DIR%.venv" (
  echo [INFO] Removing local .venv directory...
  rmdir /S /Q "%RAW_DIR%.venv"
  if exist "%RAW_DIR%.venv" (
    echo [WARNING] Could not fully remove .venv. Close any open terminals or IDEs using .venv and delete it manually.
  ) else (
    echo [OK] Removed .venv directory.
  )
)

echo [INFO] User configuration files preserved: nochi_config.json, nochi_oauth.json
echo [SUCCESS] Nochi uninstalled.
exit /b 0
