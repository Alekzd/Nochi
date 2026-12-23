# verify_nochi.py -- Nochi QA & Integration Test Suite (agy4)
# NON_ASCII = 0  (all source bytes are 7-bit ASCII)

NON_ASCII = 0

import ctypes
from ctypes import wintypes
import importlib
import inspect
import os
import py_compile
import sys
import tempfile
import threading
import time
import traceback

# ---------------------------------------------------------------------------
# 0. Test infrastructure
# ---------------------------------------------------------------------------

PASS = "PASS"
FAIL = "FAIL"

_results = []

def report(label, ok, detail=""):
    status = PASS if ok else FAIL
    _results.append((status, label, detail))
    mark = "[PASS]" if ok else "[FAIL]"
    if detail:
        print("%s %s -- %s" % (mark, label, detail))
    else:
        print("%s %s" % (mark, label))

def section(title):
    print("")
    print("=" * 60)
    print("  " + title)
    print("=" * 60)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PYTHON   = sys.executable

MONITORSFILE     = os.path.join(_THIS_DIR, "nochi_monitors.py")
NOCHI_UI_FILE    = os.path.join(_THIS_DIR, "nochi_ui.py")
APP_FILE         = os.path.join(_THIS_DIR, "nochi.pyw")
VERIFY_FILE      = os.path.abspath(__file__)
BAT_FILE         = os.path.join(_THIS_DIR, "launch_nochi.bat")

# Insert app dir so we can import the modules
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

# ---------------------------------------------------------------------------
# 1. PY_COMPILE + NON_ASCII CHECK
# ---------------------------------------------------------------------------
section("1. py_compile + NON_ASCII = 0 checks")

def _check_compile_ascii(fpath, label):
    # py_compile
    try:
        py_compile.compile(fpath, doraise=True)
        compile_ok = True
    except py_compile.PyCompileError as e:
        report(label + " py_compile", False, str(e))
        return
    report(label + " py_compile", True)

    # NON_ASCII = 0 check: all bytes must be 7-bit ASCII
    try:
        raw = open(fpath, "rb").read()
        bad = [b for b in raw if b > 127]
        ascii_ok = (len(bad) == 0)
        report(label + " NON_ASCII==0", ascii_ok,
               ("" if ascii_ok else "found %d non-ASCII byte(s)" % len(bad)))
    except Exception as e:
        report(label + " NON_ASCII==0", False, str(e))

for fpath, label in [
    (MONITORSFILE,  "nochi_monitors.py"),
    (NOCHI_UI_FILE, "nochi_ui.py"),
    (APP_FILE,      "nochi.pyw"),
    (VERIFY_FILE,   "verify_nochi.py"),
]:
    _check_compile_ascii(fpath, label)

# ---------------------------------------------------------------------------
# 2. BAT FILE CHECK
# ---------------------------------------------------------------------------
section("2. launch_nochi.bat validity")

bat_exists = os.path.isfile(BAT_FILE)
report("bat exists", bat_exists)
if bat_exists:
    bat_text = open(BAT_FILE, "r", errors="replace").read()
    bat_has_pythonw = "pythonw.exe" in bat_text.lower()
    bat_has_script  = "nochi.pyw" in bat_text
    # Find the pythonw.exe path referenced in the bat
    import re as _re
    import shutil as _shutil
    _m = _re.search(r'"?((?:[A-Za-z]:|%[A-Za-z0-9_]+%)[^"\r\n]*pythonw\.exe)"?', bat_text, _re.IGNORECASE)
    if _m:
        pythonw_path = os.path.expandvars(_m.group(1))
        pythonw_exists = os.path.isfile(pythonw_path)
    elif bat_has_pythonw:
        pythonw_path = _shutil.which("pythonw.exe") or "(not in PATH)"
        pythonw_exists = os.path.isfile(pythonw_path)
    else:
        pythonw_path   = "(not found in bat)"
        pythonw_exists = False
    report("bat references pythonw.exe", bat_has_pythonw)
    report("bat references nochi.pyw", bat_has_script)
    report("pythonw.exe from bat exists on disk", pythonw_exists,
           pythonw_path if not pythonw_exists else "")

# ---------------------------------------------------------------------------
# 3. ARCHITECTURE.md CONTRACT -- exported symbols
# ---------------------------------------------------------------------------
section("3. ARCHITECTURE.md contract check")

# -- imports -- (suppress pystray so we can import in a headless test env)
try:
    import nochi_monitors as _mon
    mon_import_ok = True
except Exception as e:
    mon_import_ok = False
    report("nochi_monitors import", False, str(e))

try:
    import nochi_ui as _nui
    nui_import_ok = True
except Exception as e:
    nui_import_ok = False
    report("nochi_ui import", False, str(e))

report("nochi_monitors import", mon_import_ok)
report("nochi_ui import", nui_import_ok)

# nochi_monitors.py required symbols
MONITORS_SYMBOLS = [
    # paths & constants
    "GEMINI_DIR", "ANTIGRAVITY_DIR", "BRAIN_DIR", "CONV_DIR", "ANN_DIR",
    "VAULT_DIR", "SLOTS_FILE", "T3_PROVIDERS_DIR",
    "APP_DIR", "UI_CFG_FILE", "LOG_FILE", "ICON_FILE",
    "RUN_KEY_PATH", "RUN_KEY_NAME",
    # utility functions
    "log_line", "atomic_write_json", "fmt_speed", "fmt_countdown",
    "fmt_age_short", "short_model_name", "gen_proton_pass",
    "get_default_autostart_cmd", "set_autostart", "is_autostart_enabled",
    # classes
    "SystemMonitor", "AgentFSMonitor", "PeripheralBatteryMonitor",
    "discover_all_accounts", "check_accounts_changed", "fetch_account_quota",
]

if mon_import_ok:
    for sym in MONITORS_SYMBOLS:
        ok = hasattr(_mon, sym)
        report("nochi_monitors." + sym, ok)

# nochi_monitors.SystemMonitor methods
SYS_MON_METHODS = ["get_cpu", "get_ram", "get_disk", "get_net_speed"]
if mon_import_ok:
    sm_cls = getattr(_mon, "SystemMonitor", None)
    for meth in SYS_MON_METHODS:
        ok = sm_cls is not None and hasattr(sm_cls, meth)
        report("SystemMonitor." + meth, ok)

# nochi_monitors.AgentFSMonitor.poll
if mon_import_ok:
    af_cls = getattr(_mon, "AgentFSMonitor", None)
    report("AgentFSMonitor.poll", af_cls is not None and hasattr(af_cls, "poll"))

# nochi_monitors.PeripheralBatteryMonitor.poll
if mon_import_ok:
    pb_cls = getattr(_mon, "PeripheralBatteryMonitor", None)
    report("PeripheralBatteryMonitor.poll", pb_cls is not None and hasattr(pb_cls, "poll"))

# nochi_ui.py required symbols
NOCHI_UI_SYMBOLS = [
    # dicts
    "THEMES", "FONT_PRESETS",
    # DLL handles
    "u32", "k32", "dwmapi", "gdi32",
    # constants
    "HWND_TOPMOST", "SWP_NOSIZE", "SWP_NOMOVE", "SWP_NOZORDER",
    "SWP_NOACTIVATE", "SWP_FRAMECHANGED", "SWP_SHOWWINDOW",
    # functions
    "get_current_desktop_name", "acquire_single_instance",
    "get_top_hwnd", "apply_toolwindow_style", "apply_win11_dwm",
    "apply_top_flush_region", "get_all_monitors_full",
    "get_cursor_pos", "get_cursor_monitor_full", "get_hwnd_rect",
    "hex_to_rgb", "hex_to_colorref",
    "create_tray_image", "ensure_app_icon",
    "get_ring_photo", "get_rrect_corners", "get_rrect_photo",
    "get_dot_photo", "get_led_photo", "get_nochi_bar_photo",
    "is_screen_capture_or_drag_active",
    # class
    "NochiBarManager",
]

if nui_import_ok:
    for sym in NOCHI_UI_SYMBOLS:
        ok = hasattr(_nui, sym)
        report("nochi_ui." + sym, ok)

# THEMES keys check
if nui_import_ok and hasattr(_nui, "THEMES"):
    required_themes = ["OLED", "Mono", "Ice", "Mint"]
    required_theme_keys = [
        "bg", "card", "inner", "border", "track", "btn", "btn_hover",
        "text", "muted", "accent", "accent_fg", "warn", "err",
        "nochi_bg", "nochi_border",
    ]
    for tname in required_themes:
        t = _nui.THEMES.get(tname)
        t_ok = t is not None and all(k in t for k in required_theme_keys)
        report("THEMES[%s] complete" % tname, t_ok,
               ("" if t_ok else "missing: " + str([k for k in required_theme_keys if t and k not in t])))

# FONT_PRESETS check
if nui_import_ok and hasattr(_nui, "FONT_PRESETS"):
    for fname in ["Cascadia", "Segoe", "Verdana", "Arial"]:
        fp = _nui.FONT_PRESETS.get(fname)
        fp_ok = fp is not None and "ui" in fp and "mono" in fp
        report("FONT_PRESETS[%s] has ui+mono" % fname, fp_ok)

# NochiBarManager methods
NBM_METHODS = ["rebuild", "update_data", "show", "hide",
               "keep_topmost", "get_nochi_rect", "destroy"]
if nui_import_ok:
    nbm_cls = getattr(_nui, "NochiBarManager", None)
    for meth in NBM_METHODS:
        ok = nbm_cls is not None and hasattr(nbm_cls, meth)
        report("NochiBarManager." + meth, ok)

# ---------------------------------------------------------------------------
# 4. SINGLETON MUTEX & EVENT ISOLATION
# ---------------------------------------------------------------------------
section("4. Singleton mutex/event isolation & RUN_KEY_NAME safety")

LEGACY_MUTEX = r"Local\AgyMonitorFlyoutMutex"
LEGACY_EVENT = r"Local\AgyMonitorFlyoutToggleEvt"
LEGACY_RUN_KEY = "AGY_Monitor_Taskbar"

if mon_import_ok and nui_import_ok:
    # import app module to read the constants (but don't execute main)
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("_app_check", APP_FILE)
    # We can't load nochi.pyw directly via importlib without side effects.
    # Instead, read the constants directly by grepping the source text.
    app_src = open(APP_FILE, "r", errors="replace").read()

    import re as _re2
    _m_mutex = _re2.search(r'SINGLETON_MUTEX_BASE\s*=\s*r?"([^"]+)"', app_src)
    _m_event = _re2.search(r'TOGGLE_EVENT_BASE\s*=\s*r?"([^"]+)"', app_src)
    _m_runkey = _re2.search(r'RUN_KEY_NAME\s*=\s*"([^"]+)"', open(MONITORSFILE).read())

    sing_mutex = _m_mutex.group(1) if _m_mutex else ""
    toggle_evt = _m_event.group(1) if _m_event else ""
    run_key    = _m_runkey.group(1) if _m_runkey else ""

    mutex_no_collision = (sing_mutex != LEGACY_MUTEX)
    event_no_collision = (toggle_evt != LEGACY_EVENT)
    runkey_no_collision = (run_key != LEGACY_RUN_KEY)

    report("SINGLETON_MUTEX_BASE != legacy mutex",  mutex_no_collision,
           ("%r" % sing_mutex) if not mutex_no_collision else sing_mutex)
    report("TOGGLE_EVENT_BASE != legacy event",     event_no_collision,
           ("%r" % toggle_evt) if not event_no_collision else toggle_evt)
    report("RUN_KEY_NAME != legacy AGY_Monitor_Taskbar", runkey_no_collision,
           ("%r" % run_key) if not runkey_no_collision else run_key)
    # Also verify new names are what ARCHITECTURE.md expects
    report("SINGLETON_MUTEX_BASE is Local\\NochiMutex",
           sing_mutex == r"Local\NochiMutex", sing_mutex)
    report("TOGGLE_EVENT_BASE is Local\\NochiToggleEvt",
           toggle_evt == r"Local\NochiToggleEvt", toggle_evt)
    report("RUN_KEY_NAME is Nochi",
           run_key == "Nochi", run_key)

# ---------------------------------------------------------------------------
# 5. HOTKEY & WIN32 PROTOTYPE CHECK (64-bit safe argtypes + restype)
# ---------------------------------------------------------------------------
section("5. Hotkey & Win32 prototype 64-bit safety")

