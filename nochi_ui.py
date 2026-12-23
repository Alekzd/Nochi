# nochi_ui.py -- Nochi: Win32 + PIL + Tkinter visual engine + NochiBarManager
# Pure ASCII (NON_ASCII=0). All exports per ARCHITECTURE.md Section 2.

NON_ASCII = 0

from collections import OrderedDict
import ctypes
from ctypes import wintypes
import io
import math
import os
import sys
import time
import threading
import tkinter as tk

from PIL import Image, ImageDraw, ImageFont, ImageTk

# ==============================================================================
# THEMES
# ==============================================================================
THEMES = {
    "OLED": {
        "bg":         "#050507",
        "card":       "#0e1015",
        "inner":      "#161922",
        "border":     "#1c202b",
        "track":      "#232836",
        "btn":        "#1b1f2a",
        "btn_hover":  "#262c3b",
        "text":       "#f5f5f7",
        "muted":      "#98a0b0",
        "accent":     "#e5e5ea",
        "accent_fg":  "#08080a",
        "warn":       "#f59e0b",
        "err":        "#ef4444",
        "nochi_bg":   "#050507",
        "nochi_border": "#222736",
    },
    "Mono": {
        "bg":         "#121215",
        "card":       "#1a1a20",
        "inner":      "#22222a",
        "border":     "#282833",
        "track":      "#2c2c36",
        "btn":        "#26262f",
        "btn_hover":  "#383844",
        "text":       "#f0f0f3",
        "muted":      "#9696a4",
        "accent":     "#d8d8e0",
        "accent_fg":  "#121215",
        "warn":       "#d9a05b",
        "err":        "#e06c75",
        "nochi_bg":   "#121215",
        "nochi_border": "#282833",
    },
    "Ice": {
        "bg":         "#101319",
        "card":       "#171b24",
        "inner":      "#1e2431",
        "border":     "#242c3c",
        "track":      "#262c3a",
        "btn":        "#242936",
        "btn_hover":  "#353d50",
        "text":       "#eef2f8",
        "muted":      "#94a0b8",
        "accent":     "#7dd3fc",
        "accent_fg":  "#101319",
        "warn":       "#d9a05b",
        "err":        "#e06c75",
        "nochi_bg":   "#101319",
        "nochi_border": "#242c3c",
    },
    "Mint": {
        "bg":         "#101513",
        "card":       "#171e1b",
        "inner":      "#1e2723",
        "border":     "#24312b",
        "track":      "#25302a",
        "btn":        "#242d28",
        "btn_hover":  "#34423b",
        "text":       "#eef5f1",
        "muted":      "#92a59b",
        "accent":     "#6ee7b7",
        "accent_fg":  "#101513",
        "warn":       "#d9a05b",
        "err":        "#e06c75",
        "nochi_bg":   "#101513",
        "nochi_border": "#24312b",
    },
}

# ==============================================================================
# FONT PRESETS
# ==============================================================================
FONT_PRESETS = {
    "Cascadia": {"ui": "Segoe UI", "mono": "Cascadia Code"},
    "Segoe":    {"ui": "Segoe UI", "mono": "Cascadia Code"},
    "Verdana":  {"ui": "Verdana",  "mono": "Cascadia Code"},
    "Arial":    {"ui": "Arial",    "mono": "Cascadia Code"},
}

# ==============================================================================
# WIN32 STRUCTURES & 64-BIT SAFE PROTOTYPES
# ==============================================================================
class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize",    wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork",    wintypes.RECT),
        ("dwFlags",   wintypes.DWORD),
    ]

_MONENUMPROC = ctypes.WINFUNCTYPE(
    ctypes.c_bool,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    wintypes.LPARAM,
)

# DLL handles
u32    = ctypes.WinDLL("user32",  use_last_error=True)
k32    = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi",  use_last_error=True)
gdi32  = ctypes.WinDLL("gdi32",   use_last_error=True)
winmm  = ctypes.WinDLL("winmm",   use_last_error=True)
try:
    winmm.timeBeginPeriod(1)
except Exception:
    pass

# SetWindowPos flags
HWND_TOPMOST    = wintypes.HWND(-1)
SWP_NOSIZE      = 0x0001
SWP_NOMOVE      = 0x0002
SWP_NOZORDER    = 0x0004
SWP_NOACTIVATE  = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW  = 0x0040

_GWL_EXSTYLE      = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW  = 0x00040000
_WS_EX_LAYERED    = 0x00080000

_ULW_ALPHA        = 0x00000002
_AC_SRC_OVER      = 0x00
_AC_SRC_ALPHA     = 0x01
_DIB_RGB_COLORS   = 0
_BI_RGB           = 0

POINT = wintypes.POINT
SIZE  = wintypes.SIZE


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp",             ctypes.c_ubyte),
        ("BlendFlags",          ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat",         ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize",          wintypes.DWORD),
        ("biWidth",         wintypes.LONG),
        ("biHeight",        wintypes.LONG),
        ("biPlanes",        wintypes.WORD),
        ("biBitCount",      wintypes.WORD),
        ("biCompression",   wintypes.DWORD),
        ("biSizeImage",     wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed",       wintypes.DWORD),
        ("biClrImportant",  wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 1),
    ]

# Prototypes -- user32
u32.GetAncestor.argtypes           = [wintypes.HWND, wintypes.UINT]
u32.GetAncestor.restype            = wintypes.HWND
u32.GetWindowLongW.argtypes        = [wintypes.HWND, ctypes.c_int]
u32.GetWindowLongW.restype         = ctypes.c_long
u32.SetWindowLongW.argtypes        = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowLongW.restype         = ctypes.c_long
u32.SetWindowPos.argtypes          = [
    wintypes.HWND, wintypes.HWND,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.UINT,
]
u32.SetWindowPos.restype           = wintypes.BOOL
u32.SetWindowRgn.argtypes          = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
u32.SetWindowRgn.restype           = ctypes.c_int
u32.GetWindowRect.argtypes         = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.GetWindowRect.restype          = wintypes.BOOL
u32.GetCursorPos.argtypes          = [ctypes.POINTER(wintypes.POINT)]
u32.GetCursorPos.restype           = wintypes.BOOL
u32.MonitorFromPoint.argtypes      = [wintypes.POINT, wintypes.DWORD]
u32.MonitorFromPoint.restype       = wintypes.HMONITOR
u32.GetMonitorInfoW.argtypes       = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
u32.GetMonitorInfoW.restype        = wintypes.BOOL
u32.EnumDisplayMonitors.argtypes   = [
    wintypes.HDC, ctypes.POINTER(wintypes.RECT), _MONENUMPROC, wintypes.LPARAM
]
u32.EnumDisplayMonitors.restype    = wintypes.BOOL
u32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
u32.SystemParametersInfoW.restype  = wintypes.BOOL
u32.GetAsyncKeyState.argtypes      = [ctypes.c_int]
u32.GetAsyncKeyState.restype       = ctypes.c_short
u32.RegisterHotKey.argtypes        = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
u32.RegisterHotKey.restype         = wintypes.BOOL
u32.UnregisterHotKey.argtypes      = [wintypes.HWND, ctypes.c_int]
u32.UnregisterHotKey.restype       = wintypes.BOOL
u32.GetMessageW.argtypes           = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT]
u32.GetMessageW.restype            = ctypes.c_int
u32.PostThreadMessageW.argtypes    = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.PostThreadMessageW.restype     = wintypes.BOOL
u32.GetThreadDesktop.argtypes      = [wintypes.DWORD]
u32.GetThreadDesktop.restype       = wintypes.HANDLE
u32.GetUserObjectInformationW.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
]
u32.GetUserObjectInformationW.restype = wintypes.BOOL
u32.GetForegroundWindow.argtypes       = []
u32.GetForegroundWindow.restype        = wintypes.HWND
u32.SetLayeredWindowAttributes.argtypes = [
    wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD,
]
u32.SetLayeredWindowAttributes.restype = wintypes.BOOL
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.GetWindowThreadProcessId.restype  = wintypes.DWORD
u32.GetTopWindow.argtypes             = [wintypes.HWND]
u32.GetTopWindow.restype              = wintypes.HWND
u32.GetWindow.argtypes                = [wintypes.HWND, wintypes.UINT]
u32.GetWindow.restype                 = wintypes.HWND
u32.IsWindowVisible.argtypes          = [wintypes.HWND]
u32.IsWindowVisible.restype           = wintypes.BOOL
u32.GetDC.argtypes                    = [wintypes.HWND]
u32.GetDC.restype                     = wintypes.HDC
u32.ReleaseDC.argtypes                = [wintypes.HWND, wintypes.HDC]
u32.ReleaseDC.restype                 = ctypes.c_int
u32.UpdateLayeredWindow.argtypes      = [
    wintypes.HWND,
    wintypes.HDC,
    ctypes.POINTER(POINT),
    ctypes.POINTER(SIZE),
    wintypes.HDC,
    ctypes.POINTER(POINT),
    wintypes.COLORREF,
    ctypes.POINTER(BLENDFUNCTION),
    wintypes.DWORD,
]
u32.UpdateLayeredWindow.restype       = wintypes.BOOL

# Prototypes -- kernel32
k32.CreateMutexW.argtypes    = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
k32.CreateMutexW.restype     = wintypes.HANDLE
k32.CreateEventW.argtypes    = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
k32.CreateEventW.restype     = wintypes.HANDLE
k32.SetEvent.argtypes        = [wintypes.HANDLE]
k32.SetEvent.restype         = wintypes.BOOL
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.WaitForSingleObject.restype  = wintypes.DWORD
k32.CloseHandle.argtypes     = [wintypes.HANDLE]
k32.CloseHandle.restype      = wintypes.BOOL
k32.GetCurrentThreadId.argtypes = []
k32.GetCurrentThreadId.restype  = wintypes.DWORD
k32.OpenProcess.argtypes     = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.OpenProcess.restype      = wintypes.HANDLE
k32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
k32.QueryFullProcessImageNameW.restype  = wintypes.BOOL

# Prototypes -- dwmapi
dwmapi.DwmSetWindowAttribute.argtypes = [
    wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
]
dwmapi.DwmSetWindowAttribute.restype  = ctypes.c_long
dwmapi.DwmFlush.argtypes              = []
dwmapi.DwmFlush.restype               = ctypes.c_long

# Prototypes -- gdi32
gdi32.CreateRoundRectRgn.argtypes = [
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int,
]
gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
gdi32.DeleteObject.argtypes      = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype       = wintypes.BOOL
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype  = wintypes.HDC
gdi32.DeleteDC.argtypes          = [wintypes.HDC]
gdi32.DeleteDC.restype           = wintypes.BOOL
gdi32.SelectObject.argtypes      = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype       = wintypes.HGDIOBJ
gdi32.CreateDIBSection.argtypes  = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype   = wintypes.HBITMAP


# ==============================================================================
# WINDOW & MONITOR HELPERS
# ==============================================================================

