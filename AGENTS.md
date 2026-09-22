# Voice Bridge

Python standard-library service and phone web UI for sending text to macOS.

- Runtime entry: `server.py`; installer: `scripts/install_macos.py`.
- Run `python3 -m unittest discover -s tests -v`. Tests must mock macOS paste and external model requests; never type into a real foreground application during automated tests.
- Keep credentials, real hosts, local paths, pairing URLs and logs out of source and tests. Use synthetic values and `.env.example` only.
- Preserve token validation, size limits, control-character rejection, deduplication and immediate failure. Never queue text for later paste.
- Adding a network destination or changing the default local-only behavior requires explicit review. AI polishing is optional and off by default on a new browser.
- Changes to frontend configuration must update the service-worker cache version and retain existing pairing/preferences compatibility.
