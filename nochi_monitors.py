# nochi_monitors.py -- Nochi backend (agy2)
# Pure Python + ctypes Win32. NO tkinter / PIL / pystray imports.
# NON_ASCII = 0  (all source bytes are 7-bit ASCII)

from concurrent.futures import ThreadPoolExecutor, as_completed
import asyncio
import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
import re
import secrets
import sqlite3
import string
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

NON_ASCII = 0

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------
GEMINI_DIR = os.path.expanduser(r"~/.gemini")
ANTIGRAVITY_DIR = os.path.join(GEMINI_DIR, "antigravity")
BRAIN_DIR = os.path.join(ANTIGRAVITY_DIR, "brain")
CONV_DIR = os.path.join(ANTIGRAVITY_DIR, "conversations")
ANN_DIR = os.path.join(ANTIGRAVITY_DIR, "annotations")
VAULT_DIR = os.path.join(GEMINI_DIR, "vault")
SLOTS_FILE = os.path.join(GEMINI_DIR, "slots.json")
T3_USERDATA_DIR = os.path.expanduser(r"~/.t3/userdata")
T3_PROVIDERS_DIR = os.path.join(T3_USERDATA_DIR, "providers")
T3_STATE_DB = os.path.join(T3_USERDATA_DIR, "statev2.sqlite")
CODEX_AUTH_FILE = os.path.expanduser(r"~/.codex/auth.json")
OPENCODE_DB_FILE = os.path.expanduser(r"~/.local/share/opencode/opencode.db")

_DEFAULT_GEMINI_DIR = GEMINI_DIR
_DEFAULT_SLOTS_FILE = SLOTS_FILE
_DEFAULT_VAULT_DIR = VAULT_DIR
_DEFAULT_T3_PROVIDERS_DIR = T3_PROVIDERS_DIR
_DEFAULT_CODEX_AUTH_FILE = CODEX_AUTH_FILE
_DEFAULT_OPENCODE_DB_FILE = OPENCODE_DB_FILE

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
UI_CFG_FILE = os.path.join(APP_DIR, "nochi_config.json")
LOG_FILE = os.path.join(APP_DIR, "nochi.log")
ICON_FILE = os.path.join(APP_DIR, "nochi.ico")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_KEY_NAME = "Nochi"
STARTUP_APPROVED_PATH = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
STARTUP_LNK_NAME = "Nochi.lnk"

# OAuth credentials loaded from env or gitignored local config (nochi_oauth.json)
_OAUTH_CFG_MAX_BYTES = 256 * 1024


def _load_oauth_client_config():
    cid = os.environ.get("NOCHI_OAUTH_CLIENT_ID", "").strip()
    csec = os.environ.get("NOCHI_OAUTH_CLIENT_SECRET", "").strip()
    if cid and csec:
        return cid, csec
    for cfg_path in (
        os.path.join(APP_DIR, "nochi_oauth.json"),
        os.path.join(GEMINI_DIR, "nochi_oauth.json"),
    ):
        try:
            if os.path.islink(cfg_path):
                continue
            if os.path.getsize(cfg_path) > _OAUTH_CFG_MAX_BYTES:
                continue
            with open(cfg_path, "r", encoding="utf-8") as fh:
                raw = fh.read(_OAUTH_CFG_MAX_BYTES + 1)
            if len(raw.encode("utf-8")) > _OAUTH_CFG_MAX_BYTES:
                continue
            data = json.loads(raw)
            if isinstance(data, dict):
                cid = cid or str(data.get("client_id") or "").strip()
                csec = csec or str(data.get("client_secret") or "").strip()
                if cid and csec:
                    return cid, csec
        except Exception:
            continue
    return cid, csec


_CLIENT_ID, _CLIENT_SECRET = _load_oauth_client_config()

_CODEX_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
_CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
_CODEX_TOKEN_URL = "https://auth.openai.com/api/accounts/oauth/token"
_CODEX_DEFAULT_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
_OPENCODE_GO_USAGE_URL = "https://opencode.ai/zen/go/v1/usage"
_OPENCODE_DEFAULT_CONSOLE = "https://opencode.ai/console"
_OPENCODE_UA = "opencode/2.5.1"
_OPENCODE_RATE_LIMIT_WINDOW_MS = 6 * 3600 * 1000

# ---------------------------------------------------------------------------
# Win32 Structures (64-bit safe)
# ---------------------------------------------------------------------------
class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class MEMEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class MIB_IFROW(ctypes.Structure):
    _fields_ = [
        ("wszName", wintypes.WCHAR * 256),
        ("dwIndex", wintypes.DWORD),
        ("dwType", wintypes.DWORD),
        ("dwMtu", wintypes.DWORD),
        ("dwSpeed", wintypes.DWORD),
        ("dwPhysAddrLen", wintypes.DWORD),
        ("bPhysAddr", ctypes.c_ubyte * 8),
        ("dwAdminStatus", wintypes.DWORD),
        ("dwOperStatus", wintypes.DWORD),
        ("dwLastChange", wintypes.DWORD),
        ("dwInOctets", wintypes.DWORD),
        ("dwInUcastPkts", wintypes.DWORD),
        ("dwInNUcastPkts", wintypes.DWORD),
        ("dwInDiscards", wintypes.DWORD),
        ("dwInErrors", wintypes.DWORD),
        ("dwInUnknownProtos", wintypes.DWORD),
        ("dwOutOctets", wintypes.DWORD),
        ("dwOutUcastPkts", wintypes.DWORD),
        ("dwOutNUcastPkts", wintypes.DWORD),
        ("dwOutDiscards", wintypes.DWORD),
        ("dwOutErrors", wintypes.DWORD),
        ("dwOutQLen", wintypes.DWORD),
        ("dwDescrLen", wintypes.DWORD),
        ("bDescr", ctypes.c_char * 256),
    ]


_WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class _WIN_MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class _RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", wintypes.HANDLE),
        ("wParam", wintypes.WPARAM),
    ]


# ---------------------------------------------------------------------------
# Win32 DLL handles + prototypes (64-bit safe)
# ---------------------------------------------------------------------------
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)

_k32.GetSystemTimes.argtypes = [ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
_k32.GetSystemTimes.restype = wintypes.BOOL

_k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMEX)]
_k32.GlobalMemoryStatusEx.restype = wintypes.BOOL

_k32.GetDiskFreeSpaceExW.argtypes = [
    wintypes.LPCWSTR,
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
]
_k32.GetDiskFreeSpaceExW.restype = wintypes.BOOL

_k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_k32.GetModuleHandleW.restype = wintypes.HMODULE

_k32.GetCurrentThreadId.argtypes = []
_k32.GetCurrentThreadId.restype = wintypes.DWORD

_u32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
_u32.RegisterClassExW.restype = wintypes.ATOM

_u32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
_u32.UnregisterClassW.restype = wintypes.BOOL

_u32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
]
_u32.CreateWindowExW.restype = wintypes.HWND

_u32.DestroyWindow.argtypes = [wintypes.HWND]
_u32.DestroyWindow.restype = wintypes.BOOL

_u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_u32.DefWindowProcW.restype = ctypes.c_ssize_t

_u32.GetMessageW.argtypes = [ctypes.POINTER(_WIN_MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_u32.GetMessageW.restype = ctypes.c_int

_u32.TranslateMessage.argtypes = [ctypes.POINTER(_WIN_MSG)]
_u32.TranslateMessage.restype = wintypes.BOOL

_u32.DispatchMessageW.argtypes = [ctypes.POINTER(_WIN_MSG)]
_u32.DispatchMessageW.restype = ctypes.c_ssize_t

_u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_u32.PostThreadMessageW.restype = wintypes.BOOL

_u32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(_RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
_u32.RegisterRawInputDevices.restype = wintypes.BOOL

_u32.GetRawInputData.argtypes = [
    wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT), wintypes.UINT,
]
_u32.GetRawInputData.restype = wintypes.UINT

_u32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT),
]
_u32.GetRawInputDeviceInfoW.restype = wintypes.UINT

_iphlpapi.GetIfTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.BOOL]
_iphlpapi.GetIfTable.restype = wintypes.DWORD

# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

_LOG_LOCK = threading.Lock()


def log_line(msg: str) -> None:
    with _LOG_LOCK:
        try:
            if os.path.islink(LOG_FILE):
                return
            if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 65536:
                with open(LOG_FILE, "w", encoding="utf-8") as f:
                    f.write("")
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
        except Exception:
            pass


def atomic_write_json(fpath: str, obj: dict) -> None:
    if os.path.islink(fpath):
        raise ValueError("symlink_target_rejected")
    parent = os.path.dirname(os.path.abspath(fpath)) or "."
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent,
            prefix=".nochi_",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp = f.name
            json.dump(obj, f, indent=2)
        os.replace(tmp, fpath)
    except Exception:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def _read_json_response(resp, limit: int = 1024 * 1024):
    try:
        raw = resp.read(limit + 1)
    except TypeError:
        raw = resp.read()
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if len(raw) > limit:
        raise ValueError("response_too_large")
    return json.loads(raw.decode("utf-8"))


def fmt_speed(bps: float) -> str:
    kb = bps / 1024.0
    if kb >= 1024.0:
        return "%.1fMB/s" % (kb / 1024.0)
    return "%dKB/s" % int(kb)


def _fmt_countdown_seconds(diff: int) -> str:
    if diff <= 0:
        return "0m"
    d = diff // 86400
    h = (diff % 86400) // 3600
    m = (diff % 3600) // 60
    if d > 0:
        return "%dd%dh" % (d, h)
    if h > 0:
        return "%dh%dm" % (h, m)
    return "%dm" % m


def fmt_countdown(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        diff = int((dt - datetime.now(timezone.utc)).total_seconds())
        return _fmt_countdown_seconds(diff)
    except Exception:
        return ""


def fmt_age_short(ts: float, now: float = None) -> str:
    if not ts or ts <= 0:
        return "--"
    diff = max(0, int((now if now is not None else time.time()) - ts))
    if diff < 60:
        return "%ds" % diff
    if diff < 3600:
        return "%dm" % (diff // 60)
    if diff < 86400:
        return "%dh" % (diff // 3600)
    return "%dd" % (diff // 86400)


def short_model_name(m: str) -> str:
    if not m:
        return ""
    s = str(m).lower()
    if "neon-high" in s:
        return "neon-hi"
    if "neon" in s:
        return "neon"
    if "flash-lite" in s or "flash_lite" in s:
        return "f-lite"
    if "flash" in s:
        return "flash"
    if "pro" in s:
        return "pro"
    if "claude" in s or "sonnet" in s:
        return "sonnet"
    if "opus" in s:
        return "opus"
    return s.split("-")[-1][:8]


_PASS_WORDS = {
    3: (
        "air", "arc", "ash", "bay", "bee", "box", "cub", "dew", "dot", "elm",
        "fin", "fir", "fix", "flo", "fog", "fox", "gem", "hex", "hub", "ice",
        "ink", "ivy", "jam", "jet", "joy", "key", "kit", "koi", "lab", "lap",
        "log", "map", "mix", "oak", "orb", "ore", "owl", "pad", "paw", "pea",
        "pin", "pod", "pop", "ray", "red", "rim", "rio", "run", "rye", "sea",
        "sky", "sun", "tag", "tap", "tea", "top", "van", "vox", "way", "zen",
    ),
    4: (
        "arch", "aura", "bark", "beam", "bell", "bird", "blue", "bolt", "bond", "book",
        "calm", "camp", "cape", "cave", "chip", "clay", "clip", "code", "coin", "cold",
        "cool", "core", "cove", "crag", "crow", "cube", "cyan", "dale", "dart", "dash",
        "dawn", "deep", "deer", "dock", "dome", "dove", "drop", "drum", "dune", "dusk",
        "echo", "edge", "fern", "fire", "fish", "flag", "flax", "flip", "flop", "flow",
        "flux", "foam", "fold", "folk", "ford", "fork", "fort", "frog", "fuel", "gale",
        "gate", "gear", "glow", "gold", "grid", "grit", "gulf", "gust", "halo", "hare",
        "harp", "hawk", "haze", "helm", "herb", "hill", "hive", "home", "hook", "horn",
        "icon", "iris", "iron", "isle", "jade", "jazz", "jolt", "jump", "keel", "kelp",
        "kite", "knot", "lake", "lamp", "lane", "lark", "lava", "leaf", "leap", "lens",
        "lily", "lime", "line", "link", "lion", "lock", "loft", "loom", "loop", "lush",
        "lynx", "mace", "mark", "mars", "mask", "mast", "maze", "mead", "mesa", "mesh",
        "mile", "mill", "mind", "mine", "mint", "mist", "mode", "moon", "moor", "moss",
        "moth", "navy", "neon", "nest", "node", "noon", "nova", "oath", "onyx", "opal",
        "orca", "palm", "park", "path", "peak", "pear", "pier", "pike", "pine", "pink",
        "plum", "plus", "pond", "port", "puff", "puma", "quay", "rain", "reed", "reef",
        "rift", "ring", "road", "rock", "root", "rope", "rose", "ruby", "rune", "rush",
        "sage", "sail", "salt", "sand", "seal", "seed", "silk", "silo", "snow", "soar",
        "solo", "song", "spar", "spin", "star", "stem", "step", "surf", "swan", "sync",
        "tail", "teal", "tern", "tide", "tile", "time", "tone", "tree", "trek", "twig",
        "vale", "vane", "vast", "veil", "vent", "vine", "void", "volt", "wade", "wake",
        "walk", "wall", "wand", "ward", "warm", "warp", "wave", "weir", "well", "west",
        "wick", "wild", "wind", "wing", "wink", "wire", "wise", "wish", "wisp", "wolf",
        "wood", "wool", "word", "work", "wren", "yard", "yarn", "year", "zeal", "zero",
        "zest", "zinc", "zone", "zoom",
    ),
    5: (
        "acorn", "agate", "alder", "amber", "anvil", "apple", "arbor", "arrow", "aspen", "atlas",
        "badge", "basil", "beach", "berry", "birch", "bison", "blade", "blaze", "blink", "bloom",
        "bluff", "board", "bough", "braid", "brand", "brass", "brave", "bread", "brick", "brine",
        "brink", "brisk", "broad", "brook", "brush", "cabin", "cable", "cacao", "cairn", "camel",
        "canal", "candy", "canoe", "cargo", "cedar", "chain", "chalk", "champ", "charm", "chart",
        "chase", "check", "chess", "chest", "chili", "chime", "chord", "cider", "civic", "clamp",
        "clasp", "clear", "cleft", "click", "cliff", "climb", "cloak", "clock", "cloud", "clove",
        "coach", "coast", "cobra", "cocoa", "comet", "conch", "coral", "couch", "court", "cover",
        "craft", "crane", "crate", "creek", "crest", "crisp", "cross", "crowd", "crown", "crumb",
        "crush", "crust", "cubic", "curry", "curve", "cycle", "daisy", "dance", "delta", "denim",
        "depot", "depth", "derby", "dingo", "disco", "diver", "dodge", "draft", "drake", "drama",
        "drape", "dream", "drift", "drill", "drive", "drone", "eagle", "earth", "easel", "ebony",
        "egret", "elder", "elite", "ember", "epoch", "equip", "ether", "evoke", "exact", "excel",
        "fable", "facet", "fairy", "faith", "fancy", "feast", "ferry", "fetch", "fiber", "field",
        "fiery", "final", "finch", "first", "fjord", "flair", "flake", "flame", "flank", "flare",
        "flash", "flask", "fleet", "flick", "flint", "float", "flock", "floor", "flora", "floss",
        "flour", "fluke", "flume", "flush", "flute", "focal", "focus", "foggy", "folio", "force",
        "forge", "forte", "forum", "found", "fount", "foyer", "frame", "frank", "fresh", "frill",
        "frisk", "frond", "front", "frost", "fruit", "fudge", "gamma", "gauge", "gavel", "gecko",
        "genie", "genre", "ghost", "giant", "glade", "glare", "glass", "glaze", "gleam", "glide",
        "glint", "globe", "glory", "gloss", "glove", "glyph", "gnome", "goose", "gorge", "gourd",
        "grace", "grade", "graft", "grain", "grand", "grant", "grape", "graph", "grasp", "grass",
        "grate", "graze", "great", "green", "greet", "grill", "grind", "groom", "group", "grout",
        "grove", "growl", "guard", "guava", "guide", "guild", "gulch", "gully", "guppy", "gusto",
        "habit", "haiku", "handy", "happy", "hardy", "hatch", "haven", "hazel", "heart", "heath",
        "hedge", "helix", "heron", "hilly", "hinge", "hippo", "hitch", "hoard", "hobby", "hoist",
        "holly", "honey", "honor", "horse", "hotel", "hound", "house", "hover", "humid", "humor",
        "husky", "hutch", "hydro", "hyper", "icing", "ideal", "idiom", "igloo", "image", "index",
        "ingot", "inlay", "inlet", "inner", "input", "intro", "ionic", "islet", "ivory", "jaunt",
        "jazzy", "jelly", "jetty", "jewel", "jiffy", "joint", "joist", "jolly", "joust", "judge",
        "juice", "juicy", "jumbo", "kappa", "karma", "kayak", "kebab", "khaki", "kiosk", "kitty",
        "knack", "knead", "knoll", "koala", "krill", "label", "ladle", "lager", "lance", "lapel",
        "large", "lasso", "latch", "lathe", "latte", "laugh", "layer", "leafy", "learn", "lease",
        "leash", "ledge", "lemon", "lemur", "level", "lever", "light", "lilac", "limit", "linen",
        "liner", "llama", "lobby", "local", "locus", "lodge", "lofty", "logic", "login", "lorry",
        "loyal", "lucid", "lucky", "lumen", "lunar", "lunch", "lyric", "macaw", "macro", "magic",
        "magma", "maize", "major", "maker", "mambo", "mango", "manor", "maple", "march", "marsh",
        "mason", "match", "mauve", "maxim", "mayor", "medal", "media", "melon", "mercy", "merge",
        "merit", "merry", "metal", "meter", "metro", "micro", "midge", "midst", "might", "milky",
        "mimic", "miner", "minty", "mirth", "mocha", "modal", "model", "modem", "mogul", "moist",
        "molar", "money", "month", "moose", "moral", "morph", "mossy", "motel", "motif", "motor",
        "motto", "mound", "mount", "mouse", "mover", "movie", "mower", "mulch", "mural", "music",
        "nadir", "naval", "nerve", "niche", "night", "ninja", "noble", "noise", "nomad", "north",
        "notch", "novel", "nudge", "nylon", "oaken", "ocean", "octal", "octet", "offer", "olive",
        "ombre", "omega", "onion", "onset", "opera", "optic", "orbit", "order", "organ", "otter",
        "ounce", "outer", "owner", "oxide", "ozone", "paint", "panel", "pansy", "paper", "parka",
        "parse", "party", "pasta", "paste", "patch", "patio", "pause", "peace", "peach", "pearl",
        "pecan", "pedal", "penny", "perch", "perky", "pesto", "petal", "phase", "phone", "photo",
        "piano", "piece", "pilot", "pinch", "piney", "pinto", "piper", "pitch", "pivot", "pixel",
        "pixie", "pizza", "place", "plaid", "plain", "plane", "plank", "plant", "plate", "plaza",
        "pleat", "pluck", "plumb", "plume", "plump", "plush", "point", "poise", "polar", "polka",
        "poppy", "porch", "pouch", "pound", "power", "prawn", "press", "price", "pride", "prime",
        "print", "prior", "prism", "prize", "probe", "prong", "proof", "prose", "proud", "prove",
        "prowl", "proxy", "prune", "pulse", "punch", "pupil", "puppy", "puree", "purse", "quail",
        "quake", "quark", "quart", "queen", "query", "quest", "queue", "quick", "quiet", "quill",
        "quilt", "quirk", "quota", "quote", "racer", "radar", "radio", "rainy", "raise", "rally",
        "ramen", "ranch", "range", "rapid", "ratio", "raven", "rayon", "razor", "reach", "react",
        "ready", "realm", "rebar", "rebel", "recap", "recur", "reedy", "refer", "refit", "regal",
        "reign", "relax", "relay", "relic", "renew", "repay", "reply", "rerun", "reset", "resin",
        "retro", "retry", "reuse", "revel", "rhino", "rhyme", "rider", "ridge", "right", "rigid",
        "rinse", "ripen", "riser", "rival", "river", "rivet", "roast", "robin", "robot", "rocky",
        "rodeo", "rogue", "roomy", "roost", "rotor", "rouge", "rough", "round", "route", "rover",
        "rower", "royal", "rugby", "ruler", "rumba", "rural", "rusty", "saint", "salad", "salon",
        "salsa", "salty", "salve", "sandy", "satin", "sauce", "sauna", "savor", "savvy", "scale",
        "scalp", "scamp", "scarf", "scene", "scent", "scone", "scoop", "scope", "score", "scout",
        "scrap", "scree", "scrub", "scrum", "scuba", "sedan", "segue", "seize", "sense", "sepia",
        "serif", "serve", "setup", "seven", "shack", "shade", "shady", "shaft", "shake", "shale",
        "shape", "shard", "share", "shark", "sharp", "shawl", "shear", "sheen", "sheep", "sheer",
        "sheet", "shelf", "shell", "shift", "shine", "shiny", "shire", "shirt", "shoal", "shock",
        "shore", "short", "shout", "shrub", "shrug", "siege", "sieve", "sight", "sigma", "silky",
        "siren", "sixth", "sixty", "skate", "skier", "skiff", "skill", "skirt", "slack", "slant",
        "slash", "slate", "sleek", "sleep", "sleet", "slice", "slick", "slide", "sling", "sloop",
        "slope", "small", "smart", "smash", "smile", "smith", "smoke", "smoky", "snack", "snail",
        "snake", "snare", "sneak", "sniff", "snipe", "snowy", "soapy", "sober", "solar", "solid",
        "solve", "sonar", "sonic", "sound", "south", "space", "spade", "spare", "spark", "spawn",
        "speak", "spear", "speck", "speed", "spell", "spend", "spice", "spicy", "spike", "spill",
        "spine", "spire", "split", "spoke", "spool", "spoon", "spore", "sport", "spout", "spray",
        "spree", "sprig", "squad", "stack", "staff", "stage", "stair", "stake", "stalk", "stall",
        "stamp", "stand", "stare", "stark", "start", "stash", "state", "stave", "stead", "steak",
        "steam", "steed", "steel", "steep", "steer", "stein", "stern", "stick", "stiff", "still",
        "stilt", "sting", "stock", "stoic", "stoke", "stomp", "stone", "stony", "stool", "stoop",
        "store", "stork", "storm", "story", "stout", "stove", "strap", "straw", "stray", "strip",
        "strut", "study", "stuff", "stump", "stunt", "style", "suave", "sugar", "suite", "sumac",
        "sunny", "super", "surge", "sushi", "swamp", "swarm", "swath", "sweep", "sweet", "swell",
        "swift", "swing", "swirl", "swish", "swoop", "sword", "syrup", "tabby", "table", "tacit",
        "taffy", "tally", "talon", "tango", "tangy", "taper", "tapir", "tarot", "taste", "tasty",
        "tawny", "teach", "teddy", "tempo", "tenet", "tenor", "tense", "tenth", "tepee", "terra",
        "terse", "thank", "theme", "theta", "thick", "thing", "think", "third", "thorn", "three",
        "throb", "throw", "thrum", "thumb", "thump", "thyme", "tiara", "tidal", "tiger", "tight",
        "tilde", "timer", "titan", "title", "toast", "today", "token", "tonal", "tonic", "tooth",
        "topaz", "topic", "torch", "torso", "torus", "total", "totem", "touch", "tough", "towel",
        "tower", "trace", "track", "tract", "trade", "trail", "train", "trait", "trawl", "tread",
        "treat", "trend", "triad", "trial", "tribe", "trice", "trick", "troop", "trope", "trout",
        "trove", "truce", "truck", "truly", "trump", "trunk", "truss", "trust", "truth", "tulip",
        "tulle", "tunic", "turbo", "tutor", "twang", "tweak", "tweed", "tweet", "twice", "twine",
        "twirl", "twist", "ultra", "umbra", "uncle", "under", "unify", "union", "unite", "unity",
        "upper", "urban", "usage", "usher", "usual", "utile", "utter", "vague", "valet", "valid",
        "valor", "value", "valve", "vapor", "vault", "vegan", "venue", "verge", "verse", "verve",
        "vicar", "video", "vigil", "vigor", "villa", "vinyl", "viola", "viper", "viral", "visit",
        "visor", "vista", "vital", "vivid", "vixen", "vocal", "vogue", "voice", "voila", "voter",
        "vouch", "vowel", "wafer", "wager", "wagon", "waist", "waive", "waltz", "watch", "water",
        "waver", "weave", "wedge", "weigh", "whale", "wharf", "wheat", "wheel", "whiff", "while",
        "whirl", "whisk", "white", "whole", "whoop", "widen", "wider", "width", "wield", "wince",
        "winch", "windy", "wiser", "wispy", "witty", "woody", "world", "worth", "woven", "wreak",
        "wrest", "wring", "wrist", "write", "yacht", "yearn", "yeast", "yield", "young", "youth",
        "zebra", "zesty", "zonal",
    ),
    6: (
        "almond", "alpine", "anchor", "aurora", "autumn", "bamboo", "banter", "barley", "barrel", "beacon",
        "beaver", "bistro", "blazer", "breeze", "bridge", "bright", "bronze", "canopy", "canyon", "carbon",
        "castle", "cavern", "cipher", "citron", "clover", "cobalt", "coffee", "copper", "cosmos", "cotton",
        "cougar", "cradle", "crater", "crayon", "cypher", "dagger", "desert", "dipole", "dragon", "driver",
        "dynamo", "empire", "enigma", "falcon", "fennel", "ferret", "fiddle", "filter", "flower", "forest",
        "fossil", "fusion", "galaxy", "garden", "garnet", "geyser", "ginger", "glider", "gopher", "gravel",
        "harbor", "helmet", "herbal", "hunter", "icicle", "indigo", "island", "jackal", "jaguar", "jasper",
        "jigsaw", "jockey", "jungle", "kernel", "kettle", "kindle", "knight", "lagoon", "lancer", "laurel",
        "ledger", "legend", "linden", "lizard", "magnet", "magpie", "mallow", "marble", "margin", "market",
        "marmot", "matrix", "meadow", "medley", "mentor", "meteor", "millet", "mirror", "mitten", "monkey",
        "mosaic", "motion", "muffin", "mullet", "myrtle", "nebula", "nectar", "needle", "nickel", "nimble",
        "noodle", "nordic", "nutmeg", "ocelot", "octave", "orange", "orchid", "origin", "osprey", "outlet",
        "oxygen", "paddle", "palace", "palate", "pantry", "parade", "parcel", "parrot", "pastry", "pebble",
        "pellet", "pencil", "pepper", "petrel", "pewter", "photon", "pickle", "pigeon", "pillar", "pillow",
        "pirate", "planet", "plasma", "plover", "pocket", "pollen", "poncho", "poplar", "portal", "poster",
        "potion", "powder", "praise", "proton", "puffin", "pulley", "pumice", "puppet", "purple", "puzzle",
        "python", "quasar", "quiver", "rabbit", "radish", "rafter", "raisin", "ramble", "ranger", "raptor",
        "ribbon", "riddle", "ripple", "rocket", "roller", "rubble", "runner", "russet", "saddle", "safari",
        "salmon", "sample", "sandal", "saturn", "saucer", "scarab", "sconce", "scroll", "season", "sector",
        "senate", "sensor", "sequel", "serval", "shadow", "shield", "shovel", "shrimp", "signal", "silver",
        "simple", "singer", "skater", "sketch", "slider", "slogan", "socket", "sodium", "solace", "solder",
        "sonnet", "sorrel", "source", "sphere", "spider", "spiral", "spirit", "sponge", "sprint", "sprout",
        "spruce", "square", "squire", "stable", "staple", "starch", "statue", "stitch", "stoker", "strait",
        "strand", "stream", "street", "stride", "strike", "string", "stripe", "strive", "stroll", "studio",
        "suburb", "summit", "sundae", "sunset", "supper", "supply", "survey", "switch", "swivel", "symbol",
        "system", "tablet", "tackle", "tailor", "talent", "tallow", "tandem", "tangle", "target", "tartan",
        "tassel", "tavern", "teapot", "temple", "tender", "tennis", "tensor", "tether", "thatch", "theory",
        "thimble", "thistle", "thrive", "throne", "thrush", "ticket", "timber", "tinder", "tinsel", "toggle",
        "tomato", "topper", "torque", "toucan", "trowel", "tumble", "tundra", "tunnel", "turban", "turkey",
        "turnip", "turret", "turtle", "tuxedo", "tycoon", "ultima", "umpire", "unison", "upbeat", "uphill",
        "upland", "uptown", "utopia", "valley", "valour", "vanish", "vector", "velvet", "vendor", "vessel",
        "violet", "violin", "vortex", "voyage", "waffle", "walker", "wallet", "walnut", "walrus", "wander",
        "warden", "warmth", "warren", "washer", "weasel", "weaver", "whaler", "whimsy", "wicket", "widget",
        "willow", "window", "winter", "wizard", "wombat", "wonder", "worker", "wreath", "wrench", "writer",
        "yellow", "yogurt", "zephyr", "zipper", "zodiac",
    ),
    7: (
        "apricot", "archway", "avocado", "azimuth", "balance", "balloon", "bastion", "bayonet", "bedrock", "beehive",
        "bermuda", "bicycle", "blossom", "boulder", "bramble", "breaker", "bristle", "buffalo", "builder", "caboose",
        "calcite", "caliber", "calypso", "canteen", "caption", "caravan", "caribou", "cascade", "catfish", "cavalry",
        "cayenne", "chariot", "cheetah", "chimney", "circuit", "citadel", "climate", "clipper", "cluster", "coastal",
        "cobbler", "cockpit", "college", "combine", "comfort", "command", "compass", "concert", "conduit", "conifer",
        "console", "contour", "coracle", "cordial", "corolla", "corsair", "cottage", "counter", "country", "courage",
        "courier", "cowbell", "cracker", "crawler", "cricket", "crimson", "crochet", "crouton", "cruiser", "crystal",
        "culvert", "curious", "current", "curtain", "cushion", "cutlass", "cyclone", "cypress", "dappled", "daytime",
        "decibel", "default", "delight", "desktop", "diamond", "digital", "diorama", "diploma", "display", "dolphin",
        "doorman", "drifter", "droplet", "drummer", "dugout", "dynamic", "earring", "eclipse", "edition", "element",
        "emerald", "emperor", "enchant", "endorse", "enqueue", "episode", "equinox", "essence", "estuary", "evening",
        "example", "excerpt", "explore", "express", "factory", "fantasy", "faraway", "farming", "fashion", "feather",
        "feature", "ferrule", "festive", "fiction", "fiddler", "fighter", "figment", "filbert", "firefly", "firefox",
        "fishery", "fissure", "fixture", "flannel", "flapper", "flasher", "flicker", "flipper", "flotsam", "flutter",
        "flyleaf", "flyover", "forager", "forever", "formula", "fortify", "fortune", "forward", "foundry", "foxtrot",
        "fractal", "fragile", "framing", "freckle", "freedom", "freeway", "freight", "freshen", "freshet", "frigate",
        "frisbee", "fritter", "frosty", "fuchsia", "fulcrum", "fulfill", "furlong", "furnace", "furnish", "further",
        "gallery", "gallium", "garland", "garment", "garnish", "gaskets", "gateway", "gazelle", "gazette", "gearbox",
        "gelatin", "general", "generic", "genesis", "genetic", "genomic", "gentle", "genuine", "geodesy", "geology",
        "gesture", "getaway", "gherkin", "gibbous", "gigabit", "gimmick", "gingham", "ginseng", "giraffe", "girasol",
        "glacier", "gladden", "glamour", "glimpse", "glisten", "glitter", "glorify", "glowing", "glucose", "gondola",
        "goshawk", "gourmet", "grackle", "gradual", "grammar", "granary", "granite", "granola", "granule", "graphic",
        "grapple", "gratify", "grating", "gravity", "grayish", "grazing", "greatly", "gremlin", "griddle", "griffin",
        "grinder", "gripper", "grizzly", "grommet", "groover", "grouper", "growing", "growler", "gryphon", "guarana",
        "guarded", "gudgeon", "guiding", "gumdrop", "gumshoe", "gumtree", "gunboat", "gunwale", "gymnast", "gypsum",
        "habitat", "haddock", "hairpin", "halberd", "halcyon", "halfway", "halibut", "hallway", "halogen", "halyard",
        "hammock", "hamper", "hamster", "handbag", "handcar", "handful", "handler", "handoff", "handout", "handset",
        "happily", "harbour", "hardhat", "hardtop", "haricot", "harmony", "harness", "harpist", "harpoon", "harrier",
        "harvest", "hashtag", "hassock", "hatchet", "hatrack", "haulage", "hawking", "hayloft", "hayride", "haywire",
        "heading", "headset", "headway", "healing", "healthy", "hearing", "hearten", "heather", "heating", "hectare",
        "helical", "helipad", "helpful", "hemlock", "heptad", "herald", "herbage", "herding", "hermit", "heroism",
        "herring", "hexagon", "hexapod", "hibachi", "hickory", "hideout", "highest", "highway", "hillock", "hilltop",
        "history", "holiday", "hollow", "holster", "homeland", "homspun", "honesty", "horizon", "hosiery", "hostel",
        "hotcake", "hotline", "hotspot", "housing", "hoverer", "hubcap", "humidor", "humming", "hummock", "hundred",
        "hustler", "hyacinth", "hyaline", "hydrant", "hydrate", "hydroid", "iceberg", "iceboat", "icepack", "icepick",
        "igneous", "ignite", "iguana", "imagine", "immense", "immerse", "impulse", "inboard", "inbound", "incline",
        "include", "indexer", "indoors", "infield", "inflow", "insight", "inspire", "install", "instant", "integer",
        "intense", "interim", "involve", "isotope", "itemize", "ivories",
    ),
}

# Normalize buckets strictly by exact character length so every pick is deterministic in length.
_PASS_BUCKETS = {
    k: tuple(sorted({w for ws in _PASS_WORDS.values() for w in ws if len(w) == k and w.isalpha() and w.isascii()}))
    for k in (3, 4, 5, 6, 7)
}
_PASS_SYMBOLS = "@#$!%&*"


def _pick_compound_words(target_len: int) -> str:
    n = max(6, int(target_len))
    if n <= 10:
        pairs = [(a, n - a) for a in (3, 4, 5, 6, 7) if (n - a) in _PASS_BUCKETS]
        la, lb = secrets.choice(pairs)
        w1 = secrets.choice(_PASS_BUCKETS[la])
        w2 = secrets.choice(_PASS_BUCKETS[lb])
        if w2 == w1 and len(_PASS_BUCKETS[lb]) > 1:
            w2 = secrets.choice([w for w in _PASS_BUCKETS[lb] if w != w1])
        return w1 + w2
    if n <= 14:
        combos = [(a, n - a) for a in (5, 6, 7) if (n - a) in _PASS_BUCKETS]
        combos += [
            (a, b, n - a - b)
            for a in (3, 4, 5)
            for b in (3, 4, 5)
            if (n - a - b) in _PASS_BUCKETS
        ]
        lens = secrets.choice(combos)
    else:
        parts = []
        rem = n
        while rem > 7:
            choices = [k for k in (4, 5, 6, 7) if rem - k >= 3]
            if not choices:
                choices = [3]
            k = secrets.choice(choices)
            parts.append(k)
            rem -= k
        if rem in _PASS_BUCKETS:
            parts.append(rem)
        else:
            parts[-1] = min(7, parts[-1] + rem)
        lens = tuple(parts)
    words = []
    for lk in lens:
        pool = _PASS_BUCKETS[lk]
        w = secrets.choice(pool)
        if w in words and len(pool) > 1:
            w = secrets.choice([x for x in pool if x not in words])
        words.append(w)
    return "".join(words)


def gen_proton_pass(length: int = 12) -> str:
    target = max(9, int(length))
    body = _pick_compound_words(target - 3)
    digits = "%02d" % (secrets.randbelow(90) + 10)
    sym = secrets.choice(_PASS_SYMBOLS)
    return body + digits + sym


def get_default_autostart_cmd() -> str:
    if getattr(sys, "frozen", False):
        return '"%s" --autostart' % os.path.abspath(sys.executable)
    pyw = sys.executable
    if pyw.lower().endswith("python.exe"):
        cand = pyw[:-10] + "pythonw.exe"
        if os.path.exists(cand):
            pyw = cand
    script = os.path.join(APP_DIR, "nochi.pyw")
    return '"%s" "%s" --autostart' % (pyw, script)


def _get_startup_folder() -> str:
    appdata = os.environ.get("APPDATA")
    if appdata:
        p = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
        if os.path.isdir(p):
            return p
    return ""


def _vbs_quote(s: str) -> str:
    s = str(s)
    if "\r" in s or "\n" in s or "\x00" in s:
        raise ValueError("invalid_vbs_string")
    return '"' + s.replace('"', '""') + '"'


def set_autostart(enable: bool, custom_cmd: str = None) -> bool:
    ok = True
    # 1. Windows Run Registry key
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                cmd = custom_cmd or get_default_autostart_cmd()
                winreg.SetValueEx(key, RUN_KEY_NAME, 0, winreg.REG_SZ, cmd)
                log_line("Autostart registry enabled: %s" % cmd)
            else:
                try:
                    winreg.DeleteValue(key, RUN_KEY_NAME)
                    log_line("Autostart registry disabled")
                except FileNotFoundError:
                    pass
    except Exception as e:
        log_line("AUTOSTART_REG_ERR: %s" % e)
        ok = False

    # 2. Windows StartupApproved\\Run (Task Manager approval)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                bin_val = b"\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
                winreg.SetValueEx(key, RUN_KEY_NAME, 0, winreg.REG_BINARY, bin_val)
            else:
                try:
                    winreg.DeleteValue(key, RUN_KEY_NAME)
                except FileNotFoundError:
                    pass
    except Exception:
        pass

    # 3. Windows Startup folder shortcut (shell:startup)
    try:
        s_dir = _get_startup_folder()
        if s_dir:
            lnk = os.path.join(s_dir, STARTUP_LNK_NAME)
            if enable:
                ico = os.path.join(APP_DIR, "nochi.ico")
                if getattr(sys, "frozen", False):
                    target_path = os.path.abspath(sys.executable)
                    vbs_args = _vbs_quote("--autostart")
                else:
                    pyw = sys.executable
                    if pyw.lower().endswith("python.exe"):
                        cand = pyw[:-10] + "pythonw.exe"
                        if os.path.exists(cand):
                            pyw = cand
                    target_path = pyw
                    script = os.path.join(APP_DIR, "nochi.pyw")
                    vbs_args = _vbs_quote('"%s" --autostart' % script)
                vbs = (
                    'Set w = CreateObject("WScript.Shell")\n'
                    'Set s = w.CreateShortcut(%s)\n'
                    's.TargetPath = %s\n'
                    's.Arguments = %s\n'
                    's.WorkingDirectory = %s\n'
                    's.IconLocation = %s\n'
                    's.Description = "Nochi (Dynamic Island)"\n'
                    's.Save\n'
                ) % (
                    _vbs_quote(lnk),
                    _vbs_quote(target_path),
                    vbs_args,
                    _vbs_quote(APP_DIR),
                    _vbs_quote("%s,0" % ico),
                )
                vbs_path = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        prefix="nochi_sc_",
                        suffix=".vbs",
                        encoding="utf-16",
                        delete=False,
                    ) as vf:
                        vbs_path = vf.name
                        vf.write(vbs)
                    subprocess.run(
                        ["cscript.exe", "//nologo", vbs_path],
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                        timeout=10,
                        check=False,
                    )
                finally:
                    if vbs_path:
                        try:
                            os.remove(vbs_path)
                        except OSError:
                            pass
                log_line("Autostart shortcut created: %s" % lnk)
            else:
                if os.path.exists(lnk):
                    try:
                        os.remove(lnk)
                        log_line("Autostart shortcut removed")
                    except Exception:
                        pass
    except Exception as e:
        log_line("AUTOSTART_LNK_ERR: %s" % e)

    return ok


def is_autostart_enabled() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_QUERY_VALUE) as key:
            val, _ = winreg.QueryValueEx(key, RUN_KEY_NAME)
            if val:
                return True
    except Exception:
        pass
    try:
        s_dir = _get_startup_folder()
        if s_dir and os.path.exists(os.path.join(s_dir, STARTUP_LNK_NAME)):
            return True
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# SystemMonitor
# ---------------------------------------------------------------------------
class SystemMonitor:
    def __init__(self):
        self.prev_idle = 0
        self.prev_kernel = 0
        self.prev_user = 0
        self.prev_net_map = self._raw_net_map()
        self.prev_net_ts = time.monotonic()
        self.get_cpu()

    @staticmethod
    def _ft_to_int(ft):
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

    def get_cpu(self) -> float:
        idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
        if not _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return 0.0
        i = self._ft_to_int(idle)
        k = self._ft_to_int(kernel)
        u = self._ft_to_int(user)
        di = i - self.prev_idle
        dk = k - self.prev_kernel
        du = u - self.prev_user
        self.prev_idle, self.prev_kernel, self.prev_user = i, k, u
        tot = dk + du
        if tot <= 0:
            return 0.0
        return max(0.0, min(100.0, (tot - di) * 100.0 / tot))

    @staticmethod
    def get_ram():
        m = MEMEX()
        m.dwLength = ctypes.sizeof(m)
        if not _k32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return 0.0, 0.0, 0.0
        used = (m.ullTotalPhys - m.ullAvailPhys) / (1024 ** 3)
        tot = m.ullTotalPhys / (1024 ** 3)
        return float(m.dwMemoryLoad), used, tot

    @staticmethod
    def get_disk(drive="C:\\"):
        free_b = ctypes.c_ulonglong(0)
        tot_b = ctypes.c_ulonglong(0)
        if not _k32.GetDiskFreeSpaceExW(drive, ctypes.byref(free_b), ctypes.byref(tot_b), None):
            return 0.0, 0.0, 0.0
        if not tot_b.value:
            return 0.0, 0.0, 0.0
        used = (tot_b.value - free_b.value) / (1024 ** 3)
        tot = tot_b.value / (1024 ** 3)
        pct = (tot_b.value - free_b.value) * 100.0 / tot_b.value
        return pct, used, tot

    @staticmethod
    def _raw_net_map():
        out = {}
        try:
            size = wintypes.ULONG(0)
            _iphlpapi.GetIfTable(None, ctypes.byref(size), False)
            if size.value < 4:
                return out
            buf = (ctypes.c_byte * size.value)()
            if _iphlpapi.GetIfTable(ctypes.byref(buf), ctypes.byref(size), False) != 0:
                return out
            if len(buf) < 4:
                return out
            max_rows = (len(buf) - 4) // ctypes.sizeof(MIB_IFROW)
            num = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD)).contents.value
            num = min(num, max_rows)
            if num <= 0:
                return out
            rows = ctypes.cast(ctypes.addressof(buf) + 4, ctypes.POINTER(MIB_IFROW * num)).contents
            for r in rows:
                if r.dwType in (6, 71):
                    out[int(r.dwIndex)] = (int(r.dwInOctets), int(r.dwOutOctets))
        except Exception:
            pass
        return out

    def get_net_speed(self):
        now = time.monotonic()
        cur = self._raw_net_map()
        dt = max(0.2, now - self.prev_net_ts)
        d_in = 0
        d_out = 0
        for idx, (ci, co) in cur.items():
            prev = self.prev_net_map.get(idx)
            if prev is None:
                continue
            pi, po = prev
            di = (ci - pi) if ci >= pi else ((0x100000000 - pi) + ci)
            do = (co - po) if co >= po else ((0x100000000 - po) + co)
            if di < 500_000_000:
                d_in += di
            if do < 500_000_000:
                d_out += do
        self.prev_net_map = cur
        self.prev_net_ts = now
        return d_in / dt, d_out / dt