if nui_import_ok:
    u32 = _nui.u32
    k32 = _nui.k32

    def _chk_proto(dll_obj, fn_name, expected_argtypes, expected_restype, label):
        try:
            fn = getattr(dll_obj, fn_name)
        except AttributeError:
            report(label, False, "attribute not found")
            return
        at = getattr(fn, "argtypes", None)
        rt = getattr(fn, "restype",  None)
        ok = (at is not None and rt is not None)
        report(label + " has argtypes+restype", ok,
               ("" if ok else "argtypes=%r restype=%r" % (at, rt)))

    # u32.RegisterHotKey
    _chk_proto(u32, "RegisterHotKey",
               [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT],
               wintypes.BOOL,
               "u32.RegisterHotKey")

    # u32.UnregisterHotKey
    _chk_proto(u32, "UnregisterHotKey",
               [wintypes.HWND, ctypes.c_int],
               wintypes.BOOL,
               "u32.UnregisterHotKey")

    # u32.GetMessageW
    _chk_proto(u32, "GetMessageW",
               [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT],
               ctypes.c_int,
               "u32.GetMessageW")

    # u32.PostThreadMessageW
    _chk_proto(u32, "PostThreadMessageW",
               [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
               wintypes.BOOL,
               "u32.PostThreadMessageW")

    # k32.WaitForSingleObject
    _chk_proto(k32, "WaitForSingleObject",
               [wintypes.HANDLE, wintypes.DWORD],
               wintypes.DWORD,
               "k32.WaitForSingleObject")

# ---------------------------------------------------------------------------
# 6. AUTOSTART COMMAND CHECK
# ---------------------------------------------------------------------------
section("6. get_default_autostart_cmd() check")

if mon_import_ok:
    try:
        cmd = _mon.get_default_autostart_cmd()
        has_pythonw = "pythonw.exe" in cmd.lower()
        has_script  = "nochi.pyw" in cmd
        has_flag    = "--autostart" in cmd
        report("autostart_cmd contains pythonw.exe",    has_pythonw,  cmd[:120])
        report("autostart_cmd contains nochi.pyw", has_script, cmd[:120])
        report("autostart_cmd contains --autostart",    has_flag,     cmd[:120])
    except Exception as e:
        report("get_default_autostart_cmd()", False, str(e))

# ---------------------------------------------------------------------------
# 7. END-TO-END HEADLESS LIFECYCLE TEST
# ---------------------------------------------------------------------------
section("7. Headless lifecycle: NochiApp instantiation + render + quit")

_lifecycle_ok  = False
_lifecycle_msg = ""

def _run_lifecycle():
    global _lifecycle_ok, _lifecycle_msg
    exc_log = []
    try:
        # We must run Tkinter on the MAIN thread only; this function IS called
        # from __main__, so it is safe.

        # Temporarily suppress pystray so tray thread doesn't start
        import unittest.mock as _mock

        # Patch pystray so _start_tray is a no-op
        import types as _types

        # Build a fake pystray module
        _fake_pystray = _types.ModuleType("pystray")
        class _FakeIcon:
            def __init__(self, *a, **kw): pass
            def run_detached(self): pass
            def stop(self): pass
        _fake_pystray.Icon = _FakeIcon
        class _FakeMenu:
            SEPARATOR = "- - - -"
            def __init__(self, *a, **kw): pass
        _fake_pystray.Menu = _FakeMenu
        _fake_pystray.MenuItem = lambda *a, **kw: None

        import sys as _sys
        orig_pystray = _sys.modules.get("pystray")
        _sys.modules["pystray"] = _fake_pystray

        # Also patch PIL.ImageTk to avoid display issues in headless scenario
        # (we still have Tk available via display)
        try:
            # Import app module -- use importlib to get a fresh handle
            import importlib.util as _ilu2
            _spec2 = _ilu2.spec_from_file_location(
                "_agy_app_test",
                APP_FILE,
            )
            _mod = _ilu2.module_from_spec(_spec2)
            _spec2.loader.exec_module(_mod)
        finally:
            if orig_pystray is not None:
                _sys.modules["pystray"] = orig_pystray
            else:
                _sys.modules.pop("pystray", None)

        NochiApp = _mod.NochiApp

        # --- Instantiate (toggle_evt=None to skip event usage) ---
        try:
            app = NochiApp(toggle_evt=None)
        except Exception as e:
            exc_log.append("__init__ exception: " + traceback.format_exc())
            _lifecycle_msg = "; ".join(exc_log)
            return

        # --- Verify NochiBarManager builds windows at y = mon["monitor"][1] + _ISLAND_TOP_GAP ---
        try:
            mons_full = _nui.get_all_monitors_full()
            nochi_ok = True
            for mon in mons_full:
                mt = mon["monitor"][1]  # monitor top
                ml, _, mr, _ = mon["monitor"][0], mon["monitor"][1], mon["monitor"][2], mon["monitor"][3]
                # get_nochi_rect should return y == mt + _ISLAND_TOP_GAP
                expected_y = mt + _nui._ISLAND_TOP_GAP
                nx, ny, nw, nh = app.nochi_mgr.get_nochi_rect(mon)
                if ny != expected_y:
                    nochi_ok = False
                    exc_log.append("nochi y=%d != expected=%d" % (ny, expected_y))
                # Horizontal center: x should equal ml + (mr-ml-nw)//2
                expected_x = ml + (mr - ml - nw) // 2
                if nx != expected_x:
                    nochi_ok = False
                    exc_log.append("nochi x=%d != expected=%d" % (nx, expected_x))
            report("nochi_mgr: windows at y=mon['monitor'][1]+_ISLAND_TOP_GAP centered", nochi_ok,
                   "; ".join(exc_log) if exc_log else "")
        except Exception:
            report("nochi_mgr position check", False, traceback.format_exc()[:200])

        # --- Test _render() ---
        try:
            app._render()
            report("_render() no exception", True)
        except Exception as e:
            report("_render() no exception", False, str(e)[:200])

        # --- Test expand_from_nochi() ---
        try:
            # expand_from_nochi starts animation; we just call it, it uses root.after
            if mons_full:
                app.expand_from_nochi(mons_full[0])
            # Process a few pending events to let the animation step fire
            for _ in range(5):
                try:
                    app.root.update()
                except Exception:
                    break
            report("expand_from_nochi() no exception", True)
        except Exception as e:
            report("expand_from_nochi() no exception", False, str(e)[:200])

        # --- Test collapse_to_nochi() ---
        try:
            # Force _is_open and _animating to states that allow collapse
            app._animating = False
            app._is_open   = True
            app.collapse_to_nochi()
            # Process a few events
            for _ in range(5):
                try:
                    app.root.update()
                except Exception:
                    break
            report("collapse_to_nochi() no exception", True)
        except Exception as e:
            report("collapse_to_nochi() no exception", False, str(e)[:200])

        # --- Test _quit() ---
        try:
            app._quit()
            report("_quit() no exception", True)
        except Exception as e:
            report("_quit() no exception", False, str(e)[:200])

        _lifecycle_ok  = True
        _lifecycle_msg = "lifecycle complete"

    except Exception:
        exc_log.append(traceback.format_exc())
        _lifecycle_msg = "; ".join(exc_log)

_run_lifecycle()
if not _lifecycle_ok:
    report("lifecycle overall", False, _lifecycle_msg[:300])

# ---------------------------------------------------------------------------
# 8. UPGRADE SPECIFICATION CHECKS (Hover, Pruned Header, Adaptive Bat, T3, 4-Clock Quota)
# ---------------------------------------------------------------------------
section("8. Upgrade specification checks (Hover, Header, Adaptive Bat, T3, 4-Clock Quota)")

# 8.1 T3 Code database constants
report("nochi_monitors.T3_STATE_DB defined", hasattr(_mon, "T3_STATE_DB") and "statev2.sqlite" in _mon.T3_STATE_DB)
report("nochi_monitors.T3_USERDATA_DIR defined", hasattr(_mon, "T3_USERDATA_DIR") and ".t3" in _mon.T3_USERDATA_DIR)

# 8.2 AgentFSMonitor T3 run polling
afm = _mon.AgentFSMonitor()
report("AgentFSMonitor has _poll_t3_runs", hasattr(afm, "_poll_t3_runs"))
try:
    t3_res = afm._poll_t3_runs(time.time())
    report("_poll_t3_runs returns list", isinstance(t3_res, list))
except Exception as e:
    report("_poll_t3_runs execution", False, str(e))

# 8.3 PeripheralBatteryMonitor connected-only filter
pbm = _mon.PeripheralBatteryMonitor()
try:
    dev_list = pbm.poll()
    all_conn = all(d.get("connected") is True for d in dev_list)
    report("PeripheralBatteryMonitor returns strictly connected devices", all_conn)
except Exception as e:
    report("PeripheralBatteryMonitor poll", False, str(e))

# 8.4 Hover dwell time & default setting
report("nochi_ui._HOVER_DWELL_MS == 120", getattr(_nui, "_HOVER_DWELL_MS", None) == 120)
_app_mod = sys.modules.get("_agy_app_test")
hover_def = getattr(_app_mod, "_DEFAULT_HOVER_OPEN", None) if _app_mod else ("_DEFAULT_HOVER_OPEN = True" in app_src)
report("nochi._DEFAULT_HOVER_OPEN is True", hover_def is True)

# 8.5 Static NOCHI text removed from header
app_src = open(APP_FILE, "r", encoding="ascii").read()
report("Header does not render static 'NOCHI'", 'text="NOCHI"' not in app_src)
report("Header contains network indicator", '("download", dn_s)' in app_src and '("upload", up_s)' in app_src)

# 8.6 4-Clock Quota labels exist in app source
report("4-Clock Quota has AGY-W", '"AGY-W"' in app_src)
report("4-Clock Quota has AGY-D", '"AGY-D"' in app_src)
report("4-Clock Quota has CLD-W", '"CLD-W"' in app_src)
report("4-Clock Quota has CLD-D", '"CLD-D"' in app_src)

# 8.7 Adaptive battery fill in app source
report("Adaptive battery uses 1..4 connected devs", 'devs = [d for d in self.devices_data if d.get("connected")][:4]' in app_src)

# 8.8 Laptop battery excluded from peripheral battery poll
mon_src = open(MONITORSFILE, "r", encoding="ascii").read()
report("PeripheralBatteryMonitor excludes laptop battery", "self._poll_system_battery()" not in mon_src)

# 8.9 High-refresh delta-time quartic ease-out animation for 100Hz+
report("Animation uses quartic ease-out delta time", "1.0 - (1.0 - progress) ** 4" in app_src)

# 8.10 Hover peek vs Click focus engagement
report("Hover peek vs Click focus uses _engaged", "self._engaged" in app_src and "_cursor_leave_ts" in app_src)

# 8.11 Agents section default expanded
report("Agents default expanded is True", "self._agents_expanded = True" in app_src)

# 8.12 Accurate run time parsing from SQLite ISO timestamps
report("T3 run time parses requested_at and started_at", "requested_at" in mon_src and "started_at" in mon_src and "_parse_iso" in mon_src)

# 8.13 Panel width compact 560
report("Panel width default is 560", any("_DEFAULT_PANEL_W" in l and "560" in l for l in app_src.splitlines()))

# 8.14 Win32 multimedia 1ms timer enabled for 100Hz+
nui_src = open(NOCHI_UI_FILE, "r", encoding="ascii").read()
report("Win32 multimedia 1ms timer enabled for 100Hz+", "winmm.timeBeginPeriod(1)" in app_src and "winmm.timeBeginPeriod(1)" in nui_src)

# 8.15 Screen capture / drag hover suppression guard
try:
    _cap_fn = getattr(_nui, "is_screen_capture_or_drag_active", None)
    _cap_ret = _cap_fn() if callable(_cap_fn) else None
    _cap_procs_ok = (
        "screenclippinghost.exe" in getattr(_nui, "_CAPTURE_OVERLAY_PROCS", ())
        and "snippingtool.exe" in getattr(_nui, "_CAPTURE_FG_PROCS", ())
    )
    _cap_wired = (
        "is_screen_capture_or_drag_active()" in nui_src
        and "is_screen_capture_or_drag_active()" in app_src
        and "not engaged and is_screen_capture_or_drag_active()" in app_src
    )
    report("Screen capture / drag suppression guard", isinstance(_cap_ret, bool) and _cap_procs_ok and _cap_wired)
except Exception as e:
    report("Screen capture / drag suppression guard", False, str(e))

# 8.16 Disconnected 2.4G keyboard no-phantom battery filter
try:
    _pbm_mock = _mon.PeripheralBatteryMonitor()
    _pbm_mock._poll_hid_dongles = lambda now: ([], True, True)
    _pbm_mock._poll_bluetooth = lambda: [
        {"name": "GMK81", "type": "kb", "level": 93, "connected": False, "transport": "OFF"},
    ]
    _pbm_mock._poll_xinput = lambda: []
    _pbm_mock._poll_apple_usb = lambda: []
    _mock_devs = _pbm_mock.poll()
    _throttle_ok = "(now - self._compx_poll_ts) >= 25.0" in mon_src
    report("No phantom GMK81 when BT disconnected despite 2.4G dongle", _mock_devs == [] and _throttle_ok,
           "" if (_mock_devs == [] and _throttle_ok) else f"devs={_mock_devs!r}")
except Exception as e:
    report("No phantom GMK81 when BT disconnected despite 2.4G dongle", False, str(e))

# 8.17 Account discovery T3 fallback, JWT email decode & hot-sync change detection
try:
    import base64 as _b64
    import json as _json
    with tempfile.TemporaryDirectory() as _td:
        _sl = os.path.join(_td, "slots.json")
        _vd = os.path.join(_td, "vault")
        _t3p = os.path.join(_td, "t3_providers")
        _t3tok_dir = os.path.join(_t3p, "antigravity", "prof1", "antigravity-acp")
        _t3tok_dir2 = os.path.join(_t3p, "antigravity-2", "prof2", "antigravity-acp")
        os.makedirs(_vd, exist_ok=True)
        os.makedirs(_t3tok_dir, exist_ok=True)
        os.makedirs(_t3tok_dir2, exist_ok=True)
        with open(_sl, "w", encoding="utf-8") as _f:
            _json.dump({"1": "a@example.com", "5": "t3only@example.com"}, _f)
        with open(os.path.join(_vd, "slot_1.dat"), "w", encoding="utf-8") as _f:
            _json.dump({"id_token_email": "a@example.com", "token": {"refresh_token": "rt1"}}, _f)
        _jwt_payload = _b64.urlsafe_b64encode(b'{"email":"jwtuser@example.com"}').decode("ascii").rstrip("=")
        with open(os.path.join(_vd, "acc_jwt.dat"), "w", encoding="utf-8") as _f:
            _json.dump({"token": {"refresh_token": "rt_jwt", "id_token": f"eyJhbGciOiJub25lIn0.{_jwt_payload}.sig"}}, _f)
        _t3_f1 = os.path.join(_t3tok_dir, "antigravity-oauth-token")
        _t3_f2 = os.path.join(_t3tok_dir2, "antigravity-oauth-token")
        with open(_t3_f1, "w", encoding="utf-8") as _f:
            _json.dump({"id_token_email": "t3only@example.com", "token": {"refresh_token": "rt5"}}, _f)
        with open(_t3_f2, "w", encoding="utf-8") as _f:
            _json.dump({"id_token_email": "extra_t3@example.com", "token": {"refresh_token": "rt_ex"}}, _f)

        _orig_sl, _orig_vd, _orig_t3 = _mon.SLOTS_FILE, _mon.VAULT_DIR, _mon.T3_PROVIDERS_DIR
        with _mon._SLOTS_STAT_LOCK:
            _orig_cache = dict(_mon._SLOTS_STAT_CACHE)
        try:
            _mon.SLOTS_FILE = _sl
            _mon.VAULT_DIR = _vd
            _mon.T3_PROVIDERS_DIR = _t3p
            _accs = _mon.discover_all_accounts()
            _by_em = {a["email"]: a for a in _accs}
            _ok_disc = (
                len(_accs) == 4
                and _by_em.get("a@example.com", {}).get("short_label") == "agy1"
                and _by_em.get("t3only@example.com", {}).get("short_label") == "agy5"
                and "jwtuser@example.com" in _by_em
                and "extra_t3@example.com" in _by_em
            )
            _chg1 = _mon.check_accounts_changed()
            _chg2 = _mon.check_accounts_changed()
            with open(_t3_f1, "w", encoding="utf-8") as _f:
                _json.dump({"id_token_email": "t3only@example.com", "token": {"refresh_token": "rt5_updated"}}, _f)
            _chg3 = _mon.check_accounts_changed()
            report(
                "Account discovery T3 fallback, JWT decode & hot-sync",
                _ok_disc and _chg1 and (not _chg2) and _chg3,
                "" if (_ok_disc and _chg1 and not _chg2 and _chg3) else f"accs={len(_accs)}, chg=({_chg1},{_chg2},{_chg3})",
            )
        finally:
            _mon.SLOTS_FILE = _orig_sl
            _mon.VAULT_DIR = _orig_vd
            _mon.T3_PROVIDERS_DIR = _orig_t3
            with _mon._SLOTS_STAT_LOCK:
                _mon._SLOTS_STAT_CACHE.clear()
                _mon._SLOTS_STAT_CACHE.update(_orig_cache)
except Exception as e:
    report("Account discovery T3 fallback, JWT decode & hot-sync", False, str(e))

# 8.18 KeyboardActivityMonitor exported, RID_HEADER only, zero WH_KEYBOARD_LL / RID_INPUT
try:
    _kam_cls = getattr(_mon, "KeyboardActivityMonitor", None)
    _kam_exported = _kam_cls is not None
    _rid_hdr_ok = getattr(_kam_cls, "_RID_HEADER", None) == 0x10000005 if _kam_cls else False
    _no_ll_hook = ("WH_KEYBOARD_LL" not in mon_src) and ("WH_KEYBOARD_LL" not in app_src)
    _no_rid_input = (
        ("RID_INPUT" not in mon_src)
        and ("RID_INPUT" not in app_src)
        and ("0x10000003" not in mon_src)
        and ("0x10000003" not in app_src)
    )
    _rid_ok = _kam_exported and _rid_hdr_ok and _no_ll_hook and _no_rid_input
    report(
        "KeyboardActivityMonitor exported, RID_HEADER (0x10000005) only, zero WH_KEYBOARD_LL/RID_INPUT",
        _rid_ok,
        "" if _rid_ok else f"exp={_kam_exported} hdr={_rid_hdr_ok} noll={_no_ll_hook} norid={_no_rid_input}",
    )
except Exception as e:
    report("KeyboardActivityMonitor exported, RID_HEADER (0x10000005) only, zero WH_KEYBOARD_LL/RID_INPUT", False, str(e))

# 8.19 KeyboardActivityMonitor clean start() / stop() lifecycle (zero lingering thread)
try:
    _kam = _mon.KeyboardActivityMonitor()
    _kam_started = _kam.start()
    _kam_alive_during = (_kam._thread is not None and _kam._thread.is_alive()) if _kam_started else True
    _kam.stop()
    _kam_clean_stop = (
        _kam._thread is None
        and _kam._cb_thread is None
        and (not _kam._running)
    )
    report(
        "KeyboardActivityMonitor start()/stop() lifecycle with zero lingering thread",
        isinstance(_kam_started, bool) and _kam_alive_during and _kam_clean_stop,
        "" if (_kam_alive_during and _kam_clean_stop) else f"started={_kam_started} thread={_kam._thread!r} cb={_kam._cb_thread!r} run={_kam._running}",
    )
except Exception as e:
    report("KeyboardActivityMonitor start()/stop() lifecycle with zero lingering thread", False, str(e))

# 8.20 Akko 2.4G & GMK81 activity card emission, BT deduplication, zero phantom when inactive
try:
    _pbm_act = _mon.PeripheralBatteryMonitor()
    _pbm_act._poll_hid_dongles = lambda now, force=False, poll_interval=300.0: ([], True, True)
    _pbm_act._poll_xinput = lambda: []
    _pbm_act._poll_apple_usb = lambda: []

    # Inactive -> zero phantom cards
    _pbm_act._poll_bluetooth = lambda: []
    _devs_inactive = _pbm_act.poll()

    # Mark Akko 2.4G & GMK81 active -> both activity cards emitted
    _pbm_act._kb_act.mark_active("vid_25a7&pid_fa19")
    _pbm_act._kb_act.mark_active("vid_320f&pid_5088")
    _devs_active = _pbm_act.poll()
    _by_id_act = {d.get("id"): d for d in _devs_active}
    _akko_ok = (
        "hid_kb:25a7:fa19" in _by_id_act
        and _by_id_act["hid_kb:25a7:fa19"].get("name") == "Akko"
        and _by_id_act["hid_kb:25a7:fa19"].get("level") is None
        and _by_id_act["hid_kb:25a7:fa19"].get("telemetry") == "activity"
        and _by_id_act["hid_kb:25a7:fa19"].get("transport") == "2.4G"
    )
    _gmk_ok = (
        "hid_kb:320f:5088" in _by_id_act
        and _by_id_act["hid_kb:320f:5088"].get("name") == "GMK81"
        and _by_id_act["hid_kb:320f:5088"].get("level") is None
        and _by_id_act["hid_kb:320f:5088"].get("telemetry") == "activity"
        and _by_id_act["hid_kb:320f:5088"].get("transport") == "2.4G"
    )

    # BT deduplication: connected BT Akko with numeric % wins over 2.4G activity card
    _pbm_act._poll_bluetooth = lambda: [
        {
            "id": "bt:akko_test",
            "name": "Akko",
            "full_name": "Akko 5075B",
            "type": "kb",
            "level": 82,
            "charging": False,
            "connected": True,
            "transport": "BT",
            "priority": 1,
        }
    ]
    _devs_dedup = _pbm_act.poll()
    _akko_cards = [d for d in _devs_dedup if d.get("name") == "Akko"]
    _bt_wins_ok = (
        len(_akko_cards) == 1
        and _akko_cards[0].get("level") == 82
        and _akko_cards[0].get("transport") == "BT"
        and any(d.get("id") == "hid_kb:320f:5088" for d in _devs_dedup)
    )
    _act_all_ok = (_devs_inactive == [] and _akko_ok and _gmk_ok and _bt_wins_ok)

    # HyperWork Silentium 2.4G mouse activity card & BLE deduplication
    _pbm_act._has_silentium_24g = True
    _pbm_act._poll_bluetooth = lambda: []
    _pbm_act._kb_act.mark_active("vid_25a7&pid_fa61")
    _devs_sil = _pbm_act.poll()
    _by_id_sil = {d.get("id"): d for d in _devs_sil}
    _sil_ok = (
        "hid_mouse:25a7:fa61" in _by_id_sil
        and _by_id_sil["hid_mouse:25a7:fa61"].get("name") == "Silentium"
        and _by_id_sil["hid_mouse:25a7:fa61"].get("level") is None
        and _by_id_sil["hid_mouse:25a7:fa61"].get("telemetry") == "activity"
        and _by_id_sil["hid_mouse:25a7:fa61"].get("transport") == "2.4G"
        and _mon._short_device_name("HyperWork Silentium") == "Silentium"
        and _mon._short_device_name("HPW-MS1") == "Silentium"
    )
    _pbm_act._poll_bluetooth = lambda: [
        {
            "id": "bt:sil_test",
            "name": "Silentium",
            "full_name": "HyperWork Silentium",
            "level": 88,
            "charging": False,
            "connected": True,
            "transport": "BLE",
            "priority": 1,
        }
    ]
    _devs_sil_bt = _pbm_act.poll()
    _sil_cards = [d for d in _devs_sil_bt if d.get("name") == "Silentium"]
    _sil_bt_wins = (len(_sil_cards) == 1 and _sil_cards[0].get("level") == 88 and _sil_cards[0].get("transport") == "BLE")
    _act_all_ok = _act_all_ok and _sil_ok and _sil_bt_wins
    report(
        "Akko 2.4G & GMK81 activity cards, BT deduplication, zero phantom inactive",
        _act_all_ok,
        "" if _act_all_ok else f"inact={_devs_inactive!r} akko={_akko_ok} gmk={_gmk_ok} btwin={_bt_wins_ok} sil={_sil_ok} silbt={_sil_bt_wins}",
    )
except Exception as e:
    report("Akko 2.4G & GMK81 activity cards, BT deduplication, zero phantom inactive", False, str(e))

# 8.21 Defense-in-depth keyboard zero-IO blocklist
try:
    _pbm_io = _mon.PeripheralBatteryMonitor()
    _opened_paths = []
    _orig_k32 = _pbm_io._k32

    class _K32Spy:
        def __init__(self, inner):
            self._inner = inner
        def CreateFileW(self, path, *args):
            _opened_paths.append(str(path or "").lower())
            return self._inner.CreateFileW(path, *args)
        def __getattr__(self, name):
            return getattr(self._inner, name)

    _pbm_io._k32 = _K32Spy(_orig_k32)
    _tx_akko = _pbm_io._hid_txrx(r"\\?\hid#vid_25a7&pid_fa19#test", [0x08, 0x04] + [0] * 15, 17)
    _tx_gmk  = _pbm_io._hid_txrx(r"\\?\hid#vid_320f&pid_5088#test", [0x08, 0x04] + [0] * 15, 17)
    _poll_res = _pbm_io.poll(force=True, poll_interval=300)
    _kb_opened = [p for p in _opened_paths if ("vid_25a7" in p or "vid_320f" in p)]
    _io_ok = (_tx_akko == [] and _tx_gmk == [] and isinstance(_poll_res, list) and len(_kb_opened) == 0)
    report(
        "Defense-in-depth keyboard zero-IO blocklist (_hid_txrx + poll)",
        _io_ok,
        "" if _io_ok else f"tx=({_tx_akko!r},{_tx_gmk!r}) kb_opened={_kb_opened!r}",
    )
except Exception as e:
    report("Defense-in-depth keyboard zero-IO blocklist (_hid_txrx + poll)", False, str(e))

# 8.22 Config, 300s polling presets, CFG drawer, hotplug watcher & headless mixed-device _render()
try:
    import json as _json2
    import types as _types2
    import importlib.util as _ilu3

    _cfg_path = os.path.join(_THIS_DIR, "nochi_config.json")
    _cfg_json = _json2.load(open(_cfg_path, "r", encoding="utf-8"))
    _cfg_json_ok = isinstance(_cfg_json, dict) and _cfg_json.get("batt_poll_sec") in (0, 60, 300, 600)

    _fake_pystray2 = _types2.ModuleType("pystray")
    class _FakeIcon2:
        def __init__(self, *a, **kw): pass
        def run(self): pass
        def run_detached(self): pass
        def stop(self): pass
    class _FakeMenu2:
        SEPARATOR = "- - - -"
        def __init__(self, *a, **kw): pass
    _fake_pystray2.Icon = _FakeIcon2
    _fake_pystray2.Menu = _FakeMenu2
    _fake_pystray2.MenuItem = lambda *a, **kw: None

    _orig_pystray2 = sys.modules.get("pystray")
    sys.modules["pystray"] = _fake_pystray2
    try:
        _spec3 = _ilu3.spec_from_file_location("_agy_app_test_822", APP_FILE)
        _mod3 = _ilu3.module_from_spec(_spec3)
        _spec3.loader.exec_module(_mod3)
    finally:
        if _orig_pystray2 is not None:
            sys.modules["pystray"] = _orig_pystray2
        else:
            sys.modules.pop("pystray", None)

    _const_ok = (
        getattr(_mod3, "_DEFAULT_BATT_POLL_SEC", None) == 300
        and getattr(_mod3, "_VALID_BATT_POLL_SECS", None) == (0, 60, 300, 600)
    )
    _ui_src_ok = (
        '"Device Poll"' in app_src
        and '"PREFERENCES"' in app_src
        and '"SCAN"' in app_src
        and '"Rescan Devices"' in app_src
        and "WM_DEVICECHANGE" in app_src
        and "WM_POWERBROADCAST" in app_src
    )

    _app_render_ok = False
    _app2 = _mod3.NochiApp(toggle_evt=None)
    try:
        _app2.devices_data = [
            {
                "id": "compx:3554:f58e",
                "name": "VXE Mouse",
                "full_name": "VXE R1 Pro",
                "level": 40,
                "charging": False,
                "connected": True,
                "transport": "2.4G",
                "priority": 1,
            },
            {
                "id": "hid_kb:25a7:fa19",
                "name": "Akko",
                "full_name": "Akko 2.4G Wireless Keyboard",
                "level": None,
                "charging": False,
                "connected": True,
                "transport": "2.4G",
                "priority": 2,
                "telemetry": "activity",
            },
        ]
        for _sopen in (True, False):
            _app2._settings_open = _sopen
            for _pw in (480, 560, 760):
                _app2.panel_w = _pw
                _app2._canvas_w = _pw
                _app2._render()
        _app_render_ok = True
    finally:
        _app2._quit()

    _ui_all_ok = _cfg_json_ok and _const_ok and _ui_src_ok and _app_render_ok
    report(
        "Config 300s presets, DEV POLL/SCAN/Rescan/DevWatch & mixed _render() W=480/560/760",
        _ui_all_ok,
        "" if _ui_all_ok else f"cfg={_cfg_json_ok} const={_const_ok} src={_ui_src_ok} ren={_app_render_ok}",
    )
except Exception as e:
    report("Config 300s presets, DEV POLL/SCAN/Rescan/DevWatch & mixed _render() W=480/560/760", False, str(e))

# ---------------------------------------------------------------------------
# Helper: ensure headless NochiApp module is loaded cleanly
# ---------------------------------------------------------------------------
def _load_app_module_headless(mod_name):
    import types as _types_h
    import importlib.util as _ilu_h
    _fake_ps = _types_h.ModuleType("pystray")
    class _FakeIco:
        def __init__(self, *a, **kw): pass
        def run(self): pass
        def run_detached(self): pass
        def stop(self): pass
    class _FakeMnu:
        SEPARATOR = "- - - -"
        def __init__(self, *a, **kw): pass
    _fake_ps.Icon = _FakeIco
    _fake_ps.Menu = _FakeMnu
    _fake_ps.MenuItem = lambda *a, **kw: None
    _orig_ps = sys.modules.get("pystray")
    sys.modules["pystray"] = _fake_ps
    try:
        _sp = _ilu_h.spec_from_file_location(mod_name, APP_FILE)
        _md = _ilu_h.module_from_spec(_sp)
        _sp.loader.exec_module(_md)
        return _md
    finally:
        if _orig_ps is not None:
            sys.modules["pystray"] = _orig_ps
        else:
            sys.modules.pop("pystray", None)

# 8.23 DEVICES header displays ZERO polling text
try:
    _no_poll_label_sym = ("_poll_interval_label" not in app_src)
    _no_age_fmt_src = (
        ('f"{age_s} /' not in app_src)
        and ("age_s} /" not in app_src)
        and ("batt_poll_sec}s" not in app_src)
    )
    _mod_823 = _load_app_module_headless("_agy_app_test_823")
    _app_823 = _mod_823.NochiApp(toggle_evt=None)
    _canvas_hdr_ok = False
    try:
        _app_823.devices_data = [
            {
                "id": "bt:mouse_823",
                "name": "Mouse",
                "level": 80,
                "charging": False,
                "connected": True,
                "transport": "BT",
                "priority": 1,
            }
        ]
        _app_823._render()
        _texts_823 = [
            _app_823.canvas.itemcget(tid, "text")
            for tid in _app_823.canvas.find_all()
            if _app_823.canvas.type(tid) == "text"
        ]
        _has_dev_hdr = any(t == "DEVICES (1)" for t in _texts_823)
        _has_poll_txt = any(
            ("/ 300" in t or "s /" in t or "poll" in t.lower())
            and ("DEV POLL" not in t)
            for t in _texts_823
        )
        _canvas_hdr_ok = _has_dev_hdr and (not _has_poll_txt)
    finally:
        _app_823._quit()
    _ok_823 = _no_poll_label_sym and _no_age_fmt_src and _canvas_hdr_ok
    report(
        "8.23 DEVICES header displays ZERO polling text",
        _ok_823,
        "" if _ok_823 else f"nolbl={_no_poll_label_sym} noage={_no_age_fmt_src} hdr={_canvas_hdr_ok}",
    )
except Exception as e:
    report("8.23 DEVICES header displays ZERO polling text", False, str(e))

# 8.24 T3 instance resolution, token mtimes, AgentFSMonitor fields & newer mtime_ns wins
try:
    import hashlib as _hl_824
    import json as _json_824
    _exp_res_ok = callable(getattr(_mon, "resolve_t3_instance_emails", None))
    _exp_mt_ok = callable(getattr(_mon, "get_t3_token_mtimes", None))
    _afm_824 = _mon.AgentFSMonitor()
    _poll_824 = _afm_824.poll()
    _poll_fields_ok = (
        isinstance(_poll_824, dict)
        and isinstance(_poll_824.get("t3_active_instances"), list)
        and isinstance(_poll_824.get("t3_completed_watermarks"), dict)
    )

    _mtime_pref_ok = False
    with tempfile.TemporaryDirectory() as _td824:
        _sl824 = os.path.join(_td824, "slots.json")
        _vd824 = os.path.join(_td824, "vault")
        _t3p824 = os.path.join(_td824, "t3_providers")
        _inst_id = "antigravity_2"
        _inst_hash = _hl_824.sha256(_inst_id.encode("utf-8")).hexdigest().lower()
        _t3_sub = os.path.join(_t3p824, "antigravity", _inst_hash, "antigravity-acp")
        os.makedirs(_vd824, exist_ok=True)
        os.makedirs(_t3_sub, exist_ok=True)

        with open(_sl824, "w", encoding="utf-8") as _f:
            _json_824.dump({"1": "mtime_user@example.com"}, _f)
        _v_file = os.path.join(_vd824, "slot_1.dat")
        _t3_file = os.path.join(_t3_sub, "antigravity-oauth-token")
        with open(_v_file, "w", encoding="utf-8") as _f:
            _json_824.dump({"id_token_email": "mtime_user@example.com", "token": {"refresh_token": "rt_vault"}}, _f)
        with open(_t3_file, "w", encoding="utf-8") as _f:
            _json_824.dump({"id_token_email": "mtime_user@example.com", "token": {"refresh_token": "rt_t3"}}, _f)

        _orig_sl824 = _mon.SLOTS_FILE
        _orig_vd824 = _mon.VAULT_DIR
        _orig_t3824 = _mon.T3_PROVIDERS_DIR
        with _mon._SLOTS_STAT_LOCK:
            _orig_sc824 = dict(_mon._SLOTS_STAT_CACHE)
        with _mon._T3_META_LOCK:
            _orig_tmc824 = dict(_mon._TOKEN_META_CACHE)
            _orig_tic824 = dict(_mon._T3_INSTANCE_INDEX_CACHE)
        try:
            _mon.SLOTS_FILE = _sl824
            _mon.VAULT_DIR = _vd824
            _mon.T3_PROVIDERS_DIR = _t3p824
            with _mon._T3_META_LOCK:
                _mon._TOKEN_META_CACHE.clear()
                _mon._T3_INSTANCE_INDEX_CACHE.update({"root": "", "ts": 0.0, "by_hash": {}, "by_legacy": {}, "path_sigs": ()})

            _base_ns = 1_700_000_000_000_000_000
            _old_ns = _base_ns
            _new_ns = _base_ns + 5_000_000_000

            # Case A: T3 token newer -> discover_all_accounts picks T3 token
            os.utime(_v_file, ns=(_old_ns, _old_ns))
            os.utime(_t3_file, ns=(_new_ns, _new_ns))
            _accs_a = _mon.discover_all_accounts()
            _pick_t3_ok = (
                len(_accs_a) == 1
                and os.path.normcase(os.path.abspath(_accs_a[0]["path"])) == os.path.normcase(os.path.abspath(_t3_file))
            )
            _mt_a = _mon.get_t3_token_mtimes()
            _mt_a_ok = _mt_a.get("mtime_user@example.com") == os.stat(_t3_file).st_mtime_ns
            _res_em = _mon.resolve_t3_instance_emails([_inst_id])
            _res_ok = (_res_em == {"mtime_user@example.com"})

            # Case B: Vault token newer -> discover_all_accounts picks Vault token
            _newer_ns = _new_ns + 5_000_000_000
            os.utime(_v_file, ns=(_newer_ns, _newer_ns))
            _accs_b = _mon.discover_all_accounts()
            _pick_vault_ok = (
                len(_accs_b) == 1
                and os.path.normcase(os.path.abspath(_accs_b[0]["path"])) == os.path.normcase(os.path.abspath(_v_file))
            )
            _mtime_pref_ok = _pick_t3_ok and _mt_a_ok and _res_ok and _pick_vault_ok
        finally:
            _mon.SLOTS_FILE = _orig_sl824
            _mon.VAULT_DIR = _orig_vd824
            _mon.T3_PROVIDERS_DIR = _orig_t3824
            with _mon._SLOTS_STAT_LOCK:
                _mon._SLOTS_STAT_CACHE.clear()
                _mon._SLOTS_STAT_CACHE.update(_orig_sc824)
            with _mon._T3_META_LOCK:
                _mon._TOKEN_META_CACHE.clear()
                _mon._TOKEN_META_CACHE.update(_orig_tmc824)
                _mon._T3_INSTANCE_INDEX_CACHE.clear()
                _mon._T3_INSTANCE_INDEX_CACHE.update(_orig_tic824)

    _ok_824 = _exp_res_ok and _exp_mt_ok and _poll_fields_ok and _mtime_pref_ok
    report(
        "8.24 T3 exports, AgentFSMonitor fields & newer mtime_ns token wins",
        _ok_824,
        "" if _ok_824 else f"res={_exp_res_ok} mt={_exp_mt_ok} poll={_poll_fields_ok} pref={_mtime_pref_ok}",
    )
except Exception as e:
    report("8.24 T3 exports, AgentFSMonitor fields & newer mtime_ns token wins", False, str(e))

# 8.25 T3 Orchestrate quota auto-refresh engine & parallel antigravity_2/3/4 queue without dropping
try:
    _mod_825 = _load_app_module_headless("_agy_app_test_825")
    _cls_825 = _mod_825.NochiApp
    _methods_825_ok = all(
        callable(getattr(_cls_825, _m, None))
        for _m in (
            "_handle_t3_quota_signals",
            "_refresh_quota_subset_async",
            "_schedule_pending_quota_flush",
            "_poll_quota_periodic_tick",
            "_record_quota_error_backoff",
        )
    )
    _app_825 = _cls_825(toggle_evt=None)
    _orig_res_fn = _mod_825.resolve_t3_instance_emails
    _orig_disc_fn = _mod_825.discover_all_accounts
    _orig_fetch_fn = _mod_825.fetch_all_quotas_concurrent
    _engine_ok = False
    try:
        _inst_map = {
            "antigravity_2": "w2@example.com",
            "antigravity_3": "w3@example.com",
            "antigravity_4": "w4@example.com",
        }
        _mod_825.resolve_t3_instance_emails = lambda ids: {
            _inst_map[str(i)] for i in (ids or ()) if str(i) in _inst_map
        }

        # Baseline snapshot
        _app_825._handle_t3_quota_signals({
            "t3_active_instances": ["antigravity_2", "antigravity_3", "antigravity_4"],
            "t3_completed_watermarks": {
                "antigravity_2": "wm1",
                "antigravity_3": "wm1",
                "antigravity_4": "wm1",
            },
        })

        # Simulate active quota fetch in progress (busy) while parallel workers complete
        _app_825._quota_hot_busy = True
        _app_825._handle_t3_quota_signals({
            "t3_active_instances": ["antigravity_3", "antigravity_4"],
            "t3_completed_watermarks": {
                "antigravity_2": "wm2",
                "antigravity_3": "wm1",
                "antigravity_4": "wm1",
            },
        })
        _app_825._handle_t3_quota_signals({
            "t3_active_instances": [],
            "t3_completed_watermarks": {
                "antigravity_2": "wm2",
                "antigravity_3": "wm2",
                "antigravity_4": "wm2",
            },
        })
        _expected_emails = {"w2@example.com", "w3@example.com", "w4@example.com"}
        _queued_all_3 = (_app_825._quota_pending_emails == _expected_emails)
        _scheduled_job = (_app_825._quota_subset_job is not None)

        # Calling _refresh_quota_subset_async while busy must not drop queued emails
        _app_825._refresh_quota_subset_async({"w2@example.com"})
        _still_all_3 = (_app_825._quota_pending_emails == _expected_emails)

        # Flush once idle -> all 3 worker emails dispatched without dropping
        _dispatched_emails = set()
        _flush_done = threading.Event()
        _mod_825.discover_all_accounts = lambda: [
            {"label": "#2", "slot_num": 2, "short_label": "agy2", "email": "w2@example.com", "path": "p2"},
            {"label": "#3", "slot_num": 3, "short_label": "agy3", "email": "w3@example.com", "path": "p3"},
            {"label": "#4", "slot_num": 4, "short_label": "agy4", "email": "w4@example.com", "path": "p4"},
        ]
        def _fake_fetch_825(accs, timeout=4.5):
            _dispatched_emails.update(str(a.get("email") or "").lower() for a in accs)
            _flush_done.set()
            return [
                {"label": a["label"], "slot_num": a["slot_num"], "short_label": a["short_label"], "email": a["email"], "models": []}
                for a in accs
            ]
        _mod_825.fetch_all_quotas_concurrent = _fake_fetch_825

        _app_825._quota_hot_busy = False
        _app_825._quota_busy = False
        _app_825._quota_err_until = 0.0
        _app_825._flush_pending_quota_refresh()
        _flush_ok = _flush_done.wait(3.0) and (_dispatched_emails == _expected_emails)

        # Drain queue so periodic tick check starts idle
        for _ in range(10):
            try:
                _app_825._quota_queue.get_nowait()
            except Exception:
                break
        _app_825._quota_hot_busy = False

        # Error backoff test
        _app_825._quota_err_streak = 0
        _app_825._quota_err_until = 0.0
        _now_b = time.monotonic()
        _app_825._record_quota_error_backoff(_now_b)
        _b1 = _app_825._quota_err_streak == 1 and abs((_app_825._quota_err_until - _now_b) - 10.0) < 0.5
        _app_825._record_quota_error_backoff(_now_b)
        _b2 = _app_825._quota_err_streak == 2 and abs((_app_825._quota_err_until - _now_b) - 20.0) < 0.5

        # Periodic 5-minute tick triggers refresh when stale (>= 240s)
        _app_825._quota_err_streak = 0
        _app_825._quota_err_until = 0.0
        _app_825._quota_busy = False
        _app_825._quota_hot_busy = False
        _app_825._quota_last_mono = time.monotonic() - 250.0
        _app_825._known_accounts = []
        _app_825._poll_quota_periodic_tick()
        _periodic_triggered = bool(_app_825._quota_busy)

        _engine_ok = (
            _queued_all_3
            and _scheduled_job
            and _still_all_3
            and _flush_ok
            and _b1
            and _b2
            and _periodic_triggered
        )
    finally:
        _mod_825.resolve_t3_instance_emails = _orig_res_fn
        _mod_825.discover_all_accounts = _orig_disc_fn
        _mod_825.fetch_all_quotas_concurrent = _orig_fetch_fn
        _app_825._quit()

    _ok_825 = _methods_825_ok and _engine_ok
    report(
        "8.25 T3 quota auto-refresh engine & parallel antigravity_2/3/4 queueing",
        _ok_825,
        "" if _ok_825 else f"meth={_methods_825_ok} eng={_engine_ok}",
    )
except Exception as e:
    report("8.25 T3 quota auto-refresh engine & parallel antigravity_2/3/4 queueing", False, str(e))

# 8.26 Path-switch false-NEW fix (vault -> T3 triggers refresh without +NEW badge)
try:
    _mod_826 = _load_app_module_headless("_agy_app_test_826")
    _app_826 = _mod_826.NochiApp(toggle_evt=None)
    _orig_chk_826 = _mod_826.check_accounts_changed
    _orig_disc_826 = _mod_826.discover_all_accounts
    _orig_fetch_826 = _mod_826.fetch_all_quotas_concurrent
    _switch_ok = False
    try:
        _old_acc = {
            "label": "#1",
            "slot_num": 1,
            "short_label": "agy1",
            "email": "switch_user@example.com",
            "path": r"C:\vault\slot_1.dat",
        }
        _new_acc = {
            "label": "#1",
            "slot_num": 1,
            "short_label": "agy1",
            "email": "switch_user@example.com",
            "path": r"C:\t3_providers\antigravity\prof1\antigravity-oauth-token",
        }
        _app_826._known_accounts = [_old_acc]
        _app_826._known_account_sigs = {_app_826._acc_sig(_old_acc)}
        _app_826.quota_results = [
            {"label": "#1", "slot_num": 1, "short_label": "agy1", "email": "switch_user@example.com", "models": []}
        ]
        _app_826._new_slot_emails.clear()
        _app_826._new_slot_badge_text = ""
        _app_826._new_slot_badge_until = 0.0
        _app_826._quota_busy = False
        _app_826._quota_hot_busy = False
        _app_826._quota_err_until = 0.0

        _refreshed_targets = []
        _evt_826 = threading.Event()
        _mod_826.check_accounts_changed = lambda: True
        _mod_826.discover_all_accounts = lambda: [_new_acc]
        def _fake_fetch_826(accs, timeout=4.5):
            _refreshed_targets.extend(accs)
            _evt_826.set()
            return [
                {"label": a["label"], "slot_num": a["slot_num"], "short_label": a["short_label"], "email": a["email"], "models": []}
                for a in accs
            ]
        _mod_826.fetch_all_quotas_concurrent = _fake_fetch_826

        _app_826._poll_account_slots_tick()
        _got_refresh = _evt_826.wait(3.0)
        _no_new_badge = (_app_826._new_slot_badge_text == "" and len(_app_826._new_slot_emails) == 0)
        _refreshed_path_ok = (
            len(_refreshed_targets) == 1
            and _refreshed_targets[0].get("email") == "switch_user@example.com"
            and _refreshed_targets[0].get("path") == _new_acc["path"]
        )
        _switch_ok = _got_refresh and _no_new_badge and _refreshed_path_ok
    finally:
        _mod_826.check_accounts_changed = _orig_chk_826
        _mod_826.discover_all_accounts = _orig_disc_826
        _mod_826.fetch_all_quotas_concurrent = _orig_fetch_826
        _app_826._quit()

    report(
        "8.26 Path-switch vault->T3 triggers refresh WITHOUT +NEW badge",
        _switch_ok,
        "" if _switch_ok else f"switch_ok={_switch_ok}",
    )
except Exception as e:
    report("8.26 Path-switch vault->T3 triggers refresh WITHOUT +NEW badge", False, str(e))

# 8.27 Dual-endpoint quota merge (daily-cloudcode-pa + aicode)
try:
    import json as _json_827
    from datetime import datetime as _dt_827, timedelta as _td_827, timezone as _tz_827

    class _FakeResp827:
        def __init__(self, obj):
            self._raw = _json_827.dumps(obj).encode("utf-8")
        def read(self):
            return self._raw
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    _iso_future_827 = (_dt_827.now(_tz_827.utc) + _td_827(hours=4, minutes=59, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _iso_gem_827 = (_dt_827.now(_tz_827.utc) + _td_827(hours=3, minutes=12, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _iso_clw_827 = (_dt_827.now(_tz_827.utc) + _td_827(days=2, hours=5, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Unit checks: _pick_daily_pool & _should_merge_daily_fraction
    _pick_empty = (_mon._pick_daily_pool([]) is None)
    _pick_tier = _mon._pick_daily_pool([
        (1, 0, 0.10, "1h0m", True),
        (0, 0, 0.55, "3h12m", True),
    ])
    _pick_dead = _mon._pick_daily_pool([
        (0, 0, 0.0, "", False),
        (0, 1, 0.40, "2h0m", True),
    ])
    _pick_ok = (
        _pick_empty
        and _pick_tier == (0.55, "3h12m")
        and _pick_dead == (0.40, "2h0m")
    )

    _merge_fn = _mon._should_merge_daily_fraction
    _merge_ok = (
        _merge_fn(0.0, 0.80, False) is True
        and _merge_fn(1.0, 0.55, True) is True
        and _merge_fn(1.0, 1.0, True) is False
        and _merge_fn(0.80, 0.799, True) is False
        and _merge_fn(0.80, 0.75, True) is True
        and _merge_fn(0.50, -0.1, True) is False
        and _merge_fn(0.50, 1.2, True) is False
    )

    _orig_tok_827 = _mon._get_valid_token_from_file
    _orig_open_827 = _mon.urllib.request.urlopen
    _acc_827 = {
        "label": "#1",
        "slot_num": 1,
        "short_label": "agy1",
        "email": "dual_test@example.com",
        "path": r"C:\fake\slot_1.dat",
    }
    _case1_ok = False
    _case2_ok = False
    _case3_ok = False
    _case4_ok = False
    _case5_ok = False
    try:
        _mon._get_valid_token_from_file = lambda p, fallback_email="", timeout=8.0: ("tok827", "dual_test@example.com", "")
        _scenario = {"mode": "case1"}

        def _fake_urlopen_827(req, timeout=5.0):
            url = getattr(req, "full_url", str(req))
            mode = _scenario["mode"]
            if "daily-cloudcode-pa" in url:
                if mode == "case1":
                    return _FakeResp827({"buckets": [
                        {"modelId": "gemini-4-hydrogen-sonar", "remainingFraction": 0.55, "resetTime": _iso_gem_827},
                        {"modelId": "claude-opus-4-6", "remainingFraction": 1.0, "resetTime": _iso_future_827},
                    ]})
                if mode == "case2":
                    return _FakeResp827({"buckets": [
                        {"modelId": "gemini-4-hydrogen-sonar", "resetTime": _iso_gem_827},
                        {"modelId": "claude-sonnet-4-6", "remainingFraction": None, "resetTime": _iso_future_827},
                    ]})
                if mode == "case3":
                    return _FakeResp827({"buckets": [
                        {"modelId": "gemini-3.1-flash-image", "remainingFraction": 0.0, "resetTime": _iso_gem_827},
                        {"modelId": "tab_flash_lite_preview", "remainingFraction": 0.05, "resetTime": _iso_gem_827},
                        {"modelId": "gemini-4-hydrogen-sonar", "remainingFraction": 0.72, "resetTime": _iso_gem_827},
                    ]})
                if mode == "case4_daily_fail":
                    raise RuntimeError("daily down")
                if mode == "case4_aicode_fail":
                    return _FakeResp827({"buckets": [
                        {"modelId": "gemini-4-hydrogen-sonar", "remainingFraction": 0.65, "resetTime": _iso_gem_827},
                        {"modelId": "claude-sonnet-4-6", "remainingFraction": 0.90, "resetTime": _iso_future_827},
                    ]})
                if mode == "case5":
                    return _FakeResp827({"buckets": [
                        {"modelId": "claude-opus-4-6", "remainingFraction": 1.0, "resetTime": _iso_future_827},
                    ]})
            elif "aicode.googleapis.com" in url:
                if mode == "case1":
                    return _FakeResp827({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-5h", "remainingFraction": 1.0},
                        {"bucketId": "gemini-weekly", "remainingFraction": 0.85, "resetTime": _iso_clw_827},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0},
                        {"bucketId": "3p-weekly", "remainingFraction": 0.5, "resetTime": _iso_clw_827},
                    ]}]}})
                if mode == "case2":
                    return _FakeResp827({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-5h", "resetTime": _iso_gem_827},
                        {"bucketId": "3p-5h", "remainingFraction": None, "resetTime": _iso_future_827},
                    ]}]}})
                if mode == "case4_daily_fail":
                    return _FakeResp827({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-5h", "remainingFraction": 0.80, "resetTime": _iso_gem_827},
                        {"bucketId": "gemini-weekly", "remainingFraction": 0.90, "resetTime": _iso_clw_827},
                        {"bucketId": "3p-5h", "remainingFraction": 0.60, "resetTime": _iso_future_827},
                        {"bucketId": "3p-weekly", "remainingFraction": 0.70, "resetTime": _iso_clw_827},
                    ]}]}})
                if mode == "case4_aicode_fail":
                    raise RuntimeError("aicode down")
                if mode == "case5":
                    return _FakeResp827({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-5h", "remainingFraction": 1.0},
                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0},
                        {"bucketId": "3p-weekly", "remainingFraction": 1.0},
                    ]}]}})
            raise RuntimeError("unexpected url: " + url)

        _mon.urllib.request.urlopen = _fake_urlopen_827

        # 1) Stale aicode gem_5h=1.0 overwritten by daily 0.55 + real reset, cl_w=0.5 kept, cl_5h keeps real resetTime
        _scenario["mode"] = "case1"
        _r1 = _mon.fetch_account_quota(_acc_827, timeout=3.0)
        _case1_ok = (
            abs(_r1.get("gem_5h", -1) - 0.55) < 1e-6
            and bool(_r1.get("gem_5h_rst"))
            and abs(_r1.get("cl_w", -1) - 0.5) < 1e-6
            and abs(_r1.get("cl_5h", -1) - 1.0) < 1e-6
            and bool(_r1.get("cl_5h_rst"))
        )

        # 2) Proto3 zero-omission parses as 0.0
        _scenario["mode"] = "case2"
        _r2_daily = _mon._fetch_daily_cloudcode_quota("tok827", timeout=3.0)
        _r2 = _mon.fetch_account_quota(_acc_827, timeout=3.0)
        _case2_ok = (
            isinstance(_r2_daily, dict)
            and _r2_daily.get("gem_5h") == 0.0
            and _r2_daily.get("cl_5h") == 0.0
            and _r2.get("gem_5h") == 0.0
            and _r2.get("cl_5h") == 0.0
            and bool(_r2.get("gem_5h_rst"))
            and bool(_r2.get("cl_5h_rst"))
        )

        # 3) Excluded models ignored by daily pool selection
        _scenario["mode"] = "case3"
        _r3_daily = _mon._fetch_daily_cloudcode_quota("tok827", timeout=3.0)
        _case3_ok = (
            isinstance(_r3_daily, dict)
            and abs(_r3_daily.get("gem_5h", -1) - 0.72) < 1e-6
        )

        # 4) Fail-open: daily fails -> aicode returns cleanly; aicode fails + daily succeeds -> all 8 keys exist
        _scenario["mode"] = "case4_daily_fail"
        _r4a = _mon.fetch_account_quota(_acc_827, timeout=3.0)
        _r4a_ok = (
            "error" not in _r4a
            and abs(_r4a.get("gem_5h", -1) - 0.80) < 1e-6
            and abs(_r4a.get("cl_w", -1) - 0.70) < 1e-6
        )
        _scenario["mode"] = "case4_aicode_fail"
        _r4b = _mon.fetch_account_quota(_acc_827, timeout=3.0)
        _keys_8 = ("gem_w", "gem_5h", "cl_w", "cl_5h", "gem_rst", "gem_5h_rst", "cl_rst", "cl_5h_rst")
        _r4b_ok = (
            "error" not in _r4b
            and all(k in _r4b for k in _keys_8)
            and abs(_r4b.get("gem_5h", -1) - 0.65) < 1e-6
            and abs(_r4b.get("cl_5h", -1) - 0.90) < 1e-6
        )
        _case4_ok = _r4a_ok and _r4b_ok

        # 5) Full 1.0 buckets preserve real resetTime (cl_5h_rst) or fall back to 7d/5h window labels
        _scenario["mode"] = "case5"
        _r5 = _mon.fetch_account_quota(_acc_827, timeout=3.0)
        _case5_ok = (
            abs(_r5.get("cl_5h", -1) - 1.0) < 1e-6
            and bool(_r5.get("cl_5h_rst"))
            and _r5.get("gem_rst") == "7d"
            and _r5.get("gem_5h_rst") == "5h"
            and _r5.get("cl_rst") == "7d"
        )
    finally:
        _mon._get_valid_token_from_file = _orig_tok_827
        _mon.urllib.request.urlopen = _orig_open_827

    _ok_827 = _pick_ok and _merge_ok and _case1_ok and _case2_ok and _case3_ok and _case4_ok and _case5_ok
    report(
        "8.27 Dual-endpoint quota merge (daily-cloudcode-pa + aicode)",
        _ok_827,
        "" if _ok_827 else (
            f"pick={_pick_ok} merge={_merge_ok} c1={_case1_ok} c2={_case2_ok} "
            f"c3={_case3_ok} c4={_case4_ok} c5={_case5_ok}"
        ),
    )
