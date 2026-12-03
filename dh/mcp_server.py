"""MCP (stdio) server exposing the DreamHost toolkit to any agent. Stdlib only.

Register:  claude mcp add dreamhost -- python3 -m dh.mcp_server   (with PYTHONPATH=<repo>)
or use the repo's .mcp.json. Writes require confirm=true; without it the tool
returns the request it would have sent.
"""
from __future__ import annotations

import json
import sys
import traceback

from . import api, dns, inventory, shell

PROTOCOL = "2025-06-18"

S = lambda **p: {"type": "object", "properties": p}  # noqa: E731
STR = {"type": "string"}
BOOL = {"type": "boolean"}
OBJ = {"type": "object"}

TOOLS = [
    ("dh_me", "Identity and permissions of the configured DreamHost API key.", S()),
    ("dh_list_operations", "List every DreamHost REST API operation (operationId, method, required permission, write flag). "
     "The API covers DNS (no MX writes), websites/traffic/logs/performance, servers, server users (read-only), "
     "announcement lists. It does NOT cover mailboxes, MySQL, adding domains, or files — use SSH tools or the panel.",
     S(tag=STR)),
    ("dh_describe", "Parameters and request-body JSON schema for an operationId, or a component schema by name.",
     {**S(name=STR), "required": ["name"]}),
    ("dh_call", "Call any DreamHost API operation by operationId. params = path+query params. "
     "Write operations (POST/PUT/DELETE) only run with confirm=true; otherwise returns a dry run. "
     "all_pages follows offset pagination; wait polls a returned task until it finishes.",
     {**S(operationId=STR, params=OBJ, body=OBJ, all_pages=BOOL, wait=BOOL, confirm=BOOL), "required": ["operationId"]}),
    ("dh_dns_list", "List DNS records for a domain (optionally filter by type / name).",
     {**S(domain=STR, type=STR, name=STR), "required": ["domain"]}),
    ("dh_dns_change", "Add, update or delete one DNS record. Snapshots the zone first, waits for the task. "
     "action=add|update|delete. value = simple value (IP or content) for A/AAAA/CNAME/TXT/NS/ALIAS/PTR; "
     "fields = full fields object for SRV/CAA/NAPTR. For update/delete, value must be the exact current value "
     "from dh_dns_list; new_value/fields describe the replacement. MX is not writable via API. Needs confirm=true.",
     {**S(action={"type": "string", "enum": ["add", "update", "delete"]}, domain=STR, name=STR, type=STR,
          value=STR, new_value=STR, fields=OBJ, confirm=BOOL), "required": ["action", "domain", "name", "type"]}),
    ("dh_ssh_hosts", "DreamHost shell users reachable by SSH (aliases from ~/.ssh/config).", S()),
    ("dh_ssh_run", "Run a shell command as a DreamHost shell user. Use for files, wp-cli, git, cron, disk usage. "
     "Ask the user before anything that deletes or overwrites.",
     {**S(host=STR, command=STR, timeout={"type": "integer"}), "required": ["host", "command"]}),
    ("dh_inventory", "Build a full account inventory (API resources, DNS per website, and per-shell-user sites, "
     "WordPress installs, DB names, disk usage, crontabs). Saved to state/inventory-latest.json.",
     S(api=BOOL, ssh=BOOL, dns=BOOL)),
    ("dh_db_query", "Run SQL against the MySQL DB a WordPress site uses (creds read on the server from wp-config.php, or .env for Bedrock sites). "
     "Non-read statements need confirm=true.",
     {**S(host=STR, site=STR, sql=STR, confirm=BOOL), "required": ["host", "site", "sql"]}),
    ("dh_db_dump", "mysqldump a WordPress site's DB to a local .sql.gz under state/backups/.",
     {**S(host=STR, site=STR), "required": ["host", "site"]}),
    ("dh_backup_files", "rsync a shell user's home (minus logs) down to state/backups/<host>/files. Pull only.",
     {**S(host=STR, dry_run=BOOL), "required": ["host"]}),
]

READ_SQL = ("SELECT", "SHOW", "DESCRIBE", "DESC", "EXPLAIN")