# ---------------------------------------------------------------------------
# AgentFSMonitor
# ---------------------------------------------------------------------------
_k32_lock = ctypes.WinDLL("kernel32", use_last_error=True)
_k32_lock.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_k32_lock.CreateFileW.restype = wintypes.HANDLE
_k32_lock.CloseHandle.argtypes = [wintypes.HANDLE]
_k32_lock.CloseHandle.restype = wintypes.BOOL
_INVALID_HANDLE_VAL = ctypes.c_void_p(-1).value

_u32.GetForegroundWindow.argtypes = []
_u32.GetForegroundWindow.restype = wintypes.HWND
_u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_u32.GetWindowThreadProcessId.restype = wintypes.DWORD
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
_k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL


def _get_foreground_proc_name() -> str:
    """Return lowercase executable basename of the foreground window, or ''."""
    try:
        hwnd = _u32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD(0)
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        hproc = _k32.OpenProcess(0x1000, False, pid.value)
        if not hproc:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(520)
            sz = wintypes.DWORD(520)
            if _k32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(sz)):
                return os.path.basename(buf.value).lower()
        finally:
            _k32.CloseHandle(hproc)
    except Exception:
        pass
    return ""


def _fg_matches_agy_kind(fg_proc: str, kind: str) -> bool:
    """Return True when fg_proc matches the target app for kind (fail-open False)."""
    if not fg_proc:
        return False
    base = fg_proc[:-4] if fg_proc.endswith(".exe") else fg_proc
    k = str(kind or "").upper()
    cli_procs = (
        "windowsterminal", "pwsh", "powershell", "cmd", "wt",
        "conhost", "alacritty", "wezterm-gui", "mintty",
    )
    if k.startswith("CLI"):
        return base in cli_procs
    if k in ("APP 2.0", "IDE"):
        return "antigravity" in base
    if k == "SWARM":
        return ("antigravity" in base) or (base in cli_procs)
    return False


def _is_win_file_locked(path: str) -> bool:
    """Non-destructive check whether another process holds an open handle to path."""
    try:
        h = _k32_lock.CreateFileW(path, 0x80000000, 0, None, 3, 0x80, None)
        if h == _INVALID_HANDLE_VAL:
            return ctypes.get_last_error() == 32
        _k32_lock.CloseHandle(h)
        return False
    except Exception:
        return False


def _short_t3_instance(prov_id: str) -> str:
    s = str(prov_id or "").strip()
    if not s:
        return "T3"
    if s == "antigravity":
        return "agy1"
    if s.startswith("antigravity_"):
        sfx = s[12:]
        if sfx.isdigit():
            return "agy%s" % sfx
    return s


def _discover_agy_roots() -> list:
    """Return list of (kind_label, root_dir) for AGY 2.0, AGY CLI (all slots), and AGY IDE."""
    roots = []
    seen_dirs = set()

    def _add(kind_lbl, dpath):
        if not dpath or not os.path.isdir(dpath):
            return
        norm = os.path.normcase(os.path.abspath(dpath))
        if norm in seen_dirs:
            return
        seen_dirs.add(norm)
        roots.append((kind_lbl, dpath))

    # AGY 2.0 (primary ~/.gemini/antigravity)
    _add("APP 2.0", ANTIGRAVITY_DIR)
    # AGY CLI primary + multi-slot profiles (antigravity-cli, antigravity-cli-acc2..N)
    if os.path.isdir(GEMINI_DIR):
        _add("CLI", os.path.join(GEMINI_DIR, "antigravity-cli"))
        extra_cli = []
        try:
            for ent in os.scandir(GEMINI_DIR):
                if not ent.is_dir():
                    continue
                nm = ent.name.lower()
                if nm.startswith("antigravity-cli-acc"):
                    sfx = nm[19:]
                    if sfx.isdigit():
                        extra_cli.append((int(sfx), "CLI%s" % sfx, ent.path))
        except OSError:
            pass
        for _, klbl, ep in sorted(extra_cli):
            _add(klbl, ep)
        _add("IDE", os.path.join(GEMINI_DIR, "antigravity-ide"))
    return roots


def has_any_agent_sources() -> bool:
    """Return True if T3 Code, AGY roots, Codex state DB, or Claude projects exist."""
    if os.path.isfile(T3_STATE_DB):
        return True
    if _discover_agy_roots():
        return True
    codex_home = os.environ.get("CODEX_HOME", "").strip()
    codex_db = (
        os.path.join(os.path.expanduser(codex_home), "state_5.sqlite")
        if codex_home
        else os.path.expanduser(r"~/.codex/state_5.sqlite")
    )
    if os.path.isfile(codex_db) or os.path.isfile(os.path.expanduser(r"~/.codex/state_5.sqlite")):
        return True
    claude_dir = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    claude_proj = (
        os.path.join(os.path.expanduser(claude_dir), "projects")
        if claude_dir
        else os.path.expanduser(r"~/.claude/projects")
    )
    if os.path.isdir(claude_proj) or os.path.isdir(os.path.expanduser(r"~/.claude/projects")):
        return True
    return False


