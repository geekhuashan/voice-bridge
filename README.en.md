# Voice Bridge · 随声输入

**Dictate on your phone. Paste the text at your Mac's current cursor.**

Voice Bridge uses your existing phone keyboard for speech recognition, a small web/PWA interface for sending text, and a Python standard-library service on macOS for pasting. Optional DeepSeek polishing is off by default on new devices.

[中文完整说明](README.md) · [Implementation story](https://www.geekhuashan.com/blog/remote-text-injector.en) · [MIT License](LICENSE)

## Quick start

Requires macOS and Python 3.10+. Review the source before installation.

```bash
git clone https://github.com/geekhuashan/voice-bridge.git
cd voice-bridge
python3 scripts/install_macos.py --dry-run
python3 scripts/install_macos.py
python3 ~/.config/voice-bridge/server.py --check
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.voicebridge.agent.plist
```

Open `http://127.0.0.1:9876` on your Mac. The installer creates a random token with mode `600`, preserves an existing token and model configuration, and does not start the service or grant OS permissions. Allow the service's Python/System Events access in macOS Accessibility/Automation when prompted.

To connect a phone over a trusted network, replace the example address with your Mac's LAN address:

```bash
python3 scripts/install_macos.py --bind 0.0.0.0 \
  --allowed-origins http://192.168.1.10:9876
```

Reload the LaunchAgent after changing its configuration. Open that address on your phone, save the token from `~/.config/voice-bridge/token` in the connection settings, focus the intended Mac app, then dictate using your phone keyboard. The web page cannot press the keyboard's microphone button for you.

Use HTTP only on a trusted network. For public access, supply your own HTTPS reverse proxy or private network; do not expose the raw HTTP port. No author-operated fallback endpoint is built in.

## Optional polishing and fallback

- `VOICE_POLISH_ENV_FILE` defaults to `~/.config/voice-bridge/.env`. Use `.env.example` as a template and set your own `DEEPSEEK_API_KEY` there, or provide `VOICE_POLISH_API_KEY` / `DEEPSEEK_API_KEY` as an environment variable.
- Enable polishing in the UI only when you want the text sent to DeepSeek. Your API account may incur charges. On failure, the original text is pasted immediately; nothing is queued.
- `VOICE_ALLOWED_ORIGINS` accepts comma-separated HTTP(S) origins. `VOICE_FALLBACK_ORIGIN` is empty by default. A configured fallback must lead to the same Mac process, so deduplication works across both routes.
- `VOICE_INJECTOR_BIND`, `VOICE_INJECTOR_PORT`, and `VOICE_INJECTOR_TOKEN_FILE` override the local listener and token path. See `python3 server.py --help` and the Chinese configuration table for details.

## Boundaries

The Mac must be online with a logged-in desktop session. Check the current cursor before sending. The clipboard is overwritten, but Enter is never pressed. Newlines are folded to spaces in the UI; other control characters are rejected. Requests require a token, have length/rate limits, and are deduplicated for ten minutes. Single-line input is not a guarantee that arbitrary text is safe.

There is no audio relay, delayed delivery, or offline send queue. Speech recognition privacy depends on your chosen keyboard. PWA installation requires HTTPS.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Install Node.js 18+ to run the embedded JavaScript behavior test too; it is explicitly skipped without Node. CI installs Node and runs it.

Tests mock the macOS paste operation and model requests. They neither type into your apps nor call a paid API. Linux CI covers configuration and protocol behavior, not real-device permissions or phone dictation.

Stop the service with `launchctl bootout gui/$(id -u)/dev.voicebridge.agent`. Installation backups stay in `~/.config/voice-bridge`; keep tokens, real configuration and logs out of Git.

This standalone project was extracted from my personal automation setup with a clean public history and no personal network configuration.
