# Nochi -- Architecture & Module Interface Contract

## Design Vision
An authentic **Nochi Upper-Center Floating Bar** for Windows 10 and Windows 11 (universal standalone hardware/password bar with optional local AI agent and quota telemetry):
- **Resting state**: Sleek OLED black notch anchored flush to the **top-center** bezel of the screen (`y = rcMonitor.top`, horizontally centered). Rendered with ULW per-pixel alpha (`render_nochi_bar_rgba` + `update_layered_pil_rgba`) featuring flat top flush with screen edge, rounded bottom corners, live glanceable telemetry (HW LED + CPU%/low-battery badge, center camera dot + `HH:MM` clock, right Agents RUN/DONE/WAIT/IDLE badge or dual-LED indicator).
- **Expanded state**: VSync-locked (`DwmFlush`) **top-center drop-down morph animation** driven by `ANIM_STYLES` (`fluid_spring`, `prom_silk`, `m3_expressive`, `hyper_crisp`), anchored flush at `y = rcMonitor.top` and horizontally centered. Uses Win11 DWM rounded corners (`_DWM_PANEL_R = 8`, `_DWM_TOP_HIDE = 8`) or Win10 fallback (`_panel_top_inset = 0`, `apply_top_flush_region(..., bottom_radius=12, set_dwm=False)`).
- **Universal auto-hide & modular drawer**: Works cleanly on Windows desktops with zero AI tools installed (`has_any_agent_sources() == False` hides `QUOTA` and `AGENTS` when set to `"auto"`). Users can override `show_quota`, `show_agents`, and `show_pass` in the collapsible 8-row `CFG` drawer.
- **Pure ASCII source files** (`NON_ASCII=0` in all `.py` / `.pyw` / `.ps1` / `.bat` files) to guarantee clean Windows `pythonw.exe` and shell execution without encoding issues.
- **Zero-interference peripheral battery monitor**: NEVER opens `CreateFileW`, NEVER calls `HidD_GetProductString`, NEVER writes raw HID reports to keyboard dongles (`VID_320F&PID_5088`, `VID_25A7&PID_FA19`). Tracks keyboard 2.4G activity passively via `KeyboardActivityMonitor` (Win32 Raw Input `RID_HEADER` only), detects keyboard 2.4G dongles passively via SetupDi path strings, and throttles CompX 2.4G mouse battery polling to >= 60s with cached HID path.

---

## Module Architecture & Contracts

### 1. `nochi_monitors.py`
Pure Python + ctypes Win32 backend module (NO tkinter / PIL / pystray UI imports).

**Must export:**
- Paths & constants:
  - `GEMINI_DIR`, `ANTIGRAVITY_DIR`, `BRAIN_DIR`, `CONV_DIR`, `ANN_DIR`, `VAULT_DIR`, `SLOTS_FILE`
  - `T3_USERDATA_DIR`, `T3_PROVIDERS_DIR`, `T3_STATE_DB` (`~/.t3/userdata/statev2.sqlite`)
  - `CODEX_AUTH_FILE` (`~/.codex/auth.json`)
  - `APP_DIR`: directory of `sys.executable` when `getattr(sys, "frozen", False)` is True, otherwise directory of `__file__`
  - `UI_CFG_FILE = os.path.join(APP_DIR, "nochi_config.json")`
  - `LOG_FILE = os.path.join(APP_DIR, "nochi.log")`
  - `ICON_FILE = os.path.join(APP_DIR, "nochi.ico")`
  - `RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"`
  - `RUN_KEY_NAME = "Nochi"`