class AgentFSMonitor:
    """Pure-Filesystem Read-Only Observer for T3 Code, AGY 2.0, AGY CLI & Swarms."""

    TITLE_RE = re.compile(r'title:"((?:\\.|[^"\\])*)"')

    @staticmethod
    def has_any_agent_sources() -> bool:
        return has_any_agent_sources()

    def __init__(self):
        self._title_cache = {}
        self._tr_cache = {}
        self._board_cache = {}
        self._summary_db_cache = {}
        self._known_parents = set()
        self._root_parents = {}
        self._last_discovery = 0.0
        self._last_t3_active_instances = []
        self._last_t3_completed_watermarks = {}
        self._prev_agy_run = {}
        self._agy_done_unseen = {}
        self._agy_done_seq = 0
        self._agy_done_lock = threading.Lock()

    def ack_agy_done(self) -> int:
        """Acknowledge and clear all pending APP 2.0 / CLI unseen-done notifications."""
        with self._agy_done_lock:
            self._agy_done_unseen.clear()
            self._agy_done_seq += 1
            return self._agy_done_seq

    def get_agy_done_seq(self) -> int:
        with self._agy_done_lock:
            return self._agy_done_seq

    @staticmethod
    def _recount_groups(groups: list) -> tuple:
        run_cnt = 0
        done_cnt = 0
        wait_cnt = 0
        idle_cnt = 0
        sub_total = 0
        for g in groups:
            if g.get("children"):
                for ch in g["children"]:
                    sub_total += 1
                    if ch["state"] == "RUN":
                        run_cnt += 1
                    elif ch["state"] == "WAIT":
                        if g["state"] != "DONE":
                            wait_cnt += 1
                    else:
                        idle_cnt += 1
                if g["state"] == "DONE":
                    done_cnt += 1
                elif g["state"] == "RUN" and not any(ch["state"] == "RUN" for ch in g["children"]):
                    run_cnt += 1
            else:
                if g["state"] == "RUN":
                    run_cnt += 1
                elif g["state"] == "DONE":
                    done_cnt += 1
                elif g["state"] == "WAIT":
                    wait_cnt += 1
                else:
                    idle_cnt += 1
        return run_cnt, done_cnt, wait_cnt, idle_cnt, sub_total

    def strip_acked_agy_done(self, snap: dict, force: bool = False) -> bool:
        """Strip stale APP 2.0 / CLI DONE entries from a snapshot after ack_agy_done()."""
        if not isinstance(snap, dict):
            return False
        cur_seq = self.get_agy_done_seq()
        snap_seq = int(snap.get("_agy_done_seq") or 0)
        if not force and snap_seq >= cur_seq:
            return False
        groups = snap.get("groups")
        if not isinstance(groups, list):
            snap["_agy_done_seq"] = cur_seq
            return False
        changed = False
        new_groups = []
        for g in groups:
            if isinstance(g, dict) and g.get("has_done"):
                changed = True
                if "_pre_done_state" in g:
                    g["state"] = g.pop("_pre_done_state")
                    g.pop("has_done", None)
                    new_groups.append(g)
                continue
            new_groups.append(g)
        if changed:
            snap["groups"] = new_groups
            r_c, d_c, w_c, i_c, s_t = self._recount_groups(new_groups)
            snap["run"] = r_c
            snap["done"] = int(d_c)
            snap["wait"] = w_c
            snap["idle"] = i_c
            snap["sub_total"] = s_t
        snap["_agy_done_seq"] = cur_seq
        return changed

    def _decode_pbtxt_str(self, raw):
        out = bytearray()
        i, n = 0, len(raw)
        while i < n:
            ch = raw[i]
            if ch == "\\" and i + 1 < n:
                nxt = raw[i + 1]
                if "0" <= nxt <= "7":
                    j = i + 1
                    while j < min(n, i + 4) and "0" <= raw[j] <= "7":
                        j += 1
                    out.append(int(raw[i + 1:j], 8) & 0xFF)
                    i = j
                    continue
                if nxt == "x" and i + 3 < n:
                    try:
                        out.append(int(raw[i + 2:i + 4], 16) & 0xFF)
                        i += 4
                        continue
                    except ValueError:
                        pass
                esc = {"n": 10, "r": 13, "t": 9, "\\": 92, '"': 34, "'": 39}.get(nxt)
                if esc is not None:
                    out.append(esc)
                    i += 2
                    continue
            out.extend(ch.encode("utf-8"))
            i += 1
        return out.decode("utf-8", errors="replace")

    def _get_title(self, cid, ann_dir=None):
        base_ann = ann_dir or ANN_DIR
        p = os.path.join(base_ann, "%s.pbtxt" % cid)
        try:
            st = os.stat(p)
        except OSError:
            return ""
        ckey = (base_ann, cid)
        cached = self._title_cache.get(ckey)
        if cached and cached[0] == st.st_mtime_ns:
            return cached[1]
        title = ""
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read(1024)
            m = self.TITLE_RE.search(txt)
            if m:
                title = " ".join(self._decode_pbtxt_str(m.group(1)).split())
        except Exception:
            pass
        self._title_cache[ckey] = (st.st_mtime_ns, title)
        return title

    def _get_transcript_info(self, cid, brain_dir=None):
        base_brain = brain_dir or BRAIN_DIR
        p = os.path.join(base_brain, cid, ".system_generated", "logs", "transcript.jsonl")
        try:
            st = os.stat(p)
        except OSError:
            return 0, 0.0
        ckey = (base_brain, cid)
        cached = self._tr_cache.get(ckey)
        if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2], cached[3]
        steps = 0
        last_ts = st.st_mtime
        try:
            with open(p, "rb") as f:
                f.seek(max(0, st.st_size - 4096))
                chunk = f.read().decode("utf-8", errors="replace")
            for line in reversed(chunk.splitlines()):
                line = line.strip()
                if not line.startswith("{"):
                    continue
                obj = json.loads(line)
                si = obj.get("step_index")
                if isinstance(si, int):
                    steps = si + 1
                break
        except Exception:
            pass
        self._tr_cache[ckey] = (st.st_mtime_ns, st.st_size, steps, last_ts)
        return steps, last_ts

    def _read_root_summaries(self, root_dir: str) -> dict:
        """Read recent conversation_summaries.db rows (cached by db+wal stat)."""
        db_path = os.path.join(root_dir, "conversation_summaries.db")
        try:
            st = os.stat(db_path)
            sig = (st.st_mtime_ns, st.st_size)
        except OSError:
            return {}
        wal_path = db_path + "-wal"
        try:
            wst = os.stat(wal_path)
            sig = sig + (wst.st_mtime_ns, wst.st_size)
        except OSError:
            sig = sig + (0, 0)
        cached = self._summary_db_cache.get(db_path)
        if cached and cached[0] == sig:
            return cached[1]
        out = {}
        con = None
        try:
            uri = "file:%s?mode=ro" % urllib.request.pathname2url(os.path.abspath(db_path))
            con = sqlite3.connect(uri, uri=True, timeout=0.25)
            cur = con.cursor()
            cur.execute("""
                SELECT conversation_id, title, preview, step_count, status,
                       last_modified_time, parent_conversation_id, agent_name, killed
                FROM conversation_summaries
                ORDER BY last_modified_time DESC
                LIMIT 60
            """)
            for cid, title, preview, steps, status, lmt, pcid, aname, killed in cur.fetchall():
                cid_s = str(cid or "").strip()
                if not cid_s:
                    continue
                t_clean = " ".join(str(title or preview or "").split())
                out[cid_s] = {
                    "title": t_clean,
                    "steps": int(steps or 0),
                    "status": str(status or ""),
                    "lmt": str(lmt or ""),
                    "parent_cid": str(pcid or "").strip(),
                    "agent_name": str(aname or "").strip(),
                    "killed": bool(killed),
                }
        except Exception:
            pass
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
        self._summary_db_cache[db_path] = (sig, out)
        return out

    @staticmethod
    def _parse_iso_ts(s: str, fallback: float) -> float:
        if not s:
            return fallback
        raw = str(s).strip()
        if not raw or raw.startswith("0001-"):
            return fallback
        try:
            norm = raw.replace(" ", "T").replace("Z", "+00:00")
            # Trim 7-digit fractional seconds from Go timestamps to 6 digits for Python
            m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?([+-]\d{2}:\d{2})?$", norm)
            if m:
                base, frac, tz = m.group(1), m.group(2) or "", m.group(3) or "+00:00"
                if frac and len(frac) > 7:
                    frac = frac[:7]
                norm = base + frac + tz
            return datetime.fromisoformat(norm).timestamp()
        except Exception:
            return fallback

    def _parse_any_ts(self, val, fallback: float = 0.0) -> float:
        if val is None or val == "":
            return fallback
        if isinstance(val, (int, float)):
            v = float(val)
            if v <= 0.0:
                return fallback
            return v / 1000.0 if v > 1e12 else v
        s = str(val).strip()
        if not s:
            return fallback
        try:
            v = float(s)
            if v <= 0.0:
                return fallback
            return v / 1000.0 if v > 1e12 else v
        except ValueError:
            return self._parse_iso_ts(s, fallback)

    def _get_board_tail(self, board_path):
        try:
            st = os.stat(board_path)
        except OSError:
            return None
        cached = self._board_cache.get(board_path)
        if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2:]
        seq, agent, snippet, is_done = 0, "", "", False
        try:
            with open(board_path, "rb") as f:
                f.seek(max(0, st.st_size - 8192))
                chunk = f.read().decode("utf-8", errors="replace")
            for line in reversed(chunk.splitlines()):
                line = line.strip()
                if not line.startswith("{"):
                    continue
                obj = json.loads(line)
                seq = int(obj.get("seq") or 0)
                agent = str(obj.get("agent") or "")
                txt = " ".join(str(obj.get("text") or "").split())
                is_done = txt.lower().startswith("[done]")
                snippet = txt[:96]
                break
        except Exception:
            pass
        val = (seq, agent, snippet, is_done, st.st_mtime)
        self._board_cache[board_path] = (st.st_mtime_ns, st.st_size) + val
        return val

    def _discover_brain_parents(self, now, roots=None):
        if (now - self._last_discovery) < 30.0 and self._root_parents:
            return
        self._last_discovery = now
        if roots is None:
            roots = _discover_agy_roots()
        new_root_parents = {}
        for _, rdir in roots:
            bdir = os.path.join(rdir, "brain")
            found = set()
            if os.path.isdir(bdir):
                try:
                    for entry in os.scandir(bdir):
                        if not entry.is_dir():
                            continue
                        sg = os.path.join(entry.path, ".system_generated")
                        if os.path.isfile(os.path.join(sg, "swarm", "members.json")):
                            found.add(entry.name)
                            continue
                        sa = os.path.join(sg, "subagents")
                        if os.path.isdir(sa):
                            try:
                                for sub in os.scandir(sa):
                                    if sub.name.endswith(".json"):
                                        found.add(entry.name)
                                        break
                            except OSError:
                                pass
                except OSError:
                    pass
            new_root_parents[rdir] = found
        self._root_parents = new_root_parents
        self._known_parents = set(new_root_parents.get(ANTIGRAVITY_DIR, set()))

    @staticmethod
    def _is_sqlite_schema_err(exc: sqlite3.Error) -> bool:
        msg = str(exc).lower()
        return ("no such table" in msg) or ("no such column" in msg)

    def _poll_t3_orchestration_meta(self, con, run_rows=None, sub_rows=None) -> bool:
        """Extract active T3 provider instances and completion watermarks on an open ro connection."""
        active_instances = set()
        cur = con.cursor()

        if run_rows is not None:
            for row in run_rows:
                if len(row) >= 6:
                    pid = str(row[5] or "").strip()
                    if pid:
                        active_instances.add(pid)
        else:
            try:
                cur.execute("""
                    SELECT DISTINCT provider_instance_id
                    FROM orchestration_v2_projection_runs
                    WHERE status = 'running'
                      AND provider_instance_id IS NOT NULL
                      AND provider_instance_id != ''
                """)
                for (prov_id,) in cur.fetchall():
                    pid = str(prov_id or "").strip()
                    if pid:
                        active_instances.add(pid)
            except sqlite3.Error as e:
                if not self._is_sqlite_schema_err(e):
                    return False

        if sub_rows is not None:
            for row in sub_rows:
                if len(row) >= 4:
                    pid = str(row[3] or "").strip()
                    if pid:
                        active_instances.add(pid)
        else:
            try:
                cur.execute("""
                    SELECT DISTINCT provider_instance_id
                    FROM orchestration_v2_projection_subagents
                    WHERE status = 'running'
                      AND provider_instance_id IS NOT NULL
                      AND provider_instance_id != ''
                """)
                for (prov_id,) in cur.fetchall():
                    pid = str(prov_id or "").strip()
                    if pid:
                        active_instances.add(pid)
            except sqlite3.Error as e:
                if not self._is_sqlite_schema_err(e):
                    return False

        watermarks = {}
        _wm_queries = (
            """
            SELECT provider_instance_id, MAX(completed_at), COUNT(*)
            FROM orchestration_v2_projection_runs
            WHERE status IN ('completed', 'failed', 'interrupted', 'cancelled', 'idle')
              AND completed_at IS NOT NULL
              AND completed_at != ''
              AND provider_instance_id IS NOT NULL
              AND provider_instance_id != ''
            GROUP BY provider_instance_id
            """,
            """
            SELECT provider_instance_id, MAX(completed_at), COUNT(*)
            FROM orchestration_v2_projection_subagents
            WHERE status IN ('completed', 'failed', 'interrupted', 'cancelled', 'idle')
              AND completed_at IS NOT NULL
              AND completed_at != ''
              AND provider_instance_id IS NOT NULL
              AND provider_instance_id != ''
            GROUP BY provider_instance_id
            """,
        )
        for sql in _wm_queries:
            try:
                cur.execute(sql)
                for prov_id, max_ts, cnt in cur.fetchall():
                    pid = str(prov_id or "").strip()
                    ts_str = str(max_ts or "").strip()
                    if not pid or not ts_str:
                        continue
                    c_int = int(cnt or 0)
                    prev = watermarks.get(pid)
                    if prev is None:
                        watermarks[pid] = (ts_str, c_int)
                    else:
                        prev_ts, prev_cnt = prev
                        watermarks[pid] = (ts_str if ts_str > prev_ts else prev_ts, prev_cnt + c_int)
            except sqlite3.Error as e:
                if not self._is_sqlite_schema_err(e):
                    return False

        self._last_t3_active_instances = sorted(active_instances)
        self._last_t3_completed_watermarks = watermarks
        return True

    def _poll_t3_runs(self, now: float) -> list:
        if not os.path.isfile(T3_STATE_DB):
            self._last_t3_active_instances = []
            self._last_t3_completed_watermarks = {}
            return []
        con = None
        run_rows = []
        sub_rows = []
        done_rows = []
        thread_titles = {}
        try:
            abs_db = os.path.abspath(T3_STATE_DB)
            uri = "file:%s?mode=ro" % urllib.request.pathname2url(abs_db)
            con = sqlite3.connect(uri, uri=True, timeout=0.4)
            cur = con.cursor()
            try:
                cur.execute("""
                    SELECT r.run_id, r.thread_id, r.status, t.title, r.requested_at, r.provider_instance_id
                    FROM orchestration_v2_projection_runs r
                    LEFT JOIN orchestration_v2_projection_threads t ON r.thread_id = t.thread_id
                    WHERE r.status = 'running'
                """)
                run_rows = cur.fetchall()
            except sqlite3.Error as e:
                if "no such column" in str(e).lower():
                    try:
                        cur.execute("""
                            SELECT r.run_id, r.thread_id, r.status, t.title, r.requested_at, NULL
                            FROM orchestration_v2_projection_runs r
                            LEFT JOIN orchestration_v2_projection_threads t ON r.thread_id = t.thread_id
                            WHERE r.status = 'running'
                        """)
                        run_rows = cur.fetchall()
                    except sqlite3.Error as e2:
                        if not self._is_sqlite_schema_err(e2):
                            return []
                        run_rows = []
                elif self._is_sqlite_schema_err(e):
                    run_rows = []
                else:
                    return []

            try:
                cur.execute("""
                    SELECT s.subagent_id, s.thread_id, s.run_id, s.provider_instance_id,
                           s.status, s.started_at, s.child_thread_id, s.origin,
                           ct.title, pt.title
                    FROM orchestration_v2_projection_subagents s
                    LEFT JOIN orchestration_v2_projection_threads ct ON s.child_thread_id = ct.thread_id
                    LEFT JOIN orchestration_v2_projection_threads pt ON s.thread_id = pt.thread_id
                    WHERE s.status = 'running'
                """)
                sub_rows = cur.fetchall()
            except sqlite3.Error as e:
                if "no such column" in str(e).lower():
                    try:
                        cur.execute("""
                            SELECT subagent_id, thread_id, run_id, provider_instance_id, status, started_at
                            FROM orchestration_v2_projection_subagents
                            WHERE status = 'running'
                        """)
                        sub_rows = [row + (None, None, None, None) for row in cur.fetchall()]
                    except sqlite3.Error as e2:
                        if self._is_sqlite_schema_err(e2):
                            sub_rows = []
                        else:
                            return []
                elif self._is_sqlite_schema_err(e):
                    sub_rows = []
                else:
                    return []

            for r_id, t_id, _st, title, _req, _prov in run_rows:
                if t_id and title:
                    thread_titles[str(t_id)] = str(title)
            for row in sub_rows:
                p_tid = str(row[1] or "")
                c_tid = str(row[6] or "")
                c_title = row[8]
                p_title = row[9]
                if c_tid and c_title:
                    thread_titles[c_tid] = str(c_title)
                if p_tid and p_title:
                    thread_titles[p_tid] = str(p_title)

            self._poll_t3_orchestration_meta(con, run_rows=run_rows, sub_rows=sub_rows)

            try:
                cur.execute("""
                    SELECT t.thread_id, t.title, t.payload_json, r.status, r.completed_at
                    FROM orchestration_v2_projection_threads t
                    JOIN orchestration_v2_projection_runs r ON r.thread_id = t.thread_id
                    WHERE t.archived_at IS NULL
                      AND t.deleted_at IS NULL
                      AND t.thread_id NOT LIKE 'thread:delegated-task:%'
                      AND t.thread_id NOT LIKE 'thread:subagent:%'
                      AND r.ordinal = (
                          SELECT MAX(r2.ordinal)
                          FROM orchestration_v2_projection_runs r2
                          WHERE r2.thread_id = t.thread_id
                      )
                      AND r.status IN ('completed', 'failed')
                      AND r.completed_at IS NOT NULL
                      AND r.completed_at != ''
                    ORDER BY r.completed_at DESC
                    LIMIT 30
                """)
                done_rows = cur.fetchall()
            except sqlite3.Error as e:
                if "no such column" in str(e).lower():
                    try:
                        cur.execute("""
                            SELECT t.thread_id, t.title, t.payload_json, r.status, r.completed_at
                            FROM orchestration_v2_projection_threads t
                            JOIN orchestration_v2_projection_runs r ON r.thread_id = t.thread_id
                            WHERE t.thread_id NOT LIKE 'thread:delegated-task:%'
                              AND t.thread_id NOT LIKE 'thread:subagent:%'
                              AND r.status IN ('completed', 'failed')
                              AND r.completed_at IS NOT NULL
                              AND r.completed_at != ''
                            ORDER BY r.completed_at DESC
                            LIMIT 30
                        """)
                        done_rows = cur.fetchall()
                    except sqlite3.Error:
                        done_rows = []
                else:
                    done_rows = []
        except sqlite3.Error:
            return []
        except Exception:
            return []
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass

        if not run_rows and not sub_rows and not done_rows:
            return []

        def _parse_iso(s):
            return self._parse_iso_ts(s, now)

        # Deduplicate delegated child threads against run_rows so each worker is counted ONCE
        child_to_parent = {}
        active_child_tids = set()
        dedup_subs = []
        seen_sub_keys = set()
        for row in sub_rows:
            s_id, t_id, r_id, prov_id, st, s_at, c_tid, origin, c_title, p_title = row
            s_id_s = str(s_id or "").strip()
            t_id_s = str(t_id or "").strip()
            c_tid_s = str(c_tid or "").strip()
            if not c_tid_s and s_id_s.startswith("node:delegated-task:"):
                c_tid_s = "thread:delegated-task:" + s_id_s[len("node:delegated-task:"):]
            canon_key = c_tid_s or s_id_s
            if not canon_key or canon_key in seen_sub_keys:
                continue
            seen_sub_keys.add(canon_key)
            if c_tid_s:
                active_child_tids.add(c_tid_s)
                if t_id_s and t_id_s != c_tid_s:
                    child_to_parent[c_tid_s] = t_id_s
            dedup_subs.append((s_id_s, t_id_s, r_id, prov_id, st, s_at, c_tid_s, origin, c_title, p_title))

        def _root_parent(tid_s):
            cur_t = tid_s
            hops = 0
            while cur_t in child_to_parent and hops < 8:
                nxt = child_to_parent[cur_t]
                if not nxt or nxt == cur_t:
                    break
                cur_t = nxt
                hops += 1
            return cur_t

        sub_by_thread = {}
        for s_id_s, t_id_s, _r_id, prov_id, _st, s_at, c_tid_s, _origin, c_title, _p_title in dedup_subs:
            root_tid = _root_parent(t_id_s)
            sub_ts = _parse_iso(s_at)
            callsign = _short_t3_instance(prov_id)
            disp_c_title = str(c_title or thread_titles.get(c_tid_s) or "").strip()
            if disp_c_title:
                ch_name = disp_c_title
                ch_meta = callsign
            else:
                ch_name = callsign
                ch_meta = "T3"
            sub_by_thread.setdefault(root_tid, []).append({
                "cid": (c_tid_s or s_id_s)[:24],
                "name": ch_name,
                "meta": ch_meta,
                "state": "RUN",
                "steps": [],
                "ts": sub_ts,
                "is_worker": True,
            })

        t3_groups = []
        handled_threads = set()
        for r_id, t_id, st, title, req_at, prov_id in run_rows:
            t_id_s = str(t_id or "").strip()
            if not t_id_s or t_id_s in handled_threads:
                continue
            # Skip child threads already represented as running subagents under their parent
            if t_id_s in active_child_tids:
                continue
            handled_threads.add(t_id_s)
            ch = sub_by_thread.get(t_id_s, [])
            disp_title = str(title or thread_titles.get(t_id_s) or ("T3: %s" % t_id_s[:8]))
            r_ts = _parse_iso(req_at)
            t3_groups.append({
                "cid": t_id_s,
                "kind": "T3",
                "title": disp_title,
                "state": "RUN",
                "steps": [],
                "ts": r_ts,
                "ticker": "T3: %s" % disp_title,
                "children": ch,
            })

        for t_id_s, ch_list in sub_by_thread.items():
            if t_id_s not in handled_threads:
                min_ts = min((c.get("ts", now) for c in ch_list), default=now)
                p_title = thread_titles.get(t_id_s) or "T3 Subagents"
                t3_groups.append({
                    "cid": t_id_s,
                    "kind": "T3",
                    "title": p_title,
                    "state": "RUN",
                    "steps": [],
                    "ts": min_ts,
                    "ticker": "T3: %s" % p_title,
                    "children": ch_list,
                })

        active_running_tids = set(handled_threads) | set(active_child_tids)
        for _r_id, t_id, _st, _title, _req_at, _prov_id in run_rows:
            tid_s = str(t_id or "").strip()
            if tid_s:
                active_running_tids.add(tid_s)
        for _s_id_s, t_id_s, _r_id, _prov_id, _st, _s_at, c_tid_s, _origin, _c_title, _p_title in dedup_subs:
            if t_id_s:
                active_running_tids.add(t_id_s)
                active_running_tids.add(_root_parent(t_id_s))
            if c_tid_s:
                active_running_tids.add(c_tid_s)

        seen_done_tids = set()
        for t_id, title, pj, _r_status, completed_at in done_rows:
            t_id_s = str(t_id or "").strip()
            if (
                not t_id_s
                or t_id_s in seen_done_tids
                or t_id_s in active_running_tids
                or t_id_s.startswith("thread:delegated-task:")
                or t_id_s.startswith("thread:subagent:")
            ):
                continue
            seen_done_tids.add(t_id_s)
            try:
                pdata = json.loads(pj) if pj else {}
            except Exception:
                pdata = {}
            if not isinstance(pdata, dict):
                pdata = {}
            if pdata.get("settledAt") or pdata.get("archivedAt") or pdata.get("deletedAt"):
                continue
            lin = pdata.get("lineage")
            if isinstance(lin, dict):
                rel = str(lin.get("relationshipToParent") or "").strip().lower()
                if rel in ("subagent", "child", "delegated", "worker") or bool(lin.get("sideChat")):
                    continue
                if lin.get("parentThreadId") and rel != "fork":
                    continue
            completed_ts = self._parse_any_ts(completed_at, 0.0)
            if completed_ts <= 0.0 or (now - completed_ts) > 86400.0:
                continue
            visited_raw = pdata.get("lastVisitedAt")
            visited_ts = self._parse_any_ts(visited_raw, 0.0) if visited_raw else 0.0
            if visited_ts > 0.0 and completed_ts <= visited_ts + 2.0:
                continue
            disp_title = str(title or thread_titles.get(t_id_s) or ("T3: %s" % t_id_s[:8]))
            t3_groups.append({
                "cid": t_id_s,
                "kind": "T3",
                "title": disp_title,
                "state": "DONE",
                "steps": [],
                "ts": completed_ts,
                "ticker": "",
                "children": [],
            })

        return t3_groups

    def _poll_agy_root(self, now: float, kind_lbl: str, root_dir: str,
                       seen_cids: set, all_child_cids: set) -> tuple:
        """Scan one Antigravity root (APP 2.0 / CLI / CLI2..4 / IDE) for active/open sessions."""
        bdir = os.path.join(root_dir, "brain")
        cdir = os.path.join(root_dir, "conversations")
        adir = os.path.join(root_dir, "annotations")
        pdir = os.path.join(root_dir, "presence")

        conv_mtime = {}
        if os.path.isdir(cdir):
            try:
                for entry in os.scandir(cdir):
                    nm = entry.name
                    if nm.endswith(".db-wal"):
                        cid = nm[:-7]
                        try:
                            st = entry.stat()
                            if st.st_size > 0 and st.st_mtime > conv_mtime.get(cid, 0.0):
                                conv_mtime[cid] = st.st_mtime
                        except OSError:
                            pass
                    elif nm.endswith(".db"):
                        cid = nm[:-3]
                        try:
                            st = entry.stat()
                            if (now - st.st_mtime) <= 30.0 and st.st_mtime > conv_mtime.get(cid, 0.0):
                                conv_mtime[cid] = st.st_mtime
                        except OSError:
                            pass
            except OSError:
                pass

        locked_presence = {}
        if os.path.isdir(pdir):
            try:
                p_entries = []
                for entry in os.scandir(pdir):
                    if entry.name.endswith(".lock"):
                        try:
                            p_entries.append((entry.stat().st_mtime, entry.name[:-5], entry.path))
                        except OSError:
                            pass
                p_entries.sort(reverse=True)
                for pmt, cid, ppath in p_entries[:20]:
                    if _is_win_file_locked(ppath):
                        locked_presence[cid] = pmt
            except OSError:
                pass

        summaries = self._read_root_summaries(root_dir)

        root_parents = set(self._root_parents.get(root_dir, set()))
        if os.path.isdir(adir):
            try:
                ann_entries = []
                for entry in os.scandir(adir):
                    if entry.name.endswith(".pbtxt"):
                        try:
                            ann_entries.append((entry.stat().st_mtime, entry.name[:-6]))
                        except OSError:
                            pass
                ann_entries.sort(reverse=True)
                for _, cid in ann_entries[:8]:
                    sg = os.path.join(bdir, cid, ".system_generated")
                    if os.path.isfile(os.path.join(sg, "swarm", "members.json")) or os.path.isdir(os.path.join(sg, "subagents")):
                        root_parents.add(cid)
            except OSError:
                pass
        for cid in locked_presence:
            sg = os.path.join(bdir, cid, ".system_generated")
            if os.path.isfile(os.path.join(sg, "swarm", "members.json")) or os.path.isdir(os.path.join(sg, "subagents")):
                root_parents.add(cid)
        self._root_parents[root_dir] = root_parents

        def _title_for(cid):
            s_info = summaries.get(cid)
            if s_info and s_info.get("title"):
                return s_info["title"]
            t_ann = self._get_title(cid, ann_dir=adir)
            if t_ann:
                return t_ann
            return "%s Session" % kind_lbl if cid in locked_presence else cid[:8]

        root_groups = []
        root_ticker = ""
        root_ticker_ts = 0.0

        for cid in list(root_parents):
            if cid in seen_cids:
                continue
            sg = os.path.join(bdir, cid, ".system_generated")
            mpath = os.path.join(sg, "swarm", "members.json")
            bpath = os.path.join(sg, "swarm", "board.jsonl")
            sapath = os.path.join(sg, "subagents")

            sub_meta = {}
            if os.path.isdir(sapath):
                try:
                    for se in os.scandir(sapath):
                        if not se.name.endswith(".json"):
                            continue
                        try:
                            with open(se.path, "r", encoding="utf-8", errors="replace") as f:
                                sj = json.load(f)
                            scid = sj.get("conversationId") or se.name[:-5]
                            desc = sj.get("subagentDescriptor") or {}
                            sub_meta[scid] = {
                                "type": str(desc.get("typeName") or "sub"),
                                "role": str(desc.get("role") or ""),
                                "state": str(sj.get("state") or ""),
                                "mtime": se.stat().st_mtime,
                            }
                        except Exception:
                            pass
                except OSError:
                    pass

            has_swarm = os.path.isfile(mpath)
            if not has_swarm and not sub_meta:
                continue

            parent_wal = conv_mtime.get(cid, 0.0)
            parent_steps, parent_tr_ts = self._get_transcript_info(cid, brain_dir=bdir)
            parent_title = _title_for(cid)
            children = []
            group_kind = "SWARM" if has_swarm else kind_lbl
            group_title = parent_title
            group_ts = max(parent_wal, parent_tr_ts, locked_presence.get(cid, 0.0))
            ticker_str = ""

            if has_swarm:
                try:
                    mst = os.stat(mpath)
                    group_ts = max(group_ts, mst.st_mtime)
                    with open(mpath, "r", encoding="utf-8", errors="replace") as f:
                        mdata = json.load(f)
                    if mdata.get("title"):
                        group_title = str(mdata["title"])
                    board_info = self._get_board_tail(bpath)
                    board_done = False
                    board_ts = 0.0
                    if board_info:
                        b_seq, b_agent, b_snip, board_done, board_ts = board_info
                        group_ts = max(group_ts, board_ts)
                        if b_snip:
                            ticker_str = "#%d %s: %s" % (b_seq, b_agent, b_snip)

                    members = mdata.get("members") or {}
                    for mname, minfo in members.items():
                        mcid = str(minfo.get("conversation_id") or "")
                        if not mcid or mcid == cid or minfo.get("role") == "coordinator":
                            continue
                        all_child_cids.add(mcid)
                        m_wal = conv_mtime.get(mcid, 0.0)
                        m_steps, m_tr_ts = self._get_transcript_info(mcid, brain_dir=bdir)
                        m_ts = max(m_wal, m_tr_ts)
                        wake = str(minfo.get("wake_mode") or "")
                        killed = bool(minfo.get("killed"))
                        m_age = (now - m_ts) if m_ts > 0 else 999999.0
                        mem_age = now - mst.st_mtime
                        if killed:
                            st_lbl = "OFF"
                        elif (m_wal > 0 and (now - m_wal) <= 25.0) or m_age <= 25.0:
                            st_lbl = "RUN"
                        elif wake == "working" and mem_age <= 45.0:
                            st_lbl = "RUN"
                        elif wake in ("mentions", "anything") and not board_done and (now - max(board_ts, mst.st_mtime)) <= 600.0:
                            st_lbl = "WAIT"
                        else:
                            st_lbl = "IDLE"
                        meta = sub_meta.pop(mcid, None)
                        if st_lbl not in ("RUN", "WAIT"):
                            continue
                        group_ts = max(group_ts, m_ts)
                        mod_short = short_model_name(minfo.get("applied_model") or minfo.get("model") or "")
                        children.append({
                            "cid": mcid,
                            "name": mname,
                            "meta": mod_short or (meta["type"] if meta else "worker"),
                            "state": st_lbl,
                            "steps": m_steps,
                            "ts": m_ts or mst.st_mtime,
                            "is_worker": True,
                        })
                except Exception:
                    pass

            for scid, sm in sub_meta.items():
                all_child_cids.add(scid)
                s_wal = conv_mtime.get(scid, 0.0)
                s_steps, s_tr_ts = self._get_transcript_info(scid, brain_dir=bdir)
                s_ts = max(s_wal, s_tr_ts, sm["mtime"])
                raw_st = sm["state"].upper()
                if "KILL" in raw_st or "DEAD" in raw_st or "TERMINAT" in raw_st:
                    st_lbl = "OFF"
                elif (s_wal > 0 and (now - s_wal) <= 25.0) or (s_tr_ts > 0 and (now - s_tr_ts) <= 25.0):
                    st_lbl = "RUN"
                else:
                    st_lbl = "IDLE"
                if st_lbl not in ("RUN", "WAIT"):
                    continue
                group_ts = max(group_ts, s_ts)
                display_name = sm["role"] or sm["type"] or scid[:8]
                if len(display_name) > 22:
                    display_name = display_name[:20] + ".."
                children.append({
                    "cid": scid,
                    "name": display_name,
                    "meta": sm["type"][:8],
                    "state": st_lbl,
                    "steps": s_steps,
                    "ts": s_ts,
                    "is_worker": False,
                })

            p_sum = summaries.get(cid) or {}
            p_sum_run = (
                p_sum.get("status") == "CASCADE_RUN_STATUS_RUNNING"
                and not p_sum.get("killed")
                and (cid in locked_presence or (now - self._parse_iso_ts(p_sum.get("lmt", ""), 0.0)) <= 180.0)
            )
            p_state = (
                "RUN"
                if (
                    (parent_wal > 0 and (now - parent_wal) <= 25.0)
                    or (parent_tr_ts > 0 and (now - parent_tr_ts) <= 25.0)
                    or p_sum_run
                )
                else ("WAIT" if cid in locked_presence else "IDLE")
            )
            if any(ch["state"] == "RUN" for ch in children):
                g_state = "RUN"
            elif p_state == "RUN":
                g_state = "RUN"
            elif any(ch["state"] == "WAIT" for ch in children) or p_state == "WAIT":
                g_state = "WAIT"
            else:
                g_state = "IDLE"

            children.sort(key=lambda x: (0 if x["state"] == "RUN" else (1 if x["state"] == "WAIT" else 2), -x["ts"]))
            if g_state in ("RUN", "WAIT"):
                seen_cids.add(cid)
                root_groups.append({
                    "cid": cid,
                    "kind": group_kind,
                    "title": group_title,
                    "state": g_state,
                    "steps": parent_steps,
                    "ts": group_ts,
                    "ticker": ticker_str,
                    "children": children,
                })
                if ticker_str and group_ts >= root_ticker_ts:
                    root_ticker_ts = group_ts
                    root_ticker = ticker_str

        # Standalone conversations (active writes, running summary DB status, or open locked presence)
        cand_cids = set(conv_mtime.keys()) | set(locked_presence.keys())
        for cid, s_info in summaries.items():
            if s_info.get("status") == "CASCADE_RUN_STATUS_RUNNING" and not s_info.get("killed"):
                lmt_ts = self._parse_iso_ts(s_info.get("lmt", ""), 0.0)
                if cid in locked_presence or (lmt_ts > 0 and (now - lmt_ts) <= 180.0):
                    cand_cids.add(cid)

        for cid in cand_cids:
            if cid in seen_cids or cid in all_child_cids:
                continue
            w_mt = conv_mtime.get(cid, 0.0)
            p_mt = locked_presence.get(cid, 0.0)
            steps, tr_ts = self._get_transcript_info(cid, brain_dir=bdir)
            s_info = summaries.get(cid) or {}
            if not steps and s_info.get("steps"):
                steps = s_info["steps"]
            lmt_ts = self._parse_iso_ts(s_info.get("lmt", ""), 0.0)
            is_sum_run = (
                s_info.get("status") == "CASCADE_RUN_STATUS_RUNNING"
                and not s_info.get("killed")
                and (cid in locked_presence or (lmt_ts > 0 and (now - lmt_ts) <= 180.0))
            )
            is_run = (
                (w_mt > 0 and (now - w_mt) <= 25.0)
                or (tr_ts > 0 and (now - tr_ts) <= 25.0)
                or is_sum_run
            )
            is_wait = (not is_run) and (cid in locked_presence)
            if not is_run and not is_wait:
                continue
            seen_cids.add(cid)
            eff_ts = max(w_mt, tr_ts, lmt_ts if lmt_ts > 0 else 0.0, p_mt)
            root_groups.append({
                "cid": cid,
                "kind": kind_lbl,
                "title": _title_for(cid),
                "state": "RUN" if is_run else "WAIT",
                "steps": steps,
                "ts": eff_ts or now,
                "ticker": "",
                "children": [],
            })

        return root_groups, root_ticker, root_ticker_ts

    def poll(self) -> dict:
        now = time.time()
        roots = _discover_agy_roots()
        self._discover_brain_parents(now, roots=roots)

        groups = []
        seen_cids = set()
        all_child_cids = set()
        latest_ticker = ""
        latest_ticker_ts = 0.0

        for kind_lbl, rdir in roots:
            rg, rtick, rtick_ts = self._poll_agy_root(now, kind_lbl, rdir, seen_cids, all_child_cids)
            groups.extend(rg)
            if rtick and rtick_ts >= latest_ticker_ts:
                latest_ticker_ts = rtick_ts
                latest_ticker = rtick

        agy_by_cid = {}
        curr_agy_run = {}
        for g in groups:
            cid_s = str(g.get("cid") or "").strip()
            if not cid_s:
                continue
            agy_by_cid[cid_s] = g
            if g.get("state") == "RUN":
                curr_agy_run[cid_s] = {
                    "kind": g.get("kind", "APP 2.0"),
                    "title": g.get("title", cid_s[:8]),
                    "ts": float(g.get("ts") or now),
                }

        fg_proc = _get_foreground_proc_name() if (self._prev_agy_run or self._agy_done_unseen) else ""
        with self._agy_done_lock:
            for d_cid in list(self._agy_done_unseen.keys()):
                d_info = self._agy_done_unseen[d_cid]
                if (
                    d_cid in curr_agy_run
                    or (now - float(d_info.get("ts") or 0.0)) > 1800.0
                    or _fg_matches_agy_kind(fg_proc, d_info.get("kind", ""))
                ):
                    self._agy_done_unseen.pop(d_cid, None)

            for p_cid, p_info in self._prev_agy_run.items():
                if p_cid not in curr_agy_run:
                    p_kind = p_info.get("kind", "APP 2.0")
                    if not _fg_matches_agy_kind(fg_proc, p_kind):
                        cur_grp = agy_by_cid.get(p_cid)
                        d_title = (cur_grp.get("title") if cur_grp else None) or p_info.get("title", p_cid[:8])
                        self._agy_done_unseen[p_cid] = {
                            "kind": p_kind,
                            "title": d_title,
                            "ts": now,
                        }

            self._prev_agy_run = curr_agy_run
            agy_done_snap = {k: dict(v) for k, v in self._agy_done_unseen.items()}
            agy_done_seq = self._agy_done_seq

        for d_cid, d_info in agy_done_snap.items():
            existing_g = agy_by_cid.get(d_cid)
            if existing_g is not None:
                existing_g["_pre_done_state"] = existing_g.get("state", "WAIT")
                existing_g["has_done"] = True
                existing_g["state"] = "DONE"
                existing_g["ts"] = d_info["ts"]
            else:
                groups.append({
                    "cid": d_cid,
                    "kind": d_info["kind"],
                    "title": d_info["title"],
                    "state": "DONE",
                    "has_done": True,
                    "steps": [],
                    "ts": d_info["ts"],
                    "ticker": "",
                    "children": [],
                })

        t3_groups = self._poll_t3_runs(now)
        for tg in t3_groups:
            groups.append(tg)
            if tg.get("ticker") and not latest_ticker:
                latest_ticker = tg["ticker"]

        groups.sort(key=lambda g: (
            0 if g["state"] == "RUN" else (1 if g["state"] == "DONE" else (2 if g["state"] == "WAIT" else 3)),
            0 if g["kind"] in ("SWARM", "T3") else (1 if g["children"] else 2),
            -g["ts"],
        ))
        groups = groups[:12]

        run_cnt, done_cnt, wait_cnt, idle_cnt, sub_total = self._recount_groups(groups)

        return {
            "ts": now,
            "run": run_cnt,
            "done": int(done_cnt),
            "wait": wait_cnt,
            "idle": idle_cnt,
            "sub_total": sub_total,
            "ticker": latest_ticker,
            "groups": groups,
            "t3_active_instances": list(self._last_t3_active_instances),
            "t3_completed_watermarks": dict(self._last_t3_completed_watermarks),
            "_agy_done_seq": agy_done_seq,
        }


# ---------------------------------------------------------------------------
# PeripheralBatteryMonitor -- HaloBattery-style (ZERO keyboard interference)
# ---------------------------------------------------------------------------
class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.ULONG),
        ("Data2", wintypes.USHORT),
        ("Data3", wintypes.USHORT),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.ULONG)]


class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", wintypes.WORD), ("wMonth", wintypes.WORD), ("wDayOfWeek", wintypes.WORD),
        ("wDay", wintypes.WORD), ("wHour", wintypes.WORD), ("wMinute", wintypes.WORD),
        ("wSecond", wintypes.WORD), ("wMilliseconds", wintypes.WORD),
    ]


