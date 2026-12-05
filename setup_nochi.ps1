param(
    [switch]$NoLaunch,
    [string]$OfflineDir = "",
    [bool]$CreateDesktopShortcut = $true,
    [bool]$CreateStartMenuShortcut = $true,
    [switch]$EnableAutostart,
    [string]$PythonInstallerSha256 = ""
)

$ErrorActionPreference = "Continue"
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {
}

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppDirNorm = [System.IO.Path]::GetFullPath($AppDir).TrimEnd('\')
$VenvDir = Join-Path $AppDir ".venv"
$ReqFile = Join-Path $AppDir "requirements.txt"
$MainScript = Join-Path $AppDir "nochi.pyw"
$IconFile = Join-Path $AppDir "nochi.ico"

function Write-Info([string]$Msg)    { Write-Host "[INFO] $Msg" }
function Write-Ok([string]$Msg)      { Write-Host "[OK] $Msg" }
function Write-Warn([string]$Msg)    { Write-Host "[WARNING] $Msg" }
function Write-Err([string]$Msg)     { Write-Host "[ERROR] $Msg" }
function Write-Success([string]$Msg) { Write-Host "[SUCCESS] $Msg" }

if (-not (Test-Path -LiteralPath $MainScript -PathType Leaf)) {
    Write-Err "Missing entry script: $MainScript"
    exit 1
}
if (-not (Test-Path -LiteralPath $ReqFile -PathType Leaf)) {
    Write-Err "Missing requirements file: $ReqFile"
    exit 1
}

function Remove-SafeDirectory([string]$DirPath) {
    if (-not (Test-Path -LiteralPath $DirPath)) {
        return $true
    }
    try {
        $item = Get-Item -LiteralPath $DirPath -Force -ErrorAction Stop
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            Write-Err "Refusing recursive delete on reparse point: $DirPath"
            return $false
        }
        Remove-Item -LiteralPath $DirPath -Recurse -Force -ErrorAction Stop
        return $true
    } catch {
        Write-Err "Failed to remove directory '$DirPath': $($_.Exception.Message)"
        return $false
    }
}

$TestedPaths = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)

function Test-PythonCandidate([string]$ExePath) {
    if ([string]::IsNullOrWhiteSpace($ExePath)) { return $false }
    $clean = $ExePath.Trim().Trim('"')
    if (-not (Test-Path -LiteralPath $clean -PathType Leaf)) { return $false }
    try {
        $full = [System.IO.Path]::GetFullPath($clean)
    } catch {
        $full = $clean
    }
    if ($full -imatch '\\WindowsApps\\') {
        Write-Info "Skipping Microsoft Store stub: $full"
        return $false
    }
    if (-not $TestedPaths.Add($full)) {
        return $false
    }

    $probeCode = "import sys; assert sys.version_info >= (3, 10); print('VER_OK'); import tkinter; print('TK_OK')"
    $out = & $full -c $probeCode 2>&1 | Out-String
    if ($LASTEXITCODE -eq 0 -and $out -match 'VER_OK' -and $out -match 'TK_OK') {
        return $true
    }
    if ($out -match 'VER_OK' -and $out -notmatch 'TK_OK') {
        Write-Warn "Found Python >= 3.10 without tkinter: $full. Continuing search..."
    }
    return $false
}

function Find-ValidPython {
    # 1. Local .venv
    $venvPy = Join-Path $VenvDir "Scripts\python.exe"
    if (Test-PythonCandidate $venvPy) {
        return [System.IO.Path]::GetFullPath($venvPy)
    }

    # 2. py -3 launcher
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $pyOut = & $pyLauncher.Source -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $pyOut) {
            $cand = ($pyOut | Select-Object -First 1).ToString().Trim()
            if (Test-PythonCandidate $cand) {
                return [System.IO.Path]::GetFullPath($cand)
            }
        }
    }

    # 3. where.exe python
    $whereExe = Get-Command where.exe -ErrorAction SilentlyContinue
    if ($whereExe) {
        $whereOut = & $whereExe.Source python 2>$null
        if ($LASTEXITCODE -eq 0 -and $whereOut) {
            foreach ($line in $whereOut) {
                $cand = $line.ToString().Trim()
                if (Test-PythonCandidate $cand) {
                    return [System.IO.Path]::GetFullPath($cand)
                }
            }
        }
    }

    # 4-6. Standard install locations (User LocalAppData, C:\Python3*, C:\Program Files\Python3*)
    $searchPatterns = @(
        (Join-Path $env:LocalAppData "Programs\Python\Python3*\python.exe"),
        "C:\Python3*\python.exe",
        "C:\Program Files\Python3*\python.exe"
    )
    foreach ($pattern in $searchPatterns) {
        $dirs = Get-Item -Path $pattern -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
        foreach ($item in $dirs) {
            if (Test-PythonCandidate $item.FullName) {
                return [System.IO.Path]::GetFullPath($item.FullName)
            }
        }
    }

    return $null
}

