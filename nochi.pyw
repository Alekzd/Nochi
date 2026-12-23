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
    _BUNDLE_DIR = getattr(sys, "_MEIPASS", _APP_DIR)
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))
    _BUNDLE_DIR = _APP_DIR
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

try:
    from nochi_monitors import MediaMonitor
except ImportError:
    MediaMonitor = None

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
    from nochi_monitors import fmt_tokens_short
except ImportError:
    def fmt_tokens_short(n):
        v = max(0, int(n or 0))
        if v >= 1_000_000:
            return "%.1fM" % (v / 1_000_000.0)
        if v >= 1_000:
            return "%dK" % int(round(v / 1000.0))
        return str(v)

try:
    from nochi_ui import get_claude_logo_photo
except ImportError:
    get_claude_logo_photo = None

try:
    from nochi_ui import get_opencode_logo_photo
except ImportError:
    get_opencode_logo_photo = None

try:
    from nochi_ui import get_album_art_photo
except ImportError:
    get_album_art_photo = None

try:
    from nochi_ui import get_media_glyph_photo
except ImportError:
    get_media_glyph_photo = None

_ISLAND_TOP_GAP = getattr(nochi_ui, "_ISLAND_TOP_GAP", 8)
_UI_APPLY_ISLAND_REGION = getattr(nochi_ui, "apply_island_region", None)


