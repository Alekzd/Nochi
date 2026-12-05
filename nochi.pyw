# NON_ASCII=0
# nochi.pyw -- Nochi main entry point
# Pure ASCII enforced: NON_ASCII=0

import ctypes
from ctypes import wintypes
import hashlib
import hmac
import json
import math
import os
import queue
import sys
import threading
import time
import traceback

# ---------------------------------------------------------------------------
# 0. App directory & fatal dependency guard (zero external dependencies)
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    _APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


def _fatal_missing_dep(dep_name, err_str):
    log_path = os.path.join(_APP_DIR, "nochi.log")
    msg = (
        "Nochi cannot start because required dependency '%s' is missing.\n\n"
        "Details: %s\n\n"
        "Please run install_nochi.bat (or install %s) and try launching again."
    ) % (dep_name, err_str, dep_name)
    try:
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write("[%s] FATAL missing dep %s: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), dep_name, err_str))
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(None, msg, "Nochi - Missing Dependency", 0x00000010)
    except Exception:
        pass
    sys.exit(1)


try:
    import tkinter as tk
    from tkinter import font as tkfont
except ImportError as _tk_err:
    _fatal_missing_dep("tkinter", str(_tk_err))

# ---------------------------------------------------------------------------
# 1. DPI AWARENESS (must be FIRST before any window creation)
# ---------------------------------------------------------------------------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# ---------------------------------------------------------------------------
# 1.1 HIGH-PRECISION 1MS TIMER FOR 100Hz+ DISPLAYS
# ---------------------------------------------------------------------------
try:
    winmm = ctypes.WinDLL("winmm", use_last_error=True)
    winmm.timeBeginPeriod(1)
except Exception:
    winmm = None

# ---------------------------------------------------------------------------
# 3. Import strictly from the documented contracts
# ---------------------------------------------------------------------------
import nochi_monitors
try:
    import nochi_ui
except ImportError as _ui_err:
    _err_txt = str(_ui_err)
    _missing_name = "pillow" if ("PIL" in _err_txt or "pillow" in _err_txt.lower()) else "nochi_ui / pillow"
    _fatal_missing_dep(_missing_name, _err_txt)

from nochi_monitors import (
    log_line,
    atomic_write_json,
    fmt_speed,
    fmt_countdown,
    fmt_age_short,
    short_model_name,
    gen_proton_pass,
    get_default_autostart_cmd,
    set_autostart,
    is_autostart_enabled,
    SystemMonitor,
    AgentFSMonitor,
    PeripheralBatteryMonitor,
    discover_all_accounts,
    fetch_account_quota,
    fetch_all_quotas_concurrent,
    check_accounts_changed,
    has_any_agent_sources,
    clear_codex_ram_tokens,
    UI_CFG_FILE,
    ICON_FILE,
)

def _noop_resolve_t3(ids):
    return set()

_INIT_RESOLVE_T3 = getattr(nochi_monitors, "resolve_t3_instance_emails", _noop_resolve_t3)
resolve_t3_instance_emails = _INIT_RESOLVE_T3

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002
_CLIP_SENSITIVE_CLEAR_MS = 45000
_CLIP_EXCLUDE_FORMATS = (
    "ExcludeClipboardContentFromMonitorProcessing",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
)

_clip_u32 = ctypes.WinDLL("user32", use_last_error=True)
_clip_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_clip_u32.OpenClipboard.argtypes = [wintypes.HWND]
_clip_u32.OpenClipboard.restype = wintypes.BOOL
_clip_u32.CloseClipboard.argtypes = []
_clip_u32.CloseClipboard.restype = wintypes.BOOL
_clip_u32.EmptyClipboard.argtypes = []
_clip_u32.EmptyClipboard.restype = wintypes.BOOL
_clip_u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_clip_u32.SetClipboardData.restype = wintypes.HANDLE
_clip_u32.GetClipboardData.argtypes = [wintypes.UINT]
_clip_u32.GetClipboardData.restype = wintypes.HANDLE
_clip_u32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
_clip_u32.IsClipboardFormatAvailable.restype = wintypes.BOOL
_clip_u32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_clip_u32.RegisterClipboardFormatW.restype = wintypes.UINT
_clip_k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_clip_k32.GlobalAlloc.restype = ctypes.c_void_p
_clip_k32.GlobalFree.argtypes = [ctypes.c_void_p]
_clip_k32.GlobalFree.restype = ctypes.c_void_p
_clip_k32.GlobalLock.argtypes = [ctypes.c_void_p]
_clip_k32.GlobalLock.restype = ctypes.c_void_p
_clip_k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
_clip_k32.GlobalUnlock.restype = wintypes.BOOL
_clip_k32.GlobalSize.argtypes = [ctypes.c_void_p]
_clip_k32.GlobalSize.restype = ctypes.c_size_t


def _win32_open_clipboard(hwnd=None) -> bool:
    for owner in (hwnd or None, None):
        if _clip_u32.OpenClipboard(owner):
            return True
        time.sleep(0.01)
    return False


def _win32_set_clipboard_bytes(fmt: int, raw: bytes) -> bool:
    hmem = _clip_k32.GlobalAlloc(_GMEM_MOVEABLE, len(raw))
    if not hmem:
        return False
    ptr = _clip_k32.GlobalLock(hmem)
    if not ptr:
        _clip_k32.GlobalFree(hmem)
        return False
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        _clip_k32.GlobalUnlock(hmem)
    if not _clip_u32.SetClipboardData(fmt, hmem):
        _clip_k32.GlobalFree(hmem)
        return False
    return True


def _win32_copy_sensitive_text(text: str, hwnd=None) -> bool:
    raw_u16 = (str(text) + "\x00").encode("utf-16-le")
    if not _win32_open_clipboard(hwnd):
        return False
    try:
        if not _clip_u32.EmptyClipboard():
            return False
        if not _win32_set_clipboard_bytes(_CF_UNICODETEXT, raw_u16):
            return False
        dword_zero = b"\x00\x00\x00\x00"
        for fmt_name in _CLIP_EXCLUDE_FORMATS:
            fmt_id = _clip_u32.RegisterClipboardFormatW(fmt_name)
            if fmt_id:
                _win32_set_clipboard_bytes(fmt_id, dword_zero)
        return True
    finally:
        _clip_u32.CloseClipboard()


def _win32_clear_clipboard_if_digest(expected_digest: bytes, hwnd=None) -> bool:
    if not _win32_open_clipboard(hwnd):
        return False
    try:
        if not _clip_u32.IsClipboardFormatAvailable(_CF_UNICODETEXT):
            return True
        hdata = _clip_u32.GetClipboardData(_CF_UNICODETEXT)
        if not hdata:
            return True
        ptr = _clip_k32.GlobalLock(hdata)
        if not ptr:
            return False
        try:
            sz = _clip_k32.GlobalSize(hdata)
            max_chars = int(sz // 2) if sz else 0
            cur_text = ctypes.wstring_at(ptr, max_chars).split("\x00", 1)[0] if max_chars > 0 else ""
        finally:
            _clip_k32.GlobalUnlock(hdata)
        cur_digest = hashlib.sha256(cur_text.encode("utf-8")).digest()
        if hmac.compare_digest(cur_digest, expected_digest):
            _clip_u32.EmptyClipboard()
        return True
    finally:
        _clip_u32.CloseClipboard()

from nochi_ui import (
    THEMES,
    FONT_PRESETS,
    u32,
    k32,
    dwmapi,
    gdi32,
    HWND_TOPMOST,
    SWP_NOSIZE,
    SWP_NOMOVE,
    SWP_NOZORDER,
    SWP_NOACTIVATE,
    SWP_FRAMECHANGED,
    SWP_SHOWWINDOW,
    get_current_desktop_name,
    acquire_single_instance,
    get_top_hwnd,
    apply_toolwindow_style,
    is_win11,
    apply_win11_dwm,
    apply_top_flush_region,
    get_all_monitors_full,
    has_monitor_above,
    get_cursor_pos,
    get_cursor_monitor_full,
    get_hwnd_rect,
    hex_to_rgb,
    hex_to_colorref,
    create_tray_image,
    ensure_app_icon,
    get_ring_photo,
    get_rrect_corners,
    get_rrect_photo,
    get_dot_photo,
    get_led_photo,
    get_nochi_bar_photo,
    is_screen_capture_or_drag_active,
    NochiBarManager,
)

try:
    from nochi_ui import get_agy_logo_photo
except ImportError:
    get_agy_logo_photo = None

try:
    from nochi_ui import get_codex_logo_photo
except ImportError:
    get_codex_logo_photo = None

try:
    from nochi_ui import get_claude_logo_photo
except ImportError:
    get_claude_logo_photo = None

try:
    from PIL import Image, ImageTk
    import pystray
    _HAS_PYSTRAY = True
except ImportError:
    _HAS_PYSTRAY = False

# ---------------------------------------------------------------------------
# 4. Identity / Singleton constants
# ---------------------------------------------------------------------------
SINGLETON_MUTEX_BASE = r"Local\NochiMutex"
TOGGLE_EVENT_BASE    = r"Local\NochiToggleEvt"
_DEVWATCH_CLS_LOCK   = threading.Lock()
_DEVWATCH_CLS_SEQ    = 0

_DEFAULT_THEME      = "OLED"
_DEFAULT_PANEL_W    = 560
_QUOTA_COMPACT_ROW_H = 54
_DWM_PANEL_R        = 8
_DWM_TOP_HIDE       = 8
_DEFAULT_ALL_MON    = True
_DEFAULT_HOVER_OPEN = True
_DEFAULT_PINNED     = False
_DEFAULT_OPACITY       = 0.96
_DEFAULT_ANIM_STYLE    = "fluid_spring"
_DEFAULT_BATT_POLL_SEC = 300
_BATT_POLL_PRESETS     = (("Auto", 0), ("60s", 60), ("300s", 300), ("600s", 600))
_VALID_BATT_POLL_SECS  = (0, 60, 300, 600)
_VALID_MODULE_MODES    = ("auto", "on", "off")

# ---------------------------------------------------------------------------
# 4.1 Animation Philosophy Registry & Pure-Math Curve Evaluators
# ---------------------------------------------------------------------------
def _phase(t, start, end):
    """Map t in [0, 1] into normalized sub-window [start, end]."""
    if t <= start:
        return 0.0
    if t >= end:
        return 1.0
    return (t - start) / (end - start)


def _ease_cubic_out(t):
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return 1.0 - (1.0 - t) ** 3


def _ease_quartic_out(progress):
    """Zero-overshoot quartic ease-out (Apple ProMotion / macOS style)."""
    if progress <= 0.0:
        return 0.0
    if progress >= 1.0:
        return 1.0
    return 1.0 - (1.0 - progress) ** 4


def _ease_spring_damped(t, omega=None, zeta=0.78, v0_ratio=0.26):
    """Analytical damped harmonic spring with zero terminal velocity (C1 settle), clamped to [0, 1]."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    s = math.sqrt(1.0 - zeta * zeta)
    if omega is None:
        # Align first harmonic peak (dy/dt = 0) with t = 1.0 so terminal velocity tapers to 0.
        wd = math.pi - math.atan2(v0_ratio * s, 1.0 - zeta * v0_ratio)
        omega = wd / s
    else:
        wd = omega * s
    v0 = v0_ratio * omega
    c = (zeta * omega - v0) / wd
    end = 1.0 - math.exp(-zeta * omega) * (math.cos(wd) + c * math.sin(wd))
    val = 1.0 - math.exp(-zeta * omega * t) * (math.cos(wd * t) + c * math.sin(wd * t))
    if end > 1e-6:
        val /= end
    return max(0.0, min(1.0, val))


def _cubic_bezier(x1, y1, x2, y2, t):
    """Fast Newton-Raphson + bisection solver for CSS/Material cubic-bezier."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    cx = 3.0 * x1
    bx = 3.0 * (x2 - x1) - cx
    ax = 1.0 - cx - bx
    cy = 3.0 * y1
    by = 3.0 * (y2 - y1) - cy
    ay = 1.0 - cy - by
    u = t
    lo, hi = 0.0, 1.0
    for _ in range(8):
        x = ((ax * u + bx) * u + cx) * u
        err = x - t
        if abs(err) < 1e-6:
            break
        if err < 0.0:
            lo = u
        else:
            hi = u
        dx = (3.0 * ax * u + 2.0 * bx) * u + cx
        if abs(dx) > 1e-5:
            un = u - err / dx
            u = un if lo < un < hi else 0.5 * (lo + hi)
        else:
            u = 0.5 * (lo + hi)
    return max(0.0, min(1.0, ((ay * u + by) * u + cy) * u))


def _ease_expo_out(t):
    """Normalized exponential ease-out (1 - 2^(-10t)) for hyper-crisp response."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return (1.0 - (2.0 ** (-10.0 * t))) / 0.9990234375


def _eval_fluid_spring_expand(p):
    # Dynamic Island: horizontal ears widen first (0..0.94), height unfolds organically from Frame 1 (0.015..1.0)
    ew = _ease_spring_damped(_phase(p, 0.00, 0.94), zeta=0.78, v0_ratio=0.32)
    eh = _ease_spring_damped(_phase(p, 0.015, 1.00), zeta=0.78, v0_ratio=0.24)
    ea = _ease_cubic_out(_phase(p, 0.00, 0.78))
    er = _ease_spring_damped(_phase(p, 0.02, 0.96), zeta=0.80, v0_ratio=0.20)
    return ew, eh, ea, er


def _eval_fluid_spring_collapse(p):
    # Asymmetric Disney follow-through: height retracts upward (0..0.94), width tucks inward (0.015..1.0)
    eh = _ease_spring_damped(_phase(p, 0.00, 0.94), zeta=0.78, v0_ratio=0.32)
    ew = _ease_spring_damped(_phase(p, 0.015, 1.00), zeta=0.78, v0_ratio=0.24)
    ea = _phase(p, 0.08, 1.00) ** 1.35
    er = _ease_spring_damped(_phase(p, 0.02, 0.98), zeta=0.80, v0_ratio=0.20)
    return ew, eh, ea, er


def _eval_prom_silk_expand(p):
    # Apple ProMotion Silk: zero-overshoot quartic ease-out with whisper 4% width lead
    ew = _ease_quartic_out(_phase(p, 0.00, 0.96))
    eh = _ease_quartic_out(_phase(p, 0.04, 1.00))
    ea = _ease_quartic_out(p)
    er = _ease_quartic_out(p)
    return ew, eh, ea, er


def _eval_prom_silk_collapse(p):
    eh = _ease_quartic_out(_phase(p, 0.00, 0.96))
    ew = _ease_quartic_out(_phase(p, 0.04, 1.00))
    ea = _ease_quartic_out(_phase(p, 0.06, 1.00))
    er = _ease_quartic_out(p)
    return ew, eh, ea, er


def _eval_m3_expressive_expand(p):
    # Material 3 Emphasized Decelerate: energetic burst + long velvety settle tail
    ew = _cubic_bezier(0.05, 0.7, 0.1, 1.0, _phase(p, 0.00, 0.90))
    eh = _cubic_bezier(0.05, 0.7, 0.1, 1.0, _phase(p, 0.04, 1.00))
    ea = _ease_cubic_out(_phase(p, 0.00, 0.55))
    er = _cubic_bezier(0.05, 0.7, 0.1, 1.0, p)
    return ew, eh, ea, er


def _eval_m3_expressive_collapse(p):
    # Material 3 Emphasized exit: asymmetric fast acceleration into smooth Nochi rest
    eh = _cubic_bezier(0.2, 0.0, 0.0, 1.0, _phase(p, 0.00, 0.92))
    ew = _cubic_bezier(0.2, 0.0, 0.0, 1.0, _phase(p, 0.05, 1.00))
    ea = _phase(p, 0.15, 1.00) ** 1.35
    er = _cubic_bezier(0.2, 0.0, 0.0, 1.0, p)
    return ew, eh, ea, er


def _eval_hyper_crisp_expand(p):
    # Linear / Raycast Hyper-Crisp: lockstep 1:1 exponential ease-out + immediate alpha clarity
    e = _ease_expo_out(p)
    ea = min(1.0, e * 1.15)
    return e, e, ea, e


def _eval_hyper_crisp_collapse(p):
    e = _ease_expo_out(p)
    ea = _phase(p, 0.10, 1.00)
    return e, e, ea, e


ANIM_STYLE_ORDER = ("fluid_spring", "prom_silk", "m3_expressive", "hyper_crisp")

ANIM_STYLES = {
    "fluid_spring": {
        "name": "Dynamic Island Fluid Spring",
        "label": "Spring",
        "btn_w": 54,
        "expand_dur": 0.28,
        "collapse_dur": 0.21,
        "expand_a_start": 0.35,
        "collapse_a_end": 0.10,
        "eval_expand": _eval_fluid_spring_expand,
        "eval_collapse": _eval_fluid_spring_collapse,
    },
    "prom_silk": {
        "name": "Apple ProMotion Silk",
        "label": "Silk",
        "btn_w": 46,
        "expand_dur": 0.24,
        "collapse_dur": 0.18,
        "expand_a_start": 0.35,
        "collapse_a_end": 0.10,
        "eval_expand": _eval_prom_silk_expand,
        "eval_collapse": _eval_prom_silk_collapse,
    },
    "m3_expressive": {
        "name": "Material 3 Expressive Emphasized",
        "label": "Emphasized",
        "btn_w": 60,
        "expand_dur": 0.26,
        "collapse_dur": 0.20,
        "expand_a_start": 0.30,
        "collapse_a_end": 0.10,
        "eval_expand": _eval_m3_expressive_expand,
        "eval_collapse": _eval_m3_expressive_collapse,
    },
    "hyper_crisp": {
        "name": "Linear / Raycast Hyper-Crisp",
        "label": "Crisp",
        "btn_w": 50,
        "expand_dur": 0.17,
        "collapse_dur": 0.13,
        "expand_a_start": 0.65,
        "collapse_a_end": 0.15,
        "eval_expand": _eval_hyper_crisp_expand,
        "eval_collapse": _eval_hyper_crisp_collapse,
    },
}

# ---------------------------------------------------------------------------
# Win32 helpers used locally
# ---------------------------------------------------------------------------
_GAS_LMB = 0x01  # VK_LBUTTON


def _get_async_key(vk):
    return bool(u32.GetAsyncKeyState(vk) & 0x8000)


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------
def _load_config():
    defaults = {
        "theme": _DEFAULT_THEME,
        "font": "Cascadia",
        "opacity": _DEFAULT_OPACITY,
        "hover_open": _DEFAULT_HOVER_OPEN,
        "all_monitors": _DEFAULT_ALL_MON,
        "pinned": _DEFAULT_PINNED,
        "panel_w": _DEFAULT_PANEL_W,
        "autostart": is_autostart_enabled(),
        "auto_hide": True,
        "anim_style": _DEFAULT_ANIM_STYLE,
        "batt_poll_sec": _DEFAULT_BATT_POLL_SEC,
        "show_quota": "auto",
        "show_agents": "auto",
        "show_pass": True,
    }
    if os.path.exists(UI_CFG_FILE):
        try:
            with open(UI_CFG_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if raw.get("theme") in THEMES:
                defaults["theme"] = raw["theme"]
            if raw.get("font") in FONT_PRESETS:
                defaults["font"] = raw["font"]
            if isinstance(raw.get("opacity"), (int, float)):
                defaults["opacity"] = max(0.60, min(1.0, float(raw["opacity"])))
            for bk in ("hover_open", "all_monitors", "pinned", "autostart", "auto_hide", "show_pass"):
                if isinstance(raw.get(bk), bool):
                    defaults[bk] = raw[bk]
            if isinstance(raw.get("panel_w"), int):
                defaults["panel_w"] = max(480, min(900, raw["panel_w"]))
            if raw.get("anim_style") in ANIM_STYLES:
                defaults["anim_style"] = raw["anim_style"]
            bps = raw.get("batt_poll_sec")
            if isinstance(bps, int) and not isinstance(bps, bool) and bps in _VALID_BATT_POLL_SECS:
                defaults["batt_poll_sec"] = bps
            for mk in ("show_quota", "show_agents"):
                if raw.get(mk) in _VALID_MODULE_MODES:
                    defaults[mk] = raw[mk]
        except Exception:
            pass
    return defaults


def _save_config(app):
    try:
        atomic_write_json(UI_CFG_FILE, {
            "theme": app.theme_name,
            "font": app.font_name,
            "opacity": round(app.opacity, 2),
            "hover_open": app.hover_open,
            "all_monitors": app.all_monitors,
            "pinned": app.pinned,
            "panel_w": int(app.panel_w),
            "autostart": app.autostart,
            "auto_hide": app.auto_hide,
            "anim_style": app.anim_style,
            "batt_poll_sec": int(app.batt_poll_sec),
            "show_quota": app.show_quota,
            "show_agents": app.show_agents,
            "show_pass": bool(app.show_pass),
        })
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------
class NochiApp:
    """Nochi -- Dynamic Island style top-center drop-down panel."""

    def __init__(self, toggle_evt=None):
        cfg = _load_config()
        self.theme_name  = cfg["theme"]
        self.font_name   = cfg["font"]
        self.opacity     = cfg["opacity"]
        self.hover_open  = cfg["hover_open"]
        self.all_monitors = cfg["all_monitors"]
        self.pinned      = cfg["pinned"]
        self.panel_w     = cfg["panel_w"]
        self.autostart     = cfg["autostart"]
        self.auto_hide     = cfg["auto_hide"]
        self.anim_style    = cfg["anim_style"]
        self.batt_poll_sec = cfg["batt_poll_sec"]
        self.show_quota    = cfg["show_quota"]
        self.show_agents   = cfg["show_agents"]
        self.show_pass     = cfg["show_pass"]
        if self.autostart:
            try:
                set_autostart(True)
            except Exception:
                pass

        self.pal  = THEMES[self.theme_name]
        self.fset = FONT_PRESETS[self.font_name]

        # Monitors
        self.sys_mon   = SystemMonitor()
        self.agent_mon = AgentFSMonitor()
        self.batt_mon  = PeripheralBatteryMonitor()

        # Tkinter root (hidden controller window)
        self.root = tk.Tk()
        self.root.report_callback_exception = self._on_tk_error
        self.root.title("Nochi")
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.configure(bg=self.pal["bg"])
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.05)

        # Expanded panel (main window)
        self._panel = tk.Toplevel(self.root)
        self._panel.withdraw()
        self._panel.overrideredirect(True)
        self._panel.configure(bg=self.pal["bg"])
        self._panel.attributes("-topmost", True)
        self._panel.attributes("-alpha", 0.05)
        self._panel.report_callback_exception = self._on_tk_error

        self._panel_hwnd = None
        self._panel_top_inset = 0
        self._is_open    = False
        self._animating  = False
        self._anim_job   = None
        self._alive      = True

        # Canvas for the expanded panel
        self.canvas = tk.Canvas(
            self._panel, bg=self.pal["bg"], bd=0, highlightthickness=0
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<ButtonPress-1>", self._on_click)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self._panel.bind("<Escape>", lambda e: self.collapse_to_nochi())

        # Reusable internal viewport canvas for scrollable Quota grid
        self._q_canvas = tk.Canvas(
            self.canvas, bg=self.pal["card"], bd=0, highlightthickness=0
        )
        self._q_canvas.bind("<ButtonPress-1>", self._on_q_click)
        self._q_canvas.bind("<Motion>", self._on_q_motion)
        self._q_canvas.bind("<MouseWheel>", self._on_quota_wheel)

        # State
        self._toggle_evt = toggle_evt
        self._stop_hotkey = False
        self._hotkey_tid  = None
        self._hotkey_thread = None
        self._cmd_queue   = queue.Queue()

        self._photo_refs  = []
        self._hitboxes    = []
        self._q_photo_refs = []
        self._q_hitboxes  = []
        self._font_obj_cache = {}
        self._text_w_cache   = {}
        self._scroll_y    = 0
        self._content_h   = 520
        self._canvas_w    = self.panel_w
        self._canvas_h    = 520
        self._quota_scroll_y   = 0
        self._quota_max_scroll = 0
        self._quota_total_h    = 0
        self._quota_vp_box     = None
        self._quota_sb_geom    = None
        self._settings_open = False
        self._pointer_inside = False
        self._slider_box  = None
        self._dragging_slider = False
        self._pulse_phase = 0
        self._opened_at   = 0.0
        self._agents_busy = False
        self._agents_queue = queue.Queue()
        self._batt_queue   = queue.Queue()
        self._quota_queue  = queue.Queue()
        self._quota_time_str = "--:--:--"
        self._quota_notice = ""
        self._quota_notice_until = 0.0

        # Data caches
        self.sys_data = {
            "cpu": 0.0,
            "ram_pct": 0.0, "ram_u": 0.0, "ram_t": 0.0,
            "dsk_pct": 0.0, "dsk_u": 0.0, "dsk_t": 0.0,
            "dn": 0.0, "up": 0.0,
        }
        self.agents_data = {
            "ts": 0.0, "run": 0, "done": 0, "wait": 0, "idle": 0,
            "sub_total": 0, "ticker": "", "groups": [],
        }
        self.devices_data          = []
        self._batt_lock            = threading.Lock()
        self._batt_poll_lock       = threading.Lock()
        self._batt_wake_evt        = threading.Event()
        self._batt_last_mono       = 0.0
        self._batt_last_ts         = 0.0
        self._batt_next_due_mono   = 0.0
        self._batt_busy            = False
        self._batt_ui_busy         = False
        self._batt_force_req       = False
        self._batt_immed_req       = False
        self._batt_last_expand_mono = 0.0
        self._batt_thread          = None
        self._dirty_while_anim     = False
        self._fit_while_anim       = False
        self._devwatch_tid         = None
        self._devwatch_hwnd        = None
        self._devwatch_thread      = None
        self._stop_devwatch        = False
        self._devwatch_timer       = None
        self._devwatch_timer_lock  = threading.Lock()
        self._devwatch_wndproc     = None

        self.quota_results = []
        self._quota_busy   = False
        self._quota_hot_busy = False
        self._quota_loaded_once = False
        self._agent_sources_cache = (0.0, False)
        self._known_accounts = []
        self._known_account_sigs = set()
        self._quota_discovery_revision = 0
        self._new_slot_emails = set()
        self._new_slot_badge_text = ""
        self._new_slot_badge_until = 0.0
        self._quota_last_mono = 0.0
        self._quota_acc_last_mono = {}
        self._t3_prev_active_instances = set()
        self._t3_prev_watermarks = None
        self._quota_pending_emails = set()
        self._quota_pending_all = False
        self._quota_subset_job = None
        self._quota_flush_due_mono = 0.0
        self._quota_err_streak = 0
        self._quota_err_until = 0.0
        self._quota_inflight_emails = set()

        # Pass generator state
        self.pass_len     = 12
        self.current_pass = ""
        self.pass_history = []
        self._copy_status  = ""
        self._copy_until   = 0.0
        self._clip_clear_job = None
        self._clip_secret_digest = None

        # Agents section state (default expanded per user request)
        self._agents_expanded = True
        self._agents_scroll   = 0

        # Engagement state: False = hover peek, True = click engaged
        self._engaged         = False
        self._cursor_leave_ts = 0.0

        # Active monitor for expand (the one we expanded on)
        self._active_mon = None

        # --- NochiBarManager (resting Nochi bar) ---
        self.nochi_mgr = NochiBarManager(
            self.root,
            get_palette_fn=lambda: self.pal,
            get_font_fn=lambda: self.fset,
            get_theme_name_fn=lambda: self.theme_name,
            on_expand_fn=self._on_nochi_expand,
            get_hover_open_fn=lambda: self.hover_open,
            get_all_monitors_fn=lambda: self.all_monitors,
        )

        # App icon
        self._set_app_icon()

        # Initial render + hwnd setup
        self._gen_pass_initial()
        self._render()
        self._panel.update_idletasks()
        self._panel_hwnd = get_top_hwnd(self._panel)
        apply_toolwindow_style(self._panel_hwnd)

        # Tray
        self._tray_icon = None
        self._start_tray()

        # Hotkey thread
        self._start_hotkey_thread()

        # Schedule polling loops
        self.root.after(50,   self._poll_command_queue)
        self.root.after(200,  self._poll_sys_tick)
        self.root.after(400,  self._poll_agents_tick)
        self.root.after(600,  self._pulse_tick)
        self.root.after(1500, self._nochi_keep_topmost_tick)

        # Battery: unified single worker + optional 2.4G activity monitor + USB/wake watcher
        if hasattr(self.batt_mon, "start_activity_monitor"):
            try:
                self.batt_mon.start_activity_monitor(
                    on_change=lambda: self._trigger_batt_poll(
                        force=False, immediate=True, reason="kb_activity"
                    )
                )
            except Exception as ex:
                log_line(f"batt activity_mon err: {ex}")
        self._start_device_watch_thread()
        self.root.after(1000, self._ensure_batt_initial)
        self._batt_thread = threading.Thread(
            target=self._battery_bg_thread, daemon=True, name="AGYBatteryBG"
        )
        self._batt_thread.start()

        # Initial quota fetch, 3s hot-discovery watcher & 5-min periodic cadence
        self.root.after(1200, self._refresh_quota_async)
        self.root.after(3000, self._poll_account_slots_tick)
        self.root.after(300000, self._poll_quota_periodic_tick)

        # Show resting Nochi bar (already built inside NochiBarManager.__init__)
        self.nochi_mgr.show()

        log_line(
            f"Nochi started pid={os.getpid()} "
            f"panel_w={self.panel_w} theme={self.theme_name} monitors={len(get_all_monitors_full())}"
        )

    # -----------------------------------------------------------------------
    # TK error
    # -----------------------------------------------------------------------
    def _on_tk_error(self, exc, val, tb):
        log_line("TK_ERR:\n" + "".join(traceback.format_exception(exc, val, tb)))

    # -----------------------------------------------------------------------
    # App icon
    # -----------------------------------------------------------------------
    def _set_app_icon(self):
        try:
            ico = ensure_app_icon(ICON_FILE)
            if ico and os.path.exists(ico):
                self._panel.iconbitmap(default=ico)
            if _HAS_PYSTRAY:
                img = create_tray_image(64)
                self._icon_photo = ImageTk.PhotoImage(img)
                self._panel.iconphoto(True, self._icon_photo)
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # Nochi manager callback
    # -----------------------------------------------------------------------
    def _on_nochi_expand(self, mon_dict, engaged=False):
        self.expand_from_nochi(mon_dict, engaged=engaged)

    # -----------------------------------------------------------------------
    # 5. MORPH ANIMATION -- VSync-locked DWM hardware-paced clip morph
    # -----------------------------------------------------------------------
    def _wait_vsync(self, fast_returns):
        """Block until the next DWM hardware VSync (with 5ms fallback if DWM returns fast)."""
        try:
            t0 = time.perf_counter()
            hr = dwmapi.DwmFlush()
            dt = time.perf_counter() - t0
            if hr != 0:
                time.sleep(0.005)
                return 0
            if dt < 0.00025:
                fast_returns += 1
                if fast_returns >= 2:
                    time.sleep(0.005)
                return fast_returns
            return 0
        except Exception:
            time.sleep(0.005)
            return 0

    def _run_morph_loop(self, duration, on_frame):
        """Drive morph frames locked to DWM hardware VSync (60Hz-240Hz+)."""
        if not (self._alive and self._animating):
            return
        # Render Frame 0 (progress=0.0) and flush Tk/Win32 before starting the clock
        # so initial root.update() stalls cannot skip early animation curve frames.
        on_frame(0.0)
        try:
            self.root.update()
        except Exception:
            return
        if duration <= 0:
            on_frame(1.0)
            try:
                self.root.update()
            except Exception:
                pass
            return

        start_t = time.perf_counter()
        fast_returns = self._wait_vsync(0)
        while self._alive and self._animating:
            now = time.perf_counter()
            progress = min(1.0, max(0.0, (now - start_t) / duration))
            on_frame(progress)
            try:
                self.root.update()
            except Exception:
                break
            if progress >= 1.0:
                break
            fast_returns = self._wait_vsync(fast_returns)

    def expand_from_nochi(self, mon_dict=None, engaged=False):
        """VSync-locked quartic ease-out morph from Nochi bar down to full panel."""
        if self._animating or self._is_open:
            return
        if not engaged and is_screen_capture_or_drag_active():
            return
        if mon_dict is None:
            mons = get_all_monitors_full()
            mon_dict = mons[0] if mons else None
        if mon_dict is None:
            return

        self._active_mon = mon_dict
        mon = mon_dict["monitor"]   # (ml, mt, mr, mb)
        wk  = mon_dict["work"]      # (wl, wt, wr, wb)
        ml, mt, mr, mb = mon
        wl, wt, wr, wb = wk

        if engaged:
            try:
                self.agent_mon.ack_agy_done()
                self.agent_mon.strip_acked_agy_done(self.agents_data, force=True)
            except Exception:
                pass

        # Starting rect from resting Nochi bar
        nx, ny, nw, nh = self.nochi_mgr.get_nochi_rect(mon_dict)

        # Pre-render ONCE at exact target dimensions before showing
        win11 = is_win11()
        target_w = max(480, min(self.panel_w, mr - ml - 40))
        target_x = ml + (mr - ml - target_w) // 2
        top_inset = _DWM_TOP_HIDE if (win11 and not has_monitor_above(target_x, ny, target_w, _DWM_TOP_HIDE)) else 0
        self._panel_top_inset = top_inset
        self._canvas_w = target_w
        self._scroll_y = 0
        self._render()
        max_h    = max(120, wb - mt - 24)
        vis_h    = max(120, min(max(0, self._content_h - top_inset), max_h))
        target_h = vis_h
        win_y    = ny - top_inset
        win_h    = target_h + top_inset

        self._canvas_h = win_h
        self._ensure_batt_initial()
        now_m_exp = time.monotonic()
        eff_quota_mono = max(self._quota_last_mono, self._oldest_known_acc_mono())
        if (
            (
                (self._quota_last_mono > 0.0 and (now_m_exp - eff_quota_mono) >= 60.0)
                or self._quota_err_streak > 0
            )
            and now_m_exp >= self._quota_err_until
            and not self._quota_busy
            and not self._quota_hot_busy
        ):
            self._refresh_quota_async()

        self._animating = True
        self._is_open   = False
        self._engaged   = engaged
        self._cursor_leave_ts = 0.0
        self._opened_at = time.monotonic()

        # Paint full backing surface once while invisible (alpha=0, unclipped)
        # so SetWindowRgn expansion never triggers per-frame Canvas repaints.
        self.canvas.config(width=target_w, height=win_h)
        self._panel.geometry(f"{target_w}x{win_h}+{target_x}+{win_y}")
        self._panel.attributes("-alpha", 0.0)
        self._panel.deiconify()
        self._panel.attributes("-topmost", True)
        self._panel.update_idletasks()

        self._panel_hwnd = get_top_hwnd(self._panel)
        hwnd = self._panel_hwnd
        apply_toolwindow_style(hwnd)
        if win11:
            apply_win11_dwm(hwnd, rounded=False, corner_pref=1)
        u32.SetLayeredWindowAttributes(hwnd, 0, 0, 0x02)
        u32.SetWindowRgn(hwnd, 0, False)
        u32.SetWindowPos(
            hwnd, HWND_TOPMOST,
            target_x, win_y, target_w, win_h,
            SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
        self.root.update()

        # Hide resting Nochi bar at first clipped visible frame
        self.nochi_mgr.hide()

        style = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
        eval_expand = style["eval_expand"]
        a_end   = self.opacity
        a_start = min(a_end, style["expand_a_start"])
        r_start = 15
        r_end   = _DWM_PANEL_R

        def _on_expand_frame(progress):
            ew, eh, ea, er = eval_expand(progress)
            cur_w = max(nw, min(target_w, int(round(nw + (target_w - nw) * ew))))
            cur_vis_h = max(nh, min(target_h, int(round(nh + (target_h - nh) * eh))))
            cur_h = cur_vis_h + top_inset
            cur_a = int(max(12, min(255, (a_start + (a_end - a_start) * ea) * 255)))
            cur_r = max(_DWM_PANEL_R, min(24, int(round(r_start + (r_end - r_start) * er))))
            left_clip = max(0, (target_w - cur_w) // 2)
            apply_top_flush_region(
                hwnd, cur_w, cur_h, bottom_radius=cur_r,
                set_dwm=False, redraw=False, left_x=left_clip,
            )
            u32.SetLayeredWindowAttributes(hwnd, 0, cur_a, 0x02)

        self._run_morph_loop(duration=style["expand_dur"], on_frame=_on_expand_frame)

        self._anim_job  = None
        self._animating = False
        if not self._alive:
            return
        self._is_open   = True
        self._opened_at = time.monotonic()
        self._canvas_w  = target_w
        self._canvas_h  = win_h
        try:
            self._panel.attributes("-alpha", self.opacity)
        except Exception:
            pass
        if hwnd:
            if win11:
                u32.SetWindowRgn(hwnd, 0, True)
                apply_win11_dwm(
                    hwnd,
                    border_hex=self.pal["border"],
                    rounded=True,
                    corner_pref=2,
                )
            else:
                apply_top_flush_region(
                    hwnd, target_w, win_h, bottom_radius=12,
                    set_dwm=False, redraw=True,
                )
        self.canvas.config(scrollregion=(0, 0, target_w, max(self._content_h, win_h)))
        if self._dirty_while_anim:
            do_fit = self._fit_while_anim
            self._dirty_while_anim = False
            self._fit_while_anim = False
            self._render()
            if do_fit:
                self._fit_panel_size()
        log_line(f"expand_from_nochi done x={target_x} y={win_y} w={target_w} h={win_h} inset={top_inset}")

    def _fit_panel_size(self):
        """Re-center and resize expanded Dynamic Island after CFG/width/section changes."""
        if not self._is_open or self._animating or not self._active_mon:
            return
        win11 = is_win11()
        ml, mt, mr, mb = self._active_mon["monitor"]
        _, _, _, wb = self._active_mon["work"]
        tw = max(480, min(self.panel_w, mr - ml - 40))
        tx = ml + (mr - ml - tw) // 2
        top_inset = _DWM_TOP_HIDE if (win11 and not has_monitor_above(tx, mt, tw, _DWM_TOP_HIDE)) else 0
        inset_changed = (top_inset != self._panel_top_inset)
        self._panel_top_inset = top_inset
        if tw != self._canvas_w or inset_changed:
            self._canvas_w = tw
            self._render()
        max_h = max(120, wb - mt - 24)
        vis_h = max(120, min(max(0, self._content_h - top_inset), max_h))
        th = vis_h + top_inset
        win_y = mt - top_inset
        if th != self._canvas_h or tw != self._canvas_w:
            self._canvas_w = tw
            self._canvas_h = th
        self.canvas.config(width=tw, height=th)
        self._panel.geometry(f"{tw}x{th}+{tx}+{win_y}")
        if self._panel_hwnd:
            u32.SetWindowPos(
                self._panel_hwnd, HWND_TOPMOST,
                tx, win_y, tw, th,
                SWP_NOACTIVATE | SWP_SHOWWINDOW,
            )
            if win11:
                u32.SetWindowRgn(self._panel_hwnd, 0, True)
                apply_win11_dwm(
                    self._panel_hwnd,
                    border_hex=self.pal["border"],
                    rounded=True,
                    corner_pref=2,
                )
            else:
                apply_top_flush_region(
                    self._panel_hwnd, tw, th, bottom_radius=12,
                    set_dwm=False, redraw=True,
                )
        self._scroll_y = max(0, min(self._scroll_y, max(0, self._content_h - th)))
        self._render()

    # -----------------------------------------------------------------------
    # 5. MORPH ANIMATION -- collapse
    # -----------------------------------------------------------------------
    def collapse_to_nochi(self):
        """VSync-locked morph back upward / inward to Nochi, then shows resting Nochi bar."""
        if not self._is_open and not self._animating:
            return
        if self._animating:
            return
        if self._anim_job:
            self.root.after_cancel(self._anim_job)
            self._anim_job = None

        mon_dict = self._active_mon
        if mon_dict is None:
            mons = get_all_monitors_full()
            mon_dict = mons[0] if mons else None

        self._dirty_while_anim = False
        self._fit_while_anim = False
        self.nochi_mgr.update_data(
            self.sys_data, self.agents_data,
            self.devices_data, self._pulse_phase,
        )
        nx, ny, nw, nh = self.nochi_mgr.get_nochi_rect(mon_dict)

        top_inset = self._panel_top_inset
        tw = max(480, self._canvas_w)
        th = max(120 + top_inset, self._canvas_h)
        end_h = nh + top_inset
        hwnd = self._panel_hwnd

        self._animating = True
        self._is_open   = False
        self._engaged   = False
        self._cursor_leave_ts = 0.0

        if hwnd and is_win11():
            apply_win11_dwm(hwnd, rounded=False, corner_pref=1)

        style = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
        eval_collapse = style["eval_collapse"]
        a_start = self.opacity
        a_end   = min(a_start, style["collapse_a_end"])
        r_start = _DWM_PANEL_R
        r_end   = 15

        def _on_collapse_frame(progress):
            ew, eh, ea, er = eval_collapse(progress)
            w = max(nw, min(tw, int(round(tw + (nw - tw) * ew))))
            h = max(end_h, min(th, int(round(th + (end_h - th) * eh))))
            a = int(max(12, min(255, (a_start + (a_end - a_start) * ea) * 255)))
            r = max(_DWM_PANEL_R, min(24, int(round(r_start + (r_end - r_start) * er))))
            left_clip = max(0, (tw - w) // 2)
            apply_top_flush_region(
                hwnd, w, h, bottom_radius=r,
                set_dwm=False, redraw=False, left_x=left_clip,
            )
            u32.SetLayeredWindowAttributes(hwnd, 0, a, 0x02)

        self._run_morph_loop(duration=style["collapse_dur"], on_frame=_on_collapse_frame)

        self._anim_job  = None
        self._animating = False
        self._engaged   = False
        self._cursor_leave_ts = 0.0
        self.nochi_mgr.show()
        if self._dirty_while_anim:
            self._dirty_while_anim = False
            self._fit_while_anim = False
            self.nochi_mgr.update_data(
                self.sys_data, self.agents_data,
                self.devices_data, self._pulse_phase,
            )
        try:
            if hwnd:
                u32.SetWindowRgn(hwnd, 0, False)
            self._panel.withdraw()
        except Exception:
            pass
        log_line("collapse_to_nochi done")

    # -----------------------------------------------------------------------
    # Toggle
    # -----------------------------------------------------------------------
    def toggle(self):
        if self._animating:
            return
        if self._is_open:
            self.collapse_to_nochi()
        else:
            mon = get_cursor_monitor_full()
            if mon is None:
                mons = get_all_monitors_full()
                mon = mons[0] if mons else None
            self.expand_from_nochi(mon)

    # -----------------------------------------------------------------------
    # 7. DUAL GLOBAL HOTKEYS
    # -----------------------------------------------------------------------
    def _start_hotkey_thread(self):
        def _loop():
            MOD_ALT      = 0x0001
            MOD_SHIFT    = 0x0004
            MOD_NOREPEAT = 0x4000

            class _MSG(ctypes.Structure):
                _fields_ = [
                    ("hwnd",    wintypes.HWND),
                    ("message", wintypes.UINT),
                    ("wParam",  wintypes.WPARAM),
                    ("lParam",  wintypes.LPARAM),
                    ("time",    wintypes.DWORD),
                    ("pt",      wintypes.POINT),
                ]

            hu32 = ctypes.WinDLL("user32", use_last_error=True)
            hu32.PeekMessageW.argtypes = [
                ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT
            ]
            hu32.PeekMessageW.restype = wintypes.BOOL

            msg = _MSG()
            # Force-create thread message queue before publishing _hotkey_tid
            hu32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
            self._hotkey_tid = k32.GetCurrentThreadId()
            if self._stop_hotkey or not self._alive:
                self._hotkey_tid = None
                return

            # Alt+Shift+N (id 1)
            ok1 = u32.RegisterHotKey(None, 1, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, 0x4E)
            # Alt+` (id 2)
            ok2 = u32.RegisterHotKey(None, 2, MOD_ALT | MOD_NOREPEAT, 0xC0)
            log_line(f"Hotkeys: Alt+Shift+N={ok1} Alt+`={ok2}")

            try:
                while not self._stop_hotkey and self._alive:
                    r = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if r <= 0:
                        break
                    if msg.message == 0x0312 and msg.wParam in (1, 2):
                        self._cmd_queue.put("toggle")
            finally:
                if ok1:
                    u32.UnregisterHotKey(None, 1)
                if ok2:
                    u32.UnregisterHotKey(None, 2)
                self._hotkey_tid = None

        t = threading.Thread(target=_loop, daemon=True, name="AGYHotkeyLoop")
        self._hotkey_thread = t
        t.start()

    def _start_device_watch_thread(self):
        """Win32 message-only window watching WM_DEVICECHANGE (hotplug) & WM_POWERBROADCAST (wake)."""
        def _schedule_rescan(delay_s, reason):
            if not self._alive or self._stop_devwatch:
                return
            with self._devwatch_timer_lock:
                if self._devwatch_timer is not None:
                    try:
                        self._devwatch_timer.cancel()
                    except Exception:
                        pass
                def _fire(r=reason):
                    if self._alive and not self._stop_devwatch:
                        self._trigger_batt_poll(force=True, reason=r)
                t = threading.Timer(delay_s, _fire)
                t.daemon = True
                self._devwatch_timer = t
                t.start()

        def _loop():
            global _DEVWATCH_CLS_SEQ
            hwnd = None
            hdevnotify = None
            with _DEVWATCH_CLS_LOCK:
                _DEVWATCH_CLS_SEQ += 1
                dw_seq = _DEVWATCH_CLS_SEQ
            cls_name = f"NochiDevWatch_{os.getpid()}_{dw_seq}"
            hinst = None
            reg_ok = False
            du32 = None
            try:
                if not self._alive or self._stop_devwatch:
                    return
                du32 = ctypes.WinDLL("user32", use_last_error=True)
                dk32 = ctypes.WinDLL("kernel32", use_last_error=True)

                LRESULT = ctypes.c_ssize_t
                WNDPROC = ctypes.WINFUNCTYPE(
                    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
                )

                class _WNDCLASSEXW(ctypes.Structure):
                    _fields_ = [
                        ("cbSize",        wintypes.UINT),
                        ("style",         wintypes.UINT),
                        ("lpfnWndProc",   WNDPROC),
                        ("cbClsExtra",    ctypes.c_int),
                        ("cbWndExtra",    ctypes.c_int),
                        ("hInstance",     wintypes.HINSTANCE),
                        ("hIcon",         wintypes.HICON),
                        ("hCursor",       wintypes.HANDLE),
                        ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName",  wintypes.LPCWSTR),
                        ("lpszClassName", wintypes.LPCWSTR),
                        ("hIconSm",       wintypes.HICON),
                    ]

                class _GUID(ctypes.Structure):
                    _fields_ = [
                        ("Data1", wintypes.DWORD),
                        ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8),
                    ]

                class _DEV_BROADCAST_DEVICEINTERFACE_W(ctypes.Structure):
                    _fields_ = [
                        ("dbcc_size",       wintypes.DWORD),
                        ("dbcc_devicetype", wintypes.DWORD),
                        ("dbcc_reserved",   wintypes.DWORD),
                        ("dbcc_classguid",  _GUID),
                        ("dbcc_name",       wintypes.WCHAR * 1),
                    ]

                class _MSG(ctypes.Structure):
                    _fields_ = [
                        ("hwnd",    wintypes.HWND),
                        ("message", wintypes.UINT),
                        ("wParam",  wintypes.WPARAM),
                        ("lParam",  wintypes.LPARAM),
                        ("time",    wintypes.DWORD),
                        ("pt",      wintypes.POINT),
                    ]

                dk32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
                dk32.GetModuleHandleW.restype  = wintypes.HMODULE
                dk32.GetCurrentThreadId.argtypes = []
                dk32.GetCurrentThreadId.restype  = wintypes.DWORD

                du32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
                du32.RegisterClassExW.restype  = wintypes.ATOM
                du32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
                du32.UnregisterClassW.restype  = wintypes.BOOL
                du32.CreateWindowExW.argtypes  = [
                    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
                ]
                du32.CreateWindowExW.restype   = wintypes.HWND
                du32.DestroyWindow.argtypes    = [wintypes.HWND]
                du32.DestroyWindow.restype     = wintypes.BOOL
                du32.DefWindowProcW.argtypes   = [
                    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                ]
                du32.DefWindowProcW.restype    = LRESULT
                du32.RegisterDeviceNotificationW.argtypes = [
                    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                ]
                du32.RegisterDeviceNotificationW.restype  = wintypes.HANDLE
                du32.UnregisterDeviceNotification.argtypes = [wintypes.HANDLE]
                du32.UnregisterDeviceNotification.restype  = wintypes.BOOL
                du32.GetMessageW.argtypes      = [
                    ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT,
                ]
                du32.GetMessageW.restype       = ctypes.c_int
                du32.TranslateMessage.argtypes = [ctypes.c_void_p]
                du32.TranslateMessage.restype  = wintypes.BOOL
                du32.DispatchMessageW.argtypes = [ctypes.c_void_p]
                du32.DispatchMessageW.restype  = LRESULT
                du32.PostQuitMessage.argtypes  = [ctypes.c_int]
                du32.PostQuitMessage.restype   = None

                WM_CLOSE          = 0x0010
                WM_DEVICECHANGE   = 0x0219
                WM_POWERBROADCAST = 0x0218
                DBT_DEVTYP_DEVICEINTERFACE = 5
                DEVICE_NOTIFY_ALL_INTERFACE_CLASSES = 0x04
                HWND_MESSAGE = wintypes.HWND(-3)

                def _wndproc(h, msg, wp, lp):
                    try:
                        if msg == WM_CLOSE:
                            du32.PostQuitMessage(0)
                            return 0
                        if msg == WM_DEVICECHANGE and wp in (0x8000, 0x8004, 0x0007):
                            _schedule_rescan(1.2, "hotplug")
                        elif msg == WM_POWERBROADCAST and wp in (0x0007, 0x0012):
                            _schedule_rescan(1.8, "wake")
                    except Exception:
                        pass
                    return du32.DefWindowProcW(h, msg, wp, lp)

                wndproc_cb = WNDPROC(_wndproc)
                self._devwatch_wndproc = wndproc_cb

                hinst = dk32.GetModuleHandleW(None)
                wc = _WNDCLASSEXW()
                wc.cbSize        = ctypes.sizeof(_WNDCLASSEXW)
                wc.lpfnWndProc   = wndproc_cb
                wc.hInstance     = hinst
                wc.lpszClassName = cls_name

                atom = du32.RegisterClassExW(ctypes.byref(wc))
                if not atom:
                    log_line(f"devwatch RegisterClassExW err={ctypes.get_last_error()}")
                    return
                reg_ok = True

                hwnd = du32.CreateWindowExW(
                    0, cls_name, cls_name, 0,
                    0, 0, 0, 0,
                    HWND_MESSAGE, None, hinst, None,
                )
                if not hwnd:
                    log_line(f"devwatch CreateWindowExW err={ctypes.get_last_error()}")
                    return

                dbi = _DEV_BROADCAST_DEVICEINTERFACE_W()
                dbi.dbcc_size       = ctypes.sizeof(_DEV_BROADCAST_DEVICEINTERFACE_W)
                dbi.dbcc_devicetype = DBT_DEVTYP_DEVICEINTERFACE
                hdevnotify = du32.RegisterDeviceNotificationW(
                    hwnd, ctypes.byref(dbi), DEVICE_NOTIFY_ALL_INTERFACE_CLASSES
                )
                if not hdevnotify:
                    log_line(f"devwatch RegisterDeviceNotificationW err={ctypes.get_last_error()}")

                # Publish tid/hwnd ONLY after CreateWindowExW created the message queue
                self._devwatch_hwnd = hwnd
                self._devwatch_tid = dk32.GetCurrentThreadId()
                if not self._alive or self._stop_devwatch:
                    return

                msg = _MSG()
                while self._alive and not self._stop_devwatch:
                    r = du32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if r <= 0:
                        break
                    du32.TranslateMessage(ctypes.byref(msg))
                    du32.DispatchMessageW(ctypes.byref(msg))
            except Exception as ex:
                log_line(f"devwatch err: {ex}")
            finally:
                self._devwatch_tid = None
                self._devwatch_hwnd = None
                try:
                    if hdevnotify and du32 is not None:
                        du32.UnregisterDeviceNotification(hdevnotify)
                except Exception:
                    pass
                try:
                    if hwnd and du32 is not None:
                        du32.DestroyWindow(hwnd)
                except Exception:
                    pass
                try:
                    if reg_ok and du32 is not None:
                        du32.UnregisterClassW(cls_name, hinst)
                except Exception:
                    pass
                self._devwatch_wndproc = None

        t = threading.Thread(target=_loop, daemon=True, name="AGYDeviceWatch")
        self._devwatch_thread = t
        t.start()

    # -----------------------------------------------------------------------
    # 8. POLLING LOOPS
    # -----------------------------------------------------------------------
    def _poll_command_queue(self):
        """50ms UI command loop including outside-click auto-dismiss."""
        if not self._alive:
            return
        # Drain command queue
        try:
            while True:
                cmd = self._cmd_queue.get_nowait()
                if cmd == "toggle":
                    self.toggle()
                elif cmd == "gen_pass":
                    self._gen_pass_and_copy()
                elif cmd == "sync_quota":
                    self._refresh_quota_async(manual=True)
                elif cmd == "rescan_devs":
                    self._trigger_batt_poll(force=True, reason="tray")
                elif cmd == "autostart":
                    self._toggle_autostart(None)
                elif cmd == "quit":
                    self._quit()
                    return
        except queue.Empty:
            pass

        # Drain background agents/battery/quota queues cleanly on UI thread
        ag_latest = None
        try:
            while True:
                ag_latest = self._agents_queue.get_nowait()
        except queue.Empty:
            pass
        if ag_latest is not None:
            self._agents_busy = False
            try:
                self.agent_mon.strip_acked_agy_done(ag_latest)
            except Exception:
                pass
            self.agents_data = ag_latest
            self._handle_t3_quota_signals(ag_latest)
            if self._is_open and not self._animating:
                self._render()
                self._fit_panel_size()
            elif self._animating:
                self._dirty_while_anim = True
                self._fit_while_anim = True
            elif not self._is_open:
                self.nochi_mgr.update_data(
                    self.sys_data, self.agents_data,
                    self.devices_data, self._pulse_phase,
                )

        batt_events = []
        try:
            while True:
                batt_events.append(self._batt_queue.get_nowait())
        except queue.Empty:
            pass
        if batt_events:
            prev_conn = any(d.get("connected") for d in self.devices_data)
            got_data = False
            busy_changed = False
            for item in batt_events:
                if isinstance(item, tuple) and len(item) == 2:
                    kind, payload = item
                    if kind == "busy":
                        flag = bool(payload)
                        if self._batt_ui_busy != flag:
                            self._batt_ui_busy = flag
                            busy_changed = True
                    elif kind == "data":
                        self._batt_ui_busy = False
                        self.devices_data = payload if isinstance(payload, list) else []
                        got_data = True
                elif isinstance(item, list):
                    self._batt_ui_busy = False
                    self.devices_data = item
                    got_data = True
            if got_data:
                new_conn = any(d.get("connected") for d in self.devices_data)
                if self._is_open and not self._animating:
                    self._render()
                    if prev_conn != new_conn:
                        self._fit_panel_size()
                elif self._animating:
                    self._dirty_while_anim = True
                    if prev_conn != new_conn:
                        self._fit_while_anim = True
                elif not self._is_open:
                    self.nochi_mgr.update_data(
                        self.sys_data, self.agents_data,
                        self.devices_data, self._pulse_phase,
                    )
            elif busy_changed:
                if self._is_open and not self._animating:
                    self._render()
                elif self._animating:
                    self._dirty_while_anim = True

        q_events = []
        try:
            while True:
                q_events.append(self._quota_queue.get_nowait())
        except queue.Empty:
            pass
        if q_events:
            q_changed = False
            for revision, kind, accs_ev, res_ev in q_events:
                if revision != self._quota_discovery_revision:
                    self._quota_busy = self._quota_hot_busy = False
                    self._quota_inflight_emails.clear()
                    continue
                if kind == "full":
                    now_m = time.monotonic()
                    self._quota_busy = False
                    self._quota_loaded_once = True
                    self._known_accounts = accs_ev or []
                    self._known_account_sigs = {self._acc_sig(a) for a in self._known_accounts}
                    self.quota_results = res_ev or []
                    self._quota_last_mono = now_m
                    for a in self.quota_results:
                        em = str(a.get("email") or "").lower()
                        if em:
                            self._quota_acc_last_mono[em] = now_m
                    for a in self._known_accounts:
                        em = str(a.get("email") or "").lower()
                        if em:
                            self._quota_acc_last_mono[em] = now_m
                    for em in self._quota_inflight_emails:
                        self._quota_acc_last_mono[em] = now_m
                    self._quota_inflight_emails.clear()
                    if self.quota_results and all("error" in r for r in self.quota_results):
                        self._record_quota_error_backoff(now_m)
                    else:
                        self._quota_err_streak = 0
                        self._quota_err_until = 0.0
                    self._quota_time_str = time.strftime("%H:%M:%S")
                    q_changed = True
                elif kind == "hot":
                    now_m = time.monotonic()
                    self._quota_hot_busy = False
                    self._quota_loaded_once = True
                    res_list = res_ev or []
                    self._merge_hot_quota_results(accs_ev or [], res_list)
                    for a in res_list:
                        em = str(a.get("email") or "").lower()
                        if em:
                            self._quota_acc_last_mono[em] = now_m
                    for em in self._quota_inflight_emails:
                        self._quota_acc_last_mono[em] = now_m
                    self._quota_inflight_emails.clear()
                    if self.quota_results and all("error" in r for r in self.quota_results):
                        self._record_quota_error_backoff(now_m)
                    else:
                        self._quota_err_streak = 0
                        self._quota_err_until = 0.0
                    self._quota_time_str = time.strftime("%H:%M:%S")
                    q_changed = True
                elif kind == "err":
                    now_m = time.monotonic()
                    self._quota_busy = False
                    self._quota_hot_busy = False
                    for em in self._quota_inflight_emails:
                        self._quota_acc_last_mono[em] = now_m
                    self._quota_inflight_emails.clear()
                    self._record_quota_error_backoff(now_m)
            if (
                (self._quota_pending_emails or self._quota_pending_all)
                and not self._quota_busy
                and not self._quota_hot_busy
            ):
                self._schedule_pending_quota_flush(delay_ms=1000, preserve_later=True)
            if q_changed and self._is_open and not self._animating:
                self._render()
                self._fit_panel_size()
            elif q_changed and self._animating:
                self._dirty_while_anim = True
                self._fit_while_anim = True

        # Also check toggle event (second-instance signal)
        if self._toggle_evt:
            if k32.WaitForSingleObject(self._toggle_evt, 0) == 0:
                self.toggle()

        # Hover peek vs click focus / engaged auto-dismiss
        if (
            self._is_open
            and not self.pinned
            and not self._animating
            and not self._dragging_slider
            and (time.monotonic() - self._opened_at) > 0.35
        ):
            cx, cy = get_cursor_pos()
            rc = get_hwnd_rect(self._panel_hwnd)
            inside_panel = False
            if rc:
                xl, yt, xr, yb = rc
                vis_yt = yt + self._panel_top_inset
                inside_panel = (xl - 6 <= cx <= xr + 6 and vis_yt <= cy <= yb + 6)
            inside_nochi = False
            if self._active_mon:
                nx, ny, nw, nh = self.nochi_mgr.get_nochi_rect(self._active_mon)
                inside_nochi = (nx - 6 <= cx <= nx + nw + 6 and ny <= cy <= ny + nh + 6)
            inside = inside_panel or inside_nochi

            if not self._engaged:
                # Mode 1: Hover Peek (auto-collapse after 250ms continuous outside)
                if not inside:
                    now_m = time.monotonic()
                    if self._cursor_leave_ts == 0.0:
                        self._cursor_leave_ts = now_m
                    elif (now_m - self._cursor_leave_ts) >= 0.25:
                        self._cursor_leave_ts = 0.0
                        self.collapse_to_nochi()
                else:
                    self._cursor_leave_ts = 0.0
            else:
                # Mode 2: Click Focus / Engaged
                if _get_async_key(_GAS_LMB):
                    if not inside:
                        self._engaged = False
                        self.collapse_to_nochi()
                else:
                    try:
                        fg_hwnd = u32.GetForegroundWindow()
                        if fg_hwnd and fg_hwnd != self._panel_hwnd:
                            self._engaged = False
                            self.collapse_to_nochi()
                    except Exception:
                        pass

        self.root.after(50, self._poll_command_queue)

    def _poll_sys_tick(self):
        if not self._alive:
            return
        try:
            cpu = self.sys_mon.get_cpu()
            rp, ru, rt = self.sys_mon.get_ram()
            dp, du, dt = self.sys_mon.get_disk("C:\\")
            dn, up = self.sys_mon.get_net_speed() if self._is_open else (self.sys_data["dn"], self.sys_data["up"])
            self.sys_data = {
                "cpu": cpu, "ram_pct": rp, "ram_u": ru, "ram_t": rt,
                "dsk_pct": dp, "dsk_u": du, "dsk_t": dt,
                "dn": dn, "up": up,
            }
            if not self._is_open and not self._animating:
                self.nochi_mgr.update_data(
                    self.sys_data, self.agents_data,
                    self.devices_data, self._pulse_phase,
                )
            elif self._is_open and not self._animating:
                self._render()
        except Exception as ex:
            log_line(f"poll_sys err: {ex}")
        interval = 1000 if self._is_open else 2000
        self.root.after(interval, self._poll_sys_tick)

    def _poll_agents_tick(self):
        if not self._alive:
            return
        if not self._agents_busy:
            self._agents_busy = True
            def _worker():
                try:
                    snap = self.agent_mon.poll()
                    self._agents_queue.put(snap)
                except Exception as ex:
                    log_line(f"poll_agents err: {ex}")
                    self._agents_busy = False
            threading.Thread(target=_worker, daemon=True).start()
        interval = 2000 if self._is_open else 3000
        self.root.after(interval, self._poll_agents_tick)

    def _effective_batt_interval(self):
        if self.batt_poll_sec > 0:
            return float(self.batt_poll_sec)
        if self._is_open or (
            self._batt_last_expand_mono > 0.0
            and (time.monotonic() - self._batt_last_expand_mono) < 60.0
        ):
            return 60.0
        return 300.0

    def _trigger_batt_poll(self, force=False, immediate=False, reason="manual"):
        with self._batt_lock:
            if force:
                self._batt_force_req = True
                self._batt_next_due_mono = 0.0
            elif immediate:
                self._batt_immed_req = True
                self._batt_next_due_mono = 0.0
            else:
                if self._batt_last_mono > 0.0:
                    self._batt_next_due_mono = self._batt_last_mono + self._effective_batt_interval()
        self._batt_wake_evt.set()

    def _battery_bg_thread(self):
        """Unified thread-safe battery polling worker with wake event & sleep/resume fallback."""
        self._batt_wake_evt.wait(timeout=1.0)
        prev_wall = time.time()
        prev_mono = time.monotonic()
        while self._alive:
            now_m = time.monotonic()
            now_w = time.time()
            clock_jump = abs((now_w - prev_wall) - (now_m - prev_mono))
            prev_wall = now_w
            prev_mono = now_m

            do_force = False
            do_poll = False
            eff_int = 300.0
            wait_s = 1.0

            with self._batt_lock:
                eff_int = self._effective_batt_interval()
                if clock_jump > 10.0:
                    self._batt_force_req = True
                    self._batt_next_due_mono = 0.0
                if self._batt_force_req:
                    do_force = True
                    do_poll = True
                    self._batt_force_req = False
                    self._batt_immed_req = False
                    self._batt_busy = True
                elif self._batt_immed_req:
                    do_poll = True
                    self._batt_immed_req = False
                    self._batt_busy = True
                elif self._batt_last_mono == 0.0 or now_m >= self._batt_next_due_mono:
                    do_poll = True
                    self._batt_busy = True
                else:
                    wait_s = min(60.0, max(0.05, self._batt_next_due_mono - now_m))

            if not do_poll:
                self._batt_wake_evt.clear()
                with self._batt_lock:
                    if not self._alive:
                        return
                    now_m2 = time.monotonic()
                    if (
                        self._batt_force_req
                        or self._batt_immed_req
                        or self._batt_last_mono == 0.0
                        or now_m2 >= self._batt_next_due_mono
                    ):
                        continue
                    wait_s = min(60.0, max(0.05, self._batt_next_due_mono - now_m2))
                self._batt_wake_evt.wait(timeout=wait_s)
                continue

            self._batt_wake_evt.clear()
            self._batt_queue.put(("busy", True))
            result = None
            try:
                with self._batt_poll_lock:
                    try:
                        result = self.batt_mon.poll(force=do_force, poll_interval=eff_int)
                    except TypeError:
                        result = self.batt_mon.poll()
            except Exception as ex:
                log_line(f"batt_bg err: {ex}")
            finally:
                done_m = time.monotonic()
                done_w = time.time()
                with self._batt_lock:
                    self._batt_busy = False
                    self._batt_last_mono = done_m
                    if result is not None:
                        self._batt_last_ts = done_w
                    if self._batt_force_req or self._batt_immed_req:
                        self._batt_next_due_mono = 0.0
                    else:
                        self._batt_next_due_mono = done_m + self._effective_batt_interval()
                if result is not None:
                    self._batt_queue.put(("data", result))
                else:
                    self._batt_queue.put(("busy", False))

    def _ensure_batt_initial(self):
        """Wake the single battery worker if initial poll needed or effective interval elapsed."""
        now_m = time.monotonic()
        self._batt_last_expand_mono = now_m
        should_wake = False
        with self._batt_lock:
            eff = self._effective_batt_interval()
            if self._batt_last_mono == 0.0 or (now_m - self._batt_last_mono) >= eff:
                self._batt_next_due_mono = 0.0
                should_wake = True
            elif self.batt_poll_sec == 0:
                cand = self._batt_last_mono + eff
                if cand < self._batt_next_due_mono:
                    self._batt_next_due_mono = cand
                    should_wake = True
        if should_wake:
            self._batt_wake_evt.set()

    def _pulse_tick(self):
        if not self._alive:
            return
        self._pulse_phase = (self._pulse_phase + 1) % 60
        if not self._is_open and not self._animating:
            self.nochi_mgr.update_data(
                self.sys_data, self.agents_data,
                self.devices_data, self._pulse_phase,
            )
        elif self._is_open and not self._animating:
            ag_cur = self.agents_data or {}
            if ag_cur.get("run", 0) > 0 or ag_cur.get("done", 0) > 0:
                self._render()
        self.root.after(600, self._pulse_tick)

    def _nochi_keep_topmost_tick(self):
        if not self._alive:
            return
        if not self._is_open and not self._animating:
            self.nochi_mgr.keep_topmost()
        elif self._is_open and self.pinned and self._panel_hwnd and not is_screen_capture_or_drag_active():
            try:
                u32.SetWindowPos(
                    self._panel_hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                )
            except Exception:
                pass
        self.root.after(1500, self._nochi_keep_topmost_tick)

    # -----------------------------------------------------------------------
    # Quota
    # -----------------------------------------------------------------------
    @staticmethod
    def _quota_account_key(account):
        provider = str(account.get("provider") or "antigravity").lower()
        email = str(account.get("email") or "").lower()
        instance_id = account.get("instance_id")
        if instance_id is not None:
            source = (
                account.get("source_account") or email
                or (account.get("path"), account.get("credential_sig"))
            )
            return provider, instance_id, source
        return provider, email or account.get("label")

    @staticmethod
    def _acc_sig(acc):
        return (
            NochiApp._quota_account_key(acc),
            acc.get("path"),
            acc.get("credential_sig"),
            acc.get("label"),
            acc.get("slot_num"),
            acc.get("short_label"),
        )

    def _merge_hot_quota_results(self, accs, new_results):
        by_account = {self._quota_account_key(result): result for result in self.quota_results}
        by_account.update((self._quota_account_key(result), result) for result in new_results)
        merged = []
        for acc in accs:
            key = self._quota_account_key(acc)
            entry = dict(by_account.get(key, {"email": acc.get("email", ""), "error": "Pending"}))
            for field in ("provider", "instance_id", "label", "slot_num", "short_label"):
                if field in acc:
                    entry[field] = acc[field]
            if acc.get("instance_id") is not None:
                entry["source_account"] = key[2]
            merged.append(entry)
        self.quota_results = merged
        self._known_accounts = accs
        self._known_account_sigs = {self._acc_sig(a) for a in accs}

    def _resolve_t3_emails_safe(self, instance_ids):
        fn = (
            resolve_t3_instance_emails
            if resolve_t3_instance_emails is not _INIT_RESOLVE_T3
            else getattr(nochi_monitors, "resolve_t3_instance_emails", _noop_resolve_t3)
        )
        if not callable(fn):
            return set()
        try:
            res = fn(instance_ids)
            return {str(e).lower() for e in (res or ()) if e}
        except Exception as ex:
            log_line(f"resolve_t3_instance_emails err: {type(ex).__name__}")
            return set()

    def _record_quota_error_backoff(self, now_m=None):
        if now_m is None:
            now_m = time.monotonic()
        self._quota_err_streak += 1
        backoff_s = min(120.0, 10.0 * (2 ** min(self._quota_err_streak - 1, 4)))
        self._quota_err_until = now_m + backoff_s

    def _oldest_known_acc_mono(self):
        if not self._known_accounts:
            return 0.0
        return min(
            (
                self._quota_acc_last_mono.get(str(a.get("email") or "").lower(), 0.0)
                for a in self._known_accounts
            ),
            default=0.0,
        )

    def _schedule_pending_quota_flush(self, delay_ms=3000, preserve_later=False):
        if not self._alive:
            return
        now_m = time.monotonic()
        eff_ms = int(max(100, delay_ms))
        if self._quota_err_until > now_m:
            backoff_ms = int(math.ceil((self._quota_err_until - now_m) * 1000.0)) + 100
            if backoff_ms > eff_ms:
                eff_ms = backoff_ms
        desired_due = now_m + (eff_ms / 1000.0)
        if (
            preserve_later
            and self._quota_subset_job is not None
            and self._quota_flush_due_mono > desired_due
        ):
            return
        if self._quota_subset_job is not None:
            try:
                self.root.after_cancel(self._quota_subset_job)
            except Exception:
                pass
            self._quota_subset_job = None
        try:
            self._quota_flush_due_mono = desired_due
            self._quota_subset_job = self.root.after(
                eff_ms, self._flush_pending_quota_refresh
            )
        except Exception:
            self._quota_subset_job = None
            self._quota_flush_due_mono = 0.0

    def _flush_pending_quota_refresh(self):
        self._quota_subset_job = None
        self._quota_flush_due_mono = 0.0
        if not self._alive:
            return
        if self._quota_busy or self._quota_hot_busy:
            return
        now_m = time.monotonic()
        if now_m < self._quota_err_until:
            if self._quota_pending_all or self._quota_pending_emails:
                self._schedule_pending_quota_flush(delay_ms=1000)
            return
        if self._quota_pending_all:
            self._quota_pending_all = False
            self._quota_pending_emails.clear()
            self._refresh_quota_async()
        elif self._quota_pending_emails:
            emails = set(self._quota_pending_emails)
            self._quota_pending_emails.clear()
            self._refresh_quota_subset_async(emails)

    def _refresh_quota_subset_async(self, target_emails):
        norm_emails = {str(e).lower() for e in (target_emails or ()) if e}
        if not norm_emails:
            return
        if self._quota_busy or self._quota_hot_busy:
            self._quota_pending_emails.update(norm_emails)
            return
        if time.monotonic() < self._quota_err_until:
            self._quota_pending_emails.update(norm_emails)
            self._schedule_pending_quota_flush(delay_ms=1000, preserve_later=True)
            return
        self._quota_hot_busy = True
        self._quota_inflight_emails = set(norm_emails)
        self._start_quota_fetch("hot", wanted=norm_emails)

    def _start_quota_fetch(self, kind, accounts=None, targets=None, wanted=None):
        revision = self._quota_discovery_revision

        def _fetch():
            try:
                current = discover_all_accounts() if accounts is None else accounts
                selected = current if targets is None else targets
                if wanted:
                    selected = [a for a in current if str(a.get("email") or "").lower() in wanted]
                    if not selected:
                        selected = current
                results = fetch_all_quotas_concurrent(selected, timeout=4.5)
                self._quota_queue.put((revision, kind, current, results))
            except Exception:
                log_line("Quota refresh failed")
                self._quota_queue.put((revision, "err", None, None))

        threading.Thread(target=_fetch, daemon=True).start()

    def _handle_t3_quota_signals(self, ag_latest):
        """Coalesced quota auto-refresh on T3 worker completions and live drain."""
        if not isinstance(ag_latest, dict):
            return
        cur_active = {str(x) for x in (ag_latest.get("t3_active_instances") or ()) if x}
        raw_wm = ag_latest.get("t3_completed_watermarks")
        cur_wm = dict(raw_wm) if isinstance(raw_wm, dict) else {}

        if self._t3_prev_watermarks is None:
            self._t3_prev_watermarks = dict(cur_wm)
            self._t3_prev_active_instances = set(cur_active)
            return

        finished_insts = self._t3_prev_active_instances - cur_active
        wm_changed = {k for k, v in cur_wm.items() if self._t3_prev_watermarks.get(k) != v}
        triggered_insts = finished_insts | wm_changed

        self._t3_prev_active_instances = set(cur_active)
        self._t3_prev_watermarks = dict(cur_wm)

        if triggered_insts:
            emails = self._resolve_t3_emails_safe(triggered_insts)
            if emails:
                self._quota_pending_emails.update(emails)
            else:
                self._quota_pending_all = True
            self._schedule_pending_quota_flush(delay_ms=3000)

        if cur_active:
            active_emails = self._resolve_t3_emails_safe(cur_active)
            if active_emails:
                now_m = time.monotonic()
                stale_active = {
                    em for em in active_emails
                    if (now_m - self._quota_acc_last_mono.get(em, 0.0)) >= 45.0
                    and em not in self._quota_pending_emails
                }
                if stale_active:
                    self._quota_pending_emails.update(stale_active)
                    if not triggered_insts:
                        self._schedule_pending_quota_flush(delay_ms=1000, preserve_later=True)

    def _poll_quota_periodic_tick(self):
        """5-minute background cadence to keep quota fresh even while idle."""
        if not self._alive:
            return
        try:
            now_m = time.monotonic()
            eff_quota_mono = max(self._quota_last_mono, self._oldest_known_acc_mono())
            if (
                not self._quota_busy
                and not self._quota_hot_busy
                and now_m >= self._quota_err_until
                and (
                    (now_m - eff_quota_mono) >= 240.0
                    or (self._quota_err_streak > 0 and self._quota_last_mono == 0.0)
                )
            ):
                self._refresh_quota_async()
        except Exception as ex:
            log_line(f"poll_quota_periodic err: {type(ex).__name__}")
        self.root.after(300000, self._poll_quota_periodic_tick)

    def _refresh_quota_async(self, manual=False):
        if manual:
            self._quota_err_streak = 0
            self._quota_err_until = 0.0
        elif time.monotonic() < self._quota_err_until:
            return
        if self._quota_busy or self._quota_hot_busy:
            if self._quota_hot_busy and not self._quota_busy:
                self._quota_pending_all = True
            return
        self._quota_pending_all = False
        self._quota_busy = True
        self._quota_inflight_emails = {
            str(a.get("email") or "").lower()
            for a in self._known_accounts
            if a.get("email")
        }
        if self._is_open and not self._animating:
            self._render()
        self._start_quota_fetch("full")

    def _poll_account_slots_tick(self):
        """Update the displayed inventory and refresh credentials changed on disk."""
        if not self._alive:
            return
        try:
            if check_accounts_changed():
                accs = discover_all_accounts()
                new_sigs = {self._acc_sig(a) for a in accs}
                if new_sigs != self._known_account_sigs:
                    self._apply_quota_discovery(accs)
        except Exception:
            log_line("Quota discovery failed")
        self.root.after(3000, self._poll_account_slots_tick)

    def _apply_quota_discovery(self, accs):
        changed = [a for a in accs if self._acc_sig(a) not in self._known_account_sigs]
        existing = {self._quota_badge_key(a) for a in self._known_accounts}
        added = {self._quota_badge_key(a) for a in changed} - existing
        now = time.monotonic()
        if added and self._known_accounts:
            if now >= self._new_slot_badge_until:
                self._new_slot_emails.clear()
            self._new_slot_emails.update(added)
            self._new_slot_badge_text = f"+{len(self._new_slot_emails)} NEW"
            self._new_slot_badge_until = now + 10.0

        self._quota_discovery_revision += 1
        self._merge_hot_quota_results(accs, [])
        if self._is_open and not self._animating:
            self._render()
            self._fit_panel_size()
        elif self._animating:
            self._dirty_while_anim = self._fit_while_anim = True

        if self._quota_busy or self._quota_hot_busy:
            self._quota_pending_all = bool(accs)
        elif changed:
            if now < self._quota_err_until:
                self._quota_pending_all = True
                self._schedule_pending_quota_flush(delay_ms=1000, preserve_later=True)
            else:
                self._quota_hot_busy = True
                self._quota_inflight_emails = {
                    str(a["email"]).lower() for a in changed if a.get("email")
                }
                self._start_quota_fetch("hot", accounts=accs, targets=changed)

    def _quota_badge_key(self, account):
        if account.get("instance_id") is not None:
            return str(account.get("provider") or "antigravity").lower(), account["instance_id"]
        return str(account.get("email") or "").lower() or self._quota_account_key(account)

    # -----------------------------------------------------------------------
    # Pass generator
    # -----------------------------------------------------------------------
    def _gen_pass_initial(self):
        self.current_pass = gen_proton_pass(self.pass_len)

    def _gen_pass_and_copy(self):
        p = gen_proton_pass(self.pass_len)
        if self.current_pass:
            self.pass_history = ([self.current_pass] + self.pass_history)[:3]
        self.current_pass = p
        self._copy_to_clipboard(p, sensitive=True)
        self._copy_status = "COPIED"
        self._copy_until  = time.monotonic() + 2.0
        if self._is_open:
            self._render()

    def _cancel_clip_clear_timer(self):
        job = getattr(self, "_clip_clear_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._clip_clear_job = None

    def _clear_clipboard_if_match(self, expected_digest):
        self._clip_clear_job = None
        if not getattr(self, "_alive", False):
            self._clip_secret_digest = None
            return
        cur_expected = getattr(self, "_clip_secret_digest", None)
        if not cur_expected or not hmac.compare_digest(expected_digest, cur_expected):
            return
        self._clip_secret_digest = None
        hwnd = getattr(self, "_panel_hwnd", None)
        try:
            if _win32_clear_clipboard_if_digest(expected_digest, hwnd=hwnd):
                return
        except Exception:
            pass
        try:
            cur_text = self.root.clipboard_get()
            cur_digest = hashlib.sha256(str(cur_text).encode("utf-8")).digest()
            if hmac.compare_digest(cur_digest, expected_digest):
                self.root.clipboard_clear()
                self.root.update()
        except Exception:
            pass

    def _copy_to_clipboard(self, text, sensitive=False):
        self._cancel_clip_clear_timer()
        self._clip_secret_digest = None
        if sensitive:
            copied = False
            try:
                copied = _win32_copy_sensitive_text(text, hwnd=getattr(self, "_panel_hwnd", None))
            except Exception:
                copied = False
            if not copied:
                try:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(text)
                    self.root.update()
                except Exception:
                    pass
            if text:
                digest = hashlib.sha256(str(text).encode("utf-8")).digest()
                self._clip_secret_digest = digest
                try:
                    self._clip_clear_job = self.root.after(
                        _CLIP_SENSITIVE_CLEAR_MS,
                        lambda d=digest: self._clear_clipboard_if_match(d),
                    )
                except Exception:
                    self._clip_clear_job = None
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # Font helpers (pixel-locked negative sizes so DPI 100/125/150% never scales text)
    # -----------------------------------------------------------------------
    @staticmethod
    def _to_px_size(sz):
        val = float(sz)
        if val < 0:
            return -max(8, int(round(-val)))
        return -max(8, int(round(val * 96.0 / 72.0)))

    def _f_ui(self, size, weight="bold"):
        return (self.fset["ui"], self._to_px_size(size), weight)

    def _f_mono(self, size, weight="bold"):
        return (self.fset["mono"], self._to_px_size(size), weight)

    def _measure_text(self, font_tuple, text):
        key = (font_tuple, text)
        cached = self._text_w_cache.get(key)
        if cached is not None:
            return cached
        try:
            fobj = self._font_obj_cache.get(font_tuple)
            if fobj is None:
                if len(self._font_obj_cache) > 128:
                    self._font_obj_cache.clear()
                fobj = tkfont.Font(root=self.root, font=font_tuple)
                self._font_obj_cache[font_tuple] = fobj
            w = int(fobj.measure(text))
        except Exception:
            w = len(text) * 7
        if len(self._text_w_cache) > 512:
            self._text_w_cache.clear()
        self._text_w_cache[key] = w
        return w

    # -----------------------------------------------------------------------
    # Canvas helpers
    # -----------------------------------------------------------------------
    def _hb(self, x1, y1, x2, y2, action, cursor="hand2", tag=None):
        self._hitboxes.append((x1, y1, x2, y2, action))
        return None

    def _draw_rrect(self, x1, y1, x2, y2, r, bg_hex, fill_hex, outline_hex="", target_c=None, photo_refs=None):
        c = target_c if target_c is not None else self.canvas
        refs = photo_refs if photo_refs is not None else self._photo_refs
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        w = x2 - x1
        h = y2 - y1
        if w <= 0 or h <= 0:
            return
        if w <= 2 or h <= 2:
            c.create_rectangle(x1, y1, x2 + 1, y2 + 1, fill=fill_hex, outline="")
            return
        max_r = min((w - 2) // 2, (h - 2) // 2, 24)
        r = max(1, min(int(r), max_r))
        cs, tl, tr, bl, br = get_rrect_corners(r, bg_hex, fill_hex, outline_hex or "")
        refs.extend((tl, tr, bl, br))
        if outline_hex:
            c.create_rectangle(x1, y1 + cs, x2 + 1, y2 - cs + 1, fill=outline_hex, outline="")
            c.create_rectangle(x1 + cs, y1, x2 - cs + 1, y2 + 1, fill=outline_hex, outline="")
            c.create_rectangle(x1 + 1, y1 + 1, x2, y2, fill=fill_hex, outline="")
        else:
            c.create_rectangle(x1, y1, x2 + 1, y2 + 1, fill=fill_hex, outline="")
        c.create_image(x1, y1, image=tl, anchor="nw")
        c.create_image(x2 - cs + 1, y1, image=tr, anchor="nw")
        c.create_image(x1, y2 - cs + 1, image=bl, anchor="nw")
        c.create_image(x2 - cs + 1, y2 - cs + 1, image=br, anchor="nw")

    def _draw_btn(self, x1, y1, x2, y2, text, action, active=False, font=None, muted=False, r=6, parent_bg=None,
                  bg_override=None, fg_override=None, outline_override=None):
        p = self.pal
        fill = bg_override if bg_override is not None else (p["accent"] if active else p["btn"])
        fg   = fg_override if fg_override is not None else (p["accent_fg"] if active else (p["muted"] if muted else p["text"]))
        outline = outline_override if outline_override is not None else ("" if active else p["border"])
        ix1, iy1, ix2, iy2 = int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))
        bw, bh = max(4, ix2 - ix1 + 1), max(4, iy2 - iy1 + 1)
        ph = get_rrect_photo(bw, bh, r, parent_bg or p["bg"], fill, outline)
        self._photo_refs.append(ph)
        self.canvas.create_image(ix1, iy1, image=ph, anchor="nw")
        btn_font = font or self._f_ui(8)
        avail_w = max(8, ix2 - ix1 - 6)
        if isinstance(btn_font, (tuple, list)) and len(btn_font) >= 2:
            fam = btn_font[0]
            px = self._to_px_size(btn_font[1])
            rest = tuple(btn_font[2:])
            cand_font = (fam, px, *rest)
            while abs(px) > 8 and self._measure_text(cand_font, text) > avail_w:
                px += 1
                cand_font = (fam, px, *rest)
            btn_font = cand_font
        cx = (ix1 + ix2) / 2
        cy = (iy1 + iy2) / 2
        self.canvas.create_text(cx, cy, text=text, fill=fg,
                                font=btn_font, anchor="center")
        self._hb(ix1, iy1, ix2, iy2, action)

    def _draw_seg_row(self, seg_x1, seg_x2, y1, y2, items, font, parent_bg, gap=4):
        """Render a flush symmetrical segmented button row spanning seg_x1..seg_x2."""
        k = len(items)
        if k <= 0:
            return
        total_w = seg_x2 - seg_x1
        btn_w = (total_w - (k - 1) * gap) / float(k)
        for i, (text, action, active) in enumerate(items):
            bx1 = int(round(seg_x1 + i * (btn_w + gap)))
            bx2 = int(seg_x2) if i == k - 1 else int(round(seg_x1 + i * (btn_w + gap) + btn_w))
            self._draw_btn(bx1, y1, bx2, y2, text, action, active=active, r=5, font=font, parent_bg=parent_bg)

    def _draw_quota_sb_thumb(self):
        if not self._quota_sb_geom or self._quota_max_scroll <= 0:
            return
        sb_x, sb_y1, sb_y2, thumb_h = self._quota_sb_geom
        span = max(1, sb_y2 - sb_y1 - thumb_h)
        frac = max(0.0, min(1.0, self._quota_scroll_y / float(self._quota_max_scroll)))
        ty1 = sb_y1 + int(round(span * frac))
        ty2 = ty1 + thumb_h
        self.canvas.delete("q_sb_thumb")
        self.canvas.create_line(
            sb_x, ty1, sb_x, ty2,
            fill=self.pal["muted"], width=4, capstyle=tk.ROUND, tags="q_sb_thumb",
        )

    @staticmethod
    def _quota_card_label(qr, idx):
        short_label = str(qr.get("short_label") or "").strip()
        if short_label and "@" not in short_label:
            return short_label
        if str(qr.get("provider") or "").lower() == "codex":
            return "codex"
        slot_num = qr.get("slot_num")
        if slot_num is None:
            digits = "".join(ch for ch in str(qr.get("label") or "") if ch.isdigit())
            slot_num = int(digits) if digits else idx + 1
        return f"agy{slot_num}"

    @staticmethod
    def _best_quota_index(cards):
        best_idx, best_rank = -1, (False, 0)
        for index, card in enumerate(cards):
            if str(card.get("provider") or "antigravity").lower() != "antigravity":
                continue
            if ("error" in card or card.get("weekly_only") or card.get("is_starter_pool")
                    or not card.get("has_5h", "gem_5h" in card)):
                continue
            has_claude = card.get("has_claude", "cl_w" in card)
            keys = ("gem_w", "gem_5h", "cl_w", "cl_5h") if has_claude else ("gem_w", "gem_5h")
            cl_week_empty = has_claude and round(float(card.get("cl_w", 0)) * 100) <= 0
            score = sum(
                0.0 if (cl_week_empty and key == "cl_5h") else card.get(key, 0)
                for key in keys
            ) / len(keys)
            rank = (has_claude, score)
            if score > 0 and rank > best_rank:
                best_idx, best_rank = index, rank
        return best_idx

    @staticmethod
    def _quota_ring_style(frac, p):
        pi = max(0, min(100, int(round(frac * 100))))
        if pi >= 100:
            return pi, p["track"], "#4ade80", p["text"]
        if pi <= 0:
            return 0, p["err"], p["err"], p["err"]
        if pi < 10:
            return pi, p["track"], p["err"], p["text"]
        if pi < 45:
            return pi, p["track"], p["warn"], p["text"]
        return pi, p["track"], p["accent"], p["text"]

    def _fit_quota_label(self, text, font, width):
        if self._measure_text(font, text) <= width:
            return text
        while text and self._measure_text(font, text + "...") > width:
            text = text[:-1]
        return text + "..." if text else ""

    def _add_quota_copy_hitbox(self, hitboxes, bounds, qr, slot_lbl):
        email = str(qr.get("email") or "").strip()
        if not email:
            return

        def _copy_acc_email():
            self._copy_to_clipboard(email)
            self._quota_notice = f"COPIED {slot_lbl}"
            self._quota_notice_until = time.monotonic() + 2.0
            self._render()

        hitboxes.append((*bounds, _copy_acc_email))

    def _draw_quota_card(self, target_c, photo_refs, hitboxes, qx1, qy1, qx2, qy2, qr, idx,
                         is_best, is_new, is_full_row, panel_w):
        p = self.pal
        sub_w = qx2 - qx1
        border_col = p["accent"] if is_best else p["border"]
        self._draw_rrect(qx1, qy1, qx2, qy2, 8, p["card"], p["inner"], border_col,
                         target_c=target_c, photo_refs=photo_refs)

        prov_low = str(qr.get("provider") or "").lower()
        is_codex = (prov_low == "codex")
        is_claude = prov_low in ("claudeagent", "claude")
        is_pool = qr.get("is_starter_pool", False)
        slot_lbl = self._quota_card_label(qr, idx)

        if is_codex:
            logo_fn = get_codex_logo_photo or getattr(nochi_ui, "get_codex_logo_photo", None)
        elif is_claude:
            logo_fn = get_claude_logo_photo or getattr(nochi_ui, "get_claude_logo_photo", None)
        else:
            logo_fn = get_agy_logo_photo or getattr(nochi_ui, "get_agy_logo_photo", None)
        has_logo = False
        if callable(logo_fn):
            logo_ph = logo_fn(14, p["inner"])
            if logo_ph is not None:
                photo_refs.append(logo_ph)
                target_c.create_image(qx1 + 14, qy1 + 11, image=logo_ph, anchor="center")
                has_logo = True

        bx_r = qx2 - 8
        badges = []
        if is_best and "error" not in qr:
            best_txt = "\u2605 BEST" if is_full_row else "BEST"
            best_font = self._f_ui(8)
            badges.append((bx_r, best_txt, p["accent"], best_font))
            bx_r -= (self._measure_text(best_font, best_txt) + 6)
        if is_new:
            new_font = self._f_ui(7)
            badges.append((bx_r, "NEW", "#4ade80", new_font))
            bx_r -= self._measure_text(new_font, "NEW") + 6

        label_x = qx1 + (25 if has_logo else 8)
        label_font = self._f_mono(9)
        target_c.create_text(label_x, qy1 + 11,
                             text=self._fit_quota_label(slot_lbl, label_font, bx_r - label_x),
                             anchor="w", fill=p["text"], font=label_font)
        for badge_x, badge, color, font in badges:
            target_c.create_text(badge_x, qy1 + 11, text=badge, anchor="e", fill=color, font=font)

        if not is_pool:
            self._add_quota_copy_hitbox(hitboxes, (qx1, qy1, qx2, qy2), qr, slot_lbl)

        if "error" in qr:
            max_err = max(18, int((sub_w - 16) // 6.5))
            target_c.create_text(qx1 + 8, qy1 + 42, text=f"ERR: {str(qr['error'])[:max_err]}",
                                 anchor="w", fill=p["err"], font=self._f_ui(8))
            return

        if is_pool:
            q_cells = [
                (member.get("gem_w", 0), f"{label.upper()}-W", member.get("gem_rst") or "--")
                for member, label in zip(qr["members"], qr["member_labels"])
            ]
        elif is_codex:
            cdx_w = qr.get("cdx_w", qr.get("gem_w", 0))
            cdx_rst = qr.get("cdx_rst") or qr.get("gem_rst") or "--"
            cdx_5h = qr.get("cdx_5h", qr.get("gem_5h", 0))
            cdx_5h_rst = qr.get("cdx_5h_rst") or qr.get("gem_5h_rst") or "--"
            q_cells = [
                (cdx_w, "CDX-W", cdx_rst),
                (cdx_5h, "CDX-D", cdx_5h_rst),
            ]
        elif is_claude:
            cl_week_empty = "cl_w" in qr and round(float(qr["cl_w"]) * 100) <= 0
            q_cells = [
                (0.0 if (cl_week_empty and key == "cl_5h") else qr[key], label, qr.get(reset) or "--")
                for key, label, reset in (
                    ("cl_w", "CLD-W", "cl_rst"), ("cl_5h", "CLD-D", "cl_5h_rst")
                )
                if key in qr
            ]
        else:
            q_cells = [(qr.get("gem_w", 0), "AGY-W", qr.get("gem_rst") or "--")]
            if not qr.get("weekly_only"):
                q_cells.append((qr.get("gem_5h", 0), "AGY-D", qr.get("gem_5h_rst") or "--"))
                if qr.get("has_claude", True):
                    cl_w = qr.get("cl_w", 0)
                    cl_5h = 0.0 if round(float(cl_w) * 100) <= 0 else qr.get("cl_5h", 0)
                    q_cells.extend([
                        (cl_w, "CLD-W", qr.get("cl_rst") or "--"),
                        (cl_5h, "CLD-D", qr.get("cl_5h_rst") or "--"),
                    ])
        n_cells = len(q_cells)

        ring_d = (36 if panel_w >= 540 else 34) if is_full_row else 30
        clock_item_w = 84 if is_full_row else 72
        pad_in = 8 if is_full_row else 6
        qg_w = (sub_w - 2 * pad_in) / n_cells
        qt_font = self._f_ui(8 if is_full_row else -9)
        qs_font = self._f_mono(8 if is_full_row else -9)
        horizontal = is_full_row or panel_w >= 720 or (n_cells <= 2 and sub_w >= 210)
        if is_pool:
            label_w = max(max(self._measure_text(qt_font, label), self._measure_text(qs_font, reset))
                          for _, label, reset in q_cells)
            clock_item_w = max(clock_item_w, ring_d + label_w + 12)
            horizontal = qg_w >= clock_item_w
            cols = n_cells if horizontal else qr["compact_cols"]
            inset = pad_in if horizontal else 6
            col_w = (sub_w - 2 * inset) / cols
            for qi, (member, label) in enumerate(zip(qr["members"], qr["member_labels"])):
                row, col = divmod(qi, cols)
                x1 = qx1 if col == 0 else qx1 + inset + col * col_w
                x2 = qx2 if col == cols - 1 else qx1 + inset + (col + 1) * col_w
                y1 = qy1 + 20 + row * _QUOTA_COMPACT_ROW_H
                self._add_quota_copy_hitbox(hitboxes, (x1, y1, x2, y1 + _QUOTA_COMPACT_ROW_H), member, label)

        if horizontal:
            qgy = qy1 + 24
            offset_k = max(0.0, (qg_w - clock_item_w) / 2.0)
            ring_font = self._f_mono(8 if ring_d >= 34 else -9)
            for qi, (frac, qt, qs) in enumerate(q_cells):
                cx0 = qx1 + pad_in + qi * qg_w + offset_k
                rcx = cx0 + ring_d / 2.0
                rcy = qgy + 20
                tx = cx0 + ring_d + (8 if is_full_row else 5)
                pi, track_col, qcol, num_col = self._quota_ring_style(frac, p)
                rph = get_ring_photo(pi, ring_d, 3, p["inner"], track_col, qcol)
                photo_refs.append(rph)
                target_c.create_image(rcx, rcy, image=rph)
                if pi < 100:
                    target_c.create_text(rcx, rcy, text=str(pi), fill=num_col, font=ring_font)
                target_c.create_text(tx, qgy + 12, text=qt, anchor="w",
                                     fill=p["text"], font=qt_font)
                target_c.create_text(tx, qgy + 28, text=qs, anchor="w",
                                     fill=p["muted"], font=qs_font)
        else:
            cols = qr["compact_cols"] if is_pool else n_cells
            col_w = (sub_w - 12) / cols
            qt_font = self._f_ui(-9)
            qs_font = self._f_mono(-9)
            ring_font = self._f_mono(-9)
            for qi, (frac, qt, qs) in enumerate(q_cells):
                row, col = divmod(qi, cols)
                cx = qx1 + 6 + (col + 0.5) * col_w
                row_y = qy1 + row * _QUOTA_COMPACT_ROW_H
                pi, track_col, qcol, num_col = self._quota_ring_style(frac, p)
                rph = get_ring_photo(pi, 26, 3, p["inner"], track_col, qcol)
                photo_refs.append(rph)
                shown_label = self._fit_quota_label(qt, qt_font, col_w - 6) if is_pool else qt
                target_c.create_text(cx, row_y + 26, text=shown_label, anchor="center",
                                     fill=p["text"], font=qt_font)
                target_c.create_image(cx, row_y + 47, image=rph)
                if pi < 100:
                    target_c.create_text(cx, row_y + 47, text=str(pi), anchor="center",
                                         fill=num_col, font=ring_font)
                target_c.create_text(cx, row_y + 67, text=qs, anchor="center",
                                     fill=p["muted"], font=qs_font)

    def _has_agent_sources_cached(self):
        now_m = time.monotonic()
        cached_ts, cached_val = self._agent_sources_cache
        if (now_m - cached_ts) < 3.0 and cached_ts > 0.0:
            return cached_val
        try:
            val = bool(has_any_agent_sources())
        except Exception:
            val = False
        self._agent_sources_cache = (now_m, val)
        return val

    # -----------------------------------------------------------------------
    # 6. DYNAMIC ISLAND CONTROL CENTER LAYOUT
    # -----------------------------------------------------------------------
    def _render(self):
        if not self._alive:
            return
        c = self.canvas
        p = self.pal
        self._photo_refs = []
        self._hitboxes   = []
        self._slider_box = None
        c.configure(bg=p["bg"])
        c.delete("all")

        W = self._canvas_w
        H = self._canvas_h
        pad = 10
        y0 = self._panel_top_inset
        y   = y0 - self._scroll_y

        # Outer subtle hairline frame along sides & bottom so OLED island stands out cleanly
        c.create_rectangle(0, 0, W, max(H, self._content_h), fill=p["bg"], outline="")

        # ===========================================================
        # TOP NOCHI HEADER BAR (MacBook Dynamic Island Ears)
        # ===========================================================
        hdr_h = 38
        # Centered dark camera pill matching MacBook top hardware
        pill_w, pill_h = 84, 20
        pill_x1 = W // 2 - pill_w // 2
        pill_y1 = y0 + 8
        self._draw_rrect(pill_x1, pill_y1, pill_x1 + pill_w, pill_y1 + pill_h, 10, p["bg"], "#000000", p["border"])
        cam_dot = get_dot_photo(6, "#000000", "#1f2430", p["border"])
        self._photo_refs.append(cam_dot)
        c.create_image(W // 2 - 22, pill_y1 + pill_h // 2, image=cam_dot, anchor="center")
        c.create_text(W // 2 + 8, pill_y1 + pill_h // 2, text=time.strftime("%H:%M"),
                      fill=p["text"], font=self._f_mono(8), anchor="center")

        # Left ear: Minimal network bandwidth indicator
        dn_s = fmt_speed(self.sys_data.get("dn", 0))
        up_s = fmt_speed(self.sys_data.get("up", 0))
        c.create_text(pad + 4, y0 + hdr_h // 2, text=f"\u2193 {dn_s}  \u2191 {up_s}",
                      fill=p["muted"], font=self._f_mono(9), anchor="w")

        # Right ear buttons: CFG  PIN  ^
        bw, bh = 32, 20
        by1 = y0 + (hdr_h - bh) // 2
        by2 = by1 + bh
        bx  = W - pad - 26
        self._draw_btn(bx, by1, bx + 26, by2, "^", self.collapse_to_nochi, r=5, font=self._f_mono(9), muted=True)
        bx -= bw + 4
        def _toggle_pin():
            self.pinned = not self.pinned
            _save_config(self)
            self._render()
        self._draw_btn(bx, by1, bx + bw, by2, "PIN", _toggle_pin, active=self.pinned, r=5, font=self._f_mono(8), muted=not self.pinned)
        bx -= bw + 4
        def _toggle_cfg():
            self._settings_open = not self._settings_open
            self._render()
            self._fit_panel_size()
        self._draw_btn(bx, by1, bx + bw, by2, "CFG", _toggle_cfg, active=self._settings_open, r=5, font=self._f_mono(8), muted=not self._settings_open)

        y = y0 + hdr_h + 2 - self._scroll_y

        # ===========================================================
        # CFG DRAWER (Symmetrical macOS Control Center)
        # ===========================================================
        cfg_h = 212 + 26
        if self._settings_open:
            self._draw_rrect(pad, y, W - pad, y + cfg_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])

            # Card Header: SETTINGS on left, [ x Quit App ] danger pill on right
            c.create_text(pad + 10, y + 13, text="SETTINGS", fill=p["text"], font=self._f_ui(9), anchor="w")
            self._draw_btn(
                W - pad - 8 - 78, y + 4, W - pad - 8, y + 22,
                "\u00d7 Quit App", self._quit, r=4, font=self._f_ui(7),
                parent_bg=p["card"], bg_override=p["inner"], fg_override=p["err"], outline_override=p["err"],
            )

            lbl_w = 66
            seg_x1 = pad + 10 + lbl_w
            seg_x2 = W - pad - 8
            compact_cfg = (W <= 530)
            seg_font = self._f_ui(-9 if W < 540 else -11)

            def _tog_allmon():
                self.all_monitors = not self.all_monitors
                self.nochi_mgr.rebuild()
                if self._is_open:
                    self.nochi_mgr.hide()
                _save_config(self)
                self._render()

            def _tog_hover():
                self.hover_open = not self.hover_open
                _save_config(self)
                self._render()

            def _tog_auto():
                self.autostart = not self.autostart
                set_autostart(self.autostart)
                _save_config(self)
                self._render()

            # Row 1: SYSTEM
            ry1, ry2 = y + 26, y + 48
            c.create_text(pad + 10, (ry1 + ry2) // 2, text="SYSTEM", fill=p["muted"], font=self._f_ui(8), anchor="w")
            disp_lbl = ("All Disp" if self.all_monitors else "Primary") if compact_cfg else (
                "Displays: All" if self.all_monitors else "Displays: Primary"
            )
            self._draw_seg_row(seg_x1, seg_x2, ry1, ry2, [
                (disp_lbl, _tog_allmon, self.all_monitors),
                ("Hover: ON" if self.hover_open else "Hover: OFF", _tog_hover, self.hover_open),
                ("Startup: ON" if self.autostart else "Startup: OFF", _tog_auto, self.autostart),
            ], font=seg_font, parent_bg=p["card"])

            # Row 2: WIDTH
            ry1, ry2 = y + 52, y + 74
            c.create_text(pad + 10, (ry1 + ry2) // 2, text="WIDTH", fill=p["muted"], font=self._f_ui(8), anchor="w")
            width_presets = (
                (("Compact 500", 500), ("Std 560", 560), ("Wide 760", 760))
                if compact_cfg
                else (("Compact (500)", 500), ("Standard (560)", 560), ("Wide (760)", 760))
            )
            width_items = []
            for lbl, pw in width_presets:
                def _set_w(w=pw):
                    self.panel_w = w
                    _save_config(self)
                    self._fit_panel_size()
                width_items.append((lbl, _set_w, self.panel_w == pw))
            self._draw_seg_row(seg_x1, seg_x2, ry1, ry2, width_items, font=seg_font, parent_bg=p["card"])

            # Row 3: THEME
            ry1, ry2 = y + 78, y + 100
            c.create_text(pad + 10, (ry1 + ry2) // 2, text="THEME", fill=p["muted"], font=self._f_ui(8), anchor="w")
            theme_items = []
            for tk_key in ("OLED", "Mono", "Ice", "Mint"):
                def _set_theme(t=tk_key):
                    self.theme_name = t
                    self.pal = THEMES[t]
                    self._panel.configure(bg=self.pal["bg"])
                    if self._panel_hwnd and self._is_open and not self._animating:
                        if is_win11():
                            u32.SetWindowRgn(self._panel_hwnd, 0, True)
                            apply_win11_dwm(
                                self._panel_hwnd,
                                border_hex=self.pal["border"],
                                rounded=True,
                                corner_pref=2,
                            )
                        else:
                            apply_top_flush_region(
                                self._panel_hwnd, self._canvas_w, self._canvas_h, bottom_radius=12,
                                set_dwm=False, redraw=True,
                            )
                    self.nochi_mgr.update_data(self.sys_data, self.agents_data, self.devices_data, self._pulse_phase)
                    _save_config(self)
                    self._render()
                theme_items.append((tk_key, _set_theme, self.theme_name == tk_key))
            self._draw_seg_row(seg_x1, seg_x2, ry1, ry2, theme_items, font=seg_font, parent_bg=p["card"])

            # Row 4: FONT
            ry1, ry2 = y + 104, y + 126
            c.create_text(pad + 10, (ry1 + ry2) // 2, text="FONT", fill=p["muted"], font=self._f_ui(8), anchor="w")
            font_items = []
            for fn, fk in (("Cascadia", "Cascadia"), ("Segoe UI", "Segoe"), ("Verdana", "Verdana"), ("Arial", "Arial")):
                def _set_font(fk2=fk):
                    self.font_name = fk2
                    self.fset = FONT_PRESETS[fk2]
                    self.nochi_mgr.update_data(self.sys_data, self.agents_data, self.devices_data, self._pulse_phase)
                    _save_config(self)
                    self._render()
                font_items.append((fn, _set_font, self.font_name == fk))
            self._draw_seg_row(seg_x1, seg_x2, ry1, ry2, font_items, font=seg_font, parent_bg=p["card"])

            # Row 5: MOTION (with 280/210ms sublabel tucked cleanly under MOTION)
            ry1, ry2 = y + 130, y + 154
            cur_meta = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
            dur_lbl = f"{int(round(cur_meta['expand_dur'] * 1000))}/{int(round(cur_meta['collapse_dur'] * 1000))}ms"
            c.create_text(pad + 10, ry1 + 6, text="MOTION", fill=p["muted"], font=self._f_ui(8), anchor="w")
            c.create_text(pad + 10, ry1 + 18, text=dur_lbl, fill=p["muted"], font=self._f_mono(-9), anchor="w")
            motion_items = []
            for skey in ANIM_STYLE_ORDER:
                smeta = ANIM_STYLES[skey]
                def _set_anim(ak=skey):
                    self.anim_style = ak
                    _save_config(self)
                    self._render()
                motion_items.append((smeta["label"], _set_anim, self.anim_style == skey))
            self._draw_seg_row(seg_x1, seg_x2, ry1 + 1, ry2 - 1, motion_items, font=seg_font, parent_bg=p["card"])

            # Row 6: DEV POLL
            ry1, ry2 = y + 158, y + 180
            c.create_text(pad + 10, (ry1 + ry2) // 2, text="DEV POLL", fill=p["muted"], font=self._f_ui(8), anchor="w")
            poll_items = []
            for plbl, pval in _BATT_POLL_PRESETS:
                def _set_batt_poll(pv=pval):
                    self.batt_poll_sec = pv
                    _save_config(self)
                    self._trigger_batt_poll(force=False, reason="cfg")
                    self._render()
                poll_items.append((plbl, _set_batt_poll, self.batt_poll_sec == pval))
            self._draw_seg_row(seg_x1, seg_x2, ry1, ry2, poll_items, font=seg_font, parent_bg=p["card"])

            # Row 7: MODULES (Quota / Agents / Pass toggles)
            ry1, ry2 = y + 184, y + 206
            c.create_text(pad + 10, (ry1 + ry2) // 2, text="MODULES", fill=p["muted"], font=self._f_ui(8), anchor="w")
            _mod_lbl = {"auto": "Auto", "on": "ON", "off": "OFF"}
            _next_mode = {"auto": "on", "on": "off", "off": "auto"}

            def _cyc_quota():
                self.show_quota = _next_mode.get(self.show_quota, "auto")
                _save_config(self)
                self._render()
                self._fit_panel_size()

            def _cyc_agents():
                self.show_agents = _next_mode.get(self.show_agents, "auto")
                _save_config(self)
                self._render()
                self._fit_panel_size()

            def _tog_pass():
                self.show_pass = not self.show_pass
                _save_config(self)
                self._render()
                self._fit_panel_size()

            self._draw_seg_row(seg_x1, seg_x2, ry1, ry2, [
                (f"Quota: {_mod_lbl.get(self.show_quota, 'Auto')}", _cyc_quota, self.show_quota != "off"),
                (f"Agents: {_mod_lbl.get(self.show_agents, 'Auto')}", _cyc_agents, self.show_agents != "off"),
                ("Pass: ON" if self.show_pass else "Pass: OFF", _tog_pass, bool(self.show_pass)),
            ], font=seg_font, parent_bg=p["card"])

            # Row 8: OPACITY
            sldr_y = y + 222
            c.create_text(pad + 10, sldr_y, text="OPACITY", fill=p["muted"], font=self._f_ui(8), anchor="w")
            sx1, sx2 = seg_x1 + 6, W - pad - 50
            c.create_line(sx1 + 3, sldr_y, sx2 - 3, sldr_y, fill=p["track"], width=6, capstyle=tk.ROUND)
            frac = max(0.0, min(1.0, (self.opacity - 0.60) / 0.40))
            kx = sx1 + frac * (sx2 - sx1)
            if kx > sx1 + 4:
                c.create_line(sx1 + 3, sldr_y, kx, sldr_y, fill=p["accent"], width=6, capstyle=tk.ROUND)
            dot = get_dot_photo(14, p["card"], p["text"], p["border"])
            self._photo_refs.append(dot)
            c.create_image(kx, sldr_y, image=dot)
            self._slider_box = (sx1, sldr_y - 10, sx2, sldr_y + 10)
            c.create_text(W - pad - 10, sldr_y, text=f"{int(round(self.opacity * 100))}%",
                          anchor="e", fill=p["text"], font=self._f_mono(8))

            y += cfg_h + 6

        # ===========================================================
        # SECTION 1: SYSTEM (Card with 3 horizontal supersampled rings)
        # ===========================================================
        sys_h = 74
        self._draw_rrect(pad, y, W - pad, y + sys_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])
        c.create_text(pad + 10, y + 11, text="SYSTEM", fill=p["muted"], font=self._f_ui(9), anchor="w")

        ring_sz = 44
        ring_st = 4
        col_w_sys = (W - 2 * pad) / 3.0
        gy = y + 20
        sys_items = [
            (self.sys_data.get("cpu", 0.0), "CPU", f"{self.sys_data.get('cpu', 0.0):.1f}%"),
            (self.sys_data.get("ram_pct", 0.0), "RAM", f"{self.sys_data.get('ram_u', 0.0):.1f}/{self.sys_data.get('ram_t', 0.0):.0f}G"),
            (self.sys_data.get("dsk_pct", 0.0), "C:", f"{self.sys_data.get('dsk_u', 0.0):.0f}/{self.sys_data.get('dsk_t', 0.0):.0f}G"),
        ]
        content_w = 120
        for idx, (pct, top_t, sub_t) in enumerate(sys_items):
            rx = pad + idx * col_w_sys + (col_w_sys - content_w) / 2.0
            pct_i = max(0, min(100, int(round(pct))))
            col = p["err"] if pct >= 90 else (p["warn"] if pct >= 80 else p["accent"])
            ph = get_ring_photo(pct_i, ring_sz, ring_st, p["card"], p["track"], col)
            self._photo_refs.append(ph)
            rcx = rx + ring_sz / 2.0
            rcy = gy + ring_sz / 2.0
            c.create_image(rcx, rcy, image=ph)
            c.create_text(rcx, rcy, text=str(pct_i), fill=p["text"], font=self._f_mono(9))
            tx = rx + ring_sz + 8
            c.create_text(tx, gy + 14, text=top_t, anchor="w", fill=p["text"], font=self._f_ui(9))
            c.create_text(tx, gy + 30, text=sub_t, anchor="w", fill=p["muted"], font=self._f_mono(8))

        y += sys_h + 6

        # ===========================================================
        # SECTION 2: DEVICES (Adaptive connected-only strip + SCAN)
        # ===========================================================
        devs = [d for d in self.devices_data if d.get("connected")][:4]
        pad_x, pad_y, gap, cell_h = 6, 6, 4, 38
        dev_h = (26 + cell_h + pad_y) if devs else 48
        self._draw_rrect(pad, y, W - pad, y + dev_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])

        c.create_text(
            pad + 10, y + 13,
            text=f"DEVICES ({len(devs)})" if devs else "DEVICES",
            fill=p["text"], font=self._f_ui(9), anchor="w",
        )
        self._draw_btn(
            W - pad - 58, y + 4, W - pad - 8, y + 22,
            "..." if self._batt_ui_busy else "SCAN",
            lambda: self._trigger_batt_poll(force=True, reason="manual"),
            r=4, font=self._f_ui(7), parent_bg=p["card"],
        )

        if devs:
            N = len(devs)
            cell_w = ((W - 2 * pad) - 2 * pad_x - (N - 1) * gap) / float(N)
            narrow_cell = (cell_w < 135)
            name_font = self._f_ui(8 if narrow_cell else 9)
            tr_font = self._f_mono(7 if narrow_cell else 8)
            tx_off = 38 if narrow_cell else 40
            avail_tx_w = max(28.0, cell_w - tx_off - 5.0)
            char_w_name = (
                (8.4 if self.font_name == "Verdana" else 7.1)
                if narrow_cell
                else (8.6 if self.font_name == "Verdana" else 7.4)
            )
            char_w_tr = 5.2 if narrow_cell else 6.2
            max_name_len = max(5, int(avail_tx_w // char_w_name))
            max_tr_len = max(5, int(avail_tx_w // char_w_tr))
            for idx, d in enumerate(devs):
                dx1 = pad + pad_x + idx * (cell_w + gap)
                dx2 = dx1 + cell_w
                dy1 = y + 26
                dy2 = dy1 + cell_h
                lv = d.get("level")
                chg = bool(d.get("charging"))
                tr = str(d.get("transport") or "")
                if chg or (lv is not None and lv >= 100):
                    fg, out_c = "#4ade80", p["border"]
                elif lv is not None and lv <= 15:
                    fg, out_c = p["err"], p["err"]
                elif lv is not None and lv <= 25:
                    fg, out_c = p["warn"], p["warn"]
                else:
                    fg, out_c = p["accent"], p["border"]
                self._draw_rrect(dx1, dy1, dx2, dy2, 7, p["card"], p["inner"], out_c)
                rcy = (dy1 + dy2) / 2
                d_name = str(d.get("name") or d.get("full_name") or "DEV")
                disp_name = d_name[:max_name_len]
                while len(disp_name) > 4 and self._measure_text(name_font, disp_name) > avail_tx_w:
                    disp_name = disp_name[:-1]
                if lv is None:
                    tr_label = (
                        f"{tr} ACTIVE" if (tr and cell_w >= 135)
                        else (f"{tr} ON" if tr else "ACTIVE")
                    )
                else:
                    tr_label = f"{tr} CHG" if (chg and tr and "CHG" not in tr) else (tr or ("CHG" if chg else ""))
                disp_tr = tr_label[:max_tr_len]
                while len(disp_tr) > 3 and self._measure_text(tr_font, disp_tr) > avail_tx_w:
                    disp_tr = disp_tr[:-1]
                if N == 1:
                    tw_name = self._measure_text(name_font, disp_name)
                    tw_tr = self._measure_text(tr_font, disp_tr)
                    blk_w = 26.0 + 10.0 + float(max(tw_name, tw_tr))
                    bx = dx1 + max(10.0, (cell_w - blk_w) / 2.0)
                    rcx = bx + 13.0
                    tx = bx + 36.0
                else:
                    rcx = dx1 + 20
                    tx = dx1 + tx_off
                if lv is None:
                    rph = get_ring_photo(100, 26, 2, p["inner"], p["track"], p["track"])
                    led = get_led_photo(12, p["inner"], "#4ade80", 0.55)
                    self._photo_refs.extend((rph, led))
                    c.create_image(rcx, rcy, image=rph)
                    c.create_image(rcx, rcy, image=led)
                    c.create_text(tx, dy1 + 11, text=disp_name, anchor="w",
                                  fill=p["text"], font=name_font)
                    c.create_text(tx, dy1 + 25, text=disp_tr, anchor="w",
                                  fill="#4ade80" if chg else p["muted"], font=tr_font)
                else:
                    pct_v = max(0, min(100, int(lv)))
                    rph = get_ring_photo(pct_v, 26, 3, p["inner"], p["track"], fg)
                    self._photo_refs.append(rph)
                    c.create_image(rcx, rcy, image=rph)
                    if pct_v < 100:
                        c.create_text(rcx, rcy, text=str(pct_v),
                                      fill=p["text"], font=self._f_mono(7))
                    c.create_text(tx, dy1 + 11, text=disp_name, anchor="w",
                                  fill=p["text"], font=name_font)
                    c.create_text(tx, dy1 + 25, text=disp_tr, anchor="w",
                                  fill="#4ade80" if chg else p["muted"], font=tr_font)
        else:
            c.create_text(
                pad + 12, y + 35,
                text="Scanning devices..." if self._batt_ui_busy else "No active wireless devices",
                anchor="w", fill=p["muted"], font=self._f_mono(8),
            )
        y += dev_h + 6

        # ===========================================================
        # MODULE VISIBILITY EVALUATION (Universal auto-hide)
        # ===========================================================
        show_quota_sec = (
            self.show_quota == "on"
            or (
                self.show_quota == "auto"
                and (
                    len(self.quota_results) > 0
                    or len(self._known_accounts) > 0
                    or not self._quota_loaded_once
                )
            )
        )
        ag = self.agents_data or {}
        run_c  = ag.get("run", 0)
        done_c = ag.get("done", 0)
        wait_c = ag.get("wait", 0)
        idle_c = ag.get("idle", 0)
        ticker = ag.get("ticker", "")
        has_ag_activity = bool(ag.get("groups")) or (run_c > 0) or (wait_c > 0) or (done_c > 0)
        show_agents_sec = (
            self.show_agents == "on"
            or (
                self.show_agents == "auto"
                and (has_ag_activity or self._has_agent_sources_cached())
            )
        )
        show_pass_sec = bool(self.show_pass)

        # ===========================================================
        # SECTION 3: QUOTA (Dynamic Multi-Slot + Internal Scroll Viewport)
        # ===========================================================
        now_m = time.monotonic()
        if not show_quota_sec:
            self._quota_vp_box = None
            self._quota_sb_geom = None
            self._quota_scroll_y = 0
            self._quota_max_scroll = 0
            self._quota_total_h = 0
            self._q_canvas.delete("all")
            self._q_photo_refs = []
            self._q_hitboxes = []
        else:
            n_acc = len(self.quota_results)
            acc_h = 76
            row_gap_q = 4
            gap_q = 6
            account_indices = {id(qr): i for i, qr in enumerate(self.quota_results)}
            starters = [
                qr for qr in self.quota_results
                if qr.get("weekly_only") and "error" not in qr
                and str(qr.get("provider") or "antigravity").lower() == "antigravity"
            ]
            display_cards = self.quota_results
            if len(starters) >= 2:
                member_labels = [self._quota_card_label(qr, account_indices[id(qr)]) for qr in starters]
                short_label = " + ".join(member_labels) if len(starters) == 2 else f"{member_labels[0]}..{member_labels[-1]}"
                starter_ids = {id(qr) for qr in starters}
                display_cards = [qr for qr in self.quota_results if id(qr) not in starter_ids]
                min_inner_w = W - 2 * pad - 24
                pool_w = (min_inner_w - gap_q) / 2 if display_cards else min_inner_w
                compact_label_w = max(
                    max(self._measure_text(self._f_ui(-9), f"{label.upper()}-W"),
                        self._measure_text(self._f_mono(-9), qr.get("gem_rst") or "--"))
                    for qr, label in zip(starters, member_labels)
                )
                compact_cols = min(len(starters), max(1, int((pool_w - 12) // (compact_label_w + 8))))
                acc_h += _QUOTA_COMPACT_ROW_H * ((len(starters) - 1) // compact_cols)
                display_cards.insert(account_indices[id(starters[0])], {
                    "provider": "antigravity",
                    "is_starter_pool": True,
                    "members": starters,
                    "member_labels": member_labels,
                    "short_label": short_label,
                    "compact_cols": compact_cols,
                })
            n_cards = len(display_cards)

            # Precompute available height so CFG + PASS + AGENTS stay comfortably visible
            if not show_agents_sec:
                ag_reserved = 0
            elif not self._agents_expanded:
                ag_reserved = 38
            else:
                _st_rank_p = {"RUN": 0, "DONE": 1, "WAIT": 2}
                ag_groups = sorted(
                    ag.get("groups", []),
                    key=lambda g: _st_rank_p.get(g.get("state", "IDLE"), 3),
                )[:6]
                ag_rows = sum(1 + min(len(g.get("children", [])), 5) for g in ag_groups)
                ag_reserved = 28 + (20 if ticker else 0) + max(1, ag_rows) * 24 + 20
            avail_h = 760
            if self._active_mon:
                _, mt_a, _, _ = self._active_mon["monitor"]
                _, _, _, wb_a = self._active_mon["work"]
                avail_h = max(120, wb_a - mt_a - 24)
            reserved_other_h = (
                (hdr_h + 2)
                + (cfg_h + 6 if self._settings_open else 0)
                + (sys_h + 6)
                + ((70 + 6) if devs else (48 + 6))
                + 38
                + ((86 + 6) if show_pass_sec else 0)
                + ag_reserved
            )
            max_quota_body_h = min(300, max(150, avail_h - reserved_other_h))

            if n_cards == 0:
                rows_q = 0
                q_total_h = 28
            else:
                rows_q = (n_cards + 1) // 2
                q_total_h = rows_q * acc_h + (rows_q - 1) * row_gap_q

            needs_scroll = (n_cards > 0 and q_total_h > max_quota_body_h)
            vp_h = max_quota_body_h if needs_scroll else q_total_h
            q_h = 26 + vp_h + 6
            self._draw_rrect(pad, y, W - pad, y + q_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])

            q_hdr_txt = f"QUOTA ({n_acc})" if n_acc else "QUOTA"
            q_hdr_font = self._f_ui(9)
            c.create_text(pad + 10, y + 13, text=q_hdr_txt,
                          fill=p["text"], font=q_hdr_font, anchor="w")
            if self._new_slot_badge_text and now_m < self._new_slot_badge_until:
                badge_x = pad + 10 + self._measure_text(q_hdr_font, q_hdr_txt) + 8
                c.create_text(badge_x, y + 13, text=self._new_slot_badge_text,
                              fill="#4ade80", font=self._f_mono(8), anchor="w")

            self._draw_btn(W - pad - 54, y + 4, W - pad - 8, y + 22, "..." if self._quota_busy else "SYNC",
                           lambda: self._refresh_quota_async(manual=True), r=4, font=self._f_ui(7), parent_bg=p["card"])
            status_txt = self._quota_notice if (self._quota_notice and now_m < self._quota_notice_until) else self._quota_time_str
            status_col = p["accent"] if (self._quota_notice and now_m < self._quota_notice_until) else p["muted"]
            c.create_text(W - pad - 60, y + 13, text=status_txt, anchor="e",
                          fill=status_col, font=self._f_mono(8))

            ay0 = y + 26
            self._quota_vp_box = (pad, y, W - pad, y + q_h)
            self._q_canvas.delete("all")
            self._q_photo_refs = []
            self._q_hitboxes = []
            self._quota_sb_geom = None

            if not display_cards:
                self._quota_scroll_y = 0
                self._quota_max_scroll = 0
                self._quota_total_h = 0
                c.create_text(pad + 12, ay0 + 12, text="Loading accounts..." if self._quota_busy else "No accounts found",
                              fill=p["muted"], font=self._f_mono(8), anchor="w")
            else:
                best_idx = self._best_quota_index(display_cards)

                inner_q_w = (W - 2 * pad) - (24 if needs_scroll else 16)
                if needs_scroll:
                    target_c = self._q_canvas
                    target_refs = self._q_photo_refs
                    target_hb = self._q_hitboxes
                    orig_x, orig_y = 0, 0
                    target_c.configure(bg=p["card"])
                else:
                    target_c = c
                    target_refs = self._photo_refs
                    target_hb = self._hitboxes
                    orig_x, orig_y = pad + 8, ay0
                    self._quota_scroll_y = 0
                    self._quota_max_scroll = 0
                    self._quota_total_h = 0

                def _is_new_acc(qr_item):
                    if now_m >= self._new_slot_badge_until:
                        return False
                    members = qr_item.get("members", (qr_item,))
                    return any(self._quota_badge_key(member) in self._new_slot_emails for member in members)

                rest_indices = list(range(n_cards))
                first_grid_row = 0
                if n_cards % 2 == 1:
                    hero_idx = best_idx if best_idx >= 0 else 0
                    hero_qr = display_cards[hero_idx]
                    hero_best = (hero_idx == best_idx)
                    self._draw_quota_card(
                        target_c, target_refs, target_hb,
                        orig_x, orig_y, orig_x + inner_q_w, orig_y + acc_h,
                        hero_qr, account_indices.get(id(hero_qr), hero_idx), hero_best, _is_new_acc(hero_qr), True, W,
                    )
                    rest_indices.remove(hero_idx)
                    first_grid_row = 1

                sub_w = (inner_q_w - gap_q) / 2.0
                for gi, i in enumerate(rest_indices):
                    qr = display_cards[i]
                    rr, cc = divmod(gi, 2)
                    qx1 = orig_x + cc * (sub_w + gap_q)
                    qy1 = orig_y + (first_grid_row + rr) * (acc_h + row_gap_q)
                    is_best = (i == best_idx)
                    self._draw_quota_card(
                        target_c, target_refs, target_hb,
                        qx1, qy1, qx1 + sub_w, qy1 + acc_h,
                        qr, account_indices.get(id(qr), i), is_best, _is_new_acc(qr), False, W,
                    )

                if needs_scroll:
                    self._quota_total_h = q_total_h
                    self._quota_max_scroll = max(0, q_total_h - vp_h)
                    self._quota_scroll_y = max(0, min(self._quota_scroll_y, self._quota_max_scroll))
                    self._q_canvas.config(scrollregion=(0, 0, inner_q_w, q_total_h))
                    self._q_canvas.yview_moveto(self._quota_scroll_y / float(max(1, q_total_h)))
                    c.create_window(pad + 8, ay0, window=self._q_canvas, anchor="nw",
                                    width=inner_q_w, height=vp_h)

                    sb_x = W - pad - 9
                    sb_y1 = ay0 + 2
                    sb_y2 = ay0 + vp_h - 2
                    c.create_line(sb_x, sb_y1, sb_x, sb_y2, fill=p["track"], width=4, capstyle=tk.ROUND)
                    thumb_h = max(24, int(round((sb_y2 - sb_y1) * (vp_h / float(q_total_h)))))
                    self._quota_sb_geom = (sb_x, sb_y1, sb_y2, thumb_h)
                    self._draw_quota_sb_thumb()

            y += q_h + 6

        # ===========================================================
        # SECTION 4: PASS (Compact Proton Pass card)
        # ===========================================================
        if show_pass_sec:
            pass_h = 86
            self._draw_rrect(pad, y, W - pad, y + pass_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])
            c.create_text(pad + 10, y + 12, text="PASS", fill=p["text"], font=self._f_ui(9), anchor="w")
            bx4 = pad + 52
            for ln in (12, 16, 20):
                def _set_len(l=ln):
                    self.pass_len = l
                    self._gen_pass_and_copy()
                self._draw_btn(bx4, y + 4, bx4 + 28, y + 20, str(ln), _set_len,
                               active=(self.pass_len == ln), r=4, font=self._f_mono(7), parent_bg=p["card"])
                bx4 += 32

            now_m = time.monotonic()
            copy_lbl = self._copy_status if (now_m < self._copy_until) else ""
            if copy_lbl:
                c.create_text(W - pad - 10, y + 12, text=copy_lbl, anchor="e", fill=p["accent"], font=self._f_mono(8))

            py1, py2 = y + 26, y + 52
            gen_w = 60
            px1, px2 = pad + 8, W - pad - gen_w - 14
            self._draw_rrect(px1, py1, px2, py2, 6, p["card"], p["inner"], p["border"])
            c.create_text((px1 + px2) / 2, (py1 + py2) / 2, text=self.current_pass or "---",
                          fill=p["text"], font=self._f_mono(11), anchor="center")
            def _copy_pass():
                self._copy_to_clipboard(self.current_pass, sensitive=True)
                self._copy_status = f"COPIED {time.strftime('%H:%M:%S')}"
                self._copy_until  = time.monotonic() + 3.0
                self._render()
            self._hb(px1, py1, px2, py2, _copy_pass)
            self._draw_btn(W - pad - gen_w - 8, py1, W - pad - 8, py2, "GEN", self._gen_pass_and_copy,
                           active=True, r=6, font=self._f_ui(9), parent_bg=p["card"])

            # 3 horizontal history slots
            hy1, hy2 = y + 58, y + 78
            h_gap = 4
            hw = ((W - 2 * pad) - 16 - 2 * h_gap) / 3.0
            for idx in range(3):
                hx1 = pad + 8 + idx * (hw + h_gap)
                hx2 = hx1 + hw
                val = self.pass_history[idx] if idx < len(self.pass_history) else "---"
                self._draw_rrect(hx1, hy1, hx2, hy2, 5, p["card"], p["inner"], p["border"])
                c.create_text((hx1 + hx2) / 2, (hy1 + hy2) / 2, text=val,
                              fill=p["muted"], font=self._f_mono(7 if len(val) > 12 else 8))
                if val != "---":
                    def _copy_h(hh=val):
                        self._copy_to_clipboard(hh, sensitive=True)
                        self._copy_status = f"COPIED {time.strftime('%H:%M:%S')}"
                        self._copy_until  = time.monotonic() + 3.0
                        self._render()
                    self._hb(hx1, hy1, hx2, hy2, _copy_h)

            y += pass_h + 6

        # ===========================================================
        # SECTION 5: AGENTS (Collapsible card)
        # ===========================================================
        if not show_agents_sec:
            y += 4
        else:
            def _toggle_ag():
                self._agents_expanded = not self._agents_expanded
                self._render()
                self._fit_panel_size()

            if not self._agents_expanded:
                bar_h = 28
                self._draw_rrect(pad, y, W - pad, y + bar_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])
                dot_c = "#38bdf8" if run_c > 0 else ("#4ade80" if done_c > 0 else (p["warn"] if wait_c > 0 else p["track"]))
                pulse_hi = (self._pulse_phase % 2 == 1)
                ag_glow = (1.0 if pulse_hi else 0.3) if (run_c > 0 or done_c > 0) else (0.35 if wait_c > 0 else 0.0)
                ld = get_led_photo(10, p["card"], dot_c, ag_glow)
                self._photo_refs.append(ld)
                c.create_image(pad + 14, y + bar_h / 2, image=ld)
                c.create_text(pad + 26, y + bar_h / 2, text="AGENTS", fill=p["text"], font=self._f_ui(9), anchor="w")
                parts = []
                if run_c > 0: parts.append(f"{run_c} RUN")
                if done_c > 0: parts.append(f"{done_c} DONE")
                if wait_c > 0: parts.append(f"{wait_c} WAIT")
                if not parts: parts.append(f"{idle_c} IDLE" if idle_c > 0 else "IDLE")
                part_col = "#7dd3fc" if run_c > 0 else ("#4ade80" if done_c > 0 else p["muted"])
                c.create_text(pad + 90, y + bar_h / 2, text=" | ".join(parts),
                              fill=part_col, font=self._f_mono(8), anchor="w")
                self._draw_btn(W - pad - 30, y + 5, W - pad - 8, y + 23, "v", _toggle_ag,
                               r=4, font=self._f_mono(8), muted=True, parent_bg=p["card"])
                self._hb(pad, y, W - pad - 32, y + bar_h, _toggle_ag)
                y += bar_h + 10
            else:
                _st_rank = {"RUN": 0, "DONE": 1, "WAIT": 2}
                groups = sorted(
                    ag.get("groups", []),
                    key=lambda g: _st_rank.get(g.get("state", "IDLE"), 3),
                )[:6]
                row_count = sum(1 + min(len(g.get("children", [])), 5) for g in groups)
                ag_h = 28 + (20 if ticker else 0) + max(1, row_count) * 24 + 10
                self._draw_rrect(pad, y, W - pad, y + ag_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"])
                dot_c = "#38bdf8" if run_c > 0 else ("#4ade80" if done_c > 0 else (p["warn"] if wait_c > 0 else p["track"]))
                pulse_hi = (self._pulse_phase % 2 == 1)
                ag_glow = (1.0 if pulse_hi else 0.3) if (run_c > 0 or done_c > 0) else (0.35 if wait_c > 0 else 0.0)
                ld = get_led_photo(10, p["card"], dot_c, ag_glow)
                self._photo_refs.append(ld)
                c.create_image(pad + 14, y + 13, image=ld)
                if done_c > 0:
                    hdr_parts = []
                    if run_c > 0: hdr_parts.append(f"{run_c} RUN")
                    hdr_parts.append(f"{done_c} DONE")
                    if wait_c > 0: hdr_parts.append(f"{wait_c} WAIT")
                    ag_hdr_title = "AGENTS (%s)" % (" / ".join(hdr_parts))
                else:
                    ag_hdr_title = f"AGENTS ({run_c} RUN / {wait_c} WAIT)"
                c.create_text(pad + 26, y + 13, text=ag_hdr_title,
                              fill=p["text"], font=self._f_ui(9), anchor="w")
                self._draw_btn(W - pad - 30, y + 5, W - pad - 8, y + 23, "^", _toggle_ag,
                               r=4, font=self._f_mono(8), muted=True, parent_bg=p["card"])
                self._hb(pad, y, W - pad - 32, y + 26, _toggle_ag)
                cy_a = y + 26
                if ticker:
                    c.create_text(pad + 10, cy_a + 8, text=ticker[:68], fill=p["muted"], font=self._f_mono(8), anchor="w")
                    cy_a += 20
                if not groups:
                    c.create_text(pad + 12, cy_a + 10, text="No active agent sessions",
                                  fill=p["muted"], font=self._f_mono(8), anchor="w")
                else:
                    for grp in groups:
                        st = grp.get("state", "IDLE")
                        scol = "#7dd3fc" if st == "RUN" else ("#4ade80" if st == "DONE" else (p["warn"] if st == "WAIT" else p["muted"]))
                        self._draw_rrect(pad + 8, cy_a, W - pad - 8, cy_a + 21, 5, p["card"], p["inner"], p["border"])
                        row_dot_c = "#38bdf8" if st == "RUN" else ("#4ade80" if st == "DONE" else (p["warn"] if st == "WAIT" else p["muted"]))
                        row_glow = (1.0 if pulse_hi else 0.25) if st in ("RUN", "DONE") else (0.40 if st == "WAIT" else 0.0)
                        rld = get_led_photo(8, p["inner"], row_dot_c, row_glow)
                        self._photo_refs.append(rld)
                        c.create_image(pad + 16, cy_a + 10, image=rld)
                        c.create_text(pad + 24, cy_a + 10, text=f"[{grp.get('kind','CHAT')}] {grp.get('title','')[:32]}",
                                      fill=p["text"], font=self._f_ui(8), anchor="w")
                        c.create_text(W - pad - 14, cy_a + 10, text=f"{st} {fmt_age_short(grp.get('ts', 0))}",
                                      fill=scol, font=self._f_mono(8), anchor="e")
                        cy_a += 24
                        for ch in grp.get("children", [])[:5]:
                            cs = ch.get("state", "IDLE")
                            cc = "#7dd3fc" if cs == "RUN" else ("#4ade80" if cs == "DONE" else (p["warn"] if cs == "WAIT" else p["muted"]))
                            c.create_rectangle(pad + 16, cy_a + 3, pad + 18, cy_a + 18, fill=cc, outline="")
                            c.create_text(pad + 24, cy_a + 10, text=str(ch.get("name", ""))[:26],
                                          fill=p["text"], font=self._f_mono(8), anchor="w")
                            c.create_text(W - pad - 14, cy_a + 10, text=f"{ch.get('meta','')} {cs} {fmt_age_short(ch.get('ts', 0))}",
                                          fill=cc, font=self._f_mono(8), anchor="e")
                            cy_a += 24
                y += ag_h + 10

        self._content_h = int(y + self._scroll_y)
        c.config(scrollregion=(0, 0, W, max(self._content_h, H)))

    # -----------------------------------------------------------------------
    # Canvas events
    # -----------------------------------------------------------------------
    def _on_canvas_configure(self, event):
        if self._animating:
            return
        new_w = max(event.width, 480)
        new_h = max(event.height, 200)
        if new_w != self._canvas_w or new_h != self._canvas_h:
            self._canvas_w = new_w
            self._canvas_h = new_h
            self._render()

    def _on_click(self, event):
        self._engaged = True
        _acked_stripped = False
        try:
            self.agent_mon.ack_agy_done()
            _acked_stripped = self.agent_mon.strip_acked_agy_done(self.agents_data, force=True)
        except Exception:
            pass
        try:
            self._panel.focus_force()
        except Exception:
            pass
        # Check slider
        if self._slider_box:
            x1s, y1s, x2s, y2s = self._slider_box
            if x1s <= event.x <= x2s and y1s <= event.y <= y2s:
                self._dragging_slider = True
                self._update_slider(event.x)
                return
        # Hitbox checks
        for (hx1, hy1, hx2, hy2, action) in self._hitboxes:
            if hx1 <= event.x <= hx2 and hy1 <= event.y <= hy2:
                try:
                    action()
                except Exception:
                    pass
                return
        if _acked_stripped and self._is_open and not self._animating:
            self._render()
            self._fit_panel_size()

    def _on_drag(self, event):
        if self._dragging_slider and self._slider_box:
            self._update_slider(event.x)

    def _on_release(self, event):
        if self._dragging_slider:
            self._dragging_slider = False
            _save_config(self)

    def _on_motion(self, event):
        self._pointer_inside = True
        over = False
        if self._slider_box:
            x1s, y1s, x2s, y2s = self._slider_box
            if (x1s - 6) <= event.x <= (x2s + 6) and y1s <= event.y <= y2s:
                over = True
        if not over:
            for (hx1, hy1, hx2, hy2, _) in self._hitboxes:
                if hx1 <= event.x <= hx2 and hy1 <= event.y <= hy2:
                    over = True
                    break
        cur = "hand2" if over else ""
        if self.canvas.cget("cursor") != cur:
            self.canvas.configure(cursor=cur)

    def _on_wheel(self, event):
        if self._quota_max_scroll > 0 and self._quota_vp_box:
            qx1, qy1, qx2, qy2 = self._quota_vp_box
            if qx1 <= event.x <= qx2 and qy1 <= event.y <= qy2:
                self._on_quota_wheel(event)
                return
        if self._content_h <= self._canvas_h:
            return
        delta = -int(event.delta / 40)
        self._scroll_y = max(0, min(
            self._scroll_y + delta,
            max(0, self._content_h - self._canvas_h),
        ))
        self._render()

    def _on_quota_wheel(self, event):
        if self._quota_max_scroll <= 0 or self._quota_total_h <= 0:
            return
        step = -int(round(event.delta * 0.4))
        if step == 0 and event.delta != 0:
            step = -4 if event.delta > 0 else 4
        self._quota_scroll_y = max(0, min(self._quota_max_scroll, self._quota_scroll_y + step))
        self._q_canvas.yview_moveto(self._quota_scroll_y / float(max(1, self._quota_total_h)))
        self._draw_quota_sb_thumb()

    def _on_q_click(self, event):
        self._engaged = True
        try:
            self._panel.focus_force()
        except Exception:
            pass
        cx = self._q_canvas.canvasx(event.x)
        cy = self._q_canvas.canvasy(event.y)
        for (hx1, hy1, hx2, hy2, action) in self._q_hitboxes:
            if hx1 <= cx <= hx2 and hy1 <= cy <= hy2:
                try:
                    action()
                except Exception:
                    pass
                return

    def _on_q_motion(self, event):
        self._pointer_inside = True
        cx = self._q_canvas.canvasx(event.x)
        cy = self._q_canvas.canvasy(event.y)
        over = False
        for (hx1, hy1, hx2, hy2, _) in self._q_hitboxes:
            if hx1 <= cx <= hx2 and hy1 <= cy <= hy2:
                over = True
                break
        cur = "hand2" if over else ""
        if self._q_canvas.cget("cursor") != cur:
            self._q_canvas.configure(cursor=cur)

    def _update_slider(self, mx):
        if not self._slider_box:
            return
        x1s, _, x2s, _ = self._slider_box
        frac = max(0.0, min(1.0, (mx - x1s) / max(1, x2s - x1s)))
        self.opacity = round(0.60 + frac * 0.40, 2)
        try:
            self._panel.attributes("-alpha", self.opacity)
        except Exception:
            pass
        self._render()

    # -----------------------------------------------------------------------
    # System tray
    # -----------------------------------------------------------------------
    def _start_tray(self):
        if not _HAS_PYSTRAY:
            return
        def _build():
            try:
                img = create_tray_image(64)
                menu = pystray.Menu(
                    pystray.MenuItem("Toggle (Alt+Shift+N)", lambda i, it: self._cmd_queue.put("toggle"), default=True),
                    pystray.MenuItem("Generate Password", lambda i, it: self._cmd_queue.put("gen_pass")),
                    pystray.MenuItem("Sync Quota", lambda i, it: self._cmd_queue.put("sync_quota")),
                    pystray.MenuItem("Rescan Devices", lambda i, it: self._cmd_queue.put("rescan_devs")),
                    pystray.MenuItem(
                        "Start with Windows",
                        lambda i, it: self._cmd_queue.put("autostart"),
                        checked=lambda it: self.autostart,
                    ),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Quit", lambda i, it: self._cmd_queue.put("quit")),
                )
                self._tray_icon = pystray.Icon("Nochi", img, "Nochi (Alt+Shift+N)", menu)
                self._tray_icon.run()
            except Exception as ex:
                log_line(f"tray err: {ex}")
        threading.Thread(target=_build, daemon=True).start()

    def _toggle_autostart(self, item):
        self.autostart = not self.autostart
        set_autostart(self.autostart)
        _save_config(self)
        if self._is_open:
            self._render()

    # -----------------------------------------------------------------------
    # Quit
    # -----------------------------------------------------------------------
    def _quit(self):
        if not self._alive:
            return
        self._alive = False
        self._stop_hotkey = True
        self._stop_devwatch = True
        self._batt_wake_evt.set()
        self._cancel_clip_clear_timer()
        self._clip_secret_digest = None
        try:
            clear_codex_ram_tokens()
        except Exception:
            pass
        if self._quota_subset_job is not None:
            try:
                self.root.after_cancel(self._quota_subset_job)
            except Exception:
                pass
            self._quota_subset_job = None
        with self._devwatch_timer_lock:
            if self._devwatch_timer is not None:
                try:
                    self._devwatch_timer.cancel()
                except Exception:
                    pass
                self._devwatch_timer = None
        if hasattr(self.batt_mon, "stop"):
            try:
                self.batt_mon.stop()
            except Exception:
                pass
        hk_tid = self._hotkey_tid
        if hk_tid:
            try:
                u32.PostThreadMessageW(hk_tid, 0x0012, 0, 0)
            except Exception:
                pass
        dw_tid = self._devwatch_tid
        if dw_tid:
            try:
                u32.PostThreadMessageW(dw_tid, 0x0012, 0, 0)
            except Exception:
                pass
        if self._hotkey_thread is not None and self._hotkey_thread.is_alive():
            try:
                self._hotkey_thread.join(timeout=0.5)
            except Exception:
                pass
        if self._devwatch_thread is not None and self._devwatch_thread.is_alive():
            try:
                self._devwatch_thread.join(timeout=1.0)
            except Exception:
                pass
        if self._batt_thread is not None and self._batt_thread.is_alive():
            try:
                self._batt_thread.join(timeout=0.5)
            except Exception:
                pass
        try:
            self.nochi_mgr.destroy()
        except Exception:
            pass
        try:
            if self._tray_icon:
                self._tray_icon.stop()
        except Exception:
            pass
        try:
            if getattr(self, "_q_canvas", None) is not None:
                self._q_canvas.destroy()
        except Exception:
            pass
        try:
            self._panel.destroy()
        except Exception:
            pass
        self._font_obj_cache.clear()
        self._text_w_cache.clear()
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass
        for _cname in ("_RING_CACHE", "_RRECT_CACHE", "_BTN_IMG_CACHE", "_DOT_CACHE", "_LED_CACHE", "_NOCHI_CACHE", "_NOCHI_RGBA_CACHE", "_PIL_FONT_CACHE", "_AGY_LOGO_CACHE", "_CODEX_LOGO_CACHE", "_CLAUDE_LOGO_CACHE"):
            _cd = getattr(nochi_ui, _cname, None)
            if isinstance(_cd, dict):
                _cd.clear()
        if winmm:
            try:
                winmm.timeEndPeriod(1)
            except Exception:
                pass
        log_line("Nochi exited cleanly")

    # -----------------------------------------------------------------------
    # Run
    # -----------------------------------------------------------------------
    def run(self):
        self.root.mainloop()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    if "--autostart" in sys.argv:
        time.sleep(1.2)
    result = acquire_single_instance(SINGLETON_MUTEX_BASE, TOGGLE_EVENT_BASE)
    if result is None:
        return

    mutex, evt = result
    try:
        app = NochiApp(toggle_evt=evt)
        app.run()
    except Exception:
        log_line("FATAL:\n" + traceback.format_exc())
    finally:
        try:
            if evt:
                k32.CloseHandle(evt)
        except Exception:
            pass
        try:
            if mutex:
                k32.CloseHandle(mutex)
        except Exception:
            pass


if __name__ == "__main__":
    main()
