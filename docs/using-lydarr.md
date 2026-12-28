# Using Lydarr

A tour of every screen, in the order of the menu. For what each setting does, see [Settings](settings.md). For how Lydarr finds and protects lyrics, see [How it works](how-it-works.md).

The menu has four groups:

| Group | Screens |
|---|---|
| **Library** | Artists, Coverage, My Own Collection, Problem files, Empty folders |
| **Lyrics** | Lyrics Review |
| **Integration** | API & webhooks |
| **System** | Tasks, Backup, Messages, History, Logs, Settings, About |

A number next to an entry counts work waiting for you. On **Messages** the number takes the colour of the most serious unread message; the others stay grey. Two entries under Lyrics, *Lyric editor* and *Contribute to LRCLIB*, are marked **SOON**: they are planned and not available yet.

The dot at the bottom of the menu shows the overall state: `all systems normal`, `not configured` while Lidarr is not set up, or which service is down and when Lydarr tries it again.

## Library

### Artists

The home screen: one card per artist Lidarr knows.

Each card shows:

| On the card | What it means |
|---|---|
| Files and albums | how many audio files and albums Lydarr has for the artist |
| The percentage, `lyrics` | how many of the files that can have a lyric have one. Instrumentals are left out of the count |
| `— instrumental` | every file of the artist is an instrumental, so none can have a lyric |
| `— no files` | none of the artist's albums are on disk yet |
| `N not written to disk` | lyrics Lydarr has found but has not written next to the audio yet |
| The coloured bar | how the files split into synced, plain, instrumental and without a lyric |
| `completeness` | how many tracks in the Lidarr catalogue have a file on disk |

Lyrics and completeness are kept apart on purpose: an artist whose albums you do not have is not missing lyrics, it is missing downloads.

The toolbar has:

