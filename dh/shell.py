"""The SSH side of DreamHost: files, sites, WordPress, MySQL, cron.

The REST API cannot see files or databases, so everything here runs over SSH as
the DreamHost shell users already set up in ~/.ssh/config. Database passwords are
read from wp-config.php (or a Bedrock .env) *on the server* and never pass through this machine's
process list or the agent's context.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
from datetime import datetime
from pathlib import Path

from . import config

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]


def hosts() -> dict[str, dict]:
    """SSH aliases whose HostName is a DreamHost server."""
    cfg = Path.home() / ".ssh" / "config"
    found, cur = {}, None
    if cfg.exists():
        for line in cfg.read_text().splitlines():
            m = re.match(r"\s*(\w+)\s+(.*)", line)
            if not m:
                continue
            k, v = m.group(1).lower(), m.group(2).strip()
            if k == "host":
                cur = v.split()[0] if "*" not in v else None
                if cur:
                    found[cur] = {}
            elif cur:
                found[cur][k] = v
    out = {a: {"hostname": o.get("hostname"), "user": o.get("user")}
           for a, o in found.items() if (o.get("hostname") or "").endswith("dreamhost.com")}
    for a in config.EXTRA_SSH_HOSTS:
        out.setdefault(a, {"hostname": None, "user": None})
    return out


def run(host: str, command: str, timeout: int = 120, stdin: str | None = None) -> dict:
    p = subprocess.run(["ssh", *SSH_OPTS, host, command], input=stdin,
                       capture_output=True, text=True, timeout=timeout)
    return {"host": host, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr}


# Runs remotely under the server's python3; prints one JSON document.
_INVENTORY = r'''
import json, os, re, socket, subprocess, pwd
home = os.path.expanduser("~")
def du(p):
    try: return int(subprocess.run(["du","-sk",p],capture_output=True,text=True,timeout=120).stdout.split()[0])
    except Exception: return None
def wpconf(d):
    f = os.path.join(d, "wp-config.php")
    env = os.path.join(d, ".env")
    if not os.path.exists(f) and os.path.exists(env) and os.path.isdir(os.path.join(d, "web", "wp")):
        vals = {}
        for line in open(env, errors="replace"):
            m = re.match(r"\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*['\"]?([^'\"\n]*)", line)
            if m: vals[m.group(1)] = m.group(2)
        ver = None
        vf = os.path.join(d, "web", "wp", "wp-includes", "version.php")
        if os.path.exists(vf):
            m = re.search(r"\$wp_version\s*=\s*'([^']+)'", open(vf).read()); ver = m and m.group(1)
        return {"db_name": vals.get("DB_NAME"), "db_user": vals.get("DB_USER"),
                "db_host": vals.get("DB_HOST", "localhost"), "table_prefix": vals.get("DB_PREFIX", "wp_"),
                "wp_version": ver, "layout": "bedrock"}
    if not os.path.exists(f): return None
    s = open(f, errors="replace").read()
    g = lambda k: (re.search(r"define\(\s*['\"]%s['\"]\s*,\s*['\"]([^'\"]*)" % k, s) or [None,None])[1]
    pre = re.search(r"\$table_prefix\s*=\s*['\"]([^'\"]+)", s)
    ver = None
    vf = os.path.join(d, "wp-includes", "version.php")
    if os.path.exists(vf):
        m = re.search(r"\$wp_version\s*=\s*'([^']+)'", open(vf).read()); ver = m and m.group(1)
    return {"db_name": g("DB_NAME"), "db_user": g("DB_USER"), "db_host": g("DB_HOST"),
            "table_prefix": pre and pre.group(1), "wp_version": ver}
entries = []
for name in sorted(os.listdir(home)):
    p = os.path.join(home, name)
    if name.startswith(".") or not os.path.isdir(p) or os.path.islink(p): continue
    e = {"name": name, "kb": du(p)}
    e["looks_like_domain"] = "." in name and name not in ("Maildir",)
    if e["looks_like_domain"]:
        e["index"] = sorted(f for f in os.listdir(p) if f.startswith("index."))[:5]
        e["wordpress"] = wpconf(p)
        e["git"] = os.path.isdir(os.path.join(p, ".git"))
        e["htaccess"] = os.path.exists(os.path.join(p, ".htaccess"))
    entries.append(e)
cron = subprocess.run(["crontab","-l"],capture_output=True,text=True)
print(json.dumps({"user": pwd.getpwuid(os.getuid()).pw_name, "server": socket.gethostname(),
  "home": home, "total_kb": du(home), "dirs": entries,
  "crontab": cron.stdout if cron.returncode == 0 else "",
  "has_my_cnf": os.path.exists(os.path.join(home, ".my.cnf"))}))
'''


def inventory(host: str) -> dict:
    r = run(host, "python3 -", stdin=_INVENTORY, timeout=300)
    if r["rc"] != 0:
        return {"host": host, "error": (r["stderr"] or r["stdout"]).strip()[:500]}
    data = json.loads(r["stdout"])
    data["host"] = host
    return data


# Runs remotely: reads DB creds from <site>/wp-config.php (or <site>/.env for Bedrock), then runs mysql/mysqldump
# with the password in the environment (never on a command line, never sent back).
_DB_RUNNER = r'''
import os, re, sys, subprocess
mode, site = sys.argv[1], sys.argv[2]
root = os.path.join(os.path.expanduser("~"), site)
cfg = os.path.join(root, "wp-config.php")
if os.path.exists(cfg):                      # classic WordPress
    s = open(cfg, errors="replace").read()
    def g(k):
        m = re.search(r"define\(\s*['\"]%s['\"]\s*,\s*(['\"])(.*?)\1\s*\)" % k, s)
        if not m: sys.exit("missing %s in wp-config.php" % k)
        return m.group(2)
else:                                        # Bedrock: creds in <site>/.env
    vals = {}
    for line in open(os.path.join(root, ".env"), errors="replace"):
        m = re.match(r"\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if not m: continue
        v = m.group(2)
        if len(v) >= 2 and v[0] in "'\"" and v[-1] == v[0]:
            v = re.sub(r"\\(.)", r"\1", v[1:-1])
        vals[m.group(1)] = v
    def g(k):
        if k == "DB_HOST" and k not in vals: return "localhost"
        if k not in vals: sys.exit("missing %s in .env" % k)
        return vals[k]
env = dict(os.environ, MYSQL_PWD=g("DB_PASSWORD"))
host, user, db = g("DB_HOST"), g("DB_USER"), g("DB_NAME")
if mode == "dump":
    p1 = subprocess.Popen(["mysqldump", "--single-transaction", "--no-tablespaces", "-h", host, "-u", user, db],
                          stdout=subprocess.PIPE, env=env)
    p2 = subprocess.Popen(["gzip", "-c"], stdin=p1.stdout); p1.stdout.close()
    p2.wait(); sys.exit(p1.wait() or p2.returncode)
os.execvpe("mysql", ["mysql", "--batch", "-h", host, "-u", user, db], env)
'''


def _db_cmd(mode: str, site_dir: str) -> str:
    return f"python3 -c {shlex.quote(_DB_RUNNER)} {mode} {shlex.quote(site_dir)}"


def db_dump(host: str, site_dir: str, dest_dir: Path | None = None) -> Path:
    """mysqldump the database a WordPress site uses, streamed to a local .sql.gz."""
    dest_dir = dest_dir or (config.STATE_DIR / "backups" / host / "db")
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"{site_dir}-{datetime.now():%Y%m%d-%H%M%S}.sql.gz"
    with open(out, "wb") as f:
        p = subprocess.run(["ssh", *SSH_OPTS, host, _db_cmd("dump", site_dir)],
                           stdout=f, stderr=subprocess.PIPE, timeout=3600)
    if p.returncode != 0:
        out.unlink(missing_ok=True)
        raise RuntimeError(p.stderr.decode(errors="replace")[:500])
    return out


def db_query(host: str, site_dir: str, sql: str) -> dict:
    """Run SQL against a WordPress site's DB (creds read on the server)."""
    return run(host, _db_cmd("query", site_dir), stdin=sql, timeout=300)


def backup_files(host: str, dest_dir: Path | None = None, dry_run: bool = False) -> dict:
    """rsync a shell user's whole home (minus logs) to a local mirror. Pull only."""
    dest_dir = dest_dir or (config.STATE_DIR / "backups" / host / "files")
    dest_dir.mkdir(parents=True, exist_ok=True)
    args = ["rsync", "-az", "--stats", "--exclude", "logs/", "-e", "ssh " + " ".join(SSH_OPTS),
            f"{host}:", str(dest_dir) + "/"]
    if dry_run:
        args.insert(1, "--dry-run")
    p = subprocess.run(args, capture_output=True, text=True, timeout=7200)
    return {"rc": p.returncode, "dest": str(dest_dir), "stats": p.stdout[-1500:], "stderr": p.stderr[-800:]}