- OAuth & utility functions:
  - `_load_oauth_client_config() -> tuple[str, str]` (reads `NOCHI_OAUTH_CLIENT_ID` / `NOCHI_OAUTH_CLIENT_SECRET` env vars, or `nochi_oauth.json` in `APP_DIR` / `GEMINI_DIR`; zero hardcoded secrets)
  - `log_line(msg: str) -> None` (bounded < 64KB)
  - `atomic_write_json(fpath: str, obj: dict) -> None`
  - `fmt_speed(bps: float) -> str`
  - `fmt_countdown(iso_str: str) -> str`
  - `fmt_age_short(ts: float, now: float = None) -> str`
  - `short_model_name(m: str) -> str`
  - `gen_proton_pass(length: int = 12) -> str`
  - `get_default_autostart_cmd() -> str` (`"<Nochi.exe>" --autostart` when `sys.frozen` is True, otherwise `"<pythonw.exe>" "<nochi.pyw>" --autostart`)
  - `set_autostart(enable: bool, custom_cmd: str = None) -> bool`
  - `is_autostart_enabled() -> bool`
  - `has_any_agent_sources() -> bool` (checks `T3_STATE_DB`, `_discover_agy_roots()`, Codex `state_5.sqlite`, and Claude `projects/` directory)
- Monitor classes & quota functions:
  - `SystemMonitor`:
    - `get_cpu() -> float`
    - `get_ram() -> tuple[float, float, float]` (`pct, used_gb, total_gb`)
    - `get_disk(drive="C:\\") -> tuple[float, float, float]` (`pct, used_gb, total_gb`)
    - `get_net_speed() -> tuple[float, float]` (`down_bps, up_bps`)
  - `AgentFSMonitor`:
    - `poll() -> dict` returning `{"ts", "run", "done", "wait", "idle", "sub_total", "ticker", "groups"}` across T3 Code (`statev2.sqlite` opened read-only via `?mode=ro`), Antigravity 2.0/CLI/IDE, Codex CLI, and Claude Code.
    - Tracks newly completed Antigravity turns as `"DONE"` state and provides `ack_agy_done()` / `strip_acked_agy_done(...)`.
  - `KeyboardActivityMonitor`:
    - Passive Win32 Raw Input (`_RID_HEADER = 0x10000005` only via `WM_INPUT` on a hidden message-only window) tracking keyboard activity timestamps without reading keystrokes or touching HID device handles.
  - `PeripheralBatteryMonitor`:
    - `poll() -> list[dict]` returning up to 8 dicts `{"id", "name", "full_name", "level", "charging", "connected", "transport", "priority"}`
    - **CRITICAL ZERO-LAG CONTRACT**:
      - NEVER call `CreateFileW` / `HidD_GetProductString` / `WriteFile` / `ReadFile` on `VID_320F` (GMK81) or `VID_25A7` (Akko) or any keyboard HID interface.
      - Detect `has_gmk81_24g` / `has_akko_24g` strictly from lowercase SetupDi path string; delegate keyboard activity detection to `KeyboardActivityMonitor`.
      - Cache CompX (`vid_3554`) vendor HID path (`UsagePage=0xFF02, Usage=0x0002, OutLen=17`) for 300s; query CompX battery at most once every 60s.
      - Passive BT Classic/BLE via `bthprops.cpl` + `cfgmgr32`, System Battery, XInput, Apple USB.
  - Quota functions:
    - `discover_all_accounts() -> list[dict]`
    - `check_accounts_changed(known_sigs: set) -> tuple[bool, list[dict]]`
    - `fetch_account_quota(acc_info: dict, timeout: float = 6.0) -> dict`
    - `fetch_codex_quota(acc_info: dict, timeout: float = 6.0) -> dict`
    - `fetch_claude_quota(acc_info: dict, timeout: float = 6.0) -> dict`
    - `fetch_all_quotas_concurrent(accs: list, timeout: float = 4.5) -> list`

#### T3 & Standalone Quota Discovery
Nochi checks `~/.t3/userdata/settings.json` and the relevant credential files every 3 seconds. A valid `providerInstances` map controls the T3 quota cards; Nochi honors instance and driver enable flags and uses `displayName` for card aliases. It keeps the last valid map in memory while settings are missing, unreadable, or invalid. Before loading a valid map (or on machines without T3 Code), it discovers standalone local accounts. An empty map removes T3 cards and retains standalone Antigravity vault, Codex, and Claude accounts.

