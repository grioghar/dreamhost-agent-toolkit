# dreamhost-agent-toolkit

A small, dependency-free toolkit for managing a DreamHost account from scripts and AI agents:
a CLI (`dh`), an [MCP](https://modelcontextprotocol.io) server (`dh-mcp`), and a Proxmox LXC
installer so it runs on a box you control rather than a laptop.

DreamHost's public REST API (v1, 2026) covers DNS, websites, traffic/logs/performance, servers,
server users and announcement lists — but **not** mailboxes, MySQL databases, adding domains, or
files. This toolkit puts the API and SSH side by side behind one interface, and is clear about
what still has to happen in the DreamHost panel.

| You want to… | Goes through | Command |
|---|---|---|
| See everything you have | API + SSH | `dh inventory` |
| List/add/change/delete DNS records (not MX) | API | `dh dns list example.com` |
| Call any API operation | API | `dh ops`, `dh call <operationId> key=value` |
| Run commands as a shell user (files, wp-cli, git, cron) | SSH | `dh ssh run <host> 'ls ~'` |
| Query or dump a WordPress site's MySQL DB | SSH | `dh db dump <host> <site-dir>` |
| Pull a backup of a shell user's files | SSH | `dh backup <host>` |
| Mailboxes, new domains, new DBs/users, SSL, MX | DreamHost panel | (not automatable via API yet) |

Full capability map: [docs/API.md](docs/API.md).

## Features

- **Spec-driven API client.** Every operation in DreamHost's OpenAPI document is callable by
  `operationId`. When DreamHost adds endpoints, `dh spec refresh` picks them up — no code change.
- **Safe by default.** Every write is a dry run until you pass `--yes` (CLI) or `confirm: true` (MCP).
  DNS writes snapshot the zone first; API writes are appended to an audit log.
- **Handles the API's rules for you:** bearer auth, offset/cursor pagination, async tasks
  (waits for `success`/`failure`), `429` + `Retry-After`, exact-value record matching, protected records.
- **Secrets stay on the server.** MySQL passwords are read from `wp-config.php` (or a Bedrock `.env`) on DreamHost and
  never leave it; the API key lives in a 0600 file or the macOS Keychain.
- **Python 3.10+ standard library only.** Nothing to `pip install`.

## Quick start

```bash
git clone https://github.com/grioghar/dreamhost-agent-toolkit.git
cd dreamhost-agent-toolkit
bin/dh ops                      # downloads DreamHost's API spec, lists operations
```

1. Create an API key at <https://panel.dreamhost.com/?tree=api.dashboard> (account owner only;
   choose Read-Only or Full Access per scope; the key is shown once).
2. Store it (pick one):
   ```bash
   sudo install -d -m 700 -o "$USER" /etc/dreamhost && install -m 600 /dev/stdin /etc/dreamhost/api-key   # paste, Ctrl-D
   security add-generic-password -s dreamhost-api -a dreamhost -w                                             # macOS Keychain
   ```
3. `bin/dh me` — shows the key's name and permissions.
4. For the SSH side, add a `Host` block per DreamHost shell user to `~/.ssh/config`
   (`HostName` must be your `*.dreamhost.com` server). `bin/dh ssh hosts` should list them.
5. `bin/dh inventory`.

To run it in a Proxmox container instead, see [docs/SETUP.md](docs/SETUP.md#proxmox-lxc).

## Using it from an AI agent

Copy `.mcp.json.example` to `.mcp.json` (or `claude mcp add dreamhost -- /path/to/bin/dh-mcp`).
If the toolkit runs in an LXC, the agent's MCP command is just `ssh -T dreamhost-agent /opt/dreamhost/bin/dh-mcp`.
Tools: `dh_me`, `dh_list_operations`, `dh_describe`, `dh_call`, `dh_dns_list`, `dh_dns_change`,
`dh_ssh_hosts`, `dh_ssh_run`, `dh_inventory`, `dh_db_query`, `dh_db_dump`, `dh_backup_files`.
[CLAUDE.md](CLAUDE.md) is the briefing agents should read.

## Documentation

- [docs/SETUP.md](docs/SETUP.md) — API key, SSH users, Proxmox LXC install, MCP wiring
- [docs/API.md](docs/API.md) — what DreamHost's API can and can't do, and where each task goes
- [SECURITY.md](SECURITY.md) — threat model and how secrets are handled
- [TODO.md](TODO.md) — roadmap
- [CREDITS.md](CREDITS.md)

## Status

Early. The API client is tested against a mock server and the SSH inventory against real shared hosting;
live API calls and `dh db` against a real WordPress site are the next things to exercise. Issues and PRs welcome.

Not affiliated with or endorsed by DreamHost. "DreamHost" is a trademark of New Dream Network, LLC.

## License

MIT — see [LICENSE](LICENSE).