function Find-InstalledPython312 {
    $candidates = @(
        (Join-Path $env:LocalAppData "Programs\Python\Python312\python.exe")
    )
    $extra = Get-Item -Path (Join-Path $env:LocalAppData "Programs\Python\Python3*\python.exe") -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
    foreach ($e in $extra) {
        $candidates += $e.FullName
    }
    foreach ($cand in $candidates) {
        if (Test-PythonCandidate $cand) {
            return [System.IO.Path]::GetFullPath($cand)
        }
    }
    return $null
}

Write-Info "Step 1/5: Searching for Python >= 3.10 with tkinter..."
$BasePython = Find-ValidPython

if (-not $BasePython) {
    Write-Warn "No valid Python >= 3.10 with tkinter found. Attempting user-scope Python 3.12 installation..."
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if ($winget) {
        Write-Info "Step 2/5: Installing Python 3.12 via winget (user scope, no Admin required)..."
        & $winget.Source install -e --id Python.Python.3.12 --source winget --scope user --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -eq 0) {
            $BasePython = Find-InstalledPython312
        } else {
            Write-Warn "winget install returned exit code $LASTEXITCODE. Falling back to official python.org installer..."
        }
    } else {
        Write-Info "Step 2/5: winget not available. Falling back to official python.org installer..."
    }

    if (-not $BasePython) {
        $pyUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
        $tmpExe = [IO.Path]::Combine($env:TEMP, "nochi-py-" + [guid]::NewGuid().ToString("N") + ".exe")
        $installOk = $false
        try {
            try {
                [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
                Write-Info "Downloading Python 3.12.10 installer to $tmpExe ..."
                Invoke-WebRequest -Uri $pyUrl -OutFile $tmpExe -UseBasicParsing -TimeoutSec 180
            } catch {
                Write-Err "Failed to download Python 3.12.10 ($($_.Exception.Message))."
                Write-Err "If this machine is offline or behind a proxy, install Python 3.12 manually from: https://www.python.org/downloads/"
                Write-Err "Ensure 'Add python.exe to PATH' and 'tcl/tk and IDLE' are enabled."
                exit 1
            }

            if (-not (Test-Path -LiteralPath $tmpExe -PathType Leaf)) {
                Write-Err "Downloaded installer file not found: $tmpExe"
                exit 1
            }

            $sig = Get-AuthenticodeSignature -LiteralPath $tmpExe
            $signerSubject = if ($sig -and $sig.SignerCertificate) { $sig.SignerCertificate.Subject } else { "" }
            if (-not $sig -or $sig.Status -ne 'Valid' -or ($signerSubject -notlike '*CN=Python Software Foundation*')) {
                Write-Err "Authenticode signature verification failed for Python installer."
                Write-Err "Status=$($sig.Status) Subject=$signerSubject"
                exit 1
            }
            Write-Ok "Verified Authenticode signature: $signerSubject"

            if (-not [string]::IsNullOrWhiteSpace($PythonInstallerSha256)) {
                $expectedHash = $PythonInstallerSha256.Trim()
                $actualHash = (Get-FileHash -LiteralPath $tmpExe -Algorithm SHA256).Hash
                if ($actualHash -ine $expectedHash) {
                    Write-Err "SHA-256 mismatch for Python installer. Expected=$expectedHash Actual=$actualHash"
                    exit 1
                }
                Write-Ok "Verified installer SHA-256: $actualHash"
            }

            try {
                Write-Info "Running silent user-scope Python 3.12.10 installer..."
                $proc = Start-Process -FilePath $tmpExe -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_tcltk=1 Include_pip=1" -Wait -PassThru
                if ($proc.ExitCode -ne 0) {
                    Write-Err "Python installer exited with code $($proc.ExitCode). Manual download: https://www.python.org/downloads/"
                    exit 1
                }
                $installOk = $true
            } catch {
                Write-Err "Failed to run Python installer: $($_.Exception.Message)"
                Write-Err "Manual download: https://www.python.org/downloads/"
                exit 1
            }
        } finally {
            if (Test-Path -LiteralPath $tmpExe) {
                Remove-Item -LiteralPath $tmpExe -Force -ErrorAction SilentlyContinue
            }
        }

        if ($installOk) {
            $BasePython = Find-InstalledPython312
            if (-not $BasePython) {
                $BasePython = Find-ValidPython
            }
        }
    }

    if (-not $BasePython) {
        Write-Err "Python 3.12 installation completed but no valid Python with tkinter was detected."
        Write-Err "Install Python 3.12+ manually from https://www.python.org/downloads/ with tcl/tk enabled."
        exit 1
    }
}

