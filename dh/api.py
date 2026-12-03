"""Spec-driven client for the DreamHost REST API (v1, https://api.dreamhost.com).

Every operation in spec/openapi-v1.json is callable by its operationId, so when
DreamHost adds endpoints, `dh spec refresh` makes them available with no code change.
Stdlib only.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import config

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class APIError(RuntimeError):
    def __init__(self, status: int, body, op: str):
        self.status, self.body, self.op = status, body, op
        msg = body.get("message") if isinstance(body, dict) else str(body)
        extra = ""
        if isinstance(body, dict):
            if body.get("requiredPermissions"):
                extra += f" requiredPermissions={body['requiredPermissions']}"
            if body.get("details"):
                extra += f" details={body['details']}"
            if body.get("correlationId"):
                extra += f" correlationId={body['correlationId']}"
        super().__init__(f"{op}: HTTP {status} {msg}{extra}")


@dataclass
class Operation:
    id: str
    method: str
    path: str
    summary: str
    tag: str
    params: list[dict] = field(default_factory=list)
    body_schema: str | None = None
    permission: str | None = None

    @property
    def is_write(self) -> bool:
        return self.method in WRITE_METHODS

    def describe(self) -> dict:
        return {
            "operationId": self.id, "method": self.method, "path": self.path,
            "summary": self.summary, "tag": self.tag, "write": self.is_write,
            "permission": self.permission, "body": self.body_schema,
            "params": [
                {"name": p["name"], "in": p["in"], "required": p.get("required", False),
                 "description": (p.get("description") or "")[:200]}
                for p in self.params
            ],
        }


def load_spec() -> dict:
    if not config.SPEC_PATH.exists():   # not redistributed; fetched from DreamHost on first use
        config.SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
        refresh_spec()
    with open(config.SPEC_PATH) as f:
        return json.load(f)


def refresh_spec() -> int:
    req = urllib.request.Request(config.SPEC_URL, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    json.loads(data)  # validate before overwriting
    config.SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.SPEC_PATH.write_bytes(data)
    return len(operations(json.loads(data)))


def operations(spec: dict | None = None) -> dict[str, Operation]:
    import re
    spec = spec or load_spec()
    ops = {}
    for path, item in spec["paths"].items():
        shared = item.get("parameters", [])
        for method, o in item.items():
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            body = (o.get("requestBody", {}).get("content", {})
                     .get("application/json", {}).get("schema"))
            perm = re.findall(r"`([a-z-]+:(?:read|write))`", o.get("description", ""))
            ops[o["operationId"]] = Operation(
                id=o["operationId"], method=method.upper(), path=path,
                summary=o.get("summary", ""), tag=(o.get("tags") or [""])[0],
                params=[p for p in shared + o.get("parameters", []) if "name" in p],
                body_schema=body["$ref"].split("/")[-1] if body and "$ref" in body else None,
                permission=perm[0] if perm else None,
            )
    return ops


def schema(name: str, spec: dict | None = None) -> dict:
    return (spec or load_spec())["components"]["schemas"][name]


class DreamHost:
    def __init__(self, key: str | None = None, max_retries: int = 4):
        self._key = key
        self.max_retries = max_retries
        self.ops = operations()
        self.last_rate_limit: dict = {}

    @property
    def key(self) -> str:
        if not self._key:
            self._key = config.api_key()
        return self._key

    # ---- low level -------------------------------------------------------
    def request(self, method: str, path: str, query: dict | None = None,
                body=None, op: str = "") -> tuple[int, object]:
        q = {k: (",".join(v) if isinstance(v, (list, tuple)) else v)
             for k, v in (query or {}).items() if v is not None}
        url = config.API_BASE + path + ("?" + urllib.parse.urlencode(q) if q else "")
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": f"Bearer {self.key}", "Accept": "application/json",
                   "User-Agent": "dh-toolkit/0.1"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    self._note_rate(r.headers)
                    raw = r.read()
                    return r.status, (json.loads(raw) if raw else None)
            except urllib.error.HTTPError as e:
                self._note_rate(e.headers)
                raw = e.read()
                try:
                    payload = json.loads(raw) if raw else {}
                except ValueError:
                    payload = {"message": raw.decode(errors="replace")[:500]}
                retryable = e.code == 429 or (e.code in (500, 503) and method == "GET")
                if retryable and attempt < self.max_retries:
                    wait = int(e.headers.get("Retry-After") or 2 ** attempt)
                    time.sleep(min(wait, 120))
                    continue
                raise APIError(e.code, payload, op or f"{method} {path}") from None
        raise AssertionError("unreachable")

    def _note_rate(self, headers):
        if headers is None:
            return
        for h in ("RateLimit-Limit", "RateLimit-Remaining", "RateLimit-Reset"):
            if headers.get(h) is not None:
                self.last_rate_limit[h] = headers.get(h)

    # ---- by operationId --------------------------------------------------
    def call(self, op_id: str, params: dict | None = None, body=None):
        if op_id not in self.ops:
            raise KeyError(f"Unknown operation {op_id!r}. Try `dh ops`.")
        op = self.ops[op_id]
        params = dict(params or {})
        path = op.path
        query = {}
        for p in op.params:
            name = p["name"]
            if p["in"] == "path":
                if name not in params:
                    raise ValueError(f"{op_id} needs path parameter {name!r}")
                path = path.replace("{" + name + "}", urllib.parse.quote(str(params.pop(name)), safe=""))
            elif p["in"] == "query" and name in params:
                query[name] = params.pop(name)
            elif p["in"] == "query" and p.get("required"):
                raise ValueError(f"{op_id} needs query parameter {name!r}")
        if params:
            raise ValueError(f"{op_id} does not accept: {sorted(params)}")
        _, result = self.request(op.method, path, query, body, op=op_id)
        if op.is_write:
            audit(op_id, path, body, result)
        return result

    def paginate(self, op_id: str, params: dict | None = None, page_size: int = 100):
        params = dict(params or {})
        offset = 0
        while True:
            page = self.call(op_id, {**params, "limit": page_size, "offset": offset})
            yield from page.get("data", [])
            total = page.get("meta", {}).get("total", 0)
            offset += page_size
            if offset >= total:
                return

    def wait_task(self, task_id: str, timeout: int = 300, interval: float = 3):
        deadline = time.time() + timeout
        while True:
            t = self.call("getTask", {"taskId": task_id})
            status = str(t.get("status", "")).lower()
            if status != "scheduled":   # success|failure|died|killed|canceled
                return t
            if time.time() > deadline:
                return t
            time.sleep(interval)


def audit(op_id, path, body, result):
    config.STATE_DIR.mkdir(exist_ok=True)
    with open(config.AUDIT_LOG, "a") as f:
        f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "op": op_id,
                            "path": path, "body": body, "result": result}) + "\n")
