# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in Nochi, please report it privately rather than opening a public issue:

1. Use GitHub Security Advisories ("Report a vulnerability" in the repository Security tab) when available.
2. Include the affected file, reproduction steps, Windows version, and potential impact.
3. Expect an initial triage response within 72 hours and a coordinated fix timeline before public disclosure.

Please do not test vulnerabilities against third-party OAuth endpoints or share real tokens, credentials, or personal paths in reports.

## Security Architecture Summary

| Area | Control | Implementation |
| --- | --- | --- |
| Keyboard monitoring | Zero-IO metadata only | `KeyboardActivityMonitor` registers Win32 Raw Input `RID_HEADER` (`WM_INPUT`) without reading keystrokes, and `PeripheralBatteryMonitor` never opens `CreateFileW` or HID handles on keyboard 2.4G dongles. |
| Local AI state reads | Read-only SQLite and files | T3 Code `statev2.sqlite` is opened with SQLite URI `?mode=ro`; Claude Code `.credentials.json` is opened read-only. |
| Codex CLI token refresh | RAM-only refresh | Local `~/.codex/auth.json` tokens are refreshed in memory when needed and never written back over the user auth file. |
| PASS clipboard hygiene | Win+V exclusion and auto-clear | Generated passwords copied from `PASS` exclude Windows Clipboard History (`Win+V`) and are cleared automatically after 45 seconds. |
| Python bootstrapper | Authenticode and TLS 1.2 | `setup_nochi.ps1` downloads to a randomized `%TEMP%` path over TLS 1.2, enforces `Get-AuthenticodeSignature` (`Status -eq 'Valid'` and `CN=Python Software Foundation`), supports optional `-PythonInstallerSha256`, pins `winget --source winget`, and blocks recursive deletion on `.venv` reparse points. |
| Telemetry | Zero telemetry | No analytics, crash upload, or telemetry beacons; outbound HTTPS occurs only when local AI quota accounts are configured and refreshed. |
| Repository secrets | Gitignored local config and CI gate | OAuth credentials are loaded from `NOCHI_OAUTH_CLIENT_ID` / `NOCHI_OAUTH_CLIENT_SECRET` or gitignored `nochi_oauth.json`; CI rejects hardcoded secrets and personal paths. |
