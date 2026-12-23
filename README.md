<p align="center">
  <img src="frontend/public/brand/icon-256.png" alt="Lydarr" width="128" height="128">
</p>

# Lydarr

[![License: AGPL v3 or later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](LICENSE)

Lydarr is a lyrics manager for music libraries managed by [Lidarr](https://lidarr.audio).
It finds lyrics for every track Lidarr knows about and writes them next to the audio:
synced lyrics as `.lrc` files and plain lyrics as `.txt` files. It keeps them there when
Lidarr renames, moves or upgrades your files. It works alongside Lidarr: Lidarr manages the music, Lydarr the lyrics.

## Major Features Include

* Reads your catalogue from Lidarr: canonical names, MusicBrainz IDs and the tracks you
  should have.
* Scans your library and recognises every file by its audio stream, so a file keeps its
  identity through renames, moves and retagging.
* Fetches synced and plain lyrics from [LRCLIB](https://lrclib.net), checking artist and
  title before accepting a match. Up to two servers of your own go first, such as a copy
  of LRCLIB on your network or another public mirror, and `lrclib.net` always goes last.
* Writes `.lrc` and `.txt` files next to the audio, and rewrites them when Lidarr renames
  a folder.
* Never overwrites lyrics you edited by hand.
* Nothing is irreversible by default: replaced files go to a recycle bin first. You can
  turn it off.
* An LRCLIB-compatible API, so players that already talk to LRCLIB can ask Lydarr
  instead.
* Your own folders, outside Lidarr, get lyrics too.
* Coverage dashboard, a review queue for the doubtful matches, and a list of problem
  files.
* Scheduled tasks, automatic database backups, and an optional webhook so Lidarr can
  tell Lydarr the moment something changes.

## Installation

Lydarr runs as a Docker container, next to your Lidarr.

### What it needs

Measured on two libraries on a network share (CIFS), with Lydarr on a four-core virtual
machine:

| | 860 files | 6,994 files |
|---|---|---|
| First scan | about 3.5 minutes | 41 minutes |
| Later scans | — | 13 seconds |
| First sync with Lidarr | — | about 100 seconds, 71 artists |
| Importing the lyric files you already had | — | 90 seconds, 2,415 files |

* **Memory:** about 150 MB of its own, idle or scanning. During the first scan,
  `docker stats` can show more: it counts the kernel's file cache for the audio being
  read, which the kernel frees on its own. Lydarr asks the kernel not to keep it, and
  the peak measured was about 400 MB.
* **CPU:** the first scan reads every audio file once, with `ffmpeg`, four files at a
  time, and keeps the cores busy while it runs. Monkey's Audio (APE) files take longer:
  they are decoded to be recognised. To leave more for the rest of the machine, lower
  *Parallel readers* in *Settings › Library › Scanning*. After the first scan Lydarr only
  reads files that changed, and sits idle most of the time.
* **Disk:** `/config` holds the database, the logs, the backups and a copy of the
  artwork. With the 860-file library: a 6 MB database and 100 MB of artwork. Logs stop
  at about 55 MB (the current file and ten older ones, 5 MB each), and backups are kept for 14 days unless you change
  *Keep backups for*.

The first scan is the long one, and Lydarr can be used while it runs.

### Docker Compose

```yaml
services:
  lydarr:
    container_name: lydarr
    image: ghcr.io/lydarr-app/lydarr:latest
    restart: unless-stopped
    environment:
      - PUID=1000                  # the same user Lidarr runs as
      - PGID=1000                  # the same group Lidarr runs as
      - TZ=Etc/UTC                 # your time zone, e.g. Europe/London
    volumes:
      - /path/to/lydarr/config:/config
      - /path/to/music:/music      # exactly as Lidarr mounts it
      # Optional: your own collections, music Lidarr does not manage. One line each,
      # every one at its own path inside the container.
      # - /path/to/my/collection:/music_own
      # - /path/to/my/vinyl:/music_own2
    ports:
      - 8585:8585
```

The same file is in [`docker/docker-compose.yml`](docker/docker-compose.yml).

### Parameters

| Parameter | Function |
|---|---|
| `-p 8585:8585` | The web interface and the API |
| `-e PUID=1000` | User the container writes files as. **Use the same as Lidarr** |
| `-e PGID=1000` | Group the container writes files as. **Use the same as Lidarr** |
| `-e TZ=Etc/UTC` | Time zone for schedules and the dates you see |
| `-v /config` | `config.xml`, the database, logs and backups |
| `-v /music` | Your music library. **Mount it exactly as Lidarr does** |
| `-v /music_own` | Optional: a collection of your own, music Lidarr does not manage. Mount as many as you have, each at its own path |

Everything else — the connection to Lidarr, schedules, thresholds — is set in the web
interface, the same way it is in Lidarr.

**Changing the port takes more than Restart.** *Port* in *Settings › General* is the port
Lydarr listens on *inside* its container. After saving it and pressing **Restart** —next
to *Save*, or in *System › About*—, edit the port mapping in your compose file to point
to the new one —for example `8586:8586`— and recreate the container
(`docker compose up -d`), or Lydarr is unreachable. For everything else that says
*Requires restart* — *URL base* and *Bind address* — and for changes you make to
`config.xml` by hand, **Restart** is enough.

### Mount your music exactly as Lidarr does

This is the one rule that matters. Use **the same host folder at the same container
path** that your Lidarr uses. If Lidarr sees `/music/Artist/Album/01 Track.flac`,
Lydarr must find that file at that very path.

If Lidarr has more than one root folder, mount every one of them the same way.

If your paths cannot match, say so in *Settings › Lidarr*, next to each root folder.
Lydarr reads Lidarr's root folders on its own and shows there where it found each one.

If you remove a root folder in Lidarr and add it back, Lidarr finds the files again but
does not restore monitoring. Check in Lidarr which artists and albums are monitored
afterwards. Lydarr picks the files up on its next pass on its own.

### Use the same user as Lidarr

Lydarr writes `.lrc` files inside your album folders. With a different `PUID`/`PGID`,
Lidarr may be unable to delete those folders when it renames or removes an album.

### Mount network shares without execute permission

Music files never need to be executable. If your library is a network share (CIFS/SMB),
mount it with `file_mode=0644` (folders keep `dir_mode=0755`, which they do need). It
costs nothing and means no file in your library can ever be run as a program, whatever
writes it.

Keep CIFS shares `soft`, which is the default, and do not add `hard`. With `hard`, a
share that goes away makes every read wait until it comes back, and Lydarr's screens
wait with it. With `soft`, the read gives up after a while and Lydarr carries on without
that folder.

### Prefer a local disk for `/config`

The database is SQLite, so we recommend keeping `/config` on a local disk rather than on
a network share or a Windows drive seen from WSL (`/mnt/c`, `/mnt/d`…). File locking
there is not always reliable, and a database can get corrupted. If you want your backups somewhere else,
mount that folder on `/config/backups`.

## First start

1. Open `http://your-server:8585`. A fresh install opens on the **welcome screen**:
   what Lydarr does, how it fits with Lidarr, and what to have at hand. Press
   **Set up Lydarr**.
2. The setup has seven steps, and each one saves when you go on:
   * **Lidarr** — the URL (`http://lidarr:8686` if both containers share a Docker
     network, `http://<server-ip>:8686` if they do not) and the API key, from Lidarr's
     *Settings › General › Security*. **Test** saves them, checks that Lidarr answers, and
     shows how Lidarr is set up: what it has, what Lydarr recommends, and a button to
     apply each recommendation that can be undone, or all of them at once.
   * **Where your music is** — Lidarr's root folders and where Lydarr finds each one. If
     one is not found, write where it is mounted in this container in its row and press
     **Save**. **Test folders** reads one file from each.
   * Your own collection, security and Plex are optional.
   * **Lyrics** — the LRCLIB servers, and whether **Find lyrics** runs on its own: it asks
     you to choose, because its first pass brings in thousands of lyrics. Up to two
     servers of your own go first, like a copy of LRCLIB on your network, and the public
     `lrclib.net` always goes last: it is the one always up to date. Lydarr asks server 1;
     what it lacks, or has only as plain text, goes to the next one. **Test** checks each
     one. Change them later in *Settings › Matching*.
   * **Ready** sums it up and starts the first sync and scan. The first scan reads every
     file once and takes the longest; you can follow it in *Tasks*. Lyric files you
     already had next to your audio are imported right after.
3. You can press **Finish later** at any step. What you saved stays, and a band says
   what is still missing, with a **Set up** button to come back. Nothing runs until
   Lidarr is connected, and nothing is scanned until Lydarr finds your music — the
   tasks wait instead of failing. *About* links back to the welcome screen, and has
   **Run the setup again** at the top right.

### The recycle bin

What Lydarr sets aside —a lyric file it replaces, audio Lidarr does not know— goes to its
recycle bin, never straight to deletion. With your own collection it lives there, and you
can name it. Without one, it is a hidden `.lydarr-recycle` folder in each Lidarr root
folder: Lidarr does not scan folders that start with a dot, and Plex does not index them,
so nothing set aside shows up in your library.

Every recycle bin holds a small `.lydarr-bin` file. It tells Lydarr that the folder is a
recycle bin whatever it is called, so a bin left by an earlier installation is skipped
instead of being scanned as music. Lydarr tells you where it is in *Messages*; delete it
yourself if you do not need what is inside.

### Secure it

From a private address the interface opens without a password. **Write your own
network in *Settings › General › Your networks*** — for example `192.168.1.0`.
Left empty, any private address counts as yours, including other containers on the
same Docker host.

**Write a name in *Host names*, even if Lydarr never leaves your network.** Left empty, a
malicious website opened from your network can take control of Lydarr through your
browser (DNS rebinding). It is a weakness of browsers, not of Lydarr, and this list is
how Lydarr closes it: with any name in it, every other name is refused. IP addresses and
`localhost` always work, so if you only use the IP address, `lydarr` is fine.

To open Lydarr from outside your network, **put it behind a reverse proxy that serves
HTTPS**, and set a username and password in the same page. Do not open port 8585 on your
router: over plain HTTP the password, and the API key the interface receives, travel in
the clear. **If Lydarr has been open on your network without a password, regenerate the
API key** (*Settings › General › Security*) when you turn sign-in on: anyone who opened the
interface from your network could have read it, and it does not expire. **Remove sign-in** takes them away again; it is refused while *Authentication
Required* is *Always*, because nobody could get in.

**Log out** is the power icon at the top right, next to your username. It only appears
where Lydarr asks for a password; from your networks it would sign you in again on its
own. It closes the session in that browser and does not change the API key.

**Behind a reverse proxy** — Nginx Proxy Manager, Traefik, Caddy — with a domain such as
`lydarr.example.com`:

* Serve it over **HTTPS** —a Let's Encrypt certificate is enough— and put the domain in
  *Host names*.
* A request that came through a proxy **never counts as your network**, even from home,
  so the interface asks for the username and password. At home you can still open it by
  its IP address without one.
* Players do not need any of this: the LRCLIB-compatible API only asks for the API key,
  wherever the request comes from.

### Locked out?

Like Lidarr, Lydarr keeps what it needs to start and let you in — the port, the API key,
*Authentication Required*, *Your networks* and *Host names* — in **`config.xml`**, in
your config folder (*System › About* shows its path). If the interface will not let you
in, that file is the way back. Lydarr reads it when it starts, so stop it before editing
and start it after.

Lydarr never stores your password, only a hash of it, so a forgotten password cannot be
recovered — it is replaced.

* **"*name* is not in Host names".** You opened Lydarr by a name it does not know. Open
  it by its IP address — that always works — and add the name in *Settings › General ›
  Host names*. Or add it to `<AllowedHosts>` in `config.xml`, separated by commas.
* **Authentication Required is *Except on your networks*.** Open Lydarr from one of
  your networks: it lets you in without a password, and you can set a new one in
  *Settings › General › Security*. The old one is not asked for. If your address is not
  in *Your networks*, add it to `<TrustedNetworks>` in `config.xml`.
* **It is *Always*, and you have the API key** — it is `<ApiKey>` in `config.xml`. Set a
  new password through the API:

  ```bash
  curl -X PUT http://your-server:8585/api/v1/settings \
    -H "X-Api-Key: <your API key>" -H "Content-Type: application/json" \
    -d '{"auth_password": "<new>", "auth_password_confirm": "<new>"}'
  ```

* **Otherwise**, switch it back to *Except on your networks* in `config.xml` and open
  Lydarr from your network:

  ```bash
  docker stop lydarr
  # in /path/to/lydarr/config/config.xml:
  #   <AuthenticationRequired>DisabledForLocalAddresses</AuthenticationRequired>
  docker start lydarr
  ```

If `config.xml` has a value Lydarr cannot use in one of those fields, it asks everyone
for a username and password rather than letting anyone in, and says so in *System ›
Messages*. Delete the file and Lydarr writes a new one at the next start, with a new API
key.

### Backups

Lydarr backs up its database every night to `/config/backups` and keeps 14 days of them
(*Settings › General › Keep backups for*). It also saves one before every update that
changes the database. *System › Backup* lists them, makes one now, and lets you download,
delete or **restore** any of them.

Restoring puts back the database from that moment — lyrics, decisions, settings and
history — and restarts Lydarr to do it. The current database is saved first as one more
backup, so a restore can be undone by restoring that one. `config.xml`, your username and
password, the webhook token and whether the recycle bin is on are kept as they are: you
sign in and reach Lydarr exactly as before. To restore a backup from another machine,
copy it into `/config/backups` and it appears in the list.

A **downloaded** backup leaves out your Lidarr API key, your Plex token, your password and
Lydarr's own secrets: anyone with Lydarr's API key can download one. Restored on a new
installation, it asks for the Lidarr key and the Plex token again. The copies in
`/config/backups` are complete.

If Lydarr will not start, restore by hand:

```bash
docker stop lydarr
cd /path/to/lydarr/config
mv lydarr.db lydarr.db.broken
rm -f lydarr.db-wal lydarr.db-shm
unzip -p backups/lydarr_backup_v<version>_<date>.zip lydarr.db > lydarr.db
chmod 600 lydarr.db
docker start lydarr
```

A backup made before an update is a plain `.db`: copy it as `lydarr.db` instead of
unzipping. A backup from an older version is updated when Lydarr starts.

### Optional

* **Lidarr webhook** — *API & webhooks › Lidarr webhook* shows how to create a Webhook
  connection in Lidarr so it tells Lydarr about imports and renames as they happen.
  Without it, Lydarr finds the same changes on its next scheduled pass.
* **Your own folders** — music that Lidarr does not manage can get lyrics too: mount it
  and add it in *Settings › Library › Your own folders*, or in the setup's *Your own
  collection* step. You can have several: mount each one at its own path —
  `/music_own`, `/music_own2`, `/music_vinyl`, any name you like— and add each of them.
  An own folder cannot sit inside one of Lidarr's root folders, nor contain one.

## Updating

```bash
docker compose pull lydarr
docker compose up -d lydarr
```

When an update changes the database, Lydarr saves a copy of it in `/config/backups`
first. If something goes wrong, restore that copy from *System › Backup*, or by hand as
described in [Backups](#backups). *Check for updates*, in *System › About*, tells you
when a new version is out.

## Troubleshooting

**The first scan takes a long time.** It reads every audio file whole, once, to
fingerprint its audio stream: that is what lets Lydarr recognise a file after Lidarr
renames or moves it. *Tasks* shows it as *Reading & hashing files*. Later scans only
read the files that changed, and take seconds. Lydarr can be used meanwhile.

**Thousands of files under *Needs review* during the first pass.** Until the first
reconciliation runs, right after the first scan, no file has been matched against
Lidarr's catalogue yet, so they all look uncatalogued. Wait for the first pass to finish:
what stays there is what Lidarr really does not know.

**The log says a task «is busy; retrying in 60 s».** Another pass holds what that task
needs — the first pass holds the sync, the scan and the reconciliation from start to
end. The task waits for its turn instead of giving up, and runs as soon as it is free.

**Lydarr cannot reach Lidarr at `http://localhost:8686`.** Inside its container,
`localhost` is Lydarr itself. Use `http://lidarr:8686` if both containers share a Docker
network, or the address of the machine Lidarr runs on.

**Behind Docker on Windows (WSL or Docker Desktop), *Your networks* does not tell your
devices apart.** Docker hides the real addresses there, and every browser reaches
Lydarr from the same Docker gateway, such as `172.24.0.1` — *System › About* shows the
address Lydarr sees. A network of yours like `192.168.1.0/24` then never matches, and
adding the Docker network would let in, without a password, anyone who reaches the
port. Set a username and a password instead: Lydarr asks once and remembers the
session. Through a reverse proxy, such as nginx, a password is always asked.

**Pages like *Coverage* take a minute, or say Lydarr took too long to answer.** Check
where `/config` lives. On a Windows drive seen from WSL (`/mnt/c`, `/mnt/e`…) every small
read of the database crosses from Linux to Windows, and a page that reads the whole
library makes thousands of them: measured, *Coverage* took 70 seconds there and
1.2 seconds with `/config` on the WSL disk, with the same library. Stop Lydarr, copy its
`/config` folder to a folder inside WSL, such as `/home/<you>/lydarr/config`, point the
volume there and start it again: nothing is lost. Backups can stay on the Windows drive,
mounted on `/config/backups`; they hold your Lidarr API key, and Lydarr cannot make them
private there, so keep that Windows folder for your user only. Sonarr, Radarr and Plex
keep their databases the same way.

**An artist gets almost no lyrics, and LRCLIB knows them by another name.** Some
artists are on LRCLIB under an international or transliterated name: `ВИА Гра` is there as
`Nu Virgos`. Add the other name as an alias, in *Settings › Matching › Artist aliases*,
or with *Also known as…* in the sheet of one of their songs without lyrics. When many of
their songs were not found, the artist's page says so and can look for the other name:
*Look for other names* asks LRCLIB for those songs without the artist and shows the names
that repeat, for you to say whether it is the same artist. Once you add one, Lydarr
searches again every song of that artist that has none, and keeps trying both names
from then on. It only tries the alias when the name on the tag finds nothing, and the
song title is checked just as strictly.

**A song is not found, but the same song in your own collection is.** For songs Lidarr
manages, Lydarr searches with Lidarr's title; for your own collection, with the title on
the file's tag. When the two are written differently they can find different things:
Lidarr calls one song `L.M.L` and LRCLIB has it as `ЛМЛ`, in Cyrillic, which is how the
file's tag writes it. Lydarr does not transliterate, and short titles must match
exactly, so `Cars` is never taken for `Cars 2`: a wrong lyric is worse than none.

**A message I marked as read is still in *Messages*.** It stays there, as read, for three
days, in case you want to look at it again; the daily *Clean up* removes it after that.
Messages you have not read are never removed, however old: they still ask for your
attention. The three days are `read_messages_retention_days`, from 1 to 3650, set through
the API (`PUT /api/v1/settings`).

**`10.20.30.0` or `10.20.30.0/24`?** They are the same: trailing zeros set the mask, as
in Plex. `10.20.0.0` is `10.20.0.0/16`.

## Support

* [Issues](https://github.com/lydarr-app/lydarr/issues) — bugs and feature requests.

## Disclaimer

Lyrics come from LRCLIB, a community database, and remain the property of their
respective rights holders. They are provided for personal use only.

Lydarr is an independent project, not affiliated with, endorsed by or sponsored by
Lidarr, MusicBrainz or LRCLIB.

## License

Copyright (C) 2026 Lydarr contributors

This program is free software: you can redistribute it and/or modify it under the terms
of the GNU Affero General Public License as published by the Free Software Foundation,
either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License along with
this program, in [LICENSE](LICENSE). If not, see <https://www.gnu.org/licenses/>.

SPDX-License-Identifier: `AGPL-3.0-or-later`