- **Antigravity**: Resolves the installed T3 layout under `providers/antigravity/<sha256(instance-id)>/antigravity-acp/antigravity-oauth-token`, supports legacy/standalone profiles (`oauth_creds.json` / `vault`), and merges `aicode` + daily CloudCode quota. Token refresh uses `_load_oauth_client_config()` when configured.
- **Codex**: Uses ChatGPT OAuth usage with local `auth.json` files (`shadowHomePath`, `homePath`, `CODEX_HOME`, then `CODEX_AUTH_FILE` `~/.codex/auth.json`). Refreshes tokens in memory only and keeps the auth file read-only on disk. T3 managed-broker accounts and API-key auth are skipped.
- **Claude Code**: Reads `claudeAiOauth.accessToken` from `.credentials.json` (`homePath`, `CLAUDE_CONFIG_DIR`, then `~/.claude`) and queries the Anthropic OAuth usage endpoint for 5-hour (`cl_5h`) and 7-day (`cl_w`) windows.

`BEST` considers Antigravity accounts with a reported 5-hour bucket, excluding weekly-only Starter cards and pooled `is_starter_pool` cards. Multiple weekly-only Starter accounts (2+) are grouped into a compact `is_starter_pool` card in the UI.

---

### 2. `nochi_ui.py`
Win32 monitor/window surface helpers + PIL/Tkinter high-DPI visual engine + resting Upper-Center Notch bar (`NochiBarManager`).

**Must export:**
- Themes & Fonts:
  - `THEMES: dict[str, dict]` with `"OLED"`, `"Mono"`, `"Ice"`, `"Mint"` (all having exact keys: `bg, card, inner, border, track, btn, btn_hover, text, muted, accent, accent_fg, warn, err, nochi_bg, nochi_border`).
  - `FONT_PRESETS: dict[str, dict]` (`"Cascadia"`, `"Segoe"`, `"Verdana"`, `"Arial"` -> `{"ui": ..., "mono": ...}`).
- Win32 Monitor & Window helpers (64-bit safe prototypes):
  - `u32`, `k32`, `dwmapi`, `gdi32`
  - `HWND_TOPMOST`, `SWP_NOSIZE`, `SWP_NOMOVE`, `SWP_NOZORDER`, `SWP_NOACTIVATE`, `SWP_FRAMECHANGED`, `SWP_SHOWWINDOW`
  - `get_current_desktop_name() -> str`
  - `acquire_single_instance(mutex_base: str, event_base: str)` -> `(mutex, evt)` or `None`
  - `is_screen_capture_or_drag_active() -> bool`
  - `get_top_hwnd(tk_win) -> int`
  - `apply_toolwindow_style(hwnd: int) -> None`
  - `update_layered_pil_rgba(hwnd: int, rgba_img: PIL.Image.Image, x: int, y: int, const_alpha: int = 255) -> bool` (ULW per-pixel alpha via `UpdateLayeredWindow`)
  - `is_win11() -> bool`
  - `apply_win11_dwm(hwnd: int, border_hex: str = None, rounded: bool = True, corner_pref: int = 2) -> None`
  - `apply_top_flush_region(hwnd: int, w: int, h: int, bottom_radius: int = 18, set_dwm: bool = True, redraw: bool = True) -> None`
  - `get_all_monitors_full() -> list[dict]` returning `{"monitor": (ml, mt, mr, mb), "work": (wl, wt, wr, wb), "is_primary": bool}`
  - `has_monitor_above(mon_dict: dict, all_mons: list[dict] = None) -> bool`
  - `get_cursor_pos() -> tuple[int, int]`
  - `get_cursor_monitor_full() -> dict`
  - `get_hwnd_rect(hwnd: int) -> tuple[int, int, int, int] | None`
