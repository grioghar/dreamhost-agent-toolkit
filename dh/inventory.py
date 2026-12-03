"""One picture of the whole account: API resources + what is actually on disk."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import config, shell
from .api import APIError, DreamHost
from .config import ConfigError


def _safe(fn):
    try:
        return fn()
    except (APIError, ConfigError, OSError) as e:
        return {"error": str(e)}


def build(use_api: bool = True, use_ssh: bool = True, dns: bool = True) -> dict:
    inv: dict = {"generatedAt": datetime.now().isoformat(timespec="seconds")}
    if use_api:
        dh = DreamHost()
        inv["identity"] = _safe(lambda: dh.call("getCurrentApiIdentity"))
        inv["websites"] = _safe(lambda: list(dh.paginate("listWebsites")))
        inv["servers"] = _safe(lambda: list(dh.paginate("listServers")))
        inv["serverUsers"] = _safe(lambda: list(dh.paginate("listServerUsers")))
        inv["announcementLists"] = _safe(lambda: list(dh.paginate("listAnnouncementLists")))
        if dns and isinstance(inv["websites"], list):
            from . import dns as dnsmod
            domains = sorted({w.get("domain") for w in inv["websites"] if w.get("domain")})
            inv["dns"] = {d: _safe(lambda d=d: dnsmod.list_records(dh, d)) for d in domains}
        inv["rateLimit"] = dh.last_rate_limit
    if use_ssh:
        hs = list(shell.hosts())
        with ThreadPoolExecutor(max_workers=4) as ex:
            inv["shell"] = dict(zip(hs, ex.map(shell.inventory, hs)))
    config.STATE_DIR.mkdir(exist_ok=True)
    path = config.STATE_DIR / f"inventory-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(inv, indent=2))
    (config.STATE_DIR / "inventory-latest.json").write_text(json.dumps(inv, indent=2))
    inv["_path"] = str(path)
    return inv


def summarize(inv: dict) -> str:
    lines = []
    ident = inv.get("identity")
    if isinstance(ident, dict) and "error" not in ident:
        lines.append(f"API key: {ident.get('apiKey', {}).get('name')}  perms={ident.get('apiKey', {}).get('permissions')}")
    elif ident:
        lines.append(f"API: {ident.get('error', '')[:200]}")
    for k in ("websites", "servers", "serverUsers", "announcementLists"):
        v = inv.get(k)
        if v is not None:
            lines.append(f"{k}: {len(v) if isinstance(v, list) else v.get('error', '')[:150]}")
    for host, s in (inv.get("shell") or {}).items():
        if "error" in s:
            lines.append(f"ssh {host}: ERROR {s['error'][:150]}")
            continue
        mb = (s.get("total_kb") or 0) / 1024
        lines.append(f"ssh {host} ({s['user']}@{s['server']}): {mb:.1f} MB")
        for d in s["dirs"]:
            tag = ""
            if d.get("wordpress"):
                wp = d["wordpress"]
                tag = f" [WordPress {wp.get('wp_version')} db={wp.get('db_name')}@{wp.get('db_host')}]"
            elif d.get("looks_like_domain"):
                tag = f" [site: {', '.join(d.get('index') or []) or 'no index'}]"
            lines.append(f"    {d['name']:<32} {(d.get('kb') or 0)/1024:8.1f} MB{tag}")
        if s.get("crontab", "").strip():
            lines.append(f"    crontab: {len(s['crontab'].strip().splitlines())} line(s)")
    lines.append(f"saved: {inv.get('_path')}")
    return "\n".join(lines)
