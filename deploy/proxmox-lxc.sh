#!/usr/bin/env bash
# Create (or update) a Proxmox LXC that runs the DreamHost toolkit.
# Run ON the Proxmox host as root. Idempotent: re-running updates the code.
#
#   VMID=300 IP=192.168.1.50/24 GW=192.168.1.1 ./proxmox-lxc.sh
#
# Settings (env vars):
#   VMID       container id (required)
#   IP         static address with prefix, or "dhcp"           (default dhcp)
#   GW         gateway, required with a static IP
#   NAMESERVER space-separated DNS servers                      (default: host's)
#   SEARCHDOMAIN                                               (default: none)
#   CT_HOSTNAME (default dreamhost-agent)
#   STORAGE    rootfs storage (default local-lvm)   DISK  GB (default 8)
#   MEMORY     MB (default 512)   CORES (default 1)   BRIDGE (default vmbr0)
#   TEMPLATE   Debian 12/13 template volid (default: newest debian-* in local:vztmpl)
#   REPO       git URL      (default https://github.com/grioghar/dreamhost-agent-toolkit.git)
#   AUTHORIZED_KEY  a public key allowed to SSH in as the "dh" user (your workstation / agents)
set -euo pipefail

: "${VMID:?set VMID}"
IP=${IP:-dhcp}; HOSTNAME=${CT_HOSTNAME:-dreamhost-agent}
STORAGE=${STORAGE:-local-lvm}; DISK=${DISK:-8}; MEMORY=${MEMORY:-512}; CORES=${CORES:-1}
BRIDGE=${BRIDGE:-vmbr0}
REPO=${REPO:-https://github.com/grioghar/dreamhost-agent-toolkit.git}

if ! pct status "$VMID" >/dev/null 2>&1; then
  TEMPLATE=${TEMPLATE:-$(pveam list local | awk '/debian-1[23]-standard/{print $1}' | sort -V | tail -1)}
  [ -n "$TEMPLATE" ] || { echo "No Debian template; run: pveam update && pveam download local debian-13-standard_..." >&2; exit 1; }
  NET="name=eth0,bridge=$BRIDGE,ip=$IP"
  [ "$IP" != dhcp ] && NET="$NET,gw=${GW:?set GW for a static IP}"
  args=(--hostname "$HOSTNAME" --cores "$CORES" --memory "$MEMORY" --swap 256
        --rootfs "$STORAGE:$DISK" --net0 "$NET" --unprivileged 1 --features nesting=1
        --onboot 1 --ostype debian --tags "infra;dreamhost"
        --description "DreamHost agent toolkit ($REPO). Code /opt/dreamhost, state /var/lib/dreamhost, API key /etc/dreamhost/api-key (0600, user dh).")
  [ -n "${NAMESERVER:-}" ] && args+=(--nameserver "$NAMESERVER")
  [ -n "${SEARCHDOMAIN:-}" ] && args+=(--searchdomain "$SEARCHDOMAIN")
  echo "Creating CT $VMID from $TEMPLATE"
  pct create "$VMID" "$TEMPLATE" "${args[@]}"
fi
pct status "$VMID" | grep -q running || pct start "$VMID"
for _ in $(seq 30); do pct exec "$VMID" -- getent hosts deb.debian.org >/dev/null 2>&1 && break; sleep 2; done

pct exec "$VMID" -- env LC_ALL=C.UTF-8 LANG=C.UTF-8 REPO="$REPO" AUTHORIZED_KEY="${AUTHORIZED_KEY:-}" bash -euo pipefail -c '
export DEBIAN_FRONTEND=noninteractive
apt-get -qq update
apt-get -qq install -y python3 openssh-client openssh-server rsync git ca-certificates cron >/dev/null
id dh >/dev/null 2>&1 || useradd -m -s /bin/bash dh
install -d -o dh -g dh -m 700 /etc/dreamhost /var/lib/dreamhost /home/dh/.ssh
if [ -d /opt/dreamhost/.git ]; then su dh -c "git -C /opt/dreamhost pull -q --ff-only"
else install -d -o dh -g dh /opt/dreamhost && su dh -c "git clone -q $REPO /opt/dreamhost"; fi
ln -sf /opt/dreamhost/bin/dh /usr/local/bin/dh
ln -sf /opt/dreamhost/bin/dh-mcp /usr/local/bin/dh-mcp
cat >/etc/profile.d/dreamhost.sh <<EOF
export DREAMHOST_STATE_DIR=/var/lib/dreamhost
EOF
# dh-mcp over "ssh -T" does not read profile.d, so set it for non-login shells too
grep -q DREAMHOST_STATE_DIR /home/dh/.bashrc 2>/dev/null || echo "export DREAMHOST_STATE_DIR=/var/lib/dreamhost" >> /home/dh/.bashrc
[ -f /home/dh/.ssh/id_ed25519 ] || su dh -c "ssh-keygen -q -t ed25519 -N \"\" -C dreamhost-agent@$(hostname) -f /home/dh/.ssh/id_ed25519"
touch /home/dh/.ssh/config /home/dh/.ssh/authorized_keys
if [ -n "$AUTHORIZED_KEY" ] && ! grep -qF "$AUTHORIZED_KEY" /home/dh/.ssh/authorized_keys; then
  echo "$AUTHORIZED_KEY" >> /home/dh/.ssh/authorized_keys
fi
chown -R dh:dh /home/dh/.ssh; chmod 600 /home/dh/.ssh/*; chmod 644 /home/dh/.ssh/id_ed25519.pub
systemctl enable -q --now ssh
su dh -c "DREAMHOST_STATE_DIR=/var/lib/dreamhost /opt/dreamhost/bin/dh spec refresh"
'
echo
echo "Done. CT $VMID is ready. Next steps (see docs/SETUP.md):"
echo "  1. Add this public key to each DreamHost shell user's ~/.ssh/authorized_keys:"
pct exec "$VMID" -- cat /home/dh/.ssh/id_ed25519.pub | sed 's/^/       /'
echo "  2. Add a Host block per shell user to /home/dh/.ssh/config inside the CT."
echo "  3. Store the API key (paste it, Enter, Ctrl-D):"
echo "       pct exec $VMID -- sh -c 'umask 077; cat > /etc/dreamhost/api-key && chown dh:dh /etc/dreamhost/api-key'"
