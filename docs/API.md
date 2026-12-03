# What DreamHost's API can and can't do

Based on DreamHost API v1 (OpenAPI 3.1, spec dated 2026-11-25). Run `dh ops` for the live list.

## Covered by the REST API

| Area | Operations | Permission |
|---|---|---|
| Identity | `getCurrentApiIdentity`, `getTask` | key only |
| DNS | `listDnsRecords`, `createDnsRecords`, `updateDnsRecord`, `deleteDnsRecord` | `dns:read` / `dns:write` |
| Websites | `listWebsites`, `getWebsite` | `websites:read` |
| Traffic | visitors, bots, browsers, devices, locations, pages, IPs | `website-traffic:read` |
| Logs | `getWebsiteAccessLogs`, `getWebsiteErrorLogs` | `website-logs:read` |
| Performance | overview, reports, start scan, scan status | `website-performance:read/write` |
| Servers (VPS/dedicated) | list, get, metrics, restart, power-cycle, reload HTTP | `servers:read/write` |
| Server users | list, get (**read-only**) | `server-users:read` |
| Announcement lists | list, subscribers, invite, remove, post | `announcement-lists:read/write` |

### DNS details

- Writable types: A, AAAA, CNAME, TXT, NS, ALIAS, PTR, SRV, CAA, NAPTR. **MX is read-only** for now.
- Writes are asynchronous and return a Task; `dh` waits for it.
- Update/delete identify a record by `name` + `type` + the **exact `value` string from the list
  call** — don't rebuild it from fields.
- `isProtected: true` records are managed by DreamHost and can't be changed.
- Create accepts 1–38 records per call, at most 30 of one type.
- Names are relative to the zone; `@` is the apex.

### General rules

- `Authorization: Bearer <key>`; JSON in and out; IDs are decimal **strings**.
- Offset pagination (`limit` 1–100, `offset`, `meta.total`) or cursor (`nextCursor`).
- Errors: `{code, message, correlationId, details?, requiredPermissions?}`. Use `code`, not `message`.
- `429` carries `Retry-After` and `RateLimit-Limit/Remaining/Reset`.
- Unknown query/body fields may be rejected with `400`.

## Not in the API (as of Dec 2026)

| Task | Where to do it |
|---|---|
| Create/delete email addresses, forwards, filters, autoresponders | Panel → Mail |
| Read mail | IMAP (`imap.dreamhost.com`) with the mailbox password |
| Add/remove a domain or subdomain, change hosting type | Panel → Websites |
| SSL certificates | Panel → Websites → SSL |
| Create MySQL databases, DB users, DB hostnames | Panel → MySQL Databases |
| Query / dump / import existing databases | SSH (`dh db …`, or `mysql` on the server) |
| Create shell/SFTP users, change passwords | Panel → SFTP/SSH Users |
| Files, deploys, cron, wp-cli | SSH (`dh ssh run …`) |
| MX records | Panel → DNS |
| Billing, registrations, renewals | Panel |

Shared-hosting servers ship `mysql`, `mysqldump`, `php`, `wp`, `git`, `rsync`, `python3`, and `crontab`.
