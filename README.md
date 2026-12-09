# Nochi

A floating **Dynamic Island** desktop utility for Windows 10/11 (floating 8px below the top screen edge with four rounded corners). Nochi runs completely standalone and does not require T3 Code or any AI tooling.

## Core Features

- **Floating Dynamic Island & Slide-Out Companion Wings**:
  - Compact top-center capsule displays the clock, active agent indicators, and an 18 FPS 3-bar mini equalizer while media is playing.
  - Symmetric expanded header with `MEDIA` on the left, a centered clock pill (shows a green dot when `Keep Open` is enabled; click to close open wings and return to `HOME`), and collapse `^` + `CFG` on the right.
  - Clicking `MEDIA` or `CFG` slides out independent full-height companion wings (`8px` gap outside the main island; both wings can stay open simultaneously, with automatic in-panel fallback on narrow monitors).
- **MEDIA Wing & Optional Browser Bridge**:
  - **NOW PLAYING**: Reads live Windows SMTC sessions with album art, playback controls (`PREV` / `PLAY-PAUSE` / `NEXT`), timeline progress, and interactive seeking.
  - **ACTIVE SOURCES**: Lists active SMTC sessions and lets you switch playback focus directly.
  - **UP NEXT / RECENTLY PLAYED**: Displays live SoundCloud, YouTube, YouTube Music, and Spotify Web queues plus exact video/track timeline and click-to-jump seeking via the optional loopback Browser Extension Bridge (`127.0.0.1:38471`, see [browser_bridge/INSTALL.md](browser_bridge/INSTALL.md)).
- **CFG Wing (Dropdown Preferences)**:
  - Organized into `SETTINGS` (`Keep Open`, `Hover`, `Startup`, `Displays`), `PREFERENCES` (`Panel Width`, `Font Family`, `Motion Curve`, `Device Poll` dropdowns + `Opacity` slider), `MODULES` (`Quota`, `Agents`, `Pass`, `Media`), and `QUICK ACTIONS` (`Rescan Devices`, `Refresh Quota`, `Open Log`).
- **SYSTEM**: Real-time CPU, RAM, disk (`C:\`), and upload/download network throughput.
- **DEVICES**: Tracks peripheral battery and connection state across Bluetooth Classic/BLE, CompX 2.4G wireless mice (e.g., VXE), XInput controllers, and Apple USB devices, plus passive zero-IO Win32 Raw Input activity tracking for 2.4G keyboards (GMK81, Akko) and wireless mice (HyperWork Silentium `VID_25A7&PID_FA61` / BLE `HPW-MS1`).
- **PASS**: Built-in Proton-style random password generator with Windows clipboard history exclusion (`Win+V`) and 45-second auto-clear.
- **AGENTS & QUOTA (Optional)**: Auto-discovers local AI CLI/IDE tools (Antigravity, Codex CLI, Claude Code, T3 Code) when present, and automatically hides AI sections on hardware-only machines.

## 1-Click Installation

Run `install_nochi.bat` (no Administrator privileges required):

- Automatically detects Python >= 3.10 with `tkinter`, skipping Microsoft Store stubs (`WindowsApps`).
- If no compatible Python is found, installs Python 3.12 per-user (`--scope user`) via `winget --source winget` or the official `python.org` installer (downloaded over TLS 1.2 with Authenticode signature verification for `CN=Python Software Foundation`).
- Creates an isolated `.venv\` and installs dependencies from `requirements.txt` (`pillow>=11.0.0`, `pystray>=0.19.5`, and `winrt-Windows.*` packages for SMTC), with automatic `--user` fallback if `.venv` creation is restricted by policy.
- Generates `nochi.ico`, creates `Nochi.lnk` shortcuts on the Desktop and Start Menu, and launches Nochi.

Optional parameters for `install_nochi.bat` or `setup_nochi.ps1`:

| Parameter | Description |
| --- | --- |
| `-NoLaunch` | Install environment and shortcuts without launching immediately |
| `-OfflineDir <path>` | Point to a local folder of `.whl` packages for offline installation |
| `-PythonInstallerSha256 <hash>` | Enforce an expected SHA-256 hash when downloading Python from `python.org` |
| `-EnableAutostart` | Enable start with Windows |
| `-CreateDesktopShortcut:$false` | Skip creating the Desktop shortcut |
| `-CreateStartMenuShortcut:$false` | Skip creating the Start Menu shortcut |

## Launch and Uninstall

- **Launch**: Run `launch_nochi.bat` or use the `Nochi` shortcut on your Desktop / Start Menu. The launcher resolves in priority order: `Nochi.exe` -> `dist\Nochi.exe` -> `.venv\Scripts\pythonw.exe` -> system Python with `tkinter`/`PIL`/`pystray`. If Python or dependencies are missing, it invokes `install_nochi.bat` automatically.
- **Uninstall**: Run `uninstall_nochi.bat` to stop running Nochi processes from the current directory, remove the Windows startup registry entry (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`), delete Startup/Desktop/Start Menu shortcuts, and clean up `.venv\`. Personal configuration files (`nochi_config.json`, `nochi_oauth.json`) are preserved.

## Portable `.exe` Build and Offline Setup

### Build a standalone `.exe`

Run `build_exe.bat` to package a single-file `dist\Nochi.exe` using PyInstaller (`>=6.0.0`, no Python required on the target PC). The script bootstraps `.venv\` via `install_nochi.bat -NoLaunch` and installs PyInstaller automatically if needed.

### Offline installation (air-gapped machines)

1. On an online machine, download wheel packages into a `wheels\` directory next to `setup_nochi.ps1`:
   ```bat
   pip download -r requirements.txt -d wheels
   ```
2. Copy the `Nochi` folder to the target machine and run `install_nochi.bat` (auto-detects `wheels\`) or pass `-OfflineDir <path>`.

## Optional Browser Media Bridge (`browser_bridge/`)

Windows SMTC does not expose browser queue lists or video durations for Firefox/Zen tabs. Load the optional companion extension from `browser_bridge/` to unlock live `UP NEXT` queues and accurate timeline/seek sync for SoundCloud, YouTube, YouTube Music, and Spotify Web over loopback `http://127.0.0.1:38471` (strict localhost-only CORS allowlist). See [browser_bridge/INSTALL.md](browser_bridge/INSTALL.md) for Zen/Firefox and Chrome/Edge setup steps.

