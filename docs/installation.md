# Installation

Lydarr runs as a Docker container, next to your Lidarr. It reads Lidarr's catalogue
through Lidarr's API and writes lyric files into the same music folders Lidarr manages,
so the two containers have to see your music the same way.

## Requirements

* **Docker**, with Docker Compose if you use the file below.
* **A Lidarr** that Lydarr can reach over the network, and its API key.
* **An `amd64` (x86-64) machine.** The image is built for `linux/amd64` only.
* **`/config` on a local disk** (see [below](#prefer-a-local-disk-for-config)).

`ffmpeg` and `ffprobe` come inside the image: you do not need to install anything else.
[What it needs](#what-it-needs) has the memory, CPU and disk measured on two libraries.

## Docker Compose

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
      # Database, logs and backups. On a local disk: not a network share, and not
      # a Windows drive seen from WSL.
      - /path/to/lydarr/config:/config
      # Your music, EXACTLY as Lidarr mounts it: the same host folder at the same
      # container path. One line per Lidarr root folder.
      - /path/to/music:/music
      # Optional: your own collections, music Lidarr does not manage, for Settings ›
      # Library › Your own folders. One line each, every one at its own path.
      # - /path/to/my/collection:/music_own
      # - /path/to/my/vinyl:/music_own2
    ports:
      - 8585:8585
```

The same file, with an explicit `healthcheck` block, is in
[`docker/docker-compose.yml`](../docker/docker-compose.yml). The block is optional: the
image already has the same health check built in.

Start it with:

```bash
docker compose up -d lydarr
```

*Compose Up* in VS Code and deploying the stack in Portainer do the same.

Then open `http://your-server:8585` and follow [First start](first-start.md).

Do not add the Lidarr URL or API key to the compose file. Everything except where
Lydarr runs is set in the web interface, the same way it is in Lidarr.

## Parameters

| Parameter | Function |
|---|---|
| `-p 8585:8585` | The web interface and the API |
| `-e PUID=1000` | User the container writes files as. **Use the same as Lidarr** |
| `-e PGID=1000` | Group the container writes files as. **Use the same as Lidarr** |
| `-e TZ=Etc/UTC` | Time zone for schedules and the dates you see. Dates are stored in UTC; this only changes how they are shown and when scheduled tasks run |
| `-v /config` | `config.xml`, the database, logs and backups |
| `-v /music` | Your music library. **Mount it exactly as Lidarr does** |
| `-v /music_own` | Optional: a collection of your own, music Lidarr does not manage. Mount as many as you have, each at its own path |

### Optional environment variables

| Variable | Default | Function |
|---|---|---|
| `UMASK` | `022` | File mode mask for what Lydarr creates. The default leaves lyric files readable by Lidarr and Plex |
| `BACKUPS_DIR` | `/config/backups` | Where backups go. Point it at a separate volume so losing `/config` does not take the backups with it |
| `UPDATE_CHECK_URL` | GitHub's latest-release address for Lydarr | Where *Check for updates* asks for the latest version. Leave it unset unless you run your own service. Empty, or not `http`/`https`, falls back to the default |

`FFMPEG_PATH` and `FFPROBE_PATH` are already set in the image. They are container
settings on purpose, not something the web interface can change: *Settings › Library ›
Audio reading* shows them, read-only.

### Health check

The image checks `/ping` every 30 seconds, on the port and *URL base* Lydarr is really
listening on. `/ping` needs no API key and answers `{"status": "OK"}` and nothing else.
While Lydarr cannot serve —for example, if its database cannot be opened— it answers
503 and the container shows as *unhealthy*. Docker does not restart it for that: see
[Troubleshooting](troubleshooting.md#lydarr-does-not-start).

### Changing the port

*Port* in *Settings › General › Host* is the port Lydarr listens on **inside** its
container. The port you open in the browser is the left side of the `ports:` mapping,
and can be different.

Changing *Port* takes more than **Restart**. After saving it and pressing **Restart**
—next to *Save*, or in *System › About*—, edit the port mapping in your compose file to
point to the new one —for example `8586:8586`— and recreate the container
(`docker compose up -d`), or Lydarr is unreachable. For the other two fields marked
*Requires restart* —*Bind address* and *URL base*— and for changes you make to
`config.xml` by hand, **Restart** is enough.

*Bind address* stays `*` inside a container: it means every interface.

## Mount your music exactly as Lidarr does

This is the one rule that matters. Use **the same host folder at the same container
path** that your Lidarr uses. If Lidarr sees `/music/Artist/Album/01 Track.flac`,
Lydarr must find that file at that very path.

If Lidarr has more than one root folder, mount every one of them the same way, one line
each.

Lydarr asks Lidarr for its root folders and looks for each one in its own container.
*Settings › Lidarr* lists them, with where Lydarr found each one. If your paths cannot
match, say where each folder is mounted in its row there (or in the setup's *Where your
music is* step). See [First start](first-start.md#2-where-your-music-is).

If you remove a root folder in Lidarr and add it back, Lidarr finds the files again but
does not restore monitoring. Check in Lidarr which artists and albums are monitored
afterwards. Lydarr picks the files up on its next pass on its own.

## Use the same user as Lidarr

Lydarr writes `.lrc` and `.txt` files inside your album folders. With a different
`PUID`/`PGID`, Lidarr may be unable to delete those folders when it renames or removes
an album.

To find them, look at `PUID` and `PGID` in Lidarr's own compose file. If it does not set
them, run `id <user>` on the host, with the user that owns your music: `uid` is `PUID`
and `gid` is `PGID`.

At every start the container gives `/config` to `PUID:PGID`. Your music folders are not
changed: Lydarr needs write access to them as that user.

## Mount network shares without execute permission

Music files never need to be executable. If your library is a network share (CIFS/SMB),
mount it with `file_mode=0644` (folders keep `dir_mode=0755`, which they do need). It
costs nothing and means no file in your library can ever be run as a program, whatever
writes it.

Keep CIFS shares `soft`, which is the default, and do not add `hard`. With `hard`, a
share that goes away makes every read wait until it comes back, and Lydarr's screens
wait with it. With `soft`, the read gives up after a while and Lydarr carries on without
that folder.

A share that goes away does not cost you anything: a scan that finds a root folder
missing or empty marks nothing as missing, and Lydarr does not write into it until it
comes back.

## Prefer a local disk for `/config`

The database is SQLite, so keep `/config` on a local disk rather than on a network share
or a Windows drive seen from WSL (`/mnt/c`, `/mnt/d`…). File locking there is not always
reliable, and a database can get corrupted. On a Windows drive it is also slow: see
[Troubleshooting](troubleshooting.md#pages-like-coverage-take-a-minute).

If you want your backups somewhere else, mount that folder on `/config/backups`, or set
`BACKUPS_DIR` to a separate volume.

## What it needs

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
* **Disk:** `/config` holds the database, `config.xml`, the logs, the backups and a copy
  of the artwork. With the 860-file library: a 6 MB database and 100 MB of artwork. Logs
  stop at about 55 MB (the current file and ten older ones, 5 MB each), and backups are
  kept for 14 days unless you change *Keep backups for* in *Settings › General*.

The first scan is the long one, and Lydarr can be used while it runs.

## Next steps

* [First start](first-start.md): the setup that opens on a fresh install.
* [Security](security.md): who can open Lydarr, and how to put it behind a reverse proxy.
* [Updating](updating.md): new versions and backups.