def dry(what):
    return {"dry_run": True, "would_send": what, "note": "Set confirm=true (after the user approves) to apply."}


def handle(name: str, a: dict):
    if name == "dh_me":
        return api.DreamHost().call("getCurrentApiIdentity")
    if name == "dh_list_operations":
        return [o.describe() for o in api.operations().values()
                if not a.get("tag") or a["tag"].lower() in o.tag.lower()]
    if name == "dh_describe":
        ops = api.operations()
        if a["name"] in ops:
            d = ops[a["name"]].describe()
            if d["body"]:
                d["bodySchema"] = api.schema(d["body"])
            return d
        return api.schema(a["name"])
    if name == "dh_call":
        dh = api.DreamHost()
        op = dh.ops[a["operationId"]]
        params, body = a.get("params") or {}, a.get("body")
        if op.is_write and not a.get("confirm"):
            return dry({"op": op.id, "method": op.method, "params": params, "body": body})
        if a.get("all_pages"):
            return list(dh.paginate(op.id, params))
        res = dh.call(op.id, params, body)
        if a.get("wait") and isinstance(res, dict) and res.get("taskId"):
            res = dh.wait_task(res["taskId"])
        return res
    if name == "dh_dns_list":
        return dns.list_records(api.DreamHost(), a["domain"], type=a.get("type"), name=a.get("name"))
    if name == "dh_dns_change":
        dh, act, dom = api.DreamHost(), a["action"], a["domain"]
        if act == "add":
            rec = dns.build_record(a["name"], a["type"], a.get("value"), a.get("fields"))
            return dns.add(dh, dom, [rec]) if a.get("confirm") else dry({"add": dom, "record": rec})
        cur = dns.find(dh, dom, a["name"], a["type"], a.get("value") or "")
        if act == "delete":
            return dns.delete(dh, dom, cur) if a.get("confirm") else dry({"delete": dom, "record": cur})
        new = dns.build_record(a["name"], a["type"], a.get("new_value"), a.get("fields"))
        return dns.update(dh, dom, cur, new) if a.get("confirm") else dry({"update": dom, "current": cur, "new": new})
    if name == "dh_ssh_hosts":
        return shell.hosts()
    if name == "dh_ssh_run":
        return shell.run(a["host"], a["command"], timeout=a.get("timeout") or 120)
    if name == "dh_inventory":
        inv = inventory.build(a.get("api", True), a.get("ssh", True), a.get("dns", True))
        return {"summary": inventory.summarize(inv), "path": inv["_path"]}
    if name == "dh_db_query":
        if a["sql"].strip().split()[0].upper() not in READ_SQL and not a.get("confirm"):
            return dry({"host": a["host"], "site": a["site"], "sql": a["sql"]})
        return shell.db_query(a["host"], a["site"], a["sql"])
    if name == "dh_db_dump":
        return {"file": str(shell.db_dump(a["host"], a["site"]))}
    if name == "dh_backup_files":
        return shell.backup_files(a["host"], dry_run=a.get("dry_run", False))
    raise KeyError(f"unknown tool {name}")


def reply(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    msg["error" if error else "result"] = error or result
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        method, id_ = req.get("method"), req.get("id")
        if id_ is None:  # notification
            continue
        if method == "initialize":
            reply(id_, {"protocolVersion": req.get("params", {}).get("protocolVersion", PROTOCOL),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "dreamhost", "version": "0.1.0"},
                        "instructions": "DreamHost account toolkit. Read CLAUDE.md in the dreamhost repo for "
                                        "what the API can/can't do and the safety rules."})
        elif method == "ping":
            reply(id_, {})
        elif method == "tools/list":
            reply(id_, {"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s in TOOLS]})
        elif method == "tools/call":
            p = req.get("params", {})
            try:
                res = handle(p.get("name"), p.get("arguments") or {})
                reply(id_, {"content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]})
            except Exception as e:  # report to the agent, keep serving
                detail = str(e) if isinstance(e, (api.APIError, KeyError, ValueError, LookupError,
                                                   PermissionError, RuntimeError)) else traceback.format_exc(limit=3)
                reply(id_, {"content": [{"type": "text", "text": f"error: {detail}"}], "isError": True})
        else:
            reply(id_, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main()
