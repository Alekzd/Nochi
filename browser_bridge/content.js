(() => {
  const POLL_INTERVAL_MS = 900;
  const runtimeApi = typeof browser !== "undefined" ? browser.runtime : chrome.runtime;
  const clientId = crypto.randomUUID();
  const MAX_LIST_ITEMS = 20;
  const PROTOCOL_VERSION = 2;

  let inFlight = false;
  let cachedQueueElements = [];

  function cleanText(value) {
    return (value || "").replace(/\s+/g, " ").trim();
  }

  function parseTimeToSeconds(text) {
    const match = cleanText(text).match(/^(?:(\d{1,3}):)?(\d{1,3}):([0-5]\d)$/);
    if (!match) return 0;
    if (match[1] && Number(match[2]) >= 60) return 0;
    return Number(match[1] || 0) * 3600 + Number(match[2]) * 60 + Number(match[3]);
  }

  function readDuration(element) {
    if (!element) return 0;
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    let duration = 0;
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const seconds = parseTimeToSeconds(node.nodeValue);
      if (!seconds) continue;
      if (duration && seconds !== duration) return 0;
      duration = seconds;
    }
    return duration;
  }

  function clamp(num, min, max) {
    return Math.min(max, Math.max(min, num));
  }

  function dispatchClickAtFraction(el, frac) {
    if (!el) return false;
    const rect = el.getBoundingClientRect();
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;

    const clamped = clamp(frac, 0, 1);
    const clientX = rect.left + clamped * rect.width;
    const clientY = rect.top + rect.height / 2;

    const eventInit = {
      bubbles: true,
      cancelable: true,
      view: window,
      clientX,
      clientY,
      button: 0
    };

    el.dispatchEvent(new MouseEvent("mousedown", eventInit));
    el.dispatchEvent(new MouseEvent("mouseup", eventInit));
    el.dispatchEvent(new MouseEvent("click", eventInit));
    return true;
  }

  function detectSource() {
    const host = location.hostname;
    if (host === "www.youtube.com") return "youtube";
    if (host === "music.youtube.com") return "youtube_music";
    if (host === "soundcloud.com") return "soundcloud";
    if (host === "open.spotify.com") return "spotify";
    return null;
  }

  function extractBgImageUrl(el) {
    if (!el) return "";
    if (el.tagName === "IMG") {
      const src = el.getAttribute("src") || el.currentSrc || "";
      if (src.startsWith("https://") || src.startsWith("//")) return src.startsWith("//") ? "https:" + src : src;
    }
    const bg = (el.style && el.style.backgroundImage) || "";
    const m = bg.match(/url\(["']?(https?:\/\/[^"')]+|\/\/[^"')]+)["']?\)/i);
    if (m && m[1]) {
      return m[1].startsWith("//") ? "https:" + m[1] : m[1];
    }
    return "";
  }

  function extractYouTubeVideoId(href) {
    if (!href) return "";
    try {
      const u = new URL(href, location.origin);
      const v = u.searchParams.get("v");
      if (v && /^[A-Za-z0-9_-]{6,20}$/.test(v)) return v;
      const m = u.pathname.match(/\/shorts\/([A-Za-z0-9_-]{6,20})/);
      if (m && m[1]) return m[1];
    } catch (_e) {}
    return "";
  }

  function getYouTubeLink(item) {
    return item.querySelector("a[href*='/watch?v='], a[href^='/shorts/']");
  }

  function nextItems(items, isCurrent) {
    const current = items.findIndex(isCurrent);
    return current < 0 ? [] : items.slice(current + 1);
  }

  function readYouTube() {
    const video = document.querySelector("video.html5-main-video") || document.querySelector("video");
    if (!video) return null;

    const isLive =
      !Number.isFinite(video.duration) ||
      Boolean(document.querySelector(".ytp-time-display.ytp-live"));

    const titleEl = document.querySelector("h1.ytd-watch-metadata yt-formatted-string") ||
      document.querySelector("h1.ytd-watch-metadata");
    const rawTitle = cleanText(titleEl ? titleEl.textContent : "") ||
      cleanText(document.title.replace(/\s*-\s*YouTube$/, ""));

    const channelEl = document.querySelector("#owner #channel-name a");
    const artist = cleanText(channelEl ? channelEl.textContent : "");

    const page = new URL(location.href);
    const currentId = extractYouTubeVideoId(page.href);
    const listId = page.searchParams.get("list");
    const playlistItems = Array.from(document.querySelectorAll(
      "ytd-playlist-panel-renderer:not([hidden]) ytd-playlist-panel-video-renderer"
    ));
    const related = Array.from(document.querySelectorAll(
      "#related ytd-compact-video-renderer, #related yt-lockup-view-model, ytd-watch-next-secondary-results-renderer yt-lockup-view-model"
    ));
    cachedQueueElements = [];

    function readRows(nodes, playlist) {
      const rows = [];
      const seen = new Set([currentId]);
      for (const item of nodes) {
        const row = readRow(item, playlist);
        if (!row || (!playlist && seen.has(row.videoId))) continue;
        seen.add(row.videoId);
        const {videoId, ...entry} = row;
        rows.push({...entry, index: cachedQueueElements.push(item) - 1});
        if (rows.length === MAX_LIST_ITEMS) break;
      }
      return rows;
    }

    function readRow(item, playlist) {
      const linkEl = getYouTubeLink(item);
      const href = linkEl ? (linkEl.getAttribute("href") || "") : "";
      const vid = extractYouTubeVideoId(href);
      if (!vid) return null;
      const url = new URL(href, location.origin);
      if (url.origin !== location.origin || (playlist ? url.searchParams.get("list") !== listId : url.searchParams.has("list"))) return null;
      const qTitle = cleanText(
        item.querySelector("#video-title, .yt-lockup-metadata-view-model__title, h3 a, h3")?.textContent ||
        linkEl?.getAttribute("title") || ""
      );
      if (!qTitle) return null;
      const qArtist = cleanText(
        item.querySelector("#byline, #channel-name, .ytd-channel-name, .yt-content-metadata-view-model__metadata-row")?.textContent || ""
      );
      const thumbBadges = item.querySelector("yt-thumbnail-view-model, .ytThumbnailViewModelHost");
      const duration = readDuration(item.querySelector("ytd-thumbnail-overlay-time-status-renderer"))
        || readDuration(thumbBadges?.querySelector("badge-shape, .badge-shape-wiz__text, .yt-badge-shape__text"));
      const imgEl = item.querySelector("img.yt-core-image, yt-image img, img");
      let thumb = extractBgImageUrl(imgEl);
      if (!thumb && vid) {
        thumb = "https://i.ytimg.com/vi/" + vid + "/mqdefault.jpg";
      }
      return {
        videoId: vid,
        title: qTitle,
        artist: qArtist,
        duration_sec: duration,
        active: false,
        thumbnail: thumb,
        url: url.href
      };
    }

    const upcoming = listId && currentId ? nextItems(playlistItems, (item) => {
      const link = getYouTubeLink(item);
      if (!link || extractYouTubeVideoId(link.href) !== currentId) return false;
      const itemParams = new URL(link.href).searchParams;
      const playIndex = page.searchParams.get("index");
      return itemParams.get("list") === listId
        && (item.hasAttribute("selected") || (playIndex && itemParams.get("index") === playIndex));
    }) : [];
    const queue = readRows(upcoming, true);
    const suggestions = readRows(related, false);

    const durationSec = Number.isFinite(video.duration) ? video.duration : 0;
    const positionSec = Number.isFinite(video.currentTime) ? video.currentTime : 0;

    return {
      source: "youtube",
      url: location.href,
      tab_active: document.visibilityState === "visible",
      title: rawTitle,
      artist,
      playing: !video.paused && !video.ended,
      paused: Boolean(video.paused),
      position_sec: positionSec,
      duration_sec: durationSec,
      is_live: isLive,
      queue,
      suggestions,
      timestamp_ms: Date.now()
    };
  }

  function readYouTubeMusic() {
    const video = document.querySelector("video");
    const bar = document.querySelector(".ytmusic-player-bar");
    if (!video && !bar) return null;

    const titleEl = document.querySelector(".ytmusic-player-bar .title");
    const artistEl =
      document.querySelector(".ytmusic-player-bar .byline a") ||
      document.querySelector(".ytmusic-player-bar .byline");

    const title = cleanText(titleEl ? titleEl.textContent : "") ||
      cleanText(document.title.replace(/\s*-\s*YouTube Music$/, ""));
    const artist = cleanText(artistEl ? artistEl.textContent : "");

    const rawNodes = Array.from(
      document.querySelectorAll("ytmusic-player-queue-item")
    ).slice(0, MAX_LIST_ITEMS);
    cachedQueueElements = rawNodes;

    const queue = rawNodes.map((item, index) => {
      const qTitle = cleanText(item.querySelector(".song-title")?.textContent || "");
      const qArtist = cleanText(item.querySelector(".byline")?.textContent || "");
      const qDurText = cleanText(item.querySelector(".duration")?.textContent || "");
      const thumb = extractBgImageUrl(item.querySelector("img"));
      const active = item.hasAttribute("selected");
      return {
        index,
        title: qTitle,
        artist: qArtist,
        duration_sec: parseTimeToSeconds(qDurText),
        active,
        thumbnail: thumb
      };
    });

    const durationSec = video && Number.isFinite(video.duration) ? video.duration : 0;
    const positionSec = video && Number.isFinite(video.currentTime) ? video.currentTime : 0;
    const paused = video ? Boolean(video.paused) : true;
    const isLive = video ? !Number.isFinite(video.duration) : false;

    return {
      source: "youtube_music",
      url: location.href,
      tab_active: document.visibilityState === "visible",
      title,
      artist,
      playing: video ? !video.paused && !video.ended : false,
      paused,
      position_sec: positionSec,
      duration_sec: durationSec,
      is_live: isLive,
      queue,
      timestamp_ms: Date.now()
    };
  }

  function readSoundCloud() {
    const titleEl = document.querySelector(".playbackSoundBadge__titleLink");
    const artistEl = document.querySelector(".playbackSoundBadge__lightLink");
    const playBtn = document.querySelector(".playControl");
    if (!playBtn && !titleEl) return null;

    const timePassedEl = document.querySelector(".playbackTimeline__timePassed");
    const durationEl = document.querySelector(".playbackTimeline__duration");

    const positionSec = readDuration(timePassedEl);
    const durationSec = readDuration(durationEl);

    const title = cleanText(
      (titleEl && (titleEl.getAttribute("title") || titleEl.textContent)) || ""
    );
    const artist = cleanText(
      (artistEl && (artistEl.getAttribute("title") || artistEl.textContent)) || ""
    );
    const playing = Boolean(document.querySelector(".playControl.playing"));

    const queueNodes = Array.from(
      document.querySelectorAll(".queue__itemsContainer .queueItemView")
    );
    const related = Array.from(document.querySelectorAll(
      ".relatedSoundsModule .soundBadge, .listenDetails__relatedSounds .soundBadge"
    ));
    const isCurrent = (item) => item.classList.contains("m-active") || item.classList.contains("active");
    const upcoming = queueNodes.some(isCurrent) ? nextItems(queueNodes, isCurrent) : queueNodes;
    cachedQueueElements = [];

    function readRows(nodes, suggested) {
      const rows = [];
      for (const item of nodes) {
        const row = readRow(item);
        if (!row.title || (suggested && (row.active || (row.url && row.url === titleEl?.href)))) continue;
        rows.push({...row, index: cachedQueueElements.push(item) - 1});
        if (rows.length === MAX_LIST_ITEMS) break;
      }
      return rows;
    }

    function readRow(item) {
      const qTitle = cleanText(
        item.querySelector(".queueItemView__title, .soundTitle__title, .soundBadge__titleLink, .trackItem__trackTitle")?.textContent || ""
      );
      const qArtist = cleanText(
        item.querySelector(".queueItemView__username, .soundTitle__username, .soundBadge__username, .trackItem__username")?.textContent || ""
      );
      const duration = readDuration(item.querySelector(".queueItemView__duration, .soundTitle__duration"));
      const artEl = item.querySelector("span.sc-artwork, img.sc-artwork, .image__full, img");
      const thumb = extractBgImageUrl(artEl);
      const linkEl = item.querySelector("a.soundTitle__title, a.soundBadge__titleLink, a.queueItemView__title");
      const href = linkEl ? (linkEl.getAttribute("href") || "") : "";
      return {
        title: qTitle,
        artist: qArtist,
        duration_sec: duration,
        active: isCurrent(item),
        thumbnail: thumb,
        url: href ? new URL(href, location.origin).href : ""
      };
    }
    const queue = readRows(upcoming, false);
    const suggestions = readRows(related, true);

    return {
      source: "soundcloud",
      url: location.href,
      tab_active: document.visibilityState === "visible",
      title,
      artist,
      playing,
      paused: !playing,
      position_sec: positionSec,
      duration_sec: durationSec,
      is_live: false,
      queue,
      suggestions,
      timestamp_ms: Date.now()
    };
  }

  function readSpotify() {
    const playPauseBtn = document.querySelector('[data-testid="control-button-playpause"]');
    const posEl = document.querySelector('[data-testid="playback-position"]');
    const durEl = document.querySelector('[data-testid="playback-duration"]');
    if (!playPauseBtn && !posEl) return null;

    const titleEl =
      document.querySelector('[data-testid="context-item-info-title"] a') ||
      document.querySelector('[data-testid="context-item-link"]');
    const artistContainer = document.querySelector('[data-testid="context-item-info-subtitles"]');

    const title = cleanText(titleEl ? titleEl.textContent : "");
    let artist = "";
    if (artistContainer) {
      const links = Array.from(artistContainer.querySelectorAll("a"));
      artist = links.length > 0
        ? links.map((a) => cleanText(a.textContent)).filter(Boolean).join(", ")
        : cleanText(artistContainer.textContent);
    }

    const label = cleanText(playPauseBtn ? playPauseBtn.getAttribute("aria-label") : "").toLowerCase();
    const playing = label.includes("pause") || label.includes("tạm dừng");

    cachedQueueElements = [];

    return {
      source: "spotify",
      url: location.href,
      tab_active: document.visibilityState === "visible",
      title,
      artist,
      playing,
      paused: !playing,
      position_sec: parseTimeToSeconds(posEl ? posEl.textContent : ""),
      duration_sec: parseTimeToSeconds(durEl ? durEl.textContent : ""),
      is_live: false,
      queue: [],
      timestamp_ms: Date.now()
    };
  }

  function handleYouTubeCommand(action, cmd) {
    const video = document.querySelector("video.html5-main-video") || document.querySelector("video");
    if (action === "seek_fraction") {
      const frac = Number(cmd.fraction ?? cmd.frac ?? cmd.value);
      if (video && Number.isFinite(frac) && Number.isFinite(video.duration) && video.duration > 0) {
        video.currentTime = clamp(frac, 0, 1) * video.duration;
      }
      return;
    }
    if (action === "seek_sec") {
      const sec = Number(cmd.seconds ?? cmd.sec ?? cmd.value);
      if (video && Number.isFinite(sec)) {
        const maxDur = Number.isFinite(video.duration) ? video.duration : Infinity;
        video.currentTime = clamp(sec, 0, maxDur);
      }
      return;
    }
    if (action === "play_queue_index") {
      const idx = Number(cmd.index ?? cmd.value);
      const item = cachedQueueElements[idx];
      if (item) {
        const link = getYouTubeLink(item);
        if (link) link.click();
      }
      return;
    }
    if (action === "play_pause") {
      if (video) {
        if (video.paused) video.play().catch(() => {});
        else video.pause();
      } else {
        document.querySelector(".ytp-play-button")?.click();
      }
      return;
    }
    if (action === "next_track") {
      document.querySelector(".ytp-next-button")?.click();
      return;
    }
    if (action === "prev_track") {
      document.querySelector(".ytp-prev-button")?.click();
    }
  }

  function handleYouTubeMusicCommand(action, cmd) {
    const video = document.querySelector("video");
    if (action === "seek_fraction") {
      const frac = Number(cmd.fraction ?? cmd.frac ?? cmd.value);
      if (video && Number.isFinite(frac) && Number.isFinite(video.duration) && video.duration > 0) {
        video.currentTime = clamp(frac, 0, 1) * video.duration;
      }
      return;
    }
    if (action === "seek_sec") {
      const sec = Number(cmd.seconds ?? cmd.sec ?? cmd.value);
      if (video && Number.isFinite(sec)) {
        const maxDur = Number.isFinite(video.duration) ? video.duration : Infinity;
        video.currentTime = clamp(sec, 0, maxDur);
      }
      return;
    }
    if (action === "play_queue_index") {
      const idx = Number(cmd.index ?? cmd.value);
      const item = cachedQueueElements[idx];
      if (item) {
        const target =
          item.querySelector("ytmusic-play-button-renderer, .thumbnail-overlay, a, .song-title") ||
          item;
        target.click();
      }
      return;
    }
    if (action === "play_pause") {
      const btn = document.querySelector(
        ".ytmusic-player-bar #play-pause-button, .ytmusic-player-bar tp-yt-paper-icon-button.play-pause-button"
      );
      if (btn) btn.click();
      else if (video) {
        if (video.paused) video.play().catch(() => {});
        else video.pause();
      }
      return;
    }
    if (action === "next_track") {
      document.querySelector(".ytmusic-player-bar .next-button")?.click();
      return;
    }
    if (action === "prev_track") {
      document.querySelector(".ytmusic-player-bar .previous-button")?.click();
    }
  }

  function handleSoundCloudCommand(action, cmd, state) {
    if (action === "seek_fraction") {
      const frac = Number(cmd.fraction ?? cmd.frac ?? cmd.value);
      if (Number.isFinite(frac)) {
        const wrapper = document.querySelector(".playbackTimeline__progressWrapper");
        dispatchClickAtFraction(wrapper, frac);
      }
      return;
    }
    if (action === "seek_sec") {
      const sec = Number(cmd.seconds ?? cmd.sec ?? cmd.value);
      if (Number.isFinite(sec) && state && state.duration_sec > 0) {
        const wrapper = document.querySelector(".playbackTimeline__progressWrapper");
        dispatchClickAtFraction(wrapper, sec / state.duration_sec);
      }
      return;
    }
    if (action === "play_queue_index") {
      const idx = Number(cmd.index ?? cmd.value);
      const item = cachedQueueElements[idx];
      if (item) {
        const playBtn =
          item.querySelector(".queueItemView__playButton, .sc-button-play, a.soundTitle__title, a.soundBadge__titleLink, a, button") || item;
        playBtn.click();
      }
      return;
    }
    if (action === "play_pause") {
      document.querySelector(".playControl")?.click();
      return;
    }
    if (action === "next_track") {
      document.querySelector(".skipControl__next")?.click();
      return;
    }
    if (action === "prev_track") {
      document.querySelector(".skipControl__previous")?.click();
    }
  }

  function handleSpotifyCommand(action, cmd, state) {
    if (action === "seek_fraction") {
      const frac = Number(cmd.fraction ?? cmd.frac ?? cmd.value);
      if (Number.isFinite(frac)) {
        const bar =
          document.querySelector('[data-testid="progress-bar"]') ||
          document.querySelector('[data-testid="playback-progressbar"]');
        dispatchClickAtFraction(bar, frac);
      }
      return;
    }
    if (action === "seek_sec") {
      const sec = Number(cmd.seconds ?? cmd.sec ?? cmd.value);
      if (Number.isFinite(sec) && state && state.duration_sec > 0) {
        const bar =
          document.querySelector('[data-testid="progress-bar"]') ||
          document.querySelector('[data-testid="playback-progressbar"]');
        dispatchClickAtFraction(bar, sec / state.duration_sec);
      }
      return;
    }
    if (action === "play_pause") {
      document.querySelector('[data-testid="control-button-playpause"]')?.click();
      return;
    }
    if (action === "next_track") {
      document.querySelector('[data-testid="control-button-skip-forward"]')?.click();
      return;
    }
    if (action === "prev_track") {
      document.querySelector('[data-testid="control-button-skip-back"]')?.click();
    }
  }

  function executeCommands(source, commands, state) {
    if (!Array.isArray(commands) || commands.length === 0) return;
    for (const cmd of commands) {
      if (!cmd || typeof cmd !== "object") continue;
      const action = cmd.action || cmd.type || cmd.command;
      if (!action) continue;
      if (action === "play_queue_index" && (cmd.url || cmd.title)) {
        const row = [...(state.queue || []), ...(state.suggestions || [])].find((item) => item.index === cmd.index);
        if (!row || (cmd.url ? row.url !== cmd.url : row.title !== cmd.title)) continue;
      }

      if (source === "youtube") handleYouTubeCommand(action, cmd);
      else if (source === "youtube_music") handleYouTubeMusicCommand(action, cmd);
      else if (source === "soundcloud") handleSoundCloudCommand(action, cmd, state);
      else if (source === "spotify") handleSpotifyCommand(action, cmd, state);
    }
  }

  function sendStateToBackground(payload) {
    return new Promise((resolve) => {
      try {
        const maybePromise = runtimeApi.sendMessage(
          { type: "NOCHI_PUSH_STATE", payload },
          (response) => {
            if (runtimeApi.lastError) {
              resolve(null);
              return;
            }
            resolve(response || null);
          }
        );
        if (maybePromise && typeof maybePromise.then === "function") {
          maybePromise.then(resolve).catch(() => resolve(null));
        }
      } catch (_err) {
        resolve(null);
      }
    });
  }

  async function tick() {
    if (inFlight) return;

    const source = detectSource();
    if (!source) return;

    let state = null;
    if (source === "youtube") state = readYouTube();
    else if (source === "youtube_music") state = readYouTubeMusic();
    else if (source === "soundcloud") state = readSoundCloud();
    else if (source === "spotify") state = readSpotify();

    if (!state) return;

    const hasMedia = Boolean(state.title || state.duration_sec > 0 || state.playing);
    const shouldSend = state.playing || (state.paused && hasMedia) || state.tab_active;
    if (!shouldSend) return;
    state.client_id = clientId;
    state.protocol_version = PROTOCOL_VERSION;
    state.status = state.playing ? "playing" : state.paused ? "paused" : "idle";
    state.can_seek = !state.is_live && state.duration_sec > 0;

    inFlight = true;
    try {
      const response = await sendStateToBackground(state);
      if (response && response.ok && Array.isArray(response.commands)) {
        executeCommands(source, response.commands, state);
      }
    } finally {
      inFlight = false;
    }
  }

  setInterval(tick, POLL_INTERVAL_MS);
})();