class _BTH_SEARCH_PARAMS(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("fReturnAuthenticated", wintypes.BOOL),
        ("fReturnRemembered", wintypes.BOOL),
        ("fReturnUnknown", wintypes.BOOL),
        ("fReturnConnected", wintypes.BOOL),
        ("fIssueInquiry", wintypes.BOOL),
        ("cTimeoutMultiplier", ctypes.c_ubyte),
        ("hRadio", wintypes.HANDLE),
    ]


class _BTH_DEV_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("Address", ctypes.c_ulonglong),
        ("ulClassofDevice", wintypes.ULONG),
        ("fConnected", wintypes.BOOL),
        ("fRemembered", wintypes.BOOL),
        ("fAuthenticated", wintypes.BOOL),
        ("stLastSeen", _SYSTEMTIME),
        ("stLastUsed", _SYSTEMTIME),
        ("szName", wintypes.WCHAR * 248),
    ]


class _SYS_PWR_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class _SP_DEV_IFACE(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


class _HIDD_ATTR(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


class _XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short),
    ]


class _XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", _XINPUT_GAMEPAD)]


class _XINPUT_BATTERY(ctypes.Structure):
    _fields_ = [("BatteryType", ctypes.c_ubyte), ("BatteryLevel", ctypes.c_ubyte)]


def _mk_devpkey(d1, d2, d3, d4, pid):
    return _DEVPROPKEY(_GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4)), pid)


_KEY_BT_BATT = _mk_devpkey(0x104EA319, 0x6EE2, 0x4701, [0xBD, 0x47, 0x8D, 0xDB, 0xF4, 0x25, 0xBB, 0xE5], 2)
_KEY_FRIENDLY = _mk_devpkey(0xA45C254E, 0xDF1C, 0x4EFD, [0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0], 14)
_KEY_DESC = _mk_devpkey(0xA45C254E, 0xDF1C, 0x4EFD, [0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0], 2)
_KEY_BT_ADDR = _mk_devpkey(0x2BD67D8B, 0x8BEB, 0x48D5, [0x87, 0xE0, 0x6C, 0xDA, 0x34, 0x28, 0x04, 0x0A], 1)
_KEY_AEP_CONN = _mk_devpkey(0x83DA6326, 0x97A6, 0x4088, [0x94, 0x53, 0xA1, 0x92, 0x3F, 0x57, 0x3B, 0x29], 15)


def _short_device_name(raw):
    s = " ".join(str(raw or "").split())
    sl = s.lower()
    if "beats studio buds" in sl:
        return "Beats"
    if "momentum tw" in sl or "mtw" in sl:
        return "Momentum TW"
    if "gmk81" in sl or "zuoya" in sl:
        return "GMK81"
    if "akko" in sl:
        return "Akko"
    if "3068" in sl:
        return "Akko3068"
    if "monsgeek" in sl:
        return "MonsGeek"
    if "vxe" in sl:
        return "VXE Mouse"
    if "silentium" in sl or "hyperwork" in sl or "hpw-ms1" in sl or "hpw-ms01" in sl or "ms01" in sl:
        return "Silentium"
    if "xbox" in sl:
        return "Xbox"
    if "dualsense" in sl or "wireless controller" in sl:
        return "DualSense"
    if "airpods" in sl:
        return "AirPods"
    if "iphone" in sl:
        return "iPhone"
    if "ipad" in sl:
        return "iPad"
    for suffix in (" Hands-Free AG", " Hands-Free", " Avrcp Transport", " 2.4G Dongle", " 1K Dongle"):
        if s.endswith(suffix):
            s = s[:-len(suffix)].strip()
    if len(s) > 12:
        s = s[:12].strip()
    return s or "DEV"


class KeyboardActivityMonitor:
    """Passive Win32 Raw Input (RID_HEADER only) keyboard activity tracker.
    Observes only device handle origin of keyboard events; NEVER reads keystrokes,
    NEVER logs scan codes or virtual keys, and performs ZERO USB/HID device IO.
    """

    TRACKED_IDS = ("vid_25a7&pid_fa19", "vid_320f&pid_5088", "vid_25a7&pid_fa61")
    _WM_INPUT = 0x00FF
    _WM_QUIT = 0x0012
    _RID_HEADER = 0x10000005
    _RIM_TYPEMOUSE = 0
    _RIM_TYPEKEYBOARD = 1
    _RIDI_DEVICENAME = 0x20000007
    _RIDEV_INPUTSINK = 0x00000100
    _RIDEV_REMOVE = 0x00000001
    _HWND_MESSAGE = wintypes.HWND(-3)
    _cls_seq_lock = threading.Lock()
    _cls_seq = 0

    def __init__(self, tracked_ids=None, reactivate_gap=60.0, on_change=None):
        self._u32 = _u32
        self._k32 = _k32
        self._tracked_ids = tuple(str(x).lower() for x in (tracked_ids or self.TRACKED_IDS) if x)
        self._reactivate_gap = max(1.0, float(reactivate_gap))
        self._on_change = on_change
        self._lock = threading.RLock()
        self._hdev_cache = {}
        self._last_seen = {}
        self._last_any_input_mono = None
        self._thread = None
        self._cb_thread = None
        self._cb_evt = threading.Event()
        self._cb_pending = False
        self._tid = 0
        self._hwnd = None
        self._registered_rid = False
        self._wndproc = None
        self._running = False
        self._stop_req = False

    def clear_device_cache(self) -> None:
        with self._lock:
            self._hdev_cache.clear()

    def _next_class_name(self):
        with self._cls_seq_lock:
            KeyboardActivityMonitor._cls_seq += 1
            seq = KeyboardActivityMonitor._cls_seq
        return "NochiRawKB_%d_%d" % (os.getpid(), seq)

    def _cb_loop(self):
        while not self._stop_req:
            self._cb_evt.wait()
            self._cb_evt.clear()
            if self._stop_req:
                break
            cb = None
            with self._lock:
                if self._cb_pending:
                    self._cb_pending = False
                    cb = self._on_change
            if cb is not None:
                try:
                    cb()
                except Exception:
                    pass

    def _dispatch_on_change(self, cb):
        if cb is None:
            return
        with self._lock:
            if self._stop_req:
                return
            if self._cb_thread is not None and self._cb_thread.is_alive():
                self._cb_pending = True
                self._cb_evt.set()
                return
        # Fallback if _handle_wm_input is called directly without start() (e.g. unit tests)
        def _one_shot():
            try:
                cb()
            except Exception:
                pass
        threading.Thread(target=_one_shot, daemon=True, name="AGYRawInputKBCbOnce").start()

    def _resolve_hdevice_vid_pid(self, hdev):
        if not hdev:
            return None
        cch = wintypes.UINT(0)
        rc = self._u32.GetRawInputDeviceInfoW(hdev, self._RIDI_DEVICENAME, None, ctypes.byref(cch))
        if rc == 0xFFFFFFFF or cch.value == 0 or cch.value > 4096:
            return None
        buf = ctypes.create_unicode_buffer(cch.value + 1)
        rc2 = self._u32.GetRawInputDeviceInfoW(hdev, self._RIDI_DEVICENAME, buf, ctypes.byref(cch))
        if rc2 == 0xFFFFFFFF:
            return None
        path_l = buf.value.lower()
        for vp in self._tracked_ids:
            if vp in path_l:
                return vp
        return None

    def _handle_wm_input(self, lparam):
        if not lparam:
            return
        hdr = _RAWINPUTHEADER()
        sz = wintypes.UINT(ctypes.sizeof(_RAWINPUTHEADER))
        rc = self._u32.GetRawInputData(
            wintypes.HANDLE(lparam),
            self._RID_HEADER,
            ctypes.byref(hdr),
            ctypes.byref(sz),
            ctypes.sizeof(_RAWINPUTHEADER),
        )
        if rc == 0xFFFFFFFF or rc < ctypes.sizeof(_RAWINPUTHEADER):
            return
        if hdr.dwType not in (self._RIM_TYPEKEYBOARD, self._RIM_TYPEMOUSE):
            return

        hdev = hdr.hDevice
        hkey = int(hdev) if hdev else 0
        with self._lock:
            cached_hit = hkey in self._hdev_cache
            matched = self._hdev_cache.get(hkey) if cached_hit else None
        if not cached_hit:
            matched = self._resolve_hdevice_vid_pid(hdev) if hkey else None
            with self._lock:
                if len(self._hdev_cache) >= 128:
                    self._hdev_cache.clear()
                self._hdev_cache[hkey] = matched

        is_kb = (hdr.dwType == self._RIM_TYPEKEYBOARD)
        if not is_kb and matched is None:
            return

        now_m = time.monotonic()
        cb_to_call = None
        with self._lock:
            if is_kb:
                self._last_any_input_mono = now_m
            if matched is not None:
                prev_ts = self._last_seen.get(matched, 0.0)
                if is_kb or prev_ts == 0.0 or (now_m - prev_ts) >= 1.0:
                    self._last_seen[matched] = now_m
                if prev_ts == 0.0 or (now_m - prev_ts) >= self._reactivate_gap:
                    cb_to_call = self._on_change

        if cb_to_call is not None:
            self._dispatch_on_change(cb_to_call)

    def _run_loop(self, ready_evt):
        tid = int(self._k32.GetCurrentThreadId())
        hinst = self._k32.GetModuleHandleW(None)
        cls_name = self._next_class_name()
        hwnd = None
        atom = 0
        registered_rid = False

        def _wnd_proc(h, msg, wp, lp):
            if msg == self._WM_INPUT:
                try:
                    self._handle_wm_input(lp)
                except Exception:
                    pass
            return self._u32.DefWindowProcW(h, msg, wp, lp)

        wndproc_ref = _WNDPROC(_wnd_proc)
        try:
            with self._lock:
                self._wndproc = wndproc_ref
            wc = _WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
            wc.lpfnWndProc = wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            atom = self._u32.RegisterClassExW(ctypes.byref(wc))
            if atom or ctypes.get_last_error() == 1410:
                hwnd = self._u32.CreateWindowExW(
                    0, cls_name, cls_name, 0,
                    0, 0, 0, 0,
                    self._HWND_MESSAGE, None, hinst, None,
                )
            if hwnd:
                rids = (_RAWINPUTDEVICE * 2)(
                    _RAWINPUTDEVICE(1, 6, self._RIDEV_INPUTSINK, hwnd),
                    _RAWINPUTDEVICE(1, 2, self._RIDEV_INPUTSINK, hwnd),
                )
                if self._u32.RegisterRawInputDevices(rids, 2, ctypes.sizeof(_RAWINPUTDEVICE)):
                    registered_rid = True
                else:
                    log_line("KeyboardActivityMonitor RegisterRawInputDevices err=%d" % ctypes.get_last_error())
            with self._lock:
                self._tid = tid
                self._hwnd = hwnd
                self._registered_rid = registered_rid
            ready_evt.set()

            if hwnd and registered_rid:
                msg = _WIN_MSG()
                while not self._stop_req:
                    r = self._u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if r <= 0:
                        break
                    self._u32.TranslateMessage(ctypes.byref(msg))
                    self._u32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            log_line("KeyboardActivityMonitor loop err: %s" % e)
        finally:
            if registered_rid:
                try:
                    rids_rem = (_RAWINPUTDEVICE * 2)(
                        _RAWINPUTDEVICE(1, 6, self._RIDEV_REMOVE, None),
                        _RAWINPUTDEVICE(1, 2, self._RIDEV_REMOVE, None),
                    )
                    self._u32.RegisterRawInputDevices(rids_rem, 2, ctypes.sizeof(_RAWINPUTDEVICE))
                except Exception:
                    pass
            if hwnd:
                try:
                    self._u32.DestroyWindow(hwnd)
                except Exception:
                    pass
            if atom:
                try:
                    self._u32.UnregisterClassW(cls_name, hinst)
                except Exception:
                    pass
            with self._lock:
                self._hwnd = None
                self._registered_rid = False
                self._tid = 0
                self._running = False
                self._wndproc = None
            ready_evt.set()

    def start(self, on_change=None) -> bool:
        with self._lock:
            if on_change is not None:
                self._on_change = on_change
            if self._running and self._thread is not None and self._thread.is_alive():
                return True
            self._stop_req = False
            self._cb_pending = False
            self._cb_evt.clear()
            self._registered_rid = False
            self._running = True
            cbt = threading.Thread(target=self._cb_loop, daemon=True, name="AGYRawInputKBCb")
            self._cb_thread = cbt
            cbt.start()
            ready_evt = threading.Event()
            t = threading.Thread(target=self._run_loop, args=(ready_evt,), daemon=True, name="AGYRawInputKB")
            self._thread = t
            t.start()
        ready_evt.wait(timeout=1.5)
        with self._lock:
            return bool(self._hwnd and self._registered_rid)

    def stop(self) -> None:
        with self._lock:
            self._stop_req = True
            self._cb_pending = False
            tid = self._tid
            t = self._thread
            cbt = self._cb_thread
        self._cb_evt.set()
        if tid:
            try:
                self._u32.PostThreadMessageW(tid, self._WM_QUIT, 0, 0)
            except Exception:
                pass
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.0)
        if cbt is not None and cbt.is_alive() and cbt is not threading.current_thread():
            cbt.join(timeout=0.5)
        with self._lock:
            if self._thread is t and (t is None or not t.is_alive()):
                self._thread = None
                self._running = False
            if self._cb_thread is cbt and (cbt is None or not cbt.is_alive()):
                self._cb_thread = None

    def mark_active(self, vid_pid: str, ts: float = None) -> None:
        vp = str(vid_pid or "").lower()
        if not vp:
            return
        now_m = time.monotonic() if ts is None else float(ts)
        with self._lock:
            self._last_seen[vp] = now_m

    def is_active(self, vid_pid: str, ttl_sec: float = 600.0) -> bool:
        vp = str(vid_pid or "").lower()
        if not vp:
            return False
        with self._lock:
            ts = self._last_seen.get(vp)
        if ts is None:
            return False
        age = time.monotonic() - ts
        return 0.0 <= age <= float(ttl_sec)

    def last_activity_age(self, vid_pid: str):
        vp = str(vid_pid or "").lower()
        if not vp:
            return None
        with self._lock:
            ts = self._last_seen.get(vp)
        if ts is None:
            return None
        return max(0.0, time.monotonic() - ts)

    def last_any_input_age(self) -> float:
        with self._lock:
            ts = self._last_any_input_mono
        if ts is None:
            return 9999.0
        return max(0.0, time.monotonic() - ts)


class PeripheralBatteryMonitor:
    """Zero-dependency Win32 battery poller (HaloBattery protocols).
    CRITICAL: NEVER opens CreateFileW on VID_320F (GMK81) or VID_25A7 (Akko) keyboard HID interfaces.
    Detects keyboards strictly by passive SetupDi path string inspection only;
    2.4G keyboard activity is tracked passively via Raw Input RID_HEADER metadata.
    CompX (vid_3554) vendor HID path cached by path signature; battery queried per poll_interval (default 300s).
    """

    MAC_RE = re.compile(r"([0-9A-Fa-f]{12})")

    def __init__(self):
        self._cfg = ctypes.WinDLL("cfgmgr32", use_last_error=True)
        self._bth = ctypes.WinDLL("bthprops.cpl", use_last_error=True)
        self._setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
        self._hid = ctypes.WinDLL("hid", use_last_error=True)
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._xinput = None
        for dll in ("xinput1_4", "xinput1_3"):
            try:
                self._xinput = ctypes.WinDLL(dll)
                break
            except OSError:
                pass
        self._setup_prototypes()
        self._lock = threading.RLock()
        self._hid_cache = {}
        self._compx_paths = []
        self._compx_cand_sig = None
        self._compx_enum_ts = 0.0
        self._compx_poll_ts = 0.0
        self._has_silentium_24g = False
        self._seq = 0
        self._kb_act = KeyboardActivityMonitor()

    def start_activity_monitor(self, on_change=None):
        return self._kb_act.start(on_change=on_change)

    def stop(self):
        self._kb_act.stop()

    def _setup_prototypes(self):
        c = self._cfg
        b = self._bth
        s = self._setupapi
        h = self._hid
        k = self._k32

        c.CM_Get_Device_ID_List_SizeW.argtypes = [ctypes.POINTER(wintypes.ULONG), wintypes.LPCWSTR, wintypes.ULONG]
        c.CM_Get_Device_ID_List_SizeW.restype = wintypes.ULONG
        c.CM_Get_Device_ID_ListW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.ULONG, wintypes.ULONG]
        c.CM_Get_Device_ID_ListW.restype = wintypes.ULONG
        c.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]
        c.CM_Locate_DevNodeW.restype = wintypes.ULONG
        c.CM_Get_DevNode_PropertyW.argtypes = [
            wintypes.DWORD, ctypes.POINTER(_DEVPROPKEY), ctypes.POINTER(wintypes.ULONG),
            ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG,
        ]
        c.CM_Get_DevNode_PropertyW.restype = wintypes.ULONG

        b.BluetoothFindFirstDevice.argtypes = [ctypes.POINTER(_BTH_SEARCH_PARAMS), ctypes.POINTER(_BTH_DEV_INFO)]
        b.BluetoothFindFirstDevice.restype = wintypes.HANDLE
        b.BluetoothFindNextDevice.argtypes = [wintypes.HANDLE, ctypes.POINTER(_BTH_DEV_INFO)]
        b.BluetoothFindNextDevice.restype = wintypes.BOOL
        b.BluetoothFindDeviceClose.argtypes = [wintypes.HANDLE]
        b.BluetoothFindDeviceClose.restype = wintypes.BOOL

        s.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
        s.SetupDiGetClassDevsW.restype = wintypes.HANDLE
        s.SetupDiEnumDeviceInterfaces.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.POINTER(_SP_DEV_IFACE),
        ]
        s.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
        s.SetupDiGetDeviceInterfaceDetailW.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_SP_DEV_IFACE), ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
        ]
        s.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
        s.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
        s.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

        h.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_GUID)]
        h.HidD_GetHidGuid.restype = None
        h.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_HIDD_ATTR)]
        h.HidD_GetAttributes.restype = wintypes.BOOL
        h.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
        h.HidD_GetProductString.restype = wintypes.BOOL
        h.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
        h.HidD_GetPreparsedData.restype = wintypes.BOOL
        h.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
        h.HidD_FreePreparsedData.restype = wintypes.BOOL
        h.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]
        h.HidP_GetCaps.restype = wintypes.ULONG

        k.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYS_PWR_STATUS)]
        k.GetSystemPowerStatus.restype = wintypes.BOOL
        k.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        k.CreateFileW.restype = wintypes.HANDLE
        k.WriteFile.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED),
        ]
        k.WriteFile.restype = wintypes.BOOL
        k.ReadFile.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED),
        ]
        k.ReadFile.restype = wintypes.BOOL
        k.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        k.CreateEventW.restype = wintypes.HANDLE
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.GetOverlappedResult.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
        ]
        k.GetOverlappedResult.restype = wintypes.BOOL
        k.CancelIo.argtypes = [wintypes.HANDLE]
        k.CancelIo.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL

        if self._xinput is not None:
            self._xinput.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(_XINPUT_STATE)]
            self._xinput.XInputGetState.restype = wintypes.DWORD
            self._xinput.XInputGetBatteryInformation.argtypes = [
                wintypes.DWORD, ctypes.c_ubyte, ctypes.POINTER(_XINPUT_BATTERY),
            ]
            self._xinput.XInputGetBatteryInformation.restype = wintypes.DWORD

    def _cm_prop(self, dn, key):
        pt = wintypes.ULONG(0)
        sz = wintypes.ULONG(0)
        if self._cfg.CM_Get_DevNode_PropertyW(dn, ctypes.byref(key), ctypes.byref(pt), None, ctypes.byref(sz), 0) != 0x1A or sz.value == 0:
            return None, 0
        buf = ctypes.create_string_buffer(sz.value)
        if self._cfg.CM_Get_DevNode_PropertyW(dn, ctypes.byref(key), ctypes.byref(pt), buf, ctypes.byref(sz), 0) != 0:
            return None, 0
        return buf.raw, pt.value

    def _cm_enum(self, enumerator):
        sz = wintypes.ULONG(0)
        self._cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(sz), enumerator, 0x101)
        if sz.value == 0:
            return []
        buf = ctypes.create_unicode_buffer(sz.value)
        if self._cfg.CM_Get_Device_ID_ListW(enumerator, buf, sz.value, 0x101) != 0:
            return []
        return [s for s in buf[:sz.value].split("\x00") if s]

    def _poll_system_battery(self):
        sps = _SYS_PWR_STATUS()
        if not self._k32.GetSystemPowerStatus(ctypes.byref(sps)):
            return None
        if sps.BatteryFlag == 128 or sps.BatteryLifePercent > 100:
            return None
        chg = bool(sps.ACLineStatus == 1)
        return {
            "id": "sys:pc",
            "name": "PC",
            "full_name": "System Battery",
            "level": int(sps.BatteryLifePercent),
            "charging": chg,
            "connected": True,
            "transport": "CHG" if chg else "BAT",
            "priority": 0,
        }

    def _poll_bluetooth(self):
        classic_conn = {}
        classic_names = {}
        try:
            sp = _BTH_SEARCH_PARAMS(ctypes.sizeof(_BTH_SEARCH_PARAMS), 1, 1, 0, 1, 0, 0, None)
            di = _BTH_DEV_INFO()
            di.dwSize = ctypes.sizeof(_BTH_DEV_INFO)
            h = self._bth.BluetoothFindFirstDevice(ctypes.byref(sp), ctypes.byref(di))
            if h:
                try:
                    while True:
                        mac = "%012X" % di.Address
                        classic_conn[mac] = bool(di.fConnected)
                        if di.szName:
                            classic_names[mac] = di.szName
                        if not self._bth.BluetoothFindNextDevice(h, ctypes.byref(di)):
                            break
                finally:
                    self._bth.BluetoothFindDeviceClose(h)
        except Exception:
            pass

        by_mac = {}
        for enum in ("BTHENUM", "BTHLE"):
            is_le = (enum == "BTHLE")
            for dev_id in self._cm_enum(enum):
                dn = wintypes.DWORD(0)
                if self._cfg.CM_Locate_DevNodeW(ctypes.byref(dn), dev_id, 0) != 0:
                    continue
                araw, _ = self._cm_prop(dn, _KEY_BT_ADDR)
                mac = (araw or b"").decode("utf-16le", errors="ignore").rstrip("\x00").upper()
                if len(mac) != 12:
                    m = self.MAC_RE.search(dev_id)
                    if not m:
                        continue
                    mac = m.group(1).upper()
                if mac == "000000000000":
                    continue
                braw, _ = self._cm_prop(dn, _KEY_BT_BATT)
                craw, _ = self._cm_prop(dn, _KEY_AEP_CONN)
                fraw, _ = self._cm_prop(dn, _KEY_FRIENDLY)
                draw, _ = self._cm_prop(dn, _KEY_DESC)
                fn = (fraw or draw or b"").decode("utf-16le", errors="ignore").rstrip("\x00")

                rec = by_mac.setdefault(mac, {
                    "mac": mac, "name": classic_names.get(mac, ""),
                    "level": None, "connected": classic_conn.get(mac, False),
                    "is_le": is_le,
                })
                if is_le:
                    rec["is_le"] = True
                if braw and len(braw) >= 1 and 0 <= braw[0] <= 100:
                    rec["level"] = int(braw[0])
                if craw and len(craw) >= 1 and bool(craw[0]):
                    rec["connected"] = True
                if fn and not rec["name"] and "Peripheral" not in fn and "Serial" not in fn and "Transport" not in fn:
                    rec["name"] = fn
                elif fn and ("DEV_" in dev_id.upper()) and "Peripheral" not in fn:
                    rec["name"] = fn

        out = []
        for mac, rec in by_mac.items():
            if rec["level"] is None and not rec["connected"]:
                continue
            full_name = rec["name"] or mac
            short = _short_device_name(full_name)
            conn = bool(rec["connected"])
            out.append({
                "id": "bt:%s" % mac,
                "mac": mac,
                "name": short,
                "full_name": full_name,
                "level": rec["level"],
                "charging": False,
                "connected": conn,
                "transport": ("BLE" if rec["is_le"] else "BT") if conn else "OFF",
                "priority": 1 if conn else 3,
            })
        return out

    def _hid_txrx(self, path, payload, rlen, timeout_ms=250, attempts=3):
        # NOTE: This method is ONLY called for CompX (vid_3554) paths.
        # NEVER call for VID_320F or VID_25A7 paths.
        pl = str(path or "").lower()
        if "vid_320f" in pl or "vid_25a7" in pl:
            return []
        k = self._k32
        h = k.CreateFileW(path, 0xC0000000, 3, None, 3, 0x40000000, None)
        if h == wintypes.HANDLE(-1).value or not h:
            return []
        replies = []
        ev = None
        try:
            ev = k.CreateEventW(None, True, False, None)
            if not ev:
                return []
            ov = _OVERLAPPED()
            ov.hEvent = ev
            wr = wintypes.DWORD(0)
            ok = k.WriteFile(h, bytes(payload), len(payload), ctypes.byref(wr), ctypes.byref(ov))
            if not ok and ctypes.get_last_error() == 997:
                if k.WaitForSingleObject(ev, timeout_ms) == 0:
                    k.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(wr), False)
                else:
                    k.CancelIo(h)
                    dummy = wintypes.DWORD(0)
                    if not k.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(dummy), True):
                        k.WaitForSingleObject(ev, 50)
                    return []
            elif not ok:
                return []

            for _ in range(attempts):
                k.CloseHandle(ev)
                ev = k.CreateEventW(None, True, False, None)
                if not ev:
                    break
                ov = _OVERLAPPED()
                ov.hEvent = ev
                rb = ctypes.create_string_buffer(rlen)
                nr = wintypes.DWORD(0)
                ok = k.ReadFile(h, rb, rlen, ctypes.byref(nr), ctypes.byref(ov))
                if not ok and ctypes.get_last_error() == 997:
                    if k.WaitForSingleObject(ev, timeout_ms) == 0:
                        k.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(nr), False)
                    else:
                        k.CancelIo(h)
                        dummy = wintypes.DWORD(0)
                        if not k.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(dummy), True):
                            k.WaitForSingleObject(ev, 50)
                        break
                if nr.value > 0:
                    replies.append(list(rb.raw[:nr.value]))
                else:
                    break
        finally:
            if ev:
                k.CloseHandle(ev)
            k.CloseHandle(h)
        return replies

    def _poll_hid_dongles(self, now, force=False, poll_interval=300.0):
        s = self._setupapi
        h = self._hid
        k = self._k32
        g = _GUID()
        h.HidD_GetHidGuid(ctypes.byref(g))
        hd = s.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x12)
        if hd == wintypes.HANDLE(-1).value or not hd:
            return [], False, False

        has_gmk81_24g = False
        has_akko_24g = False
        self._has_silentium_24g = False
        compx_cand_paths = []
        idx = 0
        try:
            while True:
                did = _SP_DEV_IFACE()
                did.cbSize = ctypes.sizeof(did)
                if not s.SetupDiEnumDeviceInterfaces(hd, None, ctypes.byref(g), idx, ctypes.byref(did)):
                    break
                idx += 1
                sz = wintypes.DWORD(0)
                s.SetupDiGetDeviceInterfaceDetailW(hd, ctypes.byref(did), None, 0, ctypes.byref(sz), None)
                if sz.value < 8:
                    continue
                buf = ctypes.create_string_buffer(sz.value)
                cb_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
                ctypes.memmove(buf, ctypes.byref(wintypes.DWORD(cb_size)), 4)
                if not s.SetupDiGetDeviceInterfaceDetailW(hd, ctypes.byref(did), buf, sz.value, None, None):
                    continue
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                pl = path.lower()

                # CRITICAL: Passive string detection ONLY for keyboards.
                # NEVER call CreateFileW / WriteFile / ReadFile / HidD_GetProductString on these paths.
                if "vid_320f&pid_5088" in pl:
                    # Zuoya GMK81 2.4G keyboard dongle -- detect only, never open
                    has_gmk81_24g = True
                    continue
                if "vid_25a7&pid_fa19" in pl:
                    # Akko 2.4G keyboard dongle -- detect only, never open
                    has_akko_24g = True
                    continue
                if "vid_25a7&pid_fa61" in pl:
                    # HyperWork Silentium (HPW-MS01) 2.4G mouse dongle -- passive detect only
                    self._has_silentium_24g = True
                    continue
                if "vid_3554&" in pl:
                    # CompX / VXE mouse vendor interface -- safe to open (not a keyboard)
                    compx_cand_paths.append(path)
        finally:
            s.SetupDiDestroyDeviceInfoList(hd)

        # Cache CompX (vid_3554) vendor HID interface path by path signature; avoid HidD_GetProductString spam
        if not compx_cand_paths:
            self._compx_paths = []
            self._compx_cand_sig = ()
        else:
            cand_sig = tuple(sorted(compx_cand_paths))
            need_enum = (
                force
                or cand_sig != self._compx_cand_sig
                or (not self._compx_paths and (now - self._compx_enum_ts) >= 300.0)
            )
            if need_enum:
                found = []
                for path in compx_cand_paths:
                    pl = path.lower()
                    if "vid_320f" in pl or "vid_25a7" in pl:
                        continue
                    fh = k.CreateFileW(path, 0, 3, None, 3, 0, None)
                    if fh == wintypes.HANDLE(-1).value or not fh:
                        continue
                    try:
                        attr = _HIDD_ATTR()
                        attr.Size = ctypes.sizeof(attr)
                        h.HidD_GetAttributes(fh, ctypes.byref(attr))
                        pp = ctypes.c_void_p()
                        caps = _HIDP_CAPS()
                        has_caps = False
                        if h.HidD_GetPreparsedData(fh, ctypes.byref(pp)):
                            try:
                                h.HidP_GetCaps(pp, ctypes.byref(caps))
                                has_caps = True
                            finally:
                                h.HidD_FreePreparsedData(pp)
                        prod = ""
                        if (has_caps and attr.VendorID == 0x3554
                                and caps.UsagePage == 0xFF02
                                and caps.Usage == 0x0002
                                and caps.OutputReportByteLength == 17):
                            pbuf = ctypes.create_unicode_buffer(128)
                            prod = pbuf.value if h.HidD_GetProductString(fh, pbuf, 256) else "VXE Mouse"
                            found.append((attr.VendorID, attr.ProductID, path, prod))
                    finally:
                        k.CloseHandle(fh)
                self._compx_paths = found
                self._compx_cand_sig = cand_sig
                self._compx_enum_ts = now

        out = []
        # Configurable CompX battery poll interval (min 25s) + idle-gap guard during typing bursts
        min_gap = max(25.0, float(poll_interval or 300.0))
        due_compx = ((now - self._compx_poll_ts) >= 25.0) and ((now - self._compx_poll_ts) >= min_gap)
        first_compx_poll = (self._compx_poll_ts == 0.0)
        idle_ok = force or (self._kb_act.last_any_input_age() >= 1.5)
        should_query_compx = (
            (force or due_compx or first_compx_poll)
            and (idle_ok or first_compx_poll)
        )
        for vid, pid, path, prod in self._compx_paths:
            key = "compx:%04x:%04x" % (vid, pid)
            level, chg = None, False
            if should_query_compx:
                frame = [0x08, 0x04] + [0] * 14
                frame.append((0x55 - sum(frame)) % 256)
                reps = self._hid_txrx(path, frame, 17, timeout_ms=180, attempts=2)
                for r in reps:
                    if len(r) >= 17 and r[0] == 0x08 and r[1] == 0x04 and r[16] == ((0x55 - sum(r[:16])) % 256):
                        if 0 <= r[6] <= 100:
                            level = int(r[6])
                            chg = (r[7] != 0)
                            break
                self._compx_poll_ts = now
                if level is not None:
                    self._hid_cache[key] = (level, chg, now)
            else:
                cached = self._hid_cache.get(key)
                if cached:
                    level, chg = cached[0], cached[1]

            if level is not None:
                out.append({
                    "id": key,
                    "name": _short_device_name(prod or "VXE"),
                    "full_name": prod or "VXE Mouse",
                    "level": level,
                    "charging": chg,
                    "connected": True,
                    "transport": "CHG" if chg else "2.4G",
                    "priority": 1,
                })
            else:
                cached = self._hid_cache.get(key)
                if cached and (now - cached[2]) <= 300.0:
                    out.append({
                        "id": key,
                        "name": _short_device_name(prod or "VXE"),
                        "full_name": prod or "VXE Mouse",
                        "level": cached[0],
                        "charging": cached[1],
                        "connected": False,
                        "transport": "SLEEP",
                        "priority": 2,
                    })

        return out, has_gmk81_24g, has_akko_24g

    def _poll_xinput(self):
        if self._xinput is None:
            return []
        levels_map = {0: 5, 1: 20, 2: 55, 3: 100}
        out = []
        for idx in range(4):
            st = _XINPUT_STATE()
            if self._xinput.XInputGetState(idx, ctypes.byref(st)) != 0:
                continue
            bat = _XINPUT_BATTERY()
            rc = self._xinput.XInputGetBatteryInformation(idx, 0, ctypes.byref(bat))
            if rc != 0 or bat.BatteryType == 0x00:
                continue
            wired = (bat.BatteryType == 0x01)
            lvl = 100 if wired else levels_map.get(bat.BatteryLevel)
            out.append({
                "id": "xinput:%d" % idx,
                "name": "Xbox" if idx == 0 else "Xbox #%d" % (idx + 1),
                "full_name": "Xbox Controller #%d" % (idx + 1),
                "level": lvl,
                "charging": wired,
                "connected": True,
                "transport": "USB" if wired else "XIN",
                "priority": 1,
            })
        return out

    def _poll_apple_usb(self):
        apple_usb = []
        for dev_id in self._cm_enum("USB"):
            up = dev_id.upper()
            if "VID_05AC&PID_12" not in up or "&MI_" in up:
                continue
            dn = wintypes.DWORD(0)
            if self._cfg.CM_Locate_DevNodeW(ctypes.byref(dn), dev_id, 0) != 0:
                continue
            fraw, _ = self._cm_prop(dn, _KEY_FRIENDLY)
            draw, _ = self._cm_prop(dn, _KEY_DESC)
            fn = (fraw or draw or b"").decode("utf-16le", errors="ignore").rstrip("\x00")
            apple_usb.append((dev_id, fn or ("iPad" if "12AB" in up else "iPhone")))
        if not apple_usb:
            return []

        ios_out = []
        try:
            from pymobiledevice3 import usbmux  # type: ignore
            from pymobiledevice3.lockdown import create_using_usbmux  # type: ignore
            from pymobiledevice3.services.diagnostics import DiagnosticsService  # type: ignore
            for dev in usbmux.list_devices():
                if getattr(dev, "connection_type", "") != "USB":
                    continue
                try:
                    ld = create_using_usbmux(serial=dev.serial)
                    dname = ld.display_name or ld.product_type or "iPhone"
                    info = DiagnosticsService(ld).get_battery()
                    lvl = info.get("BatteryCurrentCapacity")
                    chg = bool(info.get("BatteryIsCharging") or info.get("ExternalConnected"))
                    ios_out.append({
                        "id": "ios:%s" % dev.serial,
                        "name": _short_device_name(dname),
                        "full_name": dname,
                        "level": int(lvl) if isinstance(lvl, (int, float)) else None,
                        "charging": chg,
                        "connected": True,
                        "transport": "CHG" if chg else "USB",
                        "priority": 1,
                    })
                except Exception:
                    pass
        except Exception:
            pass

        if ios_out:
            return ios_out

        out = []
        for idx, (dev_id, fn) in enumerate(apple_usb):
            out.append({
                "id": "ios_usb:%d" % idx,
                "name": _short_device_name(fn),
                "full_name": fn,
                "level": None,
                "charging": True,
                "connected": True,
                "transport": "USB",
                "priority": 2,
            })
        return out

    def poll(self, force=False, poll_interval=300.0) -> list:
        with self._lock:
            if force:
                self._kb_act.clear_device_cache()
            now = time.time()
            devices = []

            # Laptop/system battery excluded per user request (peripherals only)

            poll_hid_fn = self._poll_hid_dongles
            if getattr(poll_hid_fn, "__func__", None) is PeripheralBatteryMonitor._poll_hid_dongles:
                hid_devs, has_gmk81_24g, has_akko_24g = poll_hid_fn(
                    now, force=force, poll_interval=poll_interval
                )
            else:
                try:
                    hid_devs, has_gmk81_24g, has_akko_24g = poll_hid_fn(
                        now, force=force, poll_interval=poll_interval
                    )
                except TypeError:
                    hid_devs, has_gmk81_24g, has_akko_24g = poll_hid_fn(now)

            bt_devs = self._poll_bluetooth()
            xinput_devs = self._poll_xinput()
            apple_devs = self._poll_apple_usb()

            hid_active = [d for d in hid_devs if d.get("connected")]
            hid_names = {d["name"].lower() for d in hid_active}
            devices.extend(hid_active)

            bt_connected_names = set()

            for bd in bt_devs:
                nl = bd["name"].lower()
                if bd["connected"]:
                    if nl in hid_names:
                        continue
                    devices.append(bd)
                    bt_connected_names.add(nl)

            # Passive Raw Input activity cards for 2.4G keyboards (zero USB IO,
            # no phantom card when keyboard is off / inactive).
            kb_ttl = max(600.0, float(poll_interval or 300.0) * 2.0)
            if (
                has_akko_24g
                and self._kb_act.is_active("vid_25a7&pid_fa19", ttl_sec=kb_ttl)
                and "akko" not in bt_connected_names
                and "akko" not in hid_names
            ):
                devices.append({
                    "id": "hid_kb:25a7:fa19",
                    "name": "Akko",
                    "full_name": "Akko 2.4G Wireless Keyboard",
                    "level": None,
                    "charging": False,
                    "connected": True,
                    "transport": "2.4G",
                    "priority": 2,
                    "telemetry": "activity",
                })
            if (
                has_gmk81_24g
                and self._kb_act.is_active("vid_320f&pid_5088", ttl_sec=kb_ttl)
                and "gmk81" not in bt_connected_names
                and "gmk81" not in hid_names
            ):
                devices.append({
                    "id": "hid_kb:320f:5088",
                    "name": "GMK81",
                    "full_name": "Zuoya GMK81 2.4G Keyboard",
                    "level": None,
                    "charging": False,
                    "connected": True,
                    "transport": "2.4G",
                    "priority": 2,
                    "telemetry": "activity",
                })
            if (
                self._has_silentium_24g
                and self._kb_act.is_active("vid_25a7&pid_fa61", ttl_sec=kb_ttl)
                and "silentium" not in bt_connected_names
                and "silentium" not in hid_names
            ):
                devices.append({
                    "id": "hid_mouse:25a7:fa61",
                    "name": "Silentium",
                    "full_name": "HyperWork Silentium 2.4G Mouse",
                    "level": None,
                    "charging": False,
                    "connected": True,
                    "transport": "2.4G",
                    "priority": 2,
                    "telemetry": "activity",
                })

            for xd in xinput_devs:
                if xd["name"].lower() == "xbox" and "xbox" in bt_connected_names:
                    continue
                devices.append(xd)

            devices.extend(apple_devs)

            # Strictly filter only connected devices (connected is True)
            devices = [d for d in devices if d.get("connected") is True]

            devices.sort(key=lambda d: (d.get("priority", 9), 0 if d["level"] is not None else 1, d["name"]))
            return devices[:8]


