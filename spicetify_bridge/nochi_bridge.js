// Nochi Media Bridge for Spotify Desktop (Spicetify Extension)
// Bridges playback state, timeline, Up Next queue, and Suggestions to 127.0.0.1:38471.

(function NochiSpotifyBridge() {
  "use strict";

  const BRIDGE_URL = "http://127.0.0.1:38471/state";
  const POLL_MS = 1000;
  const MAX_ITEMS = 20;
  const CLIENT_ID = "spicetify-" + Math.random().toString(36).slice(2, 10);

  let cachedItems = [];
  let inFlight = false;

  function toHttpsThumb(raw) {
    if (!raw || typeof raw !== "string") return "";
    const s = raw.trim();
    if (s.startsWith("https://")) return s;
    if (s.startsWith("//")) return "https:" + s;
    if (s.startsWith("spotify:image:")) {
      return "https://i.scdn.co/image/" + s.slice("spotify:image:".length);
    }
    if (s.startsWith("spotify:mosaic:")) {
      const id = s.slice("spotify:mosaic:".length);
      return id ? "https://mosaic.scdn.co/300/" + id : "";
    }
    return "";
  }

  function uriToHttpsUrl(uri) {
    if (!uri || typeof uri !== "string") return "";
    const parts = uri.split(":");
    if (parts.length === 3 && parts[0] === "spotify") {
      return "https://open.spotify.com/" + parts[1] + "/" + parts[2];
    }
    return "";
  }

  function urlToSpotifyUri(url) {
    if (!url || typeof url !== "string") return "";
    const m = url.match(/open\.spotify\.com\/(track|episode)\/([A-Za-z0-9]+)/);
    return m ? "spotify:" + m[1] + ":" + m[2] : "";
  }

  function extractArtist(meta) {
    if (!meta || typeof meta !== "object") return "";
    if (meta.artist_name) return String(meta.artist_name);
    if (Array.isArray(meta.artists) && meta.artists.length > 0) {
      return meta.artists
        .map((a) => (a && a.name ? String(a.name) : ""))
        .filter(Boolean)
        .join(", ");
    }
    if (meta.album_artist_name) return String(meta.album_artist_name);
    if (meta.show_name) return String(meta.show_name);
    return "";
  }

  function extractThumb(meta) {
    if (!meta || typeof meta !== "object") return "";
    return toHttpsThumb(
      meta.image_xlarge_url ||
      meta.image_large_url ||
      meta.image_url ||
      meta.image_small_url ||
      ""
    );
  }

  function extractDurationSec(trackObj, meta) {
    const raw =
      (meta && (meta.duration || meta.duration_ms)) ||
      (trackObj && (trackObj.duration || trackObj.duration_ms)) ||
      0;
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0) return 0;
    return n > 10000 ? n / 1000.0 : n;
  }

  function readState() {
    if (typeof Spicetify === "undefined" || !Spicetify.Player) return null;

    const data = Spicetify.Player.data || {};
    const curItem = data.item || data.track || {};
    const curMeta = curItem.metadata || {};
    const title = String(curMeta.title || curItem.name || "").trim();
    const artist = extractArtist(curMeta);

    const posMs = Number(
      typeof Spicetify.Player.getProgress === "function"
        ? Spicetify.Player.getProgress()
        : data.positionAsOfTimestamp || 0
    );
    const durMs = Number(
      typeof Spicetify.Player.getDuration === "function"
        ? Spicetify.Player.getDuration()
        : curMeta.duration || 0
    );
    const isPlaying =
      typeof Spicetify.Player.isPlaying === "function"
        ? Boolean(Spicetify.Player.isPlaying())
        : !Boolean(data.isPaused);

    const queue = [];
    const suggestions = [];
    cachedItems = [];

    const nextTracks =
      (Spicetify.Queue && Array.isArray(Spicetify.Queue.nextTracks))
        ? Spicetify.Queue.nextTracks
        : [];

    let nextIdx = 0;
    for (let i = 0; i < nextTracks.length && nextIdx < MAX_ITEMS * 2; i++) {
      const entry = nextTracks[i];
      if (!entry) continue;
      const ct = entry.contextTrack || entry;
      const meta = ct.metadata || {};
      const uri = String(ct.uri || entry.uri || "");
      const uid = String(ct.uid || entry.uid || "");
      const tTitle = String(meta.title || ct.name || "").trim();
      if (!tTitle || uri.startsWith("spotify:delimiter")) continue;

      const provider = String(entry.provider || ct.provider || "").toLowerCase();
      const isSuggested =
        provider === "autoplay" ||
        provider === "recommendation" ||
        provider === "related";

      const targetList = isSuggested ? suggestions : queue;
      if (targetList.length >= MAX_ITEMS) continue;

      const idx = nextIdx++;
      cachedItems.push({ index: idx, uri: uri, uid: uid, title: tTitle });
      targetList.push({
        index: idx,
        title: tTitle,
        artist: extractArtist(meta),
        duration_sec: extractDurationSec(ct, meta),
        active: false,
        thumbnail: extractThumb(meta),
        url: uriToHttpsUrl(uri),
      });
    }

    return {
      source: "spotify",
      client_id: CLIENT_ID,
      title: title,
      artist: artist,
      position_sec: Number.isFinite(posMs) && posMs > 0 ? posMs / 1000.0 : 0.0,
      duration_sec: Number.isFinite(durMs) && durMs > 0 ? durMs / 1000.0 : 0.0,
      is_live: false,
      status: title ? (isPlaying ? "playing" : "paused") : "idle",
      can_seek: Number.isFinite(durMs) && durMs > 0,
      queue_kind: queue.length > 0 ? "queue" : "suggestions",
      queue: queue,
      suggestions: suggestions,
    };
  }

  function handleCommand(cmd) {
    if (!cmd || typeof cmd !== "object" || typeof Spicetify === "undefined" || !Spicetify.Player) {
      return;
    }
    const action = String(cmd.type || cmd.action || "").toLowerCase();
    try {
      if (action === "play_pause") {
        Spicetify.Player.togglePlay();
        return;
      }
      if (action === "next") {
        Spicetify.Player.next();
        return;
      }
      if (action === "prev") {
        Spicetify.Player.back();
        return;
      }
      if (action === "seek_fraction") {
        const frac = Number(cmd.value);
        const durMs = Number(Spicetify.Player.getDuration ? Spicetify.Player.getDuration() : 0);
        if (Number.isFinite(frac) && Number.isFinite(durMs) && durMs > 0) {
          const clamped = Math.max(0, Math.min(1, frac));
          Spicetify.Player.seek(Math.round(clamped * durMs));
        }
        return;
      }
      if (action === "seek_sec") {
        const sec = Number(cmd.value);
        if (Number.isFinite(sec) && sec >= 0) {
          Spicetify.Player.seek(Math.round(sec * 1000));
        }
        return;
      }
      if (action === "play_queue_index") {
        const idx = Number(cmd.index);
        let hit = cachedItems.find((it) => it.index === idx);
        if (!hit && cmd.url) {
          const u = urlToSpotifyUri(String(cmd.url));
          if (u) hit = { uri: u, uid: "" };
        }
        if (!hit && cmd.title) {
          const want = String(cmd.title).trim().toLowerCase();
          hit = cachedItems.find((it) => it.title.trim().toLowerCase() === want);
        }
        if (hit && hit.uri) {
          const playerApi = Spicetify.Platform && Spicetify.Platform.PlayerAPI;
          if (playerApi && typeof playerApi.skipToNext === "function" && hit.uid) {
            playerApi.skipToNext({ uri: hit.uri, uid: hit.uid }).catch(() => {
              if (typeof Spicetify.Player.playUri === "function") {
                Spicetify.Player.playUri(hit.uri);
              }
            });
          } else if (typeof Spicetify.Player.playUri === "function") {
            Spicetify.Player.playUri(hit.uri);
          }
        }
      }
    } catch (_err) {
      // Ignore transient Spotify API errors.
    }
  }

  async function pushState() {
    if (inFlight) return;
    const payload = readState();
    if (!payload) return;
    inFlight = true;
    try {
      const resp = await fetch(BRIDGE_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (resp && resp.ok) {
        const body = await resp.json().catch(() => null);
        if (body && Array.isArray(body.commands)) {
          for (let i = 0; i < body.commands.length; i++) {
            handleCommand(body.commands[i]);
          }
        }
      }
    } catch (_err) {
      // Nochi not running or temporarily unreachable.
    } finally {
      inFlight = false;
    }
  }

  function bootstrap() {
    if (typeof Spicetify === "undefined" || !Spicetify.Player || !Spicetify.Queue) {
      setTimeout(bootstrap, 500);
      return;
    }
    try {
      Spicetify.Player.addEventListener("songchange", pushState);
      Spicetify.Player.addEventListener("onplaypause", pushState);
    } catch (_err) {
      // Polling interval below remains active as fallback.
    }
    pushState();
    setInterval(pushState, POLL_MS);
  }

  bootstrap();
})();
