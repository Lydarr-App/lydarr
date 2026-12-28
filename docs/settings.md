# Settings

Everything Lydarr lets you configure from the interface lives under **Settings**, in seven pages: [General](#general), [UI](#ui), [Lidarr](#lidarr), [Library](#library), [Matching](#matching), [Writing](#writing) and [Connect](#connect). This page goes through them in the order of the menu.

A few things work the same on every page:

- Changes are kept on screen until you press **Save**, at the top of the page. Leaving a page with unsaved changes asks first.
- Settings marked **Requires restart** only take effect after Lydarr restarts. When one is saved, a restart button appears next to **Save**.
- Settings marked **config.xml** below are stored in `config.xml`, in your `/config` folder, like in the other *arr apps. Changes saved in the interface apply straight away; edits to the file by hand apply after a restart. The file is also your way back in if you lock yourself out: see [Security](security.md).
- Numbers are checked when you save. A value outside its range is refused, and the message says which field, the allowed range and why.
- Scheduled tasks (when a scan runs, how often backups are made, Check for updates) are not set here: they are turned on, off and rescheduled in **Tasks**. See [Using Lydarr](using-lydarr.md).
- A few settings are fixed by the container and only shown here. See [Set by the container](#set-by-the-container).

The defaults below are those of a new installation.

## General

Host, security, logging and backups: Lydarr's own configuration.

**Host**

| Setting | What it does | Default | Range | Notes |
|---|---|---|---|---|
| Instance name | The name on the browser tab. Give each Lydarr a unique name if you run more than one. | `Lydarr` | | config.xml |
| Port | The port Lydarr listens on inside its container. The port you open in the browser can differ: the docker-compose port mapping points from it to this one. | `8585` | 1–65535 | config.xml, Requires restart |
| Bind address | The network interface Lydarr listens on. `*` means every interface, which is what a container needs; otherwise an IP address of this machine. | `*` | | config.xml, Requires restart |
| URL base | Only behind a reverse proxy that serves Lydarr under a path, like `/lydarr`. Empty serves Lydarr at the root. | empty | | config.xml, Requires restart |

**Security**

| Setting | What it does | Default | Range | Notes |
|---|---|---|---|---|
| Authentication Required | Who has to sign in to the web interface. **Except on your networks** lets in addresses from *Your networks* without a password; **Always** asks everyone. The API always needs its key, whatever this says. | Except on your networks | | config.xml |
| Username | The username for signing in. Only used when sign-in is required. | empty | | |
| Password | The password for signing in. Leave it empty to keep the current one. Changing it does not change the API key. **Remove sign-in** removes the username and password. | empty | | |
| Confirm password | The password again, to catch a typo. | | | |
| Your networks | Addresses let in without a password, separated by commas, like `192.168.1.0/24, 192.168.2.0/24`. Empty means any private address. | empty | | config.xml |
| Host names | The names you use to reach Lydarr, such as your domain or DDNS name. This list protects Lydarr from a malicious website opened from your network (DNS rebinding). If you only use the IP address, any name will do. IP addresses and `localhost` always work. | `lydarr` | | config.xml |
| API key | The key other apps use to talk to Lydarr. Shown with **Copy** and **Regenerate**. Regenerating it takes effect straight away, without Save, and apps using the old key stop working until you give them the new one. | generated on first start | | config.xml |
| Webhook token | What Lidarr sends so Lydarr knows an event really came from it. It can only tell Lydarr that something changed. Shown with **Copy** and **Regenerate**; after regenerating, paste the new token in Lidarr's Webhook connection. | generated on first start | | |

Neither the API key nor the webhook token is ever written to the log. If Lydarr was open on your network without a password, regenerate the API key when you turn sign-in on. See [Security](security.md) for how these fit together.

**LRCLIB-compatible API**

| Setting | What it does | Default |
|---|---|---|
| Ask players for the API key | Players that use Lydarr as an LRCLIB server send the key in the URL, as `?api_key=`. Off, anyone who can reach Lydarr can read lyrics through it. | On |

See [Integrations](integrations.md) for how to point a player at Lydarr.

**Outgoing connections**

These apply to everything Lydarr connects to: Lidarr, LRCLIB, Plex, cover downloads and the update check.

| Setting | What it does | Default |
|---|---|---|
| Verify certificates | Checks that HTTPS services are who they say they are. Turn it off only if your Lidarr uses a self-signed certificate. | On |
| Proxy | A proxy for outgoing connections, like `http://user:pass@proxy:3128`. Only needed if your network does not let Lydarr out directly. | empty (direct) |

**Logging**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Detail level | How much the log records. Shown here; changed in **Logs**, which explains each level. Stored in config.xml. | Info | |
| Size per file | A new log file starts when the current one reaches this size. | 5 MB | 1–500 MB |
| Files kept | Older log files beyond this number are deleted. | 10 | 1–100 |
| Also print to the container output | Writes the log to the container output too, where `docker logs` reads it. Useful when Lydarr will not start and the interface is unreachable. | On | |
| Secret masking in the log | Anything that looks like a key is masked before it is written. Always on; it cannot be turned off. | Always on | |

Log files are kept in `/config/logs`.

**Backups and how long things are kept**

| Setting | What it does | Default | Range |
|---|---|---|---|
| How often to back up | Set in **Tasks › Database backup**. | | |
| Keep backups for | Older database backups are deleted. | 14 days | 1–3650 days |
| Keep the action history for | What you see in **History**. Older entries are deleted. | 180 days | 1–3650 days |
| Keep records of deleted items for | Lets a file that comes back be recognised as the same one. | 180 days | 1–3650 days |

**Updates**

| Setting | What it does |
|---|---|
| Check for new versions | Turned on, off and scheduled in **Tasks › Check for updates**. Lydarr only tells you about a new version; updating means pulling a new image. See [Updating](updating.md). |

## UI

Style and defaults for the interface.

**Style**

| Setting | What it does | Default |
|---|---|---|
| Accent | The accent colour of the interface: turquoise or coral. Applies straight away, across the whole interface. | turquoise |

**Dates & times**

| Setting | What it does | Default |
|---|---|---|
| Time zone | Shown only. Set by `TZ` in your container. | |
| Time format | How times are shown: **24 hour** or **12 hour**. Everything is stored in UTC. | 24 hour |
| Show relative dates | Shows "12 min ago" and "yesterday" for recent events, and the date for older ones. | On |

**Albums**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Flag duration differences over | In an album, a track is marked when its file and Lidarr differ in length by more than this. Only a marker: Lydarr always uses the file's length. | 2 seconds | 0–120 seconds |

**Defaults**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Rows per page | How many rows the long lists show per page. | 50 | 1–1000 |
| Artists per page | How many cards **Artists** shows before it pages. | 200 | 1–1000 |
| Maximum rows per page | The most any list or API call returns at once. *Rows per page* and *Artists per page* cannot go over it. | 200 | 1–1000 |

## Lidarr

The connection everything else depends on. Lydarr does not catalogue your music: Lidarr does, and Lydarr reads the artists, albums and track titles from it. Until the connection is set, Lydarr runs nothing. See [First start](first-start.md) for a walkthrough.

**Connection**

| Setting | What it does | Default | Range |
|---|---|---|---|
| URL | The address Lydarr uses to reach Lidarr. Inside Docker, the container name and its internal port, like `http://lidarr:8686`. | empty | |
| API key | Lidarr's API key, found in Lidarr under **Settings → General → Security**. | empty | |
| Timeout | How long to wait for Lidarr to answer before giving up. | 30 seconds | 1–600 seconds |
| Retries | How many times to retry when Lidarr does not answer or fails, waiting longer each time. A rejected API key is not retried. | 3 | 0–10 |
| Unfinished sync turns red after | A sync that keeps stopping halfway is a warning at first; after this long its message in **Messages** becomes an error. | 24 hours | 1–720 hours |

**Lidarr root folders**

The folders Lidarr manages, read from Lidarr once the connection is saved, and where Lydarr finds each one in its own container. Lydarr finds them by itself; each row shows the folder as Lidarr names it and where Lydarr found it:

- In green, found and mounted.
- *not found from here*: Lydarr cannot find the folder, so nothing under it can be read. Mount it in the Lydarr container at the same path Lidarr uses, or choose where it is.
- In amber, found but not there right now, which usually means the volume is down. Nothing under it is marked as missing until it comes back.

**Change** lets you say where a folder really is in this container; what you choose wins over the folder Lydarr found. It is saved with **Save**.

**Test connection and paths** checks the connection, the API key, a real path from each root folder, and whether Lydarr can read Lidarr's settings, without saving first.

**How your Lidarr is set up**

Once Lydarr can read Lidarr, this card reviews the Lidarr settings that affect your lyrics: whether Lidarr imports `.lrc` files from downloads (which would overwrite yours), whether Lidarr has a recycle bin, whether it removes empty folders, whether it keeps audio tags in sync, and whether it scrubs existing tags. Each one has a switch, and **Apply to Lidarr** makes the changes you turned on. All can be undone except *Keep tags in sync with MusicBrainz*: it makes Lidarr rewrite the tags of every file, so it starts off and Lydarr asks before doing it. See [How it works](how-it-works.md#what-lydarr-changes-in-lidarr).

## Library

What gets scanned, how, and the guards that stop it.

**Your own folders**

Folders of music that Lidarr does not catalogue. Lydarr scans them and finds their lyrics too (by hand always, and automatically if *Search lyrics for My Own Collection* is on, under [Matching](#matching)). Choose a folder and press **Add**; **Remove** takes it off the list without deleting anything on disk. A folder cannot be inside a Lidarr root folder, nor contain one. Changes are saved with **Save**. See [First start](first-start.md).

**Recycle bin**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Recycle bin | On, what Lydarr removes goes to the recycle bin, where you can restore it. The **Clean up** task deletes for good what has been there for more than 7 days. Off, it is deleted for good, audio and lyric files alike. Turning it off empties it, after telling you how many files and folders will be deleted. It takes effect straight away, without Save. | On | |
| Folder | Where set-aside files go, inside your own collection. You see them in **My Own Collection › Recycle bin**. Without your own folders, Lydarr uses a hidden `.lydarr-recycle` folder in each Lidarr root folder instead. Changing the name does not move what is already there. | `.lydarr-recycle` | |
| Recycle bin notice | How long a file waits in the recycle bin before Lydarr reminds you of it. The scheduled cleanup normally empties it first; the reminder is there for when that cleanup is not running. | 30 days | 1–3650 days |

*Folder* and *Recycle bin notice* can only be changed while the recycle bin is on. See [How it works](how-it-works.md) for what goes to the recycle bin.

**Scanning**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Audio extensions | Files with these extensions are scanned. | `flac, mp3, m4a, ogg, opus, wav, wma, aac, aiff, aif, aifc, wave, ape, wv, dsf, dff` | |
| Excluded folders | Folders with these names are skipped. Both recycle folders (Lydarr's and Lidarr's) are always skipped. | `lost+found, @eaDir, .stfolder` | |
| Kept next to music | File names that **Library hygiene** leaves alone when there is music in the folder, such as the `folder.jpg` your Plex reads. Names are added with **Keep** in **Problem files › Library hygiene**, and removed here. | none | |
| Parallel readers | How many files are read at once. Reading identifies each file by its whole audio stream, so over a network share more readers help, up to the point where they saturate the link. | 4 | 1–8 |
| Largest cover shown | Covers embedded in your files, or from Lidarr, larger than this are not shown in Lydarr, and the log says so. Your files are never touched. | 10240 KB | 1–65536 KB |
| Remove empty folders on scan | Removes the empty folders a scan finds, in Lidarr's root folders and your own, without asking. Off, they are listed in **Empty folders**. | Off | |

**Audio reading**

| Setting | What it does | Default | Range |
|---|---|---|---|
| ffmpeg | Reads each file's audio to identify it, measure its real length and extract its cover. Shown only: set by the container. | `/usr/bin/ffmpeg` in the image | |
| ffprobe | Reads each file's tags, format and bitrate. Shown only: set by the container. | `/usr/bin/ffprobe` in the image | |
| Hash timeout | How long Lydarr waits for one file's audio to be read. The read covers the entire file, so large files over a network take a while. | 600 seconds | 30–3600 seconds |

**Guards**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Missing files alarm | Above this share of missing files, a full scan marks nothing as missing: it looks like a disk that is down. Raise it if you removed that much on purpose. | 10 % | 0–100 % |

## Matching

What gets searched and when, the thresholds, and what can never be turned off. The check that a lyric's artist and title match yours cannot be turned off; only its thresholds can be adjusted. See [How it works](how-it-works.md).

**Lyrics search**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Search lyrics for My Own Collection | On, the scheduled search also looks up lyrics for your own folders. Off, they only get lyrics by hand, from **My Own Collection**. Files in Lidarr's folders that Lidarr does not know never get lyrics: move them into your collection first. | Off | |
| Retry what was not found | How long to wait before asking LRCLIB again for a song it did not have, or that looked instrumental. | 7 days | 1–365 days |
| Upgrade plain to synced | Asks LRCLIB again, from time to time, whether a plain lyric now has a synced version. | On | |
| Upgrade cadence | How long to wait between those checks. | 30 days | 1–365 days |

**Artist aliases**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Other names of artists | When LRCLIB has nothing under the artist in the file tag, Lydarr tries these names too. Enter the artist as the file tag says it and the name LRCLIB uses, and press **Add and search**. The title is still checked the same way, and what is found is kept under the tag's artist. Aliases take effect straight away, without Save. | none | |
| Most aliases per artist | Each alias repeats the search for every song of that artist without lyrics, so a long list makes every pass longer. | 10 | 1–100 |

**Thresholds**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Title similarity | How alike a title from LRCLIB must be to yours to accept its lyrics, from 0 to 1. Only for long titles: short ones must match exactly. | 0.90 | 0–1 |
| Minimum length for similarity | Titles shorter than this, counted without accents or punctuation, must match exactly; longer ones use *Title similarity*. This keeps *Dreamer* from matching *Daydreamer*. | 10 characters | 1–100 |
| Minimum artist length | Artists match when one name contains the other as whole words (*Soraya* and *Soraya Arnelas*). If the shorter name has fewer characters than this, they must match exactly. | 4 characters | 1–50 |
| Synced lyric tolerance | How much a synced lyric's length may differ from your file's and still be used. Beyond it, a search falls back to the plain lyric. | 2 seconds | 0–30 seconds |
| Synced lyric ends early | A synced lyric whose last sung line comes before this share of your file goes to **Lyrics Review**, to decide by listening. Zero turns it off. | 30 % | 0–90 % |

**LRCLIB**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Servers | Where Lydarr asks for lyrics, in order: up to two servers of your own, then `lrclib.net`, which is always last. Each server is only asked for what the ones before it did not find. See [How it works](how-it-works.md). | `lrclib.net` only | up to 2 of your own |
| Delay between requests | Pause between two requests to the same server. LRCLIB's documentation asks for 200 to 500 ms; below 200 is not allowed, because it can get Lydarr blocked. | 300 ms | 200–10000 ms |
| Timeout | How long to wait for an answer before giving up on that request. Generous on purpose: when LRCLIB does not have a lyric, it may look elsewhere before answering. | 45 seconds | 1–300 seconds |
| Connect timeout | How long to wait for a server to accept the connection. Short, so the next server is asked. | 10 seconds | 1–120 seconds |
| Retry-After ceiling | If a server asks Lydarr to wait longer than this before asking again, the search stops and is left for the next run instead of waiting. | 300 seconds | 1–3600 seconds |

## Writing

The only process that writes into your library. See [How it works](how-it-works.md#what-lydarr-writes-to-your-library) for exactly what it writes.

**Files**

| Setting | What it does | Default |
|---|---|---|
| Embedded lyrics | The lyric some audio files carry inside them. **Keep** leaves it alone; **Remove** takes it out; **Replace with Lydarr's** puts Lydarr's lyric there instead. Both only act where Lydarr has the lyric, except on junk (a web address, a few stray characters), which they always clean. Saving either one asks, with the count, whether it also applies to the files you already have. APE files, and files hard-linked to another copy, are never changed. | Keep |

**Overwriting**

| Setting | What it does | Default |
|---|---|---|
| Edited with another tool | What happens when you edit a `.lrc` or `.txt` with another program. **Protect it**: your file wins, and Lydarr keeps it as a hand-made lyric. **Rewrite from the database**: Lydarr's copy wins, and yours goes to the recycle bin, or is deleted if the recycle bin is off. | Protect it |

**Lyric file checks**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Duration tolerance | A `.lrc` whose last line comes more than this after the song ends is flagged: it is probably for another version of the song. | 5 seconds | 0–120 seconds |
| Maximum line density | A `.lrc` with more lines per minute than this is flagged as broken. | 60 lines per minute | 1–1000 |

## Connect

Apps Lydarr tells when lyrics change. After each writing pass, Lydarr asks them to reread the albums whose lyrics changed, so the lyrics show up without waiting for the app's next scan. Today that is Plex Media Server. See [Integrations](integrations.md#plex) for a walkthrough.

**Plex Media Server**

| Setting | What it does | Default | Range |
|---|---|---|---|
| Enabled | Off, Plex is not notified; what is pending is kept and sent when you turn it back on. A successful **Test connection** turns it on; press **Save** to keep it. | Off | |
| Address | The address Lydarr uses to reach Plex. Inside Docker, the container name and its port, like `http://plex:32400`. | empty | |
| Token | Your X-Plex-Token. In Plex Web, open a track's **⋯** menu › **Get Info** › **View XML**: the address of the page that opens ends in `X-Plex-Token=…`. Or copy `PlexOnlineToken` from the server's `Preferences.xml`. | empty | |

**Test connection** asks Plex for its libraries with the address and token above, without saving. Once it connects, more settings appear:

| Setting | What it does | Default | Range |
|---|---|---|---|
| Music library | Which Plex music library to notify. With only one, it is chosen for you. | | |
| Where Plex sees your folders | Plex mounts the same disks somewhere else. For each of Lydarr's folders, the matching folder in Plex. Lydarr pairs them by their last folder name; check each one. | suggested | |
| Timeout | How long to wait for Plex. | 15 seconds | 1–120 seconds |
| Pause between requests | Pause between two requests to Plex; there is one request per album. | 500 ms | 0–10000 ms |
| When | After each writing pass, through the **Notify Plex** task in **Tasks**. | | |

## Set by the container

Some values are not settings: they describe where Lydarr runs, and only whoever runs the container can change them. The interface shows them, greyed out, and the API refuses to change them.

| Shown as | Where | Variable |
|---|---|---|
| Time zone | UI › Dates & times | `TZ` |
| ffmpeg | Library › Audio reading | `FFMPEG_PATH` |
| ffprobe | Library › Audio reading | `FFPROBE_PATH` |

The address Check for updates asks (`UPDATE_CHECK_URL`) is also set by the container and is not shown in Settings. See [Installation](installation.md#parameters) for every container variable.