# ---------------------------------------------------------------------------
# Quota helpers (OAuth + Gemini API -- reused directly from reference)
# ---------------------------------------------------------------------------

_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS = {}

_SLOTS_STAT_LOCK = threading.Lock()
_SLOTS_STAT_CACHE = {}
_T3_SETTINGS_LOCK = threading.Lock()
_T3_SETTINGS_CACHE = {}
_MANAGED_AGY_LOCK = threading.Lock()
_MANAGED_AGY_ACCOUNTS = {}

_T3_META_LOCK = threading.Lock()
_TOKEN_META_CACHE = {}
_T3_INSTANCE_INDEX_CACHE = {
    "root": None,
    "ts": 0.0,
    "by_hash": {},
    "by_legacy": {},
    "path_sigs": (),
}
_T3_INDEX_TTL_SEC = 1.0
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")


def _iter_t3_token_paths() -> list:
    """Return sorted paths to T3 Code Antigravity OAuth token files (shallow scan)."""
    paths = []
    if not os.path.isdir(T3_PROVIDERS_DIR):
        return paths
    try:
        prov_names = sorted(os.listdir(T3_PROVIDERS_DIR))
    except OSError:
        return paths
    for prov in prov_names:
        if not prov.startswith("antigravity"):
            continue
        prov_dir = os.path.join(T3_PROVIDERS_DIR, prov)
        if not os.path.isdir(prov_dir):
            continue
        try:
            sub_names = sorted(os.listdir(prov_dir))
        except OSError:
            continue
        for sub in sub_names:
            sub_dir = os.path.join(prov_dir, sub)
            for cand in (
                os.path.join(sub_dir, "antigravity-acp", "antigravity-oauth-token"),
                os.path.join(sub_dir, "antigravity-oauth-token"),
            ):
                if os.path.isfile(cand):
                    paths.append(cand)
    return paths


def _decode_jwt_payload(token: str) -> dict:
    """Decode unverified JWT payload JSON object using stdlib base64url."""
    if not isinstance(token, str) or "." not in token:
        return {}
    parts = token.split(".")
    if len(parts) < 2 or not parts[1]:
        return {}
    try:
        b64 = parts[1].encode("ascii")
        b64 += b"=" * ((4 - len(b64) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(b64).decode("utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _decode_jwt_email(id_token: str) -> str:
    """Extract email claim from an unverified JWT id_token payload."""
    payload = _decode_jwt_payload(id_token)
    em = payload.get("email") if isinstance(payload, dict) else ""
    return em.strip() if isinstance(em, str) else ""


_CODEX_RAM_LOCK = threading.Lock()
_CODEX_RAM_TOKENS = {}


def clear_codex_ram_tokens() -> None:
    with _CODEX_RAM_LOCK:
        _CODEX_RAM_TOKENS.clear()


def _codex_discovery_enabled() -> bool:
    if CODEX_AUTH_FILE != _DEFAULT_CODEX_AUTH_FILE or os.environ.get("CODEX_HOME", "").strip():
        return True
    if (
        SLOTS_FILE != _DEFAULT_SLOTS_FILE
        and VAULT_DIR != _DEFAULT_VAULT_DIR
        and T3_PROVIDERS_DIR != _DEFAULT_T3_PROVIDERS_DIR
    ):
        return False
    return True


def _claude_discovery_enabled() -> bool:
    if os.environ.get("CLAUDE_CONFIG_DIR", "").strip():
        return True
    if (
        SLOTS_FILE != _DEFAULT_SLOTS_FILE
        and VAULT_DIR != _DEFAULT_VAULT_DIR
        and T3_PROVIDERS_DIR != _DEFAULT_T3_PROVIDERS_DIR
    ):
        return False
    return True


def _opencode_discovery_enabled() -> bool:
    if OPENCODE_DB_FILE != _DEFAULT_OPENCODE_DB_FILE:
        return True
    if (
        SLOTS_FILE != _DEFAULT_SLOTS_FILE
        and VAULT_DIR != _DEFAULT_VAULT_DIR
        and T3_PROVIDERS_DIR != _DEFAULT_T3_PROVIDERS_DIR
    ):
        return False
    return True


def _open_opencode_ro(path: str):
    if not path or not os.path.isfile(path):
        return None
    try:
        uri = "file:%s?mode=ro" % urllib.request.pathname2url(os.path.abspath(path))
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        conn.execute("PRAGMA query_only = ON")
        return conn
    except Exception:
        return None


def _read_opencode_auth(path: str = None):
    fpath = path or OPENCODE_DB_FILE
    conn = _open_opencode_ro(fpath)
    if conn is None:
        return None
    try:
        cur = conn.cursor()
        row = cur.execute(
            "SELECT id, label, value, time_updated FROM credential "
            "WHERE integration_id = 'opencode' AND active = 1 "
            "ORDER BY time_updated DESC LIMIT 1"
        ).fetchone()
        if row is None:
            row = cur.execute(
                "SELECT id, label, value, time_updated FROM credential "
                "WHERE integration_id = 'opencode' "
                "ORDER BY time_updated DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        cred_id, row_label, raw_val, updated = row
        val = json.loads(raw_val) if isinstance(raw_val, str) else None
        if not isinstance(val, dict):
            return None
        cred_type = str(val.get("type") or "").strip().lower()
        if cred_type == "oauth":
            token = _quota_token_string(val.get("access"))
        else:
            token = _quota_token_string(val.get("key") or val.get("access"))
        if not token:
            return None
        meta = val.get("metadata") if isinstance(val.get("metadata"), dict) else {}
        server = str(meta.get("server") or _OPENCODE_DEFAULT_CONSOLE).strip().rstrip("/")
        if not server.startswith("https://"):
            server = _OPENCODE_DEFAULT_CONSOLE
        org_id = str(meta.get("orgID") or "").strip()
        email = str(meta.get("email") or row_label or "").strip()
        return {
            "type": cred_type or "oauth",
            "token": token,
            "server": server,
            "org_id": org_id,
            "email": email,
            "cred_sig": (str(cred_id or ""), int(updated or 0), org_id, email),
            "path": fpath,
        }
    except Exception:
        return None
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _opencode_cred_sig(path: str):
    auth = _read_opencode_auth(path)
    return auth["cred_sig"] if auth else None


def _is_opencode_rate_limit_error(err_obj) -> bool:
    if not err_obj:
        return False
    text = json.dumps(err_obj, ensure_ascii=True).lower() if not isinstance(err_obj, str) else err_obj.lower()
    return any(
        needle in text
        for needle in ("freeusagelimit", "rate_limit", "rate limit", "usage limit", "429", "too many requests")
    )


def _read_opencode_local_usage(path: str = None) -> dict:
    fpath = path or OPENCODE_DB_FILE
    out = {
        "steps_24h": 0,
        "tokens_24h": 0,
        "cost_24h": 0.0,
        "steps_7d": 0,
        "tokens_7d": 0,
        "cost_7d": 0.0,
        "limited": False,
        "last_limit_ms": 0,
    }
    conn = _open_opencode_ro(fpath)
    if conn is None:
        return out
    try:
        now_ms = int(time.time() * 1000)
        since_7d = now_ms - 7 * 86400 * 1000
        since_24h = now_ms - 86400 * 1000
        since_rl = now_ms - _OPENCODE_RATE_LIMIT_WINDOW_MS
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT time_created, data FROM session_message "
            "WHERE type = 'assistant' AND time_created >= ? "
            "ORDER BY time_created ASC",
            (since_7d,),
        ).fetchall()
        last_ok_ms = 0
        last_rl_ms = 0
        for tc, raw in rows:
            try:
                tc_ms = int(tc or 0)
                d = json.loads(raw) if isinstance(raw, str) else None
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            tok = d.get("tokens") if isinstance(d.get("tokens"), dict) else {}
            cache = tok.get("cache") if isinstance(tok.get("cache"), dict) else {}
            total_tok = (
                int(tok.get("input") or 0)
                + int(tok.get("output") or 0)
                + int(tok.get("reasoning") or 0)
                + int(cache.get("read") or 0)
                + int(cache.get("write") or 0)
            )
            cost_val = float(d.get("cost") or 0.0)
            out["steps_7d"] += 1
            out["tokens_7d"] += max(0, total_tok)
            out["cost_7d"] += max(0.0, cost_val)
            if tc_ms >= since_24h:
                out["steps_24h"] += 1
                out["tokens_24h"] += max(0, total_tok)
                out["cost_24h"] += max(0.0, cost_val)
            err_obj = d.get("error")
            if err_obj and tc_ms >= since_rl and _is_opencode_rate_limit_error(err_obj):
                last_rl_ms = max(last_rl_ms, tc_ms)
            elif not err_obj and (total_tok > 0 or d.get("finish")):
                last_ok_ms = max(last_ok_ms, tc_ms)
        if last_rl_ms > 0 and last_rl_ms >= last_ok_ms:
            out["limited"] = True
            out["last_limit_ms"] = last_rl_ms
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return out


def fmt_tokens_short(n) -> str:
    try:
        v = int(n or 0)
    except (TypeError, ValueError):
        v = 0
    if v < 0:
        v = 0
    if v >= 1_000_000:
        return "%.1fM" % (v / 1_000_000.0)
    if v >= 10_000:
        return "%dK" % int(round(v / 1000.0))
    if v >= 1_000:
        return "%.1fK" % (v / 1000.0)
    return str(v)


def _standalone_agy_discovery_enabled() -> bool:
    if GEMINI_DIR != _DEFAULT_GEMINI_DIR:
        return True
    if (
        SLOTS_FILE != _DEFAULT_SLOTS_FILE
        and VAULT_DIR != _DEFAULT_VAULT_DIR
        and T3_PROVIDERS_DIR != _DEFAULT_T3_PROVIDERS_DIR
    ):
        return False
    return True


def _standalone_agy_oauth_paths() -> list:
    return [
        os.path.join(ANTIGRAVITY_DIR, "oauth_creds.json"),
        os.path.join(GEMINI_DIR, "oauth_creds.json"),
        os.path.join(GEMINI_DIR, "antigravity-cli", "oauth_creds.json"),
    ]


def _read_codex_auth(path=None):
    """Strictly read-only parser for Codex CLI auth.json."""
    fpath = path or CODEX_AUTH_FILE
    if not fpath or not isinstance(fpath, str) or not os.path.isfile(fpath):
        return None
    d = _read_quota_json(fpath)
    if not isinstance(d, dict):
        return None

    auth_mode = str(d.get("auth_mode") or "").strip().lower()
    tokens = d.get("tokens")
    if not isinstance(tokens, dict):
        tokens = {}

    access_token = _quota_token_string(tokens.get("access_token"))
    refresh_token = _quota_token_string(tokens.get("refresh_token"))
    if not access_token and not refresh_token:
        return None
    if auth_mode and auth_mode != "chatgpt":
        return None

    id_token = str(tokens.get("id_token") or "").strip()
    id_payload = _decode_jwt_payload(id_token)
    at_payload = _decode_jwt_payload(access_token)

    email = ""
    for cand_em in (id_payload.get("email"), d.get("email"), tokens.get("email")):
        if isinstance(cand_em, str) and cand_em.strip():
            email = cand_em.strip()
            break

    exp = None
    raw_exp = at_payload.get("exp")
    if isinstance(raw_exp, (int, float)):
        exp = float(raw_exp)

    auth_claims = id_payload.get("https://api.openai.com/auth")
    if not isinstance(auth_claims, dict):
        auth_claims = {}
    account_id = str(
        tokens.get("account_id")
        or auth_claims.get("chatgpt_account_id")
        or ""
    ).strip()

    prov = tokens.get("oauth_provenance")
    if not isinstance(prov, dict):
        prov = d.get("oauth_provenance")
    if not isinstance(prov, dict):
        prov = {}
    client_id = str(
        prov.get("client_id")
        or at_payload.get("client_id")
        or _CODEX_DEFAULT_CLIENT_ID
    ).strip() or _CODEX_DEFAULT_CLIENT_ID

    return {
        "auth_mode": auth_mode or "chatgpt",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "email": email,
        "exp": exp,
        "account_id": account_id,
        "client_id": client_id,
        "path": fpath,
    }


def _extract_token_meta(fpath: str, fallback_email: str = "") -> tuple:
    """Read (email, has_refresh_token, mtime_ns) from a vault or T3 token JSON file."""
    try:
        mtime_ns = os.stat(fpath).st_mtime_ns
    except OSError:
        return fallback_email.strip(), False, -1
    d = _read_quota_json(fpath)
    if not isinstance(d, dict):
        return fallback_email.strip(), False, mtime_ns
    tok = d.get("token")
    if not isinstance(tok, dict):
        tok = d if ("refresh_token" in d or "access_token" in d or "id_token" in d) else {}
    has_rt = bool(tok.get("refresh_token"))
    em = (
        d.get("id_token_email")
        or tok.get("id_token_email")
        or tok.get("email")
        or d.get("email")
        or _decode_jwt_email(tok.get("id_token", ""))
        or fallback_email
        or ""
    )
    if not isinstance(em, str):
        em = ""
    em = em.strip()
    if not em:
        base = os.path.basename(fpath)
        if base.endswith(".dat") and "@" in base:
            em = base[:-4].strip()
    return em, has_rt, mtime_ns


def _extract_token_meta_cached(fpath: str, fallback_email: str = "") -> tuple:
    """Cache metadata for the current file, including atomic replacements."""
    norm = os.path.normcase(os.path.abspath(fpath))
    sig = _quota_file_sig(fpath)
    if sig is None:
        with _T3_META_LOCK:
            _TOKEN_META_CACHE.pop(norm, None)
        return fallback_email.strip(), False, -1

    with _T3_META_LOCK:
        cached = _TOKEN_META_CACHE.get(norm)
        if cached is not None and cached[0] == sig:
            return (cached[1] or fallback_email.strip()), cached[2], sig[0]

    em, has_rt, actual_mtime = _extract_token_meta(fpath, "")
    if actual_mtime >= 0 and _quota_file_sig(fpath) == sig:
        with _T3_META_LOCK:
            if len(_TOKEN_META_CACHE) > 256:
                _TOKEN_META_CACHE.clear()
            _TOKEN_META_CACHE[norm] = (sig, em, has_rt)
    return (em or fallback_email.strip()), has_rt, actual_mtime


def _split_t3_token_rel(fpath: str) -> tuple:
    """Extract (provider_dir_name, profile_or_hash_dir_name) from a T3 token path."""
    parent = os.path.dirname(fpath)
    sub_dir = os.path.dirname(parent) if os.path.basename(parent) == "antigravity-acp" else parent
    return os.path.basename(os.path.dirname(sub_dir)), os.path.basename(sub_dir)


def _is_sha256_hex(val: str) -> bool:
    return len(val) == 64 and all(ch in _HEX_CHARS for ch in val)


def _quota_file_sig(path):
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size, st.st_ctime_ns, st.st_ino)
    except (OSError, ValueError):
        return None


def _read_quota_json(path, limit=1024 * 1024):
    try:
        with open(path, "rb") as file:
            raw = file.read(limit + 1)
        if len(raw) <= limit:
            return json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _quota_token_string(value):
    if isinstance(value, str) and "\r" not in value and "\n" not in value:
        return value.strip()
    return ""


def _t3_quota_settings():
    """Return a stable settings snapshot, or None before T3 settings are available."""
    path = os.path.join(os.path.dirname(T3_PROVIDERS_DIR), "settings.json")
    with _T3_SETTINGS_LOCK:
        sig = _quota_file_sig(path)
        old_sig, previous = _T3_SETTINGS_CACHE.get(path, (None, None))
        if sig == old_sig:
            return previous
        data = _read_quota_json(path) if sig else None
        instances = data.get("providerInstances") if isinstance(data, dict) else None
        if not isinstance(instances, dict) or _quota_file_sig(path) != sig:
            return previous
        supported = {}
        for name, entry in instances.items():
            if not isinstance(entry, dict) or entry.get("driver") not in ("antigravity", "codex", "claudeAgent", "opencode"):
                continue
            config = _instance_config(entry)
            provider = {key: entry[key] for key in ("driver", "enabled", "displayName") if key in entry}
            provider["config"] = {
                key: config[key] for key in ("enabled", "setupMode", "homePath", "shadowHomePath")
                if key in config
            }
            environment = entry.get("environment")
            if isinstance(environment, list):
                provider["environment"] = [
                    {"name": variable["name"], "value": variable.get("value") if not variable.get("sensitive") else None}
                    for variable in environment
                    if isinstance(variable, dict) and str(variable.get("name")).upper() in ("CODEX_HOME", "CLAUDE_CONFIG_DIR")
                ]
            supported[name] = provider
        _T3_SETTINGS_CACHE[path] = (sig, supported)
        return supported


def _instance_config(instance):
    config = instance.get("config")
    return config if isinstance(config, dict) else {}


def _instance_enabled(instance, driver):
    config = _instance_config(instance)
    flags = [item["enabled"] for item in (instance, config) if "enabled" in item]
    if any(type(flag) is not bool for flag in flags):
        return False
    return all(flags) if flags else driver != "antigravity"


def _instance_alias(instance, fallback):
    name = instance.get("displayName")
    if isinstance(name, str):
        name = " ".join(name.split())
        if name and "@" not in name:
            return name[:80]
    return fallback


def _instance_auth_path(instance, driver):
    config = _instance_config(instance)
    if driver == "opencode":
        home = config.get("homePath", "")
        if not isinstance(home, str):
            return None
        if not home.strip():
            return OPENCODE_DB_FILE
        home = os.path.expanduser(home.strip())
        if not os.path.isabs(home) or home.startswith(("//", "\\\\")) or "\0" in home:
            return None
        if os.name == "nt" and not re.fullmatch(r"[A-Za-z]:", os.path.splitdrive(home)[0]):
            return None
        return home if home.lower().endswith(".db") else os.path.join(home, "opencode.db")
    is_codex = driver == "codex"
    if is_codex and config.get("setupMode") == "managed":
        return None
    env_name = "CODEX_HOME" if is_codex else "CLAUDE_CONFIG_DIR"
    home = os.environ.get(env_name, "")
    environment = instance.get("environment")
    if isinstance(environment, list):
        for entry in environment:
            if str(entry.get("name")).upper() == env_name:
                home = entry.get("value")
    fields = ("homePath", "shadowHomePath") if is_codex else ("homePath",)
    for field in fields:
        value = config.get(field, "")
        if not isinstance(value, str):
            return None
        if value.strip():
            home = value
    if not isinstance(home, str):
        return None
    if not home.strip():
        return CODEX_AUTH_FILE if is_codex else os.path.expanduser("~/.claude/.credentials.json")
    home = os.path.expanduser(home.strip())
    if not os.path.isabs(home) or home.startswith(("//", "\\\\")) or "\0" in home:
        return None
    if os.name == "nt" and not re.fullmatch(r"[A-Za-z]:", os.path.splitdrive(home)[0]):
        return None
    path = os.path.join(home, "auth.json" if is_codex else ".credentials.json")
    if is_codex and config.get("shadowHomePath") and os.path.islink(path):
        return None
    return path


def _configured_cli_paths(instances):
    if instances is None:
        codex_home = os.environ.get("CODEX_HOME", "").strip()
        codex_cand = os.path.join(os.path.expanduser(codex_home), "auth.json") if codex_home else ""
        if codex_cand and os.path.isfile(codex_cand):
            yield None, "codex", {}, codex_cand
        elif _codex_discovery_enabled():
            if codex_cand and not os.path.isfile(CODEX_AUTH_FILE):
                yield None, "codex", {}, codex_cand
            else:
                yield None, "codex", {}, CODEX_AUTH_FILE

        claude_dir = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
        claude_default = os.path.expanduser("~/.claude/.credentials.json")
        claude_cand = os.path.join(os.path.expanduser(claude_dir), ".credentials.json") if claude_dir else ""
        if claude_cand and os.path.isfile(claude_cand):
            yield None, "claudeAgent", {}, claude_cand
        elif _claude_discovery_enabled():
            if claude_cand and not os.path.isfile(claude_default):
                yield None, "claudeAgent", {}, claude_cand
            else:
                yield None, "claudeAgent", {}, claude_default

        if _opencode_discovery_enabled() and os.path.isfile(OPENCODE_DB_FILE):
            yield None, "opencode", {}, OPENCODE_DB_FILE
        return
    for instance_id, instance in instances.items():
        if not isinstance(instance, dict):
            continue
        driver = instance.get("driver")
        if driver in ("codex", "claudeAgent", "opencode") and _instance_enabled(instance, driver):
            path = _instance_auth_path(instance, driver)
            if path:
                yield instance_id, driver, instance, path


def _read_claude_access_token(path):
    data = _read_quota_json(path)
    oauth = data.get("claudeAiOauth") if isinstance(data, dict) else None
    token = oauth.get("accessToken") if isinstance(oauth, dict) else None
    return _quota_token_string(token)


def _discover_cli_accounts(instances):
    for instance_id, driver, config, path in _configured_cli_paths(instances):
        cred_sig = None
        if driver == "codex":
            auth = _read_codex_auth(path)
            if not auth:
                continue
            email = auth["email"]
        elif driver == "opencode":
            auth = _read_opencode_auth(path)
            if not auth:
                continue
            email = auth["email"]
            cred_sig = auth["cred_sig"]
        else:
            if not _read_claude_access_token(path):
                continue
            email = ""
        label = instance_id if instance_id is not None else driver
        item = {
            "provider": driver.lower(),
            "instance_id": instance_id,
            "label": label,
            "short_label": _instance_alias(config, label),
            "slot_num": None,
            "email": email,
            "path": path,
        }
        if cred_sig is not None:
            item["credential_sig"] = cred_sig
        yield item


def _managed_antigravity_accounts(instances, t3_entries, vault_by_email):
    """Link AGY tokens to T3 IDs and keep their vault copies out of standalone discovery."""
    configured = {
        name: entry for name, entry in instances.items()
        if isinstance(entry, dict) and entry.get("driver") == "antigravity"
    }
    hashes = {hashlib.sha256(name.encode("utf-8", errors="surrogatepass")).hexdigest(): name
              for name in configured}
    by_instance = {}
    observed_emails = set()
    for path, email, has_refresh, mtime in t3_entries:
        provider_dir, profile = _split_t3_token_rel(path)
        if _is_sha256_hex(profile):
            instance_id = hashes.get(profile.lower())
        else:
            instance_id = profile if profile in configured else provider_dir
        if email:
            observed_emails.add(email.lower())
        if instance_id in configured and email and has_refresh:
            by_instance.setdefault(instance_id, []).append((path, email, mtime))

    with _MANAGED_AGY_LOCK:
        last_emails, known_emails = _MANAGED_AGY_ACCOUNTS.setdefault(T3_PROVIDERS_DIR, ({}, set()))
        # An exact instance hash takes precedence over older profile layouts.
        for instance_id, entries in by_instance.items():
            exact = [item for item in entries if _is_sha256_hex(_split_t3_token_rel(item[0])[1])]
            if exact:
                by_instance[instance_id] = exact
        for instance_id, entries in by_instance.items():
            if len({email.lower() for _, email, _ in entries}) == 1:
                last_emails[instance_id] = entries[0][1]
        known_emails.update(observed_emails)
        managed_emails = known_emails.copy()
        fallback_emails = last_emails.copy()

    accounts = []
    for instance_id, entry in configured.items():
        if not _instance_enabled(entry, "antigravity"):
            continue
        candidates = by_instance.get(instance_id, [])
        if len({email.lower() for _, email, _ in candidates}) > 1:
            continue
        email = candidates[0][1] if candidates else fallback_emails.get(instance_id, "")
        vault = vault_by_email.get(email.lower())
        if vault:
            candidates = [*candidates, (vault[0], email, vault[1])]
        if not candidates:
            continue
        path, email, _ = max(candidates, key=lambda candidate: candidate[2])
        match = re.fullmatch(r"antigravity[_-]([1-9][0-9]{0,8})", instance_id)
        slot_num = 1 if instance_id == "antigravity" else int(match[1]) if match else None
        label = f"agy{slot_num}" if slot_num else instance_id
        accounts.append({
            "provider": "antigravity",
            "instance_id": instance_id,
            "label": instance_id,
            "short_label": _instance_alias(entry, label),
            "slot_num": slot_num,
            "email": email,
            "path": path,
        })
    return accounts, managed_emails


def _build_t3_instance_index() -> tuple:
    paths = _iter_t3_token_paths()
    by_hash = {}
    by_legacy = {}
    path_sigs = []
    for fpath in paths:
        em, _has_rt, mtime_ns = _extract_token_meta_cached(fpath)
        path_sigs.append((fpath, _quota_file_sig(fpath)))
        if not em:
            continue
        em_low = em.lower()
        prov_name, sub_name = _split_t3_token_rel(fpath)
        if _is_sha256_hex(sub_name):
            by_hash.setdefault(sub_name.lower(), set()).add(em_low)
        else:
            if prov_name:
                by_legacy.setdefault(prov_name, set()).add(em_low)
            if sub_name:
                by_legacy.setdefault(sub_name, set()).add(em_low)
    return by_hash, by_legacy, tuple(path_sigs)


def _get_t3_instance_index() -> tuple:
    now_mono = time.monotonic()
    root = T3_PROVIDERS_DIR
    with _T3_META_LOCK:
        cache = _T3_INSTANCE_INDEX_CACHE
        if cache["root"] == root and (now_mono - cache["ts"]) < _T3_INDEX_TTL_SEC:
            if all(_quota_file_sig(path) == sig for path, sig in cache["path_sigs"]):
                return cache["by_hash"], cache["by_legacy"]

    by_hash, by_legacy, path_sigs = _build_t3_instance_index()
    with _T3_META_LOCK:
        _T3_INSTANCE_INDEX_CACHE["root"] = root
        _T3_INSTANCE_INDEX_CACHE["ts"] = time.monotonic()
        _T3_INSTANCE_INDEX_CACHE["by_hash"] = by_hash
        _T3_INSTANCE_INDEX_CACHE["by_legacy"] = by_legacy
        _T3_INSTANCE_INDEX_CACHE["path_sigs"] = path_sigs
    return by_hash, by_legacy


def resolve_t3_instance_emails(instance_ids) -> set:
    """Resolve T3 provider_instance_id values to lowercased account emails."""
    if not instance_ids:
        return set()
    ids = []
    for raw in instance_ids:
        if raw is None:
            continue
        inst_id = str(raw).strip()
        if inst_id:
            ids.append(inst_id)
    if not ids:
        return set()

    instances = _t3_quota_settings()
    if instances is not None:
        return {
            acc["email"].lower() for acc in discover_all_accounts()
            if acc.get("instance_id") in ids and acc.get("email")
        }

    by_hash, by_legacy = _get_t3_instance_index()
    emails = set()
    for inst_id in ids:
        if inst_id.lower() == "codex":
            cdx = _read_codex_auth()
            if cdx and cdx.get("email"):
                emails.add(cdx["email"].lower())
            continue
        if inst_id.lower() == "opencode":
            oc = _read_opencode_auth()
            if oc and oc.get("email"):
                emails.add(oc["email"].lower())
            continue
        h = hashlib.sha256(inst_id.encode("utf-8")).hexdigest().lower()
        matched = by_hash.get(h)
        if matched:
            emails.update(matched)
            continue
        legacy_matched = by_legacy.get(inst_id)
        if legacy_matched:
            emails.update(legacy_matched)
    return emails


def get_t3_token_mtimes() -> dict:
    """Return {email_lower: max_mtime_ns} across T3 token files and VAULT_DIR."""
    out = {}
    for fpath in _iter_t3_token_paths():
        em, has_rt, mtime_ns = _extract_token_meta_cached(fpath)
        if em and has_rt and mtime_ns >= 0:
            key = em.lower()
            if mtime_ns > out.get(key, -1):
                out[key] = mtime_ns

    if os.path.isdir(VAULT_DIR):
        try:
            with os.scandir(VAULT_DIR) as it:
                for entry in it:
                    if not entry.name.endswith(".dat"):
                        continue
                    try:
                        if not entry.is_file():
                            continue
                    except OSError:
                        continue
                    em, has_rt, mtime_ns = _extract_token_meta_cached(entry.path)
                    if em and has_rt and mtime_ns >= 0:
                        key = em.lower()
                        if mtime_ns > out.get(key, -1):
                            out[key] = mtime_ns
        except OSError:
            pass

    for account in _discover_cli_accounts(_t3_quota_settings()):
        sig = _quota_file_sig(account["path"])
        if sig is not None:
            key = (account.get("email") or account["label"]).lower()
            out[key] = max(sig[0], out.get(key, -1))
    return out


def _get_path_lock(fpath: str) -> threading.Lock:
    norm = os.path.normcase(os.path.abspath(fpath))
    with _PATH_LOCKS_GUARD:
        lk = _PATH_LOCKS.get(norm)
        if lk is None:
            lk = threading.Lock()
            _PATH_LOCKS[norm] = lk
        return lk


def _atomic_write_json_internal(fpath, obj):
    if os.path.islink(fpath):
        raise ValueError("symlink_target_rejected")
    parent = os.path.dirname(os.path.abspath(fpath)) or "."
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent,
            prefix=".nochi_",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp = f.name
            json.dump(obj, f, indent=2)
        os.replace(tmp, fpath)
    except Exception:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def _get_valid_token_from_file(fpath, fallback_email="", timeout=8.0):
    if not fpath or not isinstance(fpath, str):
        return None, fallback_email, "missing token path"
    lock = _get_path_lock(os.path.normcase(os.path.abspath(fpath)))
    with lock:
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, RecursionError):
            return None, fallback_email, "Token file unavailable"

        tok = d.get("token") if isinstance(d, dict) else None
        if not isinstance(tok, dict):
            if isinstance(d, dict) and ("refresh_token" in d or "access_token" in d):
                tok = d
            else:
                return None, fallback_email, "Invalid token file"
        access_token = tok.get("access_token")
        refresh_token = tok.get("refresh_token")
        email = (
            d.get("id_token_email")
            or tok.get("id_token_email")
            or tok.get("email")
            or d.get("email")
            or _decode_jwt_email(tok.get("id_token", ""))
            or fallback_email
        )
        exp_str = tok.get("expiry")
        exp_ms = tok.get("expiry_date")

        needs_refresh = not access_token
        if access_token and exp_str:
            try:
                exp_dt = datetime.fromisoformat(str(exp_str))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if (exp_dt - datetime.now(timezone.utc)).total_seconds() < 300:
                    needs_refresh = True
            except Exception:
                pass
        elif access_token and isinstance(exp_ms, (int, float)) and exp_ms > 0:
            try:
                exp_dt = datetime.fromtimestamp(float(exp_ms) / 1000.0, tz=timezone.utc)
                if (exp_dt - datetime.now(timezone.utc)).total_seconds() < 300:
                    needs_refresh = True
            except Exception:
                pass

        if needs_refresh and refresh_token:
            cid, csec = (_CLIENT_ID, _CLIENT_SECRET)
            if not (cid and csec):
                cid, csec = _load_oauth_client_config()
            if not (cid and csec):
                if not access_token:
                    return None, email, "OAuth client config missing"
            else:
                try:
                    req_data = urllib.parse.urlencode({
                        "client_id": cid,
                        "client_secret": csec,
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    }).encode("utf-8")
                    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=req_data)
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        res = _read_json_response(resp)
                    new_at = res.get("access_token")
                    if new_at:
                        access_token = new_at
                        tok["access_token"] = new_at
                        if "refresh_token" in res:
                            tok["refresh_token"] = res["refresh_token"]
                        expires_in = res.get("expires_in", 3600)
                        tok["expiry"] = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
                        try:
                            _atomic_write_json_internal(fpath, d)
                        except Exception:
                            pass
                except Exception:
                    if not access_token:
                        return None, email, "OAuth refresh failed"

        return access_token, email, "OK"