- **The search box**, *Search artists, albums, tracks…*. It searches the whole library, including files Lidarr does not catalogue.
- **All**, **Incomplete coverage** and **Needs review**, to narrow the cards. *Needs review* shows the artists with cases waiting in [Lyrics Review](#lyrics-review). These filters only look at the page on screen; the search box looks at everything.
- **3** and **4**, the number of cards per row.
- A row of letters, to jump to the artists that start with one.

Click a card to open the artist.

While the library is empty, the screen says why: Lidarr is not connected yet, the first sync is running (**Follow it in Tasks**), or Lydarr has not synced yet (**Run first sync** and **Check connection**).

#### The artist page

The header shows the artist's genres, folder and MusicBrainz ID, with three figures:

| Figure | What it counts |
|---|---|
| **Albums** | albums in the Lidarr catalogue |
| **Audio files** | catalogued tracks that have a file on disk, out of all catalogued tracks |
| **Lyrics on disk** | lyric files next to their audio, out of the files that can have one. The line underneath explains why some are missing |

The table lists the albums, grouped by type (album, single, EP…) when there is more than one type. Each row shows the year, the type, the number of files, the lyric split with its percentage, and the completeness. Click a row to open the album. **Hide what I do not have** hides the albums with nothing on disk, without touching Lidarr; **Show all albums** brings them back.

Catalogued tracks without a file are not searched for: without the file Lydarr does not know the real duration, and Lidarr's could pull the lyric of another version. A note under the table says how many there are.

If many songs of the artist were not found, a note suggests that LRCLIB may know the artist under another name. **Look for other names** asks LRCLIB about those songs without the artist and shows the names that repeat; **It's the same artist** saves one as an alias and searches again. **Also known as…** lets you type the name yourself and **Save and search**.

#### The action buttons

The artist and album pages share three buttons, which work on just what you are looking at:

| Button | What it does |
|---|---|
| **Refresh** | reads the catalogue from Lidarr, reads the folder from disk and reconciles the two. Use it after changing something in Lidarr or in the folder |
| **Search lyrics** | looks up the lyrics that are still missing and writes what it finds. Files that already have an `.lrc` are skipped, and the result says how many |
| **Search again…** | asks LRCLIB again for every file, including those that already have a lyric. It opens a confirmation with the counts first |

In **Search again…** a lyric from LRCLIB is only replaced by a better one; nothing gets worse. Lyrics you made are kept, unless you tick **Also replace the lyrics you made**, which only appears when there are some. What you settled in Lyrics Review stays settled. What is replaced goes to the recycle bin, or is deleted if the recycle bin is off; the confirmation says which.

While a pass runs, a panel shows its stages and progress, then a summary in figures. You can close it at any time with the button, `Escape` or a click outside: **closing does not cancel the pass**, which keeps running and can be followed in [Tasks](#tasks).

#### The album page

The header shows the year and type, the folder, the MusicBrainz release group and release, and three figures: **Discs**, **Audio files** and **Lyrics on disk**. Albums with several discs are grouped by disc, using the format Lidarr reports (`CD 01`, `Vinyl 01`…).

The table has one row per catalogued track:

| Column | What it shows |
|---|---|
| **#** and **Title** | track number and title |
| **Codec**, **Quality**, **Class** | the audio format, its resolution or bitrate (more on hover), and its quality class |
| **File** | the duration measured from the file |
| **Lidarr** | the duration Lidarr reports. In amber when it differs from the file's: the file is the one that counts |
| **Status** | the lyric state: Synced, Plain, Instrumental, Not Found, Review… |
| **Source** | where the lyric came from |
| **.lrc** | whether the lyric file is on disk. `missing` in red means Lydarr has the lyric as written but the file is gone: **Refresh** the album to write it again |

A row can also explain itself underneath: a file that lives away from the rest of the album, or an `.lrc` that failed validation (kept, not deleted, and listed in [Problem files](#problem-files)).

Click any row, with or without a lyric, to open the track.

#### The track window

The track window answers *what does Lydarr know about this file, and what is exactly in its lyric?*

The left column has:

| Section | What it shows |
|---|---|
| **AUDIO FILE** | where the file is, its name, size, format, bitrate and audio hash |
| **DURATION** | the file's duration next to Lidarr's |
| **TAGS ON FILE** | a pointer to **ALL TAGS** on the right |
| **LIDARR** | the artist name in Lidarr (in amber if it differs from the file tag, as on compilations), whether it is catalogued and monitored, and when Lidarr imported it |
| **LYRIC RECORD** | the lyric file, its source, when and by what it was written, its encoding and its state |

The right side has four tabs:

| Tab | What it shows |
|---|---|
| **PARSED** | the header and every line with its timestamp. Lines past the end of the audio are marked |
| **RAW .LRC** | the lyric as text |
| **VALIDATION** | each check the lyric passes or fails, and what each one means |
| **ALL TAGS** | every tag in the audio file |

Without a lyric file, the window says why — waiting to be written, instrumental, not found on LRCLIB, or not searched yet — with the number of queries, the last attempt, the next retry, and the trace of each search step.

The buttons at the bottom depend on the track:

| Button | When | What it does |
|---|---|---|
| **Search again** | the file can receive a lyric | asks LRCLIB again now. If nothing better turns up, the lyric stays as it was. If the lyric is yours, Lydarr does not search over it and asks first: **Replace mine** goes ahead, and yours goes to the recycle bin (or is deleted, with the recycle bin off) |
| **Also known as…** | the artist tag is set and no lyric was found | saves another name for the artist and searches again everything of that artist without a lyric |
| **Choose another…** | the lyric is not yours | lists what LRCLIB has for this track now, so you can pick a different one (see below) |
| **Compare…** | an `.lrc` you accepted still fails validation | opens the comparison, to decide again |
| **Close** | always | |

There is no editing by hand yet: the lyric editor is planned.

**Choose another…** shows the candidates on the left, and the lyric in use next to the one you click. When there is an audio file, a player lets you listen before choosing. Each candidate is labelled:

| Label | Meaning |
|---|---|
| **FITS** | a synced lyric that matches the length of your file |
| **DOESN'T FIT** | a synced lyric from a version of another length. You can still pick it with **Choose anyway**; its timestamps will drift |
| **REJECTED** | you rejected it before. Choosing it takes that back |
| **CURRENT** | the lyric in use |
| **NOT VALID** | the artist or title does not match. It cannot be chosen: that check cannot be turned off |

**Choose** writes the chosen lyric to disk, and the current file goes to the recycle bin first.

**Compare…** puts the audio tags, the `.lrc` on disk and Lydarr's lyric side by side, line by line. Each way out says what it leaves behind before you pick it: **Keep the file's**, **Use Lydarr's** or **Discard and search again**. It closes with **Close**, `Escape` or a click outside, and closing decides nothing.

### Coverage

Coverage counts and links; it does not change anything. Four tabs, each answering one question:

| Tab | Question | What it shows |
|---|---|---|
| **Your library** | What do I have? | files from Lidarr and from your own collection, what changed since the last snapshot, and the library by release type, genre, decade, import month and disk space |
| **Lyrics** | How much of it has its lyric? | the lyric split for each part of the library, what the searches returned, where the lyrics came from, which artists wait most, the lyric files over time, the recent *Lyric upgrades*, and a sortable table by artist |
| **Audio quality** | How does it sound? | how much is lossless, the formats, what is worth replacing, the recent *Quality upgrades*, and the quality map |
| **Needs you** | What is waiting for a decision of mine? | one count per kind of pending work, each with a link to the screen where it is solved |

An amber dot on **Needs you** means something there waits for you. Rows that only inform — a lyric found but not written yet, files gone since the last scan — do not light it.

The top of the screen says when the figures were last measured. The charts over time are drawn from a daily snapshot, so they start filling from the day Lydarr is installed.

### My Own Collection

Your own music, outside Lidarr, and the files Lidarr does not catalogue. Three panels: a tree on the left, the list of files in the middle, and the selected file on the right.

The tree has three places:

| Place | What is there | What you can do |
|---|---|---|
| **Needs review** | files inside Lidarr's folders that Lidarr does not catalogue | only look, or move them into your collection. Inside Lidarr's folders Lydarr never renames or writes, and these files never get a lyric |
| **My collection** | the folder you set as your own collection, and its subfolders | move between folders, search lyrics, rename, fix tags, delete |
| **Recycle bin** | what Lydarr set aside | restore, or delete for good. It only shows while the recycle bin is on, or while something is still in it |

The strip at the top counts each place (**NEEDS REVIEW**, **IN MY COLLECTION**, **DELETED**) and jumps to it. Next to it are **Rescan** (in a folder of your collection, **Rescan** followed by the folder name), **Details** (where these files come from, by artist folder and by reason), and when the disk scan and the reconciliation last ran.

**+ New folder** in the tree creates a subfolder of your collection, and each subfolder can be deleted from the tree.

Select files to see what you can do with them:

| Place | Buttons |
|---|---|
| Needs review | **Move N into my collection** |
| Your collection | **Move to…** (another folder, or the collection root), **Resolve lyrics**, **Delete N** |
| Recycle bin | **Restore N**, **Delete forever** |

With the recycle bin on, **Delete** moves files to it; with it off, it deletes them for good and asks you to confirm first. **Delete forever** in the recycle bin always asks. **Clear** drops the selection.

The right panel shows the selected file: its audio, its tags, its lyric and, for files in Needs review, why Lidarr does not catalogue it. From there:

- **See all tags** opens every tag in the file. In your collection it also lets you set the artist and the title and **Fix tags**. This writes inside the file; the audio hash does not change, so the lyric stays with it.
- **RENAME** renames from the tags with a template that takes `{artist}` and `{title}`. **Preview** shows the result first, and **Rename** applies it. The `.lrc` is renamed with the audio. Nothing is renamed while any file in the preview is refused.
- **Resolve the N missing** searches lyrics for the files of the folder that have none.
- **Copy path** copies the full path of the file.

Moving a file does not lose its lyric: Lydarr identifies a file by its audio stream, so the lyric follows it. Whether your collection gets lyrics on its own, or only when you ask, is a setting in [Settings › Matching](settings.md#matching).

### Problem files

Files that need a human look, in separate groups. Only the groups with something in them are shown, and nothing here is removed unless you ask.

| Group | What it lists | What you can do |
|---|---|---|
| **COULD NOT BE READ** | audio files that failed to open: damaged, locked, or a timeout over the network | **Try again** reads the folder again, one file or several at once. **Set aside** (or **Delete…** with the recycle bin off) when Lydarr may move the file; files Lidarr owns say **Lidarr owns it** |
| **LENGTH UNREADABLE** | files whose duration could not be read | nothing to do: no synced lyric can be checked against them until a scan reads the length |
| **INVALID LYRIC** | `.lrc` files that failed validation | **Compare…**, then keep the file's, use Lydarr's, or discard and search again. Nothing here was deleted |
| **LYRIC NOT USED** | a `.txt` Lydarr does not know, an edit it did not keep, or a file that differs from its lyric | depending on the case, **Compare…**, **Use it**, **Replace** or **Keep**. A file Lydarr does not know is never written over |
| **DUPLICATES** | the same audio in more than one place, matched by the audio stream | nothing is chosen for you. A spare copy Lydarr may move has **Set aside**; one in Lidarr's catalogue says **Lidarr has it** |
| **SCATTERED ALBUMS** | tracks Lidarr keeps outside their artist's folder | Lydarr does not move them. The fix is in Lidarr: rescan the artist, then *Rename tracks* |
| **LIBRARY HYGIENE** | files that are neither audio nor lyrics in Lidarr's folders, grouped into folders with no music, folders that lost their music, and folders that still have it | **Set aside N** (or **Delete N**) for a folder; **Keep** a file name next to music so it stops being listed |

What Lidarr keeps next to music itself is left out of Library hygiene: set aside, Lidarr would put it back. Files you keep by name can be listed again from [Settings › Library](settings.md#library).

### Empty folders

Folders left with nothing in them, usually after an album move. If Lidarr has *delete empty folders* on, it removes the ones in its own root folders and the screen says so; what remains here is mostly in your own collection.

Tick folders and **Remove N**, or **Remove all…**, which asks:

| Button | What it does |
|---|---|
| **Remove all** | removes every listed folder now |
| **Always remove them** | removes them and turns on *Remove empty folders on scan*, so every scan removes them from then on. You can turn it off in [Settings › Library](settings.md#library) |
| **Cancel** | changes nothing |

A folder is only removed if it is still empty: one that is not is refused and stays on the list. Nothing inside a folder can be lost this way.

## Lyrics

### Lyrics Review

The cases Lydarr cannot settle on its own. The queue is on the left, the case on the right.

The queue is grouped by artist and sorted by artist, album and title. Only the artist of the open case is unfolded; click another artist to unfold it. **Filter by artist or title** narrows the queue. Each case shows when it was last checked.

The case panel explains why Lydarr could not decide, shows the audio file next to the lyric record, and previews the lyric. A player lets you listen to the file while the lyric line being sung is highlighted.

At the bottom are the actions for that kind of case. Hovering an action shows what it will do **before** you click it. After a decision, the next case in the list opens. **Leave it pending** changes nothing and also moves on to the next case. **Search now** is the exception: it stays on the case, so you can see what it brought.

#### The tabs

**All** and **Review** are always there; the others appear only when they have cases.

| Tab | What happened | Actions |
|---|---|---|
| **Review** | a candidate was found, but not by a search Lydarr trusts enough to write on its own, such as searching by title alone | **Accept this lyric**, **Choose another…**, **It is instrumental**, **None of these**, **Leave it pending** |
| **Signed as Yours** | a lyric file on disk is marked as one you made in Lydarr, so it came back protected, but it does not fit this track. The panel says what does not fit | **It's mine**, **Not mine**, **Leave it pending** |
| **Synced Available** | you made this plain lyric, and LRCLIB now has a synced one that fits your file. The preview shows the synced one | **Use the synced one**, **Keep mine**, **Leave it pending** |
| **Possible Instrumental** | LRCLIB has an entry with no lyrics and no instrumental flag. It is an incomplete record, so it keeps being retried | **It is instrumental**, **Search now**, **Leave it pending** |
| **Medley** | the title looks like a medley, and the whole search ran without finding it as one piece | **Search now**, **Choose another…**, **It is instrumental**, **Leave it pending** |
| **Another Version** | the synced lyric was timed for a recording of another length. Its timestamps may drift | **Keep it**, **Use the plain one**, **Choose another…**, **Remove this lyric**, **Leave it pending** |
| **Ends Early** | the last sung line comes early in your file, and the rest has no lyric. It can be a shorter version, or a long instrumental ending | **Keep it**, **Use the plain one**, **Choose another…**, **Remove this lyric**, **Leave it pending** |

For **Another Version** and **Ends Early**, the preview says where the lyric ends and where your audio ends: that is what to check by listening.

#### What each action does

| Action | What happens |
|---|---|
| **Accept this lyric** | it is written to disk. Any existing `.lrc` goes to the recycle bin first |
| **None of these** | this candidate is never offered again, and the case leaves the queue |
| **It is instrumental** | settled for good: it is never retried, and any lyric file goes to the recycle bin |
| **Search now** | asks LRCLIB again right now, instead of waiting for the next retry. The result is shown on the case |
| **Choose another…** | lists what LRCLIB has for this track now, so you can pick a different one. See [the track window](#the-track-window) |
| **Keep it** | the synced lyric stays as it is, and the case does not come back |
| **Use the plain one** | the timestamps go: the `.lrc` goes to the recycle bin and the text is written to a `.txt` |
| **Remove this lyric** | the lyric file goes to the recycle bin, this candidate is never offered again, and the next retry looks for another |
| **Use the synced one** | it is written as an `.lrc`, and your plain file goes to the recycle bin. Your text stays in Lydarr |
| **Keep mine** | your plain lyric stays, and Lydarr never offers a synced one for it again |
| **It's mine** | the lyric stays yours and protected, and the case is settled. If the file changes later, Lydarr checks it again |
| **Not mine** | it is no longer protected. If it is another song, Lydarr drops it and searches the track again; if it is only timed for another version, it stays as a recovered lyric that may be replaced |
| **Leave it pending** | nothing changes. The case stays in the queue for later |

With the recycle bin off, what this table sends to the recycle bin is deleted for good instead, and the actions say so.

#### Inherited lyrics to check

Below the queue, a card may list files that took the lyric of another version of the same track, because LRCLIB had nothing for their own duration. It says how much shorter or longer the lyric is than the file. Nothing was lost: the lyric is there.

## Integration

### API & webhooks

How other apps connect to Lydarr, and whether they do. One tab per door; each shows how to connect, an example and the use of the last 7 days.

| Tab | What it is for |
|---|---|
| **Lydarr API** | Lydarr's own API. Shows the base URL (**Copy API URL**), that every request needs the API key in the `X-Api-Key` header, an example, the external requests and their results, and the list of endpoints with a filter. When Plex is set up, a line shows its state |
| **LRCLIB-compatible** | lets a music player ask Lydarr for lyrics as if it were LRCLIB. Shows the address for your player (**Copy player URL**), whether it asks for the key, and how many requests found their lyric in Lydarr |
| **Lidarr webhook** | lets Lidarr tell Lydarr when something changes, so it reacts sooner. Shows the URL (**Copy webhook URL**), the token (**Copy token**), which events to tick in Lidarr, the current state, and the events received |

Only other apps are counted: the Lydarr interface itself is not. The webhook is optional; without it, the scheduled sync picks up every change. The step-by-step setup of each is in [Integrations](integrations.md); the API key and the webhook token are in [Settings › General](settings.md#general).

## System

### Tasks

Everything Lydarr does on a schedule, one row per task. Each row shows its schedule, when it last ran, when it runs next, and the result. A task that is running shows its progress.

| Task | What it does | Default schedule |
|---|---|---|
| **Sync with Lidarr** | brings Lidarr's catalogue into Lydarr: artists, albums, tracks and the path of every file | every hour |
| **Scan folders** | walks your music folders, identifies every audio file by its audio stream and reads its tags | daily, 03:00 |
| **Reconciliation** | matches the files on disk against Lidarr's catalogue and gives each one its state | daily, 04:00 |
| **Find decatalogued** | finds artists and albums Lidarr no longer has, and marks their files instead of losing them | daily, 04:25 |
| **Check and import lyric files** | checks that every lyric Lydarr has is really on disk, and the other way round, and imports the lyric files Lydarr does not know yet | daily, 04:30 |
| **Clean up** | empties the recycle bin, drops cover images no album uses, and purges history past its retention. Each keeps its own retention setting | daily, 05:10 |
| **Embedded lyrics** | applies the *Embedded lyrics* setting to the lyric inside your audio files. With it on *Keep* it does nothing | daily, 05:20 |
| **Notify Plex** | asks Plex to reread the albums whose lyric files changed. Without Plex set up it does nothing | hourly, at :20 |
| **Find lyrics** | looks up the lyrics that are still missing and writes what it finds | weekly, Sunday 05:30 |
| **Database backup** | copies the database to the backups folder and removes those past retention | daily, 01:00 |
| **Check for updates** | checks whether a newer Lydarr release is available | daily, 08:00 |
| **Refresh file details** | re-reads every file for details Lydarr did not use to store. Only needed after an upgrade that says so | only when you ask |

Times are in the time zone of the container (`TZ`).

To work with a task:

- **Change its schedule**: click the schedule, pick the frequency and the time, and **Save**. There is no cron to type.
- **Turn it on or off** with its switch. A task that is off still shows, and can still be run by hand.
- **Run it now** with **Run**.

A few states need explaining:

| You see | It means |
|---|---|
| **off until you choose** | *Find lyrics* does not run on its own until you decide, because it can bring thousands of lyrics at once. Turning its switch on is the decision; the first-start setup asks too |
| **WAITING FOR LIDARR** or **WAITING FOR YOUR MUSIC** | the task runs on its own once Lidarr is connected, or once Lydarr finds your music. Nothing failed |
| `interrupted` | it started and never reported an ending, because Lydarr stopped mid-run. Nothing was lost; run it again |
| *Not scheduled: SCHEDULER_TASKS leaves out…* | the container setting `SCHEDULER_TASKS` keeps this task off the schedule. The switch cannot change that; you can still run it by hand |

*Check for updates* waits until Lydarr is set up and the first full scan has finished before it asks.

Some tasks Lydarr needs to keep running, such as writing the lyric files and taking the daily Coverage snapshot, are not shown and cannot be turned off.

### Backup

The database backups: the scheduled ones and those made with **Back up now**, the ones made before an update changes the database (*Before an update*), and the ones made before a restore (*Before a restore*). Each row shows when it was made, its kind, the Lydarr version and its size.

| Button | What it does |
|---|---|
| **Back up now** | makes a backup now |
| **Download** | downloads the backup file |
| **Restore…** | puts back the database from that moment |
| **Delete…** | deletes the backup for good, after confirming |

Restoring restarts Lydarr and brings back lyrics, decisions, settings and history from that moment. The current database is saved first, as one more backup. `config.xml`, your username and password and the recycle bin are kept as they are. To restore a backup from somewhere else, copy it into the backups folder and it appears in the list. If nothing would start Lydarr again after it stops, **Restore…** is not offered. The details are in [Updating](updating.md).

### Messages

Conditions that need attention, while they last. A message clears itself once the condition is resolved; History, on the other hand, records what happened.

Each message says since when it has been seen, and how many times it has been detected. Many carry a button to the screen where it is solved. **Mark as read** (or **Mark all as read**) takes it out of the unread count. It does not resolve it: if the next check finds it again, it comes back unread. Messages you read stay for a few days, then only in History.

### History

Every action with a consequence: lyrics written or replaced, files moved, set aside or deleted, decisions in Lyrics Review, syncs, scans, backups, failed tasks and more. Entries are removed by age; the screen shows the retention.

The list shows **Library changes** by default. The selector also offers **Routine** (syncs, scans, reconciliations, lyric lookups, backups and messages read), **Everything**, or one single action. **Download** saves what you are viewing, with the current filter, as a CSV file for a spreadsheet.

### Logs

The technical log, for troubleshooting. This is not the action history.

On the left, the log files with their sizes, and the **Log level**. Each level adds to the one below it, and the list says what each one records. Changing the level applies at once, without a restart. *Debug* and *trace* only last a limited time, shown on screen; then Lydarr asks, and goes back to the normal level if nobody answers. Anything that looks like a key is masked before it is written.

On the right, the newest lines first, refreshed every few seconds. The **TRACE**, **DEBUG**, **INFO**, **WARN** and **ERROR** buttons show that level and above, and the **grep…** box filters the messages.

**Download** saves the selected file. **Clear** empties it. When you ask for help, attach the log: see [Troubleshooting](troubleshooting.md).

### Settings

Everything you can configure, page by page: see [Settings](settings.md).

### About

Which version runs, where its files are, and whether everything it needs is there.

At the top:

| Button | What it does |
|---|---|
| **Restart** | restarts Lydarr, after confirming. Only offered when something will start Lydarr again |
| **Run the setup again** | reopens the first-start setup |
| **What's new** | what each version brings |

A note appears when a newer release is available, with a link to its release notes. Lydarr does not update itself; see [Updating](updating.md). A red note appears if `ffmpeg` or `ffprobe` is missing: without them no file can be read.

The sections:

| Section | What it shows |
|---|---|
| **Runtime** | version, Python, platform, time zone, start time, uptime, log level, authentication, and the latest release, with **Check now** |
| **Access** | the address you are connected from, whether it counts as your network, whether it came through a proxy, and your networks. Useful to fill in *Your networks* — see [Security](security.md) |
| **Paths** | the Lidarr root folders, your own collection, and Lydarr's own folders |
| **Database** | its size and schema revision |
| **External tools** | the `ffmpeg` and `ffprobe` in use |
| **Disclaimer** | where lyrics come from, who owns them, and the licence |

**Welcome screen →** reopens the welcome screen, which explains how Lydarr works.
