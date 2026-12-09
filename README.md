<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <img src="assets/readme/hero-light.svg" width="100%" alt="Nochi: music, battery, and PC stats in one floating top bar for Windows 10 and 11">
  </picture>
</p>

<p align="center"><img src="assets/readme/line.svg" width="100%" height="4" alt=""></p>

## What it does

- **Top bar**: floats at the top of your screen; hover or press `Alt+Shift+N` to open.
- **Music**: pause, skip, seek, and switch players without leaving your window.
- **Battery & PC**: see CPU, RAM, disk, and wireless mouse/earbud battery at a glance.
- **Passwords**: one-click random passwords that auto-clear from your clipboard after 45s.
- **Private**: runs 100% on your PC. No account, no cloud, no tracking.

## Install

1. Download this folder and double-click `install_nochi.bat` (no admin needed).
2. Press `Alt+Shift+N` or move your mouse to the top center of the screen.
3. To remove anytime, double-click `uninstall_nochi.bat`.

<details>
<summary>For power users &amp; developers</summary>

- **Browser queue &amp; timeline sync** (SoundCloud, YouTube, Spotify Web): load [browser_bridge/](browser_bridge/INSTALL.md) (localhost `127.0.0.1:38471`).
- **Build standalone `.exe`**: run `build_exe.bat` -> `dist\Nochi.exe`. Offline installs: place `.whl` files in `wheels\`.
- **AI tools (optional)**: auto-detects Antigravity, Codex CLI, Claude Code, and T3 Code when installed; hides automatically otherwise. OAuth template: [nochi_oauth.example.json](nochi_oauth.example.json).
- **Config / Security / Tests**: [nochi_config.example.json](nochi_config.example.json), [SECURITY.md](SECURITY.md), `python verify_nochi.py`, `python test_media_ext.py`. Licensed under [MIT](LICENSE).

</details>