def check_accounts_changed() -> bool:
    try:
        vault_files = sorted(os.path.join(VAULT_DIR, f) for f in os.listdir(VAULT_DIR) if f.endswith(".dat"))
    except OSError:
        vault_files = []
    instances = _t3_quota_settings()
    cli_entries = list(_configured_cli_paths(instances))
    cli_files = sorted({path for _, drv, _, path in cli_entries if drv != "opencode"})
    oc_files = sorted({path for _, drv, _, path in cli_entries if drv == "opencode"})
    extra_agy = _standalone_agy_oauth_paths() if (not vault_files and _standalone_agy_discovery_enabled()) else []
    paths = [SLOTS_FILE, *vault_files, *_iter_t3_token_paths(), *extra_agy, *cli_files]
    snapshot = (
        instances,
        tuple((path, _quota_file_sig(path)) for path in paths),
        tuple((path, _opencode_cred_sig(path)) for path in oc_files),
    )

    with _SLOTS_STAT_LOCK:
        if snapshot == _SLOTS_STAT_CACHE.get("snapshot"):
            return False
        _SLOTS_STAT_CACHE["snapshot"] = snapshot
        return True


def discover_all_accounts() -> list:
    instances = _t3_quota_settings()
    accounts = []
    seen_emails = set()
    used_nums = set()
    next_free = 1

    def _alloc_free():
        nonlocal next_free
        while next_free in used_nums:
            next_free += 1
        return next_free

    def _vault_sort_key(fname):
        stem = fname[:-4]
        if stem.startswith("slot_") and stem[5:].isdigit():
            return (0, int(stem[5:]), fname)
        return (1, 0, fname)

    vault_entries = []
    vault_by_email = {}
    vault_by_path = {}
    if os.path.exists(VAULT_DIR):
        try:
            dat_files = [f for f in sorted(os.listdir(VAULT_DIR)) if f.endswith(".dat")]
        except OSError:
            dat_files = []
        for fname in sorted(dat_files, key=_vault_sort_key):
            fpath = os.path.join(VAULT_DIR, fname)
            em, has_rt, mtime_ns = _extract_token_meta_cached(fpath)
            vault_entries.append((fname, fpath, em, has_rt, mtime_ns))
            vault_by_path[os.path.normcase(os.path.abspath(fpath))] = (em, has_rt, mtime_ns)
            if em and has_rt:
                key_em = em.lower()
                prev = vault_by_email.get(key_em)
                if prev is None or mtime_ns > prev[1]:
                    vault_by_email[key_em] = (fpath, mtime_ns)

    t3_entries = []
    t3_by_email = {}
    for fpath in _iter_t3_token_paths():
        em, has_rt, mtime_ns = _extract_token_meta_cached(fpath)
        t3_entries.append((fpath, em, has_rt, mtime_ns))
    # Prefer newest token if multiple T3 profiles exist for the same email.
    t3_entries.sort(key=lambda item: (-item[3], item[0]))
    for fpath, em, has_rt, mtime_ns in t3_entries:
        if em and has_rt:
            key_em = em.lower()
            if key_em not in t3_by_email:
                t3_by_email[key_em] = (fpath, mtime_ns)

    if instances is not None:
        managed, managed_emails = _managed_antigravity_accounts(instances, t3_entries, vault_by_email)
        accounts.extend(managed)
        seen_emails.update(managed_emails)
        used_nums.update(acc["slot_num"] for acc in managed if acc["slot_num"] is not None)
        t3_entries = []
        t3_by_email = {}

    if os.path.exists(SLOTS_FILE):
        try:
            with open(SLOTS_FILE, "r", encoding="utf-8") as f:
                slots = json.load(f)
            if isinstance(slots, dict):
                sorted_keys = sorted(
                    slots.keys(),
                    key=lambda x: (0, int(x), len(str(x)), str(x)) if str(x).isdigit() else (1, 0, 0, str(x)),
                )
                for k in sorted_keys:
                    raw_val = slots.get(k)
                    em = raw_val.strip() if isinstance(raw_val, str) else ""
                    if not em or em.lower() in seen_emails or any(c in em for c in "/\\:\0"):
                        continue
                    if any(c in str(k) for c in "/\\:\0"):
                        continue
                    f_em = os.path.join(VAULT_DIR, "%s.dat" % em)
                    f_sl = os.path.join(VAULT_DIR, "slot_%s.dat" % k)
                    vault_match = vault_by_email.get(em.lower())
                    t3_match = t3_by_email.get(em.lower())

                    candidates = []
                    for prio, cand_path in ((3, f_em), (2, f_sl)):
                        if os.path.exists(cand_path):
                            norm_c = os.path.normcase(os.path.abspath(cand_path))
                            meta_c = vault_by_path.get(norm_c)
                            if meta_c is None:
                                meta_c = _extract_token_meta_cached(cand_path, em)
                            cand_em, cand_has_rt, cand_mt = meta_c
                            if cand_has_rt and cand_mt >= 0 and (not cand_em or cand_em.lower() == em.lower()):
                                candidates.append((cand_mt, prio, cand_path))
                    if vault_match is not None:
                        candidates.append((vault_match[1], 1, vault_match[0]))
                    if t3_match is not None:
                        candidates.append((t3_match[1], 0, t3_match[0]))

                    if candidates:
                        # Prefer newest valid OAuth token (larger mtime_ns); tie-break by legacy priority.
                        _, _, fpath = max(candidates, key=lambda item: (item[0], item[1]))
                    elif os.path.exists(f_em):
                        fpath = f_em
                    elif os.path.exists(f_sl):
                        fpath = f_sl
                    else:
                        fpath = None
                    if fpath:
                        if str(k).isdigit():
                            cand = int(k)
                            if cand > 0 and cand not in used_nums:
                                slot_int = cand
                            else:
                                slot_int = _alloc_free()
                            label = "#%d" % slot_int
                        else:
                            slot_int = _alloc_free()
                            label = "#%s" % k
                        used_nums.add(slot_int)
                        accounts.append({
                            "label": label,
                            "slot_num": slot_int,
                            "short_label": "agy%d" % slot_int,
                            "email": em,
                            "path": fpath,
                        })
                        seen_emails.add(em.lower())
        except Exception:
            pass

    for fname, fpath, em, has_rt, _mtime_ns in vault_entries:
        if em and em.lower() not in seen_emails and has_rt:
            stem = fname[:-4]
            if stem.startswith("slot_") and stem[5:].isdigit():
                cand = int(stem[5:])
                slot_int = cand if (cand > 0 and cand not in used_nums) else _alloc_free()
            else:
                slot_int = _alloc_free()
            used_nums.add(slot_int)
            accounts.append({
                "label": "#%d" % slot_int,
                "slot_num": slot_int,
                "short_label": "agy%d" % slot_int,
                "email": em,
                "path": fpath,
            })
            seen_emails.add(em.lower())

    for fpath, em, has_rt, _mtime_ns in t3_entries:
        if em and em.lower() not in seen_emails and has_rt:
            slot_int = _alloc_free()
            used_nums.add(slot_int)
            accounts.append({
                "label": "#%d" % slot_int,
                "slot_num": slot_int,
                "short_label": "agy%d" % slot_int,
                "email": em,
                "path": fpath,
            })
            seen_emails.add(em.lower())

    if not accounts and not vault_entries and _standalone_agy_discovery_enabled():
        seen_no_email = False
        for fpath in _standalone_agy_oauth_paths():
            if not os.path.isfile(fpath):
                continue
            em, has_rt, mtime_ns = _extract_token_meta_cached(fpath)
            if mtime_ns < 0:
                continue
            if not has_rt:
                raw_d = _read_quota_json(fpath)
                tok_d = raw_d.get("token") if isinstance(raw_d, dict) and isinstance(raw_d.get("token"), dict) else raw_d
                if not isinstance(tok_d, dict) or not (tok_d.get("refresh_token") or tok_d.get("access_token")):
                    continue
            em_low = em.lower() if em else ""
            if em_low:
                if em_low in seen_emails:
                    continue
                seen_emails.add(em_low)
            else:
                if seen_no_email:
                    continue
                seen_no_email = True
            slot_int = _alloc_free()
            used_nums.add(slot_int)
            accounts.append({
                "provider": "antigravity",
                "label": "Antigravity" if slot_int == 1 else ("Antigravity #%d" % slot_int),
                "slot_num": slot_int,
                "short_label": "agy%d" % slot_int,
                "email": em,
                "path": fpath,
            })

    accounts.sort(key=lambda a: (a["slot_num"] is None, a["slot_num"] or 0, a["label"]))
    accounts.extend(_discover_cli_accounts(instances))
    for account in accounts:
        if "credential_sig" not in account:
            account["credential_sig"] = _quota_file_sig(account["path"])
    return accounts


def _acc_identity(acc_info: dict, email_override=None) -> dict:
    label = acc_info.get("label", "")
    slot_num = acc_info.get("slot_num")
    short_label = acc_info.get("short_label")
    if short_label is None:
        short_label = ("agy%s" % slot_num) if slot_num is not None else label
    email = acc_info.get("email", "") if email_override is None else email_override
    provider = str(acc_info.get("provider") or "antigravity")
    identity = {
        "provider": provider,
        "label": label,
        "slot_num": slot_num,
        "short_label": short_label,
        "email": email,
    }
    if acc_info.get("instance_id") is not None:
        identity["instance_id"] = acc_info["instance_id"]
        identity["source_account"] = (
            str(acc_info.get("email") or "").lower()
            or (acc_info.get("path"), acc_info.get("credential_sig"))
        )
    return identity


_DAILY_QUOTA_SUMMARY_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"
_DAILY_LOAD_CODE_ASSIST_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist"
_AICODE_QUOTA_URL = "https://aicode.googleapis.com/v1alpha:fetchQuotaStatus"
_UA_ANTIGRAVITY_HUB = "antigravity/hub/2.24.0 (aidev_client; os_type=win32; arch=x64; cl=963137146)"
_DAILY_PROJECT_LOCK = threading.Lock()
_DAILY_PROJECT_CACHE = {}

_QUOTA_BUCKET_MAP = {
    "gemini-weekly": ("gem_w", "gem_rst"),
    "gemini-5h": ("gem_5h", "gem_5h_rst"),
    "3p-weekly": ("cl_w", "cl_rst"),
    "3p-5h": ("cl_5h", "cl_5h_rst"),
}
_QUOTA_BUCKET_PAIRS = (
    ("gem_w", "gem_rst"),
    ("gem_5h", "gem_5h_rst"),
    ("cl_w", "cl_rst"),
    ("cl_5h", "cl_5h_rst"),
)
_QUOTA_DEFAULT_WINDOWS = (
    ("gem_w", "gem_rst", "7d"),
    ("gem_5h", "gem_5h_rst", "5h"),
    ("cl_w", "cl_rst", "7d"),
    ("cl_5h", "cl_5h_rst", "5h"),
)

_DAILY_GEM_EXCLUDE_TOKENS = (
    "image",
    "imagen",
    "embed",
    "audio",
    "tts",
    "veo",
    "tab_",
    "deprecated",
    "legacy",
)
_DAILY_GEM_TIER0_PREFIXES = (
    "gemini-4-",
    "gemini-4.",
    "gemini-3-",
    "gemini-3.",
)
_DAILY_GEM_TIER1_PREFIXES = (
    "gemini-2.5-",
)


def _pick_daily_pool(candidates: list):
    """Select (remainingFraction, reset_countdown) from (tier, sub_prio, frac, rst, has_raw_rst)."""
    if not candidates:
        return None
    best_tier = min(c[0] for c in candidates)
    tier_items = [c for c in candidates if c[0] == best_tier]
    valid_items = [c for c in tier_items if c[2] > 0.0 or c[4]]
    pool = valid_items if valid_items else tier_items
    chosen = min(pool, key=lambda c: (c[2], 0 if c[3] else 1, c[1]))
    return chosen[2], chosen[3]


def _quota_model_id(bucket: dict) -> str:
    model = bucket.get("model")
    nested_id = model.get("modelId") if isinstance(model, dict) else None
    return str(nested_id or bucket.get("modelId") or "").strip().lower()


def _parse_quota_summary_groups(data, seen_out=None, group_rst_out=None) -> dict:
    """Parse quotaSummary/groups into 8-key dict; optionally record seen bucket keys."""
    out = {
        "gem_w": 0.0,
        "gem_5h": 0.0,
        "cl_w": 0.0,
        "cl_5h": 0.0,
        "gem_rst": "",
        "gem_5h_rst": "",
        "cl_rst": "",
        "cl_5h_rst": "",
    }
    if not isinstance(data, dict):
        return out

    groups = data.get("groups")
    if not (isinstance(groups, list) and groups):
        qs = data.get("quotaSummary")
        qs_groups = qs.get("groups") if isinstance(qs, dict) else None
        if isinstance(qs_groups, list):
            groups = qs_groups
    if not isinstance(groups, list):
        return out

    seen = set()
    for g in groups:
        if not isinstance(g, dict):
            continue
        buckets = g.get("buckets")
        if not isinstance(buckets, list):
            continue
        for b in buckets:
            if not isinstance(b, dict):
                continue
            bid = str(b.get("bucketId") or "").strip()
            pair = _QUOTA_BUCKET_MAP.get(bid)
            if pair is None:
                continue
            val_k, rst_k = pair
            raw_rst = str(b.get("resetTime") or "").strip()
            raw_frac = b.get("remainingFraction")
            if raw_frac is None:
                if not raw_rst:
                    continue
                frac = 0.0
            else:
                if isinstance(raw_frac, bool):
                    continue
                try:
                    frac = float(raw_frac)
                except (TypeError, ValueError):
                    continue
                if not (0.0 <= frac <= 1.0):
                    continue
            rst = fmt_countdown(raw_rst) if raw_rst else ""
            if raw_rst and isinstance(group_rst_out, set):
                group_rst_out.add(val_k)
            if val_k not in seen or frac < out[val_k]:
                out[val_k] = frac
                out[rst_k] = rst
                seen.add(val_k)

    top_buckets = data.get("buckets")
    if isinstance(top_buckets, list) and (
        ("gem_5h" in seen and not out["gem_5h_rst"])
        or ("cl_5h" in seen and not out["cl_5h_rst"])
    ):
        gem_best = None
        cl_best = None
        for b in top_buckets:
            if not isinstance(b, dict):
                continue
            mid = _quota_model_id(b)
            if not mid:
                continue
            raw_rst = str(b.get("resetTime") or "").strip()
            rst = fmt_countdown(raw_rst) if raw_rst else ""
            if not rst:
                continue
            raw_frac = b.get("remainingFraction")
            frac = None
            if raw_frac is not None and not isinstance(raw_frac, bool):
                try:
                    val = float(raw_frac)
                    if 0.0 <= val <= 1.0:
                        frac = val
                except (TypeError, ValueError):
                    pass
            if mid.startswith("gemini-") and not any(tok in mid for tok in _DAILY_GEM_EXCLUDE_TOKENS):
                if "gem_5h" in seen and not out["gem_5h_rst"]:
                    score = (abs(frac - out["gem_5h"]) if frac is not None else 1.0, frac if frac is not None else 1.0)
                    if gem_best is None or score < gem_best[0]:
                        gem_best = (score, rst)
            elif mid.startswith(("claude-", "gpt-oss-")):
                if "cl_5h" in seen and not out["cl_5h_rst"]:
                    score = (abs(frac - out["cl_5h"]) if frac is not None else 1.0, frac if frac is not None else 1.0)
                    if cl_best is None or score < cl_best[0]:
                        cl_best = (score, rst)
        if gem_best is not None and not out["gem_5h_rst"]:
            out["gem_5h_rst"] = gem_best[1]
        if cl_best is not None and not out["cl_5h_rst"]:
            out["cl_5h_rst"] = cl_best[1]

    if isinstance(seen_out, set):
        seen_out.update(seen)
    return out


def _parse_legacy_daily_buckets(buckets: list) -> dict:
    """Parse legacy retrieveUserQuota model-level buckets when summary groups are absent."""
    gem_cands = []
    cl_cands = []
    for b in buckets:
        if not isinstance(b, dict):
            continue
        mid = str(b.get("modelId") or "").strip().lower()
        if not mid:
            continue
        raw_rst = str(b.get("resetTime") or "").strip()
        has_raw_rst = bool(raw_rst)
        raw_frac = b.get("remainingFraction")
        if raw_frac is None:
            if not has_raw_rst:
                continue
            frac = 0.0
        else:
            if isinstance(raw_frac, bool):
                continue
            try:
                frac = float(raw_frac)
            except (TypeError, ValueError):
                continue
        if not (0.0 <= frac <= 1.0):
            continue
        rst = fmt_countdown(raw_rst) if has_raw_rst else ""

        if mid.startswith("gemini-"):
            if any(tok in mid for tok in _DAILY_GEM_EXCLUDE_TOKENS):
                continue
            if mid.startswith(_DAILY_GEM_TIER0_PREFIXES):
                tier = 0
            elif mid.startswith(_DAILY_GEM_TIER1_PREFIXES):
                tier = 1
            else:
                tier = 2
            gem_cands.append((tier, 0, frac, rst, has_raw_rst))
        elif mid.startswith("claude-"):
            cl_cands.append((0, 0, frac, rst, has_raw_rst))
        elif mid.startswith("gpt-oss-"):
            cl_cands.append((0, 1, frac, rst, has_raw_rst))

    out = {}
    gem_pick = _pick_daily_pool(gem_cands)
    if gem_pick is not None:
        out["gem_5h"] = gem_pick[0]
        out["gem_5h_rst"] = gem_pick[1]
    cl_pick = _pick_daily_pool(cl_cands)
    if cl_pick is not None:
        out["cl_5h"] = cl_pick[0]
        out["cl_5h_rst"] = cl_pick[1]
    return out


def _fetch_cloudcode_project(access_token: str, timeout: float = 3.0) -> str:
    """Resolve cloudaicompanionProject (e.g. 'aicode-consumers' on Starter tier) via loadCodeAssist."""
    if not access_token:
        return ""
    try:
        req = urllib.request.Request(
            _DAILY_LOAD_CODE_ASSIST_URL,
            data=b'{"metadata":{"ideType":"ANTIGRAVITY"}}',
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": _UA_ANTIGRAVITY_HUB,
            },
        )
        req.add_unredirected_header("Authorization", "Bearer %s" % access_token)
        with urllib.request.urlopen(req, timeout=max(0.5, float(timeout))) as resp:
            data = _read_json_response(resp)
        if isinstance(data, dict):
            proj = str(data.get("cloudaicompanionProject") or "").strip()
            return proj
    except Exception:
        pass
    return ""