## Compatibility Matrix

| Mode | Requirements | Active Components |
| --- | --- | --- |
| Desktop / Hardware Only | Windows 10/11 | Floating Dynamic Island (8px top gap, 4 rounded corners, 18 FPS equalizer), Left `MEDIA` & Right `CFG` slide-out wings, SMTC + optional Browser Bridge, `SYSTEM`, `DEVICES`, `PASS`, multi-monitor & dropdown customization |
| Standalone AI CLI / IDE | `~/.gemini`, `~/.codex/auth.json`, or `~/.claude/.credentials.json` | All Hardware features + Antigravity, Codex CLI, and Claude Code quota/status monitoring |
| T3 Code | `~/.t3/userdata/settings.json` and `statev2.sqlite` | All features above + T3 Code `providerInstances` and live agent task tracking |

## Optional OAuth Configuration (`nochi_oauth.json`)

Nochi never hardcodes OAuth credentials. To enable automatic token refresh for standalone Antigravity accounts:

1. Copy [nochi_oauth.example.json](nochi_oauth.example.json) to `nochi_oauth.json` (git-ignored).
2. Populate valid `client_id` and `client_secret` values, or set environment variables `NOCHI_OAUTH_CLIENT_ID` and `NOCHI_OAUTH_CLIENT_SECRET`.
3. Skip this step entirely if you do not use Antigravity or do not need automatic token refresh.

## Shortcuts and Controls

| Action | Behavior |
| --- | --- |
| `Alt+Shift+N` | Primary global hotkey to toggle Nochi on the monitor under the cursor |
| ``Alt+` `` | Secondary hotkey (registered automatically if unused by other apps) |
| Hover top pill | Expand Nochi on hover (toggle via `Hover` in the `CFG` wing) |
| Click outside | Auto-collapse when `Keep Open` is off |
| `Keep Open` (`CFG`) | Pin the expanded island open and show a green indicator dot in the clock pill |
| `Esc` | Close open companion wings first (or return to `HOME`), then collapse Nochi |
| System Tray Menu | Right-click tray icon: `Toggle (Alt+Shift+N)`, `Generate Password`, `Sync Quota`, `Rescan Devices`, `Start with Windows`, `Quit` |

## Privacy and Security

- **Read-only local inspection**: T3 Code's `statev2.sqlite` is opened read-only (`?mode=ro`); Codex CLI `auth.json` refreshes tokens in RAM only without modifying disk; Claude Code `.credentials.json` is read-only.
- **Zero-IO peripheral activity tracking**: `KeyboardActivityMonitor` reads Win32 Raw Input `RID_HEADER` device handles only (no keystrokes, scan codes, coordinates, or clicks; zero `CreateFileW` HID IO against 2.4G keyboard or Areson mouse dongles).
- **Protected `PASS` clipboard**: Passwords copied from `PASS` are excluded from Windows Clipboard History (`Win+V`) and automatically cleared after 45 seconds.
- **Loopback-only media bridge**: The optional browser bridge binds strictly to `127.0.0.1:38471` with a host/origin allowlist.
- **Restrict local OAuth file permissions**: If using `nochi_oauth.json`, restrict ACLs to the current Windows user:
  ```bat
  icacls nochi_oauth.json /inheritance:r /grant:r "%USERNAME%:R"
  ```
- **Zero telemetry**: No analytics or external tracking. See [SECURITY.md](SECURITY.md) for the full security policy.

## Troubleshooting

- **Hotkey conflicts**: If `Alt+Shift+N` or ``Alt+` `` is claimed by another app, close the conflicting app or use hover/click on the top pill and the System Tray menu.
- **Windows SmartScreen warning**: Unsigned `.bat` scripts or self-built `Nochi.exe` binaries may trigger SmartScreen; choose `More info` -> `Run anyway` after reviewing the local source, or build locally with `build_exe.bat`.
- **Offline installs**: Pre-populate `wheels\` next to `setup_nochi.ps1` before running `install_nochi.bat`, or pass `-OfflineDir <path>`.
- **Restricted `.venv` creation**: Launch via `install_nochi.bat` (passes `-ExecutionPolicy Bypass`); if `.venv` creation is still blocked, `setup_nochi.ps1` automatically falls back to `pip install --user`.
- **Diagnostics**: Inspect `nochi.log` in the installation folder for startup, dependency, or device logs.

## Configuration, Testing, and License

- Reference configuration (15 keys including `show_media`): [nochi_config.example.json](nochi_config.example.json) (save as `nochi_config.json` or adjust live in the `CFG` wing).
- Automated test suites:
  - `python verify_nochi.py`: 170 regression checks covering compilation, `NON_ASCII == 0`, DPI layout, multi-provider quota, security hardening, Dynamic Island companion wings, multimedia, and peripheral activity tracking.
  - `python test_media_ext.py`: Unit tests for the loopback Media Bridge server, CORS allowlist, and browser extension manifest.
- Licensed under the MIT License; see [LICENSE](LICENSE).
