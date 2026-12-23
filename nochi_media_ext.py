"""
Nochi Media Extension Bridge & Per-App Audio Mixer.

Pure Python stdlib + ctypes, 100% ASCII.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_log = logging.getLogger("nochi.media_ext")

_MAX_STATE_BODY_BYTES = 128 * 1024  # 128 KB
_MAX_QUEUE_ITEMS = 20
_MAX_COMMAND_QUEUE = 16
_YOUTUBE_DURATION_PROTOCOL = 2

_ALLOWED_EXACT_ORIGINS = frozenset({
    "https://www.youtube.com",
    "https://music.youtube.com",
    "https://soundcloud.com",
    "https://open.spotify.com",
    "https://xpui.app.spotify.com",
})
_ALLOWED_PREFIX_ORIGINS = (
    "moz-extension://",
    "chrome-extension://",
)


def _is_origin_allowed(origin: str) -> bool:
    if not origin:
        return False
    norm = origin.strip().rstrip("/")
    if norm in _ALLOWED_EXACT_ORIGINS:
        return True
    return norm.startswith(_ALLOWED_PREFIX_ORIGINS)


def _clamp_float(val, lo: float = 0.0, hi: float = 1e9, default: float = 0.0) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    if f < lo:
        return lo
    if f > hi:
        return hi
    return f


def _safe_str(val, max_len: int = 512) -> str:
    if val is None:
        return ""
    s = str(val)
    if len(s) > max_len:
        return s[:max_len]
    return s


def _safe_https_url(val, max_len: int = 512) -> str:
    s = _safe_str(val, max_len).strip()
    if s.startswith("//"):
        s = "https:" + s
    if s.startswith("https://"):
        return s[:max_len]
    return ""


def _normalize_queue_item(item, fallback_idx: int) -> dict | None:
    if not isinstance(item, dict):
        return None
    try:
        idx = int(item.get("index", fallback_idx))
    except (TypeError, ValueError):
        idx = fallback_idx
    return {
        "index": idx,
        "title": _safe_str(item.get("title", ""), 256),
        "artist": _safe_str(item.get("artist", ""), 256),
        "duration_sec": _clamp_float(item.get("duration_sec", 0.0), 0.0, 864000.0, 0.0),
        "active": bool(item.get("active", False)),
        "thumbnail": _safe_https_url(item.get("thumbnail", ""), 512),
        "url": _safe_https_url(item.get("url", ""), 512),
    }


def _normalize_queue(raw_items, trusted_duration=True) -> list[dict]:
    queue = []
    if isinstance(raw_items, list):
        for i, entry in enumerate(raw_items[:_MAX_QUEUE_ITEMS]):
            norm = _normalize_queue_item(entry, i)
            if norm is not None:
                if not trusted_duration:
                    norm["duration_sec"] = 0.0
                queue.append(norm)
    return queue


def _normalize_state_payload(data: dict) -> dict:
    source = _safe_str(data.get("source", ""), 64)
    # Legacy YouTube clients can concatenate two time labels into one duration.
    update_required = source == "youtube" and data.get("protocol_version") != _YOUTUBE_DURATION_PROTOCOL
    q_kind = _safe_str(data.get("queue_kind", ""), 32).strip().lower()
    if q_kind not in ("queue", "suggestions"):
        q_kind = "queue"

    return {
        "source": source,
        "title": _safe_str(data.get("title", ""), 256),
        "artist": _safe_str(data.get("artist", ""), 256),
        "position_sec": _clamp_float(data.get("position_sec", 0.0), 0.0, 864000.0, 0.0),
        "duration_sec": _clamp_float(data.get("duration_sec", 0.0), 0.0, 864000.0, 0.0),
        "is_live": bool(data.get("is_live", False)),
        "status": _safe_str(data.get("status", ""), 32),
        "can_seek": bool(data.get("can_seek", False)),
        "client_id": _safe_str(data.get("client_id", ""), 64),
        "queue": _normalize_queue(data.get("queue"), trusted_duration=not update_required),
        "suggestions": _normalize_queue(data.get("suggestions"), trusted_duration=not update_required),
        "update_required": update_required,
        "queue_kind": q_kind,
        "received_mono": time.monotonic(),
    }


class _BridgeHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address, RequestHandlerClass, bridge: "MediaBridgeServer"):
        self.bridge = bridge
        super().__init__(server_address, RequestHandlerClass)


class _BridgeRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        # Silence default stderr access logs.
        return

    def _apply_cors_headers(self) -> bool:
        origin = self.headers.get("Origin", "")
        if not origin:
            return True
        if not _is_origin_allowed(origin):
            return False
        self.send_header("Access-Control-Allow-Origin", origin.strip())
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        return True

    def _send_json(self, code: int, payload: dict, origin_ok: bool = True) -> None:
        body = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        self.send_response(code)
        if origin_ok:
            self._apply_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        origin = self.headers.get("Origin", "")
        if origin and not _is_origin_allowed(origin):
            self._send_json(403, {"ok": False, "error": "origin_not_allowed"}, origin_ok=False)
            return
        self.send_response(204)
        self._apply_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        origin = self.headers.get("Origin", "")
        if origin and not _is_origin_allowed(origin):
            self._send_json(403, {"ok": False, "error": "origin_not_allowed"}, origin_ok=False)
            return

        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send_json(200, {
                "ok": True,
                "app": "nochi",
                "port": self.server.bridge.port,
            })
            return

        self._send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if origin and not _is_origin_allowed(origin):
            self._send_json(403, {"ok": False, "error": "origin_not_allowed"}, origin_ok=False)
            return

        path = self.path.split("?", 1)[0]
        if path != "/state":
            self._send_json(404, {"ok": False, "error": "not_found"})
            return

        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_json(411, {"ok": False, "error": "content_length_required"})
            return
        try:
            content_len = int(raw_len)
        except ValueError:
            self._send_json(400, {"ok": False, "error": "invalid_content_length"})
            return

        if content_len < 0:
            self._send_json(400, {"ok": False, "error": "invalid_content_length"})
            return
        if content_len > _MAX_STATE_BODY_BYTES:
            self._send_json(413, {"ok": False, "error": "payload_too_large"})
            return

        try:
            raw_body = self.rfile.read(content_len) if content_len > 0 else b"{}"
            data = json.loads(raw_body.decode("utf-8"))
        except Exception:
            self._send_json(400, {"ok": False, "error": "invalid_json"})
            return

        if not isinstance(data, dict):
            self._send_json(400, {"ok": False, "error": "expected_json_object"})
            return

        norm_state = _normalize_state_payload(data)
        commands = self.server.bridge._update_state_and_pop_commands(norm_state)
        self._send_json(200, {"ok": True, "commands": commands})


class MediaBridgeServer:
    """Loopback HTTP bridge for browser media extension state and commands."""

    def __init__(self, host: str = "127.0.0.1", port: int = 38471):
        # Strictly bind to loopback only.
        self.host = host if host in ("127.0.0.1", "::1", "localhost") else "127.0.0.1"
        self.port = int(port)
        self._lock = threading.Lock()
        self._server: _BridgeHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._states: dict[str, dict] = {}
        self._commands: list[tuple[float, dict]] = []

    def start(self) -> bool:
        with self._lock:
            if self._server is not None and self._thread is not None and self._thread.is_alive():
                return True
            try:
                srv = _BridgeHTTPServer((self.host, self.port), _BridgeRequestHandler, self)
            except OSError as exc:
                _log.error("MediaBridgeServer failed to bind %s:%d: %s", self.host, self.port, exc)
                return False
            except Exception as exc:
                _log.error("MediaBridgeServer unexpected start error: %s", exc)
                return False

            self.port = int(srv.server_address[1])
            thread = threading.Thread(
                target=srv.serve_forever,
                name="NochiMediaBridgeServer",
                daemon=True,
            )
            self._server = srv
            self._thread = thread
            thread.start()
            return True

    def stop(self) -> None:
        with self._lock:
            srv = self._server
            thread = self._thread
            self._server = None
            self._thread = None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            try:
                thread.join(timeout=1.5)
            except Exception:
                pass

    def is_running(self) -> bool:
        with self._lock:
            return (
                self._server is not None
                and self._thread is not None
                and self._thread.is_alive()
            )

    def _update_state_and_pop_commands(self, state: dict) -> list[dict]:
        with self._lock:
            client = state["client_id"]
            self._states.pop(client, None)
            self._states[client] = state
            if len(self._states) > 16:
                del self._states[next(iter(self._states))]
            cutoff = state["received_mono"] - 8.0
            commands, pending = [], []
            for created, cmd in self._commands:
                if created < cutoff:
                    continue
                if cmd.get("client_id", "") in ("", client):
                    commands.append(cmd)
                else:
                    pending.append((created, cmd))
            self._commands = pending
            return commands

    def get_fresh_state(self, max_age_sec: float = 8.0, title: str = "") -> dict | None:
        title = title.strip().casefold()
        with self._lock:
            cutoff = time.monotonic() - max_age_sec
            fresh = [state for state in reversed(self._states.values()) if state["received_mono"] > cutoff]
            if title:
                fresh = [state for state in fresh if state["title"].strip().casefold() == title]
            if not fresh:
                return None
            chosen = next((state for state in fresh if state["status"] == "playing"), fresh[0])
            return dict(chosen, queue=[dict(item) for item in chosen["queue"]],
                        suggestions=[dict(item) for item in chosen["suggestions"]])

    def enqueue_command(self, cmd: dict) -> bool:
        if not isinstance(cmd, dict):
            return False
        with self._lock:
            now = time.monotonic()
            self._commands = [(created, item) for created, item in self._commands if created >= now - 8.0]
            if len(self._commands) >= _MAX_COMMAND_QUEUE:
                return False
            self._commands.append((now, dict(cmd)))
            return True


# ---------------------------------------------------------------------------
# Windows Core Audio Per-App Audio Mixer (pure ctypes)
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
_IID_IAudioSessionManager2 = _make_com_guid(
    0x77AA99A0, 0x1BD6, 0x484F,
    (0x8B, 0xC7, 0x2C, 0x65, 0x4C, 0x9A, 0x9B, 0x6F),
)
_IID_IAudioSessionControl2 = _make_com_guid(
    0xBFB7FF88, 0x7239, 0x4FC9,
    (0x8F, 0xA2, 0x07, 0xC9, 0x50, 0xBE, 0x9C, 0x6D),
)
_IID_ISimpleAudioVolume = _make_com_guid(
    0x87CE5498, 0x68D6, 0x44E5,
    (0x92, 0x15, 0x6D, 0xA4, 0x7E, 0xF8, 0x83, 0xD8),
)

_CLSCTX_ALL = 23
_COINIT_MULTITHREADED = 0x0
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106 signed 32-bit HRESULT
_E_RENDER = 0
_E_CONSOLE = 0
_AUDIO_SESSION_STATE_ACTIVE = 1
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_MAX_MIXER_APPS = 6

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

try:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL
except Exception:
    _k32 = None


def _com_vtable_fn(com_ptr: int, idx: int, restype, *argtypes):
    vtable = ctypes.cast(com_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn_type = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return fn_type(vtable[idx])


def _com_release(com_ptr: int | None) -> None:
    if not com_ptr:
        return
    try:
        _com_vtable_fn(com_ptr, 2, wintypes.ULONG)(com_ptr)
    except Exception:
        pass


def _com_query_interface(com_ptr: int, iid: _COM_GUID) -> int | None:
    if not com_ptr:
        return None
    out_p = ctypes.c_void_p()
    qi = _com_vtable_fn(
        com_ptr,
        0,
        ctypes.c_long,
        ctypes.POINTER(_COM_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    )
    hr = qi(com_ptr, ctypes.byref(iid), ctypes.byref(out_p))
    if hr < 0 or not out_p.value:
        return None
    return out_p.value


def _get_process_app_name(pid: int) -> str:
    if pid <= 0 or _k32 is None:
        return ""
    handle = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        ok = _k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len))
        if not ok or not buf.value:
            return ""
        base = os.path.basename(buf.value)
        if base.lower().endswith(".exe"):
            base = base[:-4]
        return base.strip()
    except Exception:
        return ""
    finally:
        try:
            _k32.CloseHandle(handle)
        except Exception:
            pass


def _with_session_enumerator(callback):
    """Acquire default render console IAudioSessionEnumerator, invoke callback, release cleanly."""
    if _ole32 is None:
        return False, None

    hr_init = _ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
    need_uninit = hr_init in (0, 1)
    if hr_init < 0 and hr_init != _RPC_E_CHANGED_MODE:
        return False, None

    enum_p = ctypes.c_void_p()
    dev_p = ctypes.c_void_p()
    mgr_p = ctypes.c_void_p()
    sess_enum_p = ctypes.c_void_p()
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
        hr = get_default(enum_p.value, _E_RENDER, _E_CONSOLE, ctypes.byref(dev_p))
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
            ctypes.byref(_IID_IAudioSessionManager2),
            _CLSCTX_ALL,
            None,
            ctypes.byref(mgr_p),
        )
        if hr < 0 or not mgr_p.value:
            return False, None

        get_sess_enum = _com_vtable_fn(
            mgr_p.value,
            5,
            ctypes.c_long,
            ctypes.POINTER(ctypes.c_void_p),
        )
        hr = get_sess_enum(mgr_p.value, ctypes.byref(sess_enum_p))
        if hr < 0 or not sess_enum_p.value:
            return False, None

        return True, callback(sess_enum_p.value)
    except Exception:
        return False, None
    finally:
        if sess_enum_p.value:
            _com_release(sess_enum_p.value)
        if mgr_p.value:
            _com_release(mgr_p.value)
        if dev_p.value:
            _com_release(dev_p.value)
        if enum_p.value:
            _com_release(enum_p.value)
        if need_uninit:
            try:
                _ole32.CoUninitialize()
            except Exception:
                pass


class PerAppAudioMixer:
    """Windows Core Audio per-application session volume and mute controller."""

    def list_app_volumes(self) -> list[dict]:
        def _collect(sess_enum_ptr: int) -> list[dict]:
            count = ctypes.c_int(0)
            get_count = _com_vtable_fn(
                sess_enum_ptr, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int)
            )
            if get_count(sess_enum_ptr, ctypes.byref(count)) < 0 or count.value <= 0:
                return []

            get_session = _com_vtable_fn(
                sess_enum_ptr,
                4,
                ctypes.c_long,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_void_p),
            )

            grouped: dict[str, dict] = {}
            for i in range(count.value):
                ctrl_p = ctypes.c_void_p()
                ctrl2_ptr = None
                vol_ptr = None
                try:
                    if get_session(sess_enum_ptr, i, ctypes.byref(ctrl_p)) < 0 or not ctrl_p.value:
                        continue

                    ctrl2_ptr = _com_query_interface(ctrl_p.value, _IID_IAudioSessionControl2)
                    if not ctrl2_ptr:
                        continue

                    # Skip system sounds session (S_OK == 0).
                    is_sys = _com_vtable_fn(ctrl2_ptr, 15, ctypes.c_long)
                    if is_sys(ctrl2_ptr) == 0:
                        continue

                    pid = wintypes.DWORD(0)
                    get_pid = _com_vtable_fn(
                        ctrl2_ptr, 14, ctypes.c_long, ctypes.POINTER(wintypes.DWORD)
                    )
                    if get_pid(ctrl2_ptr, ctypes.byref(pid)) < 0 or pid.value == 0:
                        continue

                    app_name = _get_process_app_name(int(pid.value))
                    if not app_name:
                        continue

                    state = ctypes.c_int(0)
                    get_state = _com_vtable_fn(
                        ctrl_p.value, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int)
                    )
                    is_active = False
                    if get_state(ctrl_p.value, ctypes.byref(state)) >= 0:
                        is_active = (state.value == _AUDIO_SESSION_STATE_ACTIVE)

                    vol_ptr = _com_query_interface(ctrl_p.value, _IID_ISimpleAudioVolume)
                    if not vol_ptr:
                        continue

                    f_vol = ctypes.c_float(1.0)
                    get_vol = _com_vtable_fn(
                        vol_ptr, 4, ctypes.c_long, ctypes.POINTER(ctypes.c_float)
                    )
                    if get_vol(vol_ptr, ctypes.byref(f_vol)) < 0:
                        continue

                    b_mute = wintypes.BOOL(0)
                    get_mute = _com_vtable_fn(
                        vol_ptr, 6, ctypes.c_long, ctypes.POINTER(wintypes.BOOL)
                    )
                    if get_mute(vol_ptr, ctypes.byref(b_mute)) < 0:
                        continue

                    vol_val = _clamp_float(f_vol.value, 0.0, 1.0, 1.0)
                    muted_val = bool(b_mute.value)
                    key = app_name.lower()
                    pid_int = int(pid.value)

                    entry = grouped.get(key)
                    if entry is None:
                        grouped[key] = {
                            "key": key,
                            "name": app_name,
                            "pids": [pid_int],
                            "vol": round(vol_val, 3),
                            "muted": muted_val,
                            "active": is_active,
                        }
                    else:
                        if pid_int not in entry["pids"]:
                            entry["pids"].append(pid_int)
                        if is_active and not entry["active"]:
                            entry["active"] = True
                            entry["vol"] = round(vol_val, 3)
                            entry["muted"] = muted_val
                finally:
                    _com_release(vol_ptr)
                    _com_release(ctrl2_ptr)
                    _com_release(ctrl_p.value)

            items = list(grouped.values())
            items.sort(key=lambda x: (not x["active"], x["key"]))
            return items[:_MAX_MIXER_APPS]

        ok, result = _with_session_enumerator(_collect)
        if not ok or result is None:
            return []
        return result

    def _apply_to_pids(self, pids, action) -> bool:
        try:
            target_pids = {int(p) for p in pids if int(p) > 0}
        except (TypeError, ValueError):
            return False
        if not target_pids:
            return False

        def _update(sess_enum_ptr: int) -> bool:
            count = ctypes.c_int(0)
            get_count = _com_vtable_fn(
                sess_enum_ptr, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int)
            )
            if get_count(sess_enum_ptr, ctypes.byref(count)) < 0 or count.value <= 0:
                return False

            get_session = _com_vtable_fn(
                sess_enum_ptr,
                4,
                ctypes.c_long,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_void_p),
            )

            updated_any = False
            for i in range(count.value):
                ctrl_p = ctypes.c_void_p()
                ctrl2_ptr = None
                vol_ptr = None
                try:
                    if get_session(sess_enum_ptr, i, ctypes.byref(ctrl_p)) < 0 or not ctrl_p.value:
                        continue

                    ctrl2_ptr = _com_query_interface(ctrl_p.value, _IID_IAudioSessionControl2)
                    if not ctrl2_ptr:
                        continue

                    pid = wintypes.DWORD(0)
                    get_pid = _com_vtable_fn(
                        ctrl2_ptr, 14, ctypes.c_long, ctypes.POINTER(wintypes.DWORD)
                    )
                    if get_pid(ctrl2_ptr, ctypes.byref(pid)) < 0:
                        continue
                    if int(pid.value) not in target_pids:
                        continue

                    vol_ptr = _com_query_interface(ctrl_p.value, _IID_ISimpleAudioVolume)
                    if not vol_ptr:
                        continue

                    if action(vol_ptr):
                        updated_any = True
                finally:
                    _com_release(vol_ptr)
                    _com_release(ctrl2_ptr)
                    _com_release(ctrl_p.value)

            return updated_any

        ok, result = _with_session_enumerator(_update)
        return bool(ok and result)

    def set_app_volume(self, pids, vol: float) -> bool:
        level = _clamp_float(vol, 0.0, 1.0, -1.0)
        if level < 0.0:
            return False

        def _set_vol(vol_ptr: int) -> bool:
            set_master = _com_vtable_fn(
                vol_ptr,
                3,
                ctypes.c_long,
                ctypes.c_float,
                ctypes.c_void_p,
            )
            return set_master(vol_ptr, ctypes.c_float(level), None) >= 0

        return self._apply_to_pids(pids, _set_vol)

    def set_app_mute(self, pids, muted: bool) -> bool:
        mute_val = wintypes.BOOL(1 if muted else 0)

        def _set_mute(vol_ptr: int) -> bool:
            set_mute = _com_vtable_fn(
                vol_ptr,
                5,
                ctypes.c_long,
                wintypes.BOOL,
                ctypes.c_void_p,
            )
            return set_mute(vol_ptr, mute_val, None) >= 0

        return self._apply_to_pids(pids, _set_mute)