def _fetch_daily_cloudcode_quota(access_token: str, timeout: float = 4.0, cache_key: str = ""):
    """Fetch live quota summary from daily-cloudcode-pa:retrieveUserQuotaSummary.

    Handles Starter/free-tier accounts where empty body '{}' returns HTTP 403 by
    resolving cloudaicompanionProject via loadCodeAssist (cached per account)
    and retrying with {"project": project_id}.

    Returns a dict with available keys among
    ('gem_w', 'gem_rst', 'gem_5h', 'gem_5h_rst', 'cl_w', 'cl_rst', 'cl_5h', 'cl_5h_rst'),
    or None on any error (fail-open so aicode quota still succeeds cleanly).
    """
    if not access_token:
        return None
    ckey = str(cache_key or "").strip().lower()
    req_t = max(0.5, float(timeout))
    hdrs = {
        "Content-Type": "application/json",
        "User-Agent": _UA_ANTIGRAVITY_HUB,
    }

    def _call_summary(project_id: str):
        body = json.dumps({"project": project_id}).encode("utf-8") if project_id else b"{}"
        req = urllib.request.Request(
            _DAILY_QUOTA_SUMMARY_URL,
            data=body,
            method="POST",
            headers=hdrs,
        )
        req.add_unredirected_header("Authorization", "Bearer %s" % access_token)
        with urllib.request.urlopen(req, timeout=req_t) as resp:
            return _read_json_response(resp)

    cached_proj = ""
    if ckey:
        with _DAILY_PROJECT_LOCK:
            cached_proj = _DAILY_PROJECT_CACHE.get(ckey, "")

    try:
        data = None
        if cached_proj:
            try:
                data = _call_summary(cached_proj)
            except urllib.error.HTTPError:
                with _DAILY_PROJECT_LOCK:
                    _DAILY_PROJECT_CACHE.pop(ckey, None)
                cached_proj = ""
        if data is None:
            try:
                data = _call_summary("")
            except urllib.error.HTTPError as he:
                if he.code != 403:
                    return None
                proj = _fetch_cloudcode_project(access_token, timeout=min(req_t, 3.0))
                if not proj:
                    return None
                data = _call_summary(proj)
                if ckey:
                    with _DAILY_PROJECT_LOCK:
                        _DAILY_PROJECT_CACHE[ckey] = proj
        if not isinstance(data, dict):
            return None

        qs = data.get("quotaSummary")
        has_groups = isinstance(data.get("groups"), list) or (
            isinstance(qs, dict) and isinstance(qs.get("groups"), list)
        )
        if has_groups:
            seen = set()
            parsed = _parse_quota_summary_groups(data, seen_out=seen)
            if not seen:
                return None
            out = {}
            for val_k, rst_k in _QUOTA_BUCKET_PAIRS:
                if val_k in seen:
                    out[val_k] = parsed[val_k]
                    out[rst_k] = parsed[rst_k]
            return out

        buckets = data.get("buckets")
        if isinstance(buckets, list):
            out = _parse_legacy_daily_buckets(buckets)
            return out if out else None

        return None
    except Exception:
        return None


def _fill_full_bucket_windows(res: dict) -> dict:
    """Populate default window label ('7d'/'5h') for full (>=0.999) buckets lacking resetTime."""
    weekly_only = res.get("weekly_only", False)
    has_claude = not weekly_only and res.get("has_claude", True)
    for val_k, rst_k, win_lbl in _QUOTA_DEFAULT_WINDOWS:
        if weekly_only and val_k == "gem_5h":
            continue
        if not has_claude and val_k in ("cl_w", "cl_5h"):
            continue
        if not res.get(rst_k):
            try:
                if float(res.get(val_k, 0.0)) >= 0.999:
                    res[rst_k] = win_lbl
            except (TypeError, ValueError):
                pass
    return res


def _should_merge_daily_fraction(cur_val: float, daily_val: float, has_cur: bool) -> bool:
    if not (0.0 <= daily_val <= 1.0):
        return False
    if not has_cur:
        return True
    return (daily_val < cur_val - 0.005) or (cur_val >= 0.999 and daily_val < 0.999)


def _parse_codex_window(win, default_lbl: str, limit_reached: bool = False) -> tuple:
    """Parse a Codex rate_limit window into (remaining_fraction, countdown_str)."""
    if not isinstance(win, dict):
        return 1.0, default_lbl
    raw_used = win.get("used_percent", 0.0)
    try:
        used_pct = float(raw_used)
    except (TypeError, ValueError):
        used_pct = 0.0
    if limit_reached and used_pct >= 100.0:
        frac = 0.0
    else:
        frac = max(0.0, min(1.0, (100.0 - used_pct) / 100.0))

    diff = None
    ras = win.get("reset_after_seconds")
    if ras is not None:
        try:
            diff = int(float(ras))
        except (TypeError, ValueError):
            diff = None
    if diff is None and win.get("reset_at") is not None:
        try:
            diff = int(float(win["reset_at"]) - time.time())
        except (TypeError, ValueError):
            diff = None

    if diff is not None:
        rst = _fmt_countdown_seconds(diff)
    elif frac >= 0.999:
        rst = default_lbl
    else:
        rst = ""
    return frac, rst


def fetch_codex_quota(acc_info: dict, timeout: float = 6.0) -> dict:
    """Fetch Codex quota from ChatGPT wham/usage without ever writing auth.json."""
    fpath = acc_info.get("path") or CODEX_AUTH_FILE
    disk_sig = _quota_file_sig(fpath)
    auth = _read_codex_auth(fpath)
    ident = _acc_identity(acc_info, email_override=(auth.get("email") if auth else acc_info.get("email", "")))
    ident["provider"] = "codex"
    ident["short_label"] = str(acc_info.get("short_label") or "codex")
    ident["slot_num"] = None
    ident["has_claude"] = False

    if not auth:
        ident["error"] = "Codex auth not found"
        return ident

    if disk_sig is None or disk_sig != _quota_file_sig(fpath):
        return dict(ident, error="Codex auth changed during read")
    norm_path = os.path.normcase(os.path.abspath(fpath))

    req_timeout = max(0.5, float(timeout))
    # Instances that share an auth file must share its rotating refresh token.
    with _get_path_lock(norm_path):
        if disk_sig != _quota_file_sig(fpath):
            return dict(ident, error="Codex auth changed during read")
        access_token = auth.get("access_token", "")
        refresh_token = auth.get("refresh_token", "")
        exp = auth.get("exp")
        email = auth.get("email", "") or ident.get("email", "")
        account_id = str(auth.get("account_id") or acc_info.get("account_id") or "").strip()
        client_id = auth.get("client_id") or _CODEX_DEFAULT_CLIENT_ID

        with _CODEX_RAM_LOCK:
            ram_entry = _CODEX_RAM_TOKENS.get(norm_path)
            if ram_entry is not None and ram_entry.get("disk_sig") == disk_sig:
                access_token = ram_entry.get("access_token") or access_token
                refresh_token = ram_entry.get("refresh_token") or refresh_token
                if ram_entry.get("exp") is not None:
                    exp = ram_entry["exp"]
                if ram_entry.get("email"):
                    email = ram_entry["email"]

        now_ts = time.time()
        needs_refresh = (not access_token) or (exp is not None and (exp - now_ts) < 300.0)

        if needs_refresh and refresh_token:
            try:
                body = urllib.parse.urlencode({
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "refresh_token": refresh_token,
                }).encode("utf-8")
                req = urllib.request.Request(
                    _CODEX_TOKEN_URL,
                    data=body,
                    method="POST",
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Accept": "application/json",
                        "User-Agent": "codex-cli/1.0",
                    },
                )
                with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                    tok_res = _read_json_response(resp)
                refreshed = _quota_token_string(tok_res.get("access_token")) if isinstance(tok_res, dict) else ""
                if refreshed:
                    access_token = refreshed
                    refresh_token = _quota_token_string(tok_res.get("refresh_token")) or refresh_token
                    new_at_p = _decode_jwt_payload(access_token)
                    if isinstance(new_at_p.get("exp"), (int, float)):
                        exp = float(new_at_p["exp"])
                    elif isinstance(tok_res.get("expires_in"), (int, float)):
                        exp = time.time() + float(tok_res["expires_in"])
                    if tok_res.get("id_token"):
                        new_em = _decode_jwt_email(str(tok_res["id_token"]))
                        if new_em:
                            email = new_em
                    with _CODEX_RAM_LOCK:
                        _CODEX_RAM_TOKENS[norm_path] = {
                            "disk_sig": disk_sig,
                            "access_token": access_token,
                            "refresh_token": refresh_token,
                            "exp": exp,
                            "email": email,
                        }
            except Exception:
                if not access_token:
                    ident["email"] = email
                    ident["error"] = "Codex token refresh failed"
                    return ident

        if not access_token:
            ident["email"] = email
            ident["error"] = "Missing Codex access token"
            return ident

    try:
        req = urllib.request.Request(_CODEX_USAGE_URL, headers={
            "User-Agent": "codex-cli/1.0",
            "Accept": "application/json",
        })
        req.add_unredirected_header("Authorization", f"Bearer {access_token}")
        if account_id:
            req.add_unredirected_header("ChatGPT-Account-Id", account_id)
        with urllib.request.urlopen(req, timeout=req_timeout) as resp:
            data = _read_json_response(resp)
        if not isinstance(data, dict):
            raise ValueError("Invalid Codex usage payload")
        rl = data.get("rate_limit")
        if not isinstance(rl, dict):
            raise ValueError("Missing Codex rate_limit")

        limit_reached = bool(rl.get("limit_reached", False))
        cdx_w, cdx_w_rst = _parse_codex_window(rl.get("secondary_window"), "7d", limit_reached=limit_reached)
        cdx_5h, cdx_5h_rst = _parse_codex_window(rl.get("primary_window"), "5h", limit_reached=limit_reached)
        if round(cdx_w * 100) <= 0:
            cdx_5h = 0.0

        final_email = str(data.get("email") or email or ident.get("email") or "").strip()
        out = _acc_identity(acc_info, email_override=final_email)
        out.update({
            "provider": "codex",
            "short_label": ident["short_label"],
            "slot_num": None,
            "has_claude": False,
            "gem_w": cdx_w,
            "gem_rst": cdx_w_rst,
            "gem_5h": cdx_5h,
            "gem_5h_rst": cdx_5h_rst,
            "cdx_w": cdx_w,
            "cdx_rst": cdx_w_rst,
            "cdx_5h": cdx_5h,
            "cdx_5h_rst": cdx_5h_rst,
            "plan_type": str(data.get("plan_type") or ""),
        })
        return out
    except urllib.error.HTTPError as error:
        ident["email"] = email
        ident["error"] = f"Codex usage HTTP {error.code}"
        return ident
    except Exception:
        ident["email"] = email
        ident["error"] = "Codex usage unavailable"
        return ident


def fetch_claude_quota(acc_info: dict, timeout: float = 6.0) -> dict:
    result = _acc_identity(acc_info)
    token = _read_claude_access_token(acc_info["path"])
    if not token:
        return dict(result, error="Claude auth unavailable")
    try:
        req = urllib.request.Request(_CLAUDE_USAGE_URL, headers={
            "Accept": "application/json",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-code/2.1.273",
        })
        req.add_unredirected_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=max(0.5, timeout)) as resp:
            raw = resp.read(1024 * 1024 + 1)
        data = json.loads(raw) if len(raw) <= 1024 * 1024 else None
        if isinstance(data, dict):
            for key, value_key, reset_key in (
                ("five_hour", "cl_5h", "cl_5h_rst"),
                ("seven_day", "cl_w", "cl_rst"),
            ):
                window = data.get(key)
                used = window.get("utilization") if isinstance(window, dict) else None
                if type(used) in (int, float) and 0 <= used <= 100:
                    result[value_key] = 1.0 - used / 100.0
                    reset = window.get("resets_at")
                    result[reset_key] = fmt_countdown(reset) if isinstance(reset, str) and reset else ""
        if "cl_w" in result and "cl_5h" in result and round(float(result["cl_w"]) * 100) <= 0:
            result["cl_5h"] = 0.0
        if "cl_5h" in result or "cl_w" in result:
            return result
    except urllib.error.HTTPError as error:
        return dict(result, error=f"Claude usage HTTP {error.code}")
    except Exception:
        pass
    return dict(result, error="Claude usage unavailable")


def _fmt_epoch_ms_countdown(val) -> str:
    if isinstance(val, (int, float)) and val > 0:
        try:
            iso = datetime.fromtimestamp(float(val) / 1000.0, tz=timezone.utc).isoformat()
            return fmt_countdown(iso)
        except Exception:
            return ""
    if isinstance(val, str) and val.strip():
        return fmt_countdown(val.strip())
    return ""


def fetch_opencode_quota(acc_info: dict, timeout: float = 6.0) -> dict:
    auth = _read_opencode_auth(acc_info.get("path"))
    if not auth:
        return dict(_acc_identity(acc_info), error="OpenCode auth unavailable")

    ident = _acc_identity(acc_info, email_override=auth["email"] or acc_info.get("email", ""))
    local = _read_opencode_local_usage(auth["path"])
    req_timeout = max(0.5, float(timeout))
    token = auth["token"]
    org_id = auth["org_id"]
    server = auth["server"]

    go_box = [None, None]
    bud_box = [None, None]

    def _probe(url, extra_headers, box):
        headers = {
            "Accept": "application/json",
            "User-Agent": _OPENCODE_UA,
        }
        headers.update(extra_headers)
        req = urllib.request.Request(url, headers=headers)
        req.add_unredirected_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                raw = resp.read(1024 * 1024 + 1)
                data = json.loads(raw) if len(raw) <= 1024 * 1024 else None
                box[0] = (int(getattr(resp, "status", 200) or 200), data)
        except urllib.error.HTTPError as err:
            body_data = None
            try:
                raw = err.read(64 * 1024)
                body_data = json.loads(raw)
            except Exception:
                pass
            box[0] = (int(err.code), body_data)
        except Exception as exc:
            box[1] = exc

    go_hdrs = {"x-opencode-org-id": org_id} if org_id else {}
    bud_hdrs = {"x-org-id": org_id} if org_id else {}
    bud_url = f"{server}/api/policies/current-budgets"

    t_bud = threading.Thread(target=_probe, args=(bud_url, bud_hdrs, bud_box), daemon=True)
    t_bud.start()
    _probe(_OPENCODE_GO_USAGE_URL, go_hdrs, go_box)
    t_bud.join(timeout=req_timeout)

    go_res, _go_exc = go_box
    bud_res, _bud_exc = bud_box

    base = dict(ident)
    base.update({
        "has_claude": False,
        "oc_24h_steps": local["steps_24h"],
        "oc_24h_tokens": local["tokens_24h"],
        "oc_7d_steps": local["steps_7d"],
        "oc_7d_tokens": local["tokens_7d"],
        "oc_limited": bool(local["limited"]),
    })

    # 1. OpenCode Go subscription meters (rolling 5h / weekly / monthly)
    if go_res is not None and go_res[0] == 200 and isinstance(go_res[1], dict):
        usage = go_res[1].get("usage")
        if isinstance(usage, dict):
            parsed = {}
            any_limited = False
            for src_key, val_k, rst_k in (
                ("rolling", "oc_5h", "oc_5h_rst"),
                ("weekly", "oc_w", "oc_w_rst"),
                ("monthly", "oc_m", "oc_m_rst"),
            ):
                meter = usage.get(src_key)
                if not isinstance(meter, dict):
                    continue
                pct = meter.get("percent")
                if type(pct) in (int, float) and 0 <= pct <= 100:
                    rem = max(0.0, min(1.0, 1.0 - float(pct) / 100.0))
                    if str(meter.get("status") or "").lower() == "rate-limited":
                        rem = 0.0
                        any_limited = True
                    parsed[val_k] = rem
                    parsed[rst_k] = _fmt_epoch_ms_countdown(meter.get("resetsAt"))
            if parsed:
                base.update(parsed)
                base["oc_mode"] = "go"
                base["oc_plan"] = "GO"
                base["oc_limited"] = bool(any_limited)
                return base

    # 2. Console spending budgets (pay-as-you-go caps)
    if bud_res is not None and bud_res[0] == 200 and isinstance(bud_res[1], list) and bud_res[1]:
        best_bud = None
        for item in bud_res[1]:
            if not isinstance(item, dict):
                continue
            lim = item.get("limitDollars")
            if lim is None:
                lim = item.get("limit")
            spent = item.get("spentDollars")
            if spent is None:
                spent = item.get("spent", 0.0)
            try:
                lim_f = float(lim)
                spent_f = float(spent or 0.0)
            except (TypeError, ValueError):
                continue
            if lim_f <= 0:
                continue
            rem = max(0.0, min(1.0, (lim_f - spent_f) / lim_f))
            cand = (rem, spent_f, lim_f, _fmt_epoch_ms_countdown(item.get("resetsAt")))
            if best_bud is None or cand[0] < best_bud[0]:
                best_bud = cand
        if best_bud is not None:
            base["oc_mode"] = "budget"
            base["oc_plan"] = "BUDGET"
            base["oc_bud"] = best_bud[0]
            base["oc_bud_spent"] = best_bud[1]
            base["oc_bud_limit"] = best_bud[2]
            base["oc_bud_rst"] = best_bud[3]
            if best_bud[0] <= 0.0:
                base["oc_limited"] = True
            return base

    # 3. Free plan (confirmed via budgets HTTP 200 [] or Go HTTP 403 EntitlementError)
    go_code = go_res[0] if go_res is not None else None
    bud_code = bud_res[0] if bud_res is not None else None
    if go_code == 401 or bud_code == 401:
        return dict(ident, error="OpenCode HTTP 401")

    go_entitlement_free = (
        go_code == 403
        and isinstance(go_res[1], dict)
        and isinstance(go_res[1].get("error"), dict)
        and str(go_res[1]["error"].get("type") or "") == "EntitlementError"
    )
    if bud_code == 200 or go_entitlement_free:
        base["oc_mode"] = "free"
        base["oc_plan"] = "FREE"
        return base

    if go_code is not None:
        return dict(ident, error=f"OpenCode HTTP {go_code}")
    if bud_code is not None:
        return dict(ident, error=f"OpenCode HTTP {bud_code}")
    return dict(ident, error="OpenCode usage unavailable")


def fetch_account_quota(acc_info: dict, timeout: float = 6.0) -> dict:
    provider = str(acc_info.get("provider") or "antigravity").lower()
    if provider == "codex":
        return fetch_codex_quota(acc_info, timeout=timeout)
    if provider == "claudeagent":
        return fetch_claude_quota(acc_info, timeout=timeout)
    if provider == "opencode":
        return fetch_opencode_quota(acc_info, timeout=timeout)
    if provider != "antigravity":
        return dict(_acc_identity(acc_info), error="Unsupported quota provider")
    at, em, msg = _get_valid_token_from_file(
        acc_info["path"],
        acc_info.get("email", ""),
        timeout=timeout,
    )
    ident = _acc_identity(acc_info, email_override=em)
    if not at:
        ident["error"] = msg
        return ident

    req_timeout = max(0.5, float(timeout))
    daily_timeout = min(req_timeout, 4.5)
    daily_box = [None]

    def _run_daily():
        daily_box[0] = _fetch_daily_cloudcode_quota(
            at, timeout=daily_timeout, cache_key=em or acc_info.get("email", "")
        )

    t0 = time.monotonic()
    daily_thread = threading.Thread(target=_run_daily, daemon=True)
    daily_thread.start()

    res = None
    aicode_seen = set()
    aicode_group_rst = set()
    aicode_models = None
    aicode_err = None
    try:
        req = urllib.request.Request(
            _AICODE_QUOTA_URL,
            headers={"User-Agent": "antigravity"},
        )
        req.add_unredirected_header("Authorization", "Bearer %s" % at)
        with urllib.request.urlopen(req, timeout=req_timeout) as resp:
            data = _read_json_response(resp)
        if not isinstance(data, dict):
            raise ValueError("Invalid quota summary payload")
        parsed = _parse_quota_summary_groups(
            data, seen_out=aicode_seen, group_rst_out=aicode_group_rst
        )
        aicode_models = data.get("buckets")
        res = dict(ident)
        res.update(parsed)
    except urllib.error.HTTPError as error:
        aicode_err = f"AGY quota HTTP {error.code}"
    except Exception:
        aicode_err = "AGY quota unavailable"

    rem_wait = max(0.05, daily_timeout - (time.monotonic() - t0))
    daily_thread.join(timeout=rem_wait)
    daily = daily_box[0] if isinstance(daily_box[0], dict) else None
    seen = aicode_seen.union(daily or {})
    claude_keys = ("cl_w", "cl_5h")
    daily_has_cl = daily is not None and any(k in daily for k in claude_keys)

    if res is not None:
        model_ids = set()
        if isinstance(aicode_models, list):
            model_ids = {_quota_model_id(bucket) for bucket in aicode_models if isinstance(bucket, dict)}
            model_ids.discard("")
        aicode_has_cl_models = any(mid.startswith(("claude-", "gpt-oss-")) for mid in model_ids)
        # Weekly-only plans can carry a reset timestamp on unused, full 3p buckets.
        weekly_gemini_only = (
            "gem_w" in seen and "gem_5h" not in seen
            and bool(model_ids) and all(mid.startswith("gemini-") for mid in model_ids)
        )
        aicode_cl_real = any(
            k in aicode_seen and (res[k] < 0.999 or (k in aicode_group_rst and not weekly_gemini_only))
            for k in claude_keys
        )
        has_claude = daily_has_cl or aicode_cl_real
        if daily is None:
            if isinstance(aicode_models, list):
                has_claude = has_claude or aicode_has_cl_models
            else:
                # Older responses without a model list only have the summary to go on.
                has_claude = has_claude or any(k in aicode_seen for k in claude_keys)
        for val_k, rst_k in _QUOTA_BUCKET_PAIRS:
            if daily is None or val_k not in daily:
                continue
            try:
                d_val = float(daily[val_k])
            except (TypeError, ValueError):
                continue
            prev_val = res[val_k]
            same_or_full = (
                abs(d_val - prev_val) <= 0.005
                or prev_val >= 0.999
                or d_val >= 0.999
            )
            d_rst = str(daily.get(rst_k) or "")
            if _should_merge_daily_fraction(prev_val, d_val, val_k in aicode_seen):
                res[val_k] = d_val
                if d_rst:
                    res[rst_k] = d_rst
                elif not same_or_full:
                    res[rst_k] = ""
            elif not res.get(rst_k) and same_or_full and d_rst:
                res[rst_k] = d_rst
    elif daily:
        has_claude = daily_has_cl
        res = dict(ident)
        res.update({
            "gem_w": float(daily["gem_w"]) if "gem_w" in daily else 1.0,
            "gem_5h": float(daily["gem_5h"]) if "gem_5h" in daily else 0.0,
            "cl_w": (float(daily["cl_w"]) if "cl_w" in daily else 1.0) if has_claude else 0.0,
            "cl_5h": float(daily["cl_5h"]) if (has_claude and "cl_5h" in daily) else 0.0,
            "gem_rst": str(daily.get("gem_rst") or ""),
            "gem_5h_rst": str(daily.get("gem_5h_rst") or ""),
            "cl_rst": str(daily.get("cl_rst") or "") if has_claude else "",
            "cl_5h_rst": str(daily.get("cl_5h_rst") or "") if has_claude else "",
        })
    else:
        ident["error"] = aicode_err or "Quota fetch failed"
        return ident

    weekly_only = (
        ident["provider"].lower() == "antigravity"
        and "gem_w" in seen and "gem_5h" not in seen and not has_claude
    )
    res.update(has_claude=has_claude, weekly_only=weekly_only, has_5h="gem_5h" in seen)
    if weekly_only:
        res.update(gem_5h=0.0, gem_5h_rst="")
    elif "gem_w" in seen and round(float(res.get("gem_w", 0.0)) * 100) <= 0:
        res["gem_5h"] = 0.0
    if not has_claude:
        res.update(cl_w=0.0, cl_5h=0.0, cl_rst="", cl_5h_rst="")
    elif round(float(res.get("cl_w", 0.0)) * 100) <= 0:
        res["cl_5h"] = 0.0
    return _fill_full_bucket_windows(res)


def fetch_all_quotas_concurrent(accs: list, timeout: float = 4.5) -> list:
    if not accs:
        return []
    results = [None] * len(accs)
    max_workers = min(len(accs), 8)
    pool = ThreadPoolExecutor(max_workers=max_workers)
    try:
        fut_to_idx = {
            pool.submit(fetch_account_quota, acc, timeout): idx
            for idx, acc in enumerate(accs)
        }
        try:
            for fut in as_completed(fut_to_idx, timeout=timeout + 1.5):
                idx = fut_to_idx[fut]
                acc = accs[idx]
                try:
                    results[idx] = fut.result()
                except Exception:
                    err = _acc_identity(acc)
                    err["error"] = "Quota fetch failed"
                    results[idx] = err
        except TimeoutError:
            pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    for idx, acc in enumerate(accs):
        if results[idx] is None:
            err = _acc_identity(acc)
            err["error"] = "Timeout"
            results[idx] = err
    return results


# ---------------------------------------------------------------------------
# MediaMonitor (Windows SMTC + Core Audio Master Volume / Mute)
# ---------------------------------------------------------------------------
class _COM_GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_com_guid(d1: int, d2: int, d3: int, d4: tuple) -> _COM_GUID:
    return _COM_GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))


_CLSID_MMDeviceEnumerator = _make_com_guid(
    0xBCDE0395, 0xE52F, 0x467C,
    (0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E),
)
_IID_IMMDeviceEnumerator = _make_com_guid(
    0xA95664D2, 0x9614, 0x4F35,
    (0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6),
)
_IID_IAudioEndpointVolume = _make_com_guid(
    0x5CDF2C82, 0x841E, 0x4546,
    (0x97, 0x22, 0x0C, 0xF7, 0x40, 0x78, 0x22, 0x9A),
)

_CLSCTX_ALL = 23
_COINIT_MULTITHREADED = 0x0
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106 signed 32-bit HRESULT

_VK_VOLUME_MUTE = 0xAD
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002

_u32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
_u32.keybd_event.restype = None

try:
    _ole32 = ctypes.WinDLL("ole32")
    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _ole32.CoUninitialize.argtypes = []
    _ole32.CoUninitialize.restype = None
    _ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_COM_GUID),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_COM_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _ole32.CoCreateInstance.restype = ctypes.c_long
except Exception:
    _ole32 = None


def _com_vtable_fn(com_ptr: int, idx: int, restype, *argtypes):
    vtable = ctypes.cast(com_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn_type = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return fn_type(vtable[idx])


def _com_release(com_ptr: int) -> None:
    if not com_ptr:
        return
    try:
        _com_vtable_fn(com_ptr, 2, wintypes.ULONG)(com_ptr)
    except Exception:
        pass


def _with_audio_endpoint(callback):
    """Acquire default console render IAudioEndpointVolume, invoke callback(ptr), release cleanly."""
    if _ole32 is None:
        return False, None
    hr_init = _ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
    need_uninit = hr_init in (0, 1)
    if hr_init < 0 and hr_init != _RPC_E_CHANGED_MODE:
        return False, None

    enum_p = ctypes.c_void_p()
    dev_p = ctypes.c_void_p()
    vol_p = ctypes.c_void_p()
    try:
        hr = _ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDeviceEnumerator),
            None,
            _CLSCTX_ALL,
            ctypes.byref(_IID_IMMDeviceEnumerator),
            ctypes.byref(enum_p),
        )
        if hr < 0 or not enum_p.value:
            return False, None

        get_default = _com_vtable_fn(
            enum_p.value,
            4,
            ctypes.c_long,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        )
        hr = get_default(enum_p.value, 0, 0, ctypes.byref(dev_p))
        if hr < 0 or not dev_p.value:
            return False, None

        activate = _com_vtable_fn(
            dev_p.value,
            3,
            ctypes.c_long,
            ctypes.POINTER(_COM_GUID),
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )
        hr = activate(
            dev_p.value,
            ctypes.byref(_IID_IAudioEndpointVolume),
            _CLSCTX_ALL,
            None,
            ctypes.byref(vol_p),
        )
        if hr < 0 or not vol_p.value:
            return False, None

        return True, callback(vol_p.value)
    except Exception:
        return False, None
    finally:
        if vol_p.value:
            _com_release(vol_p.value)
        if dev_p.value:
            _com_release(dev_p.value)
        if enum_p.value:
            _com_release(enum_p.value)
        if need_uninit:
            try:
                _ole32.CoUninitialize()
            except Exception:
                pass


def _send_media_vk(vk_code: int) -> bool:
    try:
        _u32.keybd_event(vk_code, 0, _KEYEVENTF_EXTENDEDKEY, 0)
        _u32.keybd_event(vk_code, 0, _KEYEVENTF_EXTENDEDKEY | _KEYEVENTF_KEYUP, 0)
        return True
    except Exception:
        return False


_MEDIA_THUMB_MAX_BYTES = 2 * 1024 * 1024
_MEDIA_THUMB_CACHE_MAX = 16

_MEDIA_APP_PATTERNS = (
    ("spotify", "Spotify"),
    ("youtube music", "YT Music"),
    ("youtube-music", "YT Music"),
    ("ytmusic", "YT Music"),
    ("chrome", "Chrome"),
    ("msedge", "Edge"),
    ("microsoftedge", "Edge"),
    ("firefox", "Firefox"),
    ("308046b0af4a39cb", "Firefox"),
    ("brave", "Brave"),
    ("vivaldi", "Vivaldi"),
    ("opera", "Opera"),
    ("vlc", "VLC"),
    ("zunemusic", "Music"),
    ("applemusic", "Apple Music"),
    ("itunes", "iTunes"),
    ("windowsmediaplayer", "Media Player"),
    ("foobar2000", "foobar2000"),
    ("aimp", "AIMP"),
    ("tidal", "TIDAL"),
    ("deezer", "Deezer"),
    ("soundcloud", "SoundCloud"),
    ("discord", "Discord"),
    ("telegram", "Telegram"),
    ("potplayer", "PotPlayer"),
    ("mpc-hc", "MPC-HC"),
    ("mpc-be", "MPC-BE"),
    ("mpv", "mpv"),
    ("musicbee", "MusicBee"),
    ("cider", "Cider"),
    ("plex", "Plex"),
)

_WINRT_SMTC_LOCK = threading.Lock()
_WINRT_SMTC_LOADED = False
_WINRT_SMTC_OK = False
_WINRT_GSMTCSM = None
_WINRT_PB_STATUS = None
_WINRT_DATA_READER = None
_WINRT_INPUT_OPTS = None


def _load_winrt_smtc() -> bool:
    global _WINRT_SMTC_LOADED, _WINRT_SMTC_OK
    global _WINRT_GSMTCSM, _WINRT_PB_STATUS, _WINRT_DATA_READER, _WINRT_INPUT_OPTS
    if _WINRT_SMTC_LOADED:
        return _WINRT_SMTC_OK
    with _WINRT_SMTC_LOCK:
        if _WINRT_SMTC_LOADED:
            return _WINRT_SMTC_OK
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as _gsmtcsm,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as _pb_status,
            )
            from winrt.windows.storage.streams import (
                DataReader as _data_reader,
                InputStreamOptions as _input_opts,
            )
            _WINRT_GSMTCSM = _gsmtcsm
            _WINRT_PB_STATUS = _pb_status
            _WINRT_DATA_READER = _data_reader
            _WINRT_INPUT_OPTS = _input_opts
            _WINRT_SMTC_OK = True
        except Exception:
            _WINRT_GSMTCSM = None
            _WINRT_PB_STATUS = None
            _WINRT_DATA_READER = None
            _WINRT_INPUT_OPTS = None
            _WINRT_SMTC_OK = False
        _WINRT_SMTC_LOADED = True
        return _WINRT_SMTC_OK