except Exception as e:
    report("8.27 Dual-endpoint quota merge (daily-cloudcode-pa + aicode)", False, str(e))

# 8.28 retrieveUserQuotaSummary + UA_HUB dual-summary min-merge
try:
    import json as _json_828
    from datetime import datetime as _dt_828, timedelta as _td_828, timezone as _tz_828

    class _FakeResp828:
        def __init__(self, obj):
            self._raw = _json_828.dumps(obj).encode("utf-8")
        def read(self):
            return self._raw
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    _iso_w_828 = (_dt_828.now(_tz_828.utc) + _td_828(days=3, hours=4, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _iso_5h_828 = (_dt_828.now(_tz_828.utc) + _td_828(hours=4, minutes=15, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1) Constants: _DAILY_QUOTA_SUMMARY_URL and _UA_ANTIGRAVITY_HUB
    _const_ok_828 = (
        getattr(_mon, "_DAILY_QUOTA_SUMMARY_URL", "")
        == "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"
        and "antigravity/hub/" in str(getattr(_mon, "_UA_ANTIGRAVITY_HUB", ""))
    )

    # 2) _parse_quota_summary_groups: top-level groups & quotaSummary.groups
    _seen_top_828 = set()
    _parsed_top_828 = _mon._parse_quota_summary_groups(
        {
            "groups": [
                {
                    "buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 0.84, "resetTime": _iso_w_828},
                        {"bucketId": "gemini-5h", "remainingFraction": 0.82, "resetTime": _iso_5h_828},
                        {"bucketId": "3p-weekly", "remainingFraction": 1.0, "resetTime": _iso_w_828},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": _iso_5h_828},
                    ]
                }
            ]
        },
        seen_out=_seen_top_828,
    )
    _top_ok_828 = (
        _seen_top_828 == {"gem_w", "gem_5h", "cl_w", "cl_5h"}
        and abs(_parsed_top_828["gem_w"] - 0.84) < 1e-6
        and abs(_parsed_top_828["gem_5h"] - 0.82) < 1e-6
        and abs(_parsed_top_828["cl_w"] - 1.0) < 1e-6
        and abs(_parsed_top_828["cl_5h"] - 1.0) < 1e-6
    )

    _seen_qs_828 = set()
    _parsed_qs_828 = _mon._parse_quota_summary_groups(
        {
            "quotaSummary": {
                "groups": [
                    {
                        "buckets": [
                            {"bucketId": "gemini-weekly", "remainingFraction": 0.65, "resetTime": _iso_w_828},
                            {"bucketId": "3p-weekly", "remainingFraction": 0.50, "resetTime": _iso_w_828},
                        ]
                    }
                ]
            }
        },
        seen_out=_seen_qs_828,
    )
    _qs_ok_828 = (
        _seen_qs_828 == {"gem_w", "cl_w"}
        and abs(_parsed_qs_828["gem_w"] - 0.65) < 1e-6
        and abs(_parsed_qs_828["cl_w"] - 0.50) < 1e-6
        and bool(_parsed_qs_828["gem_rst"])
        and bool(_parsed_qs_828["cl_rst"])
    )

    # 3) Proto3 zero-omission (with and without resetTime)
    _seen_z_828 = set()
    _parsed_z_828 = _mon._parse_quota_summary_groups(
        {
            "groups": [
                {
                    "buckets": [
                        {"bucketId": "gemini-5h", "resetTime": _iso_5h_828},
                        {"bucketId": "3p-5h"},
                    ]
                }
            ]
        },
        seen_out=_seen_z_828,
    )
    _proto3_ok_828 = (
        "gem_5h" in _seen_z_828
        and _parsed_z_828["gem_5h"] == 0.0
        and bool(_parsed_z_828["gem_5h_rst"])
        and "cl_5h" not in _seen_z_828
        and _parsed_z_828["cl_5h_rst"] == ""
    )

    # 4) Full-bucket resetTime preservation: real resetTime is always formatted even when frac >= 0.999
    _parsed_idle_828 = _mon._parse_quota_summary_groups(
        {
            "groups": [
                {
                    "buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0, "resetTime": _iso_w_828, "description": ""},
                        {"bucketId": "gemini-5h", "remainingFraction": 0.9995, "resetTime": _iso_5h_828},
                        {"bucketId": "3p-weekly", "remainingFraction": 0.98, "resetTime": _iso_w_828, "description": ""},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": _iso_5h_828, "description": "Active window"},
                    ]
                }
            ]
        }
    )
    _idle_ok_828 = (
        bool(_parsed_idle_828["gem_rst"])
        and bool(_parsed_idle_828["gem_5h_rst"])
        and bool(_parsed_idle_828["cl_rst"])
        and bool(_parsed_idle_828["cl_5h_rst"])
    )

    # 5) Mocked fetch_account_quota() 4-bucket min-merge, partial daily non-clobber, single-endpoint fail-open
    _orig_tok_828 = _mon._get_valid_token_from_file
    _orig_open_828 = _mon.urllib.request.urlopen
    _acc_828 = {
        "label": "#1",
        "slot_num": 1,
        "short_label": "agy1",
        "email": "hub_merge_test@example.com",
        "path": r"C:\fake\slot_828.dat",
    }
    _merge4_ok_828 = False
    _partial_ok_828 = False
    _failopen_ok_828 = False
    _ua_seen_828 = []
    try:
        _mon._get_valid_token_from_file = lambda p, fallback_email="", timeout=8.0: ("tok828", "hub_merge_test@example.com", "")
        _sc_828 = {"mode": "min_merge"}

        def _fake_urlopen_828(req, timeout=5.0):
            url = getattr(req, "full_url", str(req))
            mode = _sc_828["mode"]
            if url == _mon._DAILY_QUOTA_SUMMARY_URL:
                _ua_seen_828.append(req.get_header("User-agent") or "")
                if mode == "min_merge":
                    return _FakeResp828({
                        "groups": [
                            {
                                "buckets": [
                                    {"bucketId": "gemini-weekly", "remainingFraction": 0.84, "resetTime": _iso_w_828},
                                    {"bucketId": "gemini-5h", "remainingFraction": 0.82, "resetTime": _iso_5h_828},
                                    {"bucketId": "3p-weekly", "remainingFraction": 1.0, "resetTime": _iso_w_828},
                                    {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": _iso_5h_828},
                                ]
                            }
                        ]
                    })
                if mode == "partial_daily":
                    return _FakeResp828({
                        "groups": [
                            {
                                "buckets": [
                                    {"bucketId": "gemini-weekly", "remainingFraction": 0.84, "resetTime": _iso_w_828},
                                    {"bucketId": "gemini-5h", "remainingFraction": 0.82, "resetTime": _iso_5h_828},
                                ]
                            }
                        ]
                    })
                if mode == "daily_fail":
                    raise RuntimeError("daily summary down")
                if mode == "aicode_fail":
                    return _FakeResp828({
                        "groups": [
                            {
                                "buckets": [
                                    {"bucketId": "gemini-weekly", "remainingFraction": 0.84, "resetTime": _iso_w_828},
                                    {"bucketId": "gemini-5h", "remainingFraction": 0.82, "resetTime": _iso_5h_828},
                                    {"bucketId": "3p-weekly", "remainingFraction": 0.50, "resetTime": _iso_w_828},
                                    {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": _iso_5h_828},
                                ]
                            }
                        ]
                    })
            elif url == _mon._AICODE_QUOTA_URL:
                if mode in ("min_merge", "partial_daily"):
                    return _FakeResp828({
                        "quotaSummary": {
                            "groups": [
                                {
                                    "buckets": [
                                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0, "resetTime": _iso_w_828},
                                        {"bucketId": "gemini-5h", "remainingFraction": 1.0, "resetTime": _iso_5h_828},
                                        {"bucketId": "3p-weekly", "remainingFraction": 0.5, "resetTime": _iso_w_828},
                                        {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": _iso_5h_828},
                                    ]
                                }
                            ]
                        }
                    })
                if mode == "daily_fail":
                    return _FakeResp828({
                        "quotaSummary": {
                            "groups": [
                                {
                                    "buckets": [
                                        {"bucketId": "gemini-weekly", "remainingFraction": 0.91, "resetTime": _iso_w_828},
                                        {"bucketId": "gemini-5h", "remainingFraction": 0.77, "resetTime": _iso_5h_828},
                                        {"bucketId": "3p-weekly", "remainingFraction": 0.50, "resetTime": _iso_w_828},
                                        {"bucketId": "3p-5h", "remainingFraction": 0.88, "resetTime": _iso_5h_828},
                                    ]
                                }
                            ]
                        }
                    })
                if mode == "aicode_fail":
                    raise RuntimeError("aicode down")
            raise RuntimeError("unexpected url: " + url)

        _mon.urllib.request.urlopen = _fake_urlopen_828

        # 5a) 4-bucket min-merge
        _sc_828["mode"] = "min_merge"
        _r_mm = _mon.fetch_account_quota(_acc_828, timeout=3.0)
        _merge4_ok_828 = (
            "error" not in _r_mm
            and abs(_r_mm.get("gem_w", -1) - 0.84) < 1e-6
            and abs(_r_mm.get("gem_5h", -1) - 0.82) < 1e-6
            and abs(_r_mm.get("cl_w", -1) - 0.50) < 1e-6
            and abs(_r_mm.get("cl_5h", -1) - 1.00) < 1e-6
            and bool(_r_mm.get("gem_rst"))
            and bool(_r_mm.get("gem_5h_rst"))
            and bool(_r_mm.get("cl_rst"))
            and bool(_r_mm.get("cl_5h_rst"))
            and any("antigravity/hub/" in ua for ua in _ua_seen_828)
        )

        # 5b) Partial daily response does not clobber aicode cl_w
        _sc_828["mode"] = "partial_daily"
        _r_part = _mon.fetch_account_quota(_acc_828, timeout=3.0)
        _partial_ok_828 = (
            "error" not in _r_part
            and abs(_r_part.get("gem_w", -1) - 0.84) < 1e-6
            and abs(_r_part.get("gem_5h", -1) - 0.82) < 1e-6
            and abs(_r_part.get("cl_w", -1) - 0.50) < 1e-6
            and abs(_r_part.get("cl_5h", -1) - 1.00) < 1e-6
            and bool(_r_part.get("cl_rst"))
            and bool(_r_part.get("cl_5h_rst"))
        )

        # 5c) Single-endpoint fail-open (both directions)
        _sc_828["mode"] = "daily_fail"
        _r_df = _mon.fetch_account_quota(_acc_828, timeout=3.0)
        _df_ok = (
            "error" not in _r_df
            and abs(_r_df.get("gem_w", -1) - 0.91) < 1e-6
            and abs(_r_df.get("gem_5h", -1) - 0.77) < 1e-6
            and abs(_r_df.get("cl_w", -1) - 0.50) < 1e-6
            and abs(_r_df.get("cl_5h", -1) - 0.88) < 1e-6
        )

        _sc_828["mode"] = "aicode_fail"
        _r_af = _mon.fetch_account_quota(_acc_828, timeout=3.0)
        _af_ok = (
            "error" not in _r_af
            and abs(_r_af.get("gem_w", -1) - 0.84) < 1e-6
            and abs(_r_af.get("gem_5h", -1) - 0.82) < 1e-6
            and abs(_r_af.get("cl_w", -1) - 0.50) < 1e-6
            and abs(_r_af.get("cl_5h", -1) - 1.00) < 1e-6
            and bool(_r_af.get("cl_5h_rst"))
        )
        _failopen_ok_828 = _df_ok and _af_ok
    finally:
        _mon._get_valid_token_from_file = _orig_tok_828
        _mon.urllib.request.urlopen = _orig_open_828

    _ok_828 = (
        _const_ok_828
        and _top_ok_828
        and _qs_ok_828
        and _proto3_ok_828
        and _idle_ok_828
        and _merge4_ok_828
        and _partial_ok_828
        and _failopen_ok_828
    )
    report(
        "8.28 retrieveUserQuotaSummary + UA_HUB dual-summary min-merge",
        _ok_828,
        "" if _ok_828 else (
            f"const={_const_ok_828} top={_top_ok_828} qs={_qs_ok_828} "
            f"proto3={_proto3_ok_828} idle={_idle_ok_828} merge4={_merge4_ok_828} "
            f"partial={_partial_ok_828} failopen={_failopen_ok_828}"
        ),
    )
except Exception as e:
    report("8.28 retrieveUserQuotaSummary + UA_HUB dual-summary min-merge", False, str(e))

# 8.29 Antigravity logo renderer, callsign-only QUOTA cards & buckets resetTime fallback
try:
    import tkinter as _tk_829
    from datetime import datetime as _dt_829, timedelta as _td_829, timezone as _tz_829

    # 1) Model-level buckets fallback for missing 3p-5h resetTime + 7d/5h full-window helper
    _iso_829 = (_dt_829.now(_tz_829.utc) + _td_829(hours=4, minutes=59, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _parsed_fb_829 = _mon._parse_quota_summary_groups({
        "buckets": [
            {"remainingFraction": 1.0, "resetTime": _iso_829, "model": {"modelId": "claude-opus-5-5"}},
            {"remainingFraction": 1.0, "resetTime": _iso_829, "model": {"modelId": "gemini-3.8-flash"}},
        ],
        "quotaSummary": {"groups": [{"buckets": [
            {"bucketId": "gemini-weekly", "remainingFraction": 1.0},
            {"bucketId": "gemini-5h", "remainingFraction": 1.0},
            {"bucketId": "3p-weekly", "remainingFraction": 1.0},
            {"bucketId": "3p-5h", "remainingFraction": 1.0},
        ]}]},
    })
    _mon._fill_full_bucket_windows(_parsed_fb_829)
    _fb_ok_829 = (
        _parsed_fb_829.get("gem_rst") == "7d"
        and bool(_parsed_fb_829.get("gem_5h_rst"))
        and _parsed_fb_829.get("cl_rst") == "7d"
        and bool(_parsed_fb_829.get("cl_5h_rst"))
    )

    # 2) nochi_ui.get_agy_logo_photo & callsign-only QUOTA cards (no emails rendered)
    import importlib.util as _ilu_829
    import types as _types_829
    _fp_829 = _types_829.ModuleType("pystray")
    class _FI829:
        def __init__(self, *a, **kw): pass
        def run_detached(self): pass
        def stop(self): pass
    _fp_829.Icon = _FI829
    class _FM829:
        SEPARATOR = "- - - -"
        def __init__(self, *a, **kw): pass
    _fp_829.Menu = _FM829
    _fp_829.MenuItem = lambda *a, **kw: None
    _orig_ps_829 = sys.modules.get("pystray")
    sys.modules["pystray"] = _fp_829
    try:
        _sp_829 = _ilu_829.spec_from_file_location("_agy_app_829", APP_FILE)
        _mod_829 = _ilu_829.module_from_spec(_sp_829)
        _sp_829.loader.exec_module(_mod_829)
    finally:
        if _orig_ps_829 is not None:
            sys.modules["pystray"] = _orig_ps_829
        else:
            sys.modules.pop("pystray", None)

    _app_829 = _mod_829.NochiApp(toggle_evt=None)
    try:
        _logo_ok_829 = False
        _cards_ok_829 = False
        _lg1 = _nui.get_agy_logo_photo(14, "#111116")
        _lg2 = _nui.get_agy_logo_photo(14, "#111116")
        _lg3 = _nui.get_agy_logo_photo(16, "#111116", "#e5e5ea")
        _logo_ok_829 = (_lg1 is _lg2) and (_lg1.width() == 14) and (_lg3.width() == 16)

        _app_829.quota_results = [
            {
                "label": f"#{i}",
                "slot_num": i,
                "short_label": f"agy{i}",
                "email": f"secret_user_{i}@gmail.com",
                "gem_w": 0.85,
                "gem_5h": 1.0,
                "cl_w": 1.0 if i != 3 else 0.5,
                "cl_5h": 1.0,
                "gem_rst": "6d11h",
                "gem_5h_rst": "4h59m",
                "cl_rst": "3d16h" if i == 3 else "7d",
                "cl_5h_rst": "4h59m",
            }
            for i in range(1, 6)
        ]
        _app_829._render()
        _texts_829 = []
        for _cv in (_app_829.canvas, _app_829._q_canvas):
            for _iid in _cv.find_all():
                if _cv.type(_iid) == "text":
                    _texts_829.append(_cv.itemcget(_iid, "text"))
        _has_all_callsigns = all(f"agy{i}" in _texts_829 for i in range(1, 6))
        _no_emails = not any(("secret_user_" in t or "@gmail.com" in t) for t in _texts_829)
        _has_full_times = ("4h59m" in _texts_829) and ("7d" in _texts_829) and ("6d11h" in _texts_829)
        _cards_ok_829 = _has_all_callsigns and _no_emails and _has_full_times
    finally:
        _app_829._quit()

    _ok_829 = _fb_ok_829 and _logo_ok_829 and _cards_ok_829
    report(
        "8.29 Antigravity logo renderer, callsign-only QUOTA cards & full quota times",
        _ok_829,
        "" if _ok_829 else f"fb={_fb_ok_829} logo={_logo_ok_829} cards={_cards_ok_829}",
    )
except Exception as e:
    report("8.29 Antigravity logo renderer, callsign-only QUOTA cards & full quota times", False, str(e))

# 8.30 AgentFSMonitor T3 deduplication (3 delegated workers == 3 RUN) & AGY CLI / AGY 2.0 multi-root
try:
    import sqlite3 as _sq_830
    import time as _tm_830
    _orig_t3_db_830 = _mon.T3_STATE_DB
    _orig_gem_830 = _mon.GEMINI_DIR
    _orig_agy_830 = _mon.ANTIGRAVITY_DIR
    _t3_dedup_ok = False
    _multi_root_ok = False
    try:
        with tempfile.TemporaryDirectory() as _td830:
            # 1) Build fake T3 statev2.sqlite with 1 parent + 3 delegated children in BOTH runs & subagents
            _db830 = os.path.join(_td830, "statev2.sqlite")
            _con830 = _sq_830.connect(_db830)
            _con830.execute("CREATE TABLE orchestration_v2_projection_threads (thread_id TEXT, title TEXT)")
            _con830.execute(
                "CREATE TABLE orchestration_v2_projection_runs "
                "(run_id TEXT, thread_id TEXT, status TEXT, requested_at TEXT, completed_at TEXT, provider_instance_id TEXT)"
            )
            _con830.execute(
                "CREATE TABLE orchestration_v2_projection_subagents "
                "(subagent_id TEXT, thread_id TEXT, run_id TEXT, child_thread_id TEXT, origin TEXT, "
                "provider_instance_id TEXT, status TEXT, started_at TEXT, completed_at TEXT)"
            )
            _now_iso_830 = "2026-11-28T07:05:00.000Z"
            _con830.execute("INSERT INTO orchestration_v2_projection_threads VALUES ('parent-1', 'NOCHI')")
            for _i in (2, 3, 4):
                _ctid = f"thread:delegated-task:cmd:task-{_i}"
                _sid = f"node:delegated-task:cmd:task-{_i}"
                _inst = f"antigravity_{_i}"
                _con830.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?)", (_ctid, f"Worker agy{_i}"))
                _con830.execute(
                    "INSERT INTO orchestration_v2_projection_runs VALUES (?, ?, 'running', ?, NULL, ?)",
                    (f"run-c-{_i}", _ctid, _now_iso_830, _inst),
                )
                _con830.execute(
                    "INSERT INTO orchestration_v2_projection_subagents VALUES (?, 'parent-1', 'run-p-1', ?, 'app_owned', ?, 'running', ?, NULL)",
                    (_sid, _ctid, _inst, _now_iso_830),
                )
            # Parent also running simultaneously (e.g. while dispatching)
            _con830.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('run-p-1', 'parent-1', 'running', ?, NULL, 'antigravity_5')",
                (_now_iso_830,),
            )
            _con830.commit()
            _con830.close()

            # 2) Build fake multi-root GEMINI_DIR with APP 2.0 + CLI + CLI2 and active/locked sessions
            _gem830 = os.path.join(_td830, "gemini")
            _agy2_dir = os.path.join(_gem830, "antigravity")
            _cli1_dir = os.path.join(_gem830, "antigravity-cli")
            _cli2_dir = os.path.join(_gem830, "antigravity-cli-acc2")
            for _rd in (_agy2_dir, _cli1_dir, _cli2_dir):
                os.makedirs(os.path.join(_rd, "conversations"), exist_ok=True)
                os.makedirs(os.path.join(_rd, "presence"), exist_ok=True)
                os.makedirs(os.path.join(_rd, "brain"), exist_ok=True)
                os.makedirs(os.path.join(_rd, "annotations"), exist_ok=True)

            # Active APP 2.0 conversation (recent .db write)
            with open(os.path.join(_agy2_dir, "conversations", "cid-agy2-live.db"), "wb") as _f:
                _f.write(b"live")
            with open(os.path.join(_agy2_dir, "annotations", "cid-agy2-live.pbtxt"), "w", encoding="utf-8") as _f:
                _f.write('title:"APP 2.0 Live Chat"\n')
            # Same cid duplicated in CLI1 should NOT double-count
            with open(os.path.join(_cli1_dir, "conversations", "cid-agy2-live.db"), "wb") as _f:
                _f.write(b"dup")

            # Active CLI1 conversation + open locked CLI2 presence (WAIT)
            with open(os.path.join(_cli1_dir, "conversations", "cid-cli1-live.db"), "wb") as _f:
                _f.write(b"cli1")
            _lock_p = os.path.join(_cli2_dir, "presence", "cid-cli2-open.lock")
            _lock_fh = open(_lock_p, "wb")
            try:
                _mon.T3_STATE_DB = _db830
                _mon.GEMINI_DIR = _gem830
                _mon.ANTIGRAVITY_DIR = _agy2_dir
                _afm830 = _mon.AgentFSMonitor()
                _res830 = _afm830.poll()

                _t3_grps = [g for g in _res830["groups"] if g["kind"] == "T3"]
                _t3_dedup_ok = (
                    len(_t3_grps) == 1
                    and _t3_grps[0]["title"] == "NOCHI"
                    and len(_t3_grps[0]["children"]) == 3
                    and {c["meta"] for c in _t3_grps[0]["children"]} == {"agy2", "agy3", "agy4"}
                )
                _kinds_830 = {g["kind"] for g in _res830["groups"]}
                _cids_830 = [g["cid"] for g in _res830["groups"]]
                _multi_root_ok = (
                    "APP 2.0" in _kinds_830
                    and "CLI" in _kinds_830
                    and "CLI2" in _kinds_830
                    and _cids_830.count("cid-agy2-live") == 1
                    and _res830["run"] == 5   # 3 T3 workers + 1 APP 2.0 + 1 CLI1
                    and _res830["wait"] == 1  # 1 locked CLI2 session
                )
            finally:
                _lock_fh.close()
    finally:
        _mon.T3_STATE_DB = _orig_t3_db_830
        _mon.GEMINI_DIR = _orig_gem_830
        _mon.ANTIGRAVITY_DIR = _orig_agy_830

    _ok_830 = _t3_dedup_ok and _multi_root_ok
    report(
        "8.30 AgentFSMonitor T3 deduplication & AGY CLI/2.0 multi-root tracking",
        _ok_830,
        "" if _ok_830 else f"t3_dedup={_t3_dedup_ok} multi_root={_multi_root_ok}",
    )
except Exception as e:
    report("8.30 AgentFSMonitor T3 deduplication & AGY CLI/2.0 multi-root tracking", False, str(e))

# 8.31 _poll_agy_root filters IDLE/OFF subagent & swarm children without standalone leaks
try:
    import json as _js_831
    _orig_t3_db_831 = _mon.T3_STATE_DB
    _orig_gem_831 = _mon.GEMINI_DIR
    _orig_agy_831 = _mon.ANTIGRAVITY_DIR
    _ok_831 = False
    _detail_831 = ""
    try:
        with tempfile.TemporaryDirectory() as _td831:
            _gem831 = os.path.join(_td831, "gemini")
            _app2_dir = os.path.join(_gem831, "antigravity")
            for _sub in ("conversations", "presence", "brain", "annotations"):
                os.makedirs(os.path.join(_app2_dir, _sub), exist_ok=True)

            _now_831 = time.time()
            _old_11d = _now_831 - 11 * 86400

            # Parent A (APP 2.0 locked WAIT): has 11d-old IDLE subagent + recently killed OFF subagent
            _p1_cid = "parent-wait-only-old-subs"
            _p1_sa = os.path.join(_app2_dir, "brain", _p1_cid, ".system_generated", "subagents")
            os.makedirs(_p1_sa, exist_ok=True)
            with open(os.path.join(_app2_dir, "annotations", f"{_p1_cid}.pbtxt"), "w", encoding="utf-8") as _f:
                _f.write('title:"Parent With Old Subagents"\n')
            _p1_lock = os.path.join(_app2_dir, "presence", f"{_p1_cid}.lock")
            _p1_fh = open(_p1_lock, "wb")
            os.utime(_p1_lock, (_now_831 - 120, _now_831 - 120))

            _sub_idle_cid = "sub-idle-11d"
            _sub_idle_path = os.path.join(_p1_sa, f"{_sub_idle_cid}.json")
            with open(_sub_idle_path, "w", encoding="utf-8") as _f:
                _js_831.dump({
                    "conversationId": _sub_idle_cid,
                    "state": "completed",
                    "subagentDescriptor": {"typeName": "browser", "role": "ERP Login Operator"},
                }, _f)
            os.utime(_sub_idle_path, (_old_11d, _old_11d))
            # Give old IDLE subagent an active-looking lock too; all_child_cids must suppress standalone dup
            _sub_idle_lock = os.path.join(_app2_dir, "presence", f"{_sub_idle_cid}.lock")
            _sub_idle_fh = open(_sub_idle_lock, "wb")

            _sub_off_cid = "sub-off-killed"
            _sub_off_path = os.path.join(_p1_sa, f"{_sub_off_cid}.json")
            with open(_sub_off_path, "w", encoding="utf-8") as _f:
                _js_831.dump({
                    "conversationId": _sub_off_cid,
                    "state": "killed",
                    "subagentDescriptor": {"typeName": "research", "role": "Killed Sub"},
                }, _f)
            os.utime(_sub_off_path, (_now_831 - 30, _now_831 - 30))

            # Parent B (SWARM): 1 RUN worker + 1 11d-old IDLE worker + 1 killed OFF worker
            _p2_cid = "parent-swarm-mixed"
            _p2_sw = os.path.join(_app2_dir, "brain", _p2_cid, ".system_generated", "swarm")
            os.makedirs(_p2_sw, exist_ok=True)
            _w_run_cid = "worker-run-live"
            _w_idle_cid = "worker-idle-old"
            _w_off_cid = "worker-off-killed"
            _p2_mem = os.path.join(_p2_sw, "members.json")
            with open(_p2_mem, "w", encoding="utf-8") as _f:
                _js_831.dump({
                    "title": "Mixed Swarm",
                    "members": {
                        "w-run": {"conversation_id": _w_run_cid, "role": "worker", "wake_mode": "working"},
                        "w-idle": {"conversation_id": _w_idle_cid, "role": "worker", "wake_mode": "idle"},
                        "w-off": {"conversation_id": _w_off_cid, "role": "worker", "killed": True},
                    },
                }, _f)
            os.utime(_p2_mem, (_old_11d, _old_11d))
            with open(os.path.join(_app2_dir, "conversations", f"{_w_run_cid}.db"), "wb") as _f:
                _f.write(b"run")
            # Put recent .db on killed worker too; all_child_cids must suppress standalone dup
            with open(os.path.join(_app2_dir, "conversations", f"{_w_off_cid}.db"), "wb") as _f:
                _f.write(b"killed")

            try:
                _mon.T3_STATE_DB = os.path.join(_td831, "missing_statev2.sqlite")
                _mon.GEMINI_DIR = _gem831
                _mon.ANTIGRAVITY_DIR = _app2_dir
                _afm831 = _mon.AgentFSMonitor()
                _res831 = _afm831.poll()
            finally:
                _p1_fh.close()
                _sub_idle_fh.close()

            _grps_831 = {g["cid"]: g for g in _res831["groups"]}
            _g_p1 = _grps_831.get(_p1_cid)
            _g_p2 = _grps_831.get(_p2_cid)
            _all_child_ids_out = {c["cid"] for g in _res831["groups"] for c in g.get("children", [])}
            _no_dup_standalone = (
                _sub_idle_cid not in _grps_831
                and _sub_off_cid not in _grps_831
                and _w_idle_cid not in _grps_831
                and _w_off_cid not in _grps_831
                and _w_run_cid not in _grps_831
            )
            _p1_ok = (
                _g_p1 is not None
                and _g_p1["kind"] == "APP 2.0"
                and _g_p1["state"] == "WAIT"
                and _g_p1["children"] == []
                and _g_p1["ts"] <= _now_831 - 100
            )
            _p2_ok = (
                _g_p2 is not None
                and _g_p2["kind"] == "SWARM"
                and _g_p2["state"] == "RUN"
                and [c["cid"] for c in _g_p2["children"]] == [_w_run_cid]
            )
            _counts_ok = (
                _res831["run"] == 1
                and _res831["wait"] == 1
                and _res831["idle"] == 0
                and _res831["sub_total"] == 1
                and _sub_idle_cid not in _all_child_ids_out
                and _sub_off_cid not in _all_child_ids_out
                and _w_idle_cid not in _all_child_ids_out
                and _w_off_cid not in _all_child_ids_out
            )
            _ok_831 = _no_dup_standalone and _p1_ok and _p2_ok and _counts_ok
            if not _ok_831:
                _detail_831 = (
                    f"no_dup={_no_dup_standalone} p1={_p1_ok} p2={_p2_ok} counts={_counts_ok} "
                    f"run={_res831['run']} wait={_res831['wait']} idle={_res831['idle']} sub={_res831['sub_total']}"
                )
    finally:
        _mon.T3_STATE_DB = _orig_t3_db_831
        _mon.GEMINI_DIR = _orig_gem_831
        _mon.ANTIGRAVITY_DIR = _orig_agy_831

    report("8.31 _poll_agy_root filters IDLE/OFF children without standalone leaks", _ok_831, _detail_831)
except Exception as e:
    report("8.31 _poll_agy_root filters IDLE/OFF children without standalone leaks", False, str(e))

# 8.32 DONE green-pulse notifications (T3 SQLite + APP 2.0/CLI foreground + ack race + Nochi 2-LED UI)
try:
    import copy as _cp_832
    import json as _js_832
    import sqlite3 as _sq_832
    from datetime import datetime as _dt_832, timezone as _tz_832

    _orig_t3_db_832 = _mon.T3_STATE_DB
    _orig_gem_832 = _mon.GEMINI_DIR
    _orig_agy_832 = _mon.ANTIGRAVITY_DIR
    _orig_fg_832 = _mon._get_foreground_proc_name

    _t3_done_ok = False
    _t3_clear_ok = False
    _agy_done_ok = False
    _ui_done_ok = False
    _detail_832 = ""

    def _iso_832(ts_val):
        return _dt_832.fromtimestamp(ts_val, tz=_tz_832.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    try:
        with tempfile.TemporaryDirectory() as _td832:
            _now_832 = time.time()
            _db832 = os.path.join(_td832, "statev2.sqlite")
            _gem832 = os.path.join(_td832, "gemini_empty")
            _agy832 = os.path.join(_gem832, "antigravity")
            os.makedirs(_agy832, exist_ok=True)

            _con832 = _sq_832.connect(_db832)
            _con832.execute(
                "CREATE TABLE orchestration_v2_projection_threads "
                "(thread_id TEXT, title TEXT, archived_at TEXT, deleted_at TEXT, payload_json TEXT)"
            )
            _con832.execute(
                "CREATE TABLE orchestration_v2_projection_runs "
                "(run_id TEXT, thread_id TEXT, ordinal INTEGER, status TEXT, "
                "requested_at TEXT, completed_at TEXT, provider_instance_id TEXT)"
            )
            _con832.execute(
                "CREATE TABLE orchestration_v2_projection_subagents "
                "(subagent_id TEXT, thread_id TEXT, run_id TEXT, child_thread_id TEXT, origin TEXT, "
                "provider_instance_id TEXT, status TEXT, started_at TEXT, completed_at TEXT)"
            )

            # 1) Valid DONE top-level thread: completed 60s ago, visited 120s ago
            _t_done_comp = _iso_832(_now_832 - 60.0)
            _t_done_vis = _iso_832(_now_832 - 120.0)
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-done-1", "Top Completed Thread", _js_832.dumps({"lastVisitedAt": _t_done_vis})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-done-1', 't-done-1', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 90.0), _t_done_comp),
            )

            # 2) Settled thread -> MUST NOT count
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-settled", "Settled Thread", _js_832.dumps({"settledAt": _iso_832(_now_832 - 20.0)})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-set', 't-settled', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 50.0), _iso_832(_now_832 - 30.0)),
            )

            # 3) Archived thread -> MUST NOT count
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, ?, NULL, ?)",
                ("t-archived", "Archived Thread", _iso_832(_now_832 - 15.0), _js_832.dumps({})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-arch', 't-archived', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 40.0), _iso_832(_now_832 - 20.0)),
            )

            # 4) Lineage parentThreadId (non-fork) + sideChat -> MUST NOT count
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-child-lin", "Child Lineage", _js_832.dumps({"lineage": {"parentThreadId": "t-done-1", "relationshipToParent": "subagent"}})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-clin', 't-child-lin', 1, 'completed', ?, ?, 'antigravity_2')",
                (_iso_832(_now_832 - 40.0), _iso_832(_now_832 - 20.0)),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-sidechat", "SideChat Thread", _js_832.dumps({"lineage": {"parentThreadId": "t-done-1", "relationshipToParent": "fork", "sideChat": True}})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-side', 't-sidechat', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 40.0), _iso_832(_now_832 - 20.0)),
            )

            # 5) thread:delegated-task:* and thread:subagent:* -> MUST NOT count
            for _pfx_tid in ("thread:delegated-task:dt1", "thread:subagent:sa1"):
                _con832.execute(
                    "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                    (_pfx_tid, "Sub Thread", _js_832.dumps({})),
                )
                _con832.execute(
                    "INSERT INTO orchestration_v2_projection_runs VALUES (?, ?, 1, 'completed', ?, ?, 'antigravity_2')",
                    ("r-" + _pfx_tid, _pfx_tid, _iso_832(_now_832 - 40.0), _iso_832(_now_832 - 20.0)),
                )

            # 6) Older than 24h (>86400s) -> MUST NOT count
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-old-25h", "Old 25h Thread", _js_832.dumps({})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-old25', 't-old-25h', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 90100.0), _iso_832(_now_832 - 90000.0)),
            )

            # 7) Running thread that also has an older completed run -> ONLY RUN, NOT DONE
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-running-prev", "Running After Done", _js_832.dumps({"lastVisitedAt": _iso_832(_now_832 - 300.0)})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-rp-1', 't-running-prev', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 200.0), _iso_832(_now_832 - 180.0)),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-rp-2', 't-running-prev', 2, 'running', ?, NULL, 'antigravity')",
                (_iso_832(_now_832 - 10.0),),
            )

            # 8) Thread with old completed run (ordinal=1) and newer cancelled run (ordinal=2) -> NOT DONE
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, NULL, NULL, ?)",
                ("t-cancel-latest", "Cancelled Latest", _js_832.dumps({})),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-cl-1', 't-cancel-latest', 1, 'completed', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 200.0), _iso_832(_now_832 - 180.0)),
            )
            _con832.execute(
                "INSERT INTO orchestration_v2_projection_runs VALUES ('r-cl-2', 't-cancel-latest', 2, 'cancelled', ?, ?, 'antigravity')",
                (_iso_832(_now_832 - 50.0), _iso_832(_now_832 - 40.0)),
            )

            _con832.commit()
            _con832.close()

            _mon.T3_STATE_DB = _db832
            _mon.GEMINI_DIR = _gem832
            _mon.ANTIGRAVITY_DIR = _agy832
            _afm832 = _mon.AgentFSMonitor()
            _res_t3 = _afm832.poll()
            _t3_done_grps = [g for g in _res_t3["groups"] if g["state"] == "DONE"]
            _t3_run_grps = [g for g in _res_t3["groups"] if g["state"] == "RUN"]
            _t3_done_ok = (
                _res_t3["done"] == 1
                and _res_t3["run"] == 1
                and [g["cid"] for g in _t3_done_grps] == ["t-done-1"]
                and [g["cid"] for g in _t3_run_grps] == ["t-running-prev"]
            )

            # Visit t-done-1 (lastVisitedAt >= completed_at) -> DONE clears to 0
            _con832_u = _sq_832.connect(_db832)
            _con832_u.execute(
                "UPDATE orchestration_v2_projection_threads SET payload_json = ? WHERE thread_id = 't-done-1'",
                (_js_832.dumps({"lastVisitedAt": _iso_832(_now_832 - 50.0)}),),
            )
            _con832_u.commit()
            _con832_u.close()
            _res_t3_2 = _afm832.poll()
            _t3_clear_ok = (_res_t3_2["done"] == 0 and _res_t3_2["run"] == 1)

            # B) APP 2.0 transition RUN -> WAIT with non-matching vs matching foreground + ack_agy_done
            _gem_app = os.path.join(_td832, "gemini_app")
            _app2 = os.path.join(_gem_app, "antigravity")
            for _sub in ("conversations", "presence", "brain", "annotations"):
                os.makedirs(os.path.join(_app2, _sub), exist_ok=True)
            _db_c1 = os.path.join(_app2, "conversations", "cid-app-1.db")
            with open(_db_c1, "wb") as _f:
                _f.write(b"run")
            with open(os.path.join(_app2, "annotations", "cid-app-1.pbtxt"), "w", encoding="utf-8") as _f:
                _f.write('title:"App Session"\n')

            _fg_state = ["chrome.exe"]
            _mon._get_foreground_proc_name = lambda: _fg_state[0]
            _mon.T3_STATE_DB = os.path.join(_td832, "no_t3.sqlite")
            _mon.GEMINI_DIR = _gem_app
            _mon.ANTIGRAVITY_DIR = _app2

            _afm_agy = _mon.AgentFSMonitor()
            _r1 = _afm_agy.poll()
            # Transition RUN -> WAIT (age .db > 30s and hold presence lock) while fg is chrome.exe
            os.utime(_db_c1, (_now_832 - 60.0, _now_832 - 60.0))
            _lock_c1 = open(os.path.join(_app2, "presence", "cid-app-1.lock"), "wb")
            try:
                _r2 = _afm_agy.poll()
                _r2_cids = [g["cid"] for g in _r2["groups"]]
                # Switch fg to antigravity.exe -> clears DONE back to WAIT
                _fg_state[0] = "antigravity.exe"
                _r3 = _afm_agy.poll()

                # Trigger RUN -> WAIT again while fg is chrome.exe, then ack_agy_done() + stale strip
                _fg_state[0] = "chrome.exe"
                os.utime(_db_c1, (_now_832, _now_832))
                _r4 = _afm_agy.poll()
                _old_t = _now_832 - 60.0
                os.utime(_db_c1, (_old_t, _old_t))
                _r5 = _afm_agy.poll()
                _stale_snap = _cp_832.deepcopy(_r5)
                _afm_agy.ack_agy_done()
                _r6 = _afm_agy.poll()
                _stripped = _afm_agy.strip_acked_agy_done(_stale_snap)

                _agy_done_ok = (
                    _r1["run"] == 1 and _r1["done"] == 0
                    and _r2["done"] == 1 and _r2["run"] == 0 and _r2["wait"] == 0
                    and _r2_cids.count("cid-app-1") == 1
                    and _r3["done"] == 0 and _r3["wait"] == 1
                    and _r4["run"] == 1 and _r5["done"] == 1
                    and _r6["done"] == 0 and _r6["wait"] == 1
                    and _stripped is True and _stale_snap["done"] == 0 and _stale_snap["wait"] == 1
                )
            finally:
                _lock_c1.close()

            # C) UI _NochiWindow._draw & update_data tests (offscreen Tk + get_led_photo spy)
            import tkinter as _tk_832
            _root_832 = _tk_832.Tk()
            _root_832.withdraw()
            _led_calls_832 = []
            _orig_led_832 = _nui.get_led_photo

            def _spy_led_832(sz, bg_hex, fg_hex, glow=0.0):
                _led_calls_832.append((sz, bg_hex, fg_hex, round(float(glow), 2)))
                return _orig_led_832(sz, bg_hex, fg_hex, glow)

            _nui.get_led_photo = _spy_led_832
            try:
                _mon_d = {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040)}
                _pal_832 = _nui.THEMES["OLED"]
                _fnt_832 = _nui.FONT_PRESETS["Cascadia"]
                _nw = _nui._NochiWindow(_root_832, _mon_d, _pal_832, _fnt_832, None, None)
                _nw.win.withdraw()

                def _canvas_texts(_cv):
                    return [_cv.itemcget(i, "text") for i in _cv.find_all() if _cv.type(i) == "text"]

                # Case (a): run=1, done=1 -> 2 LEDs (#38bdf8 + #4ade80), 0 RUN/DONE text
                _led_calls_832.clear()
                _nw.update_data(_pal_832, _fnt_832, {"cpu": 10}, {"run": 1, "done": 1, "wait": 0}, [], 0)
                _tx_a = _canvas_texts(_nw.canvas)
                _cols_a = [c[2] for c in _led_calls_832[1:]]
                _case_a_ok = (
                    _nw.nochi_w == _nui._NOCHI_W_DEFAULT
                    and _cols_a == ["#38bdf8", "#4ade80"]
                    and not any(("RUN" in t or "DONE" in t or "WAIT" in t) for t in _tx_a)
                    and _nw._agent_led_ph is not None and _nw._agent_led2_ph is not None
                )

                # Case (b): wait=1, done=1 -> 2 LEDs (#f59e0b steady + #4ade80), 0 WAIT/DONE text
                _led_calls_832.clear()
                _nw.update_data(_pal_832, _fnt_832, {"cpu": 10}, {"run": 0, "done": 1, "wait": 1}, [], 0)
                _tx_b = _canvas_texts(_nw.canvas)
                _cols_b = [(c[2], c[3]) for c in _led_calls_832[1:]]
                _case_b_ok = (
                    _cols_b == [(_pal_832["warn"], 0.5), ("#4ade80", 1.0)]
                    and not any(("RUN" in t or "DONE" in t or "WAIT" in t) for t in _tx_b)
                    and _nw._agent_led_ph is not None and _nw._agent_led2_ph is not None
                )

                # Case (c): run=0, wait=0, done=2 -> "2 DONE" + 1 #4ade80 LED pulsing on phase 0/1
                _led_calls_832.clear()
                _nw.update_data(_pal_832, _fnt_832, {"cpu": 10}, {"run": 0, "done": 2, "wait": 0}, [], 0)
                _tx_c0 = _canvas_texts(_nw.canvas)
                _g0 = _led_calls_832[1:]
                _led_calls_832.clear()
                _nw.update_data(_pal_832, _fnt_832, {"cpu": 10}, {"run": 0, "done": 2, "wait": 0}, [], 1)
                _g1 = _led_calls_832[1:]
                _case_c_ok = (
                    _nw.nochi_w == _nui._NOCHI_W_ACTIVE
                    and "2 DONE" in _tx_c0
                    and _g0 == [(10, _pal_832["nochi_bg"], "#4ade80", 1.0)]
                    and _g1 == [(10, _pal_832["nochi_bg"], "#4ade80", 0.22)]
                    and _nw._agent_led2_ph is None
                )
                _ui_done_ok = _case_a_ok and _case_b_ok and _case_c_ok
                _nw.destroy()
            finally:
                _nui.get_led_photo = _orig_led_832
                _root_832.destroy()
    finally:
        _mon.T3_STATE_DB = _orig_t3_db_832
        _mon.GEMINI_DIR = _orig_gem_832
        _mon.ANTIGRAVITY_DIR = _orig_agy_832
        _mon._get_foreground_proc_name = _orig_fg_832

    _ok_832 = _t3_done_ok and _t3_clear_ok and _agy_done_ok and _ui_done_ok
    if not _ok_832:
        _detail_832 = f"t3_done={_t3_done_ok} t3_clear={_t3_clear_ok} agy_done={_agy_done_ok} ui_done={_ui_done_ok}"
    report("8.32 DONE green-pulse notifications (T3 SQLite + APP 2.0/CLI + ack race + 2-LED UI)", _ok_832, _detail_832)
