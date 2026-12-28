# Troubleshooting

The first half of this page covers the questions that come up most. The second half,
[Messages and bands](#messages-and-bands), lists everything Lydarr can tell you in
*System › Messages* or in a band at the top of the page: what it means and what to do.

When you ask for help, the technical log is in *System › Logs*, and in `/config/logs`
(`lydarr.txt`, then `lydarr.1.txt` and so on). It is also printed to the container
output, so `docker logs lydarr` shows it. Secrets are masked before anything is written.

## Lydarr does not start

If Lydarr cannot open its database, it does not start anything and answers every request
with a page that says it cannot start. The container shows as *unhealthy*, and is not
restarted in a loop. From one of *Your networks* the page also says why; from anywhere
else, the technical log has it.

| The reason says | What to do |
|---|---|
| The database cannot be opened, or failed its integrity check | Restore the most recent good backup, by hand: see [Updating](updating.md#restore-by-hand) |
| The database comes from a newer version of Lydarr | You went back to an older image. Run the newer version again, or see [Going back to an older version](updating.md#going-back-to-an-older-version) |
| The backup before migrating could not be made | The backups folder is full or not writable. Nothing was changed: free space or fix the folder, and start Lydarr again |
| The migration failed | Lydarr put the database back as it was. Run the previous version, and report the log |

## Locked out of the interface

`config.xml`, in your config folder, is the way back in. See
[Locked out?](security.md#locked-out).

## The first scan takes a long time

It reads every audio file whole, once, to fingerprint its audio stream: that is what lets
Lydarr recognise a file after Lidarr renames or moves it. *System › Tasks* shows it as
*Reading & hashing files*. Later scans only read the files that changed, and take
seconds. Lydarr can be used meanwhile. To leave more of the machine free, lower
*Parallel readers* in *Settings › Library › Scanning*.

## Thousands of files under Needs review during the first pass

Until the first reconciliation runs, right after the first scan, no file has been
matched against Lidarr's catalogue yet, so they all look uncatalogued. Wait for the first
pass to finish: what stays under *Needs review* in *My Own Collection* is what Lidarr
really does not know.

## The log says a task "is busy; retrying in 60 s"

Another pass holds what that task needs —the first pass holds the sync, the scan and the
reconciliation from start to end. The task waits for its turn instead of giving up, and
runs as soon as it is free. If it never gets one before its next scheduled run, *System ›
Messages* says so (*A task never got its turn*).

## Lydarr cannot reach Lidarr at `http://localhost:8686`

Inside its container, `localhost` is Lydarr itself. Use `http://lidarr:8686` if both
containers share a Docker network, or the address of the machine Lidarr runs on. Change
it in *Settings › Lidarr*.

## ffmpeg or ffprobe not found

*System › About* says so in red. Without them no file can be read, so every scan fails.
They come inside the official image; if you see this, check that you are running
`ghcr.io/lydarr-app/lydarr` and that you have not overridden `FFMPEG_PATH` or
`FFPROBE_PATH`. *Settings › Library › Audio reading* shows the paths in use.

## Behind Docker on Windows, *Your networks* does not tell your devices apart

With WSL or Docker Desktop, Docker hides the real addresses, and every browser reaches
Lydarr from the same Docker gateway, such as `172.24.0.1` —*Connected from* in *System ›
About* shows the address Lydarr sees. A network of yours like `192.168.1.0/24` then never
matches, and adding the Docker network would let in, without a password, anyone who
reaches the port. Set a username and a password instead: Lydarr asks once and remembers
the session. Through a reverse proxy, such as nginx, a password is always asked.

## Pages like Coverage take a minute

Or they say Lydarr took too long to answer. Check where `/config` lives. On a Windows
drive seen from WSL (`/mnt/c`, `/mnt/e`…) every small read of the database crosses from
Linux to Windows, and a page that reads the whole library makes thousands of them:
measured, *Coverage* took 70 seconds there and 1.2 seconds with `/config` on the WSL
disk, with the same library.

Stop Lydarr, copy its `/config` folder to a folder inside WSL, such as
`/home/<you>/lydarr/config`, point the volume there and start it again: nothing is lost.
Backups can stay on the Windows drive, mounted on `/config/backups`; they hold your
Lidarr API key, and Lydarr cannot make them private there, so keep that Windows folder
for your user only.

## The new version band does not go away

After an update, *Lydarr was updated to …* means this tab still runs the previous
interface. Save anything pending and press **Reload**. If the band comes back, something
between Lydarr and your browser keeps serving the old page:

* reload without the cache (`Ctrl+F5`, or `Cmd+Shift+R` on a Mac), or clear the browser's
  cache for Lydarr;
* behind a reverse proxy, check that it does not cache Lydarr's page. Lydarr sends it with
  `Cache-Control: no-store`, and the proxy has to respect it.

## An artist gets almost no lyrics, and LRCLIB knows them by another name

Some artists are on LRCLIB under an international or transliterated name: `ВИА Гра` is
there as `Nu Virgos`. Add the other name as an alias, in *Settings › Matching › Artist
aliases*, or with *Also known as…* in the sheet of one of their songs without lyrics.

When many of their songs were not found, the artist's page says so and offers **Look for
other names**: it asks LRCLIB for those songs without the artist and shows the names that
repeat, for you to say whether it is the same artist.

Once you add an alias, Lydarr searches again every song of that artist that has no
lyric, and keeps trying both names from then on. It only tries the alias when the name on
the tag finds nothing, and the song title is checked just as strictly.

## A song is not found, but the same song in your own collection is

For songs Lidarr manages, Lydarr searches with Lidarr's title; for your own collection,
with the title on the file's tag. When the two are written differently they can find
different things: Lidarr calls one song `L.M.L` and LRCLIB has it as `ЛМЛ`, in Cyrillic,
which is how the file's tag writes it. Lydarr does not transliterate, and short titles
must match exactly, so `Cars` is never taken for `Cars 2`: a wrong lyric is worse than
none.

## `10.20.30.0` or `10.20.30.0/24`?

They are the same: in *Your networks*, trailing zeros set the mask, as in Plex.
`10.20.0.0` is `10.20.0.0/16`.

## Messages and bands

Everything below can appear in *System › Messages*, and a few of them as a band at the
top of every page. Each heading is the title you see.

## How Messages work

*System › Messages* lists conditions that need your attention. The menu entry shows a
badge in the colour of the worst unread one: red for an error, amber for a warning.

* **A message clears itself** when the condition is gone —usually on the next run of the
  task that found it—. You do not have to delete it.
* **Mark as read** does not resolve it. If the next check finds it again, it comes back
  unread, and the number next to its title (for example *(3)*) counts how many times it
  was found.
* A message you marked as read stays, as read, for three days, then the daily *Clean up*
  task removes it. Unread messages are never removed, however old. The three days are
  `read_messages_retention_days` (1 to 3650), set through the API
  (`PUT /api/v1/settings`).
* Most messages have a button that takes you to where the problem is fixed.

## Bands at the top of the page

A few conditions are too important to wait in *Messages*. They show as a band across the
top of every page:

| Band | Meaning | What to do |
|---|---|---|
| *Lydarr is waiting for Lidarr.* | The Lidarr connection is not set up. Nothing runs until it is | **Set up**, or *Settings › Lidarr*. See [First start](first-start.md) |
| *Lydarr cannot find your music yet.* | None of Lidarr's root folders was found in Lydarr's container. Lydarr syncs, but does not scan or write lyrics | Mount your music as Lidarr does, or say where it is in *Settings › Lidarr*. See [First start](first-start.md#2-where-your-music-is) |
| *First sync and scan running.* | The first pass, started from the setup | Nothing. *Follow it in Tasks →* shows the progress |
| *Lidarr is not responding — N failed attempts* | Lidarr did not answer the heartbeat, which runs every minute | See [Lidarr is not responding](#lidarr-is-not-responding) |
| *… cannot be reached — circuit open after N consecutive failures* | Another service, such as an LRCLIB server, failed several times in a row | Nothing, usually. Requests to it are paused and the work is queued; Lydarr probes it again on its own and carries on when it answers |
| *… % missing — … files, over the …% threshold* | A full scan found too many files gone at once, and stopped | See [Too many files went missing at once](#too-many-files-went-missing-at-once) |
| *Lydarr was updated to …* | Lydarr was updated and this tab still runs the previous interface. It reloads on its own once; the band stays if you have unsaved changes, or if the page came back old | See [The new version band does not go away](#the-new-version-band-does-not-go-away) |
| *This page has an old API key* | Lydarr was reinstalled, or its API key changed, while this tab was open | **Reload** |
| *The log level is still on debug* (or *trace*) | The log level was raised and has not gone back yet | See [The log level is still raised](#the-log-level-is-still-raised) |

*The library appears to have moved* opens as a window instead of a band: see
[The library seems to have moved](#the-library-seems-to-have-moved).

## Lidarr

### Lidarr is not responding

Lidarr did not answer. Everything already known stays available —the library, the
coverage and the lyrics on disk are read from Lydarr's own database—, but the catalogue
is not synced, new artwork is not fetched, and **nothing is written** until Lidarr comes
back. Lydarr keeps retrying on its own.

Check that Lidarr is running and that the URL in *Settings › Lidarr* is right (not
`localhost`: see [above](#lydarr-cannot-reach-lidarr-at-httplocalhost8686)). **Retry
now**, on the band, checks again without waiting.

### Lidarr rejected the API key

Lidarr answered, but refused the key. Copy it again from Lidarr's *Settings › General ›
Security* into *Settings › Lidarr › API key*, and **Test**. If you regenerated the key in
Lidarr, this is why.

### Lidarr is not configured yet

There is no Lidarr connection. Set it up from the setup or in *Settings › Lidarr*.

### The last sync did not finish

The sync with Lidarr stopped partway; the message names the artist where it stopped. It
starts as a warning and turns into an error after *Unfinished sync turns red after*
(*Settings › Lidarr*, 24 hours by default), so a sync that keeps failing stands out.
Check that Lidarr is healthy, then run *Sync with Lidarr* again from *System › Tasks*.

### Lidarr is reporting much less than Lydarr has

Lidarr stopped reporting a large share of the artists Lydarr knows. That can be a real
deletion, or a Lidarr that is still importing or has lost a root folder. Lydarr keeps
those artists for 24 hours in case they come back, and retires the ones still missing
after that. If you removed them in Lidarr on purpose, there is nothing to do. If not,
check Lidarr's root folders and library.

### Your Lidarr is set up in a way that will cost you later

One or more of the checks in *How your Lidarr is set up* (*Settings › Lidarr*) is not as
Lydarr recommends —for example, Lidarr has no recycle bin. Nothing is broken. Open the
card, read what happens if you leave each one, and **Apply to Lidarr** the ones you
want. See [First start](first-start.md#how-your-lidarr-is-set-up).

### Lydarr cannot find one of your root folders

Lidarr has a root folder that Lydarr cannot find in its own container, so nothing under
it is scanned or written. It is an error when artists or tracks live there. Mount it at
the same path as in Lidarr, or say where it is in its row in *Settings › Lidarr*.

### Lidarr reported no root folders, and Lydarr knows of some

Lidarr answered with an empty list of root folders. An empty list is also what a failure
on Lidarr's side can look like, so Lydarr keeps the ones it knew and does not touch
anything. Check Lidarr's root folders.

### Lidarr has no root folders configured

Lidarr has no root folders yet, so there is no music to look at. Add one in Lidarr.

### Lydarr is ignoring some of your root folders

A root folder mapping that Lydarr will not use —for example, one that points at Lydarr's
own `/config`. Nothing under it is scanned or written. Fix its row in *Settings ›
Lidarr*.

### Lydarr removed a root folder mapping it could not use

A saved mapping from a Lidarr root folder to a folder in Lydarr's container was no longer
valid, and Lydarr removed it. The message says which one and why. If you still need it,
add it again, with a valid folder, in *Settings › Lidarr*. The message stays until you
mark it as read.

### One of your own folders overlaps a Lidarr root folder

One of your own folders sits inside a Lidarr root folder, or contains one —usually
because a new root folder was added in Lidarr. Until it is fixed, your collection is not
scanned there and *Settings* will not save. Move or remove that own folder in *Settings ›
Library › Your own folders*, so it sits beside Lidarr's folders, not around or inside
them. The message clears on its own.

## Library and disk

### The library root is unavailable

A scan could not read your library: a root folder is missing or empty, or no root folder
could be resolved. This almost always means a disk or a network share is not mounted.
The scan marked nothing as missing, and Lydarr does not write lyric files into a root
folder that is not there. Mount it again and run *Scan folders* from *System › Tasks*.

### Some of your root folders could not be read

A full scan read some root folders but not others. Nothing from the ones it skipped was
marked as missing. Check that they are mounted, then scan again.

### The last disk scan did not finish

Some folders could not be read during the scan, and no file was marked as missing. Check
the folders' permissions and the share, then scan again from *System › Tasks*.

### Too many files went missing at once

A full scan found more than *Missing files alarm* (*Settings › Library › Guards*, 10 % by
default) of a root folder's files gone, and stopped before marking anything. **Nothing
was changed**: no file was marked as missing and no lyric was touched. It almost always
means a share went down partway through the scan.

| If | Press |
|---|---|
| The share is back, and the files are still there | **Re-scan disk** |
| They really are gone —you emptied a disk, removed a folder— | **Accept as real**. It applies to this scan only; the threshold stays |

If you remove that much music on purpose often, raise *Missing files alarm*.

### Some files are missing, and their lyric files are waiting

Files are no longer where Lydarr last saw them. Lydarr keeps their lyric files until two
complete scans confirm it, in case a drive was only disconnected. If you moved or deleted
them, there is nothing to do: a moved file keeps its lyric where it is now, and a scan
from *System › Tasks* confirms it sooner. The message names the files.

### The library seems to have moved

A window, *The library appears to have moved* (or *Files appear to have moved*): a large
share of the files a pass looked at now sit at new paths with exactly the same audio.
That is a move to another disk or a large reorganisation, and Lydarr does not apply it
on its own. **Nothing has been changed.**

**Review the list** shows the old and new paths. **Approve the move** points the files at
their new paths and keeps their lyrics, without moving or rewriting any audio; their
lyric files follow on the next write. **Not now** closes the window and leaves the
question open.

### Reconciliation refused to run

Reconciliation matches the disk against Lidarr's catalogue, and the last sync or the last
scan is missing or did not finish well enough to trust. **Nothing was changed.** The
message says which one: run *Sync with Lidarr* or *Scan folders* from *System › Tasks*,
then *Reconciliation*.

### Reconciliation ran on old data

Reconciliation ran, but the last sync or the last scan was more than 24 hours old, so its
result may be out of date. Check in *System › Tasks* that *Sync with Lidarr* and *Scan
folders* are on and finishing.

### Duplicate recordings

Some recordings exist more than once on disk with the same audio. Nothing is broken;
*See them* opens *Problem files*, which lists them.

### Lidarr manages files in a format Lydarr is not cataloguing

Lidarr has files with an extension that is not in *Audio extensions* (*Settings › Library
› Scanning*). Those files get no lyrics and are not counted in *Coverage*. Add the
extension; the message clears on the next pass.

### None of the saved audio extensions can be read; scanning the default ones

None of the extensions in *Audio extensions* is one Lydarr can read, so it scans the
default list instead. Fix the list in *Settings › Library › Scanning*.

### Some saved audio extensions cannot be read and are ignored

Some extensions in *Audio extensions* are not ones Lydarr can read. Files with them are
not scanned, and the next full scan marks the ones it knew as missing. Remove those
extensions, or replace them with the right ones.

### Lydarr could not ask ffmpeg which formats are lossless

At start, Lydarr could not read the list of formats from `ffmpeg`, and uses a smaller
built-in list for the lossless share in *Coverage › Audio quality*. Scanning still works.
Check `ffmpeg` in *System › About* and *Settings › Library › Audio reading*, then restart
Lydarr.

### There is a Lydarr recycle bin this installation is not using

A folder with Lydarr's recycle bin marker that is not this installation's bin: another
installation left it there, or it is this one under an earlier name. Lydarr skips it and
does not empty it. The message says where it is; if you do not need what is inside,
delete the folder yourself.

### Some files have been sitting in the recycle bin for a while

Something has been in the recycle bin for longer than *Recycle bin notice* (*Settings ›
Library › Recycle bin*, 30 days by default). The daily *Clean up* task normally empties
the bin first, so this usually means *Clean up* is off. *Recycle bin* opens the bin in
*My Own Collection*.

### Some folders in your library are empty

Folders with nothing left in them. It only shows when nothing else will remove them: with
*Delete empty folders* on in Lidarr, Lidarr does it. *Empty folders* lists them and
removes them; or turn on *Remove empty folders on scan* in *Settings › Library ›
Scanning*.

## Lyrics

### Some lyrics could not be written

Lydarr could not write some lyric files. The message gives the reason and the first file.
*Problem files* lists them. Usually a permission problem: check that the container's
`PUID`/`PGID` can write to that folder.

### The library is read-only

Lydarr could not write lyric files because the library is read-only. Mount your music
read-write in Lydarr's container, and check `PUID`/`PGID`.

### Lyrics found but not on disk

Some lyrics Lydarr found are in its database but not written to disk, without any write
failing. They are written by a scheduled pass every night. If the message stays, check
*System › Tasks* and the technical log.

### Lyric files moved to the format players read

Lydarr moved some lyric files to the current format: plain lyrics from `.lrc` to `.txt`,
and instrumentals off the old `[Instrumental]` lyric file. Nothing to do; *History*
lists each file.

### Files waiting for a lyrics lookup

Some files have been on disk for more than two runs of *Find lyrics* without anyone
looking up their lyrics. *Find lyrics* is the only task that does it on its own, so it is
probably off. Turn it on in *System › Tasks*, or look them up by hand.

### LRCLIB cannot be reached

The lyrics lookup stopped because no LRCLIB server answered. The message says which
ones, and whether the problem looks like your own internet connection. Nothing is lost:
what was not looked up is looked up on the next pass. If you use servers of your own,
check them in *Settings › Matching › LRCLIB*.

### The LRCLIB servers could not be used as saved; asking lrclib.net meanwhile

The saved server list is not valid, so Lydarr asks only `lrclib.net` until it is fixed.
Check *Servers* in *Settings › Matching › LRCLIB* and save it again.

## Tasks

### A task did not finish

A task stopped with an error. The message names it and says why; the technical log has
the details. The message clears when the task next finishes well. Fix the cause and run
it again from *System › Tasks*.

### A task was cut short

A task's run was lost, usually because Lydarr was restarted or the process died halfway.
Nothing is broken: it runs again on its next turn, and you can start it by hand.

### A task never got its turn

A task waited for its turn until its next scheduled run, because another task held what
it needed all that time. If it happens again, move one of the two to another time in
*System › Tasks*.

### A task is taking much longer than usual

A task has been running more than twice as long as its last run; it turns red at four
times. Nothing has failed. If it never finishes, check the disk or the share it reads,
and the technical log.

### The log level is still raised

The log level (*System › Logs*) is on *debug* or *trace*, which are meant for chasing one
problem. Nothing is lost yet, but on *trace* the log fills up fast, and once it reaches
its ceiling each rotation drops the oldest file. Lydarr puts it back on its own when the
time runs out. **Keep it 30 more minutes** if you are still looking into something, or
**Back to … now**.

If the band says *nothing is going to put it back*, the task that restores the level is
not scheduled: put it back yourself.

## Backups and updates

### The database is damaged, so it was not backed up

The nightly backup found the database damaged, so it made no backup and kept the
existing ones. Restore the most recent good backup by hand: see
[Updating](updating.md#restore-by-hand). The message clears with the next backup that
passes the check.

### The database was restored from a backup

The restore you asked for in *System › Backup* was applied. The message names the backup
and the copy of the database it replaced.

### The backup could not be restored

Nothing changed: Lydarr kept the database it had. The message says why. See
[Updating](updating.md).

### A newer version is available

A new Lydarr has been released. *System › About* has its release notes. See
[Updating](updating.md).

### This database was already used by a newer version of Lydarr

You are running an older version than one that already used this database. It may not
read the database correctly. Go back to the version the message names, or see [Going
back to an older version](updating.md#going-back-to-an-older-version).

## Access and settings

### Host names is empty, so a website opened on your network could control Lydarr

With *Host names* empty, a malicious website opened from your network can reach Lydarr
through your browser (DNS rebinding). Put any name in *Host names* in *Settings ›
General › Security* —the one you use to open Lydarr, or `lydarr`—. IP addresses and
`localhost` always work. See [Host names](security.md#host-names).

### Some entries were removed from Host names

Some entries in *Host names* were not host names —IP addresses or networks— and were
removed when the setting moved to `config.xml`. IP addresses always work without being
listed, and networks go in *Your networks*. Save *Host names* to clear the message.

### Part of config.xml could not be used

Lydarr could not use some of `config.xml` when it started. The message says what. If it
was a field that controls access, Lydarr asks everyone for a username and password until
it is fixed. Edit `config.xml` in your config folder, then restart Lydarr. See
[Locked out?](security.md#locked-out).

### Bind address went back to *, so Lydarr listens on every interface

The saved *Bind address* could not be used, so Lydarr listens on every interface. If you
set an address to limit who can reach Lydarr, set a valid one in *Settings › General ›
Host* and restart. Inside a container, `*` is the normal value.

### A setting that controls who can get in could not be read

A security setting could not be read and fell back to its default, which is the
permissive one —for example, *Your networks* empty lets any private address in without a
password. The message names the setting. Set it again in *Settings › General ›
Security*.