def _clean_media_app_name(app_id: str) -> str:
    raw = str(app_id or "").strip()
    if not raw:
        return "Media"
    low = raw.lower()
    for pat, label in _MEDIA_APP_PATTERNS:
        if pat in low:
            return label
    name = raw.replace("/", "\\").rsplit("\\", 1)[-1]
    if "!" in name:
        pkg, app_part = name.split("!", 1)
        if app_part and app_part.lower() not in ("app", "application", "main"):
            name = app_part
        else:
            name = pkg
    if "_" in name:
        base, tail = name.rsplit("_", 1)
        if base and len(tail) >= 10:
            name = base
    if name.lower().endswith(".exe"):
        name = name[:-4]
    if "." in name:
        parts = [p for p in name.split(".") if p]
        if parts:
            name = parts[-1]
    name = name.strip()
    if len(name) >= 12 and all(ch in "0123456789abcdefABCDEF" for ch in name):
        return "Browser"
    if not name:
        return "Media"
    return name[:24]


def _timedelta_to_sec(val) -> float:
    if val is None:
        return 0.0
    if isinstance(val, timedelta):
        sec = val.total_seconds()
    elif hasattr(val, "total_seconds"):
        sec = float(val.total_seconds())
    else:
        try:
            sec = float(val) / 10_000_000.0
        except Exception:
            return 0.0
    return sec if sec > 0.0 else 0.0


def _map_playback_status(status_val) -> str:
    try:
        ival = int(status_val)
    except Exception:
        return "idle"
    if ival == 4:
        return "playing"
    if ival == 5:
        return "paused"
    if ival == 3:
        return "stopped"
    return "idle"


async def _read_smtc_thumbnail_async(thumb_ref):
    if thumb_ref is None or _WINRT_DATA_READER is None:
        return None
    stream = None
    reader = None
    try:
        stream = await asyncio.wait_for(thumb_ref.open_read_async(), timeout=1.5)
        if stream is None:
            return None
        size = int(getattr(stream, "size", 0) or 0)
        if size > _MEDIA_THUMB_MAX_BYTES:
            return None
        reader = _WINRT_DATA_READER(stream)
        if _WINRT_INPUT_OPTS is not None:
            try:
                reader.input_stream_options = _WINRT_INPUT_OPTS.READ_AHEAD
            except Exception:
                pass
        chunks = bytearray()
        if size > 0:
            rem = size
            while rem > 0:
                want = min(65536, rem)
                loaded = int(await asyncio.wait_for(reader.load_async(want), timeout=1.5))
                if loaded <= 0:
                    break
                buf = bytearray(loaded)
                reader.read_bytes(buf)
                chunks.extend(buf)
                rem -= loaded
                if len(chunks) > _MEDIA_THUMB_MAX_BYTES:
                    return None
        else:
            while len(chunks) <= _MEDIA_THUMB_MAX_BYTES:
                loaded = int(await asyncio.wait_for(reader.load_async(65536), timeout=1.5))
                if loaded <= 0:
                    break
                if len(chunks) + loaded > _MEDIA_THUMB_MAX_BYTES:
                    return None
                buf = bytearray(loaded)
                reader.read_bytes(buf)
                chunks.extend(buf)
        return bytes(chunks) if chunks else None
    except Exception:
        return None
    finally:
        if reader is not None:
            try:
                reader.close()
            except Exception:
                pass
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass


class MediaMonitor:
    """Windows SMTC media session monitor + pure-ctypes Core Audio master volume."""

    def __init__(self):
        self._lock = threading.Lock()
        self._loop_lock = threading.Lock()
        self._loop = None
        self._loop_thread = None
        self._stopped = False
        self._mgr = None

        self._selected_idx = 0
        self._manual_idx = None
        self._last_session_count = 0
        self._thumb_cache = {}
        self._thumb_order = []
        self._recent_tracks = []
        self._last_track_sig = ""

        self._ext_lock = threading.Lock()
        self._bridge = None
        self._bridge_failed = False
        self._bridge_active = False
        self._bridge_can_seek = False
        self._bridge_client_id = ""
        self._mixer = None
        self._mixer_failed = False
        self._app_vol_cache = []
        self._app_vol_cache_ts = 0.0

        self._smtc_available = False
        try:
            self._smtc_available = _load_winrt_smtc()
        except Exception:
            self._smtc_available = False

    def _ensure_bridge(self):
        if self._stopped or self._bridge_failed:
            return None
        if self._bridge is not None:
            return self._bridge
        with self._ext_lock:
            if self._stopped or self._bridge_failed:
                return None
            if self._bridge is not None:
                return self._bridge
            try:
                from nochi_media_ext import MediaBridgeServer
                srv = MediaBridgeServer()
                if srv.start():
                    self._bridge = srv
                    return srv
                self._bridge_failed = True
                return None
            except Exception:
                self._bridge_failed = True
                return None

    def _ensure_mixer(self):
        if self._stopped or self._mixer_failed:
            return None
        if self._mixer is not None:
            return self._mixer
        with self._ext_lock:
            if self._stopped or self._mixer_failed:
                return None
            if self._mixer is not None:
                return self._mixer
            try:
                from nochi_media_ext import PerAppAudioMixer
                self._mixer = PerAppAudioMixer()
                return self._mixer
            except Exception:
                self._mixer_failed = True
                return None

    def _ensure_loop(self):
        if self._stopped or not self._smtc_available:
            return None
        with self._loop_lock:
            if self._stopped:
                return None
            if (
                self._loop is not None
                and not self._loop.is_closed()
                and self._loop_thread is not None
                and self._loop_thread.is_alive()
            ):
                return self._loop
            loop = asyncio.new_event_loop()
            ready = threading.Event()

            def _runner():
                asyncio.set_event_loop(loop)
                ready.set()
                try:
                    loop.run_forever()
                finally:
                    try:
                        pending = asyncio.all_tasks(loop)
                        for task in pending:
                            task.cancel()
                        if pending:
                            loop.run_until_complete(
                                asyncio.gather(*pending, return_exceptions=True)
                            )
                    except Exception:
                        pass
                    try:
                        loop.close()
                    except Exception:
                        pass

            th = threading.Thread(target=_runner, name="NochiMediaLoop", daemon=True)
            th.start()
            ready.wait(timeout=2.0)
            self._loop = loop
            self._loop_thread = th
            return loop

    def _run_async(self, coro, timeout: float = 2.5):
        loop = self._ensure_loop()
        if loop is None:
            try:
                coro.close()
            except Exception:
                pass
            return None
        fut = None
        try:
            fut = asyncio.run_coroutine_threadsafe(coro, loop)
            return fut.result(timeout=timeout)
        except Exception:
            if fut is not None:
                try:
                    fut.cancel()
                except Exception:
                    pass
            return None

    async def _get_manager_async(self):
        if _WINRT_GSMTCSM is None:
            return None
        if self._mgr is not None:
            return self._mgr
        try:
            self._mgr = await asyncio.wait_for(_WINRT_GSMTCSM.request_async(), timeout=2.0)
            return self._mgr
        except Exception:
            self._mgr = None
            return None

    def _select_session(self, sessions: list, cur_session):
        count = len(sessions)
        if count == 0:
            with self._lock:
                self._selected_idx = 0
                self._manual_idx = None
                self._last_session_count = 0
            return None, 0

        with self._lock:
            manual = self._manual_idx
            self._last_session_count = count

        if manual is not None and 0 <= manual < count:
            idx = manual
        else:
            if manual is not None:
                with self._lock:
                    self._manual_idx = None
            cur_idx = None
            if cur_session is not None:
                cur_app = str(getattr(cur_session, "source_app_user_model_id", "") or "").lower()
                for i, s in enumerate(sessions):
                    try:
                        if s == cur_session:
                            cur_idx = i
                            break
                    except Exception:
                        pass
                if cur_idx is None and cur_app:
                    for i, s in enumerate(sessions):
                        sapp = str(getattr(s, "source_app_user_model_id", "") or "").lower()
                        if sapp == cur_app:
                            cur_idx = i
                            break

            playing_indices = []
            for i, s in enumerate(sessions):
                try:
                    pb = s.get_playback_info()
                    if pb is not None and int(pb.playback_status) == 4:
                        playing_indices.append(i)
                except Exception:
                    pass

            if cur_idx is not None and cur_idx in playing_indices:
                idx = cur_idx
            elif playing_indices:
                idx = playing_indices[0]
            elif cur_idx is not None:
                idx = cur_idx
            else:
                idx = 0

        with self._lock:
            self._selected_idx = idx
        return sessions[idx], idx

    def _get_cached_thumb(self, key: str):
        if not key:
            return None
        with self._lock:
            return self._thumb_cache.get(key)

    def _set_cached_thumb(self, key: str, data: bytes) -> None:
        if not key or not data:
            return
        with self._lock:
            if key in self._thumb_cache:
                self._thumb_cache[key] = data
                return
            self._thumb_cache[key] = data
            self._thumb_order.append(key)
            while len(self._thumb_order) > _MEDIA_THUMB_CACHE_MAX:
                old = self._thumb_order.pop(0)
                self._thumb_cache.pop(old, None)

    async def _poll_smtc_async(self):
        mgr = await self._get_manager_async()
        if mgr is None:
            return None
        try:
            raw_sessions = mgr.get_sessions()
            sessions = list(raw_sessions) if raw_sessions is not None else []
            cur_session = mgr.get_current_session()
        except Exception:
            self._mgr = None
            return None

        session_names = [
            _clean_media_app_name(getattr(s, "source_app_user_model_id", ""))
            for s in sessions
        ]
        if not sessions:
            self._select_session([], None)
            with self._lock:
                recent_snap = list(self._recent_tracks)
            return {
                "has_media": False,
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
                "session_items": [],
                "recent_tracks": recent_snap,
            }

        target, idx = self._select_session(sessions, cur_session)
        app_id = str(getattr(target, "source_app_user_model_id", "") or "")
        app_name = session_names[idx] if idx < len(session_names) else _clean_media_app_name(app_id)

        pb_info = None
        try:
            pb_info = target.get_playback_info()
        except Exception:
            pb_info = None

        status = _map_playback_status(getattr(pb_info, "playback_status", 0) if pb_info else 0)

        title = ""
        artist = ""
        album = ""
        thumb_ref = None
        try:
            props = await asyncio.wait_for(target.try_get_media_properties_async(), timeout=1.5)
            if props is not None:
                title = str(getattr(props, "title", "") or "").strip()
                artist = str(getattr(props, "artist", "") or "").strip()
                album = str(getattr(props, "album_title", "") or "").strip()
                thumb_ref = getattr(props, "thumbnail", None)
        except Exception:
            pass

        pos_sec = 0.0
        duration_sec = 0.0
        try:
            tl = target.get_timeline_properties()
            if tl is not None:
                start_sec = _timedelta_to_sec(getattr(tl, "start_time", None))
                end_sec = _timedelta_to_sec(getattr(tl, "end_time", None))
                max_seek_sec = _timedelta_to_sec(getattr(tl, "max_seek_time", None))
                raw_pos = _timedelta_to_sec(getattr(tl, "position", None))
                eff_end = end_sec if end_sec > start_sec else max(end_sec, max_seek_sec)
                if eff_end > start_sec:
                    duration_sec = eff_end - start_sec
                    pos_sec = max(0.0, raw_pos - start_sec) if raw_pos >= start_sec else max(0.0, raw_pos)
                else:
                    duration_sec = max(0.0, eff_end)
                    pos_sec = max(0.0, raw_pos)

                if status == "playing":
                    last_upd = getattr(tl, "last_updated_time", None)
                    if isinstance(last_upd, datetime) and last_upd.year >= 2000:
                        if last_upd.tzinfo is None:
                            last_upd = last_upd.replace(tzinfo=timezone.utc)
                        elapsed = (datetime.now(timezone.utc) - last_upd).total_seconds()
                        if 0.0 < elapsed < 86400.0:
                            rate = 1.0
                            if pb_info is not None:
                                pr = getattr(pb_info, "playback_rate", None)
                                if pr is not None:
                                    try:
                                        prf = float(pr)
                                        if 0.1 <= prf <= 4.0:
                                            rate = prf
                                    except Exception:
                                        pass
                            pos_sec += elapsed * rate

                if duration_sec > 0.0:
                    pos_sec = min(pos_sec, duration_sec)
                pos_sec = max(0.0, pos_sec)
        except Exception:
            pos_sec = 0.0
            duration_sec = 0.0

        can_seek = False
        try:
            controls = getattr(pb_info, "controls", None) if pb_info is not None else None
            if controls is not None and duration_sec > 0.0:
                can_seek = bool(getattr(controls, "is_playback_position_enabled", False))
        except Exception:
            can_seek = False

        has_media = (status in ("playing", "paused")) or (
            status == "stopped" and bool(title or artist)
        )
        thumb_key = "%s|%s|%s" % (app_name, title, artist) if (has_media or title or artist) else ""
        cache_key = "%s|%s|%s" % (app_id or app_name, title, artist) if thumb_key else ""
        thumb_bytes = None
        if cache_key:
            cached = self._get_cached_thumb(cache_key)
            if cached is not None:
                thumb_bytes = cached
            elif thumb_ref is not None:
                data = await _read_smtc_thumbnail_async(thumb_ref)
                if data:
                    self._set_cached_thumb(cache_key, data)
                    thumb_bytes = data

        # Build lightweight preview list of active SMTC sessions (up to 5)
        session_items = []
        for s_i, sess in enumerate(sessions[:5]):
            s_app = session_names[s_i] if s_i < len(session_names) else "Media"
            if s_i == idx:
                session_items.append({
                    "index": s_i,
                    "app_name": s_app,
                    "status": status,
                    "title": title,
                    "artist": artist,
                    "active": True,
                })
                continue
            s_st = "idle"
            s_title = ""
            s_artist = ""
            try:
                spb = sess.get_playback_info()
                s_st = _map_playback_status(getattr(spb, "playback_status", 0) if spb else 0)
            except Exception:
                pass
            try:
                sprops = await asyncio.wait_for(sess.try_get_media_properties_async(), timeout=0.35)
                if sprops is not None:
                    s_title = str(getattr(sprops, "title", "") or "").strip()
                    s_artist = str(getattr(sprops, "artist", "") or "").strip()
            except Exception:
                pass
            session_items.append({
                "index": s_i,
                "app_name": s_app,
                "status": s_st,
                "title": s_title,
                "artist": s_artist,
                "active": False,
            })

        # Record track transitions into in-session recently played history
        if has_media and title:
            sig = "%s|%s|%s" % (app_name.lower(), title.lower(), artist.lower())
            with self._lock:
                if sig != self._last_track_sig:
                    self._last_track_sig = sig
                    self._recent_tracks = [
                        t for t in self._recent_tracks
                        if ("%s|%s|%s" % (
                            t.get("app_name", "").lower(),
                            t.get("title", "").lower(),
                            t.get("artist", "").lower(),
                        )) != sig
                    ]
                    self._recent_tracks.insert(0, {
                        "title": title,
                        "artist": artist,
                        "app_name": app_name,
                        "time": time.strftime("%H:%M"),
                    })
                    if len(self._recent_tracks) > 8:
                        self._recent_tracks = self._recent_tracks[:8]
                recent_snap = list(self._recent_tracks)
        else:
            with self._lock:
                recent_snap = list(self._recent_tracks)

        return {
            "has_media": bool(has_media),
            "status": status,
            "title": title,
            "artist": artist,
            "album": album,
            "app_name": app_name,
            "position_sec": float(pos_sec),
            "duration_sec": float(duration_sec),
            "can_seek": bool(can_seek),
            "thumbnail_bytes": thumb_bytes,
            "thumbnail_key": thumb_key,
            "session_index": int(idx),
            "session_count": len(sessions),
            "sessions": session_names,
            "session_items": session_items,
            "recent_tracks": recent_snap,
        }

    def poll(self) -> dict:
        vol, muted, vol_ok = self.get_volume()
        base = {
            "has_media": False,
            "smtc_available": bool(self._smtc_available),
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
            "session_items": [],
            "recent_tracks": list(self._recent_tracks),
            "vol": float(vol),
            "muted": bool(muted),
            "vol_available": bool(vol_ok),
            "is_live": False,
            "bridge_connected": False,
            "bridge_source": "",
            "queue": [],
            "app_volumes": [],
        }
        if self._stopped:
            return base
        if self._smtc_available:
            smtc_data = self._run_async(self._poll_smtc_async(), timeout=2.5)
            if isinstance(smtc_data, dict):
                base.update(smtc_data)

        # Merge browser extension bridge state (YouTube / YT Music / SoundCloud / Spotify Web)
        b_state = None
        bridge = self._ensure_bridge()
        smtc_title = str(base.get("title") or "") if base.get("has_media") else ""
        if bridge is not None:
            try:
                b_state = bridge.get_fresh_state(max_age_sec=8.0, title=smtc_title)
                connected_state = b_state or (smtc_title and bridge.get_fresh_state(max_age_sec=8.0))
                if connected_state:
                    base["bridge_connected"] = True
                    if connected_state.get("update_required"):
                        base["bridge_update_required"] = True
            except Exception:
                b_state = None

        use_bridge = False
        if isinstance(b_state, dict) and b_state:
            app_low = str(base.get("app_name", "") or "").lower()
            is_browser = any(
                b in app_low
                for b in ("browser", "zen", "firefox", "chrome", "edge", "brave", "opera", "vivaldi", "arc", "spotify")
            )
            use_bridge = not base.get("has_media") or bool(smtc_title.strip()) or is_browser

        if use_bridge:
            base["bridge_source"] = str(b_state.get("source") or "")
            base["bridge_queue_kind"] = str(b_state.get("queue_kind") or "queue")
            base["bridge_client_id"] = b_state.get("client_id", "")
            base["is_live"] = bool(b_state.get("is_live", False))
            try:
                b_pos = max(0.0, float(b_state.get("position_sec", 0.0) or 0.0))
            except (TypeError, ValueError):
                b_pos = 0.0
            try:
                b_dur = max(0.0, float(b_state.get("duration_sec", 0.0) or 0.0))
            except (TypeError, ValueError):
                b_dur = 0.0
            if base["is_live"]:
                base["duration_sec"] = 0.0
                base["position_sec"] = b_pos
                base["can_seek"] = False
            elif b_dur > 0.0:
                base["duration_sec"] = b_dur
                base["position_sec"] = min(b_pos, b_dur)
                base["can_seek"] = bool(b_state.get("can_seek", True))
            q_raw = b_state.get("queue")
            if isinstance(q_raw, list):
                base["queue"] = list(q_raw)
            base["suggestions"] = list(b_state.get("suggestions") or [])
            if not base.get("has_media"):
                b_st = str(b_state.get("status") or "idle").lower()
                b_tit = str(b_state.get("title") or "").strip()
                if b_tit or b_st in ("playing", "paused"):
                    base["has_media"] = True
                    base["status"] = b_st if b_st in ("playing", "paused", "stopped") else "playing"
                    base["title"] = b_tit
                    base["artist"] = str(b_state.get("artist") or "").strip()
                    base["app_name"] = base["bridge_source"] or "Browser"
            with self._lock:
                self._bridge_active = True
                self._bridge_can_seek = bool(base["can_seek"])
                self._bridge_client_id = base["bridge_client_id"]
        else:
            with self._lock:
                self._bridge_active = False
                self._bridge_can_seek = False
                self._bridge_client_id = ""

        # Refresh Per-App Audio Mixer list (1.5s cache)
        now_m = time.monotonic()
        with self._lock:
            need_app_vol = (self._app_vol_cache_ts == 0.0) or ((now_m - self._app_vol_cache_ts) >= 1.5)
        if need_app_vol:
            mixer = self._ensure_mixer()
            vols = None
            if mixer is not None:
                try:
                    vols = mixer.list_app_volumes()
                except Exception:
                    vols = None
            with self._lock:
                self._app_vol_cache = list(vols) if isinstance(vols, list) else []
                self._app_vol_cache_ts = now_m
        with self._lock:
            base["app_volumes"] = list(self._app_vol_cache)
        return base

    async def _media_cmd_async(self, method_name: str) -> bool:
        mgr = await self._get_manager_async()
        if mgr is None:
            return False
        try:
            raw_sessions = mgr.get_sessions()
            sessions = list(raw_sessions) if raw_sessions is not None else []
            if not sessions:
                return False
            cur_session = mgr.get_current_session()
            target, _ = self._select_session(sessions, cur_session)
            if target is None:
                return False
            fn = getattr(target, method_name, None)
            if fn is None:
                return False
            res = await asyncio.wait_for(fn(), timeout=1.5)
            return bool(res)
        except Exception:
            self._mgr = None
            return False

    def play_pause(self) -> bool:
        if self._smtc_available and not self._stopped:
            ok = self._run_async(self._media_cmd_async("try_toggle_play_pause_async"), timeout=2.0)
            if ok:
                return True
        return _send_media_vk(_VK_MEDIA_PLAY_PAUSE)

    def next_track(self) -> bool:
        if self._smtc_available and not self._stopped:
            ok = self._run_async(self._media_cmd_async("try_skip_next_async"), timeout=2.0)
            if ok:
                return True
        return _send_media_vk(_VK_MEDIA_NEXT_TRACK)

    def prev_track(self) -> bool:
        if self._smtc_available and not self._stopped:
            ok = self._run_async(self._media_cmd_async("try_skip_previous_async"), timeout=2.0)
            if ok:
                return True
        return _send_media_vk(_VK_MEDIA_PREV_TRACK)

    async def _seek_fraction_async(self, frac: float) -> bool:
        mgr = await self._get_manager_async()
        if mgr is None:
            return False
        try:
            raw_sessions = mgr.get_sessions()
            sessions = list(raw_sessions) if raw_sessions is not None else []
            if not sessions:
                return False
            cur_session = mgr.get_current_session()
            target, _ = self._select_session(sessions, cur_session)
            if target is None:
                return False
            tl = target.get_timeline_properties()
            if tl is None:
                return False
            start_sec = _timedelta_to_sec(getattr(tl, "start_time", None))
            end_sec = _timedelta_to_sec(getattr(tl, "end_time", None))
            duration_sec = (end_sec - start_sec) if end_sec > start_sec else max(0.0, end_sec)
            if duration_sec <= 0.0:
                return False
            target_sec = (start_sec if end_sec > start_sec else 0.0) + (frac * duration_sec)
            ticks = max(0, int(round(target_sec * 10_000_000)))
            res = await asyncio.wait_for(
                target.try_change_playback_position_async(ticks),
                timeout=1.5,
            )
            return bool(res)
        except Exception:
            self._mgr = None
            return False

    def seek_fraction(self, frac: float) -> bool:
        try:
            val = max(0.0, min(1.0, float(frac)))
        except Exception:
            return False
        if self._stopped:
            return False
        with self._lock:
            use_bridge = self._bridge_active and self._bridge_can_seek
            client_id = self._bridge_client_id
        if use_bridge:
            bridge = self._ensure_bridge()
            if bridge is not None:
                try:
                    if bridge.enqueue_command({"type": "seek_fraction", "value": val, "client_id": client_id}):
                        return True
                except Exception:
                    pass
        if not self._smtc_available:
            return False
        res = self._run_async(self._seek_fraction_async(val), timeout=2.0)
        return bool(res)

    def play_queue_index(self, idx: int, client_id="", url="", title="") -> bool:
        if self._stopped:
            return False
        try:
            q_idx = int(idx)
        except (TypeError, ValueError):
            return False
        if q_idx < 0:
            return False
        bridge = self._ensure_bridge()
        if bridge is None:
            return False
        try:
            return bool(bridge.enqueue_command({
                "type": "play_queue_index", "index": q_idx,
                "client_id": client_id, "url": url, "title": title,
            }))
        except Exception:
            return False

    async def _session_count_async(self):
        mgr = await self._get_manager_async()
        if mgr is None:
            return None
        try:
            raw_sessions = mgr.get_sessions()
            return len(list(raw_sessions)) if raw_sessions is not None else 0
        except Exception:
            self._mgr = None
            return None

    def select_session(self, index: int) -> int:
        with self._lock:
            count = self._last_session_count
            if count <= 0:
                self._selected_idx = 0
                self._manual_idx = None
                return 0
            nxt = max(0, min(count - 1, int(index)))
            self._selected_idx = nxt
            self._manual_idx = nxt
            return nxt

    def cycle_session(self, delta: int = 1) -> int:
        count = None
        if self._smtc_available and not self._stopped:
            count = self._run_async(self._session_count_async(), timeout=1.5)
        with self._lock:
            if count is None:
                count = self._last_session_count
            else:
                self._last_session_count = count
            if count <= 0:
                self._manual_idx = None
                self._selected_idx = 0
                return 0
            step = int(delta)
            new_idx = (self._selected_idx + step) % count
            self._manual_idx = new_idx
            self._selected_idx = new_idx
            return new_idx

    @staticmethod
    def get_volume() -> tuple:
        def _read(vol_ptr: int):
            lvl = ctypes.c_float(0.0)
            get_vol = _com_vtable_fn(
                vol_ptr, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_float)
            )
            hr_v = get_vol(vol_ptr, ctypes.byref(lvl))
            if hr_v < 0:
                return None
            muted = wintypes.BOOL(0)
            get_mute = _com_vtable_fn(
                vol_ptr, 15, ctypes.c_long, ctypes.POINTER(wintypes.BOOL)
            )
            hr_m = get_mute(vol_ptr, ctypes.byref(muted))
            if hr_m < 0:
                return None
            vol_clamped = max(0.0, min(1.0, float(lvl.value)))
            return (vol_clamped, bool(muted.value), True)

        ok, res = _with_audio_endpoint(_read)
        if ok and res is not None:
            return res
        return (0.0, False, False)

    @staticmethod
    def set_volume(frac: float) -> bool:
        try:
            val = max(0.0, min(1.0, float(frac)))
        except Exception:
            return False

        def _write(vol_ptr: int):
            set_vol = _com_vtable_fn(
                vol_ptr, 7, ctypes.c_long, ctypes.c_float, ctypes.c_void_p
            )
            hr = set_vol(vol_ptr, ctypes.c_float(val), None)
            if hr < 0:
                return False
            if val > 0.0:
                muted = wintypes.BOOL(0)
                get_mute = _com_vtable_fn(
                    vol_ptr, 15, ctypes.c_long, ctypes.POINTER(wintypes.BOOL)
                )
                if get_mute(vol_ptr, ctypes.byref(muted)) >= 0 and bool(muted.value):
                    set_mute = _com_vtable_fn(
                        vol_ptr, 14, ctypes.c_long, wintypes.BOOL, ctypes.c_void_p
                    )
                    set_mute(vol_ptr, 0, None)
            return True

        ok, res = _with_audio_endpoint(_write)
        return bool(ok and res)

    @staticmethod
    def toggle_mute() -> bool:
        def _toggle(vol_ptr: int):
            muted = wintypes.BOOL(0)
            get_mute = _com_vtable_fn(
                vol_ptr, 15, ctypes.c_long, ctypes.POINTER(wintypes.BOOL)
            )
            hr = get_mute(vol_ptr, ctypes.byref(muted))
            if hr < 0:
                return False
            new_state = 0 if bool(muted.value) else 1
            set_mute = _com_vtable_fn(
                vol_ptr, 14, ctypes.c_long, wintypes.BOOL, ctypes.c_void_p
            )
            hr2 = set_mute(vol_ptr, new_state, None)
            return hr2 >= 0

        ok, res = _with_audio_endpoint(_toggle)
        if ok and res:
            return True
        return _send_media_vk(_VK_VOLUME_MUTE)

    @staticmethod
    def _norm_pids(pids) -> list:
        if isinstance(pids, int):
            return [pids] if pids > 0 else []
        out = []
        try:
            for pid in pids:
                pi = int(pid)
                if pi > 0:
                    out.append(pi)
        except Exception:
            return []
        return out

    def set_app_volume(self, pids, frac: float) -> bool:
        if self._stopped:
            return False
        pid_list = self._norm_pids(pids)
        if not pid_list:
            return False
        try:
            val = max(0.0, min(1.0, float(frac)))
        except Exception:
            return False
        mixer = self._ensure_mixer()
        if mixer is None:
            return False
        try:
            ok = bool(mixer.set_app_volume(pid_list, val))
        except Exception:
            return False
        if ok:
            with self._lock:
                self._app_vol_cache_ts = 0.0
        return ok

    def set_app_mute(self, pids, muted: bool) -> bool:
        if self._stopped:
            return False
        pid_list = self._norm_pids(pids)
        if not pid_list:
            return False
        mixer = self._ensure_mixer()
        if mixer is None:
            return False
        try:
            ok = bool(mixer.set_app_mute(pid_list, bool(muted)))
        except Exception:
            return False
        if ok:
            with self._lock:
                self._app_vol_cache_ts = 0.0
        return ok

    def toggle_app_mute(self, pids, app_key=None) -> bool:
        if self._stopped:
            return False
        pid_list = self._norm_pids(pids)
        if not pid_list:
            return False
        cur_muted = False
        with self._lock:
            for item in self._app_vol_cache:
                if (app_key and item.get("key") == app_key) or (
                    set(item.get("pids") or []) & set(pid_list)
                ):
                    cur_muted = bool(item.get("muted"))
                    break
        return self.set_app_mute(pid_list, not cur_muted)

    def stop(self) -> None:
        self._stopped = True
        with self._loop_lock:
            loop = self._loop
            th = self._loop_thread
            self._loop = None
            self._loop_thread = None
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:
                pass
        if th is not None and th.is_alive() and th is not threading.current_thread():
            try:
                th.join(timeout=1.5)
            except Exception:
                pass
        with self._ext_lock:
            bridge = self._bridge
            self._bridge = None
            mixer = self._mixer
            self._mixer = None
        if bridge is not None:
            try:
                bridge.stop()
            except Exception:
                pass
        if mixer is not None:
            fn = getattr(mixer, "stop", None) or getattr(mixer, "close", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
        with self._lock:
            self._mgr = None
            self._thumb_cache.clear()
            self._thumb_order.clear()
            self._manual_idx = None
            self._selected_idx = 0
            self._last_session_count = 0
            self._bridge_active = False
            self._bridge_can_seek = False
            self._app_vol_cache = []
            self._app_vol_cache_ts = 0.0
