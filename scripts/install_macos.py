#!/usr/bin/env python3
"""Prepare a per-user macOS service without starting it or changing permissions."""

import argparse
import os
from pathlib import Path
import plistlib
import secrets
import shutil
import sys


LABEL = "dev.voicebridge.agent"


def build_plist(home, install_dir, python, bind, port, origins, fallback):
    return {
        "Label": LABEL,
        "ProgramArguments": [str(python), str(install_dir / "server.py")],
        "EnvironmentVariables": {
            "PYTHONUNBUFFERED": "1",
            "VOICE_INJECTOR_BIND": bind,
            "VOICE_INJECTOR_PORT": str(port),
            "VOICE_INJECTOR_TOKEN_FILE": str(install_dir / "token"),
            "VOICE_POLISH_ENV_FILE": str(install_dir / ".env"),
            "VOICE_ALLOWED_ORIGINS": origins,
            "VOICE_FALLBACK_ORIGIN": fallback,
        },
        "WorkingDirectory": str(install_dir),
        "LimitLoadToSessionType": "Aqua",
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "StandardOutPath": str(home / "Library/Logs/voice-bridge.log"),
        "StandardErrorPath": str(home / "Library/Logs/voice-bridge.error.log"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind")
    parser.add_argument("--port", type=int)
    parser.add_argument("--allowed-origins")
    parser.add_argument("--fallback-origin")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    home = Path.home()
    install_dir = home / ".config/voice-bridge"
    plist_path = home / "Library/LaunchAgents" / (LABEL + ".plist")
    previous_env = {}
    if plist_path.exists():
        previous_env = plistlib.loads(plist_path.read_bytes()).get("EnvironmentVariables", {})
    bind = args.bind if args.bind is not None else previous_env.get("VOICE_INJECTOR_BIND", "127.0.0.1")
    port = args.port if args.port is not None else int(previous_env.get("VOICE_INJECTOR_PORT", 9876))
    origins = args.allowed_origins if args.allowed_origins is not None else previous_env.get("VOICE_ALLOWED_ORIGINS", "")
    fallback = args.fallback_origin if args.fallback_origin is not None else previous_env.get("VOICE_FALLBACK_ORIGIN", "")
    if not 1 <= port <= 65535:
        parser.error("port must be between 1 and 65535")
    payload = build_plist(home, install_dir, sys.executable, bind, port, origins, fallback)
    if args.dry_run:
        print(plistlib.dumps(payload).decode())
        return 0
    if sys.platform != "darwin":
        parser.error("installation requires macOS; use --dry-run to inspect elsewhere")
    # Keep existing pairing and model credentials when upgrading.
    install_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    install_dir.chmod(0o700)
    source = Path(__file__).resolve().parents[1] / "server.py"
    target = install_dir / "server.py"
    if target.exists():
        shutil.copy2(target, install_dir / "server.py.previous")
    shutil.copy2(source, target)
    target.chmod(0o700)
    token = install_dir / "token"
    if not token.exists():
        fd = os.open(token, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(secrets.token_hex(32) + "\n")
    token.chmod(0o600)
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    (home / "Library/Logs").mkdir(parents=True, exist_ok=True)
    if plist_path.exists():
        shutil.copy2(plist_path, install_dir / "launchagent.previous.plist")
    plist_path.write_bytes(plistlib.dumps(payload))
    plist_path.chmod(0o600)
    print("Prepared Voice Bridge. Existing token and .env preserved.")
    print("Run the --check command in README, then start the service explicitly.")
    print(f"LaunchAgent: {plist_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