except Exception as e:
    report("8.32 DONE green-pulse notifications (T3 SQLite + APP 2.0/CLI + ack race + 2-LED UI)", False, str(e))

# 8.33 Anti-aliased Nochi ULW + GDI handle leak + has_monitor_above + Hybrid Win11 DWM panel
try:
    import ctypes as _ct_833
    import inspect as _insp_833
    import tkinter as _tk_833
    from ctypes import wintypes as _wt_833

    _u32_833 = _nui.u32
    _gdi_833 = _nui.gdi32
    _k32_833 = _nui.k32
    _dwm_833 = _nui.dwmapi

    _u32_833.GetGuiResources.argtypes = [_wt_833.HANDLE, _wt_833.DWORD]
    _u32_833.GetGuiResources.restype = _wt_833.DWORD
    _k32_833.GetCurrentProcess.argtypes = []
    _k32_833.GetCurrentProcess.restype = _wt_833.HANDLE
    _gdi_833.CreateRectRgn.argtypes = [_ct_833.c_int] * 4
    _gdi_833.CreateRectRgn.restype = _wt_833.HRGN
    _u32_833.GetWindowRgn.argtypes = [_wt_833.HWND, _wt_833.HRGN]
    _u32_833.GetWindowRgn.restype = _ct_833.c_int
    _dwm_833.DwmGetWindowAttribute.argtypes = [_wt_833.HWND, _wt_833.DWORD, _ct_833.c_void_p, _wt_833.DWORD]
    _dwm_833.DwmGetWindowAttribute.restype = _ct_833.c_long

    def _get_rgn_code(_hwnd):
        _tmp = _gdi_833.CreateRectRgn(0, 0, 1, 1)
        try:
            return int(_u32_833.GetWindowRgn(_hwnd, _tmp))
        finally:
            if _tmp:
                _gdi_833.DeleteObject(_tmp)

    def _get_dwm_corner(_hwnd):
        _val = _ct_833.c_int(-1)
        _hr = _dwm_833.DwmGetWindowAttribute(_hwnd, 33, _ct_833.byref(_val), _ct_833.sizeof(_val))
        return _hr, int(_val.value)

    # A) render_nochi_bar_rgba: 1 state (DONE) + 2 dots (RUN+DONE)
    _pal_833 = _nui.THEMES["OLED"]
    _fnt_833 = _nui.FONT_PRESETS["Cascadia"]
    _br_833 = _nui._BOTTOM_R
    _h_833 = _nui._NOCHI_H

    _w_done = _nui._NOCHI_W_ACTIVE
    _img_done = _nui.render_nochi_bar_rgba(
        _w_done, _h_833, _br_833, _pal_833["nochi_bg"], _pal_833["nochi_border"], False,
        _fnt_833["mono"], _fnt_833["ui"],
        "#4ade80", 0.30, "CPU 12%", _pal_833["muted"],
        "12:34", _pal_833["text"],
        ((_w_done - 24, "#4ade80", 1.0),), badge_text="2 DONE", badge_col="#4ade80",
    )
    _w_two = _nui._NOCHI_W_DEFAULT
    _img_two = _nui.render_nochi_bar_rgba(
        _w_two, _h_833, _br_833, _pal_833["nochi_bg"], _pal_833["nochi_border"], True,
        _fnt_833["mono"], _fnt_833["ui"],
        "#4ade80", 0.30, "CPU 12%", _pal_833["muted"],
        "12:34", _pal_833["text"],
        ((_w_two - 40, "#38bdf8", 1.0), (_w_two - 24, "#4ade80", 1.0)),
        badge_text=None, badge_col=None,
    )

    def _check_aa_rgba(_img, _w, _h, _br):
        _px = _img.load()
        _corner_zero = (
            _px[0, 0][3] == 0
            and _px[_w - 1, 0][3] == 0
            and _px[0, _h - 1][3] == 0
            and _px[_w - 1, _h - 1][3] == 0
        )
        _center_opaque = (_px[_w // 2, _h // 2][3] == 255)
        _semi_alphas = 0
        for _yy in list(range(0, _br)) + list(range(_h - _br, _h)):
            for _xx in list(range(0, _br + 2)) + list(range(_w - _br - 2, _w)):
                _aa = _px[_xx, _yy][3]
                if 0 < _aa < 255:
                    _semi_alphas += 1
        return _corner_zero and _center_opaque and _semi_alphas > 0

    _rgba_done_ok = (_img_done.size == (_w_done, _h_833) and _check_aa_rgba(_img_done, _w_done, _h_833, _br_833))
    _rgba_two_ok = (_img_two.size == (_w_two, _h_833) and _check_aa_rgba(_img_two, _w_two, _h_833, _br_833))
    _rgba_ok = _rgba_done_ok and _rgba_two_ok

    # B) update_layered_pil_rgba: 50x loop -> 0 GDI object leak
    _gdi_ok = False
    _gdi_delta = -1
    _root_833 = _tk_833.Tk()
    _root_833.withdraw()
    try:
        _tw_833 = _tk_833.Toplevel(_root_833)
        _tw_833.overrideredirect(True)
        _tw_833.geometry(f"{_w_done}x{_h_833}+-2000+-2000")
        _tw_833.update_idletasks()
        _hwnd_ulw = _nui.get_top_hwnd(_tw_833)
        _nui.apply_toolwindow_style(_hwnd_ulw, layered=True)
        # Warmup once so internal caches settle before GDI handle baseline
        _warm_ok = _nui.update_layered_pil_rgba(_hwnd_ulw, _img_done, -2000, -2000, const_alpha=245)
        _hproc = _k32_833.GetCurrentProcess()
        _gdi_before = int(_u32_833.GetGuiResources(_hproc, 0))
        _loop_ok = True
        for _i_ulw in range(50):
            _im_use = _img_done if (_i_ulw % 2 == 0) else _img_two
            if not _nui.update_layered_pil_rgba(_hwnd_ulw, _im_use, -2000, -2000, const_alpha=245):
                _loop_ok = False
                break
        _gdi_after = int(_u32_833.GetGuiResources(_hproc, 0))
        _gdi_delta = _gdi_after - _gdi_before
        _err_guard_ok = (
            (_nui.update_layered_pil_rgba(0, _img_done, 0, 0) is False)
            and (_nui.update_layered_pil_rgba(_hwnd_ulw, None, 0, 0) is False)
        )
        _gdi_ok = _warm_ok and _loop_ok and (_gdi_delta == 0) and _err_guard_ok
        _tw_833.destroy()

        # C) has_monitor_above: horizontal pair -> False, stacked above -> True
        _orig_gm_833 = _nui.get_all_monitors_full
        try:
            _nui.get_all_monitors_full = lambda: [
                {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "is_primary": True},
                {"monitor": (1920, 0, 3840, 1080), "work": (1920, 0, 3840, 1040), "is_primary": False},
            ]
            _h_horiz = _nui.has_monitor_above(680, 0, 560, 8)
            _nui.get_all_monitors_full = lambda: [
                {"monitor": (0, -1080, 1920, 0), "work": (0, -1080, 1920, 0), "is_primary": False},
                {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "is_primary": True},
            ]
            _h_above = _nui.has_monitor_above(680, 0, 560, 8)
            _mon_above_ok = (_h_horiz is False) and (_h_above is True)
        finally:
            _nui.get_all_monitors_full = _orig_gm_833

        # D) _NochiWindow: WS_EX_LAYERED enabled, GetWindowRgn == 0, no attributes("-alpha")
        _nw_src_833 = _insp_833.getsource(_nui._NochiWindow)
        _nw_no_alpha_src = ("-alpha" not in _nw_src_833) and ("apply_top_flush_region" not in _nw_src_833)
        _mon_833 = {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "is_primary": True}
        _nw_833 = _nui._NochiWindow(_root_833, _mon_833, _pal_833, _fnt_833, None, None)
        try:
            _nw_ex = _u32_833.GetWindowLongW(_nw_833._hwnd, _nui._GWL_EXSTYLE)
            _nw_layered = bool(_nw_ex & _nui._WS_EX_LAYERED)
            _nw_rgn0 = (_get_rgn_code(_nw_833._hwnd) == 0)
            _nw_833.update_data(_pal_833, _fnt_833, {"cpu": 10}, {"run": 1, "done": 0, "wait": 0}, [], 0)
            _nw_w_act = (_nw_833.nochi_w == _nui._NOCHI_W_ACTIVE)
            _nw_833.update_data(_pal_833, _fnt_833, {"cpu": 10}, {"run": 0, "done": 0, "wait": 0}, [], 0)
            _nw_w_def = (_nw_833.nochi_w == _nui._NOCHI_W_DEFAULT)
            _nw_ok = _nw_no_alpha_src and _nw_layered and _nw_rgn0 and _nw_w_act and _nw_w_def
        finally:
            _nw_833.destroy()
    finally:
        _root_833.destroy()

    # E) _panel: Floating Dynamic Island -> GetWindowRgn == 0, DwmGetWindowAttribute(33) == 2 (Win11),
    #    _panel_top_inset == 0, win_y == mt + _ISLAND_TOP_GAP, _hitboxes and rendered items at y >= 0
    _panel_ok = False
    _panel_detail = ""
    _mod_833 = _load_app_module_headless("_agy_app_test_833")
    _orig_mod_hma = _mod_833.has_monitor_above
    _orig_style_833 = dict(_mod_833.ANIM_STYLES[_mod_833._DEFAULT_ANIM_STYLE])
    _app_833 = _mod_833.NochiApp(toggle_evt=None)
    try:
        _mod_833.has_monitor_above = lambda x, y, w, strip_h=8: False
        _mod_833.ANIM_STYLES[_mod_833._DEFAULT_ANIM_STYLE] = {
            **_orig_style_833,
            "expand_dur": 0.0,
            "collapse_dur": 0.0,
        }
        _app_833.anim_style = _mod_833._DEFAULT_ANIM_STYLE
        _app_833.pinned = True
        _mon_p = {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "is_primary": True}
        _app_833.expand_from_nochi(_mon_p, engaged=True)
        _phwnd = _app_833._panel_hwnd
        _p_rgn = _get_rgn_code(_phwnd)
        _p_hr, _p_corner = _get_dwm_corner(_phwnd)
        _p_inset = _app_833._panel_top_inset
        _p_rect = _nui.get_hwnd_rect(_phwnd)
        _exp_win_y = _mon_p["monitor"][1] + _nui._ISLAND_TOP_GAP
        _win_y_ok = (_p_rect is not None) and (_p_rect[1] == _exp_win_y)
        _hb_ok = bool(_app_833._hitboxes) and all(hb[1] >= _p_inset for hb in _app_833._hitboxes)
        _item_ys = []
        for _iid in _app_833.canvas.find_all():
            if _app_833.canvas.type(_iid) == "rectangle":
                _rc = _app_833.canvas.coords(_iid)
                if len(_rc) == 4 and int(round(_rc[0])) == 0 and int(round(_rc[1])) == 0:
                    continue
            _bb = _app_833.canvas.bbox(_iid)
            if _bb:
                _item_ys.append(_bb[1])
        _render_y_ok = bool(_item_ys) and all(yy >= _p_inset for yy in _item_ys)
        _app_833.collapse_to_nochi()
        _, _c_corner = _get_dwm_corner(_phwnd)
        _is_w11_833 = _nui.is_win11()
        _dwm_open_ok = (_p_hr == 0 and _p_corner == 2) if _is_w11_833 else True
        _collapse_ok = (not _app_833._is_open) and ((_c_corner == 1) if _is_w11_833 else True) and (_get_rgn_code(_phwnd) == 0)
        _panel_ok = (
            (_p_rgn == 0 if _is_w11_833 else True)
            and _dwm_open_ok
            and (_p_inset == 0)
            and _win_y_ok
            and _hb_ok
            and _render_y_ok
            and _collapse_ok
        )
        if not _panel_ok:
            _panel_detail = (
                f"rgn={_p_rgn} hr={_p_hr} corner={_p_corner} inset={_p_inset} "
                f"wy={_p_rect[1] if _p_rect else None}!={_exp_win_y} "
                f"hb={_hb_ok} ren_y={_render_y_ok} col={_collapse_ok}(cc={_c_corner})"
            )
    finally:
        _mod_833.has_monitor_above = _orig_mod_hma
        _mod_833.ANIM_STYLES[_mod_833._DEFAULT_ANIM_STYLE] = _orig_style_833
        _app_833._quit()

    _ok_833 = _rgba_ok and _gdi_ok and _mon_above_ok and _nw_ok and _panel_ok
    _detail_833 = "" if _ok_833 else (
        f"rgba={_rgba_ok} gdi={_gdi_ok}(delta={_gdi_delta}) "
        f"mon_above={_mon_above_ok} nw={_nw_ok} panel={_panel_ok}({_panel_detail})"
    )
    report("8.33 Anti-aliased Nochi ULW + 0-leak GDI + has_monitor_above + Hybrid DWM panel", _ok_833, _detail_833)
except Exception as e:
    report("8.33 Anti-aliased Nochi ULW + 0-leak GDI + has_monitor_above + Hybrid DWM panel", False, str(e))

# 8.34 DEVICES single-device center focus layout
try:
    _app_834 = _mod_833.NochiApp(toggle_evt=None)
    try:
        _app_834.devices_data = [
            {
                "id": "hid:3554:vxe",
                "name": "VXE Mouse",
                "level": 90,
                "charging": False,
                "connected": True,
                "transport": "2.4G",
            },
        ]
        _app_834._render()
        _w_834 = float(getattr(_app_834, "panel_w", 560))
        _x_name_1 = None
        _x_pct_1 = None
        for _iid in _app_834.canvas.find_all():
            if _app_834.canvas.type(_iid) == "text":
                _t = _app_834.canvas.itemcget(_iid, "text")
                _co = _app_834.canvas.coords(_iid)
                if _t == "VXE Mouse" and _co:
                    _x_name_1 = float(_co[0])
                elif _t == "90" and _co:
                    _x_pct_1 = float(_co[0])
        _single_centered = (
            _x_pct_1 is not None
            and _x_name_1 is not None
            and (_w_834 * 0.25) < _x_pct_1 < (_w_834 * 0.55)
            and (_x_name_1 > _x_pct_1 + 15.0)
        )

        _app_834.devices_data.append(
            {
                "id": "hid_kb:320f:5088",
                "name": "GMK81",
                "level": None,
                "charging": False,
                "connected": True,
                "transport": "2.4G",
            }
        )
        _app_834._render()
        _x_pct_2 = None
        for _iid in _app_834.canvas.find_all():
            if _app_834.canvas.type(_iid) == "text":
                if _app_834.canvas.itemcget(_iid, "text") == "90":
                    _co = _app_834.canvas.coords(_iid)
                    if _co:
                        _x_pct_2 = float(_co[0])
        _multi_left = (_x_pct_2 is not None and _x_pct_2 < 80.0)
        _ok_834 = _single_centered and _multi_left
        _det_834 = "" if _ok_834 else f"w={_w_834} x_pct_1={_x_pct_1} x_name_1={_x_name_1} x_pct_2={_x_pct_2}"
    finally:
        _app_834._quit()
    report("8.34 DEVICES single-device center focus layout", _ok_834, _det_834)
except Exception as e:
    report("8.34 DEVICES single-device center focus layout", False, str(e))

# 8.35 Pixel-locked DPI scaling + SETTINGS/QUOTA/DEVICES layout regression
try:
    _app_835 = _mod_833.NochiApp(toggle_evt=None)
    _issues_835 = []
    try:
        for _sz in (0, 7, 8, 9, 10, 11, 10.5, -8, -9, -11):
            _fu = _app_835._f_ui(_sz)
            _fm = _app_835._f_mono(_sz)
            if not (isinstance(_fu[1], int) and _fu[1] < 0 and isinstance(_fm[1], int) and _fm[1] < 0):
                _issues_835.append(f"non_neg_font({_sz}): {_fu}, {_fm}")

        _app_835.root.tk.call("tk", "scaling", 2.0)
        _orig_show_settings = _app_835._settings_open
        for _fn in ("Cascadia", "Verdana"):
            _app_835.font_name = _fn
            _app_835.fset = _nui.FONT_PRESETS[_fn]
            for _W in (500, 560, 760):
                for _op in (0.60, 1.00):
                    _app_835.panel_w = _W
                    _app_835._canvas_w = _W
                    _app_835._settings_open = True
                    _app_835.opacity = _op
                    _app_835.all_monitors = True
                    _app_835.hover_open = True
                    _app_835.autostart = True
                    _app_835._new_slot_badge_text = "+1 NEW"
                    _app_835._new_slot_badge_until = 9999999999.0
                    _app_835._new_slot_emails = {"a@b.c", "b@b.c"}
                    _app_835.devices_data = [
                        {"id": "d1", "name": "VXE Mouse", "level": 100, "charging": False, "connected": True, "transport": "2.4G"},
                        {"id": "d2", "name": "Keychron", "level": 98, "charging": False, "connected": True, "transport": "BT"},
                        {"id": "d3", "name": "Headset", "level": 61, "charging": True, "connected": True, "transport": "2.4G"},
                    ]
                    _app_835.quota_results = [
                        {
                            "slot_num": 1, "short_label": "agy1", "email": "a@b.c",
                            "gem_w": 1.0, "gem_rst": "6d23h",
                            "gem_5h": 0.98, "gem_5h_rst": "4h59m",
                            "cl_w": 0.61, "cl_rst": "5d15h",
                            "cl_5h": 1.0, "cl_5h_rst": "4h59m",
                        },
                        {
                            "slot_num": 2, "short_label": "agy2", "email": "b@b.c",
                            "gem_w": 0.98, "gem_rst": "6d23h",
                            "gem_5h": 0.61, "gem_5h_rst": "4h59m",
                            "cl_w": 1.0, "cl_rst": "5d15h",
                            "cl_5h": 0.98, "cl_5h_rst": "4h59m",
                        },
                    ]
                    _app_835._render()
                    _c835 = _app_835.canvas
                    _seg_x1 = 10 + 10 + 66
                    _texts_835 = [
                        (_iid, _c835.itemcget(_iid, "text"), _c835.bbox(_iid), _c835.coords(_iid))
                        for _iid in _c835.find_all()
                        if _c835.type(_iid) == "text"
                    ]
                    _left_lbls = {"SYSTEM", "WIDTH", "THEME", "FONT", "MOTION", "DEV POLL", "MODULES", "OPACITY"}
                    for _iid, _txt, _bb, _co in _texts_835:
                        if _txt in _left_lbls or _txt.endswith("ms"):
                            if _bb and _bb[2] >= _seg_x1:
                                _issues_835.append(f"left_overflow({_fn},{_W},{_txt}): {_bb[2]}>={_seg_x1}")
                        if _txt == "OPACITY" and _bb and _app_835._slider_box:
                            if _bb[2] >= _app_835._slider_box[0] - 7:
                                _issues_835.append(f"opacity_left_touch({_fn},{_W}): {_bb[2]}>={_app_835._slider_box[0] - 7}")
                        if _txt == f"{int(round(_op * 100))}%" and _bb and _app_835._slider_box:
                            if _bb[0] <= _app_835._slider_box[2] + 7:
                                _issues_835.append(f"opacity_right_touch({_fn},{_W},{_op}): {_bb[0]}<={_app_835._slider_box[2] + 7}")
                    for _hx1, _hy1, _hx2, _hy2, _act in _app_835._hitboxes:
                        if _hx2 - _hx1 > 220:
                            continue
                        for _iid, _txt, _bb, _co in _texts_835:
                            if _bb and _co and _hx1 <= _co[0] <= _hx2 and _hy1 <= _co[1] <= _hy2:
                                if _bb[0] < _hx1 + 2 or _bb[2] > _hx2 - 2:
                                    _issues_835.append(f"btn_clip({_fn},{_W},{_txt}): {_bb} vs ({_hx1},{_hx2})")
                    if _W == 500 and _fn == "Verdana":
                        # CFG is a dedicated slide tab; verify HOME rings/QUOTA/DEVICES on HOME tab
                        _app_835._settings_open = False
                        _app_835._render()
                        _texts_home_835 = [
                            (_iid, _c835.itemcget(_iid, "text"), _c835.bbox(_iid), _c835.coords(_iid))
                            for _iid in _c835.find_all()
                            if _c835.type(_iid) == "text"
                        ]
                        for _iid, _txt, _bb, _co in _texts_home_835:
                            if _txt == "100":
                                _issues_835.append(f"text_100_drawn({_fn},{_W})")
                        _by_y = {}
                        for _iid, _txt, _bb, _co in _texts_home_835:
                            if _txt in ("AGY-W", "AGY-D", "CLD-W", "CLD-D", "6d23h", "4h59m", "5d15h") and _bb:
                                _by_y.setdefault(round(_co[1]), []).append((_txt, _bb))
                        for _ry, _items in _by_y.items():
                            _items.sort(key=lambda it: it[1][0])
                            for _a, _b in zip(_items, _items[1:]):
                                if _a[1][2] >= _b[1][0]:
                                    _issues_835.append(f"quota_overlap(y={_ry}): {_a} vs {_b}")
                        _seen_vals = {_txt for _, _txt, _, _ in _texts_home_835}
                        if "98" not in _seen_vals or "61" not in _seen_vals:
                            _issues_835.append(f"missing_ring_digits: {_seen_vals}")
                        _best_bb = [ _bb for _, _txt, _bb, _ in _texts_home_835 if "BEST" in _txt and _bb ]
                        _new_bb = [ _bb for _, _txt, _bb, _ in _texts_home_835 if _txt == "NEW" and _bb ]
                        if _best_bb and _new_bb:
                            for _nb in _new_bb:
                                for _bb2 in _best_bb:
                                    if abs(_nb[1] - _bb2[1]) < 10 and _nb[2] >= _bb2[0] and _nb[0] <= _bb2[2]:
                                        _issues_835.append(f"best_new_overlap: {_nb} vs {_bb2}")

        # Verify 100% ring uses #4ade80 green pixels
        _rph_100 = _nui.get_ring_photo(100, 26, 3, "#131319", "#22222c", "#4ade80")
        _has_green_100 = False
        for _py in range(26):
            for _px in range(26):
                _rgb = _rph_100._PhotoImage__photo.get(_px, _py)
                if isinstance(_rgb, str):
                    _rr, _gg, _bb_c = map(int, _rgb.split())
                else:
                    _rr, _gg, _bb_c = _rgb
                if _gg > 200 and _rr < 100 and _bb_c > 100:
                    _has_green_100 = True
                    break
            if _has_green_100:
                break
        if not _has_green_100:
            _issues_835.append("ring_100_not_green")

        # Verify QUOTA (10) + NEW badge and 1-acc full-row BEST + NEW at W=500 Verdana
        _app_835.font_name = "Verdana"
        _app_835.fset = _nui.FONT_PRESETS["Verdana"]
        _app_835.panel_w = 500
        _app_835._canvas_w = 500
        _app_835._settings_open = False
        _app_835._new_slot_badge_text = "+1 NEW"
        _app_835._new_slot_badge_until = 9999999999.0
        _app_835._new_slot_emails = {"a@b.c"}
        _app_835.quota_results = [
            {
                "slot_num": i + 1, "short_label": f"agy{i+1}", "email": "a@b.c" if i == 0 else f"u{i}@b.c",
                "gem_w": 1.0, "gem_rst": "6d23h",
                "gem_5h": 0.98, "gem_5h_rst": "4h59m",
                "cl_w": 0.61, "cl_rst": "5d15h",
                "cl_5h": 0.91, "cl_5h_rst": "3h45m",
            }
            for i in range(10)
        ]
        _app_835._render()
        _qhdr_bb = None
        _qnew_bb = None
        for _iid in _app_835.canvas.find_all():
            if _app_835.canvas.type(_iid) == "text":
                _t = _app_835.canvas.itemcget(_iid, "text")
                if _t == "QUOTA (10)":
                    _qhdr_bb = _app_835.canvas.bbox(_iid)
                elif _t == "+1 NEW":
                    _qnew_bb = _app_835.canvas.bbox(_iid)
        if not (_qhdr_bb and _qnew_bb and _qhdr_bb[2] < _qnew_bb[0]):
            _issues_835.append(f"quota_hdr_badge_overlap: {_qhdr_bb} vs {_qnew_bb}")
        _app_835.quota_results = _app_835.quota_results[:1]
        _app_835._render()
        _f_best_bb = None
        _f_new_bb = None
        for _iid in _app_835.canvas.find_all():
            if _app_835.canvas.type(_iid) == "text":
                _t = _app_835.canvas.itemcget(_iid, "text")
                if "BEST" in _t:
                    _f_best_bb = _app_835.canvas.bbox(_iid)
                elif _t == "NEW":
                    _f_new_bb = _app_835.canvas.bbox(_iid)
        if not (_f_best_bb and _f_new_bb and _f_new_bb[2] < _f_best_bb[0]):
            _issues_835.append(f"full_row_best_new_overlap: {_f_new_bb} vs {_f_best_bb}")
    finally:
        _app_835._quit()

    if len(_app_835._font_obj_cache) != 0 or len(_app_835._text_w_cache) != 0:
        _issues_835.append("font_caches_not_cleared_on_quit")

    _ok_835 = (len(_issues_835) == 0)
    _det_835 = "" if _ok_835 else "; ".join(_issues_835[:6])
    report("8.35 Pixel-locked DPI scaling + SETTINGS/QUOTA/DEVICES layout regression", _ok_835, _det_835)
except Exception as e:
    report("8.35 Pixel-locked DPI scaling + SETTINGS/QUOTA/DEVICES layout regression", False, str(e))

# 8.36 Conditional Claude ring hiding (has_claude) + 2/4-bucket quota layout & scoring
try:
    import json as _json_836
    from datetime import datetime as _dt_836, timedelta as _td_836, timezone as _tz_836

    class _FakeResp836:
        def __init__(self, obj):
            self._raw = _json_836.dumps(obj).encode("utf-8")
        def read(self):
            return self._raw
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    _iso_gem_836 = (_dt_836.now(_tz_836.utc) + _td_836(hours=4, minutes=10, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _iso_gemw_836 = (_dt_836.now(_tz_836.utc) + _td_836(days=6, hours=12, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _iso_cl_836 = (_dt_836.now(_tz_836.utc) + _td_836(days=5, hours=3, seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

    _issues_836 = []
    _orig_tok_836 = _mon._get_valid_token_from_file
    _orig_open_836 = _mon.urllib.request.urlopen
    _acc_836 = {
        "label": "#1",
        "slot_num": 1,
        "short_label": "agy1",
        "email": "cl_hide_test@example.com",
        "path": r"C:\fake\slot_1.dat",
    }
    try:
        _mon._get_valid_token_from_file = lambda p, fallback_email="", timeout=8.0: ("tok836", "cl_hide_test@example.com", "")
        _mode_836 = {"case": "a"}

        def _fake_urlopen_836(req, timeout=5.0):
            url = getattr(req, "full_url", str(req))
            c = _mode_836["case"]
            if "daily-cloudcode-pa" in url:
                if c in ("a", "b_aicode_rst", "b_aicode_frac"):
                    return _FakeResp836({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 0.90, "resetTime": _iso_gemw_836},
                        {"bucketId": "gemini-5h", "remainingFraction": 0.85, "resetTime": _iso_gem_836},
                    ]}]}})
                if c == "a_legacy":
                    return _FakeResp836({"buckets": [
                        {"modelId": "gemini-4-hydrogen-sonar", "remainingFraction": 0.88, "resetTime": _iso_gem_836},
                    ]})
                if c == "b_daily":
                    return _FakeResp836({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 0.90, "resetTime": _iso_gemw_836},
                        {"bucketId": "gemini-5h", "remainingFraction": 0.85, "resetTime": _iso_gem_836},
                        {"bucketId": "3p-weekly", "remainingFraction": 0.70, "resetTime": _iso_cl_836},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": _iso_gem_836},
                    ]}]}})
                if c == "c":
                    raise RuntimeError("daily timeout")
                if c == "d":
                    return _FakeResp836({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0},
                        {"bucketId": "gemini-5h", "remainingFraction": 0.95, "resetTime": _iso_gem_836},
                    ]}]}})
            elif "aicode.googleapis.com" in url:
                if c in ("a", "a_legacy", "b_daily", "c"):
                    return _FakeResp836({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0},
                        {"bucketId": "gemini-5h", "remainingFraction": 1.0},
                        {"bucketId": "3p-weekly", "remainingFraction": 1.0},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0},
                    ]}]}})
                if c == "b_aicode_rst":
                    return _FakeResp836({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0},
                        {"bucketId": "gemini-5h", "remainingFraction": 1.0},
                        {"bucketId": "3p-weekly", "remainingFraction": 1.0, "resetTime": _iso_cl_836},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0},
                    ]}]}})
                if c == "b_aicode_frac":
                    return _FakeResp836({"quotaSummary": {"groups": [{"buckets": [
                        {"bucketId": "gemini-weekly", "remainingFraction": 1.0},
                        {"bucketId": "gemini-5h", "remainingFraction": 1.0},
                        {"bucketId": "3p-weekly", "remainingFraction": 0.65},
                        {"bucketId": "3p-5h", "remainingFraction": 1.0},
                    ]}]}})
                if c == "d":
                    raise RuntimeError("aicode down")
            raise RuntimeError("unexpected url: " + url)

        _mon.urllib.request.urlopen = _fake_urlopen_836

        # (a) Gemini-only daily + dummy 3p-* aicode -> has_claude is False, cl_* cleared
        for _ca in ("a", "a_legacy"):
            _mode_836["case"] = _ca
            _ra = _mon.fetch_account_quota(_acc_836, timeout=3.0)
            if not (
                _ra.get("has_claude") is False
                and _ra.get("cl_w") == 0.0
                and _ra.get("cl_5h") == 0.0
                and _ra.get("cl_rst") == ""
                and _ra.get("cl_5h_rst") == ""
                and _ra.get("gem_5h", 0) > 0.8
            ):
                _issues_836.append(f"case_{_ca}: {_ra}")

        # (b) daily has 3p-* OR aicode has real 3p-* (resetTime or frac < 0.999) -> has_claude is True
        for _cb in ("b_daily", "b_aicode_rst", "b_aicode_frac"):
            _mode_836["case"] = _cb
            _rb = _mon.fetch_account_quota(_acc_836, timeout=3.0)
            if _rb.get("has_claude") is not True:
                _issues_836.append(f"case_{_cb}: {_rb}")

        # (c) daily fails + aicode has 3p-* -> fail-open has_claude is True
        _mode_836["case"] = "c"
        _rc = _mon.fetch_account_quota(_acc_836, timeout=3.0)
        if _rc.get("has_claude") is not True:
            _issues_836.append(f"case_c: {_rc}")

        # (d) daily Gemini-only + aicode fails -> has_claude is False, no cl_rst='7d'
        _mode_836["case"] = "d"
        _rd = _mon.fetch_account_quota(_acc_836, timeout=3.0)
        if not (
            _rd.get("has_claude") is False
            and _rd.get("cl_w") == 0.0
            and _rd.get("cl_5h") == 0.0
            and _rd.get("cl_rst") == ""
            and _rd.get("cl_5h_rst") == ""
            and _rd.get("gem_rst") == "7d"
        ):
            _issues_836.append(f"case_d: {_rd}")
    finally:
        _mon._get_valid_token_from_file = _orig_tok_836
        _mon.urllib.request.urlopen = _orig_open_836

    # Render tests: _draw_quota_card / NochiApp._render at W = 500, 560, 760 + best_sc fairness
    _mod_836 = _load_app_module_headless("_agy_app_test_836")
    _app_836 = _mod_836.NochiApp(toggle_evt=None)
    try:
        _app_836.root.tk.call("tk", "scaling", 2.0)
        _app_836._settings_open = False
        _app_836._new_slot_badge_text = "+1 NEW"
        _app_836._new_slot_badge_until = 9999999999.0
        _app_836._new_slot_emails = {"a@b.c", "b@b.c"}

        def _make_q(slot_n, em, gw, g5, cw, c5, has_cl=None):
            d = {
                "slot_num": slot_n,
                "short_label": f"agy{slot_n}",
                "email": em,
                "gem_w": gw, "gem_rst": "6d23h",
                "gem_5h": g5, "gem_5h_rst": "4h59m",
                "cl_w": cw, "cl_rst": "5d15h" if cw > 0 else "",
                "cl_5h": c5, "cl_5h_rst": "3h45m" if c5 > 0 else "",
            }
            if has_cl is not None:
                d["has_claude"] = has_cl
            return d

        def _inspect_quota_layout(app_obj, expect_best_lbl, tag):
            qc = app_obj._q_canvas if app_obj._quota_total_h > 0 else app_obj.canvas
            # Locate each card header label (agyN) and inspect its card region
            texts = []
            for iid in qc.find_all():
                if qc.type(iid) == "text":
                    texts.append((qc.itemcget(iid, "text"), qc.bbox(iid), qc.coords(iid)))

            # Build per-card bounds from card headers (slot_lbl at qx1 + 25, qy1 + 11)
            n_q = len(app_obj.quota_results)
            W_now = app_obj._canvas_w
            pad = 10
            needs_sc = (app_obj._quota_total_h > 0)
            inner_w = (W_now - 2 * pad) - (24 if needs_sc else 16)
            gap_q = 6
            sub_w_2col = (inner_w - gap_q) / 2.0
            card_by_lbl = {}
            for txt, bb, co in texts:
                if txt.startswith("agy") and txt[3:].isdigit() and bb and co:
                    qx1_est = float(co[0]) - 25.0
                    qy1_est = float(co[1]) - 11.0
                    # Determine whether this card is full-row or 2-col
                    is_full = (n_q == 1) or (n_q % 2 == 1 and len(card_by_lbl) == 0 and abs(qx1_est - (0.0 if needs_sc else (pad + 8.0))) < 4.0 and txt == expect_best_lbl)
                    # Check horizontally by matching all items inside same y-band [qy1, qy1+76]
                    card_by_lbl[txt] = (qx1_est, qy1_est, is_full)

            # Group card boundaries robustly using all rects/items or known slot positions
            # Reconstruct exact card boxes matching NochiApp._render
            orig_x = 0.0 if needs_sc else float(pad + 8)
            acc_h = 76.0
            row_gap_q = 4.0
            # Find y0 of first card from minimum qy1_est
            if not card_by_lbl:
                _issues_836.append(f"no_cards_found({tag})")
                return
            orig_y = min(v[1] for v in card_by_lbl.values())

            best_idx_exp = next(
                (i for i, rq in enumerate(app_obj.quota_results) if rq["short_label"] == expect_best_lbl),
                -1,
            )

            boxes = []
            if n_q == 1:
                boxes.append((app_obj.quota_results[0], orig_x, orig_y, orig_x + inner_w, orig_y + acc_h, True, 0 == best_idx_exp))
            elif n_q % 2 == 1:
                hero_i = best_idx_exp if best_idx_exp >= 0 else 0
                boxes.append((app_obj.quota_results[hero_i], orig_x, orig_y, orig_x + inner_w, orig_y + acc_h, True, hero_i == best_idx_exp))
                rest = [i for i in range(n_q) if i != hero_i]
                for gi, oi in enumerate(rest):
                    rr = 1 + (gi // 2)
                    cc = gi % 2
                    x1 = orig_x + cc * (sub_w_2col + gap_q)
                    y1 = orig_y + rr * (acc_h + row_gap_q)
                    boxes.append((app_obj.quota_results[oi], x1, y1, x1 + sub_w_2col, y1 + acc_h, False, False))
            else:
                for i, rq in enumerate(app_obj.quota_results):
                    rr = i // 2
                    cc = i % 2
                    x1 = orig_x + cc * (sub_w_2col + gap_q)
                    y1 = orig_y + rr * (acc_h + row_gap_q)
                    boxes.append((rq, x1, y1, x1 + sub_w_2col, y1 + acc_h, False, i == best_idx_exp))

            found_best_lbl = None
            for rq, x1, y1, x2, y2, is_full, exp_best in boxes:
                slbl = rq["short_label"]
                has_cl = bool(rq.get("has_claude", True))
                card_texts = [
                    (txt, bb, co) for txt, bb, co in texts
                    if bb and co and (x1 - 1 <= co[0] <= x2 + 1) and (y1 - 1 <= co[1] <= y2 + 1)
                ]
                lbl_set = [t for t, _, _ in card_texts]
                if "AGY-W" not in lbl_set or "AGY-D" not in lbl_set:
                    _issues_836.append(f"missing_agy({tag},{slbl}): {lbl_set}")
                if has_cl:
                    if "CLD-W" not in lbl_set or "CLD-D" not in lbl_set:
                        _issues_836.append(f"missing_cld({tag},{slbl}): {lbl_set}")
                else:
                    if "CLD-W" in lbl_set or "CLD-D" in lbl_set:
                        _issues_836.append(f"unexpected_cld({tag},{slbl}): {lbl_set}")
                has_best_txt = any("BEST" in t for t in lbl_set)
                if exp_best:
                    found_best_lbl = slbl
                if exp_best != has_best_txt:
                    _issues_836.append(f"best_mismatch({tag},{slbl}): exp={exp_best} got={has_best_txt}")

                # Check border clipping and horizontal overlap per row inside card
                by_row = {}
                for t, bb, co in card_texts:
                    if bb[0] < x1 + 1 or bb[2] > x2 - 1 or bb[1] < y1 or bb[3] > y2:
                        _issues_836.append(f"card_clip({tag},{slbl},{t}): bb={bb} box=({x1},{y1},{x2},{y2})")
                    rkey = round(float(co[1]) / 6.0)
                    by_row.setdefault(rkey, []).append((t, bb))
                for rk, ritems in by_row.items():
                    ritems.sort(key=lambda it: it[1][0])
                    for ia, ib in zip(ritems, ritems[1:]):
                        if ia[1][2] >= ib[1][0]:
                            _issues_836.append(f"card_overlap({tag},{slbl},row={rk}): {ia} vs {ib}")

            if expect_best_lbl is not None and (found_best_lbl or "") != expect_best_lbl:
                _issues_836.append(f"best_winner({tag}): exp={expect_best_lbl!r} got={found_best_lbl!r}")

        for _fn in ("Cascadia", "Verdana"):
            _app_836.font_name = _fn
            _app_836.fset = _nui.FONT_PRESETS[_fn]
            for _W in (500, 560, 760):
                _app_836.panel_w = _W
                _app_836._canvas_w = _W

                # 1) Single account with has_claude=False (full-row BEST)
                _app_836.quota_results = [_make_q(1, "a@b.c", 0.90, 0.80, 0.0, 0.0, has_cl=False)]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy1", f"1acc_no_cl_{_fn}_{_W}")

                # The 5h + Claude tier wins before comparing remaining fractions.
                _app_836.quota_results = [
                    _make_q(1, "a@b.c", 0.90, 0.80, 0.0, 0.0, has_cl=False),
                    _make_q(2, "b@b.c", 0.50, 0.50, 0.50, 0.50, has_cl=True),
                    _make_q(3, "c@b.c", 0.70, 0.70, 0.0, 0.0, has_cl=False),
                ]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy2", f"3acc_claude_tier_{_fn}_{_W}")

                # Any eligible slot can win.
                _app_836.quota_results = [
                    _make_q(1, "a@b.c", 0.80, 0.80, 0.0, 0.0, has_cl=False),
                    _make_q(2, "b@b.c", 1.00, 1.00, 1.00, 1.00, has_cl=True),
                    _make_q(3, "c@b.c", 0.60, 0.60, 0.60, 0.60, has_cl=None),
                ]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy2", f"3acc_agy2_wins_{_fn}_{_W}")

                # Equal scores keep the first eligible card in display order.
                _app_836.quota_results = [
                    _make_q(1, "a1@b.c", 0.70, 0.70, 0.70, 0.70, has_cl=True),
                    _make_q(2, "a2@b.c", 1.00, 1.00, 1.00, 1.00, has_cl=True),
                    _make_q(3, "a3@b.c", 1.00, 1.00, 0.0, 0.0, has_cl=False),
                    _make_q(4, "a4@b.c", 1.00, 1.00, 1.00, 1.00, has_cl=True),
                    _make_q(5, "a5@b.c", 0.90, 0.90, 0.90, 0.90, has_cl=True),
                ]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy2", f"5acc_stable_tie_{_fn}_{_W}")

                # Removing the former primary slots still leaves eligible accounts.
                _app_836.quota_results = [
                    _make_q(2, "a2@b.c", 1.00, 1.00, 1.00, 1.00, has_cl=True),
                    _make_q(3, "a3@b.c", 0.95, 0.95, 0.0, 0.0, has_cl=False),
                    _make_q(4, "a4@b.c", 0.90, 0.90, 0.90, 0.90, has_cl=True),
                ]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy2", f"3acc_no_primary_{_fn}_{_W}")

                # 4) 2 accounts 2-col mixed (has_claude=False vs has_claude=True)
                _app_836.quota_results = [
                    _make_q(1, "a@b.c", 0.90, 0.80, 0.0, 0.0, has_cl=False),
                    _make_q(2, "b@b.c", 0.50, 0.50, 0.50, 0.50, has_cl=True),
                ]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy2", f"2acc_mixed_{_fn}_{_W}")

                # 5) 8 accounts scrollable _q_canvas mixed
                _app_836.quota_results = [
                    _make_q(i + 1, f"u{i}@b.c", 0.90 - i * 0.05, 0.85 - i * 0.05,
                            0.0 if (i % 2 == 0) else 0.70, 0.0 if (i % 2 == 0) else 0.65,
                            has_cl=(i % 2 != 0))
                    for i in range(8)
                ]
                _app_836._render()
                _inspect_quota_layout(_app_836, "agy2", f"8acc_scroll_{_fn}_{_W}")
    finally:
        _app_836._quit()

    _ok_836 = (len(_issues_836) == 0)
    _det_836 = "" if _ok_836 else "; ".join(_issues_836[:8])
    report("8.36 Conditional Claude ring hiding (has_claude) + 2/4-bucket layout & best_sc", _ok_836, _det_836)
except Exception as e:
    report("8.36 Conditional Claude ring hiding (has_claude) + 2/4-bucket layout & best_sc", False, str(e))

# 8.37 Codex quota integration (read-only auth, RAM refresh, render & BEST/email isolation)
try:
    import base64 as _b64_837
    import json as _json_837
    import os as _os_837
    import shutil as _shutil_837
    import tempfile as _tmp_837
    import time as _time_837

    def _mk_jwt_837(payload_obj):
        hdr = _b64_837.urlsafe_b64encode(b'{"alg":"RS256","typ":"JWT"}').decode("ascii").rstrip("=")
        pay = _b64_837.urlsafe_b64encode(_json_837.dumps(payload_obj).encode("utf-8")).decode("ascii").rstrip("=")
        return f"{hdr}.{pay}.sig837"

    class _FakeResp837:
        def __init__(self, obj):
            self._raw = _json_837.dumps(obj).encode("utf-8")
        def read(self):
            return self._raw
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    _issues_837 = []
    _tmpd_837 = _tmp_837.mkdtemp(prefix="nochi_codex_837_")
    _auth_path_837 = _os_837.path.join(_tmpd_837, "auth.json")
    _orig_cdx_file_837 = _mon.CODEX_AUTH_FILE
    _orig_slots_837 = _mon.SLOTS_FILE
    _orig_vault_837 = _mon.VAULT_DIR
    _orig_t3_837 = _mon.T3_PROVIDERS_DIR
    _orig_open_837 = _mon.urllib.request.urlopen

    try:
        _fake_email_837 = "CodexTest@example.com"
        _valid_exp_837 = int(_time_837.time()) + 3600
        _expired_exp_837 = int(_time_837.time()) - 600
        _auth_obj_valid = {
            "auth_mode": "chatgpt",
            "tokens": {
                "id_token": _mk_jwt_837({
                    "email": _fake_email_837,
                    "https://api.openai.com/auth": {"chatgpt_account_id": "acct_837"},
                }),
                "access_token": _mk_jwt_837({"exp": _valid_exp_837, "client_id": "cid_837"}),
                "refresh_token": "rt_837_initial",
                "account_id": "acct_837",
            },
        }
        with open(_auth_path_837, "w", encoding="utf-8") as _f_837:
            _json_837.dump(_auth_obj_valid, _f_837)
        _orig_bytes_837 = open(_auth_path_837, "rb").read()
        _orig_mtime_837 = _os_837.stat(_auth_path_837).st_mtime_ns

        _mon.CODEX_AUTH_FILE = _auth_path_837
        _mon.SLOTS_FILE = _os_837.path.join(_tmpd_837, "missing_slots.json")
        _mon.VAULT_DIR = _os_837.path.join(_tmpd_837, "missing_vault")
        _mon.T3_PROVIDERS_DIR = _os_837.path.join(_tmpd_837, "missing_t3")

        _parsed_837 = _mon._read_codex_auth(_auth_path_837)
        if not _parsed_837 or _parsed_837.get("email") != _fake_email_837 or _parsed_837.get("account_id") != "acct_837":
            _issues_837.append(f"read_codex_auth_bad: {_parsed_837}")

        _res_em_837 = _mon.resolve_t3_instance_emails({"codex"})
        if _res_em_837 != {_fake_email_837.lower()}:
            _issues_837.append(f"resolve_t3_codex_bad: {_res_em_837}")

        _disc_837 = _mon.discover_all_accounts()
        if len(_disc_837) != 1 or _disc_837[0].get("provider") != "codex" or _disc_837[0].get("short_label") != "codex":
            _issues_837.append(f"discover_codex_bad: {_disc_837}")

        _mode_837 = {"case": "normal", "refresh_calls": 0, "seen_auth": ""}

        def _fake_urlopen_837(req, timeout=6.0):
            url = getattr(req, "full_url", str(req))
            c = _mode_837["case"]
            if "oauth/token" in url:
                _mode_837["refresh_calls"] += 1
                _time_837.sleep(0.025)
                return _FakeResp837({
                    "access_token": _mk_jwt_837({"exp": int(_time_837.time()) + 7200}),
                    "refresh_token": "rt_837_ram_new",
                    "expires_in": 7200,
                })
            if "wham/usage" in url:
                hdrs = {k.lower(): v for k, v in req.header_items()}
                _mode_837["seen_auth"] = hdrs.get("authorization", "")
                if c == "normal":
                    return _FakeResp837({
                        "email": _fake_email_837,
                        "plan_type": "plus",
                        "rate_limit": {
                            "limit_reached": False,
                            "primary_window": {"used_percent": 3, "reset_after_seconds": 17170},
                            "secondary_window": {"used_percent": 1, "reset_after_seconds": 579720},
                        },
                    })
                if c == "zero_used":
                    return _FakeResp837({
                        "email": _fake_email_837,
                        "rate_limit": {
                            "limit_reached": False,
                            "primary_window": {"used_percent": 0},
                            "secondary_window": {"used_percent": 0},
                        },
                    })
                if c == "limit_reached":
                    return _FakeResp837({
                        "email": _fake_email_837,
                        "rate_limit": {
                            "limit_reached": True,
                            "primary_window": {"used_percent": 25, "reset_after_seconds": 660},
                            "secondary_window": {"used_percent": 100, "reset_after_seconds": 86400},
                        },
                    })
                if c == "http_err":
                    raise RuntimeError("http 503 codex test")
            raise RuntimeError("unexpected url: " + url)

        _mon.urllib.request.urlopen = _fake_urlopen_837

        _acc_cdx_837 = _disc_837[0]
        _q_norm = _mon.fetch_codex_quota(_acc_cdx_837, timeout=3.0)
        if not (
            _q_norm.get("provider") == "codex"
            and _q_norm.get("has_claude") is False
            and abs(_q_norm.get("cdx_w", -1) - 0.99) < 1e-6
            and abs(_q_norm.get("cdx_5h", -1) - 0.97) < 1e-6
            and _q_norm.get("cdx_rst") == "6d17h"
            and _q_norm.get("cdx_5h_rst") == "4h46m"
        ):
            _issues_837.append(f"normal_quota_bad: {_q_norm}")
        if _os_837.stat(_auth_path_837).st_mtime_ns != _orig_mtime_837 or open(_auth_path_837, "rb").read() != _orig_bytes_837:
            _issues_837.append("auth_json_modified_normal")

        _mode_837["case"] = "zero_used"
        _q_zero = _mon.fetch_codex_quota(_acc_cdx_837, timeout=3.0)
        if not (
            _q_zero.get("cdx_w") == 1.0
            and _q_zero.get("cdx_5h") == 1.0
            and _q_zero.get("cdx_rst") == "7d"
            and _q_zero.get("cdx_5h_rst") == "5h"
        ):
            _issues_837.append(f"zero_used_bad: {_q_zero}")

        _mode_837["case"] = "limit_reached"
        _q_lim = _mon.fetch_codex_quota(_acc_cdx_837, timeout=3.0)
        if not (_q_lim.get("cdx_w") == 0.0 and _q_lim.get("cdx_5h") == 0.0
                and _q_lim.get("cdx_5h_rst") == "11m"):
            _issues_837.append(f"limit_reached_bad: {_q_lim}")

        _mode_837["case"] = "http_err"
        _q_err = _mon.fetch_codex_quota(_acc_cdx_837, timeout=3.0)
        if "error" not in _q_err or not _q_err["error"]:
            _issues_837.append(f"http_err_no_error: {_q_err}")

        # Expired JWT -> refresh into _CODEX_RAM_TOKENS only, auth.json stays untouched
        _auth_obj_exp = {
            "auth_mode": "chatgpt",
            "tokens": {
                "id_token": _mk_jwt_837({
                    "email": _fake_email_837,
                    "https://api.openai.com/auth": {"chatgpt_account_id": "acct_837"},
                }),
                "access_token": _mk_jwt_837({"exp": _expired_exp_837, "client_id": "cid_837"}),
                "refresh_token": "rt_837_initial",
                "account_id": "acct_837",
            },
        }
        with open(_auth_path_837, "w", encoding="utf-8") as _f_837:
            _json_837.dump(_auth_obj_exp, _f_837)
        _exp_bytes_837 = open(_auth_path_837, "rb").read()
        _exp_mtime_837 = _os_837.stat(_auth_path_837).st_mtime_ns
        _mode_837["case"] = "normal"
        _mode_837["refresh_calls"] = 0

        _q_ref1, _q_ref2 = _mon.fetch_all_quotas_concurrent([
            dict(_acc_cdx_837, instance_id="personal", short_label="Personal Codex"),
            dict(_acc_cdx_837, instance_id="work", short_label="Work Codex"),
        ], timeout=3.0)
        _norm_auth_p_837 = _os_837.path.normcase(_os_837.path.abspath(_auth_path_837))
        _ram_entry_837 = _mon._CODEX_RAM_TOKENS.get(_norm_auth_p_837)
        if (
            _mode_837["refresh_calls"] != 1
            or not _ram_entry_837
            or _ram_entry_837.get("refresh_token") != "rt_837_ram_new"
            or "error" in _q_ref1
            or "error" in _q_ref2
            or _q_ref1.get("short_label") != "Personal Codex"
            or _q_ref2.get("short_label") != "Work Codex"
        ):
            _issues_837.append(f"ram_refresh_bad: calls={_mode_837['refresh_calls']} ram={bool(_ram_entry_837)}")
        if _os_837.stat(_auth_path_837).st_mtime_ns != _exp_mtime_837 or open(_auth_path_837, "rb").read() != _exp_bytes_837:
            _issues_837.append("auth_json_modified_on_refresh")

        # Missing CODEX_AUTH_FILE must be harmless
        _mon.CODEX_AUTH_FILE = _os_837.path.join(_tmpd_837, "does_not_exist.json")
        if _mon.discover_all_accounts() != [] or _mon.resolve_t3_instance_emails({"codex"}) != set():
            _issues_837.append("missing_codex_not_harmless")
    finally:
        _mon.urllib.request.urlopen = _orig_open_837
        _mon.CODEX_AUTH_FILE = _orig_cdx_file_837
        _mon.SLOTS_FILE = _orig_slots_837
        _mon.VAULT_DIR = _orig_vault_837
        _mon.T3_PROVIDERS_DIR = _orig_t3_837
        with _mon._CODEX_RAM_LOCK:
            _mon._CODEX_RAM_TOKENS.pop(_os_837.path.normcase(_os_837.path.abspath(_auth_path_837)), None)
        _shutil_837.rmtree(_tmpd_837, ignore_errors=True)

    # Render tests: agy1..5 + codex (6 accounts) at W = 500, 560, 760 with Cascadia & Verdana
    _mod_837 = _load_app_module_headless("_agy_app_test_837")
    _app_837 = _mod_837.NochiApp(toggle_evt=None)
    try:
        _app_837.root.tk.call("tk", "scaling", 2.0)
        _app_837._settings_open = False
        _app_837._new_slot_badge_until = 0.0
        _app_837._new_slot_emails = set()

        # Verify get_codex_logo_photo returns a valid PhotoImage and _acc_sig separates same email
        _cdx_ph_837 = _nui.get_codex_logo_photo(14, "#0c0c10")
        if not isinstance(_cdx_ph_837, _nui.ImageTk.PhotoImage):
            _issues_837.append(f"codex_logo_invalid: {type(_cdx_ph_837)}")

        _sig_agy = _app_837._acc_sig({"provider": "antigravity", "email": "same@example.com", "path": "p1"})
        _sig_cdx = _app_837._acc_sig({"provider": "codex", "email": "same@example.com", "path": "p2"})
        if _sig_agy == _sig_cdx:
            _issues_837.append("acc_sig_same_email_collision")

        # Verify _merge_hot_quota_results isolates same email across providers
        _app_837.quota_results = [{
            "provider": "antigravity", "label": "#1", "slot_num": 1, "short_label": "agy1",
            "email": "same@example.com", "gem_w": 0.88, "gem_5h": 0.77, "cl_w": 0.66, "cl_5h": 0.55,
            "has_claude": True,
        }]
        _app_837._merge_hot_quota_results([
            {"provider": "antigravity", "label": "#1", "slot_num": 1, "short_label": "agy1", "email": "same@example.com", "path": "p1"},
            {"provider": "codex", "label": "codex", "slot_num": None, "short_label": "codex", "email": "same@example.com", "path": "p2"},
        ], [])
        if (
            len(_app_837.quota_results) != 2
            or _app_837.quota_results[1].get("provider") != "codex"
            or "error" not in _app_837.quota_results[1]
            or "gem_w" in _app_837.quota_results[1]
        ):
            _issues_837.append(f"hot_merge_cross_provider_bleed: {_app_837.quota_results}")

        _six_accs_837 = [
            {
                "provider": "antigravity", "slot_num": 1, "short_label": "agy1",
                "email": "same@example.com", "has_claude": True,
                "gem_w": 0.65, "gem_rst": "6d20h", "gem_5h": 0.60, "gem_5h_rst": "3h30m",
                "cl_w": 0.70, "cl_rst": "5d10h", "cl_5h": 0.65, "cl_5h_rst": "2h15m",
            },
            {
                "provider": "antigravity", "slot_num": 2, "short_label": "agy2",
                "email": "a2@example.com", "has_claude": True,
                "gem_w": 0.90, "gem_rst": "6d22h", "gem_5h": 0.90, "gem_5h_rst": "4h40m",
                "cl_w": 0.90, "cl_rst": "6d10h", "cl_5h": 0.90, "cl_5h_rst": "4h10m",
            },
            {
                "provider": "antigravity", "slot_num": 3, "short_label": "agy3",
                "email": "a3@example.com", "has_claude": False,
                "gem_w": 0.95, "gem_rst": "6d23h", "gem_5h": 0.95, "gem_5h_rst": "4h55m",
                "cl_w": 0.0, "cl_rst": "", "cl_5h": 0.0, "cl_5h_rst": "",
            },
            {
                "provider": "antigravity", "slot_num": 4, "short_label": "agy4",
                "email": "a4@example.com", "has_claude": True,
                "gem_w": 0.80, "gem_rst": "6d12h", "gem_5h": 0.75, "gem_5h_rst": "3h50m",
                "cl_w": 0.80, "cl_rst": "5d12h", "cl_5h": 0.80, "cl_5h_rst": "3h10m",
            },
            {
                "provider": "antigravity", "slot_num": 5, "short_label": "agy5",
                "email": "a5@example.com", "has_claude": True,
                "gem_w": 0.85, "gem_rst": "6d21h", "gem_5h": 0.85, "gem_5h_rst": "4h20m",
                "cl_w": 0.85, "cl_rst": "6d01h", "cl_5h": 0.85, "cl_5h_rst": "4h05m",
            },
            {
                "provider": "codex", "slot_num": None, "short_label": "codex", "label": "codex",
                "email": "same@example.com", "has_claude": False,
                "cdx_w": 1.0, "cdx_rst": "7d", "cdx_5h": 1.0, "cdx_5h_rst": "5h",
                "gem_w": 1.0, "gem_rst": "7d", "gem_5h": 1.0, "gem_5h_rst": "5h",
            },
        ]

        for _fn in ("Cascadia", "Verdana"):
            _app_837.font_name = _fn
            _app_837.fset = _nui.FONT_PRESETS[_fn]
            for _W in (500, 560, 760):
                _app_837.panel_w = _W
                _app_837._canvas_w = _W
                _app_837.quota_results = [dict(_q) for _q in _six_accs_837]
                _app_837._render()

                _qc = _app_837._q_canvas if _app_837._quota_total_h > 0 else _app_837.canvas
                _texts = [
                    (_qc.itemcget(iid, "text"), _qc.bbox(iid), _qc.coords(iid))
                    for iid in _qc.find_all()
                    if _qc.type(iid) == "text"
                ]
                _needs_sc = (_app_837._quota_total_h > 0)
                _pad = 10
                _inner_w = (_W - 2 * _pad) - (24 if _needs_sc else 16)
                _gap_q = 6
                _sub_w = (_inner_w - _gap_q) / 2.0
                _orig_x = 0.0 if _needs_sc else float(_pad + 8)
                _acc_h = 76.0
                _row_gap_q = 4.0
                _hdr_ys = [float(co[1]) - 11.0 for txt, _, co in _texts if txt in ("agy1", "codex") and co]
                if not _hdr_ys:
                    _issues_837.append(f"no_hdr_{_fn}_{_W}")
                    continue
                _orig_y = min(_hdr_ys)

                _seen_agy6 = any(txt == "agy6" for txt, _, _ in _texts)
                if _seen_agy6:
                    _issues_837.append(f"unexpected_agy6_{_fn}_{_W}")

                for _idx, _rq in enumerate(_app_837.quota_results):
                    _rr = _idx // 2
                    _cc = _idx % 2
                    _x1 = _orig_x + _cc * (_sub_w + _gap_q)
                    _y1 = _orig_y + _rr * (_acc_h + _row_gap_q)
                    _x2 = _x1 + _sub_w
                    _y2 = _y1 + _acc_h
                    _ct = [
                        (t, bb, co) for t, bb, co in _texts
                        if bb and co and (_x1 - 1 <= co[0] <= _x2 + 1) and (_y1 - 1 <= co[1] <= _y2 + 1)
                    ]
                    _lbls = [t for t, _, _ in _ct]
                    _sl = _rq["short_label"]
                    if _sl not in _lbls:
                        _issues_837.append(f"missing_lbl({_fn},{_W},{_sl}): {_lbls}")
                    if _rq.get("provider") == "codex":
                        if "CDX-W" not in _lbls or "CDX-D" not in _lbls:
                            _issues_837.append(f"missing_cdx({_fn},{_W}): {_lbls}")
                        if any(x in _lbls for x in ("CLD-W", "CLD-D", "AGY-W", "AGY-D")):
                            _issues_837.append(f"bad_cdx_bucket({_fn},{_W}): {_lbls}")
                        if "100" in _lbls:
                            _issues_837.append(f"cdx_100_text_shown({_fn},{_W})")
                        if any("BEST" in t for t in _lbls):
                            _issues_837.append(f"codex_stole_best({_fn},{_W})")
                    if _sl == "agy2" and not any("BEST" in t for t in _lbls):
                        _issues_837.append(f"agy2_missed_best({_fn},{_W}): {_lbls}")

                    _by_row = {}
                    for _t, _bb, _co in _ct:
                        if _bb[0] < _x1 + 1 or _bb[2] > _x2 - 1 or _bb[1] < _y1 or _bb[3] > _y2:
                            _issues_837.append(f"clip({_fn},{_W},{_sl},{_t}): {_bb}")
                        _rk = round(float(_co[1]) / 6.0)
                        _by_row.setdefault(_rk, []).append((_t, _bb))
                    for _rk, _ritems in _by_row.items():
                        _ritems.sort(key=lambda it: it[1][0])
                        for _ia, _ib in zip(_ritems, _ritems[1:]):
                            if _ia[1][2] >= _ib[1][0]:
                                _issues_837.append(f"overlap({_fn},{_W},{_sl}): {_ia} vs {_ib}")
    finally:
        _app_837._quit()

    if len(_nui._CODEX_LOGO_CACHE) != 0:
        _issues_837.append("codex_logo_cache_not_cleared_on_quit")

    _ok_837 = (len(_issues_837) == 0)
    _det_837 = "" if _ok_837 else "; ".join(_issues_837[:8])
    report("8.37 Codex quota integration (read-only auth, RAM refresh, render & isolation)", _ok_837, _det_837)
except Exception as e:
    report("8.37 Codex quota integration (read-only auth, RAM refresh, render & isolation)", False, str(e))

# 8.38 Weekly-only Starter detection and pooled quota cards
def _verify_starter_pool():
    from copy import deepcopy
    from datetime import datetime, timedelta, timezone
    from io import BytesIO
    import json
    from itertools import combinations
    import re
    from types import SimpleNamespace
    from unittest.mock import patch
    from urllib.error import HTTPError

    reset = (datetime.now(timezone.utc) + timedelta(days=6, hours=23, minutes=30)).isoformat()
    weekly = {"bucketId": "gemini-weekly", "remainingFraction": 1.0, "resetTime": reset}
    third_party = [{"bucketId": key, "remainingFraction": 1.0} for key in ("3p-weekly", "3p-5h")]
    payload = {
        "buckets": [{"model": {"modelId": f"gemini-{model}"}, "remainingFraction": 1.0} for model in
                    ("3.1-flash-image", "3.5-flash-lite", "3.8-flash")],
        "quotaSummary": {"groups": [
            {"displayName": "Gemini Models", "buckets": [weekly]},
            {"displayName": "Claude and GPT models", "buckets": third_party},
        ]},
    }

    def account(slot):
        return {"slot_num": slot, "short_label": f"agy{slot}", "email": f"slot{slot}@example.com", "path": "mock"}

    def fetch(data, slot, daily=None, project_daily=None):
        def urlopen(req, timeout):
            if req.full_url == _mon._DAILY_QUOTA_SUMMARY_URL:
                raw_body = (req.data or b"").decode("utf-8", errors="replace")
                if project_daily is not None and "aicode-consumers" in raw_body:
                    return BytesIO(json.dumps(project_daily).encode("ascii"))
                if daily is None:
                    raise HTTPError(req.full_url, 403, "Forbidden", None, None)
                return BytesIO(json.dumps(daily).encode("ascii"))
            if req.full_url == _mon._DAILY_LOAD_CODE_ASSIST_URL:
                if project_daily is not None:
                    return BytesIO(json.dumps({"cloudaicompanionProject": "aicode-consumers"}).encode("ascii"))
                raise HTTPError(req.full_url, 403, "Forbidden", None, None)
            assert req.full_url == _mon._AICODE_QUOTA_URL, req.full_url
            return BytesIO(json.dumps(data).encode("ascii"))

        with _mon._DAILY_PROJECT_LOCK:
            _mon._DAILY_PROJECT_CACHE.clear()
        with patch.object(_mon.urllib.request, "urlopen", side_effect=urlopen), patch.object(
            _mon, "_get_valid_token_from_file", return_value=("mock-token", account(slot)["email"], "")
        ):
            return _mon.fetch_account_quota(account(slot))

    # Starter project-scoped retry: 403 on '{}' -> loadCodeAssist -> retry with project returns real weekly fraction
    starter_real_rst = (datetime.now(timezone.utc) + timedelta(days=4, hours=3, minutes=30)).isoformat()
    starter_proj_daily = {
        "groups": [{"buckets": [{"bucketId": "gemini-weekly", "remainingFraction": 0.288, "resetTime": starter_real_rst}]}]
    }
    qr_proj = fetch(payload, 3, daily=None, project_daily=starter_proj_daily)
    assert qr_proj["weekly_only"] is True and qr_proj["has_5h"] is False and qr_proj["has_claude"] is False, qr_proj
    assert abs(qr_proj["gem_w"] - 0.288) < 1e-6 and qr_proj["gem_rst"] == "4d3h", qr_proj
    assert qr_proj["gem_5h"] == 0.0 and qr_proj["gem_5h_rst"] == "", qr_proj

    starters = [fetch(payload, slot) for slot in (3, 4)]
    starter_with_phantom_claude = deepcopy(payload)
    starter_with_phantom_claude["quotaSummary"]["groups"][1]["buckets"][0]["resetTime"] = reset
    projected_weekly = {"groups": [{"buckets": [weekly]}]}
    qr_stub = fetch(starter_with_phantom_claude, 5, project_daily=projected_weekly)
    assert qr_stub["weekly_only"] and not qr_stub["has_claude"] and not qr_stub["has_5h"], qr_stub
    assert fetch(starter_with_phantom_claude, 5)["weekly_only"]
    for qr in starters:
        assert qr["weekly_only"] is True and qr["has_5h"] is False and qr["has_claude"] is False, qr
        assert (qr["gem_w"], qr["gem_rst"]) == (1.0, "6d23h"), qr
        for value, countdown in (("gem_5h", "gem_5h_rst"), ("cl_w", "cl_rst"), ("cl_5h", "cl_5h_rst")):
            assert (qr[value], qr[countdown]) == (0.0, ""), qr
    assert _mon._fill_full_bucket_windows(dict(starters[0], gem_5h=1.0))["gem_5h_rst"] == ""

    for extra_model in ({"modelId": "gpt-oss-test"}, {"model": {"modelId": "claude-test"}}):
        with_model = dict(payload, buckets=payload["buckets"] + [extra_model])
        qr = fetch(with_model, 1)
        assert qr["has_claude"] is True and qr["weekly_only"] is False, qr
    for evidence in ({"remainingFraction": 0.98}, {"resetTime": reset}):
        with_evidence = deepcopy(payload)
        with_evidence["quotaSummary"]["groups"][0]["buckets"].append(
            {"bucketId": "gemini-5h", "remainingFraction": 1.0}
        )
        with_evidence["quotaSummary"]["groups"][1]["buckets"][0].update(evidence)
        qr = fetch(with_evidence, 1)
        assert qr["has_claude"] is True and qr["weekly_only"] is False, qr
    daily = {"groups": [{"buckets": [{"bucketId": "gemini-5h", "remainingFraction": 1.0}]}]}
    qr = fetch(payload, 2, daily=daily)
    assert qr["weekly_only"] is False and qr["has_5h"] is True and qr["has_claude"] is False, qr

    regular = dict(gem_w=0.7, gem_rst="4d0h", gem_5h=0.8, gem_5h_rst="4h6m",
                   cl_w=0.6, cl_rst="3d2h", cl_5h=0.9, cl_5h_rst="4h58m", has_claude=True)
    accounts = [dict(account(1), **regular), dict(account(2), **regular), *starters,
                dict(account(5), **regular), {"provider": "codex", "short_label": "codex",
                                             "email": "codex@example.com", "cdx_w": 0.99, "cdx_5h": 0.93}]
    accounts[1].update(has_claude=False, gem_w=0.99)
    original_accounts = deepcopy(accounts)
    mod = _load_app_module_headless("_agy_app_test_838")
    app = mod.NochiApp(toggle_evt=None)
    try:
        app._settings_open = False
        app._agents_expanded = False
        app._new_slot_badge_until = time.monotonic() + 60
        app._new_slot_emails = {starters[1]["email"]}
        app.root.tk.call("tk", "scaling", 2.0)
        app.quota_results = accounts

        def foreground_items(card_call):
            canvas, _, _, x1, y1, x2, y2 = card_call.args[:7]
            items = []
            for item in canvas.find_all():
                xy = canvas.coords(item)
                kind = canvas.type(item)
                if kind == "image" and canvas.itemcget(item, "anchor") == "nw":
                    continue  # Rounded card corners are part of the background.
                if kind in ("text", "image") and x1 < xy[0] < x2 and y1 < xy[1] < y2:
                    label = canvas.itemcget(item, "text") if kind == "text" else ""
                    items.append((label, canvas.bbox(item), xy, kind))
            return items

        for font in ("Cascadia", "Segoe", "Verdana", "Arial"):
            app.font_name = font
            app.fset = _nui.FONT_PRESETS[font]
            for width in (500, 560, 760):
                app.panel_w = app._canvas_w = width
                # Exercise both click handlers, including the scroll viewport.
                bounds = (0, 0, width, 490)
                app._active_mon = {"monitor": bounds, "work": bounds} if width == 560 else None
                with patch.object(app, "_draw_quota_card", wraps=app._draw_quota_card) as draw, patch.object(
                    mod, "get_ring_photo", wraps=mod.get_ring_photo
                ) as ring:
                    app._render()
                tag = (font, width)
                calls = draw.call_args_list
                assert len(calls) == 5, tag
                labels = [call.args[7]["short_label"] for call in calls]
                assert labels == ["agy1", "agy2", "agy3 + agy4", "agy5", "codex"], (tag, labels)
                assert [call.args[9] for call in calls] == [True, False, False, False, False], tag
                xs = [call.args[3] for call in calls]
                ys = [call.args[4] for call in calls]
                widths = [call.args[5] - call.args[3] for call in calls]
                assert xs[0] == xs[1] == xs[3] < xs[2] == xs[4], (tag, xs)
                assert ys[0] < ys[1] == ys[2] < ys[3] == ys[4], (tag, ys)
                assert all(abs(w - widths[1]) < 0.01 for w in widths[2:]) and widths[0] > 2 * widths[1], tag
                assert app.quota_results is accounts and app.quota_results == original_accounts, tag

                all_text = [cv.itemcget(item, "text") for cv in (app.canvas, app._q_canvas)
                            for item in cv.find_all() if cv.type(item) == "text"]
                pass_texts = {t for t in (app.current_pass, *getattr(app, "pass_history", ())) if t}
                non_pass_text = [label for label in all_text if label not in pass_texts]
                assert "QUOTA (6)" in all_text and not any(
                    "@" in label
                    or re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", label)
                    for label in non_pass_text
                ), tag
                full_rings = [call for call in ring.call_args_list if call.args[0] == 100]
                assert len(full_rings) == 2 and all(call.args[5] == "#4ade80" for call in full_rings), tag

                for call in calls:
                    _, _, _, x1, y1, x2, y2 = call.args[:7]
                    items = foreground_items(call)
                    for label, box, _, _ in items:
                        assert x1 <= box[0] < box[2] <= x2 and y1 <= box[1] < box[3] <= y2, (tag, label, box)
                    for (ta, a, pos_a, ka), (tb, b, pos_b, kb) in combinations(items, 2):
                        if pos_a == pos_b and ka != kb and (ta or tb).isdigit():
                            continue  # Partial rings intentionally contain a centered percentage.
                        assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (tag, ta, a, tb, b)

                pool = calls[2]
                assert pool.args[7]["members"] == starters and pool.args[10], tag
                items = foreground_items(pool)
                pool_text = [label for label, _, _, kind in items if kind == "text"]
                assert pool_text == ["agy3 + agy4", "NEW", "AGY3-W", "6d23h", "AGY4-W", "6d23h"], (tag, pool_text)
                canvas = pool.args[0]
                ring_centers = [xy for _, _, xy, kind in items if kind == "image" and xy[1] > ys[2] + 20]
                assert len(ring_centers) == 2, tag
                handler = app._on_q_click if canvas is app._q_canvas else app._on_click
                for member, (x, y) in zip(starters, ring_centers):
                    event = SimpleNamespace(x=int(x - canvas.canvasx(0)), y=int(y - canvas.canvasy(0)))
                    with patch.object(app, "_copy_to_clipboard") as copy:
                        handler(event)
                    copy.assert_called_once_with(member["email"])
                    notice = f"COPIED {member['short_label']}"
                    assert app._quota_notice == notice, tag
                    assert any(app.canvas.itemcget(i, "text") == notice for i in app.canvas.find_all()
                               if app.canvas.type(i) == "text"), tag

        app.quota_results = [starters[0], dict(starters[1], error="Token unavailable")]
        with patch.object(app, "_draw_quota_card", wraps=app._draw_quota_card) as draw:
            app._render()
        assert len(draw.call_args_list) == 2 and not any(call.args[7].get("is_starter_pool") for call in draw.call_args_list)
        single_text = [label for label, _, _, kind in foreground_items(draw.call_args_list[0]) if kind == "text"]
        assert single_text == ["agy3", "AGY-W", "6d23h"], single_text

        app.panel_w = app._canvas_w = 500
        extra_starters = [dict(starters[0], **account(slot)) for slot in (6, 7, 8, 9)]
        app.quota_results = [accounts[0], *starters, *extra_starters, accounts[-1]]
        with patch.object(app, "_draw_quota_card", wraps=app._draw_quota_card) as draw:
            app._render()
        pool = draw.call_args_list[1]
        assert pool.args[7]["short_label"] == "agy3..agy9"
        weekly_labels = [(label, xy[1]) for label, _, xy, _ in foreground_items(pool) if label.endswith("-W")]
        assert [label for label, _ in weekly_labels] == [f"AGY{slot}-W" for slot in (3, 4, 6, 7, 8, 9)]
        assert len({y for _, y in weekly_labels}) == 2, weekly_labels
    finally:
        app._quit()


try:
    _verify_starter_pool()
    report("8.38 Starter weekly-only quota and pooled card layout", True)
except Exception as e:
    report("8.38 Starter weekly-only quota and pooled card layout", False, str(e))

# 8.39 T3 provider configuration, credential watchers and result isolation
def _verify_dynamic_quota_discovery():
    import hashlib
    import json
    from io import BytesIO
    from pathlib import Path
    from urllib.error import HTTPError
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        providers = root / "providers"
        settings = root / "settings.json"
        slots = root / "slots.json"
        vault = root / "vault"
        default_codex = root / "codex-default.json"
        codex = root / "codex-shadow" / "auth.json"
        claude = root / "claude-custom" / ".credentials.json"
        bad_claude = root / "claude-invalid" / ".credentials.json"

        def write(path, data):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")

        def agy_token(email):
            return {"id_token_email": email, "token": {"refresh_token": "fixture"}}

        def t3_token(instance_id, email):
            digest = hashlib.sha256(instance_id.encode()).hexdigest()
            path = providers / "antigravity" / digest / "antigravity-acp" / "antigravity-oauth-token"
            write(path, agy_token(email))
            return path

        instance_id = "team-agy"
        managed_email = "managed@example.com"
        standalone_email = "standalone@example.com"
        agy_path = t3_token(instance_id, managed_email)
        t3_token("removed-before-start", "orphan@example.com")
        write(slots, {"1": managed_email, "2": standalone_email, "3": "orphan@example.com"})
        write(vault / "slot_1.dat", agy_token(managed_email))
        write(vault / "slot_2.dat", agy_token(standalone_email))
        write(vault / "slot_3.dat", agy_token("orphan@example.com"))
        write(default_codex, {"auth_mode": "chatgpt", "tokens": {"access_token": "fixture"}})
        write(codex, {"auth_mode": "chatgpt", "email": managed_email, "tokens": {"access_token": "fixture"}})
        write(claude, {"claudeAiOauth": {"accessToken": "fixture"}})
        write(bad_claude, {"claudeAiOauth": {"accessToken": 123}})
        instances = {
            instance_id: {"driver": "antigravity", "enabled": True, "displayName": "Team AGY"},
            "codex": {"driver": "codex", "enabled": False},
            "codex-team": {"driver": "codex", "displayName": "Work Codex",
                           "config": {"homePath": str(root), "shadowHomePath": str(codex.parent)}},
            "codex-off": {"driver": "codex", "config": {"enabled": False, "homePath": str(codex.parent)}},
            "codex-managed": {"driver": "codex", "config": {"setupMode": "managed"}},
            "claude-team": {"driver": "claudeAgent", "displayName": "Claude Team", "environment": [
                {"name": "CLAUDE_CONFIG_DIR", "value": str(claude.parent)}
            ]},
            "claude-invalid": {"driver": "claudeAgent", "config": {"homePath": str(bad_claude.parent)}},
            "unsupported": {"driver": "other", "enabled": True},
            "broken": ["invalid instance"],
        }
        write(settings, {"providerInstances": instances})

        with patch.multiple(_mon, SLOTS_FILE=str(slots), VAULT_DIR=str(vault),
                            T3_PROVIDERS_DIR=str(providers), CODEX_AUTH_FILE=str(default_codex)):
            def inventory():
                return {a["label"]: a for a in _mon.discover_all_accounts()}

            rows = inventory()
            assert set(rows) == {"#2", instance_id, "codex-team", "claude-team"}
            assert rows[instance_id]["short_label"] == "Team AGY"
            assert rows["codex-team"]["short_label"] == "Work Codex"
            assert Path(rows["codex-team"]["path"]) == codex
            assert rows["claude-team"]["short_label"] == "Claude Team"
            assert _mon.resolve_t3_instance_emails({instance_id, "codex-team"}) == {managed_email}
            assert _mon.check_accounts_changed() and not _mon.check_accounts_changed()

            settings.write_text('{"providerInstances":', encoding="utf-8")
            assert not _mon.check_accounts_changed() and inventory() == rows
            settings.unlink()
            assert not _mon.check_accounts_changed() and inventory() == rows
            write(settings, {"providerInstances": []})
            assert not _mon.check_accounts_changed() and inventory() == rows
            instances[instance_id]["displayName"] = "AGY Renamed"
            write(settings, {"providerInstances": instances})
            assert _mon.check_accounts_changed()
            assert inventory()[instance_id]["short_label"] == "AGY Renamed"

            write(vault / "slot_2.dat", dict(agy_token(standalone_email), revision=2))
            assert _mon.check_accounts_changed()
            assert inventory()["#2"]["credential_sig"] != rows["#2"]["credential_sig"]
            replacement = root / "replacement"
            write(replacement, {"claudeAiOauth": {"accessToken": "updated"}})
            replacement.replace(claude)
            assert _mon.check_accounts_changed()
            assert inventory()["claude-team"]["credential_sig"] != rows["claude-team"]["credential_sig"]
            codex.unlink()
            assert _mon.check_accounts_changed() and "codex-team" not in inventory()
            write(codex, {"auth_mode": "chatgpt", "tokens": {"access_token": "fixture"}})
            assert _mon.check_accounts_changed() and "codex-team" in inventory()

            agy_path.unlink()
            assert _mon.check_accounts_changed() and instance_id in inventory()
            instances[instance_id]["enabled"] = False
            write(settings, {"providerInstances": instances})
            assert _mon.check_accounts_changed()
            assert managed_email not in {a["email"] for a in inventory().values()}
            del instances[instance_id]
            write(settings, {"providerInstances": instances})
            assert _mon.check_accounts_changed() and set(inventory()) == {"#2", "codex-team", "claude-team"}

            new_path = t3_token("new-slot", "new@example.com")
            instances["new-slot"] = {"driver": "antigravity", "enabled": True}
            write(settings, {"providerInstances": instances})
            assert _mon.check_accounts_changed() and Path(inventory()["new-slot"]["path"]) == new_path
            write(settings, {"providerInstances": {}})
            assert _mon.check_accounts_changed() and set(inventory()) == {"#2"}

            # A provider failure cannot replace another provider's result or reveal its request.
            def usage(req, timeout):
                if req.full_url == _mon._CLAUDE_USAGE_URL:
                    assert req.get_header("Anthropic-beta") == "oauth-2025-04-20"
                    assert req.get_header("Authorization") == "Bearer updated"
                    return BytesIO(b'{"seven_day":{"utilization":25,"resets_at":null},"five_hour":null}')
                assert req.full_url == _mon._CODEX_USAGE_URL
                raise HTTPError(req.full_url, 401, "fixture response", None, None)

            before = claude.read_bytes()
            with patch.object(_mon.urllib.request, "urlopen", side_effect=usage):
                result = _mon.fetch_all_quotas_concurrent([rows["codex-team"], rows["claude-team"]])
            assert result[0]["error"] == "Codex usage HTTP 401"
            assert result[0]["short_label"] == "Work Codex"
            assert result[1]["instance_id"] == "claude-team" and result[1]["cl_w"] == 0.75
            assert "cl_5h" not in result[1] and "error" not in result[1]
            assert claude.read_bytes() == before


def _verify_dynamic_quota_ui():
    from unittest.mock import patch

    mod = _load_app_module_headless("_nochi_dynamic_quota")
    app = mod.NochiApp(toggle_evt=None)
    try:
        best = app._best_quota_index
        fallback = {"has_5h": True, "gem_w": 1, "gem_5h": 1, "has_claude": False}
        agy = dict(fallback, short_label="New alias", gem_w=.3, gem_5h=.4, has_claude=True, cl_w=.5, cl_5h=.6)
        excluded = [dict(agy, **fields) for fields in (
            {"weekly_only": True}, {"provider": "codex"}, {"provider": "claudeagent"},
            {"has_5h": False}, {"error": "unavailable"},
        )]
        assert best(excluded) == -1
        assert best([fallback, *excluded]) == 0
        assert best([fallback, *excluded, agy]) == len(excluded) + 1

        baseline = {"provider": "antigravity", "email": "same@example.com", "slot_num": None}
        first = dict(baseline, instance_id="first", label="first", short_label="First", path="first-path")
        second = dict(baseline, instance_id="second", label="second", short_label="Second", path="second-path")
        first_result = dict(_mon._acc_identity(first), gem_w=.8)
        second_result = dict(_mon._acc_identity(second), gem_w=.2)
        app._merge_hot_quota_results([first, second], [first_result, second_result])
        assert [row["gem_w"] for row in app.quota_results] == [.8, .2]

        # A worker finishing after removal must not restore the old inventory or alias.
        app._quota_busy = True
        revision = app._quota_discovery_revision
        renamed = dict(second, short_label="Renamed")
        app._apply_quota_discovery([renamed])
        app._quota_queue.put((revision, "full", [first, second], [first_result, second_result]))
        with patch.object(app, "_schedule_pending_quota_flush") as pending:
            app._poll_command_queue()
            pending.assert_called_once()
        assert not app._quota_busy
        assert [(row["instance_id"], row["short_label"]) for row in app.quota_results] == [("second", "Renamed")]
        assert app.quota_results[0]["gem_w"] == .2

        app._canvas_w = 480
        app.quota_results = [{"provider": "claudeagent", "short_label": "Claude", "cl_w": .75}]
        app._render()
        labels = [app.canvas.itemcget(i, "text") for i in app.canvas.find_all() if app.canvas.type(i) == "text"]
        assert "Claude" in labels and "CLD-W" in labels and "CLD-D" not in labels and "AGY-W" not in labels
    finally:
        app._quit()


def _verify_claude_empty_and_ring_thresholds():
    import json
    from unittest.mock import patch

    mod = _load_app_module_headless("_nochi_cl_empty_ring")
    pal = {"track": "#22222c", "err": "#ef4444", "warn": "#f59e0b", "accent": "#e5e5ea", "text": "#ffffff"}

    # 1) Ring color thresholds: 0% -> red ring + red text, 1..9% -> red arc, 10..44% -> warn, 45..99% -> accent, 100% -> green
    assert mod.NochiApp._quota_ring_style(0.0, pal) == (0, pal["err"], pal["err"], pal["err"])
    assert mod.NochiApp._quota_ring_style(0.004, pal) == (0, pal["err"], pal["err"], pal["err"])
    assert mod.NochiApp._quota_ring_style(0.09, pal) == (9, pal["track"], pal["err"], pal["text"])
    assert mod.NochiApp._quota_ring_style(0.10, pal) == (10, pal["track"], pal["warn"], pal["text"])
    assert mod.NochiApp._quota_ring_style(0.19, pal) == (19, pal["track"], pal["warn"], pal["text"])
    assert mod.NochiApp._quota_ring_style(0.45, pal) == (45, pal["track"], pal["accent"], pal["text"])
    assert mod.NochiApp._quota_ring_style(1.0, pal) == (100, pal["track"], "#4ade80", pal["text"])

    # 2) BEST score treats cl_5h as 0 when cl_w is 0, and gem_5h as 0 when gem_w is 0
    cards = [
        {"provider": "antigravity", "has_5h": True, "has_claude": True, "gem_w": 0.5, "gem_5h": 0.5, "cl_w": 0.0, "cl_5h": 1.0},
        {"provider": "antigravity", "has_5h": True, "has_claude": True, "gem_w": 0.5, "gem_5h": 0.5, "cl_w": 0.1, "cl_5h": 0.1},
    ]
    assert mod.NochiApp._best_quota_index(cards) == 1
    gem_empty_cards = [
        {"provider": "antigravity", "has_5h": True, "has_claude": True, "gem_w": 0.0, "gem_5h": 1.0, "cl_w": 0.5, "cl_5h": 0.5},
        {"provider": "antigravity", "has_5h": True, "has_claude": True, "gem_w": 0.1, "gem_5h": 0.1, "cl_w": 0.5, "cl_5h": 0.5},
    ]
    assert mod.NochiApp._best_quota_index(gem_empty_cards) == 1

    # 3) fetch_account_quota zeros cl_5h when cl_w == 0, and zeros gem_5h when gem_w == 0
    acc = {"provider": "antigravity", "label": "agy1", "short_label": "agy1", "path": "fake", "email": "a@b.c"}
    agy_payload = json.dumps({
        "groups": [{
            "buckets": [
                {"bucketId": "gemini-weekly", "remainingFraction": 0.58, "resetTime": "2099-01-01T00:00:00Z"},
                {"bucketId": "gemini-5h", "remainingFraction": 0.94, "resetTime": "2099-01-01T00:00:00Z"},
                {"bucketId": "3p-weekly", "remainingFraction": 0.0, "resetTime": "2099-01-01T00:00:00Z"},
                {"bucketId": "3p-5h", "remainingFraction": 1.0, "resetTime": "2099-01-01T00:00:00Z"},
            ]
        }]
    }).encode("utf-8")
    agy_gem_empty_payload = json.dumps({
        "groups": [{
            "buckets": [
                {"bucketId": "gemini-weekly", "remainingFraction": 0.0, "resetTime": "2099-01-01T00:00:00Z"},
                {"bucketId": "gemini-5h", "remainingFraction": 1.0, "resetTime": "2099-01-01T00:00:00Z"},
                {"bucketId": "3p-weekly", "remainingFraction": 0.5, "resetTime": "2099-01-01T00:00:00Z"},
                {"bucketId": "3p-5h", "remainingFraction": 0.8, "resetTime": "2099-01-01T00:00:00Z"},
            ]
        }]
    }).encode("utf-8")

    class _AgyResp:
        def __init__(self, body): self._body = body
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return self._body

    with patch.object(_mon, "_get_valid_token_from_file", return_value=("tok", "a@b.c", "")), \
         patch.object(_mon.urllib.request, "urlopen", return_value=_AgyResp(agy_payload)), \
         patch.object(_mon, "_fetch_daily_cloudcode_quota", return_value=None):
        res = _mon.fetch_account_quota(acc)
        assert res["cl_w"] == 0.0 and res["cl_5h"] == 0.0

    with patch.object(_mon, "_get_valid_token_from_file", return_value=("tok", "a@b.c", "")), \
         patch.object(_mon.urllib.request, "urlopen", return_value=_AgyResp(agy_gem_empty_payload)), \
         patch.object(_mon, "_fetch_daily_cloudcode_quota", return_value=None):
        res_g = _mon.fetch_account_quota(acc)
        assert res_g["gem_w"] == 0.0 and res_g["gem_5h"] == 0.0 and res_g["cl_w"] == 0.5 and res_g["cl_5h"] == 0.8

    # 4) fetch_claude_quota zeros cl_5h when seven_day is 100% used
    payload = json.dumps({
        "seven_day": {"utilization": 100, "resets_at": "2099-01-01T00:00:00Z"},
        "five_hour": {"utilization": 0, "resets_at": "2099-01-01T00:00:00Z"},
    }).encode("utf-8")

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return payload

    with patch.object(_mon, "_read_claude_access_token", return_value="tok"), \
         patch.object(_mon.urllib.request, "urlopen", return_value=_Resp()):
        cres = _mon.fetch_claude_quota({"provider": "claudeagent", "path": "fake", "label": "Claude", "short_label": "Claude"})
        assert cres["cl_w"] == 0.0 and cres["cl_5h"] == 0.0

    # 5) UI renders CLD-D and AGY-D as 0 in red when their weekly bucket == 0
    app = mod.NochiApp(toggle_evt=None)
    try:
        app._canvas_w = 560
        app.quota_results = [{
            "provider": "antigravity", "short_label": "agy1", "email": "a@b.c",
            "has_5h": True, "has_claude": True,
            "gem_w": 0.58, "gem_rst": "3d0h",
            "gem_5h": 0.94, "gem_5h_rst": "4h55m",
            "cl_w": 0.0, "cl_rst": "1d16h",
            "cl_5h": 1.0, "cl_5h_rst": "4h59m",
        }]
        app._render()
        red_zeros = [
            i for i in app.canvas.find_all()
            if app.canvas.type(i) == "text"
            and app.canvas.itemcget(i, "text") == "0"
            and app.canvas.itemcget(i, "fill") == app.pal["err"]
        ]
        assert len(red_zeros) == 2, f"expected 2 red '0' items (CLD-W & CLD-D), got {len(red_zeros)}"

        app.quota_results = [{
            "provider": "antigravity", "short_label": "agy1", "email": "a@b.c",
            "has_5h": True, "has_claude": True,
            "gem_w": 0.0, "gem_rst": "2d22h",
            "gem_5h": 1.0, "gem_5h_rst": "4h59m",
            "cl_w": 0.0, "cl_rst": "1d16h",
            "cl_5h": 1.0, "cl_5h_rst": "4h59m",
        }]
        app._render()
        red_zeros_all = [
            i for i in app.canvas.find_all()
            if app.canvas.type(i) == "text"
            and app.canvas.itemcget(i, "text") == "0"
            and app.canvas.itemcget(i, "fill") == app.pal["err"]
        ]
        assert len(red_zeros_all) == 4, f"expected 4 red '0' items (AGY-W/D & CLD-W/D), got {len(red_zeros_all)}"

        app.quota_results[0]["has_5h"] = False
        app._render()
        labels = {
            app.canvas.itemcget(i, "text") for i in app.canvas.find_all()
            if app.canvas.type(i) == "text"
        }
        assert {"AGY-W", "CLD-W", "CLD-D"} <= labels and "AGY-D" not in labels
    finally:
        app._quit()


for _check_dynamic in (_verify_dynamic_quota_discovery, _verify_dynamic_quota_ui, _verify_claude_empty_and_ring_thresholds):
    try:
        _check_dynamic()
        report(_check_dynamic.__name__, True)
    except Exception as e:
        report(_check_dynamic.__name__, False, repr(e))


def _verify_universal_and_installer():
    import json
    from pathlib import Path
    import re
    from unittest.mock import patch

    root_dir = Path(os.path.dirname(os.path.abspath(__file__)))

    # 1) Non-T3 standalone discovery (settings.json absent -> Codex + Claude + standalone AGY)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        gem_dir = tmp / ".gemini"
        agy_dir = gem_dir / "antigravity"
        codex_dir = tmp / ".codex_custom"
        claude_dir = tmp / ".claude_custom"
        t3_prov = tmp / ".t3_absent" / "providers"
        slots_p = tmp / "slots_absent.json"
        vault_p = tmp / "vault_absent"
        default_codex_p = tmp / "default_codex_absent" / "auth.json"
        t3_db_p = tmp / ".t3_absent" / "statev2.sqlite"

        agy_oauth = agy_dir / "oauth_creds.json"
        agy_oauth.parent.mkdir(parents=True, exist_ok=True)
        agy_oauth.write_text(
            json.dumps({"id_token_email": "solo.agy@example.com", "token": {"refresh_token": "rt_solo"}}),
            encoding="utf-8",
        )
        codex_auth = codex_dir / "auth.json"
        codex_auth.parent.mkdir(parents=True, exist_ok=True)
        codex_auth.write_text(
            json.dumps({"auth_mode": "chatgpt", "email": "solo.codex@example.com", "tokens": {"access_token": "at_cdx"}}),
            encoding="utf-8",
        )
        claude_cred = claude_dir / ".credentials.json"
        claude_cred.parent.mkdir(parents=True, exist_ok=True)
        claude_cred.write_text(
            json.dumps({"claudeAiOauth": {"accessToken": "at_claude"}}),
            encoding="utf-8",
        )

        with patch.dict(os.environ, {"CODEX_HOME": str(codex_dir), "CLAUDE_CONFIG_DIR": str(claude_dir)}, clear=False), \
             patch.multiple(
                 _mon,
                 GEMINI_DIR=str(gem_dir),
                 ANTIGRAVITY_DIR=str(agy_dir),
                 T3_PROVIDERS_DIR=str(t3_prov),
                 T3_STATE_DB=str(t3_db_p),
                 SLOTS_FILE=str(slots_p),
                 VAULT_DIR=str(vault_p),
                 CODEX_AUTH_FILE=str(default_codex_p),
             ):
            accs = _mon.discover_all_accounts()
            provs = {a.get("provider"): a for a in accs}
            assert "antigravity" in provs and Path(provs["antigravity"]["path"]) == agy_oauth, accs
            assert "codex" in provs and Path(provs["codex"]["path"]) == codex_auth, accs
            assert "claudeagent" in provs and Path(provs["claudeagent"]["path"]) == claude_cred, accs

            # has_any_agent_sources() returns False when no agent DB/roots/projects exist
            def _fake_expanduser(p):
                p_str = str(p)
                if not p_str.startswith("~"):
                    return p_str
                if "~/.codex" in p_str:
                    return str(tmp / "no_codex" / p_str.split("~/.codex", 1)[1].lstrip("/\\"))
                if "~/.claude" in p_str:
                    return str(tmp / "no_claude" / p_str.split("~/.claude", 1)[1].lstrip("/\\"))
                return str(tmp / "other_home")

            with patch.multiple(
                _mon,
                GEMINI_DIR=str(tmp / "no_gem"),
                ANTIGRAVITY_DIR=str(tmp / "no_agy"),
            ), patch.object(_mon.os.path, "expanduser", side_effect=_fake_expanduser):
                assert _mon.has_any_agent_sources() is False, "expected False without agent sources"
                (claude_dir / "projects").mkdir(parents=True, exist_ok=True)
                assert _mon.has_any_agent_sources() is True, "expected True with claude projects"

    # 2) sys.frozen=True mock -> get_default_autostart_cmd() returns "<exe>" --autostart
    with patch.object(_mon.sys, "frozen", True, create=True), \
         patch.object(_mon.sys, "executable", r"C:\Apps\Nochi\Nochi.exe"):
        cmd = _mon.get_default_autostart_cmd()
        assert cmd == '"C:\\Apps\\Nochi\\Nochi.exe" --autostart', cmd
        assert "nochi.pyw" not in cmd.lower(), cmd

    # 3) Claude logo PhotoImage + _draw_quota_card attaches logo for claudeAgent
    # 4) Win10 fallback (is_win11=False) -> _panel_top_inset == 0 + apply_island_region(..., radius=14)
    # 5) Pure-desktop auto-hide + CFG MODULES row non-overlap at W=500, 560, 760 (Cascadia & Verdana, tk scaling=2.0)
    mod = _load_app_module_headless("_agy_app_test_840")
    orig_style = dict(mod.ANIM_STYLES[mod._DEFAULT_ANIM_STYLE])
    app = mod.NochiApp(toggle_evt=None)
    try:
        ph_claude = _nui.get_claude_logo_photo(14, "#0c0c10")
        assert ph_claude is not None and ph_claude.width() == 14 and ph_claude.height() == 14, (
            f"ph_claude invalid: {ph_claude}"
        )

        app.root.tk.call("tk", "scaling", 2.0)
        app._canvas_w = 560
        app.quota_results = [{
            "provider": "claudeagent",
            "short_label": "Claude",
            "cl_w": 0.85, "cl_rst": "5d0h",
            "cl_5h": 0.60, "cl_5h_rst": "3h20m",
        }]
        with patch.object(mod, "get_claude_logo_photo", wraps=_nui.get_claude_logo_photo) as claude_logo_spy:
            app._render()
        assert claude_logo_spy.call_count >= 1, f"claude_logo_spy calls={claude_logo_spy.call_count}"

        # Pure-desktop auto-hide
        app.show_quota = "auto"
        app.show_agents = "auto"
        app._quota_loaded_once = True
        app._known_accounts = []
        app.quota_results = []
        app.agents_data = {"groups": [], "run": 0, "done": 0, "wait": 0, "idle": 0, "ticker": ""}
        with patch.object(app, "_has_agent_sources_cached", return_value=False):
            app._render()
        texts_hidden = [
            app.canvas.itemcget(i, "text")
            for i in app.canvas.find_all()
            if app.canvas.type(i) == "text"
        ]
        assert not any(t.startswith("QUOTA") for t in texts_hidden), texts_hidden
        assert not any(t.startswith("AGENTS") for t in texts_hidden), texts_hidden

        # CFG MODULES row non-overlap at W=500, 560, 760 with Cascadia & Verdana
        app._settings_open = True
        for font_name in ("Cascadia", "Verdana"):
            app.font_name = font_name
            app.fset = _nui.FONT_PRESETS[font_name]
            for width in (500, 560, 760):
                app.panel_w = app._canvas_w = width
                with patch.object(app, "_has_agent_sources_cached", return_value=False):
                    app._render()
                mod_items = [
                    (app.canvas.itemcget(i, "text"), app.canvas.bbox(i), app.canvas.coords(i))
                    for i in app.canvas.find_all()
                    if app.canvas.type(i) == "text"
                ]
                mod_lbl = [it for it in mod_items if it[0] == "MODULES"]
                assert len(mod_lbl) == 1, (font_name, width, mod_items)
                row_btns = [
                    it for it in mod_items
                    if it[0].startswith(("Media:", "Quota:", "Agents:", "Pass:"))
                ]
                assert len(row_btns) == 4, (font_name, width, row_btns)
                # Verify 2x2 MODULES grid has zero overlapping text bboxes
                for i_a in range(len(row_btns)):
                    for i_b in range(i_a + 1, len(row_btns)):
                        b1 = row_btns[i_a][1]
                        b2 = row_btns[i_b][1]
                        ov_x = not (b1[2] < b2[0] or b2[2] < b1[0])
                        ov_y = not (b1[3] < b2[1] or b2[3] < b1[1])
                        assert not (ov_x and ov_y), (font_name, width, row_btns[i_a], row_btns[i_b])

        # Win10 fallback (is_win11=False)
        mod.ANIM_STYLES[mod._DEFAULT_ANIM_STYLE] = {
            **orig_style,
            "expand_dur": 0.0,
            "collapse_dur": 0.0,
        }
        app.anim_style = mod._DEFAULT_ANIM_STYLE
        app.pinned = True
        mon_p = {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "is_primary": True}
        with patch.object(mod, "is_win11", return_value=False), \
             patch.object(mod, "apply_island_region", wraps=mod.apply_island_region) as rgn_spy:
            app.expand_from_nochi(mon_p, engaged=True)
            assert app._panel_top_inset == 0, app._panel_top_inset
            assert any(
                call.kwargs.get("radius") == 14
                or (len(call.args) >= 4 and call.args[3] == 14)
                for call in rgn_spy.call_args_list
            ), rgn_spy.call_args_list
            app.collapse_to_nochi()
    finally:
        mod.ANIM_STYLES[mod._DEFAULT_ANIM_STYLE] = orig_style
        app._quit()

    # 6) Installer & portable build files exist, valid, and zero hardcoded Windows user paths
    req_files = [
        "requirements.txt",
        "nochi_oauth.example.json",
        "setup_nochi.ps1",
        "install_nochi.bat",
        "launch_nochi.bat",
        "uninstall_nochi.bat",
        "build_exe.bat",
        "README.md",
    ]
    user_path_re = re.compile(
        r"(?i)[a-z]:\\users\\(?!(?:username|<user>|yourname|example)[\\/\s\"'])[^\\/\s\"']+"
    )
    runtime_user = (os.environ.get("USERNAME") or "").strip()
    generic_users = {
        "user", "username", "admin", "administrator",
        "system", "default", "test", "example", "yourname",
    }
    for fname in req_files:
        fpath = root_dir / fname
        assert fpath.is_file(), f"missing {fname}"
        txt = fpath.read_text(encoding="utf-8")
        assert not user_path_re.search(txt), f"hardcoded Windows user path in {fname}"
        if runtime_user:
            assert not re.search(
                r"(?i)[a-z]:\\users\\" + re.escape(runtime_user) + r"(?:[\\/\s\"']|$)",
                txt,
            ), f"hardcoded runtime username path in {fname}"
            if len(runtime_user) >= 3 and runtime_user.lower() not in generic_users:
                assert runtime_user.lower() not in txt.lower(), f"hardcoded runtime username in {fname}"
    req_txt = (root_dir / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pillow" in req_txt and "pystray" in req_txt, req_txt
    oauth_ex = json.loads((root_dir / "nochi_oauth.example.json").read_text(encoding="utf-8"))
    assert oauth_ex == {"client_id": "", "client_secret": ""}, oauth_ex


try:
    _verify_universal_and_installer()
    report("8.40 Universal standalone, Win10 fallback, frozen autostart, auto-hide & installer", True)
except Exception as e:
    report("8.40 Universal standalone, Win10 fallback, frozen autostart, auto-hide & installer", False, repr(e))


# 8.41 Security & OSS hardening regression checks (H-02, M-02, M-03, M-04, M-06, L-01, L-03, Supply-Chain)
def _verify_security_and_oss_hardening():
    import ast
    import hashlib
    from io import BytesIO
    import json
    from pathlib import Path
    from unittest.mock import patch

    root_dir = Path(os.path.dirname(os.path.abspath(__file__)))

    # 1) H-02: _vbs_quote() rejects CR, LF, NUL; escapes quotes; keeps backslashes and Unicode
    for bad_val in ("a\rb", "a\nb", "a\r\nb", "a\x00b"):
        raised = False
        try:
            _mon._vbs_quote(bad_val)
        except ValueError:
            raised = True
        assert raised, f"_vbs_quote accepted control char in {bad_val!r}"
    assert _mon._vbs_quote('say "hi"') == '"say ""hi"""'
    assert _mon._vbs_quote(r"C:\Program Files\Nochi\nochi.pyw") == r'"C:\Program Files\Nochi\nochi.pyw"'
    uni_str = "Ti\u1ebfng Vi\u1ec7t - Nochi \u2014 v1"
    assert _mon._vbs_quote(uni_str) == f'"{uni_str}"'

    # 2) M-02: Google API callers use add_unredirected_header("Authorization", ...) and never headers={"Authorization": ...}
    mon_src = (root_dir / "nochi_monitors.py").read_text(encoding="utf-8")
    mon_tree = ast.parse(mon_src)
    google_callers = {"_fetch_cloudcode_project", "_fetch_daily_cloudcode_quota", "fetch_account_quota"}
    found_callers = set()
    for node in ast.walk(mon_tree):
        if isinstance(node, ast.FunctionDef) and node.name in google_callers:
            found_callers.add(node.name)
            has_unredir = False
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                    if sub.func.attr == "add_unredirected_header" and sub.args:
                        arg0 = sub.args[0]
                        if isinstance(arg0, ast.Constant) and str(arg0.value).lower() == "authorization":
                            has_unredir = True
                    if sub.func.attr == "Request":
                        for kw in sub.keywords:
                            if kw.arg == "headers" and isinstance(kw.value, ast.Dict):
                                for k in kw.value.keys:
                                    if isinstance(k, ast.Constant) and str(k.value).lower() == "authorization":
                                        raise AssertionError(f"Authorization placed in headers dict in {node.name}")
            assert has_unredir, f"missing add_unredirected_header('Authorization', ...) in {node.name}"
    assert found_callers == google_callers, (found_callers, google_callers)

    captured_reqs = []

    def _mock_urlopen(req, timeout=0):
        captured_reqs.append(req)
        if req.full_url == _mon._DAILY_LOAD_CODE_ASSIST_URL:
            return BytesIO(b'{"cloudaicompanionProject": "proj-m02"}')
        if req.full_url == _mon._DAILY_QUOTA_SUMMARY_URL:
            return BytesIO(b'{"groups": []}')
        if req.full_url == _mon._AICODE_QUOTA_URL:
            return BytesIO(b'{"quotaSummary": {"groups": []}}')
        raise AssertionError(f"unexpected URL {req.full_url}")

    with patch.object(_mon.urllib.request, "urlopen", side_effect=_mock_urlopen), \
         patch.object(_mon, "_get_valid_token_from_file", return_value=("tok-m02", "m02@example.com", "")):
        assert _mon._fetch_cloudcode_project("tok-m02") == "proj-m02"
        _mon._fetch_daily_cloudcode_quota("tok-m02")
        _mon.fetch_account_quota({"slot_num": 1, "short_label": "agy1", "email": "m02@example.com", "path": "mock"})
    assert len(captured_reqs) >= 3, len(captured_reqs)
    for req in captured_reqs:
        assert not any(k.lower() == "authorization" for k in req.headers), req.headers
        assert req.unredirected_hdrs.get("Authorization") == "Bearer tok-m02", req.unredirected_hdrs

    # 3) M-03: _read_json_response() enforces byte limit and raises ValueError("response_too_large")
    assert _mon._read_json_response(BytesIO(b'{"ok":true}'), limit=11) == {"ok": True}
    too_big = False
    try:
        _mon._read_json_response(BytesIO(b'{"data":"' + b"x" * 64 + b'"}'), limit=32)
    except ValueError as exc:
        too_big = (str(exc) == "response_too_large")
    assert too_big, "expected ValueError('response_too_large') on oversized BytesIO"

    class _NoArgResp:
        def read(self):
            return b'{"big":"' + b"y" * 64 + b'"}'

    too_big_noarg = False
    try:
        _mon._read_json_response(_NoArgResp(), limit=32)
    except ValueError as exc:
        too_big_noarg = (str(exc) == "response_too_large")
    assert too_big_noarg, "expected ValueError('response_too_large') on no-arg read()"

    # 4) M-04: sensitive=True clipboard exclusion formats + 45s auto-clear timer
    mod = _load_app_module_headless("_agy_app_test_841")
    assert mod._CLIP_SENSITIVE_CLEAR_MS == 45000, mod._CLIP_SENSITIVE_CLEAR_MS
    assert set(mod._CLIP_EXCLUDE_FORMATS) == {
        "ExcludeClipboardContentFromMonitorProcessing",
        "CanIncludeInClipboardHistory",
        "CanUploadToCloudClipboard",
    }, mod._CLIP_EXCLUDE_FORMATS

    reg_formats = []
    set_calls = []

    class _FakeClipU32:
        def OpenClipboard(self, hwnd): return True
        def CloseClipboard(self): return True
        def EmptyClipboard(self): return True
        def RegisterClipboardFormatW(self, name):
            reg_formats.append(name)
            return 0xC000 + len(reg_formats)
        def SetClipboardData(self, fmt, hmem):
            set_calls.append((fmt, hmem))
            return hmem

    with patch.object(mod, "_clip_u32", _FakeClipU32()), \
         patch.object(mod, "_win32_set_clipboard_bytes", return_value=True) as set_bytes_spy:
        assert mod._win32_copy_sensitive_text("S3cr3t!") is True
        assert set(reg_formats) == set(mod._CLIP_EXCLUDE_FORMATS), reg_formats
        assert set_bytes_spy.call_count == 4, set_bytes_spy.call_count
        assert all(c.args[1] == b"\x00\x00\x00\x00" for c in set_bytes_spy.call_args_list[1:]), set_bytes_spy.call_args_list

    app = mod.NochiApp(toggle_evt=None)
    try:
        scheduled = []

        def _fake_after(ms, fn):
            scheduled.append((ms, fn))
            return "job-841"

        secret = "Pr0t0n!Pass#841"
        expected_digest = hashlib.sha256(secret.encode("utf-8")).digest()
        with patch.object(mod, "_win32_copy_sensitive_text", return_value=True) as copy_sens, \
             patch.object(mod, "_win32_clear_clipboard_if_digest", return_value=True) as clr_spy, \
             patch.object(app.root, "after", side_effect=_fake_after), \
             patch.object(app.root, "after_cancel"):
            app._copy_to_clipboard(secret, sensitive=True)
            copy_sens.assert_called_once()
            assert len(scheduled) == 1 and scheduled[0][0] == 45000, scheduled
            assert app._clip_secret_digest == expected_digest
            scheduled[0][1]()
            clr_spy.assert_called_once_with(expected_digest, hwnd=getattr(app, "_panel_hwnd", None))
    finally:
        app._quit()

    # 5) M-06: atomic_write_json writes atomically, cleans .tmp on error, rejects symlink
    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        target = tmp_dir / "cfg.json"
        _mon.atomic_write_json(str(target), {"alpha": 1, "beta": "ok"})
        assert json.loads(target.read_text(encoding="utf-8")) == {"alpha": 1, "beta": "ok"}
        assert list(tmp_dir.glob("*.tmp")) == []

        err_raised = False
        try:
            _mon.atomic_write_json(str(target), {"bad": object()})
        except TypeError:
            err_raised = True
        assert err_raised, "expected TypeError for unserializable JSON payload"
        assert json.loads(target.read_text(encoding="utf-8")) == {"alpha": 1, "beta": "ok"}
        assert list(tmp_dir.glob("*.tmp")) == []

        with patch.object(_mon.os.path, "islink", return_value=True):
            sym_err = False
            try:
                _mon.atomic_write_json(str(target), {"alpha": 2})
            except ValueError as exc:
                sym_err = (str(exc) == "symlink_target_rejected")
            assert sym_err, "expected ValueError('symlink_target_rejected')"
        assert json.loads(target.read_text(encoding="utf-8")) == {"alpha": 1, "beta": "ok"}

    # 6) L-01 & L-03: _LOG_LOCK exists and clear_codex_ram_tokens() clears _CODEX_RAM_TOKENS
    assert hasattr(_mon, "_LOG_LOCK") and hasattr(_mon._LOG_LOCK, "acquire") and hasattr(_mon._LOG_LOCK, "release")
    with _mon._CODEX_RAM_LOCK:
        _mon._CODEX_RAM_TOKENS["test_slot"] = {"access_token": "tok-l03"}
    assert len(_mon._CODEX_RAM_TOKENS) >= 1
    _mon.clear_codex_ram_tokens()
    assert len(_mon._CODEX_RAM_TOKENS) == 0, _mon._CODEX_RAM_TOKENS

    # 7) Supply-Chain & OSS files exist and satisfy security invariants
    lic_txt = (root_dir / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in lic_txt and "Permission is hereby granted" in lic_txt
    sec_txt = (root_dir / "SECURITY.md").read_text(encoding="utf-8")
    assert "Reporting a Vulnerability" in sec_txt and "Security Architecture Summary" in sec_txt

    cfg_ex = json.loads((root_dir / "nochi_config.example.json").read_text(encoding="utf-8"))
    expected_cfg_keys = {
        "theme", "font", "opacity", "hover_open", "all_monitors",
        "pinned", "panel_w", "autostart", "auto_hide", "anim_style",
        "batt_poll_sec", "show_quota", "show_agents", "show_pass",
        "show_media",
    }
    assert len(cfg_ex) == 15 and set(cfg_ex.keys()) == expected_cfg_keys, cfg_ex

    ci_txt = (root_dir / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "verify_nochi.py" in ci_txt and "NON_ASCII" in ci_txt and "setup_nochi.ps1" in ci_txt

    req_txt = (root_dir / "requirements.txt").read_text(encoding="utf-8")
    assert "pillow>=11.0.0" in req_txt, req_txt

    ps1_txt = (root_dir / "setup_nochi.ps1").read_text(encoding="utf-8")
    for token in ("Get-AuthenticodeSignature", "Python Software Foundation", "--source winget", "ReparsePoint"):
        assert token in ps1_txt, f"missing {token!r} in setup_nochi.ps1"

    gi_lines = {ln.strip() for ln in (root_dir / ".gitignore").read_text(encoding="utf-8").splitlines() if ln.strip()}
    for entry in ("nochi.ico", "_tmp_sc.vbs", "*.log", "*.sqlite*", "nochi_oauth*.json", "!nochi_oauth.example.json"):
        assert entry in gi_lines, f"missing {entry!r} in .gitignore"


try:
    _verify_security_and_oss_hardening()
    report("8.41 Security & OSS hardening regression (H-02, M-02/03/04/06, L-01/03, Supply-Chain)", True)
except Exception as e:
    report("8.41 Security & OSS hardening regression (H-02, M-02/03/04/06, L-01/03, Supply-Chain)", False, repr(e))


# 8.42 Dynamic Island + Pop-Out Spring Morph + Multimedia + < > Cycle Buttons
def _verify_method_a_3tab_and_multimedia():
    import ctypes
    from ctypes import wintypes
    import inspect
    import io
    from datetime import datetime, timedelta, timezone
    from unittest.mock import patch
    from PIL import Image

    _u32_842 = ctypes.windll.user32
    _gdi_842 = ctypes.windll.gdi32
    _dwm_842 = ctypes.windll.dwmapi
    _gdi_842.CreateRectRgn.argtypes = [ctypes.c_int] * 4
    _gdi_842.CreateRectRgn.restype = wintypes.HRGN
    _u32_842.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN]
    _u32_842.GetWindowRgn.restype = ctypes.c_int
    _dwm_842.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    _dwm_842.DwmGetWindowAttribute.restype = ctypes.c_long

    def _get_rgn_842(_hwnd):
        _tmp = _gdi_842.CreateRectRgn(0, 0, 1, 1)
        try:
            return int(_u32_842.GetWindowRgn(_hwnd, _tmp))
        finally:
            if _tmp:
                _gdi_842.DeleteObject(_tmp)

    def _get_dwm_842(_hwnd):
        _val = ctypes.c_int(-1)
        _hr = _dwm_842.DwmGetWindowAttribute(_hwnd, 33, ctypes.byref(_val), ctypes.sizeof(_val))
        return _hr, int(_val.value)

    # --- Part A: MediaMonitor (nochi_monitors.py) ---
    expected_media_keys = {
        "has_media", "smtc_available", "status", "title", "artist", "album",
        "app_name", "position_sec", "duration_sec", "can_seek",
        "thumbnail_bytes", "thumbnail_key", "session_index", "session_count",
        "sessions", "session_items", "recent_tracks", "vol", "muted", "vol_available",
        "is_live", "bridge_connected", "bridge_source", "queue", "app_volumes",
    }
    assert len(expected_media_keys) == 25

    # Live smoke poll() + clean stop()
    live_mm = _mon.MediaMonitor()
    try:
        live_res = live_mm.poll()
        assert isinstance(live_res, dict) and set(live_res.keys()) == expected_media_keys, (
            set(live_res.keys()) ^ expected_media_keys
        )
        assert isinstance(live_res["smtc_available"], bool), live_res["smtc_available"]
        assert isinstance(live_res["vol_available"], bool), live_res["vol_available"]
    finally:
        live_mm.stop()

    # Build a valid real PNG payload for thumbnail & album art tests
    png_buf = io.BytesIO()
    Image.new("RGBA", (32, 24), (34, 197, 94, 255)).save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    class _FakeControls:
        def __init__(self, can_seek):
            self.is_playback_position_enabled = can_seek

    class _FakePlaybackInfo:
        def __init__(self, pb_status, can_seek=True):
            self.playback_status = pb_status
            self.playback_rate = 1.0
            self.controls = _FakeControls(can_seek)

    class _FakeTimeline:
        def __init__(self, start_s, end_s, pos_s):
            self.start_time = timedelta(seconds=start_s)
            self.end_time = timedelta(seconds=end_s)
            self.position = timedelta(seconds=pos_s)
            self.last_updated_time = datetime.now(timezone.utc)

    class _FakeProps:
        def __init__(self, title, artist, album, thumb_ref):
            self.title = title
            self.artist = artist
            self.album_title = album
            self.thumbnail = thumb_ref

    class _FakeSession:
        def __init__(self, app_id, title, artist, album, pb_status, dur_s, pos_s, thumb_ref):
            self.source_app_user_model_id = app_id
            self._props = _FakeProps(title, artist, album, thumb_ref)
            self._pb = _FakePlaybackInfo(pb_status, can_seek=True)
            self._tl = _FakeTimeline(0, dur_s, pos_s)
            self.seek_ticks = []

        def get_playback_info(self):
            return self._pb

        def get_timeline_properties(self):
            return self._tl

        async def try_get_media_properties_async(self):
            return self._props

        async def try_change_playback_position_async(self, ticks):
            self.seek_ticks.append(int(ticks))
            return True

    s0 = _FakeSession(
        "Spotify.exe", "Midnight City", "M83", "Hurry Up", 4, 240.0, 60.0, object()
    )
    s1 = _FakeSession(
        "chrome.exe", "Lofi Beats", "ChilledCow", "", 5, 180.0, 30.0, object()
    )

    class _FakeMgr:
        def get_sessions(self):
            return [s0, s1]

        def get_current_session(self):
            return s0

    class _FakeGSMTCSM:
        @staticmethod
        async def request_async():
            return _FakeMgr()

    thumb_reads = []

    async def _fake_read_thumb(ref):
        thumb_reads.append(ref)
        return png_bytes

    with patch.object(_mon, "_load_winrt_smtc", return_value=True), \
         patch.object(_mon, "_WINRT_GSMTCSM", _FakeGSMTCSM), \
         patch.object(_mon, "_read_smtc_thumbnail_async", side_effect=_fake_read_thumb), \
         patch.object(_mon.MediaMonitor, "get_volume", return_value=(0.72, False, True)):
        mm = _mon.MediaMonitor()
        saved_loop = None
        saved_thread = None
        try:
            d1 = mm.poll()
            assert set(d1.keys()) == expected_media_keys, set(d1.keys()) ^ expected_media_keys
            assert d1["has_media"] is True and d1["status"] == "playing", d1
            assert d1["title"] == "Midnight City" and d1["artist"] == "M83", d1
            assert d1["app_name"] == "Spotify" and d1["session_count"] == 2 and d1["session_index"] == 0, d1
            assert d1["can_seek"] is True and d1["vol_available"] is True and abs(d1["vol"] - 0.72) < 1e-6, d1
            assert d1["thumbnail_bytes"] == png_bytes and d1["thumbnail_key"] == "Spotify|Midnight City|M83", d1
            assert len(thumb_reads) == 1, len(thumb_reads)

            # Second poll hits thumbnail_key cache without re-reading WinRT stream
            d2 = mm.poll()
            assert d2["thumbnail_bytes"] == png_bytes and len(thumb_reads) == 1, len(thumb_reads)

            # seek_fraction sends exact 100ns ticks for 50% of 240s = 120s
            assert mm.seek_fraction(0.5) is True
            assert len(s0.seek_ticks) == 1 and s0.seek_ticks[0] == 120 * 10_000_000, s0.seek_ticks

            # cycle_session switches from session 0 -> session 1 -> wraps to 0
            idx_next = mm.cycle_session(1)
            assert idx_next == 1, idx_next
            d3 = mm.poll()
            assert d3["session_index"] == 1 and d3["title"] == "Lofi Beats" and d3["status"] == "paused", d3
            idx_wrap = mm.cycle_session(1)
            assert idx_wrap == 0, idx_wrap

            saved_loop = mm._loop
            saved_thread = mm._loop_thread
            assert saved_loop is not None and saved_thread is not None and saved_thread.is_alive()
        finally:
            mm.stop()
        assert mm._loop is None and mm._loop_thread is None
        if saved_thread is not None:
            assert not saved_thread.is_alive(), "MediaMonitor loop thread still alive after stop()"
        if saved_loop is not None:
            assert saved_loop.is_closed(), "MediaMonitor event loop not closed after stop()"

    # --- Part B: nochi_ui.py media visuals + NochiBarManager ---
    mod = _load_app_module_headless("_agy_app_test_842")
    app = mod.NochiApp(toggle_evt=None)
    try:
        # get_album_art_photo: real PNG, None placeholder, corrupt bytes fallback, LRU <= 32
        ph_real = _nui.get_album_art_photo(png_bytes, "track-real", size=56, radius=8)
        assert ph_real is not None and ph_real.width() == 56 and ph_real.height() == 56
        ph_none = _nui.get_album_art_photo(None, "track-none", size=56, radius=8)
        assert ph_none is not None and ph_none.width() == 56 and ph_none.height() == 56
        ph_bad = _nui.get_album_art_photo(b"not-a-png", "track-bad", size=56, radius=8)
        assert ph_bad is not None and ph_bad.width() == 56 and ph_bad.height() == 56
        for i_lru in range(40):
            _nui.get_album_art_photo(None, f"lru-key-{i_lru}", size=40, radius=6)
        assert len(_nui._ALBUM_ART_CACHE) <= 32, len(_nui._ALBUM_ART_CACHE)

        # get_media_glyph_photo: all 7 kinds
        for gkind in ("prev", "next", "play", "pause", "vol", "mute", "media"):
            gph = _nui.get_media_glyph_photo(gkind, 16, "#e4e4e7", "#131319")
            assert gph is not None and gph.width() == 16 and gph.height() == 16, (gkind, gph)

        # render_nochi_bar_rgba(..., media_playing=True) draws EQ bars with clean outer alpha
        im_idle = _nui.render_nochi_bar_rgba(
            256, 32, 15, "#050508", "#262632", False,
            "Cascadia Mono", "Segoe UI",
            "#4ade80", 0.0, "18%", "#a1a1aa",
            "12:34", "#f4f4f5",
            [(232, "#71717a", 0.0)],
            media_playing=False, media_phase=0, media_col="#4ade80",
        )
        im_play_a = _nui.render_nochi_bar_rgba(
            256, 32, 15, "#050508", "#262632", False,
            "Cascadia Mono", "Segoe UI",
            "#4ade80", 0.0, "18%", "#a1a1aa",
            "12:34", "#f4f4f5",
            [(232, "#71717a", 0.0)],
            media_playing=True, media_phase=1, media_col="#4ade80",
        )
        im_play_b = _nui.render_nochi_bar_rgba(
            256, 32, 15, "#050508", "#262632", False,
            "Cascadia Mono", "Segoe UI",
            "#4ade80", 0.0, "18%", "#a1a1aa",
            "12:34", "#f4f4f5",
            [(232, "#71717a", 0.0)],
            media_playing=True, media_phase=5, media_col="#4ade80",
        )
        assert im_play_a.size == (256, 32) and im_play_a.mode == "RGBA"
        assert im_play_a.getpixel((0, 0))[3] == 0 and im_play_a.getpixel((255, 0))[3] == 0
        assert im_play_a.getpixel((0, 31))[3] == 0 and im_play_a.getpixel((255, 31))[3] == 0
        assert im_play_a.tobytes() != im_idle.tobytes(), "EQ bars missing when media_playing=True"
        assert im_play_a.tobytes() != im_play_b.tobytes(), "EQ bars did not animate across media_phase"

        # (a1) Collapsed bar has no cam_dot next to the clock
        bar_src = inspect.getsource(_nui.render_nochi_bar_rgba)
        nw_draw_src = inspect.getsource(_nui._NochiWindow._draw)
        assert "cam_dot" not in bar_src and "cam_dot" not in nw_draw_src and "get_dot_photo" not in nw_draw_src
        im_no_cam = _nui.render_nochi_bar_rgba(
            256, 28, 14, "#050508", "#262632", False,
            "Cascadia Mono", "Segoe UI",
            "#4ade80", 0.0, "", "#a1a1aa",
            "", "#f4f4f5", (),
            media_playing=False, media_phase=0, media_col="#4ade80",
        )
        px_nc = im_no_cam.load()
        for yy_nc in range(7, 21):
            for xx_nc in range(96, 160):
                assert px_nc[xx_nc, yy_nc][:3] == (5, 5, 8), (
                    f"unexpected non-bg pixel in collapsed clock zone at ({xx_nc},{yy_nc}): {px_nc[xx_nc, yy_nc]}"
                )

        # NochiBarManager.update_data(..., media_playing=True)
        app.nochi_mgr.update_data(
            {"cpu": 22.0}, {"run": 0, "done": 0, "wait": 0, "idle": 0}, [], 3,
            media_playing=True,
        )
        assert app.nochi_mgr._media_playing is True

        # --- Part C: nochi.pyw Floating Dynamic Island + Pop-Out Spring Morph + < > Cycle ---
        def _all_texts():
            return [
                app.canvas.itemcget(i, "text")
                for i in app.canvas.find_all()
                if app.canvas.type(i) == "text"
            ]

        orig_style_842 = dict(mod.ANIM_STYLES[mod._DEFAULT_ANIM_STYLE])
        try:
            mod.ANIM_STYLES[mod._DEFAULT_ANIM_STYLE] = {
                **orig_style_842,
                "expand_dur": 0.0,
                "collapse_dur": 0.0,
            }
            app.anim_style = mod._DEFAULT_ANIM_STYLE
            app.pinned = True
            app.show_media = True
            app.show_pass = True
            app.panel_w = app._canvas_w = 560
            app.quota_results = [{
                "slot_num": 1, "short_label": "agy1", "email": "t@e.c",
                "gem_w": 0.9, "gem_rst": "5d", "gem_5h": 0.8, "gem_5h_rst": "4h",
                "cl_w": 0.7, "cl_rst": "4d", "cl_5h": 0.6, "cl_5h_rst": "3h",
            }]
            mon_842 = {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "is_primary": True}
            app.expand_from_nochi(mon_842, engaged=True)
            assert app._is_open is True and app._panel_top_inset == 0, (app._is_open, app._panel_top_inset)

            # Default active_tab == "home" + @property _settings_open pops Right CFG Wing on 1920px monitor
            assert app.active_tab == "home" and app._settings_open is False
            app._settings_open = True
            assert app.active_tab == "home" and app._settings_open is True and app._wing_open["cfg"] is True
            cfg_wing = app._wings["cfg"]
            main_x_842 = (1920 - 560) // 2
            assert cfg_wing.visible is True
            assert cfg_wing.x == main_x_842 + 560 + mod._WING_GAP, (cfg_wing.x, main_x_842)
            assert cfg_wing.y == _nui._ISLAND_TOP_GAP, cfg_wing.y
            cfg_w_texts = [
                cfg_wing.canvas.itemcget(i, "text")
                for i in cfg_wing.canvas.find_all()
                if cfg_wing.canvas.type(i) == "text"
            ]
            assert "SETTINGS" in cfg_w_texts and "MODULES" in cfg_w_texts and "<" not in cfg_w_texts, cfg_w_texts
            home_still_texts = _all_texts()
            assert "CPU" in home_still_texts and "RAM" in home_still_texts, home_still_texts

            # Simultaneous Left MEDIA Wing pop-out alongside open Right CFG Wing + active media metadata
            app._media_data = {
                "has_media": True,
                "smtc_available": True,
                "status": "playing",
                "title": "Midnight City",
                "artist": "M83",
                "album": "Hurry Up",
                "app_name": "Spotify",
                "position_sec": 60.0,
                "duration_sec": 240.0,
                "can_seek": True,
                "thumbnail_bytes": png_bytes,
                "thumbnail_key": "Spotify|Midnight City|M83",
                "session_index": 0,
                "session_count": 2,
                "sessions": ["Spotify", "Chrome"],
                "vol": 0.65,
                "muted": False,
                "vol_available": True,
            }
            app._toggle_wing("media", animate=False)
            assert app._wing_open["media"] is True and app._wing_open["cfg"] is True
            med_wing = app._wings["media"]
            assert med_wing.visible is True
            assert med_wing.x == main_x_842 - mod._WING_GAP - med_wing.width, (med_wing.x, main_x_842, med_wing.width)
            assert med_wing.y == _nui._ISLAND_TOP_GAP, med_wing.y
            med_w_texts = [
                med_wing.canvas.itemcget(i, "text")
                for i in med_wing.canvas.find_all()
                if med_wing.canvas.type(i) == "text"
            ]
            assert "NOW PLAYING" in med_w_texts, med_w_texts
            assert not any(t.startswith(("ACTIVE SOURCES", "RECENTLY PLAYED")) for t in med_w_texts), med_w_texts
            assert med_wing.height < app._canvas_h <= cfg_wing.height, (
                med_wing.height, cfg_wing.height, app._canvas_h
            )
            for _hname in ("_on_wing_click", "_on_wing_drag", "_on_wing_release", "_on_wing_motion"):
                assert callable(getattr(app, _hname, None)), f"missing {_hname}"
            assert "PLAYING" in med_w_texts and ">" not in med_w_texts, med_w_texts
            assert any("Midnight City" in t for t in med_w_texts), med_w_texts
            assert not any("(1/2)" in t for t in med_w_texts), med_w_texts
            assert med_wing.seek_slider_box is not None

            # Auto-dismiss safe zone includes both wings AND the 10px bridge gaps
            assert app._is_point_in_active_ui(med_wing.x + 20, med_wing.y + 40) is True
            assert app._is_point_in_active_ui(main_x_842 - 5, med_wing.y + 40) is True
            assert app._is_point_in_active_ui(cfg_wing.x + 20, cfg_wing.y + 40) is True
            assert app._is_point_in_active_ui(main_x_842 + 560 + 5, cfg_wing.y + 40) is True
            assert app._is_point_in_active_ui(10, 900) is False

            # Esc closes open wings first without collapsing Nochi
            with patch.object(app, "collapse_to_nochi") as col_spy, \
                 patch.object(app.root, "after", return_value="wing-job"):
                app._on_escape()
                assert col_spy.call_count == 0
            app._close_all_wings_to_home(animate=False)
            assert app._wing_open == {"media": False, "cfg": False}

            # Verify collapse_to_nochi hides any open wings cleanly
            app._toggle_wing("cfg", animate=False)
            assert app._wing_open["cfg"] is True
            app.collapse_to_nochi()
            assert app._wing_open == {"media": False, "cfg": False}
            assert app._wings["cfg"].visible is False and app._wings["media"].visible is False
            app.expand_from_nochi(mon_842, engaged=True)

            # Narrow monitor fallback: can_pop == False -> falls back to in-panel Pop-Out tab cleanly
            mon_narrow = {"monitor": (0, 0, 1024, 768), "work": (0, 0, 1024, 728), "is_primary": True}
            app._active_mon = mon_narrow
            assert app._wing_geometry("media")["can_pop"] is False
            assert app._wing_geometry("cfg")["can_pop"] is False
            pop_steps = []

            def _cap_pop_after(ms, fn=None, *args):
                if callable(fn):
                    pop_steps.append(fn)
                return f"pop-job-{len(pop_steps)}"

            real_pc = mod.time.perf_counter
            with patch.object(mod, "apply_island_region", wraps=mod.apply_island_region) as pop_rgn_spy, \
                 patch.object(mod, "apply_win11_dwm", wraps=mod.apply_win11_dwm) as pop_dwm_spy, \
                 patch.object(app.root, "after", side_effect=_cap_pop_after):
                app._switch_tab("cfg", animate=True)
                assert app.active_tab == "cfg", app.active_tab
                assert app._panel_top_inset == 0, app._panel_top_inset
                assert app._slide_busy is True
                assert pop_rgn_spy.call_count >= 1, "apply_island_region not called during pop-out"
                assert _get_rgn_842(app._panel_hwnd) != 0, "window region not applied during pop-out"
                assert len(pop_steps) >= 1, "pop-out step not scheduled"
                t_future = real_pc() + 5.0
                with patch.object(mod.time, "perf_counter", return_value=t_future):
                    pop_steps[-1]()
                assert app._slide_busy is False
                assert app._panel_top_inset == 0, app._panel_top_inset
                if _nui.is_win11():
                    assert _get_rgn_842(app._panel_hwnd) == 0, "window region not released after pop-out"
                    hr_pop, cr_pop = _get_dwm_842(app._panel_hwnd)
                    assert hr_pop == 0 and cr_pop == 2, (hr_pop, cr_pop)
                    assert any(
                        c.kwargs.get("rounded") is True and c.kwargs.get("corner_pref") == 2
                        for c in pop_dwm_spy.call_args_list
                    ), pop_dwm_spy.call_args_list
                else:
                    assert any(
                        c.kwargs.get("radius") == 14 or (len(c.args) >= 4 and c.args[3] == 14)
                        for c in pop_rgn_spy.call_args_list
                    ), pop_rgn_spy.call_args_list

            cfg_texts = _all_texts()
            assert "SETTINGS" in cfg_texts and "MODULES" in cfg_texts, cfg_texts
            assert not any(t.startswith("QUOTA") for t in cfg_texts), cfg_texts
            assert "CPU" not in cfg_texts and "RAM" not in cfg_texts and "DEVICES" not in cfg_texts, cfg_texts
            app._active_mon = mon_842
            app._switch_tab("home", animate=False)
            assert app.active_tab == "home"

            # (a2) Header has no cam_dot next to the clock; green pin dot appears only when pinned=True
            hdr_src = inspect.getsource(mod.NochiApp._render_header)
            assert "cam_dot" not in hdr_src and "get_dot_photo" not in hdr_src
            app.pinned = False
            app._render()
            hdr_ovals = [i for i in app.canvas.find_withtag("hdr") if app.canvas.type(i) == "oval"]
            assert hdr_ovals == [], hdr_ovals

            # (b) Header renders the same Material Symbols on both wings and on network speeds.
            app.show_media = True
            app.sys_data = {"cpu": 18.0, "ram": 42.0, "disk": 55.0, "dn": 12_500_000.0, "up": 4_200_000.0}
            for w_chk in (500, 560, 760):
                app.panel_w = app._canvas_w = w_chk
                with patch.object(app, "_draw_media_glyph", wraps=app._draw_media_glyph) as glyph_spy:
                    app._render()
                hdr_txt_items = [
                    (app.canvas.itemcget(i, "text"), app.canvas.bbox(i), app.canvas.coords(i))
                    for i in app.canvas.find_withtag("hdr")
                    if app.canvas.type(i) == "text"
                ]
                hdr_icons = {call.args[0]: call.args[2] for call in glyph_spy.call_args_list if call.args[-1] == "hdr"}
                assert {"music_note", "settings", "up", "download", "upload"} <= set(hdr_icons), hdr_icons
                speeds = {mod.fmt_speed(app.sys_data[key]) for key in ("dn", "up")}
                net_items = [it for it in hdr_txt_items if it[0] in speeds]
                assert len(net_items) == 2, (w_chk, hdr_txt_items)
                pill_x1 = w_chk // 2 - 32
                pill_x2 = pill_x1 + 64
                assert all(it[1][2] <= pill_x1 - 2 for it in net_items), (w_chk, net_items)
                assert hdr_icons["music_note"] < hdr_icons["download"] < pill_x1
                assert pill_x2 < hdr_icons["up"] < hdr_icons["settings"]
            app.panel_w = app._canvas_w = 560

            # (c) _on_header_nav(-1 / +1) toggles Left MEDIA & Right CFG wings
            app._close_all_wings_to_home(animate=False)
            with patch.object(app.root, "after", return_value="nav-job"):
                app._on_header_nav(-1)
                app._cancel_wing_anim("media")
                assert app._wing_open["media"] is True and app._wing_open["cfg"] is False
                app._on_header_nav(1)
                app._cancel_wing_anim("cfg")
                assert app._wing_open["media"] is True and app._wing_open["cfg"] is True
                app._on_header_nav(-1)
                app._cancel_wing_anim("media")
                assert app._wing_open["media"] is False and app._wing_open["cfg"] is True
            app._close_all_wings_to_home(animate=False)

            # MEDIA tab fallback in empty / idle state
            app._media_data = {
                "has_media": False,
                "smtc_available": True,
                "status": "idle",
                "title": "",
                "artist": "",
                "album": "",
                "app_name": "",
                "position_sec": 0.0,
                "duration_sec": 0.0,
                "can_seek": False,
                "thumbnail_bytes": None,
                "thumbnail_key": "",
                "session_index": 0,
                "session_count": 0,
                "sessions": [],
                "vol": 0.5,
                "muted": True,
                "vol_available": True,
            }
            app._switch_tab("media", animate=False)
            assert app.active_tab == "media"
            med_empty_texts = _all_texts()
            assert "MULTIMEDIA" in med_empty_texts, med_empty_texts
            assert "IDLE" in med_empty_texts and "--:--" in med_empty_texts, med_empty_texts
            assert any("No active media session" in t for t in med_empty_texts), med_empty_texts

            # Esc from in-panel MEDIA returns to HOME; Esc from HOME collapses
            with patch.object(app, "collapse_to_nochi") as col_spy, \
                 patch.object(app, "_switch_tab", wraps=app._switch_tab) as sw_spy:
                with patch.object(app.root, "after", return_value="slide-job"):
                    app._on_escape()
                app._cancel_slide()
                assert col_spy.call_count == 0
                assert any(c.args and c.args[0] == "home" for c in sw_spy.call_args_list), sw_spy.call_args_list
            app._switch_tab("home", animate=False)
            with patch.object(app, "collapse_to_nochi") as col_spy:
                app._on_escape()
                assert col_spy.call_count == 1

            # The media module gates its icon on both header widths.
            for enabled in (True, False):
                app.show_media = enabled
                for width in (560, 500):
                    app.panel_w = app._canvas_w = width
                    with patch.object(app, "_draw_media_glyph", wraps=app._draw_media_glyph) as glyph_spy:
                        app._render()
                    media_visible = any(call.args[0] == "music_note" and call.args[-1] == "hdr"
                                        for call in glyph_spy.call_args_list)
                    assert media_visible is enabled, (width, enabled, glyph_spy.call_args_list)
            app._switch_tab("media", animate=False)
            assert app.active_tab == "home", app.active_tab

            # Regression: copying password to clipboard must NOT destroy companion wings
            app.show_media = True
            app.panel_w = app._canvas_w = 760
            app._active_mon = {
                "monitor": (0, 0, 1920, 1080),
                "work": (0, 0, 1920, 1040),
            }
            app._is_open = True
            app._copy_to_clipboard("RegTestPass!99", sensitive=True)
            assert app._wings["media"].is_alive(), "media wing destroyed by clipboard copy"
            assert app._wings["cfg"].is_alive(), "cfg wing destroyed by clipboard copy"
            app._set_wing_open("media", True, animate=False)
            app._set_wing_open("cfg", True, animate=False)
            assert app._wing_open["media"] and app._wings["media"].visible, "media wing not visible"
            assert app._wing_open["cfg"] and app._wings["cfg"].visible, "cfg wing not visible"
            app._reposition_open_wings()
            app._hide_all_wings_immediate()
        finally:
            mod.ANIM_STYLES[mod._DEFAULT_ANIM_STYLE] = orig_style_842
    finally:
        app._quit()


try:
    _verify_method_a_3tab_and_multimedia()
    report("8.42 Dynamic Island + Pop-Out Spring Morph + Multimedia + < > Cycle Buttons", True)
except Exception as e:
    report("8.42 Dynamic Island + Pop-Out Spring Morph + Multimedia + < > Cycle Buttons", False, repr(e))


def _verify_opencode_quota():
    import io as _io_843
    import json as _json_843
    import os as _os_843
    import shutil as _shutil_843
    import sqlite3 as _sql_843
    import tempfile as _tmp_843
    import time as _time_843
    import urllib.error as _uerr_843

    class _FakeResp843:
        def __init__(self, payload, status=200):
            self._b = _json_843.dumps(payload).encode("utf-8")
            self.status = status

        def read(self, n=-1):
            return self._b if n < 0 else self._b[:n]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    _tmpd = _tmp_843.mkdtemp(prefix="nochi_oc_843_")
    _orig_oc_db = _mon.OPENCODE_DB_FILE
    _orig_slots = _mon.SLOTS_FILE
    _orig_vault = _mon.VAULT_DIR
    _orig_t3 = _mon.T3_PROVIDERS_DIR
    _orig_cdx = _mon.CODEX_AUTH_FILE
    _orig_open = _mon.urllib.request.urlopen
    try:
        _db_path = _os_843.path.join(_tmpd, "opencode.db")
        _conn = _sql_843.connect(_db_path)
        _conn.execute(
            "CREATE TABLE credential (id TEXT, integration_id TEXT, label TEXT, value TEXT, active INTEGER, time_updated INTEGER)"
        )
        _conn.execute(
            "CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, time_created INTEGER, data TEXT)"
        )
        _now_ms = int(_time_843.time() * 1000)
        _cred_val = _json_843.dumps({
            "type": "oauth",
            "access": "st_test_843",
            "refresh": "rt_test_843",
            "expires": _now_ms + 3600000,
            "metadata": {
                "server": "https://opencode.ai/console",
                "orgID": "org_test_843",
                "email": "oc843@example.com",
            },
        })
        _conn.execute(
            "INSERT INTO credential VALUES (?, ?, ?, ?, ?, ?)",
            ("cred_843", "opencode", "oc843@example.com", _cred_val, 1, _now_ms),
        )
        _conn.execute(
            "INSERT INTO session_message VALUES (?, ?, ?, ?, ?)",
            ("m1", "s1", "assistant", _now_ms - 120000, _json_843.dumps({
                "cost": 0,
                "finish": "stop",
                "tokens": {"input": 100000, "output": 1500, "reasoning": 500, "cache": {"read": 20000, "write": 0}},
            })),
        )
        _conn.execute(
            "INSERT INTO session_message VALUES (?, ?, ?, ?, ?)",
            ("m2", "s1", "assistant", _now_ms - 3 * 86400 * 1000, _json_843.dumps({
                "cost": 0,
                "finish": "stop",
                "tokens": {"input": 50000, "output": 500, "reasoning": 0, "cache": {"read": 0, "write": 0}},
            })),
        )
        _conn.commit()
        _conn.close()

        _mon.OPENCODE_DB_FILE = _db_path
        _mon.SLOTS_FILE = _os_843.path.join(_tmpd, "missing_slots.json")
        _mon.VAULT_DIR = _os_843.path.join(_tmpd, "missing_vault")
        _mon.T3_PROVIDERS_DIR = _os_843.path.join(_tmpd, "missing_t3")
        _mon.CODEX_AUTH_FILE = _os_843.path.join(_tmpd, "missing_codex.json")
        _mon._SLOTS_STAT_CACHE.clear()
        _mon._T3_SETTINGS_CACHE.clear()

        _accs = _mon.discover_all_accounts()
        assert len(_accs) == 1 and _accs[0]["provider"] == "opencode", _accs
        assert _accs[0]["email"] == "oc843@example.com", _accs

        # check_accounts_changed must stay False after a new session_message write (stable cred_sig)
        _mon.check_accounts_changed()
        _conn2 = _sql_843.connect(_db_path)
        _conn2.execute(
            "INSERT INTO session_message VALUES (?, ?, ?, ?, ?)",
            ("m3", "s1", "assistant", _now_ms - 10000, _json_843.dumps({
                "cost": 0,
                "finish": "stop",
                "tokens": {"input": 10000, "output": 500, "reasoning": 0, "cache": {"read": 0, "write": 0}},
            })),
        )
        _conn2.commit()
        _conn2.close()
        assert _mon.check_accounts_changed() is False, "session write should not flip check_accounts_changed"

        _mode = {"case": "free"}

        def _fake_open(req, timeout=6.0):
            url = getattr(req, "full_url", str(req))
            hdrs = {k.lower(): v for k, v in req.header_items()}
            assert "opencode" in hdrs.get("user-agent", "").lower(), hdrs
            c = _mode["case"]
            if "zen/go/v1/usage" in url:
                if c == "go":
                    return _FakeResp843({
                        "usage": {
                            "rolling": {"status": "ok", "percent": 25, "resetsAt": _now_ms + 7200000},
                            "weekly": {"status": "ok", "percent": 10, "resetsAt": _now_ms + 3 * 86400000},
                            "monthly": {"status": "ok", "percent": 5, "resetsAt": _now_ms + 15 * 86400000},
                        }
                    })
                if c == "unauth":
                    raise _uerr_843.HTTPError(url, 401, "Unauthorized", {}, _io_843.BytesIO(b"{}"))
                body = _json_843.dumps({
                    "type": "error",
                    "error": {"type": "EntitlementError", "message": "No Go"},
                }).encode("utf-8")
                raise _uerr_843.HTTPError(url, 403, "Forbidden", {}, _io_843.BytesIO(body))
            if "current-budgets" in url:
                if c == "budget":
                    return _FakeResp843([
                        {"ruleID": "r1", "limitDollars": 20.0, "spentDollars": 5.0, "resetsAt": _now_ms + 86400000}
                    ])
                if c == "unauth":
                    raise _uerr_843.HTTPError(url, 401, "Unauthorized", {}, _io_843.BytesIO(b"{}"))
                return _FakeResp843([])
            raise RuntimeError("unexpected url: " + url)

        _mon.urllib.request.urlopen = _fake_open

        # 1. Free plan
        _q_free = _mon.fetch_account_quota(_accs[0], timeout=3.0)
        assert _q_free.get("oc_mode") == "free" and _q_free.get("oc_limited") is False, _q_free
        assert _q_free.get("oc_24h_steps") == 2 and _q_free.get("oc_7d_steps") == 3, _q_free
        assert _q_free.get("oc_24h_tokens") == 132500 and _q_free.get("oc_7d_tokens") == 183000, _q_free

        # 2. Go plan
        _mode["case"] = "go"
        _q_go = _mon.fetch_account_quota(_accs[0], timeout=3.0)
        assert _q_go.get("oc_mode") == "go", _q_go
        assert abs(_q_go.get("oc_5h", -1) - 0.75) < 1e-6 and abs(_q_go.get("oc_w", -1) - 0.90) < 1e-6, _q_go

        # 3. Budget plan
        _mode["case"] = "budget"
        _q_bud = _mon.fetch_account_quota(_accs[0], timeout=3.0)
        assert _q_bud.get("oc_mode") == "budget" and abs(_q_bud.get("oc_bud", -1) - 0.75) < 1e-6, _q_bud

        # 4. Unauthorized
        _mode["case"] = "unauth"
        _q_401 = _mon.fetch_account_quota(_accs[0], timeout=3.0)
        assert "401" in str(_q_401.get("error", "")), _q_401

        # 5. Free plan rate-limit detection from local DB
        _conn3 = _sql_843.connect(_db_path)
        _conn3.execute(
            "INSERT INTO session_message VALUES (?, ?, ?, ?, ?)",
            ("m4", "s1", "assistant", _now_ms - 1000, _json_843.dumps({
                "error": {"name": "FreeUsageLimitError", "message": "429 rate limit exceeded"},
            })),
        )
        _conn3.commit()
        _conn3.close()
        _mode["case"] = "free"
        _q_lim = _mon.fetch_account_quota(_accs[0], timeout=3.0)
        assert _q_lim.get("oc_mode") == "free" and _q_lim.get("oc_limited") is True, _q_lim

        # 6. UI logo + card render (Free OK, Free LIM, Go)
        _mod_843 = _load_app_module_headless("_agy_app_test_843")
        _app = _mod_843.NochiApp(toggle_evt=None)
        try:
            _logo_oc = _nui.get_opencode_logo_photo(14, "#0c0c10")
            assert _logo_oc is not None and _logo_oc.width() == 14 and _logo_oc.height() == 14
            _app._is_open = True
            _app.show_quota = "on"
            _app.quota_results = [
                dict(_q_free, short_label="OC"),
                dict(_q_lim, short_label="OC-LIM"),
                dict(_q_go, short_label="OC-GO"),
            ]
            _app.panel_w = _app._canvas_w = 560
            _app._render()
            _txts = [
                _cv.itemcget(it, "text")
                for _cv in (_app.canvas, _app._q_canvas)
                for it in _cv.find_all()
                if _cv.type(it) == "text"
            ]
            assert "OC-24H" in _txts and "OC-7D" in _txts and "FREE" in _txts, _txts
            assert "LIMIT" in _txts and "GO" in _txts and "OC-5H" in _txts, _txts
        finally:
            _app._quit()
    finally:
        _mon.urllib.request.urlopen = _orig_open
        _mon.OPENCODE_DB_FILE = _orig_oc_db
        _mon.SLOTS_FILE = _orig_slots
        _mon.VAULT_DIR = _orig_vault
        _mon.T3_PROVIDERS_DIR = _orig_t3
        _mon.CODEX_AUTH_FILE = _orig_cdx
        _mon._SLOTS_STAT_CACHE.clear()
        _mon._T3_SETTINGS_CACHE.clear()
        _shutil_843.rmtree(_tmpd, ignore_errors=True)


try:
    _verify_opencode_quota()
    report("8.43 OpenCode quota (Free + Go + Budget + rate-limit + UI render)", True)
except Exception as e:
    report("8.43 OpenCode quota (Free + Go + Budget + rate-limit + UI render)", False, repr(e))


def _verify_compound_pass_and_clipboard_history():
    import re
    from unittest.mock import patch
    import nochi_monitors as _mon
    mod = _load_app_module_headless("_agy_app_test_844")

    pat = re.compile(r"^[a-z]{6,}[0-9]{2}[@#$!%&*]$")
    for target_len in (12, 16, 20):
        samples = [_mon.gen_proton_pass(target_len) for _ in range(40)]
        assert len(set(samples)) >= 35, "low uniqueness for len=%d" % target_len
        for pw in samples:
            assert len(pw) == target_len, (target_len, pw)
            assert pat.match(pw), "unexpected compound format: %r" % pw
            assert all(ord(ch) < 128 for ch in pw), pw

    app = mod.NochiApp(toggle_evt=None)
    try:
        with patch.object(app, "_copy_to_clipboard") as copy_spy:
            app._gen_pass_and_copy()
            copy_spy.assert_called_once()
            args, kwargs = copy_spy.call_args
            assert pat.match(args[0]), args
            assert kwargs.get("sensitive", False) is False, kwargs

        with patch.object(mod, "_win32_copy_sensitive_text") as sens_spy, \
             patch.object(app.root, "clipboard_clear") as clr_spy, \
             patch.object(app.root, "clipboard_append") as add_spy, \
             patch.object(app.root, "update"):
            app._copy_to_clipboard("bridgeway12#", sensitive=False)
            sens_spy.assert_not_called()
            clr_spy.assert_called_once()
            add_spy.assert_called_once_with("bridgeway12#")
            assert app._clip_secret_digest is None
    finally:
        app._quit()


try:
    _verify_compound_pass_and_clipboard_history()
    report("8.44 Compound-word PASS generator & Win+V clipboard history", True)
except Exception as e:
    report("8.44 Compound-word PASS generator & Win+V clipboard history", False, repr(e))


def _verify_media_play_and_audio_wave():
    import nochi_ui as _nui
    mod = _load_app_module_headless("_agy_app_test_845")

    h0 = _nui._calc_media_eq_heights(0)
    h6 = _nui._calc_media_eq_heights(6)
    assert len(h0) == 5 and all(3 <= v <= 13 for v in h0), h0
    assert h0 != h6, (h0, h6)
    eq_img, eq_w = _nui._draw_media_eq_layer(28, 14, 4, 3, "#4ade80")
    assert eq_w == 14 and eq_img.size == (14, 28), (eq_w, eq_img.size)

    app = mod.NochiApp(toggle_evt=None)
    try:
        app.show_media = True
        app._is_open = True
        app.pinned = True
        app._active_mon = {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040)}
        app._media_data = {
            "has_media": True,
            "status": "playing",
            "title": "Midnight City",
            "artist": "M83",
            "album": "Hurry Up",
            "app_name": "Spotify",
            "position_sec": 74.0,
            "duration_sec": 243.0,
            "can_seek": True,
            "session_count": 2,
            "session_index": 0,
            "session_items": [
                {"index": 0, "app_name": "Spotify", "status": "playing", "title": "Midnight City", "active": True},
                {"index": 1, "app_name": "YouTube", "status": "paused", "title": "Lo-fi", "active": False},
            ],
        }
        app._set_wing_open("media", True, animate=False)
        wing = app._wings["media"]
        # Pure timeline mode: no fake wave items in NOW PLAYING
        assert len(wing.canvas.find_withtag("media_wave")) == 0

        # Regression: Auto Setup button hitbox must work without NameError on _APP_DIR
        from types import SimpleNamespace
        from unittest.mock import patch
        transport = [hb for hb in wing.hitboxes if hb[3] - hb[1] == 44]
        assert [x2 - x1 for x1, _, x2, _, _ in transport] == [44, 52, 44]
        with patch.object(app, "_media_action") as transport_spy:
            for x1, y1, x2, y2, _ in transport:
                app._on_wing_click("media", SimpleNamespace(x=(x1 + x2) / 2, y=(y1 + y2) / 2))
            assert [entry.args for entry in transport_spy.call_args_list] == [
                ("prev_track",), ("play_pause",), ("next_track",),
            ]
        assert not any(getattr(hb[4], "__name__", "") == "_auto_setup_bridge" for hb in wing.hitboxes)
        app._set_wing_open("cfg", True, animate=False)
        cfg = app._wings["cfg"]

        def canvas_texts(target):
            return {target.itemcget(it, "text") for it in target.find_all() if target.type(it) == "text"}

        with patch.object(app, "_yarc_bridge_paths", return_value=()):
            app._render_wing("cfg", max_h=320)
        cfg.win.update_idletasks()
        assert {"ACTIVE SOURCES", "Browser Bridge - No signal", "YouTube: Lo-fi"} <= canvas_texts(cfg.canvas)
        app._on_wing_wheel(SimpleNamespace(widget=cfg.canvas, delta=-960))
        assert cfg.canvas.canvasy(0) > 0, (cfg.canvas.winfo_height(), cfg.canvas.cget("scrollregion"))
        with patch.object(app, "_media_action") as choose_spy:
            row = next(it for it in cfg.canvas.find_all() if cfg.canvas.type(it) == "text"
                       and cfg.canvas.itemcget(it, "text") == "YouTube: Lo-fi")
            x, y = cfg.canvas.coords(row)
            app._on_wing_click("cfg", SimpleNamespace(x=x, y=y - cfg.canvas.canvasy(0)))
            choose_spy.assert_called_once_with("select_session", 1)

        with patch.object(app, "_yarc_bridge_paths", return_value=[os.path.join(mod._APP_DIR, "browser_bridge")]):
            app._render_wing("cfg")
            assert "Browser Bridge - Installed in Y-Arc" in canvas_texts(cfg.canvas)
        auto_hbs = [
            hb for hb in cfg.hitboxes
            if getattr(hb[4], "__name__", "") == "_auto_setup_bridge"
        ]
        assert len(auto_hbs) == 1, "Auto Setup hitbox missing"
        hx1, hy1, hx2, hy2, _ = auto_hbs[0]
        with patch.object(app, "_copy_to_clipboard") as clip_spy, \
             patch.object(app, "_install_bridge_to_yarc_profiles", return_value=3) as yarc_spy, \
             patch.object(mod.threading, "Thread"):
            app._on_wing_click("cfg", SimpleNamespace(x=(hx1 + hx2) / 2, y=(hy1 + hy2) / 2 - cfg.canvas.canvasy(0)))
            clip_spy.assert_called_once()
            yarc_spy.assert_called_once()
            assert clip_spy.call_args.args[0].endswith("browser_bridge"), clip_spy.call_args
            assert "Y-Arc" in app._bridge_setup_msg, app._bridge_setup_msg
            assert any("Restart Y-Arc" in label for label in canvas_texts(cfg.canvas))

        # Verify smoothed-out UP NEXT / SUGGESTIONS with thumbnails
        app._media_queue.put(dict(app._media_data, bridge_connected=True))
        app._poll_command_queue()
        assert "Browser Bridge - Connected" in canvas_texts(cfg.canvas)
        app._media_queue.put(dict(app._media_data, bridge_update_required=True))
        app._poll_command_queue()
        assert "Browser Bridge - Reload required" in canvas_texts(cfg.canvas)
        assert "ACTIVE SOURCES" not in canvas_texts(wing.canvas)
        app._media_data["bridge_source"] = "youtube"
        app._media_data["queue"] = [
            {"index": 0, "title": "Playlist Track", "duration_sec": 310.0},
        ]
        app._media_data["suggestions"] = [
            {"index": i + 1, "title": f"Suggested Video {i:02}", "duration_sec": 240.0}
            for i in range(12)
        ]
        app._media_data["bridge_client_id"] = "youtube-tab"
        app._render_wing("media")

        def wing_texts():
            return canvas_texts(wing.canvas)

        assert {"Playlist Track", "UP NEXT - YOUTUBE", "Suggested"} <= wing_texts()
        app._select_media_list("suggestions")
        assert {"SUGGESTED - YOUTUBE", "Suggested Video 00", "04:00"} <= wing_texts(), wing_texts()
        assert "Playlist Track" not in wing_texts() and "Suggested Video 11" not in wing_texts()
        _, x1, y1, _, _, _, max_offset = app._media_list_view
        event = SimpleNamespace(x=x1 + 10, y=y1 + 80, delta=-120)
        assert app._on_media_list_wheel(event) == "break"
        assert "Suggested Video 00" not in wing_texts()
        app._render_wing("media")
        assert app._media_list_offsets["suggestions"] == 1
        app._scroll_media_list(max_offset, page=True)
        assert "Suggested Video 11" in wing_texts()
        with patch.object(app, "_media_action") as play_spy:
            last_row = next(it for it in wing.canvas.find_all() if wing.canvas.type(it) == "text"
                            and wing.canvas.itemcget(it, "text") == "Suggested Video 11")
            x, y = wing.canvas.coords(last_row)
            app._on_wing_click("media", SimpleNamespace(x=x, y=y))
            play_spy.assert_called_once_with("play_queue_index", 12, "youtube-tab", "", "Suggested Video 11")
        app._select_media_list("queue")
        assert "Playlist Track" in wing_texts()
        app._hide_all_wings_immediate()
    finally:
        app._quit()


try:
    _verify_media_play_and_audio_wave()
    report("8.45 Media Play window polish & 5-bar + live audio wave visualizer", True)
except Exception as e:
    report("8.45 Media Play window polish & 5-bar + live audio wave visualizer", False, repr(e))


# ---------------------------------------------------------------------------
# 9. SUMMARY
# ---------------------------------------------------------------------------
section("SUMMARY")

total  = len(_results)
passed = sum(1 for s, _, _ in _results if s == PASS)
failed = sum(1 for s, _, _ in _results if s == FAIL)

for status, label, detail in _results:
    if status == FAIL:
        print("[FAIL] %s%s" % (label, (": " + detail) if detail else ""))

print("")
print("Results: %d/%d passed, %d failed" % (passed, total, failed))
if failed == 0:
    print("ALL CHECKS PASSED")
else:
    print("SOME CHECKS FAILED -- see [FAIL] lines above")
    sys.exit(1)
