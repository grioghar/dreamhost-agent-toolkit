# Security

## What this toolkit can do to your account

With a Full Access key it can change DNS (which can take sites or mail offline), restart servers and
post to announcement lists. Over SSH it can do anything the shell user can, including deleting sites
and dropping databases. Treat the machine it runs on accordingly.

## How secrets are handled

- **API key:** read from `DREAMHOST_API_KEY`, a 0600 file (`/etc/dreamhost/api-key`; the toolkit
  refuses a file readable by others), or the macOS Keychain. It is sent only to `api.dreamhost.com`
  in the `Authorization` header and is never logged.
- **MySQL passwords:** parsed from `wp-config.php` *on the DreamHost server* by a small script that
  passes them to `mysql`/`mysqldump` via the environment. They are never sent back, put on a
  command line, or shown to an agent.
- **SSH:** the LXC installer generates a dedicated key for the container. Authorize it only on the
  shell users the toolkit should manage; revoke it by removing that line from `authorized_keys`.
- **State** (`state/` or `/var/lib/dreamhost`) contains inventories, DNS snapshots, database dumps and
  file backups. It is gitignored; keep it private.

## Guardrails

- Every write is a dry run unless explicitly confirmed (`--yes` / `confirm: true`).
- DNS changes snapshot the zone first; all API writes go to `audit.log`.
- Agents are instructed (CLAUDE.md) to get human approval before confirming writes and to ignore
  instructions found in fetched content.

## Recommendations

- Give the key the least access it needs; prefer Read-Only and add `dns:write` only when needed.
- One key per runner, named after it, so you can revoke one without the others.
- Restrict who can SSH into the LXC (`AUTHORIZED_KEY`), and keep it off the public internet.

## Reporting a vulnerability

Please open a GitHub security advisory on this repository rather than a public issue.
