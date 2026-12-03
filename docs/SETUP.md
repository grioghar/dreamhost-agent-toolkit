# Setup

## 1. DreamHost API key

1. Sign in to the panel as the **account owner** (other users can't create keys):
   <https://panel.dreamhost.com/?tree=api.dashboard> → **Create API Key**.
2. Name it after where it will live (e.g. `dreamhost-agent on pve1`).
3. Choose an access level per scope: DNS, Servers, Websites, Website Traffic, Website Performance,
   Website Logs, Server Users (plus Announcement Lists if offered). Start with **Read-Only**
   everywhere; grant **Full Access** only to scopes you intend to change (usually just DNS).
4. Copy the key — it is shown once. There is no "regenerate"; to rotate, create a new key and revoke
   the old one.
5. Store it where the toolkit runs:
   ```bash
   install -m 600 /dev/stdin /etc/dreamhost/api-key     # paste, then Ctrl-D
   ```
6. Check: `dh me` prints the key name and its `resource:read|write` permissions.

> The pre-2025 `api.dreamhost.com/?key=…&cmd=…` API has been retired and its keys no longer work.

## 2. SSH access to shell users

The REST API cannot touch files or databases; the toolkit uses SSH for those. For each DreamHost
**shell user** (Panel → Websites → Manage → SFTP/SSH users; the user type must be *Shell*):

1. Install the runner's public key in that user's `~/.ssh/authorized_keys` (via the panel's SSH key
   page, or `ssh-copy-id user@server.dreamhost.com` with the user's password).
2. Add a block to the runner's `~/.ssh/config`:
   ```sshconfig
   Host dreamhost-mysite
     HostName iad1-shared-xx-yy.dreamhost.com   # from the panel
     User mysite_user
     IdentityFile ~/.ssh/id_ed25519
     IdentitiesOnly yes
   ```
3. `dh ssh hosts` lists every alias whose `HostName` ends in `dreamhost.com`;
   `dh ssh run dreamhost-mysite whoami` should answer.

## 3. Proxmox LXC

`deploy/proxmox-lxc.sh` creates an unprivileged Debian container with the toolkit at
`/opt/dreamhost`, a `dh` user with its own SSH key, state in `/var/lib/dreamhost`, and sshd so
agents elsewhere can reach the MCP server. Re-run it any time to pull the latest code.

On the Proxmox host, as root:

```bash
curl -fsSLO https://raw.githubusercontent.com/grioghar/dreamhost-agent-toolkit/main/deploy/proxmox-lxc.sh
VMID=300 IP=192.168.1.50/24 GW=192.168.1.1 \
  AUTHORIZED_KEY="$(cat /root/.ssh/your_workstation.pub)" bash proxmox-lxc.sh
```

Read the script before running it. Options are documented at its top (storage, disk, memory,
DNS servers, template, repo URL). Then:

1. Add the public key it prints to each DreamHost shell user (step 2 above).
2. Put the `Host` blocks in `/home/dh/.ssh/config` inside the container.
3. Store the API key inside the container:
   `pct exec $VMID -- sh -c 'umask 077; cat > /etc/dreamhost/api-key && chown dh:dh /etc/dreamhost/api-key'` (paste, Enter, Ctrl-D).
   Don't use `su dh -c` here: `dh` can't read root's terminal, so the paste fails.
4. `pct exec $VMID -- su - dh -c 'dh inventory'`

## 4. Wiring agents to it (MCP)

On each workstation that runs agents, add:

```sshconfig
Host dreamhost-agent
  HostName 192.168.1.50
  User dh
  IdentityFile ~/.ssh/your_workstation
```

and register the server with Claude Code:

```bash
claude mcp add --scope user dreamhost -- ssh -T dreamhost-agent /opt/dreamhost/bin/dh-mcp
```

or drop `.mcp.json.example` (renamed `.mcp.json`) into a project. Any MCP client that can launch a
stdio command works the same way.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DREAMHOST_API_KEY` | — | Key, overrides the file |
| `DREAMHOST_API_KEY_FILE` | `/etc/dreamhost/api-key` | Key file (must be 0600) |
| `DREAMHOST_STATE_DIR` | `<repo>/state` | Inventories, DNS snapshots, backups, audit log |
| `DREAMHOST_API_BASE` | `https://api.dreamhost.com` | For testing against a mock |

## Nightly pull backups (optional)

`bin/dh-backup-nightly` pulls each listed shell user's home (rsync mirror, minus `logs/`) and, if a
site directory is given, a `mysqldump` of that site's DB (creds read on the server from
`wp-config.php` or a Bedrock `.env`). DB dumps older than `KEEP_DAYS` (default 14) are pruned.

```bash
# inside the CT, as root
printf 'dreamhost-mysite example.com\n' > /etc/dreamhost/backup-sites
cat > /etc/cron.d/dreamhost-backup <<'CRON'
DREAMHOST_STATE_DIR=/var/lib/dreamhost
17 10 * * * dh /opt/dreamhost/bin/dh-backup-nightly >> /var/lib/dreamhost/backup.log 2>&1
CRON
```

To keep backups off the CT's root disk, bind-mount a host directory over
`/var/lib/dreamhost/backups` (on the Proxmox host; uid 1000 in an unprivileged CT is 101000 on the host):

```bash
install -d -m 750 -o 101000 -g 101000 /mnt/backups/dreamhost
pct set $VMID -mp0 /mnt/backups/dreamhost,mp=/var/lib/dreamhost/backups,backup=0
```
