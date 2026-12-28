<p align="center">
  <img src="frontend/public/brand/icon-256.png" alt="Lydarr" width="128" height="128">
</p>

# Lydarr

[![License: AGPL v3 or later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](LICENSE)

Lydarr is a lyrics manager for music libraries managed by [Lidarr](https://lidarr.audio).
It finds lyrics for every track Lidarr knows about and writes them next to the audio:
synced lyrics as `.lrc` files and plain lyrics as `.txt` files. It keeps them there when
Lidarr renames, moves or upgrades your files. It works alongside Lidarr: Lidarr manages the music, Lydarr the lyrics.

![The Coverage page: tracks on disk, split between Lidarr and your own collection](docs/img/coverage.webp)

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
* An LRCLIB-compatible API, so a player that talks to LRCLIB can ask Lydarr instead.
  It follows LRCLIB's API but has not been tested with a specific player yet.
* Your own folders, outside Lidarr, get lyrics too.
* Coverage dashboard, a review queue for the doubtful matches, and a list of problem
  files.
* Scheduled tasks, automatic database backups, and an optional webhook so Lidarr can
  tell Lydarr the moment something changes.
* Optionally writes the lyrics inside the audio files too, and asks Plex to pick up the
  new ones.

## Quick start

Lydarr runs as a Docker container next to your Lidarr, with the same user and the same
music mount. The image is for `amd64` (x86-64) machines only.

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

Save it as `docker-compose.yml`, with your own paths, and start it from that folder:

```bash
docker compose up -d lydarr
```

Then open `http://<your-server>:8585`. A short assistant connects Lydarr to Lidarr,
checks where your music is, and runs the first pass. The full walk-through is in
[Installation](docs/installation.md) and [First start](docs/first-start.md).

## Documentation

| Page | What it covers |
|---|---|
| [Installation](docs/installation.md) | what Lydarr needs, the compose file, every parameter, mounts and permissions |
| [First start](docs/first-start.md) | the setup assistant, step by step, and what happens after it |
| [Using Lydarr](docs/using-lydarr.md) | every screen of the menu, in order |
| [Settings](docs/settings.md) | every settings page, with its defaults and ranges |
| [How it works](docs/how-it-works.md) | how lyrics are found and checked, and what Lydarr writes to your library |
| [Integrations](docs/integrations.md) | the Lidarr webhook, the LRCLIB-compatible API and Plex |
| [Security](docs/security.md) | sign-in, your networks, host names, and what Lydarr connects to |
| [Updating](docs/updating.md) | updating, backups, and restoring |
| [Troubleshooting](docs/troubleshooting.md) | every message and band Lydarr shows, and what to do |

## Support

* [Issues](https://github.com/lydarr-app/lydarr/issues) — bugs and feature requests.

**Contributing** — Pull requests are not open yet. Bug reports and ideas are very welcome as [issues](https://github.com/lydarr-app/lydarr/issues).

## Disclaimer

Lyrics come from LRCLIB, a community database, and remain the property of their
respective rights holders. They are provided for personal use only.

Lydarr is an independent project, not affiliated with, endorsed by or sponsored by
Lidarr, MusicBrainz, LRCLIB or fanart.tv.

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
