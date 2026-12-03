# TODO

## Next
- [ ] Exercise every read operation against a live key and record real response shapes in `tests/fixtures/`.
- [ ] Unit tests: mock API server (pagination, 429 retry, task wait, errors), DNS record builder, CLI dry-runs.
- [ ] `dh dns restore <snapshot>`: diff a saved snapshot against the live zone and replay the difference.
- [ ] `dh dns export/import` in BIND zone-file format.
- [ ] MX writes as soon as DreamHost enables them (`dh spec refresh` will show it).

## SSH side
- [ ] `dh db` for non-WordPress sites (credentials from a server-side `~/.my.cnf` per site).
- [ ] `dh db import` (with automatic pre-import dump).
- [ ] `dh deploy <host> <site> <local-dir|git-ref>` with rsync, dry-run and rollback.
- [ ] Disk-usage report across all shell users; flag large logs, old backups, duplicate WordPress installs.
- [ ] WordPress health: core/plugin versions and pending updates via wp-cli.
- [ ] Scheduled backups (systemd timer in the LXC) with retention.

## Panel-only tasks
- [ ] Documented browser-automation recipes (for an agent driving the panel with a human watching):
      create mailbox, add domain/subdomain, create MySQL DB + user, create shell user, enable SSL.
- [ ] IMAP helpers: list mailboxes' sizes, last-received dates (needs per-mailbox passwords; design carefully).

## Platform
- [ ] Optional HTTP transport for the MCP server (behind auth) for clients that can't spawn `ssh`.
- [ ] Docker image as an alternative to the LXC script.
- [ ] Packaging (`pipx install`).
- [ ] Generate typed CLI subcommands for every operation from the spec.
