"""Where dh finds its settings and secrets.

The API key is never stored in this repo. Lookup order:
  1. DREAMHOST_API_KEY environment variable
  2. DREAMHOST_API_KEY_FILE, default /etc/dreamhost/api-key (must be mode 0600)
  3. macOS Keychain generic password, service "dreamhost-api"
"""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "spec" / "openapi-v1.json"
SPEC_URL = "https://developers.dreamhost.com/spec/external/json?version=v1"
API_BASE = os.environ.get("DREAMHOST_API_BASE", "https://api.dreamhost.com")
STATE_DIR = Path(os.environ.get("DREAMHOST_STATE_DIR", ROOT / "state"))         # inventories, DNS snapshots, audit log (gitignored)
AUDIT_LOG = STATE_DIR / "audit.log"
KEYCHAIN_SERVICE = "dreamhost-api"
KEY_FILE = Path(os.environ.get("DREAMHOST_API_KEY_FILE", "/etc/dreamhost/api-key"))

# SSH aliases from ~/.ssh/config that point at DreamHost shell users.
# Discovered automatically (any Host whose HostName ends in dreamhost.com); this
# list only adds aliases that discovery can't see.
EXTRA_SSH_HOSTS: list[str] = []


class ConfigError(RuntimeError):
    pass


def api_key() -> str:
    key = os.environ.get("DREAMHOST_API_KEY")
    if key:
        return key.strip()
    if KEY_FILE.exists():
        if KEY_FILE.stat().st_mode & 0o077:
            raise ConfigError(f"{KEY_FILE} is readable by group/others; chmod 600 it")
        key = KEY_FILE.read_text().strip()
        if key:
            return key
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    raise ConfigError(
        "No DreamHost API key. Create one at https://panel.dreamhost.com/?tree=api.dashboard, then either\n"
        f"  Linux: install -m 600 /dev/stdin {KEY_FILE}   (paste key, Ctrl-D)\n"
        f"  macOS: security add-generic-password -s {KEYCHAIN_SERVICE} -a dreamhost -w\n"
        "or set DREAMHOST_API_KEY."
    )
