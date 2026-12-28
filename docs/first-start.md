# First start

A fresh Lydarr has nothing configured, and it does nothing until it knows two things:
**how to reach Lidarr** and **where your music is**. The setup asks for those first,
then for a few optional things, and finally starts the first sync and scan.

## The welcome screen

Open `http://your-server:8585`. A fresh install opens on the **welcome screen**: what
Lydarr does, how it fits with Lidarr, what to have at hand and how long the first pass
takes. Have ready:

* Lidarr's address and API key (in Lidarr, *Settings › General › Security*).
* Your music mounted in Lydarr's container at the same path as in Lidarr. See
  [Installation](installation.md#mount-your-music-exactly-as-lidarr-does).
* If you use Plex, its token.

Press **Set up Lydarr**.

## The setup

The setup has seven steps, listed on the left. Each one is saved when you press
**Next**; optional steps have a **Skip** button that leaves things as they are. You can
go back to any step from the list.

| Step | | What it sets |
|---|---|---|
| 1 | **Lidarr** — required | The connection to Lidarr |
| 2 | **Where your music is** — required | Where Lydarr finds each of Lidarr's root folders |
| 3 | **Your own collection** — optional | Folders with music Lidarr does not manage |
| 4 | **Security** — recommended | Who can open Lydarr without a password |
| 5 | **Lyrics** — your choice | The LRCLIB servers, and whether *Find lyrics* runs on its own |
| 6 | **Plex** — optional | Telling Plex when lyrics change |
| 7 | **Ready** | A summary, and the button that starts the first sync and scan |

### Finish later

**Finish later**, at the top right, leaves the setup at any step, the welcome screen
included. What you saved stays. The setup does not open on its own again; instead a band
at the top of every page says what is still missing, with **Settings →** and **Set up**,
which reopens the setup at the first step that needs you.

While something is missing, the tasks that need it wait instead of failing. *System ›
Tasks* shows them as *WAITING FOR LIDARR* or *WAITING FOR YOUR MUSIC*:

| Missing | Band | What still runs |
|---|---|---|
| Lidarr | *Lydarr is waiting for Lidarr.* | Nothing that needs your catalogue |
| Your music | *Lydarr cannot find your music yet.* | The sync with Lidarr. Nothing is scanned or written |

To come back later: the **Set up** button on the band, **Run the setup again** in
*System › About* (top right), or *Welcome screen →* in the same page. Everything the
setup asks is also in *Settings*.

## 1. Lidarr

* **URL** — the address Lydarr uses to reach Lidarr. If both containers share a Docker
  network, use the container name and Lidarr's internal port: `http://lidarr:8686`.
  Otherwise, the address of the machine Lidarr runs on, such as
  `http://<server-ip>:8686`. Not `localhost`: inside Lydarr's container that is
  Lydarr itself.
* **API key** — from Lidarr's *Settings › General › Security*.

**Test** checks that Lidarr answers with those values, without saving them, and shows
Lidarr's version and how many artists it has. **Next** tests again if needed, saves and
goes on. A connection that fails does not let you go on: fix the address or the key and
press **Test** again.

### How your Lidarr is set up

Once Lydarr can reach Lidarr, it reads a few of Lidarr's settings and says what it
recommends, with what happens if you leave each one as it is:

| Check | Why it matters |
|---|---|
| *Recycle bin* | What Lidarr deletes goes to its recycle bin instead of being lost, lyric files included |
| *Delete empty folders* | Lidarr removes album folders it leaves empty |
| *Keep your .lrc files when Lidarr downloads* | Lidarr does not overwrite your lyric files when it imports a download |
| *Keep the lyrics inside files when Lidarr retags* | Lidarr does not wipe lyrics stored inside the audio when it rewrites tags |
| *Keep tags in sync with MusicBrainz* | Lidarr writes artist and title tags into your files |

Turn on the ones you want and press **Apply to Lidarr**. Lydarr only changes these
settings in Lidarr, and only when you ask. All of them can be undone except *Keep tags
in sync with MusicBrainz*: it rewrites the tags of every file Lidarr has. It starts off,
and turning it on asks you to confirm.

The same card is in *Settings › Lidarr*, and *System › Messages* reminds you if anything
is left that will cost you later.

## 2. Where your music is

Lidarr says which root folders it manages, and Lydarr looks for each one in its own
container. Each row shows Lidarr's path and where Lydarr found it:

| The row says | Meaning |
|---|---|
| a path, in green | Found, and the folder is there |
| a path, in amber | Found, but the folder is not there right now; the volume is probably down. Nothing under it is marked as missing until it comes back |
| *not found from here*, in red | Lydarr cannot find this folder, so nothing under it can be read |

For a folder that is not found, either mount it in Lydarr's container at the same path
as in Lidarr —the recommended way—, or pick where it really is in the folder field
under its row. A folder that was found can be pointed somewhere else with **Change**:
what you choose wins over what Lydarr found. This is how Lydarr translates Lidarr's paths
when the two containers cannot use the same ones.

**Test folders** opens each folder and reads one file from it: a few seconds, not a
scan. Every folder has to be readable to go on.

The same list is in *Settings › Lidarr*, under *Lidarr root folders*. When Lidarr gains
a new root folder later, Lydarr finds it on its next sync.

## 3. Your own collection

Music Lidarr does not manage —bootlegs, rips, compilations— can get lyrics too. Mount
each folder in the container at its own path (`/music_own`, `/music_own2`,
`/music_vinyl`, any name you like), pick it here and press **Add**. **Remove** stops
Lydarr from scanning a folder; nothing on disk is deleted.

An own folder cannot sit inside one of Lidarr's root folders, nor contain one. It cannot
be Lydarr's own `/config` either.

**Search lyrics for My Own Collection** decides whether *Find lyrics* looks for these
files on its own. It is off by default: you can always ask for lyrics by hand from *My
Own Collection*, and turn it on later in *Settings › Matching*.

What Lydarr sets aside —a lyric file it replaces, audio Lidarr does not know— goes to a
recycle bin. With your own collection, the bin lives inside it; the step shows where.
See [How Lydarr works](how-it-works.md).

The same folders are in *Settings › Library › Your own folders*.

## 4. Security

The rows of *Settings › General › Security*: *Your networks*, *Host names*, and a
username and password.

From a private address the interface opens without a password. With *Your networks*
empty, **any** private address counts as yours, including other containers on the same
Docker host. Write your own network, for example `192.168.1.0`, and put a name in *Host
names*. If you opened Lydarr by a name that is not on the list, the step offers to add
it.

**Skip** leaves things as they are. Read
[Opening Lydarr from outside your network](security.md#opening-lydarr-from-outside-your-network)
before opening Lydarr beyond your network.

## 5. Lyrics

### LRCLIB servers

Lyrics come from [LRCLIB](https://lrclib.net). You can put up to two servers of your own
in front —such as a copy of LRCLIB on your network— and the public `lrclib.net` always
goes last, because it is the one that is always up to date. Lydarr asks the first
server; what it does not have, or has only as plain text, goes to the next one. **Test**
checks each server. A server that does not answer warns you once; pressing **Next**
again goes on anyway.

You can change the servers later in *Settings › Matching › LRCLIB*.

### Find lyrics

*Find lyrics* is the task that looks up the lyrics that are missing and writes what it
finds next to the audio: a synced lyric as `.lrc`, a plain one as `.txt`. The setup asks
about it, and only about it, because its first pass brings in thousands of lyrics and
takes time: LRCLIB answers one question at a time.

| Choice | What happens |
|---|---|
| **Turn it on** | It runs on its schedule —weekly, by default—, not right now |
| **Not now** | It stays off. Turn it on later in *System › Tasks* |

You have to choose one to go on. Until somebody chooses, here or in *Tasks*, *Find
lyrics* does not run on its own.

## 6. Plex

If Plex shows your music, Lydarr can ask it to reread an album as soon as its lyrics
change, instead of waiting for Plex's own scan. **Skip** leaves this off; Plex still
finds the lyric files on its own scan. See [Plex](integrations.md#plex).

## 7. Ready

A summary of what is set up, read from what is saved, with what was skipped. Anything
skipped can be done later in *Settings*.

**Start the first sync and scan now** is only available once Lidarr is connected and
your music is found. It closes the setup and starts the first pass in the background.

## The first pass

The first pass has three parts, and a band at the top shows that it is running, with a
link to *Tasks*:

1. **Reading Lidarr's catalogue**: your artists, albums and tracks. Artists appear in
   *Library* as they arrive.
2. **Scanning your files**: Lydarr fingerprints every audio file by its audio stream,
   so it recognises the file after Lidarr renames or moves it. This is the long part;
   *Tasks* shows it as *Reading & hashing files*.
3. **Matching the two**, and importing the lyric files already on disk.

You can use Lydarr meanwhile. Until the matching runs, files can show up under *Needs
review* in *My Own Collection*: wait for the first pass to finish. See
[Troubleshooting](troubleshooting.md#thousands-of-files-under-needs-review-during-the-first-pass).

After the first pass, the scheduled tasks take over: the sync with Lidarr every hour, the
disk scan and the maintenance tasks every night, and *Find lyrics* weekly if you turned
it on. *System › Tasks* shows each one and when it runs next. Later scans only read the
files that changed.

## Optional, later

* **Lidarr webhook** — *API & webhooks › Lidarr webhook* shows how to create a Webhook
  connection in Lidarr so it tells Lydarr about imports and renames as they happen.
  Without it, Lydarr finds the same changes on its next scheduled pass. See
  [Lidarr webhook](integrations.md#lidarr-webhook).
* **Players** — Lydarr answers the LRCLIB API, so a player that can ask LRCLIB can ask
  Lydarr instead. See [LRCLIB-compatible API](integrations.md#lrclib-compatible-api).
