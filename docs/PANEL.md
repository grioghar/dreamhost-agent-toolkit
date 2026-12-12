# Panel recipes (things the API can't do)

Tested December 2026 on panel.dreamhost.com. The account owner signs in; the agent drives the browser
with the user watching. Never type the account password, and never copy credentials the panel shows
into chat or files.

**Browser choice.** Use the user's real Chrome (an extension like Claude in Chrome). Embedded/agent
browsers that auto-cancel `confirm()` dialogs or block popups break two flows below (deleting a database,
opening the File Manager).

## Give an agent SSH access to a shell user, without its password

The panel has no "add SSH key" form. Use the web File Manager, which signs in for you:

1. Websites → **SFTP Users & Files** → the user → **Manage files** (opens the File Manager in a popup).
   Its URL carries the user's SFTP credentials: don't log, copy or reuse it.
2. In the user's home: New → Folder `.ssh`; inside it New → File `authorized_keys`.
3. Open it, paste the public key on one line, end with a newline, **Save**, Close.
4. Test from the runner: `dh ssh run <alias> whoami`, then tighten over SSH:
   `chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys`
   (the File Manager creates 755/644, which sshd accepts; 700/600 is tidier).

For **SFTP-only** users the same key works for key-based `sftp` (no need to switch them to Shell); `dh ssh run`
needs a Shell user. `bin/dh-wp-pull` uses this to back up a WordPress site from an SFTP-only user: it reads
`wp-config.php` over SFTP and runs `mysqldump` on any Shell user (DB hosts are reachable from every shell host).

File Manager quirks: the first click after it opens only focuses the window, so click an empty area before the
toolbar's New (third icon). In the New Folder / New File dialog, type the name followed by Enter; the OK button
sometimes doesn't register. A new file opens straight in the editor.

## Get a MySQL database and user without anyone typing a password

Creating a DB by hand needs a password typed into the panel. Instead, add the site with the
**one-click WordPress** installer ("Custom installation"): DreamHost creates the DB, user and password
and writes them into `wp-config.php` on the server, where `dh db query/dump` and server-side scripts
read them. Decline the add-ons and AI terms. If the site will run something else (e.g. Bedrock),
copy `wp-config.php` aside (`install -m 600`), point the web directory elsewhere, and delete the stock
files; the stock tables use a random prefix (`wp_xxxxxx_`) and don't collide with an import using `wp_`.

The DB hostname is `mysql.<site-domain>`.

## Change a site's web directory

Websites → Manage → **Settings** → Directories → **Modify**. Click Modify *before* typing: the field is
hidden until then. Enter the path relative to the home (e.g. `example.com/web` for Bedrock), Save.
It applies in about a minute. Files aren't moved. The directory should exist first.

## Delete a website

Websites → Manage → Settings → bottom → **Permanently Delete Domain**. The shell user and its files
stay; remove the leftover `~/<domain>` over SSH (after `dh backup`).

## Delete a MySQL database

Websites → MySQL Databases → the DB → Delete. It goes to a recycle bin (restorable for about 30 days).
The Delete button raises a browser `confirm()`; browsers that auto-cancel it make it silently fail.

## Facts the panel shows that the API doesn't

- **Web IP vs SSH host:** a site's A record (web server IP) differs from the IP of the
  `*.dreamhost.com` shell host. Check `dig <site>` rather than assuming.
- **CLI PHP version** defaults to an older PHP than the site's. Put the site's version first on the
  shell user's PATH (`export PATH=/usr/local/php84/bin:$PATH` in `~/.bash_profile` and `~/.bashrc`) and
  in crontab lines. Per-version php.ini overrides go in `~/.php/<ver>/phprc`.
- **Logs:** `~/logs/<domain>/http/` and `~/logs/<domain>/https/` are separate; HTTPS traffic is in
  `https/access.log`.
  `~/logs` itself is read-only for the shell user: a cron line that redirects there fails before its command
  starts, with no log to show for it. Log to a file in `$HOME` instead.