def get_current_desktop_name():
    try:
        hdesk = u32.GetThreadDesktop(k32.GetCurrentThreadId())
        if not hdesk:
            return "default"
        needed = wintypes.DWORD(0)
        u32.GetUserObjectInformationW(hdesk, 2, None, 0, ctypes.byref(needed))
        if needed.value <= 0:
            return "default"
        buf = ctypes.create_unicode_buffer(needed.value // 2 + 1)
        if u32.GetUserObjectInformationW(hdesk, 2, buf, needed.value, ctypes.byref(needed)):
            raw = buf.value or "default"
            clean = "".join(ch if ch.isalnum() else "_" for ch in raw).strip("_")
            return clean or "default"
    except Exception:
        pass
    return "default"


def acquire_single_instance(mutex_base, event_base):
    """Return (mutex, evt) if first instance, None if secondary (signals toggle)."""
    desktop = get_current_desktop_name()
    mutex_name = f"{mutex_base}_{desktop}"
    event_name = f"{event_base}_{desktop}"
    mutex = k32.CreateMutexW(None, False, mutex_name)
    last_err = ctypes.get_last_error()
    evt = k32.CreateEventW(None, False, False, event_name)
    if last_err == 183:  # ERROR_ALREADY_EXISTS
        if evt:
            k32.SetEvent(evt)
            k32.CloseHandle(evt)
        if mutex:
            k32.CloseHandle(mutex)
        return None
    return mutex, evt


_CAPTURE_OVERLAY_PROCS = frozenset({
    "screenclippinghost.exe",
    "sharex.exe",
    "lightshot.exe",
    "greenshot.exe",
    "flameshot.exe",
    "picpick.exe",
    "fscapture.exe",
    "faststonecapture.exe",
})
_CAPTURE_FG_PROCS = _CAPTURE_OVERLAY_PROCS | frozenset({"snippingtool.exe"})


def _get_hwnd_proc_basename(hwnd) -> str:
    if not hwnd:
        return ""
    try:
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        hp = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not hp:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(260)
            sz = wintypes.DWORD(260)
            if k32.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(sz)):
                return buf.value.rsplit("\\", 1)[-1].lower()
        finally:
            k32.CloseHandle(hp)
    except Exception:
        pass
    return ""


def is_screen_capture_or_drag_active() -> bool:
    """True while user drags mouse (e.g. selection) or Windows Snipping Tool / capture overlay is active."""
    try:
        if (u32.GetAsyncKeyState(0x01) & 0x8000) or (u32.GetAsyncKeyState(0x02) & 0x8000):
            return True
    except Exception:
        pass
    try:
        fg = u32.GetForegroundWindow()
        if fg and _get_hwnd_proc_basename(fg) in _CAPTURE_FG_PROCS:
            return True
    except Exception:
        pass
    try:
        hwnd = u32.GetTopWindow(None)
        checked = 0
        while hwnd and checked < 10:
            checked += 1
            if u32.IsWindowVisible(hwnd):
                pname = _get_hwnd_proc_basename(hwnd)
                if pname == "screenclippinghost.exe":
                    return True
                if pname in _CAPTURE_OVERLAY_PROCS:
                    rc = get_hwnd_rect(hwnd)
                    if rc and (rc[2] - rc[0]) >= 500 and (rc[3] - rc[1]) >= 350:
                        return True
            hwnd = u32.GetWindow(hwnd, 2)  # GW_HWNDNEXT
    except Exception:
        pass
    return False


def get_top_hwnd(tk_win):
    wid = tk_win.winfo_id()
    root_hwnd = u32.GetAncestor(wid, 2)  # GA_ROOT = 2
    return root_hwnd if root_hwnd else wid


def apply_toolwindow_style(hwnd, layered=False):
    if not hwnd:
        return
    try:
        ex = u32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        new_ex = (ex | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW
        if layered:
            new_ex |= _WS_EX_LAYERED
        if new_ex != ex:
            u32.SetWindowLongW(hwnd, _GWL_EXSTYLE, new_ex)
            u32.SetWindowPos(
                hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
    except Exception:
        pass


def update_layered_pil_rgba(hwnd, pil_rgba, x, y, const_alpha=255):
    """Push a PIL RGBA image onto a WS_EX_LAYERED window using 32-bit premultiplied BGRA."""
    if not hwnd or pil_rgba is None:
        return False
    if pil_rgba.mode != "RGBA":
        pil_rgba = pil_rgba.convert("RGBA")
    w, h = pil_rgba.size
    if w <= 0 or h <= 0:
        return False

    pm = pil_rgba.convert("RGBa")
    r_ch, g_ch, b_ch, a_ch = pm.split()
    bgra_bytes = Image.merge("RGBA", (b_ch, g_ch, r_ch, a_ch)).tobytes()

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h  # top-down DIB
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = _BI_RGB
    bmi.bmiHeader.biSizeImage = len(bgra_bytes)

    screen_dc = u32.GetDC(None)
    if not screen_dc:
        return False
    mem_dc = None
    hbmp = None
    old_bmp = None
    try:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        if not mem_dc:
            return False
        bits_ptr = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(
            screen_dc, ctypes.byref(bmi), _DIB_RGB_COLORS,
            ctypes.byref(bits_ptr), None, 0,
        )
        if not hbmp or not bits_ptr.value:
            return False
        ctypes.memmove(bits_ptr.value, bgra_bytes, len(bgra_bytes))
        old_bmp = gdi32.SelectObject(mem_dc, hbmp)

        pt_dst = POINT(int(x), int(y))
        sz = SIZE(w, h)
        pt_src = POINT(0, 0)
        blend = BLENDFUNCTION()
        blend.BlendOp = _AC_SRC_OVER
        blend.BlendFlags = 0
        blend.SourceConstantAlpha = max(0, min(255, int(const_alpha)))
        blend.AlphaFormat = _AC_SRC_ALPHA

        return bool(u32.UpdateLayeredWindow(
            hwnd, screen_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
            mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(blend), _ULW_ALPHA,
        ))
    finally:
        if old_bmp and mem_dc:
            gdi32.SelectObject(mem_dc, old_bmp)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        u32.ReleaseDC(None, screen_dc)


def is_win11() -> bool:
    """Return True when running on Windows 11 (build >= 22000)."""
    try:
        return sys.getwindowsversion().build >= 22000
    except Exception:
        return False


def apply_win11_dwm(hwnd, border_hex=None, rounded=True, corner_pref=2):
    if not hwnd:
        return
    try:
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        corner = ctypes.c_int(corner_pref)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        if border_hex:
            cref = ctypes.c_uint(hex_to_colorref(border_hex))
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(cref), ctypes.sizeof(cref))
    except Exception:
        pass


def apply_top_flush_region(hwnd, w, h, bottom_radius=18, set_dwm=True, redraw=True, left_x=0):
    """
    Clip window so top edge is 100% flat (flush with screen bezel) while
    bottom-left and bottom-right corners are crisply rounded.
    Uses CreateRoundRectRgn offset upward by -bottom_radius so the top
    rounding is clipped off, leaving a perfectly flat top edge.
    Windows owns the region handle after SetWindowRgn succeeds -- do NOT
    call DeleteObject on success.  On failure, clean up ourselves.
    Also disables DWM corner rounding (DWMWCP_DONOTROUND = 1) when set_dwm=True.
    """
    if not hwnd:
        return
    try:
        hrgn = gdi32.CreateRoundRectRgn(
            left_x, -bottom_radius,
            left_x + w + 1, h + 1,
            bottom_radius * 2, bottom_radius * 2,
        )
        if not hrgn:
            return
        result = u32.SetWindowRgn(hwnd, hrgn, bool(redraw))
        if not result:
            gdi32.DeleteObject(hrgn)
            return
        if set_dwm:
            # Disable DWM corner rounding so it does not interfere with our custom region
            apply_win11_dwm(hwnd, rounded=False, corner_pref=1)
    except Exception:
        pass


def apply_island_region(hwnd, w, h, radius=14, redraw=True, left_x=0):
    """
    Clip window to a floating Dynamic Island region rounded on all 4 corners.
    Windows owns the region handle after SetWindowRgn succeeds -- do NOT
    call DeleteObject on success.  On failure, clean up ourselves.
    """
    if not hwnd:
        return False
    iw = int(w)
    ih = int(h)
    if iw <= 0 or ih <= 0:
        return False
    try:
        r = max(0, min(int(radius), iw // 2, ih // 2))
        r2 = r * 2
        lx = int(left_x)
        rgn = gdi32.CreateRoundRectRgn(
            lx, 0,
            int(lx + iw) + 1, ih + 1,
            r2, r2,
        )
        if not rgn:
            return False
        result = u32.SetWindowRgn(hwnd, rgn, bool(redraw))
        if not result:
            gdi32.DeleteObject(rgn)
            return False
        return True
    except Exception:
        return False


def get_all_monitors_full():
    """Return list of dicts: {"monitor": (ml,mt,mr,mb), "work": (wl,wt,wr,wb), "is_primary": bool}."""
    mons = []

    def _cb(hmon, hdc, lprc, lp):
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        if u32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            m = mi.rcMonitor
            w = mi.rcWork
            mons.append({
                "monitor":    (m.left, m.top, m.right, m.bottom),
                "work":       (w.left, w.top, w.right, w.bottom),
                "is_primary": bool(mi.dwFlags & 1),
            })
        return True

    u32.EnumDisplayMonitors(None, None, _MONENUMPROC(_cb), 0)
    if not mons:
        rc = wintypes.RECT()
        u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0)
        mons.append({
            "monitor":    (rc.left, rc.top, rc.right, rc.bottom),
            "work":       (rc.left, rc.top, rc.right, rc.bottom),
            "is_primary": True,
        })
    return mons


def has_monitor_above(x, y, w, strip_h=8):
    """Return True if any monitor overlaps the horizontal strip [x..x+w, y-strip_h..y)."""
    if strip_h <= 0 or w <= 0:
        return False
    sx1 = int(x)
    sy1 = int(y) - int(strip_h)
    sx2 = int(x) + int(w)
    sy2 = int(y)
    for m in get_all_monitors_full():
        ml, mt, mr, mb = m["monitor"]
        if ml < sx2 and mr > sx1 and mt < sy2 and mb > sy1:
            return True
    return False


def get_cursor_pos():
    pt = wintypes.POINT()
    if u32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return 0, 0


def get_cursor_monitor_full():
    """Return the same dict format as get_all_monitors_full() item for the monitor under the cursor."""
    try:
        pt = wintypes.POINT()
        if u32.GetCursorPos(ctypes.byref(pt)):
            hmon = u32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
            if hmon:
                mi = _MONITORINFO()
                mi.cbSize = ctypes.sizeof(mi)
                if u32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    m = mi.rcMonitor
                    w = mi.rcWork
                    return {
                        "monitor":    (m.left, m.top, m.right, m.bottom),
                        "work":       (w.left, w.top, w.right, w.bottom),
                        "is_primary": bool(mi.dwFlags & 1),
                    }
    except Exception:
        pass
    mons = get_all_monitors_full()
    return mons[0] if mons else {"monitor": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1080), "is_primary": True}


def get_hwnd_rect(hwnd):
    if not hwnd:
        return None
    rc = wintypes.RECT()
    if u32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return rc.left, rc.top, rc.right, rc.bottom
    return None


# ==============================================================================
# PIL / ImageTk GRAPHICS HELPERS (cached & supersampled)
# ==============================================================================

def hex_to_rgb(hex_color):
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def hex_to_colorref(hex_color):
    r, g, b = hex_to_rgb(hex_color)
    return (b << 16) | (g << 8) | r


def create_tray_image(size=64):
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(s * 0.06)
    rad = int(s * 0.22)
    draw.rounded_rectangle(
        (pad, pad, s - pad, s - pad),
        radius=rad,
        fill=(22, 22, 28, 255),
        outline=(216, 216, 224, 255),
        width=max(2, int(s * 0.06)),
    )
    # Nochi bold geometric "N" silhouette
    draw.polygon(
        [
            (int(s * 0.26), int(s * 0.78)),
            (int(s * 0.26), int(s * 0.22)),
            (int(s * 0.39), int(s * 0.22)),
            (int(s * 0.62), int(s * 0.58)),
            (int(s * 0.62), int(s * 0.22)),
            (int(s * 0.74), int(s * 0.22)),
            (int(s * 0.74), int(s * 0.78)),
            (int(s * 0.61), int(s * 0.78)),
            (int(s * 0.38), int(s * 0.42)),
            (int(s * 0.38), int(s * 0.78)),
        ],
        fill=(242, 242, 246, 255),
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def ensure_app_icon(icon_path):
    try:
        base_img = create_tray_image(128)
        base_img.save(icon_path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)])
        return icon_path
    except Exception:
        return None