Write-Ok "Using Python: $BasePython"

# Step 3: Create isolated .venv and install dependencies
Write-Info "Step 3/5: Preparing isolated virtual environment and dependencies..."
$TargetPy = $null
$UseUserFallback = $false
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"

$isAlreadyVenv = $false
try {
    $fullBase = [System.IO.Path]::GetFullPath($BasePython)
    $fullVenvPy = [System.IO.Path]::GetFullPath($VenvPy)
    if ($fullBase -ieq $fullVenvPy) {
        $isAlreadyVenv = $true
    }
} catch {
}

if (-not $isAlreadyVenv) {
    if (Test-Path -LiteralPath $VenvDir) {
        Write-Warn "Existing .venv is invalid or incomplete; recreating at $VenvDir ..."
        if (-not (Remove-SafeDirectory $VenvDir)) {
            exit 1
        }
    }
    if (-not (Test-Path -LiteralPath $VenvPy -PathType Leaf)) {
        Write-Info "Creating .venv at $VenvDir ..."
        & $BasePython -m venv "$VenvDir"
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPy -PathType Leaf)) {
            Write-Warn "Initial venv creation failed. Trying ensurepip --upgrade and retrying..."
            & $BasePython -m ensurepip --upgrade 2>&1 | Out-Null
            if (Test-Path -LiteralPath $VenvDir) {
                if (-not (Remove-SafeDirectory $VenvDir)) {
                    exit 1
                }
            }
            & $BasePython -m venv "$VenvDir"
        }
    }
}

if (Test-Path -LiteralPath $VenvPy -PathType Leaf) {
    $TargetPy = [System.IO.Path]::GetFullPath($VenvPy)
    & $TargetPy -m pip --version >$null 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Warn "pip missing inside .venv, running ensurepip..."
        & $TargetPy -m ensurepip --upgrade
    }
    Write-Ok "Virtual environment ready: $TargetPy"
} else {
    Write-Warn "Could not create .venv (possibly restricted by policy). Falling back to --user install on $BasePython."
    $TargetPy = $BasePython
    $UseUserFallback = $true
}

# Resolve offline wheels directory
$WheelsDir = ""
if (-not [string]::IsNullOrWhiteSpace($OfflineDir)) {
    if (-not (Test-Path -LiteralPath $OfflineDir -PathType Container)) {
        Write-Err "Specified -OfflineDir does not exist: $OfflineDir"
        exit 1
    }
    $WheelsDir = $OfflineDir
} else {
    $localWheels = Join-Path $AppDir "wheels"
    if (Test-Path -LiteralPath $localWheels -PathType Container) {
        $whlFiles = Get-ChildItem -LiteralPath $localWheels -Filter "*.whl" -ErrorAction SilentlyContinue
        if ($whlFiles -and $whlFiles.Count -gt 0) {
            $WheelsDir = $localWheels
        }
    }
}

$pipArgs = @("-m", "pip", "install", "--disable-pip-version-check", "--no-input")
if ($UseUserFallback) {
    $pipArgs += "--user"
}
if ($WheelsDir) {
    Write-Info "Installing dependencies offline from wheels: $WheelsDir"
    $pipArgs += @("--no-index", "--find-links", $WheelsDir, "-r", $ReqFile)
} else {
    Write-Info "Installing dependencies from PyPI via requirements.txt..."
    $pipArgs += @("-r", $ReqFile)
}

& $TargetPy @pipArgs
if ($LASTEXITCODE -ne 0) {
    Write-Err "pip install failed (exit code $LASTEXITCODE)."
    if ($WheelsDir) {
        Write-Err "Verify that $WheelsDir contains compatible .whl files for pillow and pystray."
    } else {
        Write-Err "Check network/proxy settings (HTTP_PROXY/HTTPS_PROXY) or place offline .whl packages into $AppDir\wheels\."
    }
    exit 1
}

$depsOut = & $TargetPy -c "import tkinter, PIL, pystray; print('DEPS_OK')" 2>&1 | Out-String
if ($LASTEXITCODE -ne 0 -or $depsOut -notmatch 'DEPS_OK') {
    Write-Err "Dependency verification failed (tkinter / PIL / pystray)."
    Write-Err $depsOut
    exit 1
}
Write-Ok "Verified dependencies: tkinter, PIL, pystray [DEPS_OK]"