- PIL / PhotoImage graphics helpers (cached & supersampled):
  - `hex_to_rgb(hex_color: str)` / `hex_to_colorref(hex_color: str)`
  - `create_tray_image(size: int = 64) -> PIL.Image.Image`
  - `ensure_app_icon(icon_path: str) -> str | None`
  - `get_ring_photo(pct_int, size, stroke, bg_hex, track_hex, fg_hex)`
  - `get_rrect_corners(r, bg_hex, fill_hex, outline_hex)`
  - `get_rrect_photo(w, h, r, bg_hex, fill_hex, outline_hex)`
  - `get_dot_photo(diameter, bg_hex, fill_hex, outline_hex)`
  - `get_led_photo(size, bg_hex, core_hex, glow_strength=0.0)`
  - `get_nochi_bar_photo(w, h, bottom_r, ear_w, outer_key_hex, fill_hex, border_hex, hovered=False)`
  - `render_nochi_bar_rgba(...) -> PIL.Image.Image` (4x supersampled BICUBIC shapes/LEDs + 1x FreeType text with strict alpha = 0 outside rounded bottom corners)
  - Provider logo helpers: `get_agy_logo_photo(size, bg_hex)`, `get_codex_logo_photo(size, bg_hex)`, `get_claude_logo_photo(size, bg_hex)`
- `NochiBarManager`:
  - Manages the resting upper-center Nochi layered window(s) across monitors via `WS_EX_LAYERED` + `update_layered_pil_rgba`.
  - Supports single-LED status (`RUN`, `DONE`, `WAIT`, `IDLE`) and **DONE 2-LED** simultaneous indicator when `(run_cnt > 0 or wait_cnt > 0) and done_cnt > 0` (renders two side-by-side glowing LEDs on the right wing without overlapping text).
  - Methods: `rebuild()`, `update_data(sys_data, agents_data, devices_data, pulse_phase)`, `show()`, `hide()`, `keep_topmost()`, `get_nochi_rect(mon_dict)`, `destroy()`.

---

### 3. `nochi.pyw`
Main application entry point combining `nochi_monitors.py` and `nochi_ui.py`.

- **Frozen & dependency guard**: Resolves `_APP_DIR` using `sys.executable` when `getattr(sys, "frozen", False)` is True; otherwise uses `__file__`. Reports missing `tkinter` / `pillow` cleanly to `nochi.log` and `MessageBoxW`.
- **DPI awareness & high-precision timer**: `SetProcessDpiAwareness(2)` + `winmm.timeBeginPeriod(1)` before window creation.
- **Single-instance guard**: `Local\NochiMutex`, `Local\NochiToggleEvt`.
- **VSync-locked Top-Center Drop-Down Morph Animation**:
  - `ANIM_STYLES` registry (`fluid_spring`, `prom_silk`, `m3_expressive`, `hyper_crisp`) driven by `_run_morph_loop` locked to `dwmapi.DwmFlush()`.
  - On Win11 (`is_win11() == True`): uses `_DWM_PANEL_R = 8` and `_DWM_TOP_HIDE = 8` with `apply_win11_dwm` for native anti-aliased rounded bottom corners tucked flush against `rcMonitor.top`.
  - On Win10 (`is_win11() == False`): sets `_panel_top_inset = 0` and falls back to `apply_top_flush_region(..., bottom_radius=12, set_dwm=False)`.
