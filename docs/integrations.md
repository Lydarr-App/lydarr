# Integrations

Lydarr works on its own with nothing configured outside it. This page covers three
optional connections: the Lidarr webhook, the LRCLIB-compatible API for players, and
Plex. Everything here is in *API & webhooks*, under *Integration* in the menu, except
the Plex connection, which is in [Settings › Connect](settings.md#connect).

## Lidarr webhook

Lydarr finds every change in Lidarr on its own, with the scheduled *Sync with Lidarr*
(every hour by default) and the nightly scan. The webhook only makes it faster: Lidarr
tells Lydarr the moment it imports or renames something, and Lydarr looks at that
artist right away.

It is Lidarr's built-in **Webhook** connection. Nothing has to be installed inside the
Lidarr container.

### Set it up

*API & webhooks › Lidarr webhook* shows the values to copy.

1. In Lidarr, open *Settings › Connect*, press **+** and choose **Webhook**.
2. **URL**: Lydarr's address followed by `/api/webhook/lidarr`, for example
   `http://lydarr:8585/api/webhook/lidarr` if both containers share a Docker network.
   With a *URL base*, it goes in front: `http://lydarr:8585/lydarr/api/webhook/lidarr`.
3. **Method**: `POST`. Leave *Username* and *Password* empty.
4. **Headers**: add one named `X-Webhook-Token`, with the **Webhook token** from
   [Settings › General › Security](settings.md#general) as its value.
5. Tick the events below, and press **Test**.

The token goes **only in the header**, never in the URL: a URL ends up in the logs of
any proxy along the way, and in configurations people share when asking for help.
The token is not the API key. It can only tell Lydarr that something changed in
Lidarr, and it is never written to the log. A request without the right token is
refused and counted in *API & webhooks*.

### Which events to tick

| Event in Lidarr | What Lydarr does |
|---|---|
| On Release Import | looks at the artist again and searches lyrics for the new files |
| On Upgrade | the same: an upgraded file is a new file |
| On Rename | looks at the artist again, without searching lyrics |
| On Artist Add | the same |
| On Album Delete | the same |
| On Artist Delete | leaves it to the next scheduled sync, which is the one that removes artists |
| Test | records that it arrived, and nothing else |

Leave every other event unticked. Lydarr ignores them, and also ignores *On Retag*:
retagging does not change how Lydarr recognises a file, and Lidarr sends one event per
file, in bursts nobody asked for.

Lidarr sends nothing for manual imports or for a single deleted file. The scheduled
sync picks those up.

### What Lydarr does with the events

* It answers Lidarr at once and does the work afterwards, so Lidarr is never kept
  waiting.
* It groups events by artist, and acts on an artist once that artist has gone
  **20 seconds** without new events.
* When more than **10 artists** are waiting at once —a large import, a rename of the
  whole library— it stops going artist by artist. It waits until Lidarr has been
  quiet for **10 minutes** and then runs one full sync, at most once an hour.
* Until Lydarr is set up and has finished its first full sync, it ignores events: that
  first sync brings in everything anyway.
* An event older than the last full sync, scan and reconciliation that finished well
  is dropped: that pass already saw the change.
* It waits its turn behind any task that is already running, and never runs at the
  same time as *Sync with Lidarr*.

*API & webhooks › Lidarr webhook* shows the events received in the last seven days and
what Lydarr did with each artist.

## LRCLIB-compatible API

Lydarr answers the same requests as [LRCLIB](https://lrclib.net), from the lyrics it
already has. A player that can talk to LRCLIB can ask Lydarr instead: it then gets
the lyrics Lydarr resolved for your library, including the ones you made, without
going to the internet.

It follows LRCLIB's API, but it **has not been tested with a specific player yet**. If
you try it with one, please tell us how it went in
[Issues](https://github.com/lydarr-app/lydarr/issues), with the player and its version;
tested players will be listed here, as Plex is below.

| Route | What it returns |
|---|---|
| `GET /api/get?artist_name=…&track_name=…&album_name=…&duration=…` | one lyric. Artist and title are compared the same way Lydarr compares them when it searches, and the duration may differ by up to 2 seconds, as on LRCLIB |
| `GET /api/get/{id}` | one lyric by its id |
| `GET /api/search?q=…` | a search by text, in title, artist and album. `track_name`, `artist_name` and `album_name` narrow it |

The answers have the same shape as LRCLIB's: `id`, `trackName`, `artistName`,
`albumName`, `duration`, `instrumental`, `plainLyrics` and `syncedLyrics`. What Lydarr
does not have gets a `404` on `/api/get` and an empty list on `/api/search`; Lydarr
does not ask LRCLIB on the player's behalf. With a *URL base*, the routes go under it.

### The API key

By default the API asks for Lydarr's API key. It accepts it in the `X-Api-Key` header
**or** in the URL, as `?api_key=…`, for players that cannot add a header.
*API & webhooks › LRCLIB-compatible* has a
**Copy player URL with key** button.

A key in a URL can end up in browser history and proxy logs; Lydarr masks it in its
own log. If you would rather not hand out the key, you can turn off *Ask players for
the API key* in [Settings › General › LRCLIB-compatible API](settings.md#general).
The API is read-only, but then anyone who can reach Lydarr can read lyrics through it.

The key is the same one the rest of the API uses, so regenerating it means updating
the URL in your players too.

*API & webhooks › LRCLIB-compatible* shows how many requests came in during the last
seven days and how many were answered from Lydarr.

## Lydarr's own API

Everything the web interface does goes through `/api/v1`, which always asks for the
API key in the `X-Api-Key` header. *API & webhooks › Lydarr API* shows the base URL and
an example. See [Security](security.md) for how the key works.

## Plex

Plex reads the lyric files Lydarr writes next to the audio, but only notices new ones
at its next library scan. The Plex connection closes that gap: after each writing
pass, Lydarr asks Plex to reread the albums whose lyrics changed.

### What was tested

Tested with **Plex Media Server 1.43.4**, with Plex mounting the same disks at a
different path than Lydarr:

| Test | Result |
|---|---|
| Plex reads Lydarr's synced `.lrc` files | yes, as local lyrics |
| Refreshing the folder (a partial library scan) | does **not** pick up a new `.lrc`: the scan looks for new or changed audio, and the audio did not change |
| Refreshing the album's metadata | picks up the new lyrics within seconds, without touching the audio. This is what Lydarr asks for |
| Finding an album from a file path | works through Plex's library search |

And how Plex shows the files Lydarr can write:

| Next to the audio, or inside it | Plex |
|---|---|
| Synced `.lrc` with Lydarr's header | shows it |
| Plain lyrics as `.txt` with no header | shows it |
| Plain lyrics as `.lrc`, with or without a header | keeps loading and shows nothing. This is why Lydarr writes plain lyrics to `.txt` |
| A lyric inside the audio file only | does not show it |
| A lyric inside the audio file and a `.lrc` next to it | shows the `.lrc` |

Other players and media servers (Jellyfin, Emby and the like) have not been tested.

### Set it up

In [Settings › Connect](settings.md#connect), on the *Plex Media Server* card:

1. **Address**: how Lydarr reaches Plex, such as `http://plex:32400` if both containers
   share a Docker network.
2. **Token**: your `X-Plex-Token`. In Plex Web, open a track's **⋯** menu ›
   *Get Info* › *View XML*: the address of the page that opens ends in
   `X-Plex-Token=…`. Or copy `PlexOnlineToken` from the server's `Preferences.xml`.
3. Press **Test connection**. It asks Plex for its libraries and shows its version;
   testing saves nothing. When Plex answers, the connection is switched on and the
   rest of the card appears.
4. **Music library**: choose your music library. If Plex has only one, it is chosen
   for you.
5. **Where Plex sees your folders**: Plex usually mounts the same disks somewhere
   else, such as `/data/Music` where Lydarr sees `/music`. Lydarr pairs each of its
   folders with a Plex folder by their last folder name; check each pair, or choose
   **Not in Plex** for a folder Plex does not have.
6. Press **Save**, as on every Settings page.

The token travels only in the `X-Plex-Token` header, never in the URL, and is masked
in the log. A backup you download from *System › Backup* leaves it out.

### How it works

* Each time Lydarr writes, replaces or sets aside a lyric file, it notes the album.
  After the writing pass, the *Notify Plex* task asks Plex to refresh each of those
  albums, one at a time, with a pause of 500 ms between requests. It also runs on its
  own every hour, in case anything is still waiting.
* An album Plex does not have yet counts as notified: Plex reads the lyrics when it
  scans it.
* If Plex does not answer, what is waiting is kept and sent on a later pass. A token
  Plex refuses is reported as such.
* Turning the connection off keeps the address and the token. While it is off,
  Lydarr keeps noting the albums, and sends them when you turn it back on.

The *Status* block on the card, and the Plex row in *API & webhooks › Lydarr API*,
show whether Plex is answering, how many albums are waiting, and the last notice.