$TargetPyDir = Split-Path -Parent $TargetPy
$TargetPyw = Join-Path $TargetPyDir "pythonw.exe"
if (-not (Test-Path -LiteralPath $TargetPyw -PathType Leaf)) {
    Write-Warn "pythonw.exe not found next to $TargetPy; using $TargetPy"
    $TargetPyw = $TargetPy
}

# Step 4: Generate icon & create shortcuts
Write-Info "Step 4/5: Generating application icon and shortcuts..."
$env:NOCHI_APP_DIR = $AppDir
$iconOut = & $TargetPy -c "import os, sys; d = os.environ['NOCHI_APP_DIR']; sys.path.insert(0, d); import nochi_ui; p = os.path.join(d, 'nochi.ico'); r = nochi_ui.ensure_app_icon(p); assert r and os.path.isfile(r), 'ensure_app_icon failed'" 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) {
    Write-Warn "Icon generation returned warning: $iconOut"
} else {
    Write-Ok "Application icon ready: $IconFile"
}

function New-NochiShortcut([string]$ShortcutPath, [string]$TargetExe, [string]$Arguments, [string]$WorkDir, [string]$IcoPath) {
    $parentDir = Split-Path -Parent $ShortcutPath
    if (-not (Test-Path -LiteralPath $parentDir -PathType Container)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($ShortcutPath)
    $sc.TargetPath = $TargetExe
    $sc.Arguments = $Arguments
    $sc.WorkingDirectory = $WorkDir
    if (Test-Path -LiteralPath $IcoPath -PathType Leaf) {
        $sc.IconLocation = "$IcoPath,0"
    }
    $sc.Description = "Nochi Floating System & AI Monitor"
    $sc.Save()
}

$scArgs = "`"$MainScript`""

if ($CreateDesktopShortcut) {
    try {
        $desktopDir = [Environment]::GetFolderPath("Desktop")
        if ($desktopDir) {
            $desktopLnk = Join-Path $desktopDir "Nochi.lnk"
            New-NochiShortcut -ShortcutPath $desktopLnk -TargetExe $TargetPyw -Arguments $scArgs -WorkDir $AppDir -IcoPath $IconFile
            Write-Ok "Created Desktop shortcut: $desktopLnk"
        }
    } catch {
        Write-Warn "Failed to create Desktop shortcut: $($_.Exception.Message)"
    }
}

if ($CreateStartMenuShortcut) {
    try {
        $programsDir = [Environment]::GetFolderPath("Programs")
        if ($programsDir) {
            $startLnk = Join-Path $programsDir "Nochi.lnk"
            New-NochiShortcut -ShortcutPath $startLnk -TargetExe $TargetPyw -Arguments $scArgs -WorkDir $AppDir -IcoPath $IconFile
            Write-Ok "Created Start Menu shortcut: $startLnk"
        }
    } catch {
        Write-Warn "Failed to create Start Menu shortcut: $($_.Exception.Message)"
    }
}

if ($EnableAutostart) {
    Write-Info "Enabling Windows autostart..."
    $autoOut = & $TargetPy -c "import os, sys; d = os.environ['NOCHI_APP_DIR']; sys.path.insert(0, d); import nochi_monitors; ok = nochi_monitors.set_autostart(True); assert ok, 'set_autostart failed'" 2>&1 | Out-String
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "Autostart enabled."
    } else {
        Write-Warn "Failed to enable autostart: $autoOut"
    }
}

# Step 5: Launch Nochi
if ($NoLaunch) {
    Write-Info "Step 5/5: Skipping launch (-NoLaunch specified)."
    Write-Success "Nochi setup completed."
    exit 0
}

Write-Info "Step 5/5: Launching Nochi..."
try {
    $appPrefix = $AppDirNorm + "\"
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object {
            ($_.Name -ieq 'Nochi.exe' -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($appPrefix, [System.StringComparison]::OrdinalIgnoreCase)) -or
            ($_.Name -imatch '^pythonw?\.exe$' -and $_.CommandLine -and (
                ($_.CommandLine -like "*$MainScript*") -or
                ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($appPrefix, [System.StringComparison]::OrdinalIgnoreCase) -and $_.CommandLine -like '*nochi.pyw*')
            ))
        } |
        ForEach-Object {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    Start-Sleep -Milliseconds 300
} catch {
}

try {
    Start-Process -FilePath $TargetPyw -ArgumentList $scArgs -WorkingDirectory $AppDir
    Write-Success "Nochi setup completed and launched."
    exit 0
} catch {
    Write-Err "Failed to launch Nochi: $($_.Exception.Message)"
    exit 1
}