def apply_island_region(hwnd, w, h, radius=14, redraw=True, left_x=0):
    """Clip window to floating 4-corner rounded Dynamic Island (fallback to top-flush)."""
    fn = getattr(nochi_ui, "apply_island_region", _UI_APPLY_ISLAND_REGION)
    if callable(fn):
        return fn(hwnd, w, h, radius=radius, redraw=redraw, left_x=left_x)
    return apply_top_flush_region(
        hwnd, w, h, bottom_radius=radius,
        set_dwm=False, redraw=redraw, left_x=left_x,
    )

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
_DWM_PANEL_R        = 14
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
_TAB_ORDER             = ("media", "home", "cfg")
_WING_GAP              = 8
_MEDIA_WING_W          = 350
_BROWSER_BRIDGE_FILES  = ("manifest.json", "background.js", "content.js")
_CFG_WING_W            = 400
_DEFAULT_MEDIA_DATA    = {
    "has_media": False,
    "smtc_available": False,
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
    "muted": False,
    "vol_available": False,
}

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
        "show_media": True,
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
            for bk in ("hover_open", "all_monitors", "pinned", "autostart", "auto_hide", "show_pass", "show_media"):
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
            "show_media": bool(getattr(app, "show_media", True)),
        })
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Companion Side Wing (Left MEDIA / Right CFG pop-out window)
# ---------------------------------------------------------------------------
class _SideWing:
    """Independent floating companion wing sliding out from Main Dynamic Island."""

    def __init__(self, app, side):
        self.app = app
        self.side = side
        self.win = tk.Toplevel(app.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=app.pal["bg"])
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.05)
        self.win.report_callback_exception = app._on_tk_error
        self.win.bind("<Escape>", app._on_escape)

        self.canvas = tk.Canvas(
            self.win, bg=app.pal["bg"], bd=0, highlightthickness=0
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", lambda e, s=side: app._on_wing_click(s, e))
        self.canvas.bind("<B1-Motion>", lambda e, s=side: app._on_wing_drag(s, e))
        self.canvas.bind("<ButtonRelease-1>", lambda e, s=side: app._on_wing_release(s, e))
        self.canvas.bind("<Motion>", lambda e, s=side: app._on_wing_motion(s, e))
        if side == "media":
            self.canvas.bind("<MouseWheel>", app._on_media_wing_wheel)
            self.win.bind("<Prior>", lambda e: app._scroll_media_list(-1, page=True))
            self.win.bind("<Next>", lambda e: app._scroll_media_list(1, page=True))
        else:
            self.canvas.bind("<MouseWheel>", app._on_wing_wheel)

        self.hwnd = None
        self.photo_refs = []
        self.hitboxes = []
        self.slider_box = None
        self.vol_slider_box = None
        self.seek_slider_box = None
        self.app_vol_sliders = []
        self.width = _MEDIA_WING_W if side == "media" else _CFG_WING_W
        self.height = 240
        self.x = 0
        self.y = 0
        self.anim_id = None
        self.anim_busy = False
        self.timer_active = False
        self.visible = False

    def is_alive(self):
        try:
            return bool(self.win is not None and self.win.winfo_exists())
        except Exception:
            return False

    def ensure_hwnd(self):
        if not self.is_alive():
            self.hwnd = None
            return None
        if not self.hwnd:
            try:
                self.win.update_idletasks()
                self.hwnd = get_top_hwnd(self.win)
                if self.hwnd:
                    apply_toolwindow_style(self.hwnd)
            except Exception:
                self.hwnd = None
        return self.hwnd

    def destroy(self):
        self.visible = False
        self.photo_refs = []
        self.hitboxes = []
        self.slider_box = None
        self.vol_slider_box = None
        self.seek_slider_box = None
        self.app_vol_sliders = []
        try:
            self.win.destroy()
        except Exception:
            pass
        self.hwnd = None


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
        self.show_media    = cfg["show_media"]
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
        self.media_mon = None
        _media_cls = MediaMonitor or getattr(nochi_monitors, "MediaMonitor", None)
        if callable(_media_cls):
            try:
                self.media_mon = _media_cls()
            except Exception as ex:
                log_line(f"media_mon init err: {ex}")
                self.media_mon = None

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
        self._panel.bind("<Escape>", self._on_escape)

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
        self.active_tab = "home"
        self._slide_anim_id = None
        self._slide_busy = False
        self._slide_timer_active = False
        self._wing_open = {"media": False, "cfg": False}
        self._wings = {
            "media": _SideWing(self, "media"),
            "cfg": _SideWing(self, "cfg"),
        }
        self._drag_wing = None
        self._cfg_open_dd = None
        self._media_data = dict(_DEFAULT_MEDIA_DATA)
        self._media_list_scope = None
        self._media_list_kind = "queue"
        self._media_list_offsets = {"queue": 0, "suggestions": 0}
        self._media_list_view = None
        self._media_busy = False
        self._media_queue = queue.Queue()
        self._media_poll_job = None
        self._media_eq_phase = 0
        self._media_eq_job = None
        self._queue_thumb_bytes = {}
        self._queue_thumb_inflight = set()
        self._bridge_setup_msg = ""
        self._bridge_setup_until = 0.0
        self._vol_slider_box = None
        self._seek_slider_box = None
        self._app_vol_sliders = []
        self._drag_app_slider = None
        self._app_vol_drag_last_ts = 0.0
        self._drag_target = None
        self._vol_drag_last_ts = 0.0
        self._seek_drag_frac = None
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
        for _w_init in self._wings.values():
            _w_init.ensure_hwnd()

        # Tray
        self._tray_icon = None
        self._start_tray()

        # Hotkey thread
        self._start_hotkey_thread()

        # Schedule polling loops
        self.root.after(50,   self._poll_command_queue)
        self.root.after(200,  self._poll_sys_tick)
        self.root.after(400,  self._poll_agents_tick)
        self._media_poll_job = self.root.after(500, self._poll_media_tick)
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
    # Tab & Side-Wing compatibility property + Nochi bar sync helper
    # -----------------------------------------------------------------------
    @property
    def _settings_open(self):
        return bool(self._wing_open.get("cfg")) or self.active_tab == "cfg"

    @_settings_open.setter
    def _settings_open(self, val):
        want = bool(val)
        if want:
            if self._is_open and self._wing_geometry("cfg")["can_pop"]:
                self.active_tab = "home"
                self._set_wing_open("cfg", True, animate=False)
            else:
                self._hide_wing_immediate("cfg")
                self.active_tab = "cfg"
        else:
            if self._wing_open.get("cfg") or self._wings["cfg"].visible:
                self._set_wing_open("cfg", False, animate=False)
            if self.active_tab == "cfg":
                self.active_tab = "home"

    def _update_nochi_bar(self):
        media_playing = bool(
            self.show_media and (self._media_data or {}).get("status") == "playing"
        )
        try:
            self.nochi_mgr.update_data(
                self.sys_data, self.agents_data,
                self.devices_data, self._pulse_phase,
                media_playing=media_playing,
                media_phase=self._media_eq_phase,
            )
        except TypeError:
            try:
                self.nochi_mgr.update_data(
                    self.sys_data, self.agents_data,
                    self.devices_data, self._pulse_phase,
                    media_playing=media_playing,
                )
            except TypeError:
                self.nochi_mgr.update_data(
                    self.sys_data, self.agents_data,
                    self.devices_data, self._pulse_phase,
                )
        if media_playing and not self._is_open and not self._animating:
            if self._media_eq_job is None and self._alive:
                # 66ms = exact 4-frame cadence on 60Hz displays (15fps, zero judder)
                self._media_eq_job = self.root.after(66, self._media_eq_tick)
        elif self._media_eq_job is not None:
            try:
                self.root.after_cancel(self._media_eq_job)
            except Exception:
                pass
            self._media_eq_job = None

    def _fetch_queue_thumb_async(self, url):
        if not url or url in self._queue_thumb_bytes or url in self._queue_thumb_inflight:
            return
        try:
            from urllib.parse import urlparse
            host = (urlparse(url).hostname or "").lower()
        except Exception:
            return
        allowed_hosts = (
            "i.ytimg.com", "i9.ytimg.com", "yt3.ggpht.com",
            "lh3.googleusercontent.com", "i.scdn.co",
            "i1.sndcdn.com", "i2.sndcdn.com", "i3.sndcdn.com", "i4.sndcdn.com",
        )
        if host not in allowed_hosts and not host.endswith(".sndcdn.com") and not host.endswith(".ytimg.com"):
            return
        self._queue_thumb_inflight.add(url)

        def _worker():
            data = b""
            try:
                import urllib.request
                req = urllib.request.Request(url, headers={"User-Agent": "Nochi/1.0"})
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    data = resp.read(256 * 1024)
            except Exception:
                data = b""

            def _apply():
                self._queue_thumb_inflight.discard(url)
                if len(self._queue_thumb_bytes) > 64:
                    self._queue_thumb_bytes.clear()
                self._queue_thumb_bytes[url] = data
                if data and self._alive and self._is_open and not self._animating:
                    if self._wing_open.get("media"):
                        try:
                            self._render_wing("media")
                        except Exception:
                            pass
                    elif self.active_tab == "media":
                        try:
                            self._render()
                        except Exception:
                            pass

            try:
                if self._alive:
                    self.root.after(0, _apply)
            except Exception:
                self._queue_thumb_inflight.discard(url)

        threading.Thread(target=_worker, daemon=True, name="NochiQThumb").start()

    def _media_eq_tick(self):
        self._media_eq_job = None
        if not self._alive or self._is_open or self._animating:
            return
        media_playing = bool(
            self.show_media and (self._media_data or {}).get("status") == "playing"
        )
        if not media_playing:
            return
        self._media_eq_phase = (self._media_eq_phase + 1) % 24
        self._update_nochi_bar()

    def _on_escape(self, _event=None):
        if not self._is_open or self._animating:
            return
        any_wing = bool(self._wing_open.get("media") or self._wing_open.get("cfg"))
        if any_wing:
            for side in ("media", "cfg"):
                if self._wing_open.get(side):
                    self._set_wing_open(side, False, animate=True)
            return
        if self.active_tab in ("cfg", "media"):
            self._switch_tab("home", animate=True)
        else:
            self.collapse_to_nochi()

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

        # Starting rect from resting Dynamic Island bar
        nx, ny, nw, nh = self.nochi_mgr.get_nochi_rect(mon_dict)

        # Pre-render ONCE at exact target dimensions before showing
        if self.active_tab == "media" and not self.show_media:
            self.active_tab = "home"
        win11 = is_win11()
        target_w = max(480, min(self.panel_w, mr - ml - 40))
        target_x = ml + (mr - ml - target_w) // 2
        top_inset = 0
        self._panel_top_inset = 0
        self._canvas_w = target_w
        self._scroll_y = 0
        self._render()
        win_y    = mt + _ISLAND_TOP_GAP
        max_h    = max(120, wb - (mt + _ISLAND_TOP_GAP) - 16)
        vis_h    = max(120, min(max(0, self._content_h), max_h))
        target_h = vis_h
        win_h    = target_h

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
        r_start = max(12, nh // 2)
        r_end   = 12

        def _on_expand_frame(progress):
            ew, eh, ea, er = eval_expand(progress)
            cur_w = max(nw, min(target_w, int(round(nw + (target_w - nw) * ew))))
            cur_h = max(nh, min(target_h, int(round(nh + (target_h - nh) * eh))))
            cur_a = int(max(12, min(255, (a_start + (a_end - a_start) * ea) * 255)))
            cur_r = max(12, min(24, int(round(r_start + (r_end - r_start) * er))))
            left_clip = max(0, (target_w - cur_w) // 2)
            apply_island_region(
                hwnd, cur_w, cur_h, radius=cur_r,
                redraw=False, left_x=left_clip,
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
                apply_island_region(
                    hwnd, target_w, win_h, radius=14,
                    redraw=True,
                )
        self.canvas.config(scrollregion=(0, 0, target_w, max(self._content_h, win_h)))
        if self._dirty_while_anim:
            do_fit = self._fit_while_anim
            self._dirty_while_anim = False
            self._fit_while_anim = False
            self._render()
            if do_fit:
                self._fit_panel_size()
        if self.active_tab == "media" and self.show_media:
            self._trigger_media_poll_soon(60)
        log_line(f"expand_from_nochi done x={target_x} y={win_y} w={target_w} h={win_h} inset={top_inset}")

    def _apply_window_height(self, tw, th, tx=None, win_y=None, apply_rgn=True):
        """Smoothly update panel window height during Dynamic Island transitions."""
        self._canvas_h = th
        try:
            self.canvas.config(width=tw, height=th)
            if tx is not None and win_y is not None:
                self._panel.geometry(f"{tw}x{th}+{tx}+{win_y}")
                if self._panel_hwnd:
                    u32.SetWindowPos(
                        self._panel_hwnd, HWND_TOPMOST,
                        tx, win_y, tw, th,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
                    if apply_rgn and not is_win11():
                        apply_island_region(
                            self._panel_hwnd, tw, th, radius=14,
                            redraw=True,
                        )
            else:
                self._panel.geometry(f"{tw}x{th}")
        except Exception:
            pass

    def _release_slide_timer(self):
        if self._slide_timer_active:
            self._slide_timer_active = False
            if winmm:
                try:
                    winmm.timeEndPeriod(1)
                except Exception:
                    pass

    def _cancel_slide(self):
        if self._slide_anim_id is not None:
            try:
                self.root.after_cancel(self._slide_anim_id)
            except Exception:
                pass
            self._slide_anim_id = None
        self._slide_busy = False
        self._release_slide_timer()

    # -----------------------------------------------------------------------
    # Companion Side Pop-Out Wings (Left MEDIA Wing + Right CFG Wing)
    # -----------------------------------------------------------------------
    def _release_wing_timer(self, wing):
        if wing.timer_active:
            wing.timer_active = False
            if winmm:
                try:
                    winmm.timeEndPeriod(1)
                except Exception:
                    pass

    def _cancel_wing_anim(self, side):
        wing = self._wings.get(side)
        if wing is None:
            return
        if wing.anim_id is not None:
            try:
                self.root.after_cancel(wing.anim_id)
            except Exception:
                pass
            wing.anim_id = None
        wing.anim_busy = False
        self._release_wing_timer(wing)

    def _any_wing_animating(self):
        return any(w.anim_busy for w in self._wings.values())

    def _apply_wing_dwm(self, wing):
        whwnd = wing.ensure_hwnd()
        if not whwnd:
            return
        try:
            apply_toolwindow_style(whwnd)
            if is_win11():
                u32.SetWindowRgn(whwnd, 0, True)
                apply_win11_dwm(
                    whwnd,
                    border_hex=self.pal["border"],
                    rounded=True,
                    corner_pref=2,
                )
            else:
                apply_island_region(
                    whwnd, wing.width, wing.height, radius=14,
                    redraw=True,
                )
        except Exception:
            pass

    def _wing_geometry(self, side):
        """Compute floating geometry for left MEDIA wing or right CFG wing."""
        if not self._active_mon:
            def_w = _MEDIA_WING_W if side == "media" else _CFG_WING_W
            return {
                "can_pop": False,
                "wing_w": def_w,
                "x_open": 0,
                "x_start": 0,
                "win_y": _ISLAND_TOP_GAP,
                "max_h": 760,
                "main_x": 0,
                "main_w": max(480, int(self._canvas_w)),
            }
        ml, mt, mr, _ = self._active_mon["monitor"]
        _, _, _, wb = self._active_mon["work"]
        main_w = max(480, min(self.panel_w, mr - ml - 40))
        main_x = ml + (mr - ml - main_w) // 2
        win_y = mt + _ISLAND_TOP_GAP
        max_h = max(120, wb - win_y - 16)
        if side == "media":
            left_room = (main_x - ml) - _WING_GAP
            can_pop = (left_room >= 308)
            wing_w = min(_MEDIA_WING_W, max(300, left_room - 8)) if can_pop else _MEDIA_WING_W
            x_open = main_x - _WING_GAP - wing_w
            x_start = main_x
        else:
            right_room = (mr - (main_x + main_w)) - _WING_GAP
            can_pop = (right_room >= 348)
            wing_w = min(_CFG_WING_W, max(340, right_room - 8)) if can_pop else _CFG_WING_W
            x_open = main_x + main_w + _WING_GAP
            x_start = main_x + main_w - wing_w
        main_h = max(240, min(int(self._canvas_h), int(max_h)))
        return {
            "can_pop": can_pop,
            "wing_w": int(wing_w),
            "x_open": int(x_open),
            "x_start": int(x_start),
            "win_y": int(win_y),
            "max_h": int(max_h),
            "main_x": int(main_x),
            "main_w": int(main_w),
            "main_h": int(main_h),
        }

    def _hide_wing_immediate(self, side):
        self._cancel_wing_anim(side)
        self._wing_open[side] = False
        wing = self._wings.get(side)
        if wing is None:
            return
        wing.visible = False
        try:
            wing.win.withdraw()
        except Exception:
            pass

    def _hide_all_wings_immediate(self):
        for side in ("media", "cfg"):
            self._hide_wing_immediate(side)

    def _render_media_wing_content(self, W, pad, max_h):
        return self._render_media_page(
            8, W, pad, ox=0, page_tag="wing_media", register_hb=True, is_wing=True, max_h=max_h,
        )

    def _render_cfg_wing_content(self, W, pad):
        return self._render_cfg_page(
            8, W, pad, ox=0, page_tag="wing_cfg", register_hb=True, is_wing=True,
        )

    def _ensure_wing(self, side):
        if side not in ("media", "cfg") or not self._alive:
            return None
        wing = self._wings.get(side)
        if wing is not None and wing.is_alive():
            return wing
        try:
            if wing is not None:
                self._release_wing_timer(wing)
            wing = _SideWing(self, side)
            self._wings[side] = wing
            return wing
        except Exception:
            return None

    def _render_wing(self, side, width=None, max_h=None):
        """Render companion wing canvas and return fitted pixel height."""
        if not self._alive:
            return 0
        wing = self._ensure_wing(side)
        if wing is None:
            return 0
        g = self._wing_geometry(side)
        W = int(width if width is not None else g["wing_w"])
        mh = int(max_h if max_h is not None else g["max_h"])
        pad = 10
        p = self.pal
        prev_h = wing.height

        orig_canvas = self.canvas
        orig_refs = self._photo_refs
        orig_hbs = self._hitboxes
        orig_sldr = self._slider_box
        orig_vol = self._vol_slider_box
        orig_seek = self._seek_slider_box
        orig_app_vols = self._app_vol_sliders

        wing.photo_refs = []
        wing.hitboxes = []
        wing.slider_box = None
        wing.vol_slider_box = None
        wing.seek_slider_box = None
        wing.app_vol_sliders = []

        self.canvas = wing.canvas
        self._photo_refs = wing.photo_refs
        self._hitboxes = wing.hitboxes
        self._slider_box = None
        self._vol_slider_box = None
        self._seek_slider_box = None
        self._app_vol_sliders = []
        try:
            wing.win.configure(bg=p["bg"])
            wing.canvas.configure(bg=p["bg"])
            wing.canvas.delete("all")
            if side == "media":
                end_y = self._render_media_wing_content(W, pad, mh)
            else:
                end_y = self._render_cfg_wing_content(W, pad)
            target_h = int(end_y)
            if side == "cfg":
                target_h = max(target_h, int(g.get("main_h", self._canvas_h)))
            wing_h = max(120, min(target_h, mh))
            wing.width = W
            wing.height = wing_h
            wing.canvas.config(width=W, height=wing_h)
            scroll_h = max(wing_h, int(end_y))
            wing.canvas.config(scrollregion=(0, 0, W, scroll_h))
            bg_rect = wing.canvas.create_rectangle(0, 0, W, scroll_h, fill=p["bg"], outline="")
            wing.canvas.tag_lower(bg_rect)
            wing.slider_box = self._slider_box
            wing.vol_slider_box = self._vol_slider_box
            wing.seek_slider_box = self._seek_slider_box
            wing.app_vol_sliders = list(self._app_vol_sliders)
        finally:
            self.canvas = orig_canvas
            self._photo_refs = orig_refs
            self._hitboxes = orig_hbs
            self._slider_box = orig_sldr
            self._vol_slider_box = orig_vol
            self._seek_slider_box = orig_seek
            self._app_vol_sliders = orig_app_vols

        if wing.visible and not wing.anim_busy and wing.height != prev_h:
            try:
                wing.win.geometry(f"{wing.width}x{wing.height}{wing.x:+d}{wing.y:+d}")
                whwnd = wing.ensure_hwnd()
                if whwnd:
                    z_after = self._panel_hwnd if self._panel_hwnd else HWND_TOPMOST
                    u32.SetWindowPos(
                        whwnd, z_after, wing.x, wing.y, wing.width, wing.height,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
                    if not is_win11():
                        apply_island_region(whwnd, wing.width, wing.height, radius=14, redraw=True)
            except Exception:
                pass
        return wing.height

    def _render_all_open(self):
        """Re-render Main Dynamic Island and any open companion wings in sync."""
        self._render()
        for side in ("media", "cfg"):
            if self._wing_open.get(side):
                self._render_wing(side)

    def _reposition_open_wings(self):
        """Keep open companion wings anchored 10px outside main island after width/layout changes."""
        if not self._is_open or self._animating:
            return
        z_after = self._panel_hwnd if self._panel_hwnd else HWND_TOPMOST
        for side in ("media", "cfg"):
            if not self._wing_open.get(side):
                continue
            wing = self._ensure_wing(side)
            if wing is None:
                continue
            g = self._wing_geometry(side)
            if not g["can_pop"]:
                self._hide_wing_immediate(side)
                if self.active_tab == "home":
                    self.active_tab = side
                    self._render()
                continue
            self._cancel_wing_anim(side)
            wing_h = self._render_wing(side, width=g["wing_w"], max_h=g["max_h"])
            wing.width = g["wing_w"]
            wing.height = wing_h
            wing.x = g["x_open"]
            wing.y = g["win_y"]
            wing.visible = True
            try:
                wing.win.geometry(f"{wing.width}x{wing.height}{wing.x:+d}{wing.y:+d}")
                whwnd = wing.ensure_hwnd()
                self._apply_wing_dwm(wing)
                if whwnd:
                    u32.SetWindowPos(
                        whwnd, z_after, wing.x, wing.y, wing.width, wing.height,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
                    u32.SetLayeredWindowAttributes(
                        whwnd, 0, int(max(12, min(255, round(self.opacity * 255)))), 0x02,
                    )
                wing.win.attributes("-alpha", self.opacity)
            except Exception:
                pass

    def _set_wing_open(self, side, want_open, animate=True):
        """Slide a companion wing out from behind the Dynamic Island edge, or slide it back in."""
        if side not in ("media", "cfg"):
            return
        if side == "media" and want_open and not self.show_media:
            return
        wing = self._ensure_wing(side) if want_open else self._wings.get(side)
        if wing is None:
            return
        g = self._wing_geometry(side)

        if want_open and not g["can_pop"]:
            # Narrow screen fallback: switch tab inside main panel without clipping off-screen
            self._hide_wing_immediate(side)
            self._switch_tab(side, animate=animate)
            return

        if not want_open:
            if not self._wing_open.get(side) and not wing.visible:
                if self.active_tab == side:
                    self._switch_tab("home", animate=animate)
                return
            self._cancel_wing_anim(side)
            self._wing_open[side] = False
            if self._is_open and not self._animating and not self._slide_busy:
                self._render()
            if (
                not animate
                or not wing.visible
                or not self._is_open
                or self._animating
                or not self._alive
            ):
                self._hide_wing_immediate(side)
                return

            style = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
            eval_collapse = style["eval_collapse"]
            dur_map = {
                "fluid_spring": 0.16,
                "prom_silk": 0.15,
                "m3_expressive": 0.17,
                "hyper_crisp": 0.13,
            }
            dur = dur_map.get(self.anim_style, 0.16)
            from_x = int(wing.x)
            to_x = int(g["x_start"])
            win_y = int(wing.y)
            wing_w = int(wing.width)
            wing_h = int(wing.height)
            whwnd = wing.ensure_hwnd()
            z_after = self._panel_hwnd if self._panel_hwnd else HWND_TOPMOST
            a_start = self.opacity

            wing.anim_busy = True
            if winmm and not wing.timer_active:
                try:
                    winmm.timeBeginPeriod(1)
                    wing.timer_active = True
                except Exception:
                    wing.timer_active = False

            def _apply_close_frame(prog):
                ew, _, ea, _ = eval_collapse(prog)
                cur_x = int(round(from_x + (to_x - from_x) * ew))
                cur_a = int(max(0, min(255, round(a_start * (1.0 - ea) * 255))))
                wing.x = cur_x
                if whwnd:
                    u32.SetWindowPos(
                        whwnd, z_after, cur_x, win_y, wing_w, wing_h,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
                    u32.SetLayeredWindowAttributes(whwnd, 0, cur_a, 0x02)

            def _finish_close():
                wing.anim_id = None
                wing.anim_busy = False
                self._release_wing_timer(wing)
                wing.visible = False
                try:
                    wing.win.withdraw()
                except Exception:
                    pass

            t_start = time.perf_counter()
            try:
                _apply_close_frame(0.0)
            except Exception:
                pass

            def _step_close():
                wing.anim_id = None
                if not self._alive or not self._is_open or not wing.anim_busy:
                    _finish_close()
                    return
                try:
                    elapsed = time.perf_counter() - t_start
                    prog = 1.0 if dur <= 0 else min(1.0, max(0.0, elapsed / dur))
                    _apply_close_frame(prog)
                    if prog >= 1.0:
                        _finish_close()
                        return
                    wing.anim_id = self.root.after(8, _step_close)
                except Exception:
                    _finish_close()

            if dur <= 0:
                _finish_close()
            else:
                wing.anim_id = self.root.after(8, _step_close)
            return

        # want_open == True and g["can_pop"] == True
        tab_was_non_home = (self.active_tab != "home")
        if tab_was_non_home:
            self.active_tab = "home"
            self._scroll_y = 0
        self._cancel_wing_anim(side)
        self._wing_open[side] = True
        if self._is_open and not self._animating and not self._slide_busy:
            self._render()
            if tab_was_non_home:
                self._fit_panel_size()

        wing_w = int(g["wing_w"])
        win_y = int(g["win_y"])
        x_start = int(g["x_start"])
        x_open = int(g["x_open"])
        wing_h = self._render_wing(side, width=wing_w, max_h=g["max_h"])
        wing.width = wing_w
        wing.height = wing_h
        wing.y = win_y
        z_after = self._panel_hwnd if self._panel_hwnd else HWND_TOPMOST

        if (
            not animate
            or not self._is_open
            or self._animating
            or not self._alive
        ):
            wing.x = x_open
            if self._is_open and self._alive:
                wing.visible = True
                try:
                    wing.win.geometry(f"{wing_w}x{wing_h}{x_open:+d}{win_y:+d}")
                    wing.win.attributes("-alpha", 0.0)
                    wing.win.deiconify()
                    wing.win.attributes("-topmost", True)
                    wing.win.update_idletasks()
                    whwnd = wing.ensure_hwnd()
                    self._apply_wing_dwm(wing)
                    if whwnd:
                        u32.SetWindowPos(
                            whwnd, z_after, x_open, win_y, wing_w, wing_h,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW,
                        )
                        u32.SetLayeredWindowAttributes(
                            whwnd, 0, int(max(12, min(255, round(self.opacity * 255)))), 0x02,
                        )
                    wing.win.attributes("-alpha", self.opacity)
                except Exception:
                    pass
            if side == "media" and self.show_media:
                self._trigger_media_poll_soon(50)
            return

        style = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
        eval_expand = style["eval_expand"]
        dur_map = {
            "fluid_spring": 0.20,
            "prom_silk": 0.19,
            "m3_expressive": 0.21,
            "hyper_crisp": 0.16,
        }
        dur = dur_map.get(self.anim_style, 0.20)
        a_end = self.opacity
        a_start = min(a_end, 0.05)

        wing.x = x_start
        wing.visible = True
        wing.anim_busy = True
        if winmm and not wing.timer_active:
            try:
                winmm.timeBeginPeriod(1)
                wing.timer_active = True
            except Exception:
                wing.timer_active = False

        whwnd = None
        try:
            wing.win.geometry(f"{wing_w}x{wing_h}{x_start:+d}{win_y:+d}")
            wing.win.attributes("-alpha", 0.0)
            wing.win.deiconify()
            wing.win.attributes("-topmost", True)
            wing.win.update_idletasks()
            whwnd = wing.ensure_hwnd()
            self._apply_wing_dwm(wing)
            if whwnd:
                u32.SetWindowPos(
                    whwnd, z_after, x_start, win_y, wing_w, wing_h,
                    SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
                u32.SetLayeredWindowAttributes(
                    whwnd, 0, int(max(12, min(255, round(a_start * 255)))), 0x02,
                )
        except Exception:
            whwnd = wing.hwnd

        def _apply_open_frame(prog):
            ew, _, ea, _ = eval_expand(prog)
            cur_x = int(round(x_start + (x_open - x_start) * ew))
            cur_a = int(max(12, min(255, round((a_start + (a_end - a_start) * ea) * 255))))
            wing.x = cur_x
            if whwnd:
                u32.SetWindowPos(
                    whwnd, z_after, cur_x, win_y, wing_w, wing_h,
                    SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
                u32.SetLayeredWindowAttributes(whwnd, 0, cur_a, 0x02)

        def _finish_open():
            wing.anim_id = None
            wing.anim_busy = False
            self._release_wing_timer(wing)
            if not self._alive or not self._is_open or not self._wing_open.get(side):
                self._hide_wing_immediate(side)
                return
            wing.x = x_open
            try:
                wing.win.geometry(f"{wing_w}x{wing_h}{x_open:+d}{win_y:+d}")
                wing.win.attributes("-alpha", self.opacity)
                self._apply_wing_dwm(wing)
                if whwnd:
                    u32.SetWindowPos(
                        whwnd, z_after, x_open, win_y, wing_w, wing_h,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
                    u32.SetLayeredWindowAttributes(
                        whwnd, 0, int(max(12, min(255, round(self.opacity * 255)))), 0x02,
                    )
            except Exception:
                pass
            if side == "media" and self.show_media:
                self._trigger_media_poll_soon(50)

        t_start = time.perf_counter()
        try:
            _apply_open_frame(0.0)
        except Exception:
            pass

        def _step_open():
            wing.anim_id = None
            if not self._alive or not self._is_open or not wing.anim_busy:
                self._release_wing_timer(wing)
                wing.anim_busy = False
                return
            try:
                elapsed = time.perf_counter() - t_start
                prog = 1.0 if dur <= 0 else min(1.0, max(0.0, elapsed / dur))
                _apply_open_frame(prog)
                if prog >= 1.0:
                    _finish_open()
                    return
                wing.anim_id = self.root.after(8, _step_open)
            except Exception:
                _finish_open()

        if dur <= 0:
            _finish_open()
        else:
            wing.anim_id = self.root.after(8, _step_open)

    def _toggle_wing(self, side, animate=True):
        """Toggle left MEDIA wing or right CFG wing (falls back to in-panel tab on narrow monitors)."""
        if side not in ("media", "cfg"):
            return
        if side == "media" and not self.show_media:
            return
        is_currently_open = bool(self._wing_open.get(side) or self.active_tab == side)
        self._set_wing_open(side, not is_currently_open, animate=animate)

    def _close_all_wings_to_home(self, animate=True):
        """Close all open side wings and ensure main Dynamic Island displays HOME."""
        for side in ("media", "cfg"):
            if self._wing_open.get(side) or self._wings[side].visible:
                self._set_wing_open(side, False, animate=animate)
        if self.active_tab != "home":
            self._switch_tab("home", animate=animate)

    def _on_header_nav(self, direction):
        """Handle header [<] (-1) and [>] (+1) wing toggle buttons."""
        if int(direction) < 0:
            if self.show_media:
                self._toggle_wing("media", animate=True)
            else:
                self._toggle_wing("cfg", animate=True)
        else:
            self._toggle_wing("cfg", animate=True)

    def _is_point_in_active_ui(self, cx, cy):
        """Return True if cursor (cx, cy) lies inside main panel, resting bar, or any open wing + 10px bridge."""
        mon_top = self._active_mon["monitor"][1] if self._active_mon else None
        rc = get_hwnd_rect(self._panel_hwnd)
        if rc:
            xl, yt, xr, yb = rc
            top_guard = min(yt, mon_top) if mon_top is not None else (yt - _ISLAND_TOP_GAP)
            if xl - 6 <= cx <= xr + 6 and top_guard <= cy <= yb + 6:
                return True
        if self._active_mon:
            nx, ny, nw, nh = self.nochi_mgr.get_nochi_rect(self._active_mon)
            nochi_top = min(ny, mon_top) if mon_top is not None else (ny - _ISLAND_TOP_GAP)
            if nx - 6 <= cx <= nx + nw + 6 and nochi_top <= cy <= ny + nh + 6:
                return True
        for side in ("media", "cfg"):
            wing = self._wings.get(side)
            if wing is None or not (self._wing_open.get(side) or wing.visible):
                continue
            wrc = get_hwnd_rect(wing.hwnd) if wing.hwnd else None
            if wrc:
                wxl, wyt, wxr, wyb = wrc
            else:
                wxl, wyt, wxr, wyb = wing.x, wing.y, wing.x + wing.width, wing.y + wing.height
            w_top = min(wyt, mon_top) if mon_top is not None else (wyt - _ISLAND_TOP_GAP)
            if side == "media":
                bridge_r = rc[0] + 6 if rc else (wxr + _WING_GAP + 6)
                if wxl - 6 <= cx <= max(wxr + 6, bridge_r) and w_top <= cy <= wyb + 6:
                    return True
            else:
                bridge_l = rc[2] - 6 if rc else (wxl - _WING_GAP - 6)
                if min(wxl - 6, bridge_l) <= cx <= wxr + 6 and w_top <= cy <= wyb + 6:
                    return True
        return False

    def _cycle_tab(self, delta):
        """Cycle active tab forward/backward across enabled tabs."""
        tabs = _TAB_ORDER if self.show_media else ("home", "cfg")
        if not tabs:
            return
        cur = self.active_tab if self.active_tab in tabs else "home"
        next_tab = tabs[(tabs.index(cur) + int(delta)) % len(tabs)]
        self._switch_tab(next_tab, animate=True)

    def _switch_tab(self, target_tab, animate=True):
        """Dynamic Island Pop-Out Spring Morph transition between MEDIA / HOME / CFG."""
        if target_tab not in _TAB_ORDER:
            return
        if target_tab == "media" and not self.show_media:
            target_tab = "home"
        if target_tab == self.active_tab and not self._slide_busy:
            return

        # Cancel any in-flight pop-out animation cleanly (never overlap)
        if self._slide_busy or self._slide_anim_id is not None:
            self._cancel_slide()

        start_h = max(120, int(self._canvas_h))
        win11 = is_win11()

        # Set target tab immediately and render cleanly to compute exact target_h
        self.active_tab = target_tab
        self._scroll_y = 0
        self._panel_top_inset = 0

        target_x = None
        win_y = None
        if self._active_mon:
            ml_a, mt_a, mr_a, _ = self._active_mon["monitor"]
            _, _, _, wb_a = self._active_mon["work"]
            target_w = max(480, min(self.panel_w, mr_a - ml_a - 40))
            target_x = ml_a + (mr_a - ml_a - target_w) // 2
            win_y = mt_a + _ISLAND_TOP_GAP
            max_h = max(120, wb_a - (mt_a + _ISLAND_TOP_GAP) - 16)
        else:
            target_w = max(480, int(self._canvas_w))
            max_h = 760

        self._canvas_w = target_w
        self._render()
        target_h = max(120, min(max(0, int(self._content_h)), max_h))

        hwnd = self._panel_hwnd
        if (
            not animate
            or not self._is_open
            or self._animating
            or not self._alive
        ):
            if self._is_open and not self._animating:
                try:
                    self._panel.attributes("-alpha", self.opacity)
                except Exception:
                    pass
                self._fit_panel_size()
            if target_tab == "media" and self.show_media:
                self._trigger_media_poll_soon(50)
            return

        style = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
        eval_expand = style["eval_expand"]
        dur_map = {
            "fluid_spring": 0.19,
            "prom_silk": 0.18,
            "m3_expressive": 0.20,
            "hyper_crisp": 0.17,
        }
        dur = dur_map.get(self.anim_style, 0.19)

        w_start = max(320, target_w - 28)
        a_end = self.opacity
        a_start = min(a_end, max(0.72, a_end - 0.18))
        r_start = 18
        r_end = 12

        self._slide_busy = True
        if winmm and not self._slide_timer_active:
            try:
                winmm.timeBeginPeriod(1)
                self._slide_timer_active = True
            except Exception:
                self._slide_timer_active = False

        if hwnd and win11:
            apply_win11_dwm(hwnd, rounded=False, corner_pref=1)

        try:
            self.canvas.config(scrollregion=(0, 0, target_w, max(start_h, target_h, int(self._content_h))))
        except Exception:
            pass

        state = {"last_h": start_h}

        def _apply_pop_frame(prog):
            ew, eh, ea, er = eval_expand(prog)
            cur_w = max(w_start, min(target_w, int(round(w_start + (target_w - w_start) * ew))))
            cur_h = max(120, int(round(start_h + (target_h - start_h) * eh)))
            cur_a = int(max(12, min(255, round((a_start + (a_end - a_start) * ea) * 255))))
            cur_r = max(r_end, min(r_start, int(round(r_start + (r_end - r_start) * er))))
            left_clip = max(0, (target_w - cur_w) // 2)
            if cur_h != state["last_h"]:
                self._apply_window_height(target_w, cur_h, target_x, win_y, apply_rgn=False)
                state["last_h"] = cur_h
            if hwnd:
                apply_island_region(
                    hwnd, cur_w, cur_h, radius=cur_r,
                    redraw=False, left_x=left_clip,
                )
                u32.SetLayeredWindowAttributes(hwnd, 0, cur_a, 0x02)

        def _finish():
            self._slide_anim_id = None
            self._slide_busy = False
            self._release_slide_timer()
            if not self._alive:
                return
            self._scroll_y = 0
            self._dirty_while_anim = False
            self._fit_while_anim = False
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
                    apply_island_region(
                        hwnd, target_w, target_h, radius=14,
                        redraw=True,
                    )
            if self._is_open and not self._animating:
                self._fit_panel_size()
            if target_tab == "media" and self.show_media:
                self._trigger_media_poll_soon(50)

        t_start = time.perf_counter()
        try:
            _apply_pop_frame(0.0)
        except Exception:
            pass

        def _step():
            self._slide_anim_id = None
            if not self._alive or not self._is_open or not self._slide_busy:
                self._release_slide_timer()
                self._slide_busy = False
                return
            try:
                elapsed = time.perf_counter() - t_start
                prog = 1.0 if dur <= 0 else min(1.0, max(0.0, elapsed / dur))
                _apply_pop_frame(prog)
                if prog >= 1.0:
                    _finish()
                    return
                self._slide_anim_id = self.root.after(8, _step)
            except Exception:
                _finish()

        if dur <= 0:
            _finish()
        else:
            self._slide_anim_id = self.root.after(8, _step)

    def _fit_panel_size(self):
        """Re-center and resize expanded floating Dynamic Island after CFG/width/section changes."""
        if not self._is_open or self._animating or self._slide_busy or not self._active_mon:
            return
        win11 = is_win11()
        ml, mt, mr, mb = self._active_mon["monitor"]
        _, _, _, wb = self._active_mon["work"]
        tw = max(480, min(self.panel_w, mr - ml - 40))
        tx = ml + (mr - ml - tw) // 2
        inset_changed = (self._panel_top_inset != 0)
        self._panel_top_inset = 0
        if tw != self._canvas_w or inset_changed:
            self._canvas_w = tw
            self._render()
        win_y = mt + _ISLAND_TOP_GAP
        max_h = max(120, wb - (mt + _ISLAND_TOP_GAP) - 16)
        th = max(120, min(max(0, self._content_h), max_h))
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
                apply_island_region(
                    self._panel_hwnd, tw, th, radius=14,
                    redraw=True,
                )
        self._scroll_y = max(0, min(self._scroll_y, max(0, self._content_h - th)))
        self._render()
        self._reposition_open_wings()

    # -----------------------------------------------------------------------
    # 5. MORPH ANIMATION -- collapse
    # -----------------------------------------------------------------------
    def collapse_to_nochi(self):
        """VSync-locked morph back upward / inward to floating Dynamic Island bar."""
        if not self._is_open and not self._animating:
            return
        if self._animating:
            return
        self._hide_all_wings_immediate()
        if self._slide_busy or self._slide_anim_id is not None:
            self._cancel_slide()
        if self._anim_job:
            self.root.after_cancel(self._anim_job)
            self._anim_job = None

        mon_dict = self._active_mon
        if mon_dict is None:
            mons = get_all_monitors_full()
            mon_dict = mons[0] if mons else None

        self._dirty_while_anim = False
        self._fit_while_anim = False
        self._update_nochi_bar()
        nx, ny, nw, nh = self.nochi_mgr.get_nochi_rect(mon_dict)

        self._panel_top_inset = 0
        tw = max(480, self._canvas_w)
        th = max(120, self._canvas_h)
        end_h = nh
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
        r_start = 12
        r_end   = max(12, nh // 2)

        def _on_collapse_frame(progress):
            ew, eh, ea, er = eval_collapse(progress)
            w = max(nw, min(tw, int(round(tw + (nw - tw) * ew))))
            h = max(end_h, min(th, int(round(th + (end_h - th) * eh))))
            a = int(max(12, min(255, (a_start + (a_end - a_start) * ea) * 255)))
            r = max(12, min(24, int(round(r_start + (r_end - r_start) * er))))
            left_clip = max(0, (tw - w) // 2)
            apply_island_region(
                hwnd, w, h, radius=r,
                redraw=False, left_x=left_clip,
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
            self._update_nochi_bar()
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
                elif cmd == "media_refresh_soon":
                    self._trigger_media_poll_soon(120)
                elif cmd == "quit":
                    self._quit()
                    return
        except queue.Empty:
            pass

        # Drain background media poll queue on UI thread
        md_latest = None
        md_got = False
        try:
            while True:
                md_latest = self._media_queue.get_nowait()
                md_got = True
        except queue.Empty:
            pass
        if md_got:
            self._media_busy = False
            if isinstance(md_latest, dict):
                merged_md = dict(_DEFAULT_MEDIA_DATA)
                merged_md.update(md_latest)
                if self._drag_target == "vol" and self._media_data:
                    merged_md["vol"] = self._media_data.get("vol", merged_md["vol"])
                    merged_md["muted"] = self._media_data.get("muted", merged_md["muted"])
                prev_md = self._media_data or {}
                prev_playing = prev_md.get("status") == "playing"
                cfg_media_changed = any(prev_md.get(key) != merged_md.get(key) for key in (
                    "session_items", "sessions", "session_index", "bridge_connected", "bridge_update_required",
                ))
                if self._bridge_setup_msg and time.monotonic() >= self._bridge_setup_until:
                    self._bridge_setup_msg = ""
                    cfg_media_changed = True
                self._media_data = merged_md
                new_playing = merged_md.get("status") == "playing"
                if self._is_open and not self._animating and not self._slide_busy:
                    if self.active_tab == "media" or (cfg_media_changed and self.active_tab == "cfg"):
                        self._render()
                    if self._wing_open.get("media"):
                        self._render_wing("media")
                    if cfg_media_changed and self._wing_open.get("cfg"):
                        self._render_wing("cfg")
                elif self._animating or self._slide_busy:
                    self._dirty_while_anim = True
                elif not self._is_open and (prev_playing != new_playing or new_playing):
                    self._update_nochi_bar()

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
            if self._is_open and not self._animating and not self._slide_busy:
                if self.active_tab == "home":
                    self._render()
                    self._fit_panel_size()
            elif self._animating or self._slide_busy:
                self._dirty_while_anim = True
                self._fit_while_anim = True
            elif not self._is_open:
                self._update_nochi_bar()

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
                if self._is_open and not self._animating and not self._slide_busy:
                    if self.active_tab == "home":
                        self._render()
                        if prev_conn != new_conn:
                            self._fit_panel_size()
                elif self._animating or self._slide_busy:
                    self._dirty_while_anim = True
                    if prev_conn != new_conn:
                        self._fit_while_anim = True
                elif not self._is_open:
                    self._update_nochi_bar()
            elif busy_changed:
                if self._is_open and not self._animating and not self._slide_busy:
                    if self.active_tab == "home":
                        self._render()
                elif self._animating or self._slide_busy:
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
            if q_changed and self._is_open and not self._animating and not self._slide_busy:
                if self.active_tab == "home":
                    self._render()
                    self._fit_panel_size()
            elif q_changed and (self._animating or self._slide_busy):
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
            and not self._slide_busy
            and not self._any_wing_animating()
            and not self._dragging_slider
            and (time.monotonic() - self._opened_at) > 0.35
        ):
            cx, cy = get_cursor_pos()
            inside = self._is_point_in_active_ui(cx, cy)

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
                        own_hwnds = {
                            h for h in (
                                self._panel_hwnd,
                                self._wings["media"].hwnd,
                                self._wings["cfg"].hwnd,
                            ) if h
                        }
                        if fg_hwnd and fg_hwnd not in own_hwnds:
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
                self._update_nochi_bar()
            elif self._is_open and not self._animating and not self._slide_busy:
                self._render()
        except Exception as ex:
            log_line(f"poll_sys err: {ex}")
        interval = 1000 if self._is_open else 2000
        self.root.after(interval, self._poll_sys_tick)

    def _trigger_media_poll_soon(self, delay_ms=120):
        if not self._alive or not self.show_media or self.media_mon is None:
            return
        if self._media_poll_job is not None:
            try:
                self.root.after_cancel(self._media_poll_job)
            except Exception:
                pass
            self._media_poll_job = None
        try:
            self._media_poll_job = self.root.after(max(10, int(delay_ms)), self._poll_media_tick)
        except Exception:
            self._media_poll_job = None

    def _poll_media_tick(self):
        self._media_poll_job = None
        if not self._alive:
            return
        if self.show_media and self.media_mon is not None and not self._media_busy:
            self._media_busy = True
            def _worker():
                try:
                    snap = self.media_mon.poll()
                    self._media_queue.put(snap if isinstance(snap, dict) else None)
                except Exception as ex:
                    log_line(f"poll_media err: {ex}")
                    self._media_queue.put(None)
            threading.Thread(target=_worker, daemon=True, name="NochiMediaPoll").start()
        if not self.show_media:
            interval = 3000
        elif self._is_open and (self.active_tab == "media" or self._wing_open.get("media")):
            interval = 1000
        else:
            interval = 3000
        try:
            self._media_poll_job = self.root.after(interval, self._poll_media_tick)
        except Exception:
            self._media_poll_job = None

    def _media_action(self, method_name, *args):
        mon = self.media_mon
        if mon is None:
            return
        fn = getattr(mon, method_name, None)
        if not callable(fn):
            return
        def _run_act():
            try:
                fn(*args)
            except Exception as ex:
                log_line(f"media_action {method_name} err: {ex}")
            finally:
                if self._alive:
                    self._cmd_queue.put("media_refresh_soon")
        threading.Thread(target=_run_act, daemon=True, name="NochiMediaAct").start()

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
            self._update_nochi_bar()
        elif self._is_open and not self._animating and not self._slide_busy:
            ag_cur = self.agents_data or {}
            if self.active_tab == "home" and (ag_cur.get("run", 0) > 0 or ag_cur.get("done", 0) > 0):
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
                for _ws in ("media", "cfg"):
                    _w = self._wings.get(_ws)
                    if _w is not None and _w.visible and _w.hwnd and not _w.anim_busy:
                        u32.SetWindowPos(
                            _w.hwnd, self._panel_hwnd, 0, 0, 0, 0,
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
        if self._is_open and not self._animating and not self._slide_busy:
            if self.active_tab == "home":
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
        if self._is_open and not self._animating and not self._slide_busy:
            if self.active_tab == "home":
                self._render()
                self._fit_panel_size()
        elif self._animating or self._slide_busy:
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
        self._copy_to_clipboard(p, sensitive=False)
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

    @staticmethod
    def _fmt_mmss(sec):
        try:
            s = max(0, int(round(float(sec or 0.0))))
        except Exception:
            s = 0
        h, rem = divmod(s, 3600)
        m, ss = divmod(rem, 60)
        if h > 0:
            return f"{h}:{m:02d}:{ss:02d}"
        return f"{m:02d}:{ss:02d}"

    def _truncate_text(self, text, font, max_w):
        txt = str(text or "").strip()
        if not txt or max_w <= 12:
            return ""
        if self._measure_text(font, txt) <= max_w:
            return txt
        ell = "..."
        lo, hi = 0, len(txt)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._measure_text(font, txt[:mid] + ell) <= max_w:
                lo = mid
            else:
                hi = mid - 1
        return (txt[:lo].rstrip() + ell) if lo > 0 else ell

    def _draw_rrect(self, x1, y1, x2, y2, r, bg_hex, fill_hex, outline_hex="", target_c=None, photo_refs=None, tags=None):
        c = target_c if target_c is not None else self.canvas
        refs = photo_refs if photo_refs is not None else self._photo_refs
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        w = x2 - x1
        h = y2 - y1
        if w <= 0 or h <= 0:
            return
        kw = {"tags": tags} if tags else {}
        if w <= 2 or h <= 2:
            c.create_rectangle(x1, y1, x2 + 1, y2 + 1, fill=fill_hex, outline="", **kw)
            return
        max_r = min((w - 2) // 2, (h - 2) // 2, 24)
        r = max(1, min(int(r), max_r))
        cs, tl, tr, bl, br = get_rrect_corners(r, bg_hex, fill_hex, outline_hex or "")
        refs.extend((tl, tr, bl, br))
        if outline_hex:
            c.create_rectangle(x1, y1 + cs, x2 + 1, y2 - cs + 1, fill=outline_hex, outline="", **kw)
            c.create_rectangle(x1 + cs, y1, x2 - cs + 1, y2 + 1, fill=outline_hex, outline="", **kw)
            c.create_rectangle(x1 + 1, y1 + 1, x2, y2, fill=fill_hex, outline="", **kw)
        else:
            c.create_rectangle(x1, y1, x2 + 1, y2 + 1, fill=fill_hex, outline="", **kw)
        c.create_image(x1, y1, image=tl, anchor="nw", **kw)
        c.create_image(x2 - cs + 1, y1, image=tr, anchor="nw", **kw)
        c.create_image(x1, y2 - cs + 1, image=bl, anchor="nw", **kw)
        c.create_image(x2 - cs + 1, y2 - cs + 1, image=br, anchor="nw", **kw)

    def _draw_media_glyph(self, kind, size, cx, cy, fg, bg, tags=None):
        glyph = get_media_glyph_photo(kind, size, fg, bg)
        self._photo_refs.append(glyph)
        self.canvas.create_image(cx, cy, image=glyph, tags=tags or ())

    def _draw_btn(self, x1, y1, x2, y2, text, action, active=False, font=None, muted=False, r=6, parent_bg=None,
                  bg_override=None, fg_override=None, outline_override=None, tags=None, register_hb=True,
                  glyph=None):
        p = self.pal
        fill = bg_override if bg_override is not None else (p["accent"] if active else p["btn"])
        fg   = fg_override if fg_override is not None else (p["accent_fg"] if active else (p["muted"] if muted else p["text"]))
        outline = outline_override if outline_override is not None else ("" if active else p["border"])
        ix1, iy1, ix2, iy2 = int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))
        bw, bh = max(4, ix2 - ix1 + 1), max(4, iy2 - iy1 + 1)
        ph = get_rrect_photo(bw, bh, r, parent_bg or p["bg"], fill, outline)
        self._photo_refs.append(ph)
        kw = {"tags": tags} if tags else {}
        self.canvas.create_image(ix1, iy1, image=ph, anchor="nw", **kw)
        cx = (ix1 + ix2) / 2
        cy = (iy1 + iy2) / 2
        if glyph:
            self._draw_media_glyph(glyph, 16, cx, cy, fg, fill, tags)
        else:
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
            self.canvas.create_text(cx, cy, text=text, fill=fg,
                                    font=btn_font, anchor="center", **kw)
        if register_hb:
            self._hb(ix1, iy1, ix2, iy2, action)

    def _draw_seg_row(self, seg_x1, seg_x2, y1, y2, items, font, parent_bg, gap=4, tags=None, register_hb=True):
        """Render a flush symmetrical segmented button row spanning seg_x1..seg_x2."""
        k = len(items)
        if k <= 0:
            return
        total_w = seg_x2 - seg_x1
        btn_w = (total_w - (k - 1) * gap) / float(k)
        for i, (text, action, active) in enumerate(items):
            bx1 = int(round(seg_x1 + i * (btn_w + gap)))
            bx2 = int(seg_x2) if i == k - 1 else int(round(seg_x1 + i * (btn_w + gap) + btn_w))
            self._draw_btn(bx1, y1, bx2, y2, text, action, active=active, r=5, font=font,
                           parent_bg=parent_bg, tags=tags, register_hb=register_hb)

    def _draw_switch_row(self, x1, y1, x2, y2, label, is_on, action, font=None, parent_bg=None, tags=None, register_hb=True):
        p = self.pal
        self._draw_rrect(x1, y1, x2, y2, 7, parent_bg or p["card"], p["inner"], "", tags=tags)
        kw = {"tags": tags} if tags else {}
        cy = (y1 + y2) / 2.0
        self.canvas.create_text(x1 + 10, cy, text=label, fill=p["text"],
                                font=font or self._f_ui(8), anchor="w", **kw)
        sw_w, sw_h = 30, 16
        sw_x2 = int(round(x2)) - 8
        sw_x1 = sw_x2 - sw_w
        sw_y1 = int(round(cy - sw_h / 2.0))
        trk_col = "#4ade80" if is_on else p["track"]
        ph = get_rrect_photo(sw_w, sw_h, 8, p["inner"], trk_col, "")
        self._photo_refs.append(ph)
        self.canvas.create_image(sw_x1, sw_y1, image=ph, anchor="nw", **kw)
        knob_col = "#08120c" if is_on else p["muted"]
        kph = get_dot_photo(12, trk_col, knob_col, "")
        self._photo_refs.append(kph)
        kx = (sw_x2 - 8) if is_on else (sw_x1 + 8)
        self.canvas.create_image(kx, cy, image=kph, anchor="center", **kw)
        if register_hb:
            self._hb(x1, y1, x2, y2, action)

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
        if str(qr.get("provider") or "").lower() == "opencode":
            return "opencode"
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
            gem_week_empty = "gem_w" in card and round(float(card.get("gem_w", 0)) * 100) <= 0
            cl_week_empty = has_claude and round(float(card.get("cl_w", 0)) * 100) <= 0
            score = sum(
                0.0 if ((gem_week_empty and key == "gem_5h") or (cl_week_empty and key == "cl_5h"))
                else card.get(key, 0)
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
                         is_best, is_new, is_full_row, panel_w, tags=None):
        p = self.pal
        kw = {"tags": tags} if tags else {}
        sub_w = qx2 - qx1
        border_col = "#2f384c" if is_best else ""
        self._draw_rrect(qx1, qy1, qx2, qy2, 12, p["card"], p["inner"], border_col,
                         target_c=target_c, photo_refs=photo_refs, tags=tags)

        prov_low = str(qr.get("provider") or "").lower()
        is_codex = (prov_low == "codex")
        is_claude = prov_low in ("claudeagent", "claude")
        is_opencode = (prov_low == "opencode")
        is_pool = qr.get("is_starter_pool", False)
        slot_lbl = self._quota_card_label(qr, idx)

        if is_codex:
            logo_fn = get_codex_logo_photo or getattr(nochi_ui, "get_codex_logo_photo", None)
        elif is_claude:
            logo_fn = get_claude_logo_photo or getattr(nochi_ui, "get_claude_logo_photo", None)
        elif is_opencode:
            logo_fn = get_opencode_logo_photo or getattr(nochi_ui, "get_opencode_logo_photo", None)
        else:
            logo_fn = get_agy_logo_photo or getattr(nochi_ui, "get_agy_logo_photo", None)
        has_logo = False
        if callable(logo_fn):
            logo_ph = logo_fn(14, p["inner"])
            if logo_ph is not None:
                photo_refs.append(logo_ph)
                target_c.create_image(qx1 + 14, qy1 + 11, image=logo_ph, anchor="center", **kw)
                has_logo = True

        bx_r = qx2 - 8
        badges = []
        if is_best and "error" not in qr:
            best_txt = "\u2605 BEST" if is_full_row else "BEST"
            best_font = self._f_ui(8)
            badges.append((bx_r, best_txt, p["accent"], best_font))
            bx_r -= (self._measure_text(best_font, best_txt) + 6)
        if is_opencode and "error" not in qr:
            oc_mode_b = str(qr.get("oc_mode") or "free").lower()
            oc_badge_font = self._f_ui(7)
            if oc_mode_b == "free":
                if qr.get("oc_limited"):
                    oc_b_txt, oc_b_col = "LIMIT", p["err"]
                else:
                    oc_b_txt, oc_b_col = "FREE", "#4ade80"
            elif oc_mode_b == "go":
                oc_b_txt, oc_b_col = "GO", p["accent"]
            else:
                oc_b_txt, oc_b_col = "BUD", p["accent"]
            badges.append((bx_r, oc_b_txt, oc_b_col, oc_badge_font))
            bx_r -= (self._measure_text(oc_badge_font, oc_b_txt) + 6)
        if is_new:
            new_font = self._f_ui(7)
            badges.append((bx_r, "NEW", "#4ade80", new_font))
            bx_r -= self._measure_text(new_font, "NEW") + 6

        label_x = qx1 + (25 if has_logo else 8)
        label_font = self._f_mono(9)
        target_c.create_text(label_x, qy1 + 11,
                             text=self._fit_quota_label(slot_lbl, label_font, bx_r - label_x),
                             anchor="w", fill=p["text"], font=label_font, **kw)
        for badge_x, badge, color, font in badges:
            target_c.create_text(badge_x, qy1 + 11, text=badge, anchor="e", fill=color, font=font, **kw)

        if not is_pool and hitboxes is not None:
            self._add_quota_copy_hitbox(hitboxes, (qx1, qy1, qx2, qy2), qr, slot_lbl)

        if "error" in qr:
            max_err = max(18, int((sub_w - 16) // 6.5))
            target_c.create_text(qx1 + 8, qy1 + 42, text=f"ERR: {str(qr['error'])[:max_err]}",
                                 anchor="w", fill=p["err"], font=self._f_ui(8), **kw)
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
            if ("cdx_w" in qr or "gem_w" in qr) and round(cdx_w * 100) <= 0:
                cdx_5h = 0.0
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
        elif is_opencode:
            oc_mode = str(qr.get("oc_mode") or "free").lower()
            s24 = int(qr.get("oc_24h_steps") or 0)
            t24 = fmt_tokens_short(qr.get("oc_24h_tokens") or 0)
            s7 = int(qr.get("oc_7d_steps") or 0)
            t7 = fmt_tokens_short(qr.get("oc_7d_tokens") or 0)
            sub24 = f"{s24}r {t24}" if s24 > 0 else "0 req"
            sub7 = f"{s7}r {t7}" if s7 > 0 else "0 req"
            if oc_mode == "go":
                q_cells = [
                    (qr[key], label, qr.get(reset) or "--")
                    for key, label, reset in (
                        ("oc_m", "OC-M", "oc_m_rst"),
                        ("oc_w", "OC-W", "oc_w_rst"),
                        ("oc_5h", "OC-5H", "oc_5h_rst"),
                    )
                    if key in qr
                ]
            elif oc_mode == "budget" and "oc_bud" in qr:
                bud_sub = qr.get("oc_bud_rst") or (
                    "$%.1f/$%.0f" % (float(qr.get("oc_bud_spent") or 0.0), float(qr.get("oc_bud_limit") or 0.0))
                )
                q_cells = [
                    (qr["oc_bud"], "OC-BUD", bud_sub),
                    ({"pi": 0, "track": p["track"], "fg": p["track"], "center": "24H", "num_col": p["muted"]}, "OC-24H", sub24),
                ]
            else:
                if qr.get("oc_limited"):
                    c1_spec = {"pi": 0, "track": p["err"], "fg": p["err"], "center": "LIM", "num_col": p["err"]}
                else:
                    c1_spec = {"pi": 100, "track": p["track"], "fg": "#4ade80", "center": "OK", "num_col": "#4ade80"}
                c2_spec = {"pi": 0, "track": p["track"], "fg": p["track"], "center": "7D", "num_col": p["muted"]}
                q_cells = [
                    (c1_spec, "OC-24H", sub24),
                    (c2_spec, "OC-7D", sub7),
                ]
        else:
            gem_w = qr.get("gem_w", 0)
            q_cells = [(gem_w, "AGY-W", qr.get("gem_rst") or "--")]
            if not qr.get("weekly_only"):
                if qr.get("has_5h", True):
                    gem_5h = 0.0 if ("gem_w" in qr and round(float(gem_w) * 100) <= 0) else qr.get("gem_5h", 0)
                    q_cells.append((gem_5h, "AGY-D", qr.get("gem_5h_rst") or "--"))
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
            if hitboxes is not None:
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
                if isinstance(frac, dict):
                    pi = int(frac.get("pi", 0))
                    track_col = frac.get("track", p["track"])
                    qcol = frac.get("fg", p["accent"])
                    num_col = frac.get("num_col", p["text"])
                    center_txt = frac.get("center", "")
                else:
                    pi, track_col, qcol, num_col = self._quota_ring_style(frac, p)
                    center_txt = str(pi) if pi < 100 else ""
                rph = get_ring_photo(pi, ring_d, 3, p["inner"], track_col, qcol)
                photo_refs.append(rph)
                target_c.create_image(rcx, rcy, image=rph, **kw)
                if center_txt:
                    target_c.create_text(rcx, rcy, text=center_txt, fill=num_col, font=ring_font, **kw)
                target_c.create_text(tx, qgy + 12, text=qt, anchor="w",
                                     fill=p["text"], font=qt_font, **kw)
                target_c.create_text(tx, qgy + 28, text=qs, anchor="w",
                                     fill=p["muted"], font=qs_font, **kw)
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
                if isinstance(frac, dict):
                    pi = int(frac.get("pi", 0))
                    track_col = frac.get("track", p["track"])
                    qcol = frac.get("fg", p["accent"])
                    num_col = frac.get("num_col", p["text"])
                    center_txt = frac.get("center", "")
                else:
                    pi, track_col, qcol, num_col = self._quota_ring_style(frac, p)
                    center_txt = str(pi) if pi < 100 else ""
                rph = get_ring_photo(pi, 26, 3, p["inner"], track_col, qcol)
                photo_refs.append(rph)
                shown_label = self._fit_quota_label(qt, qt_font, col_w - 6) if is_pool else qt
                target_c.create_text(cx, row_y + 26, text=shown_label, anchor="center",
                                     fill=p["text"], font=qt_font, **kw)
                target_c.create_image(cx, row_y + 47, image=rph, **kw)
                if center_txt:
                    target_c.create_text(cx, row_y + 47, text=center_txt, anchor="center",
                                         fill=num_col, font=ring_font, **kw)
                target_c.create_text(cx, row_y + 67, text=qs, anchor="center",
                                     fill=p["muted"], font=qs_font, **kw)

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
    # 6. DYNAMIC ISLAND CONTROL CENTER LAYOUT (3-TAB SLIDE CAROUSEL)
    # -----------------------------------------------------------------------
    def _render_header(self, W, pad, y0, hdr_h, active_tab_override=None, register_hb=True):
        """Draw fixed Dynamic Island header bar (Option C symmetric wings)."""
        c = self.canvas
        p = self.pal
        cur_tab = active_tab_override if active_tab_override is not None else self.active_tab
        media_wing_open = bool(self._wing_open.get("media"))
        cfg_wing_open = bool(self._wing_open.get("cfg"))
        media_active = media_wing_open or (cur_tab == "media")
        cfg_active = cfg_wing_open or (cur_tab == "cfg")

        # Solid header backdrop so scrolled/sliding content stays cleanly behind header
        c.create_rectangle(0, 0, W, y0 + hdr_h + 2, fill=p["bg"], outline="", tags="hdr")

        # Centered clock pill -> click closes any open wing and returns to HOME
        pill_w, pill_h = 68 if self.pinned else 64, 20
        pill_x1 = W // 2 - pill_w // 2
        pill_y1 = y0 + (hdr_h - pill_h) // 2
        pill_border = p["accent"] if (cur_tab == "home" and not media_wing_open and not cfg_wing_open) else p["border"]
        self._draw_rrect(
            pill_x1, pill_y1, pill_x1 + pill_w, pill_y1 + pill_h,
            10, p["bg"], "#000000", pill_border, tags="hdr",
        )
        if self.pinned:
            c.create_oval(
                pill_x1 + 8, pill_y1 + pill_h // 2 - 3,
                pill_x1 + 14, pill_y1 + pill_h // 2 + 3,
                fill="#4ade80", outline="", tags="hdr",
            )
            c.create_text(
                pill_x1 + 18 + (pill_w - 22) // 2, pill_y1 + pill_h // 2,
                text=time.strftime("%H:%M"), fill=p["text"], font=self._f_mono(8),
                anchor="center", tags="hdr",
            )
        else:
            c.create_text(
                W // 2, pill_y1 + pill_h // 2, text=time.strftime("%H:%M"),
                fill=p["text"], font=self._f_mono(8), anchor="center", tags="hdr",
            )

        def _home_reset():
            self._cfg_open_dd = None
            closed_any = False
            for _ws in ("media", "cfg"):
                if self._wing_open.get(_ws):
                    self._set_wing_open(_ws, False, animate=True)
                    closed_any = True
            if self.active_tab != "home":
                self._switch_tab("home", animate=True)
            elif closed_any:
                self._render()

        if register_hb:
            self._hb(pill_x1, pill_y1, pill_x1 + pill_w, pill_y1 + pill_h, _home_reset)

        # Fallback tab indicator dots only when showing an in-panel fallback tab
        if cur_tab != "home" and not media_wing_open and not cfg_wing_open:
            ind_tabs = _TAB_ORDER if self.show_media else ("home", "cfg")
            ind_y = pill_y1 + pill_h + 4
            ind_gap = 6
            seg_ws = [12 if t == cur_tab else 4 for t in ind_tabs]
            total_ind_w = sum(seg_ws) + ind_gap * (len(ind_tabs) - 1)
            ix = W / 2.0 - total_ind_w / 2.0
            for tname, sw in zip(ind_tabs, seg_ws):
                col_i = p["accent"] if tname == cur_tab else p["track"]
                c.create_line(ix, ind_y, ix + sw, ind_y, fill=col_i, width=3, capstyle=tk.ROUND, tags="hdr")
                ix += sw + ind_gap

        # Symmetric outer buttons: [MEDIA] flush left (pad) <-> [CFG] flush right (W - pad)
        compact_hdr = (W <= 530)
        sym_w = 40 if compact_hdr else 50
        bh = 20
        by1 = y0 + (hdr_h - bh) // 2
        by2 = by1 + bh

        # Left ear: media shortcut and current network speeds.
        net_x = pad + 4
        if self.show_media:
            def _toggle_media_wing():
                self._toggle_wing("media", animate=True)

            self._draw_btn(
                pad, by1, pad + sym_w, by2, "", _toggle_media_wing,
                active=media_active, r=10, glyph="music_note",
                muted=(not media_active), tags="hdr", register_hb=register_hb,
                bg_override=(p["btn_hover"] if media_active else None),
                fg_override=(p["text"] if media_active else None),
                outline_override=(p["muted"] if media_active else None),
            )
            net_x = pad + sym_w + 8

        dn_s = fmt_speed(self.sys_data.get("dn", 0))
        up_s = fmt_speed(self.sys_data.get("up", 0))
        icon_size, icon_gap, net_gap = 14, 2, 8
        net_end = pill_x1 - 8
        net_y = y0 + hdr_h // 2
        net_font = self._f_mono(9 if W > 530 else 8)
        if (self._measure_text(net_font, dn_s) + self._measure_text(net_font, up_s)
                + 2 * (icon_size + icon_gap) + net_gap > net_end - net_x):
            net_font = self._f_mono(-10)
        for kind, speed in (("download", dn_s), ("upload", up_s)):
            label_x = net_x + icon_size + icon_gap
            label_end = label_x + self._measure_text(net_font, speed)
            if label_end > net_end:
                break
            self._draw_media_glyph(kind, icon_size, net_x + icon_size / 2, net_y, p["muted"], p["bg"], "hdr")
            c.create_text(label_x, net_y, text=speed, fill=p["muted"], font=net_font, anchor="w", tags="hdr")
            net_x = label_end + net_gap

        # Right ear: collapse and settings.
        cfg_x2 = W - pad
        cfg_x1 = cfg_x2 - sym_w

        def _toggle_cfg_wing():
            self._cfg_open_dd = None
            self._toggle_wing("cfg", animate=True)

        self._draw_btn(
            cfg_x1, by1, cfg_x2, by2, "", _toggle_cfg_wing,
            active=cfg_active, r=10, glyph="settings", muted=(not cfg_active),
            tags="hdr", register_hb=register_hb,
            bg_override=(p["btn_hover"] if cfg_active else None),
            fg_override=(p["text"] if cfg_active else None),
            outline_override=(p["muted"] if cfg_active else None),
        )
        col_x2 = cfg_x1 - 6
        col_x1 = col_x2 - 26
        self._draw_btn(
            col_x1, by1, col_x2, by2, "", self.collapse_to_nochi,
            r=10, glyph="up", muted=True, tags="hdr", register_hb=register_hb,
        )

    def _render_page_by_name(self, tab_name, y, W, pad, ox=0, page_tag="page_cur", sliding=False, register_hb=True):
        if tab_name == "media":
            return self._render_media_page(y, W, pad, ox=ox, page_tag=page_tag, register_hb=register_hb)
        if tab_name == "cfg":
            return self._render_cfg_page(y, W, pad, ox=ox, page_tag=page_tag, register_hb=register_hb)
        return self._render_home_page(y, W, pad, ox=ox, page_tag=page_tag, sliding=sliding, register_hb=register_hb)

    def _render_cfg_page(self, y, W, pad, ox=0, page_tag="page_cur", register_hb=True, is_wing=False):
        """Dedicated SETTINGS view with compact toggles, dropdown lists and quick actions."""
        c = self.canvas
        p = self.pal
        kw = {"tags": page_tag} if page_tag else {}
        seg_font = self._f_ui(-10 if W < 420 else -11)
        dd_font = self._f_ui(8)

        # ===========================================================
        # CARD 1: BEHAVIOR TOGGLES (Keep Open / Hover / Startup / Displays)
        # ===========================================================
        beh_h = 140
        self._draw_rrect(ox + pad, y, ox + W - pad, y + beh_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        c.create_text(ox + pad + 10, y + 14, text="SETTINGS", fill=p["text"], font=self._f_ui(9), anchor="w", **kw)

        hdr_rx = ox + W - pad - 8
        if is_wing:
            self._draw_btn(
                hdr_rx - 22, y + 4, hdr_rx, y + 22,
                "", lambda: self._set_wing_open("cfg", False, animate=True),
                r=4, glyph="left", muted=True, parent_bg=p["card"],
                tags=page_tag, register_hb=register_hb,
            )
            hdr_rx -= 26
        self._draw_btn(
            hdr_rx - 24, y + 4, hdr_rx, y + 22,
            "", self._quit, r=4, glyph="power",
            parent_bg=p["card"], bg_override=p["inner"], fg_override=p["err"], outline_override=p["err"],
            tags=page_tag, register_hb=register_hb,
        )

        def _tog_pin():
            self._cfg_open_dd = None
            self.pinned = not self.pinned
            _save_config(self)
            self._render_all_open()

        def _tog_hover():
            self._cfg_open_dd = None
            self.hover_open = not self.hover_open
            _save_config(self)
            self._render_all_open()

        def _tog_auto():
            self._cfg_open_dd = None
            self.autostart = not self.autostart
            set_autostart(self.autostart)
            _save_config(self)
            self._render_all_open()

        def _tog_allmon():
            self._cfg_open_dd = None
            self.all_monitors = not self.all_monitors
            self.nochi_mgr.rebuild()
            if self._is_open:
                self.nochi_mgr.hide()
            _save_config(self)
            self._render_all_open()

        bx1 = ox + pad + 8
        bx2 = ox + W - pad - 8
        for i, (lbl, st, act) in enumerate([
            ("Keep Open", self.pinned, _tog_pin),
            ("Open on Hover", self.hover_open, _tog_hover),
            ("Start with PC", self.autostart, _tog_auto),
            ("All Displays", self.all_monitors, _tog_allmon),
        ]):
            ry1 = y + 28 + i * 27
            self._draw_switch_row(bx1, ry1, bx2, ry1 + 23, lbl, st, act, font=seg_font,
                                  parent_bg=p["card"], tags=page_tag, register_hb=register_hb)

        y += beh_h + 6

        # ===========================================================
        # CARD 2: PREFERENCES (Dropdown Lists + Opacity Slider)
        # ===========================================================
        pref_h = 178
        self._draw_rrect(ox + pad, y, ox + W - pad, y + pref_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        c.create_text(ox + pad + 10, y + 14, text="PREFERENCES", fill=p["muted"], font=self._f_ui(8), anchor="w", **kw)

        cur_meta = ANIM_STYLES.get(self.anim_style, ANIM_STYLES[_DEFAULT_ANIM_STYLE])
        dur_lbl = f"{int(round(cur_meta['expand_dur'] * 1000))}/{int(round(cur_meta['collapse_dur'] * 1000))}ms"
        width_labels = {500: "Compact (500px)", 560: "Standard (560px)", 760: "Wide (760px)"}
        font_labels = {"Cascadia": "Cascadia", "Segoe": "Segoe UI", "Verdana": "Verdana", "Arial": "Arial"}
        poll_labels = {pval: plbl for plbl, pval in _BATT_POLL_PRESETS}

        def _set_w(pw):
            self._cfg_open_dd = None
            self.panel_w = pw
            _save_config(self)
            self._fit_panel_size()

        def _set_font(fk):
            self._cfg_open_dd = None
            self.font_name = fk
            self.fset = FONT_PRESETS[fk]
            self._update_nochi_bar()
            _save_config(self)
            self._render_all_open()

        def _set_anim(ak):
            self._cfg_open_dd = None
            self.anim_style = ak
            _save_config(self)
            self._render_all_open()

        def _set_batt_poll(pv):
            self._cfg_open_dd = None
            self.batt_poll_sec = pv
            _save_config(self)
            self._trigger_batt_poll(force=False, reason="cfg")
            self._render_all_open()

        dropdown_specs = [
            (
                "width", "Panel Width",
                width_labels.get(self.panel_w, f"{self.panel_w}px"),
                [("Compact (500px)", lambda: _set_w(500), self.panel_w == 500),
                 ("Standard (560px)", lambda: _set_w(560), self.panel_w == 560),
                 ("Wide (760px)", lambda: _set_w(760), self.panel_w == 760)],
            ),
            (
                "font", "Font Family",
                font_labels.get(self.font_name, self.font_name),
                [(fn, (lambda fk2=fk: _set_font(fk2)), self.font_name == fk)
                 for fk, fn in (("Cascadia", "Cascadia"), ("Segoe", "Segoe UI"), ("Verdana", "Verdana"), ("Arial", "Arial"))],
            ),
            (
                "motion", "Motion Curve",
                f"{cur_meta['label']} ({dur_lbl})",
                [(ANIM_STYLES[sk]["label"], (lambda sk2=sk: _set_anim(sk2)), self.anim_style == sk)
                 for sk in ANIM_STYLE_ORDER],
            ),
            (
                "poll", "Device Poll",
                poll_labels.get(self.batt_poll_sec, str(self.batt_poll_sec) + "s"),
                [(plbl, (lambda pv2=pval: _set_batt_poll(pv2)), self.batt_poll_sec == pval)
                 for plbl, pval in _BATT_POLL_PRESETS],
            ),
        ]

        lbl_x = ox + pad + 10
        dd_x1 = ox + pad + 108
        dd_x2 = ox + W - pad - 8
        row_y = y + 26
        open_dd_overlay = None

        for dd_key, dd_title, dd_cur, dd_opts in dropdown_specs:
            ry1, ry2 = row_y, row_y + 24
            is_open_dd = (self._cfg_open_dd == dd_key)
            c.create_text(lbl_x, (ry1 + ry2) // 2, text=dd_title, fill=p["muted"], font=self._f_ui(8), anchor="w", **kw)
            self._draw_rrect(
                dd_x1, ry1, dd_x2, ry2, 5, p["card"], p["inner"],
                p["accent"] if is_open_dd else p["border"], tags=page_tag,
            )
            c.create_text(
                dd_x1 + 8, (ry1 + ry2) // 2,
                text=self._truncate_text(dd_cur, dd_font, max(40, (dd_x2 - dd_x1) - 24)),
                fill=p["text"], font=dd_font, anchor="w", **kw,
            )
            self._draw_media_glyph("up" if is_open_dd else "down", 14, dd_x2 - 13, (ry1 + ry2) // 2,
                                   p["accent"] if is_open_dd else p["muted"], p["inner"], page_tag)
            if register_hb:
                def _toggle_dd(k=dd_key):
                    self._cfg_open_dd = None if self._cfg_open_dd == k else k
                    self._render_all_open()
                self._hb(dd_x1, ry1, dd_x2, ry2, _toggle_dd)
            if is_open_dd:
                open_dd_overlay = (dd_x1, ry2 + 2, dd_x2, dd_opts)
            row_y += 28

        # Opacity slider row inside Preferences card
        sldr_y = y + 156
        c.create_text(lbl_x, sldr_y, text="Opacity", fill=p["muted"], font=self._f_ui(8), anchor="w", **kw)
        sx1, sx2 = dd_x1 + 4, ox + W - pad - 44
        c.create_line(sx1 + 3, sldr_y, sx2 - 3, sldr_y, fill=p["track"], width=6, capstyle=tk.ROUND, **kw)
        frac = max(0.0, min(1.0, (self.opacity - 0.60) / 0.40))
        kx = sx1 + frac * (sx2 - sx1)
        if kx > sx1 + 4:
            c.create_line(sx1 + 3, sldr_y, kx, sldr_y, fill=p["accent"], width=6, capstyle=tk.ROUND, **kw)
        dot = get_dot_photo(14, p["card"], p["text"], p["border"])
        self._photo_refs.append(dot)
        c.create_image(kx, sldr_y, image=dot, **kw)
        if register_hb:
            self._slider_box = (sx1, sldr_y - 10, sx2, sldr_y + 10)
        c.create_text(ox + W - pad - 8, sldr_y, text=f"{int(round(self.opacity * 100))}%",
                      anchor="e", fill=p["text"], font=self._f_mono(8), **kw)

        y += pref_h + 6

        # ===========================================================
        # CARD 3: MODULES (2x2 clean grid)
        # ===========================================================
        mod_h = 84
        self._draw_rrect(ox + pad, y, ox + W - pad, y + mod_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        c.create_text(ox + pad + 10, y + 14, text="MODULES", fill=p["muted"], font=self._f_ui(8), anchor="w", **kw)

        _mod_lbl = {"auto": "Auto", "on": "ON", "off": "OFF"}
        _next_mode = {"auto": "on", "on": "off", "off": "auto"}

        def _cyc_quota():
            self._cfg_open_dd = None
            self.show_quota = _next_mode.get(self.show_quota, "auto")
            _save_config(self)
            self._render_all_open()
            self._fit_panel_size()

        def _cyc_agents():
            self._cfg_open_dd = None
            self.show_agents = _next_mode.get(self.show_agents, "auto")
            _save_config(self)
            self._render_all_open()
            self._fit_panel_size()

        def _tog_pass():
            self._cfg_open_dd = None
            self.show_pass = not self.show_pass
            _save_config(self)
            self._render_all_open()
            self._fit_panel_size()

        def _tog_media():
            self._cfg_open_dd = None
            self.show_media = not self.show_media
            _save_config(self)
            self._update_nochi_bar()
            if self.show_media:
                self._trigger_media_poll_soon(50)
            else:
                if self._wing_open.get("media"):
                    self._set_wing_open("media", False, animate=True)
                elif self.active_tab == "media":
                    self.active_tab = "home"
            self._render_all_open()

        self._draw_seg_row(bx1, bx2, y + 28, y + 51, [
            (f"Quota: {_mod_lbl.get(self.show_quota, 'Auto')}", _cyc_quota, self.show_quota != "off"),
            (f"Agents: {_mod_lbl.get(self.show_agents, 'Auto')}", _cyc_agents, self.show_agents != "off"),
        ], font=seg_font, parent_bg=p["card"], tags=page_tag, register_hb=register_hb)
        self._draw_seg_row(bx1, bx2, y + 55, y + 78, [
            ("Pass: ON" if self.show_pass else "Pass: OFF", _tog_pass, bool(self.show_pass)),
            ("Media: ON" if self.show_media else "Media: OFF", _tog_media, bool(self.show_media)),
        ], font=seg_font, parent_bg=p["card"], tags=page_tag, register_hb=register_hb)

        y += mod_h + 6
        if self.show_media:
            y = self._render_media_settings(y, W, pad, ox, page_tag, register_hb)

        # ===========================================================
        # CARD 4: QUICK ACTIONS & SHORTCUTS
        # ===========================================================
        act_h = 84
        self._draw_rrect(ox + pad, y, ox + W - pad, y + act_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        c.create_text(ox + pad + 10, y + 14, text="QUICK ACTIONS", fill=p["muted"], font=self._f_ui(8), anchor="w", **kw)

        def _act_rescan():
            self._cfg_open_dd = None
            self._trigger_batt_poll(force=True, reason="cfg_quick")
            self._render_all_open()

        def _act_quota():
            self._cfg_open_dd = None
            self._refresh_quota_async()
            self._render_all_open()

        def _act_log():
            self._cfg_open_dd = None
            try:
                if os.path.isfile(LOG_FILE):
                    os.startfile(LOG_FILE)
            except Exception:
                pass

        self._draw_seg_row(bx1, bx2, y + 28, y + 51, [
            ("Rescan Devices", _act_rescan, False),
            ("Refresh Quota", _act_quota, False),
            ("Open Log", _act_log, False),
        ], font=seg_font, parent_bg=p["card"], tags=page_tag, register_hb=register_hb)

        c.create_text(
            ox + W / 2.0, y + 68,
            text="Alt+Shift+N  |  Alt+`  |  Esc: Close Wings",
            fill=p["muted"], font=self._f_mono(8 if W > 380 else -10),
            anchor="center", **kw,
        )
        y += act_h + 10

        # Render active dropdown menu overlay on top of everything
        if open_dd_overlay is not None:
            dx1, dy1, dx2, opts = open_dd_overlay
            opt_h = 24
            menu_h = len(opts) * opt_h + 6
            self._draw_rrect(dx1, dy1, dx2, dy1 + menu_h, 6, p["card"], p["bg"], p["accent"], tags=page_tag)
            dd_hbs = []
            oy = dy1 + 3
            for olbl, oact, osel in opts:
                if osel:
                    c.create_rectangle(dx1 + 3, oy, dx2 - 3, oy + opt_h, fill=p["accent"], outline="", **kw)
                    fg_o = p["bg"]
                else:
                    fg_o = p["text"]
                c.create_text(
                    dx1 + 10, oy + opt_h // 2,
                    text=self._truncate_text(olbl, dd_font, max(40, (dx2 - dx1) - 18)),
                    fill=fg_o, font=dd_font, anchor="w", **kw,
                )
                if register_hb:
                    dd_hbs.append((dx1, oy, dx2, oy + opt_h, oact))
                oy += opt_h
            if register_hb and dd_hbs:
                self._hitboxes[0:0] = dd_hbs

        return y

    def _render_media_settings(self, y, W, pad, ox, page_tag, register_hb):
        p = self.pal
        c = self.canvas
        md = self._media_data or _DEFAULT_MEDIA_DATA
        sessions = md.get("session_items") or [
            {"index": i, "app_name": name, "active": i == md.get("session_index", 0)}
            for i, name in enumerate(md.get("sessions") or [])
        ]
        connected = bool(md.get("bridge_connected"))
        update_required = bool(md.get("bridge_update_required"))
        if update_required:
            bridge_status = "Reload required"
        elif connected:
            bridge_status = "Connected"
        elif any(all(os.path.isfile(os.path.join(path, fn)) for fn in _BROWSER_BRIDGE_FILES)
                 for path in self._yarc_bridge_paths()):
            bridge_status = "Installed in Y-Arc"
        else:
            bridge_status = "No signal"
        feedback = self._bridge_setup_msg if time.monotonic() < self._bridge_setup_until else ""
        x1, x2 = ox + pad, ox + W - pad
        kw = {"tags": page_tag}
        card_h = 39 + (24 if feedback else 0) + (22 + 27 * len(sessions) if sessions else 0)
        self._draw_rrect(x1, y, x2, y + card_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        c.create_text(x1 + 10, y + 17, text=f"Browser Bridge - {bridge_status}", anchor="w",
                      fill=p["text"], font=self._f_ui(8), **kw)
        self._draw_btn(x2 - 70, y + 5, x2 - 8, y + 29, "Setup", self._auto_setup_bridge,
                       r=8, active=update_required or not connected, font=self._f_ui(8), parent_bg=p["card"],
                       tags=page_tag, register_hb=register_hb)

        row_y = y + 35
        if feedback:
            font = self._f_ui(8)
            c.create_text(x1 + 10, row_y + 8, anchor="w", fill=p["muted"], font=font,
                          text=self._truncate_text(feedback, font, W - 2 * pad - 20), **kw)
            row_y += 24
        if sessions:
            c.create_text(x1 + 10, row_y + 8, text="ACTIVE SOURCES", anchor="w",
                          fill=p["muted"], font=self._f_ui(8), **kw)
            row_y += 20
        for item in sessions:
            active = bool(item.get("active"))
            name = str(item.get("app_name") or "Media")
            title = str(item.get("title") or "").strip()
            label = f"{name}: {title}" if title else name
            font = self._f_ui(8)
            self._draw_rrect(x1 + 8, row_y, x2 - 8, row_y + 24, 8, p["card"],
                             p["btn"] if active else p["inner"], "", tags=page_tag)
            c.create_text(x1 + 16, row_y + 12, anchor="w", fill=p["text"], font=font,
                          text=self._truncate_text(label, font, W - 2 * pad - (87 if active else 32)), **kw)
            if active:
                c.create_text(x2 - 16, row_y + 12, text="ACTIVE", anchor="e",
                              fill=p["muted"], font=self._f_mono(7), **kw)
            elif register_hb:
                self._hb(x1 + 8, row_y, x2 - 8, row_y + 24,
                         lambda idx=int(item.get("index", 0)): self._media_action("select_session", idx))
            row_y += 27
        return y + card_h + 6

    def _render_media_page(self, y, W, pad, ox=0, page_tag="page_cur", register_hb=True, is_wing=False, max_h=None):
        """Dedicated MEDIA view (Left Companion Wing or narrow-screen fallback tab)."""
        c = self.canvas
        p = self.pal
        kw = {"tags": page_tag} if page_tag else {}
        md = self._media_data or _DEFAULT_MEDIA_DATA

        has_media = bool(md.get("has_media"))
        status = str(md.get("status") or "idle").lower()
        app_name = str(md.get("app_name") or "").strip()

        # ===========================================================
        # CARD 1: NOW PLAYING (Clean pure timeline, 60Hz-safe)
        # ===========================================================
        np_h = 182
        self._draw_rrect(ox + pad, y, ox + W - pad, y + np_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        card1_title = "NOW PLAYING" if is_wing else "MULTIMEDIA"
        c.create_text(ox + pad + 10, y + 14, text=card1_title, fill=p["text"], font=self._f_ui(9), anchor="w", **kw)

        is_playing = (status == "playing")
        is_paused = (status == "paused")
        if is_playing:
            st_lbl, st_col, st_bg = "PLAYING", "#4ade80", "#0f2419"
        elif is_paused:
            st_lbl, st_col, st_bg = "PAUSED", p["warn"], "#241d10"
        else:
            st_lbl, st_col, st_bg = "IDLE", p["muted"], p["inner"]

        st_font = self._f_mono(7)
        hdr_rx = ox + W - pad - 8
        if is_wing:
            self._draw_btn(
                hdr_rx - 22, y + 5, hdr_rx, y + 23, "",
                lambda: self._set_wing_open("media", False, animate=True),
                r=6, glyph="right", muted=True, parent_bg=p["card"],
                tags=page_tag, register_hb=register_hb,
            )
            hdr_rx -= 28

        st_pill_w = max(44, self._measure_text(st_font, st_lbl) + 14)
        self._draw_rrect(hdr_rx - st_pill_w, y + 6, hdr_rx, y + 22, 8, p["card"], st_bg, "", tags=page_tag)
        c.create_text(hdr_rx - st_pill_w / 2.0, y + 14, text=st_lbl, fill=st_col, font=st_font, anchor="center", **kw)

        # Album art (62x62 in wing, 68x68 otherwise) on left
        art_sz = 62 if (is_wing and W <= 360) else 68
        art_x = ox + pad + 10
        art_y = y + 30
        art_border = "#285a3a" if is_playing else p["border"]
        art_ph = None
        art_fn = get_album_art_photo or getattr(nochi_ui, "get_album_art_photo", None)
        if callable(art_fn):
            try:
                art_ph = art_fn(
                    md.get("thumbnail_bytes"),
                    md.get("thumbnail_key") or "",
                    art_sz, 10, p["card"], p["inner"], art_border,
                )
            except Exception:
                art_ph = None
        if art_ph is not None:
            self._photo_refs.append(art_ph)
            c.create_image(art_x, art_y, image=art_ph, anchor="nw", **kw)
        else:
            self._draw_rrect(art_x, art_y, art_x + art_sz, art_y + art_sz, 10, p["card"], p["inner"], art_border, tags=page_tag)
            g_fn = get_media_glyph_photo or getattr(nochi_ui, "get_media_glyph_photo", None)
            g_ph = None
            if callable(g_fn):
                try:
                    g_ph = g_fn("media", 26, p["muted"], p["inner"])
                except Exception:
                    g_ph = None
            if g_ph is not None:
                self._photo_refs.append(g_ph)
                c.create_image(art_x + art_sz / 2.0, art_y + art_sz / 2.0, image=g_ph, anchor="center", **kw)
            else:
                c.create_text(art_x + art_sz / 2.0, art_y + art_sz / 2.0, text="MEDIA",
                              fill=p["muted"], font=self._f_mono(8), anchor="center", **kw)

        # Track metadata on right of album art
        meta_x = art_x + art_sz + 12
        meta_w = max(80, (ox + W - pad - 10) - meta_x)
        if has_media:
            title_raw = str(md.get("title") or "Untitled").strip()
            artist_raw = str(md.get("artist") or "").strip()
            album_raw = str(md.get("album") or "").strip()
            if artist_raw and album_raw and album_raw != title_raw:
                sub_raw = f"{artist_raw} - {album_raw}"
            else:
                sub_raw = artist_raw or album_raw or app_name or "Active session"
            title_font = self._f_ui(11, "bold")
            sub_font = self._f_ui(9, "normal")
            c.create_text(
                meta_x, art_y + 13,
                text=self._truncate_text(title_raw, title_font, meta_w),
                fill=p["text"], font=title_font, anchor="w", **kw,
            )
            c.create_text(
                meta_x, art_y + 33,
                text=self._truncate_text(sub_raw, sub_font, meta_w),
                fill=p["muted"], font=sub_font, anchor="w", **kw,
            )
            src_lbl = self._truncate_text(app_name or "Media", self._f_mono(7), max(40, meta_w - 14))
            src_w = min(meta_w, max(44, self._measure_text(self._f_mono(7), src_lbl) + 12))
            self._draw_rrect(meta_x, art_y + 45, meta_x + src_w, art_y + 61, 6, p["card"], p["inner"], "", tags=page_tag)
            c.create_text(
                meta_x + src_w / 2.0, art_y + 53,
                text=src_lbl, fill=p["muted"], font=self._f_mono(7), anchor="center", **kw,
            )
        else:
            c.create_text(
                meta_x, art_y + 20,
                text=self._truncate_text("No active media session", self._f_ui(10, "bold"), meta_w),
                fill=p["text"], font=self._f_ui(10, "bold"), anchor="w", **kw,
            )
            c.create_text(
                meta_x, art_y + 42,
                text=self._truncate_text("Open Spotify, YouTube, or any player", self._f_ui(8, "normal"), meta_w),
                fill=p["muted"], font=self._f_ui(8, "normal"), anchor="w", **kw,
            )

        # Timeline / seek bar (pure timeline, no fake wave)
        tl_y = y + 111
        pos_sec = float(md.get("position_sec") or 0.0)
        dur_sec = float(md.get("duration_sec") or 0.0)
        is_live = bool(md.get("is_live")) or (has_media and dur_sec <= 0.0)
        has_dur = (has_media and not is_live and dur_sec > 0.0)
        can_seek = bool(has_dur and md.get("can_seek"))
        if self._drag_target == "seek" and self._seek_drag_frac is not None and has_dur:
            tl_frac = max(0.0, min(1.0, float(self._seek_drag_frac)))
            disp_pos = dur_sec * tl_frac
        elif has_dur:
            tl_frac = max(0.0, min(1.0, pos_sec / dur_sec))
            disp_pos = pos_sec
        else:
            tl_frac = 0.0
            disp_pos = 0.0

        if has_dur:
            left_t_str = self._fmt_mmss(disp_pos)
            right_t_str = self._fmt_mmss(dur_sec)
            right_t_col = p["muted"]
        elif has_media:
            left_t_str = self._fmt_mmss(pos_sec) if pos_sec > 0.0 else "00:00"
            right_t_str = "LIVE"
            right_t_col = "#4ade80" if is_playing else p["muted"]
        else:
            left_t_str = "--:--"
            right_t_str = "--:--"
            right_t_col = p["muted"]
        tl_font = self._f_mono(8)
        c.create_text(ox + pad + 10, tl_y, text=left_t_str, fill=p["muted"], font=tl_font, anchor="w", **kw)
        c.create_text(ox + W - pad - 10, tl_y, text=right_t_str, fill=right_t_col, font=tl_font, anchor="e", **kw)

        left_tw = self._measure_text(tl_font, left_t_str)
        right_tw = self._measure_text(tl_font, right_t_str)
        tl_x1 = ox + pad + 10 + max(42, left_tw + 10)
        tl_x2 = ox + W - pad - 10 - max(42, right_tw + 10)
        if tl_x2 > tl_x1 + 20:
            c.create_line(tl_x1 + 2, tl_y, tl_x2 - 2, tl_y, fill=p["track"], width=6, capstyle=tk.ROUND, **kw)
            if has_dur:
                tl_kx = tl_x1 + tl_frac * (tl_x2 - tl_x1)
                if tl_kx > tl_x1 + 3:
                    prog_col = "#4ade80" if is_playing else p["accent"]
                    c.create_line(tl_x1 + 2, tl_y, tl_kx, tl_y, fill=prog_col, width=6, capstyle=tk.ROUND, **kw)
                if can_seek:
                    sk_dot = get_dot_photo(13, p["card"], p["text"], p["border"])
                    self._photo_refs.append(sk_dot)
                    c.create_image(tl_kx, tl_y, image=sk_dot, **kw)
                    if register_hb:
                        self._seek_slider_box = (tl_x1, tl_y - 10, tl_x2, tl_y + 10)
                elif register_hb:
                    self._seek_slider_box = None
            elif has_media:
                bar_col = "#4ade80" if is_playing else p["warn"]
                c.create_line(tl_x1 + 2, tl_y, tl_x2 - 2, tl_y, fill=bar_col, width=5, capstyle=tk.ROUND, **kw)
                if register_hb:
                    self._seek_slider_box = None
            elif register_hb:
                self._seek_slider_box = None
        elif register_hb:
            self._seek_slider_box = None

        # Material Symbols Rounded transport in the shared capsule.
        cx = ox + W // 2
        cy = y + 150
        side_w, main_w, hit_h = 44, 52, 44
        main_left = cx - main_w // 2
        main_right = main_left + main_w
        left, right = main_left - side_w, main_right + side_w
        top, bottom = cy - hit_h // 2, cy + hit_h // 2
        self._draw_rrect(left - 3, top - 2, right + 3, bottom + 2, 24,
                         p["card"], p["inner"], "", tags=page_tag)
        play_bg, play_fg = ("#4ade80", "#08120c") if has_media else (p["accent"], p["accent_fg"])
        self._draw_rrect(main_left, top, main_right, bottom, 22, p["inner"], play_bg, "", tags=page_tag)
        for x1, x2, kind, action, fg, bg in (
            (left, main_left, "prev", "prev_track", p["text"], p["inner"]),
            (main_left, main_right, "pause" if is_playing else "play", "play_pause", play_fg, play_bg),
            (main_right, right, "next", "next_track", p["text"], p["inner"]),
        ):
            self._draw_media_glyph(kind, 24, (x1 + x2) / 2, cy, fg, bg, page_tag)
            if register_hb:
                self._hb(x1, top, x2, bottom, lambda method=action: self._media_action(method))

        if register_hb:
            self._vol_slider_box = None
            self._app_vol_sliders = []
            self._media_list_view = None

        y += np_h + 6

        # ===========================================================
        # CARD 2: UP NEXT / SUGGESTIONS (Browser Bridge w/ Thumbnails)
        # ===========================================================
        queue_items = md.get("queue") or []
        suggested_items = md.get("suggestions") or []
        if md.get("bridge_queue_kind") == "suggestions":
            suggested_items = suggested_items or queue_items
            queue_items = []
        lists = {"queue": queue_items, "suggestions": suggested_items}
        if queue_items or suggested_items:
            client_id = md.get("bridge_client_id", "")
            scope = (client_id, md.get("bridge_source"))
            if register_hb and scope != self._media_list_scope:
                self._media_list_scope = scope
                self._media_list_kind = "queue"
                self._media_list_offsets = {"queue": 0, "suggestions": 0}
            q_kind = self._media_list_kind
            if not lists[q_kind]:
                q_kind = "queue" if queue_items else "suggestions"
            q_all_items = lists[q_kind]
            has_tabs = bool(queue_items and suggested_items)
            q_header_h = 60 if has_tabs else 28
            q_row_h = 44
            viewport_h = max_h if max_h is not None else self._canvas_h
            layout_y = y if is_wing else y + self._scroll_y
            available_h = viewport_h - layout_y - q_header_h - 16
            if len(q_all_items) * q_row_h > available_h or len(q_all_items) > 6:
                available_h -= 28
            visible_rows = max(1, min(6, available_h // q_row_h, len(q_all_items)))
            max_offset = len(q_all_items) - visible_rows
            offset = min(self._media_list_offsets[q_kind], max_offset)
            q_items = q_all_items[offset:offset + visible_rows]
            q_src = str(md.get("bridge_source") or "QUEUE").replace("_", " ").upper()
            hdr_prefix = "SUGGESTED" if q_kind == "suggestions" else "UP NEXT"
            is_yt = ("youtube" in str(md.get("bridge_source") or "").lower() and "music" not in str(md.get("bridge_source") or "").lower())
            thumb_w = 44 if is_yt else 32
            thumb_h = 28 if is_yt else 32
            q_h = q_header_h + visible_rows * q_row_h + (28 if max_offset else 0) + 6
            self._draw_rrect(ox + pad, y, ox + W - pad, y + q_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
            c.create_text(
                ox + pad + 10, y + 14,
                text=f"{hdr_prefix} - {q_src}",
                fill=p["muted"], font=self._f_ui(8), anchor="w", **kw,
            )
            c.create_text(
                ox + W - pad - 10, y + 14,
                text=f"{offset + 1}-{offset + visible_rows} / {len(q_all_items)}" if max_offset else f"{len(q_all_items)} TRACKS",
                fill=p["muted"], font=self._f_mono(7), anchor="e", **kw,
            )
            if has_tabs:
                self._draw_seg_row(
                    ox + pad + 8, ox + W - pad - 8, y + 28, y + 52,
                    [
                        ("Up Next", lambda: self._select_media_list("queue"), q_kind == "queue"),
                        ("Suggested", lambda: self._select_media_list("suggestions"), q_kind == "suggestions"),
                    ],
                    font=self._f_ui(8), parent_bg=p["card"], tags=page_tag, register_hb=register_hb,
                )
            if register_hb:
                self._media_list_offsets[q_kind] = offset
                self._media_list_view = (q_kind, ox + pad, y, ox + W - pad, y + q_h, visible_rows, max_offset)
            qy = y + q_header_h
            thumb_fn = getattr(nochi_ui, "get_queue_thumb_photo", None)
            for q_pos, q_it in enumerate(q_items):
                q_idx = int(q_it.get("index", q_pos + offset))
                q_cur = bool(q_it.get("active"))
                q_tit = str(q_it.get("title") or "Untitled")
                q_art = str(q_it.get("artist") or "")
                q_dur = float(q_it.get("duration_sec") or 0.0)
                q_thumb_url = str(q_it.get("thumbnail") or "")
                row_h_inner = 38
                row_bg = p["btn"] if q_cur else p["inner"]
                self._draw_rrect(
                    ox + pad + 8, qy, ox + W - pad - 8, qy + row_h_inner, 10,
                    p["card"], row_bg, "", tags=page_tag,
                )
                if q_cur:
                    c.create_line(
                        ox + pad + 11, qy + 7, ox + pad + 11, qy + row_h_inner - 7,
                        fill="#4ade80", width=3, capstyle=tk.ROUND, **kw,
                    )
                tx = ox + pad + (17 if q_cur else 14)
                ty = qy + (row_h_inner - thumb_h) / 2.0
                if q_thumb_url:
                    self._fetch_queue_thumb_async(q_thumb_url)
                t_bytes = self._queue_thumb_bytes.get(q_thumb_url) if q_thumb_url else None
                t_ph = None
                if callable(thumb_fn):
                    try:
                        t_ph = thumb_fn(t_bytes, q_thumb_url or f"q_{q_pos}", thumb_w, thumb_h, 7, row_bg, p["card"])
                    except Exception:
                        t_ph = None
                if t_ph is not None:
                    self._photo_refs.append(t_ph)
                    c.create_image(tx, ty, image=t_ph, anchor="nw", **kw)
                else:
                    self._draw_rrect(tx, ty, tx + thumb_w, ty + thumb_h, 7, row_bg, p["card"], "", tags=page_tag)

                text_x = tx + thumb_w + 9
                q_dstr = "PLAY" if q_cur else (self._fmt_mmss(q_dur) if q_dur > 0.0 else "")
                dur_font = self._f_mono(7)
                dur_w = self._measure_text(dur_font, q_dstr) + 8 if q_dstr else 0
                text_max_w = max(56, (ox + W - pad - 14 - dur_w) - text_x)
                c.create_text(
                    text_x, qy + (12 if q_art else 19),
                    text=self._truncate_text(q_tit, self._f_ui(8, "bold"), text_max_w),
                    fill=p["text"], font=self._f_ui(8, "bold"), anchor="w", **kw,
                )
                if q_art:
                    c.create_text(
                        text_x, qy + 26,
                        text=self._truncate_text(q_art, self._f_ui(7, "normal"), text_max_w),
                        fill=p["muted"], font=self._f_ui(7, "normal"), anchor="w", **kw,
                    )
                c.create_text(
                    ox + W - pad - 14, qy + row_h_inner / 2.0, text=q_dstr,
                    fill="#4ade80" if q_cur else p["muted"], font=dur_font, anchor="e", **kw,
                )
                if register_hb:
                    self._hb(
                        ox + pad + 8, qy, ox + W - pad - 8, qy + row_h_inner,
                        lambda idx2=q_idx, url=q_it.get("url", ""), title=q_tit:
                            self._media_action("play_queue_index", idx2, client_id, url, title),
                    )
                qy += q_row_h
            if max_offset:
                for glyph, step, x, enabled in (
                    ("up", -1, ox + pad + 8, offset > 0),
                    ("down", 1, ox + W - pad - 42, offset < max_offset),
                ):
                    if enabled:
                        self._draw_btn(
                            x, qy, x + 34, qy + 24, "",
                            lambda direction=step: self._scroll_media_list(direction, page=True),
                            glyph=glyph, r=9, parent_bg=p["card"],
                            tags=page_tag, register_hb=register_hb,
                        )
            y += q_h + 10
        elif recent := (md.get("recent_tracks") or [])[:4]:
            rec_row_h = 24
            rec_h = 26 + len(recent) * rec_row_h + 6
            self._draw_rrect(ox + pad, y, ox + W - pad, y + rec_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
            c.create_text(
                ox + pad + 10, y + 13,
                text=f"RECENTLY PLAYED ({len(recent)})",
                fill=p["muted"], font=self._f_ui(8), anchor="w", **kw,
            )
            ry = y + 25
            for r_idx, tr in enumerate(recent):
                r_tit = str(tr.get("title") or "Untitled")
                r_art = str(tr.get("artist") or tr.get("app_name") or "")
                r_tm = str(tr.get("time") or "")
                line_txt = f"{r_tit} - {r_art}" if r_art else r_tit
                c.create_text(
                    ox + pad + 12, ry + 10,
                    text=self._truncate_text(line_txt, self._f_ui(8), max(60, (W - 2 * pad) - 62)),
                    fill=p["text"] if r_idx == 0 else p["muted"], font=self._f_ui(8), anchor="w", **kw,
                )
                if r_tm:
                    c.create_text(
                        ox + W - pad - 10, ry + 10,
                        text=r_tm, fill=p["muted"], font=self._f_mono(7), anchor="e", **kw,
                    )
                ry += rec_row_h
            y += rec_h + 10
        return y

    def _render_home_page(self, y, W, pad, ox=0, page_tag="page_cur", sliding=False, register_hb=True):
        """Main HOME tab: SYSTEM, DEVICES, QUOTA, PASS, AGENTS."""
        c = self.canvas
        p = self.pal
        kw = {"tags": page_tag} if page_tag else {}
        hdr_h = 38

        # ===========================================================
        # SECTION 1: SYSTEM (Card with 3 horizontal supersampled rings)
        # ===========================================================
        sys_h = 74
        self._draw_rrect(ox + pad, y, ox + W - pad, y + sys_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
        c.create_text(ox + pad + 10, y + 11, text="SYSTEM", fill=p["muted"], font=self._f_ui(9), anchor="w", **kw)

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
            rx = ox + pad + idx * col_w_sys + (col_w_sys - content_w) / 2.0
            pct_i = max(0, min(100, int(round(pct))))
            col = p["err"] if pct >= 90 else (p["warn"] if pct >= 80 else p["accent"])
            ph = get_ring_photo(pct_i, ring_sz, ring_st, p["card"], p["track"], col)
            self._photo_refs.append(ph)
            rcx = rx + ring_sz / 2.0
            rcy = gy + ring_sz / 2.0
            c.create_image(rcx, rcy, image=ph, **kw)
            c.create_text(rcx, rcy, text=str(pct_i), fill=p["text"], font=self._f_mono(9), **kw)
            tx = rx + ring_sz + 8
            c.create_text(tx, gy + 14, text=top_t, anchor="w", fill=p["text"], font=self._f_ui(9), **kw)
            c.create_text(tx, gy + 30, text=sub_t, anchor="w", fill=p["muted"], font=self._f_mono(8), **kw)

        y += sys_h + 6

        # ===========================================================
        # SECTION 2: DEVICES (Adaptive connected-only strip + SCAN)
        # ===========================================================
        devs = [d for d in self.devices_data if d.get("connected")][:4]
        pad_x, pad_y, gap, cell_h = 6, 6, 4, 38
        dev_h = (26 + cell_h + pad_y) if devs else 48
        self._draw_rrect(ox + pad, y, ox + W - pad, y + dev_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)

        c.create_text(
            ox + pad + 10, y + 13,
            text=f"DEVICES ({len(devs)})" if devs else "DEVICES",
            fill=p["text"], font=self._f_ui(9), anchor="w", **kw,
        )
        self._draw_btn(
            ox + W - pad - 58, y + 4, ox + W - pad - 8, y + 22,
            "..." if self._batt_ui_busy else "SCAN",
            lambda: self._trigger_batt_poll(force=True, reason="manual"),
            r=9, font=self._f_ui(7), parent_bg=p["card"], tags=page_tag, register_hb=register_hb,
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
                dx1 = ox + pad + pad_x + idx * (cell_w + gap)
                dx2 = dx1 + cell_w
                dy1 = y + 26
                dy2 = dy1 + cell_h
                lv = d.get("level")
                chg = bool(d.get("charging"))
                tr = str(d.get("transport") or "")
                if chg or (lv is not None and lv >= 100):
                    fg, out_c = "#4ade80", ""
                elif lv is not None and lv <= 15:
                    fg, out_c = p["err"], p["err"]
                elif lv is not None and lv <= 25:
                    fg, out_c = p["warn"], p["warn"]
                else:
                    fg, out_c = p["accent"], ""
                self._draw_rrect(dx1, dy1, dx2, dy2, 7, p["card"], p["inner"], out_c, tags=page_tag)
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
                    c.create_image(rcx, rcy, image=rph, **kw)
                    c.create_image(rcx, rcy, image=led, **kw)
                    c.create_text(tx, dy1 + 11, text=disp_name, anchor="w",
                                  fill=p["text"], font=name_font, **kw)
                    c.create_text(tx, dy1 + 25, text=disp_tr, anchor="w",
                                  fill="#4ade80" if chg else p["muted"], font=tr_font, **kw)
                else:
                    pct_v = max(0, min(100, int(lv)))
                    rph = get_ring_photo(pct_v, 26, 3, p["inner"], p["track"], fg)
                    self._photo_refs.append(rph)
                    c.create_image(rcx, rcy, image=rph, **kw)
                    if pct_v < 100:
                        c.create_text(rcx, rcy, text=str(pct_v),
                                      fill=p["text"], font=self._f_mono(7), **kw)
                    c.create_text(tx, dy1 + 11, text=disp_name, anchor="w",
                                  fill=p["text"], font=name_font, **kw)
                    c.create_text(tx, dy1 + 25, text=disp_tr, anchor="w",
                                  fill="#4ade80" if chg else p["muted"], font=tr_font, **kw)
        else:
            c.create_text(
                ox + pad + 12, y + 35,
                text="Scanning devices..." if self._batt_ui_busy else "No active wireless devices",
                anchor="w", fill=p["muted"], font=self._f_mono(8), **kw,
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
            if not sliding:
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

            # Precompute available height so PASS + AGENTS stay comfortably visible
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
            self._draw_rrect(ox + pad, y, ox + W - pad, y + q_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)

            q_hdr_txt = f"QUOTA ({n_acc})" if n_acc else "QUOTA"
            q_hdr_font = self._f_ui(9)
            c.create_text(ox + pad + 10, y + 13, text=q_hdr_txt,
                          fill=p["text"], font=q_hdr_font, anchor="w", **kw)
            if self._new_slot_badge_text and now_m < self._new_slot_badge_until:
                badge_x = ox + pad + 10 + self._measure_text(q_hdr_font, q_hdr_txt) + 8
                c.create_text(badge_x, y + 13, text=self._new_slot_badge_text,
                              fill="#4ade80", font=self._f_mono(8), anchor="w", **kw)

            self._draw_btn(
                ox + W - pad - 54, y + 4, ox + W - pad - 8, y + 22,
                "..." if self._quota_busy else "SYNC",
                lambda: self._refresh_quota_async(manual=True),
                r=9, font=self._f_ui(7), parent_bg=p["card"], tags=page_tag, register_hb=register_hb,
            )
            status_txt = self._quota_notice if (self._quota_notice and now_m < self._quota_notice_until) else self._quota_time_str
            status_col = p["accent"] if (self._quota_notice and now_m < self._quota_notice_until) else p["muted"]
            c.create_text(ox + W - pad - 60, y + 13, text=status_txt, anchor="e",
                          fill=status_col, font=self._f_mono(8), **kw)

            ay0 = y + 26
            if not sliding:
                self._quota_vp_box = (pad, y, W - pad, y + q_h)
                self._q_canvas.delete("all")
                self._q_photo_refs = []
                self._q_hitboxes = []
                self._quota_sb_geom = None

            if not display_cards:
                if not sliding:
                    self._quota_scroll_y = 0
                    self._quota_max_scroll = 0
                    self._quota_total_h = 0
                c.create_text(ox + pad + 12, ay0 + 12, text="Loading accounts..." if self._quota_busy else "No accounts found",
                              fill=p["muted"], font=self._f_mono(8), anchor="w", **kw)
            else:
                best_idx = self._best_quota_index(display_cards)

                inner_q_w = (W - 2 * pad) - (24 if needs_scroll else 16)
                use_q_child = (needs_scroll and not sliding)
                if use_q_child:
                    target_c = self._q_canvas
                    target_refs = self._q_photo_refs
                    target_hb = self._q_hitboxes
                    orig_x, orig_y = 0, 0
                    card_tag = None
                    target_c.configure(bg=p["card"])
                else:
                    target_c = c
                    target_refs = self._photo_refs
                    target_hb = self._hitboxes if register_hb else None
                    orig_x, orig_y = ox + pad + 8, ay0
                    card_tag = page_tag
                    if not sliding:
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
                max_slide_y = (ay0 + vp_h) if (needs_scroll and sliding) else None
                if n_cards % 2 == 1:
                    hero_idx = best_idx if best_idx >= 0 else 0
                    hero_qr = display_cards[hero_idx]
                    hero_best = (hero_idx == best_idx)
                    if max_slide_y is None or (orig_y + acc_h) <= max_slide_y + 2:
                        self._draw_quota_card(
                            target_c, target_refs, target_hb,
                            orig_x, orig_y, orig_x + inner_q_w, orig_y + acc_h,
                            hero_qr, account_indices.get(id(hero_qr), hero_idx), hero_best, _is_new_acc(hero_qr), True, W,
                            tags=card_tag,
                        )
                    rest_indices.remove(hero_idx)
                    first_grid_row = 1

                sub_w = (inner_q_w - gap_q) / 2.0
                for gi, i in enumerate(rest_indices):
                    qr = display_cards[i]
                    rr, cc = divmod(gi, 2)
                    qx1 = orig_x + cc * (sub_w + gap_q)
                    qy1 = orig_y + (first_grid_row + rr) * (acc_h + row_gap_q)
                    if max_slide_y is not None and (qy1 + acc_h) > max_slide_y + 2:
                        continue
                    is_best = (i == best_idx)
                    self._draw_quota_card(
                        target_c, target_refs, target_hb,
                        qx1, qy1, qx1 + sub_w, qy1 + acc_h,
                        qr, account_indices.get(id(qr), i), is_best, _is_new_acc(qr), False, W,
                        tags=card_tag,
                    )

                if use_q_child:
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
                elif needs_scroll and sliding:
                    sb_x = ox + W - pad - 9
                    sb_y1 = ay0 + 2
                    sb_y2 = ay0 + vp_h - 2
                    c.create_line(sb_x, sb_y1, sb_x, sb_y2, fill=p["track"], width=4, capstyle=tk.ROUND, **kw)

            y += q_h + 6

        # ===========================================================
        # SECTION 4: PASS (Compact Proton Pass card)
        # ===========================================================
        if show_pass_sec:
            pass_h = 86
            self._draw_rrect(ox + pad, y, ox + W - pad, y + pass_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
            c.create_text(ox + pad + 10, y + 12, text="PASS", fill=p["text"], font=self._f_ui(9), anchor="w", **kw)
            bx4 = ox + pad + 52
            for ln in (12, 16, 20):
                def _set_len(l=ln):
                    self.pass_len = l
                    self._gen_pass_and_copy()
                self._draw_btn(bx4, y + 4, bx4 + 28, y + 20, str(ln), _set_len,
                               active=(self.pass_len == ln), r=8, font=self._f_mono(7), parent_bg=p["card"],
                               tags=page_tag, register_hb=register_hb)
                bx4 += 32

            now_m = time.monotonic()
            copy_lbl = self._copy_status if (now_m < self._copy_until) else ""
            if copy_lbl:
                c.create_text(ox + W - pad - 10, y + 12, text=copy_lbl, anchor="e", fill=p["accent"], font=self._f_mono(8), **kw)

            py1, py2 = y + 26, y + 52
            gen_w = 60
            px1, px2 = ox + pad + 8, ox + W - pad - gen_w - 14
            self._draw_rrect(px1, py1, px2, py2, 10, p["card"], p["inner"], "", tags=page_tag)
            c.create_text((px1 + px2) / 2, (py1 + py2) / 2, text=self.current_pass or "---",
                          fill=p["text"], font=self._f_mono(11), anchor="center", **kw)

            def _copy_pass():
                self._copy_to_clipboard(self.current_pass, sensitive=False)
                self._copy_status = f"COPIED {time.strftime('%H:%M:%S')}"
                self._copy_until  = time.monotonic() + 3.0
                self._render()

            if register_hb:
                self._hb(px1, py1, px2, py2, _copy_pass)
            self._draw_btn(ox + W - pad - gen_w - 8, py1, ox + W - pad - 8, py2, "GEN", self._gen_pass_and_copy,
                           active=True, r=12, font=self._f_ui(9), parent_bg=p["card"], tags=page_tag, register_hb=register_hb)

            # 3 horizontal history slots
            hy1, hy2 = y + 58, y + 78
            h_gap = 4
            hw = ((W - 2 * pad) - 16 - 2 * h_gap) / 3.0
            for idx in range(3):
                hx1 = ox + pad + 8 + idx * (hw + h_gap)
                hx2 = hx1 + hw
                val = self.pass_history[idx] if idx < len(self.pass_history) else "---"
                self._draw_rrect(hx1, hy1, hx2, hy2, 9, p["card"], p["inner"], "", tags=page_tag)
                c.create_text((hx1 + hx2) / 2, (hy1 + hy2) / 2, text=val,
                              fill=p["muted"], font=self._f_mono(7 if len(val) > 12 else 8), **kw)
                if val != "---" and register_hb:
                    def _copy_h(hh=val):
                        self._copy_to_clipboard(hh, sensitive=False)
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
                self._draw_rrect(ox + pad, y, ox + W - pad, y + bar_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
                dot_c = "#38bdf8" if run_c > 0 else ("#4ade80" if done_c > 0 else (p["warn"] if wait_c > 0 else p["track"]))
                pulse_hi = (self._pulse_phase % 2 == 1)
                ag_glow = (1.0 if pulse_hi else 0.3) if (run_c > 0 or done_c > 0) else (0.35 if wait_c > 0 else 0.0)
                ld = get_led_photo(10, p["card"], dot_c, ag_glow)
                self._photo_refs.append(ld)
                c.create_image(ox + pad + 14, y + bar_h / 2, image=ld, **kw)
                c.create_text(ox + pad + 26, y + bar_h / 2, text="AGENTS", fill=p["text"], font=self._f_ui(9), anchor="w", **kw)
                parts = []
                if run_c > 0: parts.append(f"{run_c} RUN")
                if done_c > 0: parts.append(f"{done_c} DONE")
                if wait_c > 0: parts.append(f"{wait_c} WAIT")
                if not parts: parts.append(f"{idle_c} IDLE" if idle_c > 0 else "IDLE")
                part_col = "#7dd3fc" if run_c > 0 else ("#4ade80" if done_c > 0 else p["muted"])
                c.create_text(ox + pad + 90, y + bar_h / 2, text=" | ".join(parts),
                              fill=part_col, font=self._f_mono(8), anchor="w", **kw)
                self._draw_btn(ox + W - pad - 30, y + 5, ox + W - pad - 8, y + 23, "v", _toggle_ag,
                               r=4, font=self._f_mono(8), muted=True, parent_bg=p["card"],
                               tags=page_tag, register_hb=register_hb)
                if register_hb:
                    self._hb(ox + pad, y, ox + W - pad - 32, y + bar_h, _toggle_ag)
                y += bar_h + 10
            else:
                _st_rank = {"RUN": 0, "DONE": 1, "WAIT": 2}
                groups = sorted(
                    ag.get("groups", []),
                    key=lambda g: _st_rank.get(g.get("state", "IDLE"), 3),
                )[:6]
                row_count = sum(1 + min(len(g.get("children", [])), 5) for g in groups)
                ag_h = 28 + (20 if ticker else 0) + max(1, row_count) * 24 + 10
                self._draw_rrect(ox + pad, y, ox + W - pad, y + ag_h, _DWM_PANEL_R, p["bg"], p["card"], p["border"], tags=page_tag)
                dot_c = "#38bdf8" if run_c > 0 else ("#4ade80" if done_c > 0 else (p["warn"] if wait_c > 0 else p["track"]))
                pulse_hi = (self._pulse_phase % 2 == 1)
                ag_glow = (1.0 if pulse_hi else 0.3) if (run_c > 0 or done_c > 0) else (0.35 if wait_c > 0 else 0.0)
                ld = get_led_photo(10, p["card"], dot_c, ag_glow)
                self._photo_refs.append(ld)
                c.create_image(ox + pad + 14, y + 13, image=ld, **kw)
                if done_c > 0:
                    hdr_parts = []
                    if run_c > 0: hdr_parts.append(f"{run_c} RUN")
                    hdr_parts.append(f"{done_c} DONE")
                    if wait_c > 0: hdr_parts.append(f"{wait_c} WAIT")
                    ag_hdr_title = "AGENTS (%s)" % (" / ".join(hdr_parts))
                else:
                    ag_hdr_title = f"AGENTS ({run_c} RUN / {wait_c} WAIT)"
                c.create_text(ox + pad + 26, y + 13, text=ag_hdr_title,
                              fill=p["text"], font=self._f_ui(9), anchor="w", **kw)
                self._draw_btn(ox + W - pad - 30, y + 5, ox + W - pad - 8, y + 23, "^", _toggle_ag,
                               r=4, font=self._f_mono(8), muted=True, parent_bg=p["card"],
                               tags=page_tag, register_hb=register_hb)
                if register_hb:
                    self._hb(ox + pad, y, ox + W - pad - 32, y + 26, _toggle_ag)
                cy_a = y + 26
                if ticker:
                    c.create_text(ox + pad + 10, cy_a + 8, text=ticker[:68], fill=p["muted"], font=self._f_mono(8), anchor="w", **kw)
                    cy_a += 20
                if not groups:
                    c.create_text(ox + pad + 12, cy_a + 10, text="No active agent sessions",
                                  fill=p["muted"], font=self._f_mono(8), anchor="w", **kw)
                else:
                    for grp in groups:
                        st = grp.get("state", "IDLE")
                        scol = "#7dd3fc" if st == "RUN" else ("#4ade80" if st == "DONE" else (p["warn"] if st == "WAIT" else p["muted"]))
                        self._draw_rrect(ox + pad + 8, cy_a, ox + W - pad - 8, cy_a + 21, 5, p["card"], p["inner"], p["border"], tags=page_tag)
                        row_dot_c = "#38bdf8" if st == "RUN" else ("#4ade80" if st == "DONE" else (p["warn"] if st == "WAIT" else p["muted"]))
                        row_glow = (1.0 if pulse_hi else 0.25) if st in ("RUN", "DONE") else (0.40 if st == "WAIT" else 0.0)
                        rld = get_led_photo(8, p["inner"], row_dot_c, row_glow)
                        self._photo_refs.append(rld)
                        c.create_image(ox + pad + 16, cy_a + 10, image=rld, **kw)
                        c.create_text(ox + pad + 24, cy_a + 10, text=f"[{grp.get('kind','CHAT')}] {grp.get('title','')[:32]}",
                                      fill=p["text"], font=self._f_ui(8), anchor="w", **kw)
                        c.create_text(ox + W - pad - 14, cy_a + 10, text=f"{st} {fmt_age_short(grp.get('ts', 0))}",
                                      fill=scol, font=self._f_mono(8), anchor="e", **kw)
                        cy_a += 24
                        for ch in grp.get("children", [])[:5]:
                            cs = ch.get("state", "IDLE")
                            cc = "#7dd3fc" if cs == "RUN" else ("#4ade80" if cs == "DONE" else (p["warn"] if cs == "WAIT" else p["muted"]))
                            c.create_rectangle(ox + pad + 16, cy_a + 3, ox + pad + 18, cy_a + 18, fill=cc, outline="", **kw)
                            c.create_text(ox + pad + 24, cy_a + 10, text=str(ch.get("name", ""))[:26],
                                          fill=p["text"], font=self._f_mono(8), anchor="w", **kw)
                            c.create_text(ox + W - pad - 14, cy_a + 10, text=f"{ch.get('meta','')} {cs} {fmt_age_short(ch.get('ts', 0))}",
                                          fill=cc, font=self._f_mono(8), anchor="e", **kw)
                            cy_a += 24
                y += ag_h + 10
        return y

    def _render(self):
        if not self._alive:
            return
        c = self.canvas
        p = self.pal
        self._photo_refs = []
        self._hitboxes   = []
        self._slider_box = None
        self._vol_slider_box = None
        self._seek_slider_box = None
        if self.active_tab == "media" and not self.show_media:
            self.active_tab = "home"
        c.configure(bg=p["bg"])
        c.delete("all")

        W = self._canvas_w
        H = self._canvas_h
        pad = 10
        y0 = self._panel_top_inset
        hdr_h = 38

        # Outer subtle hairline frame along sides & bottom so OLED island stands out cleanly
        c.create_rectangle(0, 0, W, max(H, self._content_h), fill=p["bg"], outline="")

        if self.active_tab != "home":
            self._quota_vp_box = None
            self._quota_sb_geom = None
            self._quota_scroll_y = 0
            self._quota_max_scroll = 0
            self._quota_total_h = 0
            self._q_canvas.delete("all")
            self._q_photo_refs = []
            self._q_hitboxes = []

        y = y0 + hdr_h + 2 - self._scroll_y
        end_y = self._render_page_by_name(self.active_tab, y, W, pad, ox=0, page_tag="page_cur", sliding=False, register_hb=True)

        # Render fixed Dynamic Island header on top and give its hitboxes priority
        page_hbs = self._hitboxes
        self._hitboxes = []
        self._render_header(W, pad, y0, hdr_h, active_tab_override=self.active_tab, register_hb=True)
        c.tag_raise("hdr")
        self._hitboxes.extend(page_hbs)

        self._content_h = int(end_y + self._scroll_y)
        c.config(scrollregion=(0, 0, W, max(self._content_h, H)))

    # -----------------------------------------------------------------------
    # Canvas events
    # -----------------------------------------------------------------------
    def _on_canvas_configure(self, event):
        if self._animating or self._slide_busy:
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
        # Check sliders (opacity, volume, seek)
        if self._slider_box:
            x1s, y1s, x2s, y2s = self._slider_box
            if (x1s - 6) <= event.x <= (x2s + 6) and y1s <= event.y <= y2s:
                self._drag_target = "opacity"
                self._dragging_slider = True
                self._update_slider(event.x)
                return
        if self._vol_slider_box:
            x1v, y1v, x2v, y2v = self._vol_slider_box
            if (x1v - 6) <= event.x <= (x2v + 6) and y1v <= event.y <= y2v:
                self._drag_target = "vol"
                self._dragging_slider = True
                self._update_vol_slider(event.x, immediate=True)
                return
        if self._seek_slider_box:
            x1k, y1k, x2k, y2k = self._seek_slider_box
            if (x1k - 6) <= event.x <= (x2k + 6) and y1k <= event.y <= y2k:
                self._drag_target = "seek"
                self._dragging_slider = True
                self._update_seek_slider(event.x)
                return
        # Hitbox checks
        for (hx1, hy1, hx2, hy2, action) in self._hitboxes:
            if hx1 <= event.x <= hx2 and hy1 <= event.y <= hy2:
                try:
                    action()
                except Exception:
                    pass
                return
        if _acked_stripped and self._is_open and not self._animating and not self._slide_busy:
            self._render()
            self._fit_panel_size()

    def _on_drag(self, event):
        if self._drag_target == "opacity" and self._slider_box:
            self._update_slider(event.x)
        elif self._drag_target == "vol" and self._vol_slider_box:
            self._update_vol_slider(event.x, immediate=False)
        elif self._drag_target == "seek" and self._seek_slider_box:
            self._update_seek_slider(event.x)

    def _on_release(self, event):
        tgt = self._drag_target
        if not tgt and not self._dragging_slider:
            return
        self._drag_target = None
        self._dragging_slider = False
        if tgt == "opacity":
            _save_config(self)
        elif tgt == "vol":
            self._update_vol_slider(event.x, immediate=True)
            self._trigger_media_poll_soon(160)
        elif tgt == "seek":
            frac = self._seek_drag_frac
            self._seek_drag_frac = None
            if frac is not None:
                self._media_action("seek_fraction", frac)

    def _on_motion(self, event):
        self._pointer_inside = True
        over = False
        for sbox in (self._slider_box, self._vol_slider_box, self._seek_slider_box):
            if sbox:
                x1s, y1s, x2s, y2s = sbox
                if (x1s - 6) <= event.x <= (x2s + 6) and y1s <= event.y <= y2s:
                    over = True
                    break
        if not over:
            for (hx1, hy1, hx2, hy2, _) in self._hitboxes:
                if hx1 <= event.x <= hx2 and hy1 <= event.y <= hy2:
                    over = True
                    break
        cur = "hand2" if over else ""
        if self.canvas.cget("cursor") != cur:
            self.canvas.configure(cursor=cur)

    def _on_wing_click(self, side, event):
        wing = self._wings.get(side)
        if wing is None:
            return
        self._engaged = True
        event.y = wing.canvas.canvasy(event.y)
        self._drag_wing = None
        try:
            wing.win.focus_force()
        except Exception:
            pass
        if wing.slider_box:
            x1s, y1s, x2s, y2s = wing.slider_box
            if (x1s - 6) <= event.x <= (x2s + 6) and y1s <= event.y <= y2s:
                self._drag_wing = side
                self._drag_target = "opacity"
                self._dragging_slider = True
                self._update_slider(event.x, sbox=wing.slider_box)
                return
        if wing.vol_slider_box:
            x1v, y1v, x2v, y2v = wing.vol_slider_box
            if (x1v - 6) <= event.x <= (x2v + 6) and y1v <= event.y <= y2v:
                self._drag_wing = side
                self._drag_target = "vol"
                self._dragging_slider = True
                self._update_vol_slider(event.x, immediate=True, sbox=wing.vol_slider_box)
                return
        if wing.seek_slider_box:
            x1k, y1k, x2k, y2k = wing.seek_slider_box
            if (x1k - 6) <= event.x <= (x2k + 6) and y1k <= event.y <= y2k:
                self._drag_wing = side
                self._drag_target = "seek"
                self._dragging_slider = True
                self._update_seek_slider(event.x, sbox=wing.seek_slider_box)
                return
        for sbox in wing.app_vol_sliders:
            x1a, y1a, x2a, y2a, _, _ = sbox
            if (x1a - 6) <= event.x <= (x2a + 6) and y1a <= event.y <= y2a:
                self._drag_wing = side
                self._drag_target = "app_vol"
                self._drag_app_slider = sbox
                self._dragging_slider = True
                self._update_app_vol_slider(event.x, immediate=True, sbox=sbox)
                return
        for (hx1, hy1, hx2, hy2, action) in list(wing.hitboxes):
            if hx1 <= event.x <= hx2 and hy1 <= event.y <= hy2:
                try:
                    action()
                except Exception as ex:
                    log_line(f"wing {side} click err: {ex}")
                return
        if side == "cfg" and self._cfg_open_dd is not None:
            self._cfg_open_dd = None
            self._render_all_open()

    def _on_wing_drag(self, side, event):
        wing = self._wings.get(side)
        if wing is None or self._drag_wing != side:
            return
        if self._drag_target == "opacity" and wing.slider_box:
            self._update_slider(event.x, sbox=wing.slider_box)
        elif self._drag_target == "vol" and wing.vol_slider_box:
            self._update_vol_slider(event.x, immediate=False, sbox=wing.vol_slider_box)
        elif self._drag_target == "seek" and wing.seek_slider_box:
            self._update_seek_slider(event.x, sbox=wing.seek_slider_box)
        elif self._drag_target == "app_vol" and self._drag_app_slider:
            self._update_app_vol_slider(event.x, immediate=False, sbox=self._drag_app_slider)

    def _on_wing_release(self, side, event):
        wing = self._wings.get(side)
        tgt = self._drag_target
        if not tgt and not self._dragging_slider:
            return
        self._drag_wing = None
        self._drag_target = None
        self._dragging_slider = False
        if tgt == "opacity":
            _save_config(self)
        elif tgt == "vol":
            self._update_vol_slider(event.x, immediate=True, sbox=(wing.vol_slider_box if wing else None))
            self._trigger_media_poll_soon(160)
        elif tgt == "seek":
            frac = self._seek_drag_frac
            self._seek_drag_frac = None
            if frac is not None:
                self._media_action("seek_fraction", frac)
        elif tgt == "app_vol":
            sbox = self._drag_app_slider
            self._drag_app_slider = None
            if sbox is not None:
                self._update_app_vol_slider(event.x, immediate=True, sbox=sbox)
                self._trigger_media_poll_soon(160)

    def _on_wing_motion(self, side, event):
        wing = self._wings.get(side)
        if wing is None:
            return
        event.y = wing.canvas.canvasy(event.y)
        self._pointer_inside = True
        over = False
        for sbox in (wing.slider_box, wing.vol_slider_box, wing.seek_slider_box):
            if sbox:
                x1s, y1s, x2s, y2s = sbox
                if (x1s - 6) <= event.x <= (x2s + 6) and y1s <= event.y <= y2s:
                    over = True
                    break
        if not over:
            for sbox in wing.app_vol_sliders:
                x1a, y1a, x2a, y2a, _, _ = sbox
                if (x1a - 6) <= event.x <= (x2a + 6) and y1a <= event.y <= y2a:
                    over = True
                    break
        if not over:
            for (hx1, hy1, hx2, hy2, _) in wing.hitboxes:
                if hx1 <= event.x <= hx2 and hy1 <= event.y <= hy2:
                    over = True
                    break
        cur = "hand2" if over else ""
        try:
            if wing.canvas.cget("cursor") != cur:
                wing.canvas.configure(cursor=cur)
        except Exception:
            pass

    def _on_wheel(self, event):
        if self._slide_busy:
            return
        if self.active_tab == "media" and self._on_media_list_wheel(event) == "break":
            return "break"
        if self.active_tab == "home" and self._quota_max_scroll > 0 and self._quota_vp_box:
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

    def _select_media_list(self, kind):
        self._media_list_kind = kind
        self._render_media_list()

    def _render_media_list(self):
        if self._wing_open.get("media"):
            self._render_wing("media")
        elif self.active_tab == "media":
            self._render()

    def _scroll_media_list(self, step, page=False):
        if not self._media_list_view:
            return
        kind, _, _, _, _, rows, max_offset = self._media_list_view
        old = self._media_list_offsets[kind]
        offset = max(0, min(max_offset, old + step * (rows if page else 1)))
        if offset != old:
            self._media_list_offsets[kind] = offset
            self._render_media_list()
            return "break"

    def _on_media_wing_wheel(self, event):
        location = event.widget.canvasy(event.y)
        if self._on_media_list_wheel(event, canvas_y=location) == "break":
            return "break"
        return self._on_wing_wheel(event)

    @staticmethod
    def _on_wing_wheel(event):
        if event.delta:
            step = max(1, abs(event.delta) // 40)
            event.widget.yview_scroll(step if event.delta < 0 else -step, "units")
        return "break"

    def _on_media_list_wheel(self, event, canvas_y=None):
        if not self._media_list_view or not event.delta:
            return
        _, x1, y1, x2, y2, _, _ = self._media_list_view
        y = event.y if canvas_y is None else canvas_y
        if x1 <= event.x <= x2 and y1 <= y <= y2:
            steps = max(1, abs(event.delta) // 120)
            return self._scroll_media_list(steps if event.delta < 0 else -steps)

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

    def _update_slider(self, mx, sbox=None):
        box = sbox or self._slider_box
        if not box:
            return
        x1s, _, x2s, _ = box
        frac = max(0.0, min(1.0, (mx - x1s) / max(1, x2s - x1s)))
        self.opacity = round(0.60 + frac * 0.40, 2)
        try:
            self._panel.attributes("-alpha", self.opacity)
        except Exception:
            pass
        for _ws in ("media", "cfg"):
            if self._wing_open.get(_ws):
                try:
                    self._wings[_ws].win.attributes("-alpha", self.opacity)
                except Exception:
                    pass
        self._render_all_open()

    def _update_vol_slider(self, mx, immediate=False, sbox=None):
        box = sbox or self._vol_slider_box
        if not box:
            return
        x1v, _, x2v, _ = box
        frac = max(0.0, min(1.0, (mx - x1v) / max(1, x2v - x1v)))
        if not isinstance(self._media_data, dict):
            self._media_data = dict(_DEFAULT_MEDIA_DATA)
        self._media_data["vol"] = frac
        self._media_data["muted"] = False
        self._render_all_open()
        now_m = time.monotonic()
        if immediate or (now_m - self._vol_drag_last_ts) >= 0.04:
            self._vol_drag_last_ts = now_m
            mon = self.media_mon
            if mon is not None and hasattr(mon, "set_volume"):
                def _apply_vol(f=frac):
                    try:
                        mon.set_volume(f)
                    except Exception as ex:
                        log_line(f"set_volume err: {ex}")
                threading.Thread(target=_apply_vol, daemon=True, name="NochiVolSet").start()

    def _update_seek_slider(self, mx, sbox=None):
        box = sbox or self._seek_slider_box
        if not box:
            return
        x1k, _, x2k, _ = box
        frac = max(0.0, min(1.0, (mx - x1k) / max(1, x2k - x1k)))
        self._seek_drag_frac = frac
        self._render_all_open()

    def _update_app_vol_slider(self, mx, immediate=False, sbox=None):
        if not sbox:
            return
        x1a, _, x2a, _, pids, app_key = sbox
        frac = max(0.0, min(1.0, (mx - x1a) / max(1, x2a - x1a)))
        if isinstance(self._media_data, dict):
            for av in (self._media_data.get("app_volumes") or []):
                if av.get("key") == app_key or av.get("name") == app_key:
                    av["vol"] = frac
                    av["muted"] = False
                    break
        self._render_all_open()
        now_m = time.monotonic()
        if immediate or (now_m - self._app_vol_drag_last_ts) >= 0.04:
            self._app_vol_drag_last_ts = now_m
            mon = self.media_mon
            if mon is not None and hasattr(mon, "set_app_volume"):
                def _apply_av(p_ids=list(pids), f=frac):
                    try:
                        mon.set_app_volume(p_ids, f)
                    except Exception as ex:
                        log_line(f"set_app_volume err: {ex}")
                threading.Thread(target=_apply_av, daemon=True, name="NochiAppVolSet").start()

    @staticmethod
    def _yarc_bridge_paths():
        ext_id = "ejjmneamleddhnnjlbimjcenjlgkeoap"
        ext_ver = "1.0.0_0"
        appdata = os.environ.get("APPDATA") or ""
        if not appdata:
            return
        for app_folder in ("YARC Work", "YARC Work (dev)"):
            prof_root = os.path.join(appdata, app_folder, "Profiles")
            try:
                with os.scandir(prof_root) as entries:
                    for profile in entries:
                        if profile.is_dir(follow_symlinks=False):
                            yield os.path.join(profile.path, "Extensions", ext_id, ext_ver)
            except OSError:
                continue

    def _install_bridge_to_yarc_profiles(self, bridge_dir):
        """Auto-install browser_bridge into all YARC Work profile Extensions folders."""
        import shutil
        if not all(os.path.isfile(os.path.join(bridge_dir, fn)) for fn in _BROWSER_BRIDGE_FILES):
            return 0
        installed = 0
        for dest in self._yarc_bridge_paths():
            try:
                os.makedirs(dest, exist_ok=True)
                for fn in _BROWSER_BRIDGE_FILES:
                    shutil.copy2(os.path.join(bridge_dir, fn), os.path.join(dest, fn))
                installed += 1
            except OSError as ex:
                log_line(f"yarc bridge install err: {ex}")
        return installed

    def _install_bridge_to_spicetify(self):
        """Copy Spicetify nochi_bridge.js and register it in config-xpui.ini (no admin apply)."""
        src_js = os.path.join(_BUNDLE_DIR, "spicetify_bridge", "nochi_bridge.js")
        if not os.path.isfile(src_js):
            src_js = os.path.join(_APP_DIR, "spicetify_bridge", "nochi_bridge.js")
        if not os.path.isfile(src_js):
            return False
        appdata = os.environ.get("APPDATA", "")
        if not appdata:
            return False
        sp_dir = os.path.join(appdata, "spicetify")
        cfg_ini = os.path.join(sp_dir, "config-xpui.ini")
        if not os.path.isfile(cfg_ini):
            return False
        ext_dir = os.path.join(sp_dir, "Extensions")
        import shutil
        try:
            os.makedirs(ext_dir, exist_ok=True)
            shutil.copy2(src_js, os.path.join(ext_dir, "nochi_bridge.js"))
            with open(cfg_ini, "r", encoding="utf-8") as fh:
                lines = fh.readlines()
            updated = False
            out_lines = []
            for line in lines:
                stripped = line.lstrip()
                if stripped.startswith("extensions") and "=" in stripped:
                    key_part, val_part = line.split("=", 1)
                    eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                    cur_exts = [e.strip() for e in val_part.strip().split("|") if e.strip()]
                    if "nochi_bridge.js" not in cur_exts:
                        cur_exts.append("nochi_bridge.js")
                        line = f"{key_part}= {'|'.join(cur_exts)}{eol}"
                        updated = True
                out_lines.append(line)
            if updated:
                with open(cfg_ini, "w", encoding="utf-8", newline="") as fh:
                    fh.writelines(out_lines)
            return True
        except OSError as ex:
            log_line(f"spicetify bridge install err: {ex}")
            return False

    def _auto_setup_bridge(self):
        """1-click bridge setup: auto-install into Y-Arc + Spicetify, or open Chromium Extensions."""
        bridge_dir = os.path.join(_BUNDLE_DIR, "browser_bridge")
        if not os.path.isdir(bridge_dir):
            bridge_dir = os.path.join(_APP_DIR, "browser_bridge")
        self._copy_to_clipboard(bridge_dir, sensitive=False)
        n_yarc = self._install_bridge_to_yarc_profiles(bridge_dir)
        has_sp = self._install_bridge_to_spicetify()
        if n_yarc > 0 or has_sp:
            if n_yarc > 0 and has_sp:
                self._bridge_setup_msg = f"Restart Y-Arc ({n_yarc}) + spicetify apply"
            elif n_yarc > 0:
                self._bridge_setup_msg = f"Installed to Y-Arc ({n_yarc} profiles) - Restart Y-Arc"
            else:
                self._bridge_setup_msg = "Installed to Spicetify - Run spicetify apply"
            self._bridge_setup_until = time.monotonic() + 14.0
        else:
            self._bridge_setup_msg = "Path copied! Click Load Unpacked -> Ctrl+V"
            self._bridge_setup_until = time.monotonic() + 14.0

            def _launch():
                opened_ext = False
                try:
                    import subprocess
                    candidates = [
                        (r"C:\Program Files\imput\Helium\Application\chrome.exe", "chrome://extensions"),
                        (os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"), "chrome://extensions"),
                        (r"C:\Program Files\Google\Chrome\Application\chrome.exe", "chrome://extensions"),
                        (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "edge://extensions"),
                        (r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", "edge://extensions"),
                        (os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"), "brave://extensions"),
                    ]
                    for exe, ext_url in candidates:
                        if os.path.isfile(exe):
                            subprocess.Popen([exe, ext_url], close_fds=True)
                            opened_ext = True
                            break
                except Exception as ex:
                    log_line(f"auto_setup_bridge browser err: {ex}")
                try:
                    if os.path.isdir(bridge_dir):
                        os.startfile(bridge_dir)
                except Exception as ex:
                    log_line(f"auto_setup_bridge folder err: {ex}")
                if not opened_ext:
                    self._open_bridge_install_guide()

            threading.Thread(target=_launch, daemon=True, name="NochiBridgeSetup").start()

        if self._is_open and not self._animating:
            if self._wing_open.get("cfg"):
                self._render_wing("cfg")
            elif self.active_tab == "cfg":
                self._render()

    def _open_bridge_install_guide(self):
        guide = os.path.join(_BUNDLE_DIR, "browser_bridge", "INSTALL.md")
        if not os.path.isfile(guide):
            guide = os.path.join(_APP_DIR, "browser_bridge", "INSTALL.md")
        try:
            if os.path.isfile(guide):
                os.startfile(guide)
        except Exception:
            pass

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
        if self._is_open and not self._animating and not self._slide_busy:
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
        for _ws in ("media", "cfg"):
            try:
                self._cancel_wing_anim(_ws)
                w = self._wings.get(_ws)
                if w is not None:
                    w.destroy()
            except Exception:
                pass
        try:
            clear_codex_ram_tokens()
        except Exception:
            pass
        self._cancel_slide()
        if self._media_poll_job is not None:
            try:
                self.root.after_cancel(self._media_poll_job)
            except Exception:
                pass
            self._media_poll_job = None
        if self._media_eq_job is not None:
            try:
                self.root.after_cancel(self._media_eq_job)
            except Exception:
                pass
            self._media_eq_job = None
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
        if self.media_mon is not None and hasattr(self.media_mon, "stop"):
            try:
                self.media_mon.stop()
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
        for _cname in ("_RING_CACHE", "_RRECT_CACHE", "_BTN_IMG_CACHE", "_DOT_CACHE", "_LED_CACHE", "_NOCHI_CACHE", "_NOCHI_RGBA_CACHE", "_PIL_FONT_CACHE", "_AGY_LOGO_CACHE", "_CODEX_LOGO_CACHE", "_CLAUDE_LOGO_CACHE", "_ALBUM_ART_CACHE", "_MEDIA_GLYPH_CACHE"):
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