- **Expanded Dynamic Island UI Layout** (`panel_w` default `560`, min `480`, max `900`):
  - Top Header Bar (camera dot + live `HH:MM`, `DN/UP` network speed, `CFG`, `PIN`, `^` collapse).
  - Collapsible 8-row `CFG` drawer (`SETTINGS` header with `Quit App`):
    1. `SYSTEM`: `Displays: All/Primary`, `Hover: ON/OFF`, `Startup: ON/OFF`
    2. `WIDTH`: `Compact (500)`, `Standard (560)`, `Wide (760)`
    3. `THEME`: `OLED`, `Mono`, `Ice`, `Mint`
    4. `FONT`: `Cascadia`, `Segoe UI`, `Verdana`, `Arial`
    5. `MOTION`: `Spring`, `Silk`, `Emphasized`, `Crisp`
    6. `DEV POLL`: `Auto` (`0`), `60s`, `300s`, `600s`
    7. `MODULES`: `Quota: Auto/ON/OFF`, `Agents: Auto/ON/OFF`, `Pass: ON/OFF`
    8. `OPACITY`: slider (60% - 100%)
  - Section 1 `SYSTEM`: CPU / RAM / C: supersampled rings.
  - Section 2 `DEVICES`: Peripheral battery strip (`PeripheralBatteryMonitor` + `KeyboardActivityMonitor` + `WM_DEVICECHANGE` / `WM_POWERBROADCAST`).
  - Section 3 `QUOTA`: Multi-provider quota cards (Antigravity, Codex, Claude Code, `is_starter_pool` combined Starter pool, `BEST` badge, `NEW` badge, `SYNC` trigger, scrollable viewport). Hidden automatically when `show_quota == "auto"` and no accounts are discovered.
  - Section 4 `PASS`: Proton password generator (`12`/`16`/`20`, `GEN`, 3 history slots, clipboard copy). Controlled by `show_pass`.
  - Section 5 `AGENTS`: Collapsible/scrollable session monitor (`RUN`/`DONE`/`WAIT`/`IDLE`). Hidden automatically when `show_agents == "auto"` and `has_any_agent_sources()` is False (or `auto_hide` applies).
- **Dual Global Hotkeys**: `Alt+Shift+N` (primary) and `Alt+\`` (secondary).
- **Outside-click auto-dismiss & System Tray**: Physical cursor outside-click dismissal when unpinned, plus `pystray` menu (`Toggle (Alt+Shift+N)`, `Generate Password`, `Sync Quota`, `Rescan Devices`, `Start with Windows`, `Quit`).

---

### 4. Installer, Packaging & Verification (`setup_nochi.ps1`, `.bat`, `verify_nochi.py`)
- `install_nochi.bat` -> `setup_nochi.ps1`: 1-click user-scope bootstrapper (no Admin required). Searches Python >= 3.10 + `tkinter` (skipping `WindowsApps`), installs Python 3.12 via `winget --source winget` or HTTPS TLS 1.2 download to a randomized `%TEMP%\nochi-py-<guid>.exe` validated by `Get-AuthenticodeSignature` (`Status -eq 'Valid'` and `CN=Python Software Foundation`) and optional `-PythonInstallerSha256`, creates `.venv` (with reparse-point guard before recursive deletion and `--user` fallback), installs `requirements.txt` (`pillow>=11.0.0`, `pystray>=0.19.5`) online or offline (`wheels\` / `-OfflineDir`), generates `nochi.ico`, creates shortcuts, and launches Nochi.
- `launch_nochi.bat`: `DisableDelayedExpansion` safe directory resolution (`APP_DIR`), priority chain `Nochi.exe` -> `dist\Nochi.exe` -> `.venv\Scripts\pythonw.exe` -> system Python (`:check_py` subroutine without pipe subshell) -> fallback to `install_nochi.bat`.
- `build_exe.bat`: Builds standalone single-file `dist\Nochi.exe` via PyInstaller (`"pyinstaller>=6.0.0"`).
- `uninstall_nochi.bat`: Stops only Nochi processes belonging to the current install directory (`%~dp0`), removes `HKCU\...\Run` entries, Startup/Desktop/Start Menu shortcuts, and `.venv\`, preserving `nochi_config.json` and `nochi_oauth.json`.
- `verify_nochi.py`: Automated verification suite covering `py_compile`, `NON_ASCII == 0`, `launch_nochi.bat` checks, `ARCHITECTURE.md` symbol contracts, singleton mutex/event isolation, 64-bit Win32 hotkey prototypes, autostart command resolution, headless `NochiApp` lifecycle, and universal standalone / Win10 fallback / 4-clock quota / installer checks.