# ---------- caches ----------
_RING_CACHE  = {}
_RRECT_CACHE = {}
_BTN_IMG_CACHE = {}
_DOT_CACHE   = {}
_LED_CACHE   = {}
_NOCHI_CACHE = {}
_NOCHI_RGBA_CACHE = OrderedDict()
_NOCHI_RGBA_CACHE_MAX = 96
_PIL_FONT_CACHE = {}
_AGY_LOGO_CACHE = {}
_CODEX_LOGO_CACHE = {}
_CLAUDE_LOGO_CACHE = {}
_OPENCODE_LOGO_CACHE = {}
_ALBUM_ART_CACHE = OrderedDict()
_ALBUM_ART_CACHE_MAX = 32
_MEDIA_GLYPH_CACHE = OrderedDict()
_MEDIA_GLYPH_CACHE_MAX = 128

_ALBUM_ART_MAX_BYTES = 2 * 1024 * 1024
_MEDIA_EQ_CYCLE = 24


def get_ring_photo(pct_int, size, stroke, bg_hex, track_hex, fg_hex):
    pct_int = max(0, min(100, int(pct_int)))
    key = (pct_int, size, stroke, bg_hex, track_hex, fg_hex)
    ph = _RING_CACHE.get(key)
    if ph is not None:
        return ph
    scale = 3
    s = size * scale
    w = stroke * scale
    pad = 2 * scale
    box = (pad, pad, s - pad - 1, s - pad - 1)
    img = Image.new("RGB", (s, s), hex_to_rgb(bg_hex))
    draw = ImageDraw.Draw(img)
    draw.ellipse(box, outline=hex_to_rgb(track_hex), width=w)
    if pct_int >= 100:
        draw.ellipse(box, outline=hex_to_rgb(fg_hex), width=w)
    elif pct_int > 0:
        sweep = 360.0 * (pct_int / 100.0)
        draw.arc(box, start=-90, end=-90 + sweep, fill=hex_to_rgb(fg_hex), width=w)
    img = img.resize((size, size), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(img)
    if len(_RING_CACHE) > 400:
        _RING_CACHE.clear()
    _RING_CACHE[key] = ph
    return ph


def get_rrect_corners(r, bg_hex, fill_hex, outline_hex):
    r = max(1, int(r))
    key = (r, bg_hex, fill_hex, outline_hex or "")
    cached = _RRECT_CACHE.get(key)
    if cached is not None:
        return cached
    c = r + 1
    s = 2 * c + 4
    scale = 4
    ss = s * scale
    img = Image.new("RGB", (ss, ss), hex_to_rgb(bg_hex))
    draw = ImageDraw.Draw(img)
    out_rgb = hex_to_rgb(outline_hex) if outline_hex else None
    draw.rounded_rectangle(
        (0, 0, ss - 1, ss - 1),
        radius=r * scale,
        fill=hex_to_rgb(fill_hex),
        outline=out_rgb,
        width=scale if out_rgb else 0,
    )
    img = img.resize((s, s), Image.Resampling.LANCZOS)
    corners = (
        c,
        ImageTk.PhotoImage(img.crop((0, 0, c, c))),
        ImageTk.PhotoImage(img.crop((s - c, 0, s, c))),
        ImageTk.PhotoImage(img.crop((0, s - c, c, s))),
        ImageTk.PhotoImage(img.crop((s - c, s - c, s, s))),
    )
    if len(_RRECT_CACHE) > 200:
        _RRECT_CACHE.clear()
    _RRECT_CACHE[key] = corners
    return corners


def get_rrect_photo(w, h, r, bg_hex, fill_hex, outline_hex):
    w, h = int(w), int(h)
    r = max(1, min(int(r), (w - 2) // 2, (h - 2) // 2))
    key = (w, h, r, bg_hex, fill_hex, outline_hex or "")
    ph = _BTN_IMG_CACHE.get(key)
    if ph is not None:
        return ph
    scale = 4
    img = Image.new("RGB", (w * scale, h * scale), hex_to_rgb(bg_hex))
    draw = ImageDraw.Draw(img)
    out_rgb = hex_to_rgb(outline_hex) if outline_hex else None
    draw.rounded_rectangle(
        (0, 0, w * scale - 1, h * scale - 1),
        radius=r * scale,
        fill=hex_to_rgb(fill_hex),
        outline=out_rgb,
        width=scale if out_rgb else 0,
    )
    img = img.resize((w, h), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(img)
    if len(_BTN_IMG_CACHE) > 256:
        _BTN_IMG_CACHE.clear()
    _BTN_IMG_CACHE[key] = ph
    return ph


def get_dot_photo(diameter, bg_hex, fill_hex, outline_hex):
    key = (diameter, bg_hex, fill_hex, outline_hex or "")
    ph = _DOT_CACHE.get(key)
    if ph is not None:
        return ph
    scale = 4
    ss = diameter * scale
    img = Image.new("RGB", (ss, ss), hex_to_rgb(bg_hex))
    draw = ImageDraw.Draw(img)
    out_rgb = hex_to_rgb(outline_hex) if outline_hex else None
    draw.ellipse(
        (0, 0, ss - 1, ss - 1),
        fill=hex_to_rgb(fill_hex),
        outline=out_rgb,
        width=scale if out_rgb else 0,
    )
    img = img.resize((diameter, diameter), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(img)
    if len(_DOT_CACHE) > 64:
        _DOT_CACHE.clear()
    _DOT_CACHE[key] = ph
    return ph


def get_led_photo(size, bg_hex, core_hex, glow_strength=0.0):
    gs = round(float(glow_strength), 2)
    key = (size, bg_hex, core_hex, gs)
    ph = _LED_CACHE.get(key)
    if ph is not None:
        return ph
    scale = 4
    ss = size * scale
    bg_rgb   = hex_to_rgb(bg_hex)
    core_rgb = hex_to_rgb(core_hex)
    img = Image.new("RGB", (ss, ss), bg_rgb)
    draw = ImageDraw.Draw(img)
    if gs > 0.01:
        halo_rgb = tuple(int(bg_rgb[i] + (core_rgb[i] - bg_rgb[i]) * (0.36 * gs)) for i in range(3))
        pad_h = max(1, int(ss * (0.06 + (1.0 - gs) * 0.10)))
        draw.ellipse((pad_h, pad_h, ss - pad_h - 1, ss - pad_h - 1), fill=halo_rgb)
    pad_c = int(ss * 0.24)
    draw.ellipse((pad_c, pad_c, ss - pad_c - 1, ss - pad_c - 1), fill=core_rgb)
    img = img.resize((size, size), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(img)
    if len(_LED_CACHE) > 128:
        _LED_CACHE.clear()
    _LED_CACHE[key] = ph
    return ph


def get_nochi_bar_photo(w, h, bottom_r, ear_w, outer_key_hex, fill_hex, border_hex, hovered=False):
    """
    Draw a razor-sharp 4x supersampled Apple MacBook Pro / Dynamic Island
    top-flush Nochi silhouette matching apply_top_flush_region(hwnd, w, h, bottom_r):
    - Top edge is 100% flat / flush against monitor top bezel (no top border).
    - Bottom-left and bottom-right corners are crisply rounded with radius bottom_r.
    - Crisp hairline border along left, bottom-left arc, bottom, bottom-right arc, right.
    - Subtle dark camera lens ring at top-center for authentic MacBook hardware look.
    - Smooth accent glow along the rim when hovered.
    """
    hov = bool(hovered)
    key = (int(w), int(h), int(bottom_r), int(ear_w), outer_key_hex, fill_hex, border_hex, hov)
    ph = _NOCHI_CACHE.get(key)
    if ph is not None:
        return ph

    scale = 4
    sw, sh = int(w) * scale, int(h) * scale
    sr = max(4, min(int(bottom_r), int(h) - 2, int(w) // 3)) * scale

    fill_rgb = hex_to_rgb(fill_hex)
    br, bg_c, bb = hex_to_rgb(border_hex)
    if hov:
        border_rgb = (min(255, br + 56), min(255, bg_c + 56), min(255, bb + 64))
    else:
        border_rgb = (br, bg_c, bb)

    img = Image.new("RGB", (sw, sh), fill_rgb)
    draw = ImageDraw.Draw(img)

    # Full-width top-flush pill extending above y=0 so top corners stay square & flush
    bw = scale  # crisp 1 logical px rim
    draw.rounded_rectangle(
        (0, -sr, sw - 1, sh - 1),
        radius=sr,
        fill=fill_rgb,
        outline=border_rgb,
        width=bw,
    )

    # Subtle glossy inner rim highlight on hover
    if hov:
        hi_rgb = tuple(min(255, c + 20) for c in fill_rgb)
        draw.line([(sr, sh - bw * 2), (sw - sr, sh - bw * 2)], fill=hi_rgb, width=max(1, scale // 2))

    # Subtle MacBook camera-lens dot tucked near top-center bezel
    cam_r = max(2, int(2.5 * scale))
    cx = sw // 2
    cy = max(cam_r + scale, int(4.5 * scale))
    lens_ring = tuple(min(255, c + 24) for c in fill_rgb)
    lens_core = (min(255, fill_rgb[0] + 8), min(255, fill_rgb[1] + 10), min(255, fill_rgb[2] + 16))
    draw.ellipse((cx - cam_r, cy - cam_r, cx + cam_r, cy + cam_r), fill=lens_core, outline=lens_ring, width=max(1, scale // 2))

    img = img.resize((int(w), int(h)), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(img)
    if len(_NOCHI_CACHE) > 64:
        _NOCHI_CACHE.clear()
    _NOCHI_CACHE[key] = ph
    return ph


def _get_pil_font(font_name, pt_size, scale=1):
    """Load and cache a bold TrueType font matching Tk point size at given scale."""
    px = max(8, int(round(float(pt_size) * (96.0 / 72.0) * scale)))
    key = (str(font_name or ""), px)
    cached = _PIL_FONT_CACHE.get(key)
    if cached is not None:
        return cached

    fn = str(font_name or "").lower()
    win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    local_fonts = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")

    if "cascadia" in fn:
        candidates = ["CascadiaCode.ttf", "CascadiaCode-Bold.ttf", "CascadiaMono.ttf", "consolab.ttf", "consola.ttf"]
    elif "consola" in fn:
        candidates = ["consolab.ttf", "consola.ttf"]
    elif "segoe" in fn:
        candidates = ["segoeuib.ttf", "segoeui.ttf"]
    elif "verdana" in fn:
        candidates = ["verdanab.ttf", "verdana.ttf"]
    elif "arial" in fn:
        candidates = ["arialbd.ttf", "arial.ttf"]
    else:
        candidates = ["segoeuib.ttf", "consolab.ttf", "arialbd.ttf"]

    for fname in candidates:
        for base_dir in (win_fonts, local_fonts):
            if not base_dir:
                continue
            fpath = os.path.join(base_dir, fname)
            if os.path.isfile(fpath):
                try:
                    fobj = ImageFont.truetype(fpath, px)
                    if "cascadia" in fname.lower():
                        try:
                            fobj.set_variation_by_name("Bold")
                        except Exception:
                            try:
                                fobj.set_variation_by_axes([700])
                            except Exception:
                                pass
                    if len(_PIL_FONT_CACHE) > 64:
                        _PIL_FONT_CACHE.clear()
                    _PIL_FONT_CACHE[key] = fobj
                    return fobj
                except Exception:
                    pass

    fobj = ImageFont.load_default()
    _PIL_FONT_CACHE[key] = fobj
    return fobj


def _draw_centered_text(draw, x_ref, target_cy, text, font, fill_rgba, align="left"):
    """Draw 1x text vertically centered by cap/digit ink bbox (excluding Q descender)."""
    _, ref_t, _, ref_b = draw.textbbox((0, 0), "0123456789ABCDEFGHIJKLMNOPRSTUVWXYZ%", font=font)
    y = int(round(target_cy - (ref_t + ref_b) / 2.0))
    l, _t, r, _b = draw.textbbox((0, 0), text, font=font)
    if align == "center":
        x = int(round(x_ref - (l + r) / 2.0))
    elif align == "right":
        x = int(round(x_ref - r))
    else:
        x = int(round(x_ref - l))
    draw.text((x, y), text, font=font, fill=fill_rgba)


def _draw_rgba_led(base_img, left_x, cy, led_size, scale, core_hex, glow_strength=0.0):
    """Composite a 4x supersampled anti-aliased RGBA LED with halo onto base_img."""
    gs = max(0.0, min(1.0, float(glow_strength)))
    ss = int(led_size) * scale
    core_rgb = hex_to_rgb(core_hex)
    layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    od = ImageDraw.Draw(layer)
    if gs > 0.01:
        halo_a = max(1, min(255, int(round(255 * 0.36 * gs))))
        pad_h = max(1, int(ss * (0.06 + (1.0 - gs) * 0.10)))
        od.ellipse((pad_h, pad_h, ss - pad_h - 1, ss - pad_h - 1), fill=(*core_rgb, halo_a))
    pad_c = int(ss * 0.24)
    od.ellipse((pad_c, pad_c, ss - pad_c - 1, ss - pad_c - 1), fill=(*core_rgb, 255))
    dx = int(round(left_x * scale))
    dy = int(round((cy - led_size / 2.0) * scale))
    base_img.alpha_composite(layer, dest=(dx, dy))


def _calc_media_eq_heights(phase):
    """Return 5 smooth center-weighted waveform bar heights in logical px [3..13]."""
    step = int(phase) % _MEDIA_EQ_CYCLE
    base = (2.0 * math.pi * step) / float(_MEDIA_EQ_CYCLE)
    specs = (
        (base - 0.65, 2.0 * base + 0.40, 0.62),
        (base + 0.85, 2.0 * base - 0.50, 0.88),
        (base + 2.10, 2.0 * base + 1.15, 1.00),
        (base + 0.30, 2.0 * base - 1.35, 0.85),
        (base - 1.40, 2.0 * base + 0.90, 0.60),
    )
    out = []
    for a1, a2, env in specs:
        v = 0.62 * (0.5 + 0.5 * math.sin(a1)) + 0.38 * (0.5 + 0.5 * math.sin(a2))
        bh = int(round(3.0 + 10.0 * env * v))
        out.append(max(3, min(13, bh)))
    return tuple(out)


def _draw_media_eq_layer(h, cy, scale, phase, col_hex):
    """Render 5 supersampled center-mirrored Apple-style audio wave bars (14px wide)."""
    bar_w = 2
    gap_w = 1
    n_bars = 5
    total_w = bar_w * n_bars + gap_w * (n_bars - 1)  # 14 logical px
    layer = Image.new("RGBA", (total_w * scale, h * scale), (0, 0, 0, 0))
    od = ImageDraw.Draw(layer)
    r, g, b = hex_to_rgb(col_hex)
    alphas = (175, 225, 255, 225, 175)
    rad = max(1, (bar_w * scale) // 2)
    cy_s = cy * scale
    heights = _calc_media_eq_heights(phase)
    for idx, bh in enumerate(heights):
        bx0 = idx * (bar_w + gap_w) * scale
        bx1 = bx0 + bar_w * scale - 1
        half_h = max(scale, int(round((bh * scale) / 2.0)))
        by0 = max(2 * scale, cy_s - half_h)
        by1 = min((h - 2) * scale - 1, cy_s + half_h)
        od.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, fill=(r, g, b, alphas[idx]))
    return layer.resize((total_w, h), Image.Resampling.BICUBIC), total_w


_MEDIA_WAVE_CACHE = OrderedDict()
_MEDIA_WAVE_CACHE_MAX = 96


def get_media_wave_photo(w, h, phase, playing, paused, bg_hex, col_hex):
    """Render a 4x supersampled smooth fluid dual-layer sine audio wave."""
    w = max(48, int(w))
    h = max(16, int(h))
    step = int(phase) % _MEDIA_EQ_CYCLE if playing else 0
    mode = "play" if playing else ("pause" if paused else "idle")
    key = (w, h, step, mode, bg_hex, col_hex)
    cached = _MEDIA_WAVE_CACHE.get(key)
    if cached is not None:
        _MEDIA_WAVE_CACHE.move_to_end(key)
        return cached

    scale = 4
    sw, sh = w * scale, h * scale
    bg_rgb = hex_to_rgb(bg_hex)
    r, g, b = hex_to_rgb(col_hex)

    base = Image.new("RGBA", (sw, sh), (*bg_rgb, 255))
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    od = ImageDraw.Draw(layer)

    cy = sh / 2.0
    max_amp = max(2.0 * scale, sh * 0.37)
    ph = (2.0 * math.pi * step) / float(_MEDIA_EQ_CYCLE)
    n_pts = max(48, min(96, w // 3))

    def _build_ribbon(freq1, freq2, ph_off, amp_scale):
        top_pts = []
        bot_pts = []
        for i in range(n_pts + 1):
            t = i / float(n_pts)
            x = t * (sw - 1)
            u = t * 2.0 - 1.0
            # Smooth Hann-like cosine edge taper so wave melts seamlessly into both edges
            taper = math.pow(math.sin(math.pi * t), 1.65)
            if playing:
                w1 = math.sin(t * freq1 * math.pi + ph + ph_off)
                w2 = 0.45 * math.sin(t * freq2 * math.pi - 2.0 * ph + ph_off * 0.7)
                y_off = (w1 + w2) / 1.45 * max_amp * amp_scale * taper
                thick = (1.6 + 2.6 * abs(w1) * taper) * scale * amp_scale
            elif paused:
                y_off = math.sin(t * 2.5 * math.pi) * (max_amp * 0.22 * amp_scale) * taper
                thick = 1.4 * scale * amp_scale
            else:
                y_off = 0.0
                thick = 1.0 * scale
            top_pts.append((x, cy + y_off - thick))
            bot_pts.append((x, cy + y_off + thick))
        return top_pts + list(reversed(bot_pts))

    if playing:
        # Soft translucent ambient ribbon behind
        poly_bg = _build_ribbon(3.2, 5.4, 1.35, 1.05)
        od.polygon(poly_bg, fill=(r, g, b, 64))
        # Mid harmonic ribbon
        poly_mid = _build_ribbon(4.4, 7.0, 2.55, 0.78)
        od.polygon(poly_mid, fill=(r, g, b, 118))
        # Primary smooth fluid ribbon
        poly_fg = _build_ribbon(3.8, 6.2, 0.0, 0.92)
        od.polygon(poly_fg, fill=(r, g, b, 232))
    elif paused:
        poly_p = _build_ribbon(2.5, 4.0, 0.0, 0.85)
        od.polygon(poly_p, fill=(r, g, b, 150))
    else:
        poly_i = _build_ribbon(2.0, 3.0, 0.0, 0.6)
        od.polygon(poly_i, fill=(r, g, b, 95))

    comp = Image.alpha_composite(base, layer).convert("RGB")
    img = comp.resize((w, h), Image.Resampling.LANCZOS)
    ph_img = ImageTk.PhotoImage(img)
    _MEDIA_WAVE_CACHE[key] = ph_img
    while len(_MEDIA_WAVE_CACHE) > _MEDIA_WAVE_CACHE_MAX:
        _MEDIA_WAVE_CACHE.popitem(last=False)
    return ph_img


_QUEUE_THUMB_CACHE = OrderedDict()
_QUEUE_THUMB_CACHE_MAX = 96


def get_queue_thumb_photo(img_bytes, cache_key, w, h, radius, parent_bg, inner_bg):
    """Render a supersampled rounded thumbnail for UP NEXT / SUGGESTIONS rows."""
    w = max(20, int(w))
    h = max(20, int(h))
    r = max(2, min(int(radius), w // 2, h // 2))
    has_bytes = bool(img_bytes)
    key = (str(cache_key or ""), has_bytes, w, h, r, parent_bg, inner_bg)
    cached = _QUEUE_THUMB_CACHE.get(key)
    if cached is not None:
        _QUEUE_THUMB_CACHE.move_to_end(key)
        return cached

    scale = 2
    sw, sh, sr = w * scale, h * scale, r * scale
    bg_rgb = hex_to_rgb(parent_bg)
    in_rgb = hex_to_rgb(inner_bg)

    canvas = Image.new("RGBA", (sw, sh), (*bg_rgb, 255))
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=sr, fill=255)

    thumb_rgba = None
    if img_bytes:
        try:
            src = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
            iw, ih = src.size
            if iw > 0 and ih > 0:
                target_ratio = sw / float(sh)
                src_ratio = iw / float(ih)
                if src_ratio > target_ratio:
                    new_w = max(1, int(round(ih * target_ratio)))
                    x0 = (iw - new_w) // 2
                    src = src.crop((x0, 0, x0 + new_w, ih))
                else:
                    new_h = max(1, int(round(iw / target_ratio)))
                    y0 = (ih - new_h) // 2
                    src = src.crop((0, y0, iw, y0 + new_h))
                thumb_rgba = src.resize((sw, sh), Image.Resampling.LANCZOS)
        except Exception:
            thumb_rgba = None

    if thumb_rgba is None:
        thumb_rgba = Image.new("RGBA", (sw, sh), (*in_rgb, 255))
        d = ImageDraw.Draw(thumb_rgba)
        # Subtle smoothed play triangle placeholder
        cx, cy = sw * 0.52, sh * 0.5
        s = min(sw, sh) * 0.22
        d.polygon(
            [(cx - s * 0.7, cy - s), (cx - s * 0.7, cy + s), (cx + s, cy)],
            fill=(min(255, in_rgb[0] + 55), min(255, in_rgb[1] + 58), min(255, in_rgb[2] + 68), 220),
        )

    canvas.paste(thumb_rgba, (0, 0), mask)
    out = canvas.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(out)
    _QUEUE_THUMB_CACHE[key] = ph
    while len(_QUEUE_THUMB_CACHE) > _QUEUE_THUMB_CACHE_MAX:
        _QUEUE_THUMB_CACHE.popitem(last=False)
    return ph


def render_nochi_bar_rgba(
    w, h, bottom_r, fill_hex, border_hex, hovered,
    mono_font, ui_font,
    hw_col, hw_glow, left_text, left_col,
    now_str, text_col,
    leds_right, badge_text=None, badge_col=None,
    media_playing=False, media_phase=0, media_col=None,
):
    """
    Render the entire resting Dynamic Island capsule pill as a 4x supersampled
    PIL RGBA image using BICUBIC downsampling (no LANCZOS alpha overshoot).
    Outside all 4 rounded capsule corners alpha is strictly 0.
    """
    w = int(w)
    h = int(h)
    hov = bool(hovered)
    mp = bool(media_playing)
    mp_step = (int(media_phase) % _MEDIA_EQ_CYCLE) if mp else 0
    mp_col = (media_col or "#4ade80") if mp else ""
    leds_key = tuple((int(lx), col, round(float(gl), 2)) for lx, col, gl in leds_right)
    key = (
        w, h, int(bottom_r), fill_hex, border_hex, hov,
        mono_font, ui_font,
        hw_col, round(float(hw_glow), 2), left_text, left_col,
        now_str, text_col,
        leds_key, badge_text or "", badge_col or "",
        mp, mp_step, mp_col,
    )
    cached = _NOCHI_RGBA_CACHE.get(key)
    if cached is not None:
        _NOCHI_RGBA_CACHE.move_to_end(key)
        return cached

    scale = 4
    sw, sh = w * scale, h * scale
    sr = max(4, min(int(bottom_r), h - 2, w // 3)) * scale

    fill_rgb = hex_to_rgb(fill_hex)
    br, bg_c, bb = hex_to_rgb(border_hex)
    if hov:
        border_rgb = (min(255, br + 56), min(255, bg_c + 56), min(255, bb + 64))
    else:
        border_rgb = (br, bg_c, bb)

    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pill_r = min(sh // 2, max(sr, sh // 2))
    if sw < sh:
        pill_r = min(pill_r, sw // 2)
    bw = scale
    draw.rounded_rectangle(
        (0, 0, sw - 1, sh - 1),
        radius=pill_r,
        fill=(*fill_rgb, 255),
        outline=(*border_rgb, 255),
        width=bw,
    )

    if hov:
        hi_rgb = tuple(min(255, c + 20) for c in fill_rgb)
        inner_pad = bw
        inner_r = max(1, pill_r - inner_pad)
        draw.rounded_rectangle(
            (inner_pad, inner_pad, sw - 1 - inner_pad, sh - 1 - inner_pad),
            radius=inner_r,
            fill=None,
            outline=(*hi_rgb, 255),
            width=max(1, scale // 2),
        )

    led_size = 10
    cy = h // 2
    led_x = 14

    # Pass 1: 4x supersampled LEDs, then BICUBIC downscale for smooth curves
    _draw_rgba_led(img, led_x, cy, led_size, scale, hw_col, hw_glow)
    for lx, lcol, lglow in leds_right:
        _draw_rgba_led(img, lx, cy, led_size, scale, lcol, lglow)

    out = img.resize((w, h), Image.Resampling.BICUBIC)

    # Pass 2: crisp 1x FreeType text centered on the shared LED vertical axis
    draw_1x = ImageDraw.Draw(out)
    f_left  = _get_pil_font(mono_font, 9, scale=1)     # px = 12
    f_clock = _get_pil_font(mono_font, 10.5, scale=1)  # px = 14
    f_badge = _get_pil_font(ui_font, 9, scale=1)       # px = 12

    _draw_centered_text(
        draw_1x, led_x + led_size + 4, cy,
        left_text, f_left, (*hex_to_rgb(left_col), 255), align="left",
    )
    _draw_centered_text(
        draw_1x, w // 2, cy,
        now_str, f_clock, (*hex_to_rgb(text_col), 255), align="center",
    )
    rled_x = w - 14 - led_size
    right_bound = min((int(lx) for lx, _, _ in leds_right), default=rled_x)
    if badge_text and badge_col:
        _draw_centered_text(
            draw_1x, rled_x - 4, cy,
            badge_text, f_badge, (*hex_to_rgb(badge_col), 255), align="right",
        )
        bl, _bt, br_x, _bb = draw_1x.textbbox((0, 0), badge_text, font=f_badge)
        badge_left = int(round((rled_x - 4) - (br_x - bl)))
        right_bound = min(right_bound, badge_left)

    if mp:
        cl, _ct, cr, _cb = draw_1x.textbbox((0, 0), now_str, font=f_clock)
        clock_right = int(round((w // 2) + (cr - cl) / 2.0))
        eq_x = clock_right + 7
        eq_img, eq_w = _draw_media_eq_layer(h, cy, scale, mp_step, mp_col)
        if eq_x + eq_w + 6 <= right_bound:
            out.alpha_composite(eq_img, dest=(eq_x, 0))

    _NOCHI_RGBA_CACHE[key] = out
    while len(_NOCHI_RGBA_CACHE) > _NOCHI_RGBA_CACHE_MAX:
        _NOCHI_RGBA_CACHE.popitem(last=False)
    return out


# Official Antigravity IDE vector path (jetski-logo-white.svg, viewBox 0 0 180 180)
_AGY_SVG_START = (144.248, 149.062)
_AGY_SVG_CUBICS = (
    (7.5, 5.626, 18.75, 1.876, 8.437, -8.437),
    (-30.937, -30.0, -24.375, -112.5, -62.812, -112.5),
    (-38.438, 0.0, -31.875, 82.5, -62.813, 112.5),
    (-11.25, 11.25, 0.938, 14.063, 8.438, 8.437),
    (29.062, -19.687, 27.187, -54.375, 54.375, -54.375),
    (27.187, 0.0, 25.312, 34.688, 54.375, 54.375),
)

# Radial Gaussian gradient stops in normalized logo bounding-box coords (u, v, r, g, b, sigma_x, sigma_y)
_AGY_GRADIENT_STOPS = (
    (0.46, 0.05, 251.0, 188.0,   5.0, 0.055, 0.045),  # #FBBC05 top apex warm yellow
    (0.64, 0.16, 234.0,  67.0,  53.0, 0.060, 0.055),  # #EA4335 upper-right slope orange-red
    (0.24, 0.30,  52.0, 168.0,  83.0, 0.055, 0.055),  # #34A853 mid-left slope green
    (0.16, 0.58,  56.0, 189.0, 248.0, 0.060, 0.075),  # #38BDF8 lower-left slope sky cyan
    (0.50, 0.46,  66.0, 133.0, 244.0, 0.110, 0.090),  # #4285F4 center body Google blue
    (0.75, 0.56,  66.0, 133.0, 244.0, 0.080, 0.085),  # #4285F4 mid-right slope Google blue
    (0.08, 0.90,  96.0, 165.0, 250.0, 0.075, 0.070),  # #60A5FA left leg tip
    (0.92, 0.90,  96.0, 165.0, 250.0, 0.075, 0.070),  # #60A5FA right leg tip
)


def _sample_agy_logo_polygon(canvas_size, margin_frac=0.06, steps_per_curve=28):
    """Sample the 6 cubic Bezier segments into scaled polygon points."""
    raw_pts = []
    cx, cy = _AGY_SVG_START
    for dx1, dy1, dx2, dy2, dx, dy in _AGY_SVG_CUBICS:
        x0, y0 = cx, cy
        x1, y1 = cx + dx1, cy + dy1
        x2, y2 = cx + dx2, cy + dy2
        x3, y3 = cx + dx, cy + dy
        for i in range(steps_per_curve):
            t = i / float(steps_per_curve)
            mt = 1.0 - t
            mt2 = mt * mt
            t2 = t * t
            w0 = mt2 * mt
            w1 = 3.0 * mt2 * t
            w2 = 3.0 * mt * t2
            w3 = t2 * t
            raw_pts.append((
                w0 * x0 + w1 * x1 + w2 * x2 + w3 * x3,
                w0 * y0 + w1 * y1 + w2 * y2 + w3 * y3,
            ))
        cx, cy = x3, y3

    xs = [p[0] for p in raw_pts]
    ys = [p[1] for p in raw_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    bw = max(1e-6, max_x - min_x)
    bh = max(1e-6, max_y - min_y)

    avail = canvas_size * (1.0 - 2.0 * margin_frac)
    scale = min(avail / bw, avail / bh)
    off_x = (canvas_size - bw * scale) * 0.5 - min_x * scale
    off_y = (canvas_size - bh * scale) * 0.5 - min_y * scale
    return [(px * scale + off_x, py * scale + off_y) for px, py in raw_pts]


def _build_agy_gradient_rgba(ss):
    """Build an ss x ss RGBA image with the 4-color Antigravity arch gradient."""
    grid = 64
    buf = bytearray(grid * grid * 4)
    idx = 0
    inv_g = 1.0 / (grid - 1)
    for py in range(grid):
        v = py * inv_g
        for px in range(grid):
            u = px * inv_g
            wsum = 0.0
            rsum = 0.0
            gsum = 0.0
            bsum = 0.0
            for su, sv, sr, sg, sb, sx, sy in _AGY_GRADIENT_STOPS:
                du = u - su
                dv = v - sv
                w = math.exp(-(du * du / sx + dv * dv / sy))
                wsum += w
                rsum += w * sr
                gsum += w * sg
                bsum += w * sb
            inv_w = 1.0 / wsum if wsum > 1e-12 else 1.0
            buf[idx] = max(0, min(255, int(rsum * inv_w + 0.5)))
            buf[idx + 1] = max(0, min(255, int(gsum * inv_w + 0.5)))
            buf[idx + 2] = max(0, min(255, int(bsum * inv_w + 0.5)))
            buf[idx + 3] = 255
            idx += 4
    grad = Image.frombytes("RGBA", (grid, grid), bytes(buf))
    if ss != grid:
        grad = grad.resize((ss, ss), Image.Resampling.BICUBIC)
    return grad


def get_agy_logo_photo(size, bg_hex, fg_hex=None):
    """Render cached, 4x-supersampled official Antigravity logo onto bg_hex."""
    size = max(1, int(size))
    key = (size, bg_hex, fg_hex)
    ph = _AGY_LOGO_CACHE.get(key)
    if ph is not None:
        return ph

    scale = 4
    ss = size * scale
    poly_pts = _sample_agy_logo_polygon(ss, margin_frac=0.06, steps_per_curve=28)

    mask = Image.new("L", (ss, ss), 0)
    ImageDraw.Draw(mask).polygon(poly_pts, fill=255)

    if fg_hex is not None:
        fg_rgba = Image.new("RGBA", (ss, ss), (*hex_to_rgb(fg_hex), 255))
    else:
        fg_rgba = _build_agy_gradient_rgba(ss)
    fg_rgba.putalpha(mask)

    bg_rgba = Image.new("RGBA", (ss, ss), (*hex_to_rgb(bg_hex), 255))
    comp = Image.alpha_composite(bg_rgba, fg_rgba).convert("RGB")
    img = comp.resize((size, size), Image.Resampling.LANCZOS)

    ph = ImageTk.PhotoImage(img)
    if len(_AGY_LOGO_CACHE) > 128:
        _AGY_LOGO_CACHE.clear()
    _AGY_LOGO_CACHE[key] = ph
    return ph


def get_codex_logo_photo(size=14, bg_hex="#0c0c10", fg_hex="#f5f5f7"):
    """Render cached, 4x-supersampled geometric hexagonal Codex knot onto bg_hex."""
    size = max(1, int(size))
    fg_resolved = fg_hex or "#f5f5f7"
    key = (size, bg_hex, fg_resolved)
    ph = _CODEX_LOGO_CACHE.get(key)
    if ph is not None:
        return ph

    scale = 4
    ss = size * scale
    cx = (ss - 1) * 0.5
    cy = (ss - 1) * 0.5
    stroke = max(3, int(round(ss * 0.082)))
    r_in = ss * 0.135
    r_out = ss * 0.295
    r_arc = ss * 0.140

    fg_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fg_layer)
    fg_rgba = (*hex_to_rgb(fg_resolved), 255)

    for k in range(6):
        ang = k * math.pi / 3.0 - math.pi / 6.0
        ca = math.cos(ang)
        sa = math.sin(ang)
        nx, ny = -sa, ca
        pts = [(cx + r_in * ca - r_arc * nx, cy + r_in * sa - r_arc * ny)]
        acx = cx + r_out * ca
        acy = cy + r_out * sa
        for i in range(13):
            t = math.pi * i / 12.0
            px = acx + r_arc * (math.sin(t) * ca - math.cos(t) * nx)
            py = acy + r_arc * (math.sin(t) * sa - math.cos(t) * ny)
            pts.append((px, py))
        pts.append((cx + r_in * ca + r_arc * nx, cy + r_in * sa + r_arc * ny))
        draw.line(pts, fill=fg_rgba, width=stroke, joint="curve")

    bg_rgba = Image.new("RGBA", (ss, ss), (*hex_to_rgb(bg_hex), 255))
    comp = Image.alpha_composite(bg_rgba, fg_layer).convert("RGB")
    img = comp.resize((size, size), Image.Resampling.BICUBIC)

    ph = ImageTk.PhotoImage(img)
    if len(_CODEX_LOGO_CACHE) > 128:
        _CODEX_LOGO_CACHE.clear()
    _CODEX_LOGO_CACHE[key] = ph
    return ph


def get_claude_logo_photo(size=14, bg_hex="#0c0c10", fg_hex="#d97757"):
    """Render cached, 4x-supersampled 8-ray terracotta Claude starburst onto bg_hex."""
    size = max(1, int(size))
    fg_resolved = fg_hex or "#d97757"
    key = (size, bg_hex, fg_resolved)
    ph = _CLAUDE_LOGO_CACHE.get(key)
    if ph is not None:
        return ph

    scale = 4
    ss = size * scale
    cx = (ss - 1) * 0.5
    cy = (ss - 1) * 0.5
    fg_rgba = (*hex_to_rgb(fg_resolved), 255)

    fg_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fg_layer)

    r_core = ss * 0.125
    w_base = ss * 0.058
    w_tip = ss * 0.032
    for k in range(8):
        ang = k * (math.pi / 4.0) + (math.pi / 16.0)
        ca = math.cos(ang)
        sa = math.sin(ang)
        nx, ny = -sa, ca
        r_tip = ss * (0.42 if (k % 2 == 0) else 0.36)
        tx = cx + r_tip * ca
        ty = cy + r_tip * sa
        poly = [
            (cx + w_base * nx, cy + w_base * ny),
            (tx + w_tip * nx, ty + w_tip * ny),
            (tx - w_tip * nx, ty - w_tip * ny),
            (cx - w_base * nx, cy - w_base * ny),
        ]
        draw.polygon(poly, fill=fg_rgba)
        draw.ellipse((tx - w_tip, ty - w_tip, tx + w_tip, ty + w_tip), fill=fg_rgba)

    draw.ellipse((cx - r_core, cy - r_core, cx + r_core, cy + r_core), fill=fg_rgba)

    bg_rgba = Image.new("RGBA", (ss, ss), (*hex_to_rgb(bg_hex), 255))
    comp = Image.alpha_composite(bg_rgba, fg_layer).convert("RGB")
    img = comp.resize((size, size), Image.Resampling.BICUBIC)

    ph = ImageTk.PhotoImage(img)
    if len(_CLAUDE_LOGO_CACHE) > 128:
        _CLAUDE_LOGO_CACHE.clear()
    _CLAUDE_LOGO_CACHE[key] = ph
    return ph


def get_opencode_logo_photo(size=14, bg_hex="#0c0c10", fg_hex="#f5f5f7"):
    """Render cached, 4x-supersampled geometric OpenCode nested-square mark onto bg_hex."""
    size = max(1, int(size))
    fg_resolved = fg_hex or "#f5f5f7"
    key = (size, bg_hex, fg_resolved)
    ph = _OPENCODE_LOGO_CACHE.get(key)
    if ph is not None:
        return ph

    scale = 4
    ss = size * scale
    fg_rgb = hex_to_rgb(fg_resolved)
    fg_rgba = (*fg_rgb, 255)
    core_rgba = (*fg_rgb, 140)

    fg_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fg_layer)

    pad = max(2, int(round(ss * 0.11)))
    stroke = max(3, int(round(ss * 0.135)))
    outer_r = max(2, int(round(ss * 0.12)))
    draw.rounded_rectangle(
        (pad, pad, ss - 1 - pad, ss - 1 - pad),
        radius=outer_r,
        outline=fg_rgba,
        width=stroke,
    )

    inner_x = pad + stroke + max(2, int(round(ss * 0.08)))
    inner_top = pad + stroke + max(3, int(round(ss * 0.16)))
    inner_bot = ss - 1 - pad - stroke - max(1, int(round(ss * 0.06)))
    inner_r = max(1, int(round(ss * 0.05)))
    if inner_x < (ss - 1 - inner_x) and inner_top < inner_bot:
        draw.rounded_rectangle(
            (inner_x, inner_top, ss - 1 - inner_x, inner_bot),
            radius=inner_r,
            fill=core_rgba,
        )

    bg_rgba = Image.new("RGBA", (ss, ss), (*hex_to_rgb(bg_hex), 255))
    comp = Image.alpha_composite(bg_rgba, fg_layer).convert("RGB")
    img = comp.resize((size, size), Image.Resampling.BICUBIC)

    ph = ImageTk.PhotoImage(img)
    if len(_OPENCODE_LOGO_CACHE) > 128:
        _OPENCODE_LOGO_CACHE.clear()
    _OPENCODE_LOGO_CACHE[key] = ph
    return ph


def _render_album_placeholder_rgba(size, inner_bg, border_hex):
    """Render a 4x-supersampled minimalist vinyl disc placeholder on inner_bg."""
    scale = 4
    ss = size * scale
    in_rgb = hex_to_rgb(inner_bg)
    bd_rgb = hex_to_rgb(border_hex) if border_hex else tuple(min(255, c + 38) for c in in_rgb)

    disc_fill = tuple(int(in_rgb[i] * 0.55 + bd_rgb[i] * 0.45) for i in range(3))
    disc_rim = tuple(min(255, bd_rgb[i] + 34) for i in range(3))
    groove_col = tuple(min(255, int(disc_fill[i] + 20)) for i in range(3))
    label_col = tuple(min(255, bd_rgb[i] + 58) for i in range(3))

    img = Image.new("RGBA", (ss, ss), (*in_rgb, 255))
    draw = ImageDraw.Draw(img)
    cx = (ss - 1) * 0.5
    cy = (ss - 1) * 0.5

    r_outer = ss * 0.35
    r_groove = ss * 0.24
    r_label = ss * 0.125
    r_hole = ss * 0.044
    rim_w = max(2, int(round(scale * 0.9)))
    groove_w = max(1, int(round(scale * 0.55)))

    draw.ellipse(
        (cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer),
        fill=(*disc_fill, 255),
        outline=(*disc_rim, 255),
        width=rim_w,
    )
    draw.ellipse(
        (cx - r_groove, cy - r_groove, cx + r_groove, cy + r_groove),
        outline=(*groove_col, 255),
        width=groove_w,
    )
    draw.ellipse(
        (cx - r_label, cy - r_label, cx + r_label, cy + r_label),
        fill=(*label_col, 255),
    )
    draw.ellipse(
        (cx - r_hole, cy - r_hole, cx + r_hole, cy + r_hole),
        fill=(*in_rgb, 255),
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def get_album_art_photo(
    thumb_bytes,
    cache_key,
    size=56,
    radius=10,
    parent_bg="#0c0c10",
    inner_bg="#131319",
    border_hex="#262632",
):
    """
    Return a cached ImageTk.PhotoImage (size x size) of album art composited onto
    parent_bg with 4x-supersampled rounded corners and a 1px border in border_hex.
    Falls back to a minimalist geometric vinyl placeholder on None or invalid bytes.
    """
    size = max(1, int(size))
    rad = max(0, min(int(radius), size // 2))
    has_bytes = (
        thumb_bytes is not None
        and isinstance(thumb_bytes, (bytes, bytearray, memoryview))
        and 0 < len(thumb_bytes) <= _ALBUM_ART_MAX_BYTES
    )
    ck = cache_key or "__empty__"
    key = (ck, has_bytes, size, rad, parent_bg, inner_bg, border_hex or "")
    cached = _ALBUM_ART_CACHE.get(key)
    if cached is not None:
        _ALBUM_ART_CACHE.move_to_end(key)
        return cached

    art_rgba = None
    if has_bytes:
        try:
            with Image.open(io.BytesIO(thumb_bytes)) as raw_im:
                src = raw_im.convert("RGBA")
            iw, ih = src.size
            if iw > 0 and ih > 0:
                side = min(iw, ih)
                left = (iw - side) // 2
                top = (ih - side) // 2
                sq = src.crop((left, top, left + side, top + side))
                art_resized = sq.resize((size, size), Image.Resampling.LANCZOS)
                inner_layer = Image.new("RGBA", (size, size), (*hex_to_rgb(inner_bg), 255))
                art_rgba = Image.alpha_composite(inner_layer, art_resized)
        except Exception:
            art_rgba = None

    if art_rgba is None:
        art_rgba = _render_album_placeholder_rgba(size, inner_bg, border_hex)

    scale = 4
    ss = size * scale
    if rad > 0:
        mask_4x = Image.new("L", (ss, ss), 0)
        ImageDraw.Draw(mask_4x).rounded_rectangle(
            (0, 0, ss - 1, ss - 1),
            radius=rad * scale,
            fill=255,
        )
        mask_1x = mask_4x.resize((size, size), Image.Resampling.LANCZOS)
        art_masked = art_rgba.copy()
        art_masked.putalpha(mask_1x)
        parent_layer = Image.new("RGBA", (size, size), (*hex_to_rgb(parent_bg), 255))
        comp = Image.alpha_composite(parent_layer, art_masked)
    else:
        comp = art_rgba

    if border_hex:
        bd_4x = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
        bd_draw = ImageDraw.Draw(bd_4x)
        bd_rgba = (*hex_to_rgb(border_hex), 255)
        if rad > 0:
            bd_draw.rounded_rectangle(
                (0, 0, ss - 1, ss - 1),
                radius=rad * scale,
                fill=None,
                outline=bd_rgba,
                width=scale,
            )
        else:
            bd_draw.rectangle(
                (0, 0, ss - 1, ss - 1),
                fill=None,
                outline=bd_rgba,
                width=scale,
            )
        bd_1x = bd_4x.resize((size, size), Image.Resampling.BICUBIC)
        comp = Image.alpha_composite(comp, bd_1x)

    ph = ImageTk.PhotoImage(comp.convert("RGB"))
    _ALBUM_ART_CACHE[key] = ph
    while len(_ALBUM_ART_CACHE) > _ALBUM_ART_CACHE_MAX:
        _ALBUM_ART_CACHE.popitem(last=False)
    return ph


def _draw_arc_with_caps(draw, cx, cy, radius, start_deg, end_deg, stroke, fill_rgba):
    """Draw a smooth circular arc with rounded end-caps on a 4x RGBA canvas."""
    draw.arc(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        start=start_deg,
        end=end_deg,
        fill=fill_rgba,
        width=stroke,
    )
    cap_r = max(1.0, stroke * 0.48)
    mid_r = max(0.0, radius - stroke * 0.5)
    for deg in (start_deg, end_deg):
        rad = math.radians(deg)
        ex = cx + mid_r * math.cos(rad)
        ey = cy + mid_r * math.sin(rad)
        draw.ellipse((ex - cap_r, ey - cap_r, ex + cap_r, ey + cap_r), fill=fill_rgba)


_MATERIAL_SYMBOL_MASKS = {
    "prev": "skip_previous.png",
    "next": "skip_next.png",
    "play": "play_arrow.png",
    "pause": "pause.png",
    "music_note": "music_note.png",
    "settings": "settings.png",
    "up": "keyboard_arrow_up.png",
    "down": "keyboard_arrow_down.png",
    "left": "keyboard_arrow_left.png",
    "right": "keyboard_arrow_right.png",
    "upload": "arrow_upward.png",
    "download": "arrow_downward.png",
    "power": "power_settings_new.png",
}
_MATERIAL_SYMBOLS_DIR = os.path.join(os.path.dirname(__file__), "assets", "material-symbols")


def get_media_glyph_photo(kind, size, fg_hex, bg_hex):
    """
    Render cached, 4x-supersampled multimedia glyphs onto bg_hex.
    Material Symbols kinds plus the existing vol, mute, and media indicators.
    """
    k = str(kind or "media").strip().lower()
    size = max(1, int(size))
    key = (k, size, fg_hex, bg_hex)
    cached = _MEDIA_GLYPH_CACHE.get(key)
    if cached is not None:
        _MEDIA_GLYPH_CACHE.move_to_end(key)
        return cached

    scale = 4
    ss = size * scale
    s = float(ss)
    fg_rgba = (*hex_to_rgb(fg_hex), 255)
    layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    if k in _MATERIAL_SYMBOL_MASKS:
        with Image.open(os.path.join(_MATERIAL_SYMBOLS_DIR, _MATERIAL_SYMBOL_MASKS[k])) as mask:
            layer = Image.new("RGBA", (ss, ss), fg_rgba)
            layer.putalpha(mask.resize((ss, ss), Image.Resampling.LANCZOS))
    elif k in ("vol", "mute"):
        # Shared speaker silhouette so vol <-> mute toggle never shifts position
        speaker_poly = [
            (0.11 * s, 0.37 * s),
            (0.27 * s, 0.37 * s),
            (0.46 * s, 0.19 * s),
            (0.49 * s, 0.19 * s),
            (0.49 * s, 0.81 * s),
            (0.46 * s, 0.81 * s),
            (0.27 * s, 0.63 * s),
            (0.11 * s, 0.63 * s),
        ]
        draw.polygon(speaker_poly, fill=fg_rgba)
        if k == "vol":
            sw = max(2, int(round(0.075 * s)))
            acx = 0.48 * s
            acy = 0.50 * s
            _draw_arc_with_caps(draw, acx, acy, 0.20 * s, -45, 45, sw, fg_rgba)
            _draw_arc_with_caps(draw, acx, acy, 0.37 * s, -50, 50, sw, fg_rgba)
        else:
            sw = max(2, int(round(0.078 * s)))
            x_a, x_b = 0.60 * s, 0.87 * s
            y_a, y_b = 0.365 * s, 0.635 * s
            draw.line([(x_a, y_a), (x_b, y_b)], fill=fg_rgba, width=sw)
            draw.line([(x_a, y_b), (x_b, y_a)], fill=fg_rgba, width=sw)
            cap_r = max(1.0, sw * 0.48)
            for px, py in ((x_a, y_a), (x_b, y_b), (x_a, y_b), (x_b, y_a)):
                draw.ellipse((px - cap_r, py - cap_r, px + cap_r, py + cap_r), fill=fg_rgba)
    else:
        # "media" (and fallback): 3 minimalist audio wave / equalizer columns
        bw = 0.17 * s
        gap = 0.105 * s
        x0 = 0.14 * s
        y_bot = 0.83 * s
        rad = max(1, int(round(bw * 0.45)))
        heights = (0.40 * s, 0.66 * s, 0.50 * s)
        for idx, bh in enumerate(heights):
            bx0 = x0 + idx * (bw + gap)
            draw.rounded_rectangle(
                (bx0, y_bot - bh, bx0 + bw, y_bot),
                radius=rad,
                fill=fg_rgba,
            )

    bg_rgba = Image.new("RGBA", (ss, ss), (*hex_to_rgb(bg_hex), 255))
    comp = Image.alpha_composite(bg_rgba, layer).convert("RGB")
    img = comp.resize((size, size), Image.Resampling.LANCZOS)

    ph = ImageTk.PhotoImage(img)
    _MEDIA_GLYPH_CACHE[key] = ph
    while len(_MEDIA_GLYPH_CACHE) > _MEDIA_GLYPH_CACHE_MAX:
        _MEDIA_GLYPH_CACHE.popitem(last=False)
    return ph


# ==============================================================================
# NOCHIBARMANAGER
# ==============================================================================
# Resting Dynamic Island capsule geometry
_ISLAND_TOP_GAP  = 8
_NOCHI_W_DEFAULT = 256
_NOCHI_W_ACTIVE  = 278
_NOCHI_H         = 28
_HOVER_DWELL_MS  = 120
_BOTTOM_R        = 14
_EAR_W           = 10

# Chroma key placeholder kept for signature compatibility
_OUTER_KEY       = "#010203"


class _NochiWindow:
    """Single top-center Nochi bar window for one monitor."""

    def __init__(self, parent_root, mon_dict, palette, font_d,
                 on_expand_fn, hover_open_fn):
        self.mon        = mon_dict
        self.on_expand  = on_expand_fn
        self.hover_open = hover_open_fn
        self._hovered   = False
        self._hidden    = False
        self._hover_after = None
        self._photo     = None
        self._last_rgba = None
        self._hw_led_ph = None
        self._agent_led_ph = None
        self._agent_led2_ph = None
        self._last_args = (palette, font_d, {}, {}, [], 0, False)

        ml, mt, mr, mb = mon_dict["monitor"]
        nochi_w = _NOCHI_W_DEFAULT
        nochi_h = _NOCHI_H
        x = ml + (mr - ml - nochi_w) // 2
        y = mt + _ISLAND_TOP_GAP

        self.nochi_w = nochi_w
        self.nochi_h = nochi_h
        self.x = x
        self.y = y
        self._palette = palette

        self.win = tk.Toplevel(parent_root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{nochi_w}x{nochi_h}+{x}+{y}")
        self.win.configure(bg=palette.get("nochi_bg", "#000000"))

        self.canvas = tk.Canvas(
            self.win,
            width=nochi_w, height=nochi_h,
            bg=palette.get("nochi_bg", "#000000"),
            bd=0, highlightthickness=0, cursor="hand2",
        )
        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<Enter>", self._on_enter)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<Button-1>", self._on_click)

        self._hwnd = None
        self.win.update_idletasks()
        self._post_map()

    def _post_map(self):
        try:
            self._hwnd = get_top_hwnd(self.win)
            apply_toolwindow_style(self._hwnd, layered=True)
            apply_win11_dwm(self._hwnd, rounded=False, corner_pref=1)
            u32.SetWindowRgn(self._hwnd, 0, False)
            self._draw(*self._last_args)
            if not self._hidden:
                u32.SetWindowPos(
                    self._hwnd, HWND_TOPMOST,
                    self.x, self.y, self.nochi_w, self.nochi_h,
                    SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
        except Exception:
            pass

    def _on_enter(self, _event=None):
        if is_screen_capture_or_drag_active():
            return
        self._hovered = True
        self._draw(*self._last_args)
        if self.hover_open and self.hover_open():
            if self._hover_after is None:
                self._hover_after = self.win.after(_HOVER_DWELL_MS, self._trigger_expand)

    def _on_leave(self, _event=None):
        self._hovered = False
        self._draw(*self._last_args)
        if self._hover_after is not None:
            self.win.after_cancel(self._hover_after)
            self._hover_after = None

    def _trigger_expand(self):
        self._hover_after = None
        if is_screen_capture_or_drag_active():
            self._hovered = False
            self._draw(*self._last_args)
            return
        if self._hovered and self.on_expand:
            try:
                self.on_expand(self.mon, engaged=False)
            except TypeError:
                self.on_expand(self.mon)

    def _on_click(self, _event=None):
        if self._hover_after is not None:
            self.win.after_cancel(self._hover_after)
            self._hover_after = None
        if self.on_expand:
            try:
                self.on_expand(self.mon, engaged=True)
            except TypeError:
                self.on_expand(self.mon)

    def _draw(self, palette, font_d, sys_data, agents_data, devices_data, pulse_phase, media_playing=False, media_phase=None):
        eff_mp = pulse_phase if media_phase is None else media_phase
        self._last_args = (palette, font_d, sys_data, agents_data, devices_data, pulse_phase, bool(media_playing), eff_mp)
        try:
            c   = self.canvas
            w   = self.nochi_w
            h   = self.nochi_h
            pal = palette
            nbg = pal.get("nochi_bg", "#000000")
            nbd = pal.get("accent", "#e5e5ea") if self._hovered else pal.get("nochi_border", "#2c2c38")

            c.configure(bg=nbg)
            c.delete("all")

            # ---- Left wing: HW LED + CPU% or Low Battery ----
            cpu_pct = int(round(float((sys_data or {}).get("cpu", 0))))
            ram_pct = float((sys_data or {}).get("ram_pct", 0))
            dsk_pct = float((sys_data or {}).get("dsk_pct", 0))
            max_hw = max(float(cpu_pct), ram_pct, dsk_pct)

            bat_low = None
            if devices_data:
                lows = [d["level"] for d in devices_data
                        if d.get("connected") and not d.get("charging")
                        and isinstance(d.get("level"), (int, float)) and d["level"] <= 20]
                if lows:
                    bat_low = int(min(lows))

            pulse_hi = (pulse_phase % 2) == 0
            if max_hw >= 90.0 or (bat_low is not None and bat_low <= 15):
                hw_col = pal.get("err", "#ef4444")
                hw_glow = 1.0 if pulse_hi else 0.30
            elif max_hw >= 80.0 or bat_low is not None:
                hw_col = pal.get("warn", "#f59e0b")
                hw_glow = 0.85 if pulse_hi else 0.35
            else:
                hw_col = "#4ade80"
                hw_glow = 0.30

            led_size = 10
            cy = h // 2
            led_x = 14
            ph_led = get_led_photo(led_size, nbg, hw_col, hw_glow)
            self._hw_led_ph = ph_led
            c.create_image(led_x, cy, anchor="w", image=ph_led)

            mono_font = (font_d or {}).get("mono", "Cascadia Code")
            ui_font   = (font_d or {}).get("ui", "Segoe UI")

            if bat_low is not None:
                left_text = f"BAT {bat_low}%"
                txt_col = pal.get("warn", "#f59e0b")
            else:
                left_text = f"CPU {cpu_pct}%"
                txt_col = pal.get("text", "#f5f5f7") if self._hovered else pal.get("muted", "#8e8e98")

            c.create_text(
                led_x + led_size + 4, cy,
                text=left_text, anchor="w",
                font=(mono_font, -11, "bold"),
                fill=txt_col,
            )

            # ---- Center: live HH:MM vertically centered in capsule ----
            now_str = time.strftime("%H:%M")
            text_col = pal.get("text", "#f5f5f7")
            c.create_text(
                w // 2, cy,
                text=now_str, anchor="center",
                font=(mono_font, -12, "bold"),
                fill=text_col,
            )

            # ---- Right wing: Agents LED(s) + RUN/DONE/WAIT/IDLE badge ----
            run_cnt  = int((agents_data or {}).get("run",  0))
            done_cnt = int((agents_data or {}).get("done", 0))
            wait_cnt = int((agents_data or {}).get("wait", 0))

            rled_x = w - 14 - led_size
            badge_text = None
            badge_col = None
            if (run_cnt > 0 or wait_cnt > 0) and done_cnt > 0:
                # 2 simultaneous states -> 2 LEDs side by side, no text
                if run_cnt > 0:
                    led1_col  = "#38bdf8"
                    led1_glow = 1.0 if pulse_hi else 0.25
                else:
                    led1_col  = pal.get("warn", "#f59e0b")
                    led1_glow = 0.50
                led2_glow = 1.0 if pulse_hi else 0.22
                led1_x = rled_x - led_size - 6
                led1_ph = get_led_photo(led_size, nbg, led1_col, led1_glow)
                rled_ph = get_led_photo(led_size, nbg, "#4ade80", led2_glow)
                self._agent_led_ph = rled_ph
                self._agent_led2_ph = led1_ph
                c.create_image(led1_x, cy, anchor="w", image=led1_ph)
                c.create_image(rled_x, cy, anchor="w", image=rled_ph)
                leds_right = ((led1_x, led1_col, led1_glow), (rled_x, "#4ade80", led2_glow))
            else:
                self._agent_led2_ph = None
                if run_cnt > 0:
                    badge_text    = f"{run_cnt} RUN"
                    agent_led_col = "#38bdf8"
                    badge_col     = "#7dd3fc"
                    ag_glow       = 1.0 if pulse_hi else 0.25
                elif done_cnt > 0:
                    badge_text    = f"{done_cnt} DONE"
                    agent_led_col = "#4ade80"
                    badge_col     = "#4ade80"
                    ag_glow       = 1.0 if pulse_hi else 0.22
                elif wait_cnt > 0:
                    badge_text    = f"{wait_cnt} WAIT"
                    agent_led_col = pal.get("warn", "#f59e0b")
                    badge_col     = pal.get("warn", "#f59e0b")
                    ag_glow       = 0.45
                else:
                    badge_text    = "IDLE"
                    agent_led_col = pal.get("track", "#22222c")
                    badge_col     = pal.get("muted", "#8e8e98")
                    ag_glow       = 0.0

                rled_ph = get_led_photo(led_size, nbg, agent_led_col, ag_glow)
                self._agent_led_ph = rled_ph
                c.create_image(rled_x, cy, anchor="w", image=rled_ph)

                c.create_text(
                    rled_x - 4, cy,
                    text=badge_text, anchor="e",
                    font=(ui_font, -11, "bold"),
                    fill=badge_col,
                )
                leds_right = ((rled_x, agent_led_col, ag_glow),)

            media_col = pal.get("ok", pal.get("accent", "#4ade80"))
            show_media_eq = bool(media_playing)
            if show_media_eq:
                eq_x0 = w // 2 + 27
                eq_y_bot = min(h - 3, cy + 5)
                for idx, bh in enumerate(_calc_media_eq_heights(eff_mp)):
                    bx0 = eq_x0 + idx * 4
                    c.create_rectangle(
                        bx0, eq_y_bot - bh, bx0 + 2, eq_y_bot,
                        fill=media_col, outline="",
                    )

            rgba_img = render_nochi_bar_rgba(
                w, h, _BOTTOM_R, nbg, nbd, self._hovered,
                mono_font, ui_font,
                hw_col, hw_glow, left_text, txt_col,
                now_str, text_col,
                leds_right, badge_text=badge_text, badge_col=badge_col,
                media_playing=show_media_eq,
                media_phase=eff_mp,
                media_col=media_col,
            )
            self._last_rgba = rgba_img
            if self._hwnd:
                const_alpha = 255 if self._hovered else 245
                update_layered_pil_rgba(self._hwnd, rgba_img, self.x, self.y, const_alpha=const_alpha)
        except Exception:
            pass

    def update_data(self, palette, font_d, sys_data, agents_data, devices_data, pulse_phase, media_playing=False, media_phase=None):
        run_cnt  = int((agents_data or {}).get("run",  0))
        done_cnt = int((agents_data or {}).get("done", 0))
        wait_cnt = int((agents_data or {}).get("wait", 0))
        mp = bool(media_playing)
        bat_low = False
        if devices_data:
            bat_low = any(
                d.get("connected") and not d.get("charging")
                and isinstance(d.get("level"), (int, float)) and d["level"] <= 20
                for d in devices_data
            )
        single_active = (
            (run_cnt > 0 and done_cnt == 0)
            or (done_cnt > 0 and run_cnt == 0 and wait_cnt == 0)
            or (wait_cnt > 0 and mp)
        )
        new_w = _NOCHI_W_ACTIVE if (single_active or bat_low) else _NOCHI_W_DEFAULT
        size_changed = (new_w != self.nochi_w)
        if size_changed:
            self.nochi_w = new_w
            ml, mt, mr, mb = self.mon["monitor"]
            self.x = ml + (mr - ml - new_w) // 2
            self.y = mt + _ISLAND_TOP_GAP
            self.canvas.config(width=new_w)
            self.win.geometry(f"{new_w}x{self.nochi_h}+{self.x}+{self.y}")
            self.win.update_idletasks()
        self._palette = palette
        self._draw(palette, font_d, sys_data, agents_data, devices_data, pulse_phase, media_playing=mp, media_phase=media_phase)
        if size_changed and self._hwnd and not self._hidden:
            u32.SetWindowPos(
                self._hwnd, HWND_TOPMOST,
                self.x, self.y, new_w, self.nochi_h,
                SWP_NOACTIVATE | SWP_SHOWWINDOW,
            )

    def keep_topmost(self):
        if self._hidden or is_screen_capture_or_drag_active():
            return
        try:
            if self._hwnd:
                u32.SetWindowPos(
                    self._hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                )
        except Exception:
            pass

    def show(self):
        self._hidden = False
        try:
            self.win.deiconify()
            self.win.update_idletasks()
            if not self._hwnd:
                self._hwnd = get_top_hwnd(self.win)
            if self._hwnd:
                apply_toolwindow_style(self._hwnd, layered=True)
                apply_win11_dwm(self._hwnd, rounded=False, corner_pref=1)
                u32.SetWindowRgn(self._hwnd, 0, False)
                if self._last_rgba is not None:
                    update_layered_pil_rgba(
                        self._hwnd, self._last_rgba, self.x, self.y,
                        const_alpha=255 if self._hovered else 245,
                    )
                else:
                    self._draw(*self._last_args)
                u32.SetWindowPos(
                    self._hwnd, HWND_TOPMOST,
                    self.x, self.y, self.nochi_w, self.nochi_h,
                    SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
        except Exception:
            pass

    def hide(self):
        self._hidden = True
        self._hovered = False
        if self._hover_after is not None:
            try:
                self.win.after_cancel(self._hover_after)
            except Exception:
                pass
            self._hover_after = None
        try:
            self.win.withdraw()
        except Exception:
            pass

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass


class NochiBarManager:
    """
    Manages the resting Dynamic Island capsule window(s) across monitors.
    Anchors at top-center of each active monitor, floating _ISLAND_TOP_GAP px below top edge.
    """

    def __init__(
        self,
        root,
        get_palette_fn,
        get_font_fn,
        get_theme_name_fn,
        on_expand_fn,
        get_hover_open_fn,
        get_all_monitors_fn,
    ):
        self._root             = root
        self._get_palette      = get_palette_fn
        self._get_font         = get_font_fn
        self._get_theme_name   = get_theme_name_fn
        self._on_expand        = on_expand_fn
        self._get_hover_open   = get_hover_open_fn
        self._get_all_monitors = get_all_monitors_fn

        self._windows   = []  # list of _NochiWindow
        self._sys_data  = {}
        self._agents_data = {}
        self._devices_data = []
        self._pulse_phase  = 0
        self._media_playing = False

        self.rebuild()

    def rebuild(self):
        """Destroy existing Nochi windows and create fresh ones for active monitors."""
        for nw in self._windows:
            nw.destroy()
        self._windows = []

        all_mons_flag = self._get_all_monitors()
        mons = get_all_monitors_full()
        if not all_mons_flag:
            mons = [m for m in mons if m["is_primary"]] or mons[:1]

        palette = self._get_palette()
        font_d  = self._get_font()

        for mon in mons:
            nw = _NochiWindow(
                self._root, mon, palette, font_d,
                self._on_expand, self._get_hover_open,
            )
            self._windows.append(nw)

    def update_data(self, sys_data, agents_data, devices_data, pulse_phase, media_playing=False, media_phase=None):
        self._sys_data     = sys_data or {}
        self._agents_data  = agents_data or {}
        self._devices_data = devices_data or []
        self._pulse_phase  = int(pulse_phase)
        self._media_playing = bool(media_playing)
        palette = self._get_palette()
        font_d  = self._get_font()
        for nw in self._windows:
            try:
                nw.update_data(
                    palette, font_d, self._sys_data, self._agents_data,
                    self._devices_data, self._pulse_phase,
                    media_playing=self._media_playing,
                    media_phase=media_phase,
                )
            except Exception:
                pass

    def show(self):
        for nw in self._windows:
            nw.show()

    def hide(self):
        for nw in self._windows:
            nw.hide()

    def keep_topmost(self):
        for nw in self._windows:
            nw.keep_topmost()

    def get_nochi_rect(self, mon_dict):
        """Return (x, y, w, h) of the resting Nochi bar on the given monitor."""
        ml, mt, mr, mb = mon_dict["monitor"]
        # Check if we have an active window for this monitor
        for nw in self._windows:
            nm = nw.mon["monitor"]
            if nm == (ml, mt, mr, mb):
                return (nw.x, nw.y, nw.nochi_w, nw.nochi_h)
        # Fallback: compute
        nochi_w = _NOCHI_W_DEFAULT
        x = ml + (mr - ml - nochi_w) // 2
        return (x, mt + _ISLAND_TOP_GAP, nochi_w, _NOCHI_H)

    def destroy(self):
        for nw in self._windows:
            nw.destroy()
        self._windows = []
        try:
            winmm.timeEndPeriod(1)
        except Exception:
            pass
