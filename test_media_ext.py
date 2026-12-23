"""Independent contract tests for Nochi media extension and browser bridge."""

import http.client
import json
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _http_request(port, method, path, body=None, headers=None):
    """Send an HTTP request to 127.0.0.1:port and return (status, resp_headers, resp_body)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        req_headers = dict(headers or {})
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, raw
    finally:
        conn.close()


def _sample_soundcloud_payload():
    """Return a sample SoundCloud queue state payload."""
    return {
        "source": "soundcloud",
        "title": "Track 1",
        "artist": "Artist 1",
        "is_playing": True,
        "position_sec": 95,
        "duration_sec": 240,
        "can_seek": True,
        "queue_index": 0,
        "queue": [
            {"index": 0, "title": "Track 1", "artist": "Artist 1", "duration_sec": 240},
            {"index": 1, "title": "Track 2", "artist": "Artist 2", "duration_sec": 180},
            {"index": 2, "title": "Track 3", "artist": "Artist 3", "duration_sec": 210},
        ],
    }


def test_bridge_server_lifecycle():
    """Verify MediaBridgeServer startup, /health, CORS OPTIONS, /state POST, and get_fresh_state."""
    from nochi_media_ext import MediaBridgeServer

    server = MediaBridgeServer(host="127.0.0.1", port=0)
    server.start()
    try:
        port = server.port
        assert isinstance(port, int) and port > 0, f"Invalid bound port: {port!r}"

        # 1. GET /health
        status, _, raw = _http_request(port, "GET", "/health")
        assert status == 200, f"GET /health expected 200, got {status}"
        health_data = json.loads(raw.decode("utf-8"))
        assert isinstance(health_data, dict), "GET /health must return JSON object"

        # 2. OPTIONS /state CORS allowed origin
        status, hdrs, _ = _http_request(
            port,
            "OPTIONS",
            "/state",
            headers={
                "Origin": "https://soundcloud.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert status in (200, 204), f"OPTIONS /state allowed origin expected 200/204, got {status}"
        allow_origin = hdrs.get("access-control-allow-origin", "")
        assert allow_origin == "https://soundcloud.com", (
            f"Expected Access-Control-Allow-Origin=https://soundcloud.com, got {allow_origin!r}"
        )

        # 3. OPTIONS /state CORS disallowed origin
        status_evil, hdrs_evil, _ = _http_request(
            port,
            "OPTIONS",
            "/state",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        evil_allow = hdrs_evil.get("access-control-allow-origin", "")
        assert evil_allow not in ("https://evil.example", "*"), (
            f"Disallowed origin received CORS allow header: {evil_allow!r}"
        )
        assert status_evil in (403, 400, 200, 204), f"Unexpected status for evil origin: {status_evil}"

        # 4. POST /state with SoundCloud queue
        payload = _sample_soundcloud_payload()
        body = json.dumps(payload).encode("utf-8")
        status, _, raw = _http_request(
            port,
            "POST",
            "/state",
            body=body,
            headers={
                "Content-Type": "application/json",
                "Origin": "https://soundcloud.com",
            },
        )
        assert status == 200, f"POST /state expected 200, got {status}"

        state = server.get_fresh_state()
        assert isinstance(state, dict), f"get_fresh_state() expected dict, got {type(state).__name__}"
        assert state.get("position_sec") == 95, f"Expected position_sec=95, got {state.get('position_sec')!r}"
        assert state.get("duration_sec") == 240, f"Expected duration_sec=240, got {state.get('duration_sec')!r}"
        assert state.get("can_seek") is True, f"Expected can_seek=True, got {state.get('can_seek')!r}"
        queue = state.get("queue")
        assert isinstance(queue, list) and len(queue) == 3, f"Expected 3 queue items, got {queue!r}"

        youtube = {
            "source": "youtube", "duration_sec": 218, "position_sec": 126,
            "queue": [{"index": 0, "title": "First", "duration_sec": 34365}],
            "suggestions": [{"index": 1, "title": "Second", "duration_sec": 76425}],
        }
        for protocol in (None, 2):
            payload = dict(youtube, protocol_version=protocol)
            if protocol == 2:
                payload["queue"] = [
                    {"index": 0, "title": "First", "duration_sec": 572},
                    {"index": 2, "title": "Long video", "duration_sec": 3932},
                ]
                payload["suggestions"] = [{"index": 1, "title": "Second", "duration_sec": 264}]
            status, _, _ = _http_request(
                port, "POST", "/state", body=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Origin": "https://www.youtube.com"},
            )
            assert status == 200
            matched = server.get_fresh_state()
            assert (matched["position_sec"], matched["duration_sec"]) == (126, 218)
            assert matched["update_required"] == (protocol is None)
            durations = [row["duration_sec"] for row in matched["queue"] + matched["suggestions"]]
            assert durations == ([0, 0] if protocol is None else [572, 3932, 264])

        # 5. Spotify Desktop (Spicetify xpui.app.spotify.com) CORS + Up Next + Suggestions
        sp_origin = "https://xpui.app.spotify.com"
        status_sp_opt, hdrs_sp_opt, _ = _http_request(
            port, "OPTIONS", "/state",
            headers={"Origin": sp_origin, "Access-Control-Request-Method": "POST"},
        )
        assert status_sp_opt in (200, 204), f"OPTIONS Spotify expected 200/204, got {status_sp_opt}"
        assert hdrs_sp_opt.get("access-control-allow-origin") == sp_origin
        sp_payload = {
            "source": "spotify",
            "client_id": "spicetify-test",
            "title": "Dance Now (feat. Kenny Mason)",
            "artist": "JID",
            "status": "playing",
            "position_sec": 12.5,
            "duration_sec": 228.0,
            "can_seek": True,
            "queue": [
                {
                    "index": 0,
                    "title": "151 Rum",
                    "artist": "JID",
                    "duration_sec": 157.0,
                    "thumbnail": "https://i.scdn.co/image/ab67616d0000b273test",
                    "url": "https://open.spotify.com/track/151rumtest",
                }
            ],
            "suggestions": [
                {
                    "index": 1,
                    "title": "Surround Sound",
                    "artist": "JID",
                    "duration_sec": 229.0,
                    "thumbnail": "https://i.scdn.co/image/ab67616d0000b273test2",
                    "url": "https://open.spotify.com/track/surroundtest",
                }
            ],
        }
        status_sp, _, _ = _http_request(
            port, "POST", "/state",
            body=json.dumps(sp_payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": sp_origin},
        )
        assert status_sp == 200, f"POST Spotify expected 200, got {status_sp}"
        sp_state = server.get_fresh_state(title="Dance Now (feat. Kenny Mason)")
        assert sp_state is not None and sp_state["source"] == "spotify"
        assert len(sp_state["queue"]) == 1 and sp_state["queue"][0]["title"] == "151 Rum"
        assert len(sp_state["suggestions"]) == 1 and sp_state["suggestions"][0]["title"] == "Surround Sound"
    finally:
        server.stop()


def test_bridge_command_roundtrip():
    """Verify enqueue_command returns queued commands once on POST /state and clears thereafter."""
    from nochi_media_ext import MediaBridgeServer

    server = MediaBridgeServer(host="127.0.0.1", port=0)
    server.start()
    try:
        port = server.port
        server.enqueue_command({"type": "seek_fraction", "value": 0.5})
        server.enqueue_command({"type": "play_queue_index", "index": 2})

        body = json.dumps(_sample_soundcloud_payload()).encode("utf-8")
        headers = {"Content-Type": "application/json", "Origin": "https://soundcloud.com"}

        status, _, raw = _http_request(port, "POST", "/state", body=body, headers=headers)
        assert status == 200, f"First POST /state expected 200, got {status}"
        resp_data = json.loads(raw.decode("utf-8"))
        cmds = resp_data.get("commands")
        assert isinstance(cmds, list) and len(cmds) == 2, f"Expected 2 commands, got {cmds!r}"
        assert cmds[0].get("type") == "seek_fraction" and cmds[0].get("value") == 0.5, (
            f"Unexpected first command: {cmds[0]!r}"
        )
        assert cmds[1].get("type") == "play_queue_index" and cmds[1].get("index") == 2, (
            f"Unexpected second command: {cmds[1]!r}"
        )

        status2, _, raw2 = _http_request(port, "POST", "/state", body=body, headers=headers)
        assert status2 == 200, f"Second POST /state expected 200, got {status2}"
        resp_data2 = json.loads(raw2.decode("utf-8"))
        assert resp_data2.get("commands") == [], (
            f"Expected empty commands on second POST, got {resp_data2.get('commands')!r}"
        )

        def post_tab(client, title, **extra):
            payload = dict(_sample_soundcloud_payload(), client_id=client, title=title, **extra)
            status, _, raw = _http_request(
                port, "POST", "/state", body=json.dumps(payload).encode("utf-8"), headers=headers,
            )
            assert status == 200
            return json.loads(raw)["commands"]

        suggested = [{"index": 3, "title": "Suggested track", "duration_sec": 155}]
        post_tab("tab-a", "Playing track", suggestions=suggested)
        post_tab("tab-b", "Different track")
        matched = server.get_fresh_state(title="Playing track")
        assert matched["client_id"] == "tab-a"
        assert matched["suggestions"][0]["duration_sec"] == 155 and len(matched["queue"]) == 3
        assert server.get_fresh_state(title="Missing track") is None
        cmd = {"type": "play_queue_index", "index": 3, "client_id": "tab-a"}
        assert server.enqueue_command(cmd)
        assert post_tab("tab-b", "Different track") == []
        assert post_tab("tab-a", "Playing track") == [cmd]
    finally:
        server.stop()


def test_bridge_stale_and_invalid():
    """Verify stale state returns None, invalid JSON returns 400, and oversized body returns 413."""
    from nochi_media_ext import MediaBridgeServer

    server = MediaBridgeServer(host="127.0.0.1", port=0)
    server.start()
    try:
        port = server.port
        headers = {"Content-Type": "application/json", "Origin": "https://soundcloud.com"}

        # Post valid state, then wait briefly so max_age_sec=0.0 is strictly stale
        body = json.dumps(_sample_soundcloud_payload()).encode("utf-8")
        status, _, _ = _http_request(port, "POST", "/state", body=body, headers=headers)
        assert status == 200, f"Valid POST /state expected 200, got {status}"
        time.sleep(0.02)
        stale_state = server.get_fresh_state(max_age_sec=0.0)
        assert stale_state is None, f"Expected None for max_age_sec=0.0, got {stale_state!r}"

        # Invalid JSON -> HTTP 400
        status_bad, _, _ = _http_request(
            port,
            "POST",
            "/state",
            body=b"{invalid json",
            headers=headers,
        )
        assert status_bad == 400, f"Invalid JSON expected HTTP 400, got {status_bad}"

        # Body > 128KB -> HTTP 413
        oversized = b"a" * (128 * 1024 + 1024)
        status_big, _, _ = _http_request(
            port,
            "POST",
            "/state",
            body=oversized,
            headers=headers,
        )
        assert status_big == 413, f"Oversized body expected HTTP 413, got {status_big}"
    finally:
        server.stop()


def test_per_app_audio_mixer_smoke():
    """Verify PerAppAudioMixer.list_app_volumes() schema and set_app_volume([], 0.5) safety."""
    from nochi_media_ext import PerAppAudioMixer

    mixer = PerAppAudioMixer()
    apps = mixer.list_app_volumes()
    assert isinstance(apps, list), f"list_app_volumes() expected list, got {type(apps).__name__}"

    for entry in apps:
        assert isinstance(entry, dict), f"Each app entry must be dict, got {type(entry).__name__}"
        for req_key in ("key", "name", "pids", "vol", "muted"):
            assert req_key in entry, f"Missing required key {req_key!r} in {entry!r}"
        assert isinstance(entry["key"], str) and entry["key"], f"Invalid key: {entry['key']!r}"
        assert isinstance(entry["name"], str), f"Invalid name: {entry['name']!r}"
        assert isinstance(entry["pids"], list), f"Invalid pids: {entry['pids']!r}"
        vol = entry["vol"]
        assert isinstance(vol, (int, float)) and 0.0 <= float(vol) <= 1.0, f"Volume out of 0..1: {vol!r}"
        assert isinstance(entry["muted"], bool), f"muted must be bool, got {entry['muted']!r}"

    mixer.set_app_volume([], 0.5)


def test_browser_bridge_files():
    """Verify browser_bridge manifest, background.js, content.js, and INSTALL.md."""
    bridge_dir = os.path.join(BASE_DIR, "browser_bridge")
    manifest_path = os.path.join(bridge_dir, "manifest.json")
    bg_path = os.path.join(bridge_dir, "background.js")
    content_path = os.path.join(bridge_dir, "content.js")
    install_path = os.path.join(bridge_dir, "INSTALL.md")

    for p in (manifest_path, bg_path, content_path, install_path):
        assert os.path.isfile(p), f"Missing required file: {p}"

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    assert isinstance(manifest, dict), "manifest.json must be a JSON object"

    gecko = (
        manifest.get("browser_specific_settings", {}).get("gecko")
        or manifest.get("applications", {}).get("gecko")
        or {}
    )
    gecko_id = gecko.get("id", "")
    assert isinstance(gecko_id, str) and len(gecko_id.strip()) > 0, (
        "manifest.json must define gecko.id"
    )

    perms = list(manifest.get("permissions", []) or []) + list(manifest.get("host_permissions", []) or [])
    bridge_urls = [
        p for p in perms if isinstance(p, str) and ("127.0.0.1" in p or "localhost" in p)
    ]
    assert bridge_urls, "manifest.json must include 127.0.0.1:38471 permission"
    for bu in bridge_urls:
        assert "127.0.0.1:38471" in bu, f"Unexpected local bridge host permission: {bu!r}"
    assert "<all_urls>" not in perms and "*://*/*" not in perms, (
        "manifest.json must not request wildcard all_urls permission"
    )

    with open(content_path, "r", encoding="utf-8") as f:
        content_js = f.read().lower()
    assert "soundcloud" in content_js, "content.js must include SoundCloud selectors/logic"
    assert "youtube" in content_js, "content.js must include YouTube selectors/logic"


def main():
    tests = [
        ("test_bridge_server_lifecycle", test_bridge_server_lifecycle),
        ("test_bridge_command_roundtrip", test_bridge_command_roundtrip),
        ("test_bridge_stale_and_invalid", test_bridge_stale_and_invalid),
        ("test_per_app_audio_mixer_smoke", test_per_app_audio_mixer_smoke),
        ("test_browser_bridge_files", test_browser_bridge_files),
    ]

    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
            passed += 1
        except Exception as exc:
            print(f"[FAIL] {name}: {exc}")
            failed += 1

    print(f"Summary: {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
