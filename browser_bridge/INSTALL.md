# Nochi Media Bridge Setup

The **Nochi Media Bridge** browser extension syncs live playback state, exact track/video timelines, seeking, and Up Next queues (SoundCloud, YouTube, YouTube Music, Spotify Web) to Nochi over loopback `http://127.0.0.1:38471`.

## Install on Zen Browser or Firefox

1. Open `about:debugging` in Zen Browser or Firefox.
2. Select **This Zen** (or **This Firefox**) in the left sidebar and click **Load Temporary Add-on...**.
3. Browse to the `browser_bridge` folder and select `manifest.json`.

## Install on Google Chrome or Microsoft Edge

1. Open `chrome://extensions` (or `edge://extensions`).
2. Enable **Developer mode** in the top-right corner.
3. Click **Load unpacked** and select the `browser_bridge` folder.
