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
  at 50 MB (ten files of 5 MB), and backups are kept for 14 days unless you change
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

### Optional

* **Lidarr webhook** — *API & webhooks › Lidarr webhook* shows how to create a Webhook
  connection in Lidarr so it tells Lydarr about imports and renames as they happen.
  Without it, Lydarr finds the same changes on its next scheduled pass.
* **Your own folders** — music that Lidarr does not manage can get lyrics too: mount it
  and add it in *Settings › Library › Your own folders*.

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
