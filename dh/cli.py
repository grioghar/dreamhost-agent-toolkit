"""dh — DreamHost toolkit CLI.  Run `dh -h` or `dh <command> -h`.

Every write needs --yes; without it the request is printed, not sent.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import api, config, dns, inventory, shell


def out(obj):
    print(obj if isinstance(obj, str) else json.dumps(obj, indent=2, default=str))


def kv(pairs):
    d = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        d[k] = v
    return d


def load_body(s):
    if s is None:
        return None
    if s.startswith("@"):
        return json.load(open(s[1:]))
    return json.loads(s)


def guard(args, what: dict) -> bool:
    if args.yes:
        return True
    out({"dry_run": True, "would_send": what, "hint": "re-run with --yes to apply"})
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dh", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("me", help="who the API key is and what it may do")
    p = sub.add_parser("ops", help="list API operations from the spec")
    p.add_argument("--tag")
    p = sub.add_parser("describe", help="params and body schema for one operation, or a schema by name")
    p.add_argument("name")
    p = sub.add_parser("call", help="call any API operation by operationId")
    p.add_argument("op"); p.add_argument("params", nargs="*", help="key=value (path and query params)")
    p.add_argument("--body", help="JSON or @file.json"); p.add_argument("--yes", action="store_true")
    p.add_argument("--wait", action="store_true", help="wait for the returned task")
    p.add_argument("--all", action="store_true", help="follow offset pagination")
    for name, op in (("websites", "listWebsites"), ("servers", "listServers"),
                     ("users", "listServerUsers"), ("lists", "listAnnouncementLists")):
        sub.add_parser(name, help=f"shortcut for {op} (all pages)").set_defaults(op=op)
    p = sub.add_parser("spec", help="spec maintenance"); p.add_argument("action", choices=["refresh"])

    p = sub.add_parser("dns", help="DNS records (snapshots the zone before any write)")
    ds = p.add_subparsers(dest="dcmd", required=True)
    x = ds.add_parser("list"); x.add_argument("domain"); x.add_argument("--type"); x.add_argument("--name")
    x = ds.add_parser("snapshot"); x.add_argument("domain")
    x = ds.add_parser("add"); x.add_argument("domain"); x.add_argument("name"); x.add_argument("type")
    x.add_argument("value", nargs="?"); x.add_argument("--fields", help="JSON for SRV/CAA/NAPTR")
    x.add_argument("--yes", action="store_true")
    x = ds.add_parser("rm"); x.add_argument("domain"); x.add_argument("name"); x.add_argument("type")
    x.add_argument("value", help="exact value as shown by `dh dns list`"); x.add_argument("--yes", action="store_true")
    x = ds.add_parser("set"); x.add_argument("domain"); x.add_argument("name"); x.add_argument("type")
    x.add_argument("old"); x.add_argument("new", nargs="?"); x.add_argument("--fields")
    x.add_argument("--yes", action="store_true")

    p = sub.add_parser("ssh", help="DreamHost shell users from ~/.ssh/config")
    ss = p.add_subparsers(dest="scmd", required=True)
    ss.add_parser("hosts")
    x = ss.add_parser("run"); x.add_argument("host"); x.add_argument("command")

    p = sub.add_parser("inventory", help="full account picture (API + SSH), saved under state/")
    p.add_argument("--no-api", action="store_true"); p.add_argument("--no-ssh", action="store_true")
    p.add_argument("--no-dns", action="store_true"); p.add_argument("--json", action="store_true")

    p = sub.add_parser("db", help="WordPress site databases over SSH")
    bs = p.add_subparsers(dest="bcmd", required=True)
    x = bs.add_parser("dump"); x.add_argument("host"); x.add_argument("site")
    x = bs.add_parser("query"); x.add_argument("host"); x.add_argument("site"); x.add_argument("sql")
    x.add_argument("--yes", action="store_true", help="required for anything but SELECT/SHOW/DESCRIBE")

    p = sub.add_parser("backup", help="rsync a shell user's home to state/backups/ (pull only)")
    p.add_argument("host"); p.add_argument("--dry-run", action="store_true")

    a = ap.parse_args(argv)
    try:
        return dispatch(a)
    except (api.APIError, config.ConfigError, KeyError, ValueError, LookupError, PermissionError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def dispatch(a):
    if a.cmd == "me":
        out(api.DreamHost().call("getCurrentApiIdentity"))
    elif a.cmd == "ops":
        for o in api.operations().values():
            if not a.tag or a.tag.lower() in o.tag.lower():
                print(f"{'W' if o.is_write else ' '} {o.method:<6} {o.id:<40} {o.permission or '-':<26} {o.summary}")
    elif a.cmd == "describe":
        ops = api.operations()
        if a.name in ops:
            d = ops[a.name].describe()
            if d["body"]:
                d["bodySchema"] = api.schema(d["body"])
            out(d)
        else:
            out(api.schema(a.name))
    elif a.cmd == "call":
        dh = api.DreamHost()
        op = dh.ops[a.op]
        params, body = kv(a.params), load_body(a.body)
        if op.is_write and not guard(a, {"op": a.op, "method": op.method, "params": params, "body": body}):
            return 0
        if a.all:
            out(list(dh.paginate(a.op, params)))
            return 0
        res = dh.call(a.op, params, body)
        if a.wait and isinstance(res, dict) and res.get("taskId"):
            res = dh.wait_task(res["taskId"])
        out(res)
    elif a.cmd in ("websites", "servers", "users", "lists"):
        out(list(api.DreamHost().paginate(a.op)))
    elif a.cmd == "spec":
        print(f"spec refreshed: {api.refresh_spec()} operations")
    elif a.cmd == "dns":
        return dispatch_dns(a)
    elif a.cmd == "ssh":
        if a.scmd == "hosts":
            out(shell.hosts())
        else:
            r = shell.run(a.host, a.command)
            sys.stdout.write(r["stdout"]); sys.stderr.write(r["stderr"])
            return r["rc"]
    elif a.cmd == "inventory":
        inv = inventory.build(not a.no_api, not a.no_ssh, not a.no_dns)
        out(inv if a.json else inventory.summarize(inv))
    elif a.cmd == "db":
        if a.bcmd == "dump":
            print(shell.db_dump(a.host, a.site))
        else:
            readonly = a.sql.strip().split()[0].upper() in ("SELECT", "SHOW", "DESCRIBE", "DESC", "EXPLAIN")
            if not readonly and not guard(a, {"host": a.host, "site": a.site, "sql": a.sql}):
                return 0
            r = shell.db_query(a.host, a.site, a.sql)
            sys.stdout.write(r["stdout"]); sys.stderr.write(r["stderr"])
            return r["rc"]
    elif a.cmd == "backup":
        out(shell.backup_files(a.host, dry_run=a.dry_run))
    return 0


def dispatch_dns(a):
    dh = api.DreamHost()
    if a.dcmd == "list":
        out(dns.list_records(dh, a.domain, type=a.type, name=a.name))
    elif a.dcmd == "snapshot":
        print(dns.snapshot(dh, a.domain))
    elif a.dcmd == "add":
        rec = dns.build_record(a.name, a.type, a.value, json.loads(a.fields) if a.fields else None)
        if guard(a, {"createDnsRecords": a.domain, "records": [rec]}):
            out(dns.add(dh, a.domain, [rec]))
    elif a.dcmd == "rm":
        cur = dns.find(dh, a.domain, a.name, a.type, a.value)
        if guard(a, {"deleteDnsRecord": a.domain, "record": cur}):
            out(dns.delete(dh, a.domain, cur))
    elif a.dcmd == "set":
        cur = dns.find(dh, a.domain, a.name, a.type, a.old)
        new = dns.build_record(a.name, a.type, a.new, json.loads(a.fields) if a.fields else None)
        if guard(a, {"updateDnsRecord": a.domain, "currentRecord": cur, "newRecord": new}):
            out(dns.update(dh, a.domain, cur, new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
