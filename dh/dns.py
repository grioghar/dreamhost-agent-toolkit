"""DNS helpers on top of the API: zone snapshots before every change, and record
building for the simple types. MX is listable but not writable via API yet (Nov 2026)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import config
from .api import DreamHost

SIMPLE = {"A": "ip", "AAAA": "ip", "CNAME": "content", "TXT": "content",
          "NS": "content", "ALIAS": "content", "PTR": "content"}


def list_records(dh: DreamHost, domain: str, **filters) -> list[dict]:
    res = dh.call("listDnsRecords", {"domain": domain, **{k: v for k, v in filters.items() if v}})
    return res.get("data", res) if isinstance(res, dict) else res


def snapshot(dh: DreamHost, domain: str) -> Path:
    d = config.STATE_DIR / "dns-snapshots" / domain
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    p.write_text(json.dumps(list_records(dh, domain), indent=2))
    return p


def build_record(name: str, rtype: str, value: str | None = None, fields: dict | None = None) -> dict:
    rtype = rtype.upper()
    if fields is None:
        if rtype not in SIMPLE:
            raise ValueError(f"{rtype} needs explicit fields (see `dh describe createDnsRecords`)")
        fields = {SIMPLE[rtype]: value}
    if rtype == "MX":
        raise ValueError("MX records cannot be written via the API yet; use the panel.")
    return {"name": name, "type": rtype, "fields": fields}


def find(dh: DreamHost, domain: str, name: str, rtype: str, value: str) -> dict:
    """Locate an existing record; criteria must use the exact canonical value from GET."""
    matches = [r for r in list_records(dh, domain, name=name, type=rtype.upper())
               if r.get("value") == value]
    if not matches:
        raise LookupError(f"No {rtype} record {name!r} with value {value!r} on {domain}")
    r = matches[0]
    if r.get("isProtected"):
        raise PermissionError(f"{name} {rtype} on {domain} is DreamHost-managed (isProtected)")
    return {"name": r["name"], "type": r["type"], "value": r["value"]}


def add(dh, domain, records: list[dict], wait=True):
    snap = snapshot(dh, domain)
    task = dh.call("createDnsRecords", {"domain": domain}, {"records": records})
    return {"snapshot": str(snap), "task": dh.wait_task(task["taskId"]) if wait else task}


def update(dh, domain, current: dict, new: dict, wait=True):
    snap = snapshot(dh, domain)
    task = dh.call("updateDnsRecord", {"domain": domain}, {"currentRecord": current, "newRecord": new})
    return {"snapshot": str(snap), "task": dh.wait_task(task["taskId"]) if wait else task}


def delete(dh, domain, current: dict, wait=True):
    snap = snapshot(dh, domain)
    task = dh.call("deleteDnsRecord", {"domain": domain}, {"record": current})
    return {"snapshot": str(snap), "task": dh.wait_task(task["taskId"]) if wait else task}
