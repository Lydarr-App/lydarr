# How Lydarr works

This page explains how Lydarr finds lyrics, what it protects, and what it writes to
your library. For what each setting does, see [Settings](settings.md).

## Where lyrics come from

Lydarr gets lyrics from [LRCLIB](https://lrclib.net), a free community database of
synced and plain lyrics. It asks one question at a time, waits between requests
(300 ms by default, never less than 200 ms), and respects LRCLIB's `Retry-After` when
it is asked to slow down.

Lyric files you already had next to your audio are imported: a track that already
has a `.lrc` Lydarr does not know yet is not looked up on LRCLIB.

### The search, step by step

For each track, Lydarr builds the question from these sources:

| Field | Taken from |
|---|---|
| Artist | the file's tag, falling back to Lidarr's artist. On a compilation Lidarr says *Various Artists*, which does not tell who sings |
| Title and album | Lidarr. For a file Lidarr does not know, the file's tags |
| Duration | the audio file itself, measured when it is scanned |

Then it tries these steps, in order, and stops at the first that gives a usable answer:

| Step | What it asks LRCLIB | How the answer is checked |
|---|---|---|
| 1 | artist, title, album and duration together | LRCLIB matches all four; skipped when the file's duration is unreliable |
| 2 | a search by artist and title | Lydarr checks the artist and the title of every result |
| 3 | the same search, with a trailing suffix in brackets removed from the title, such as `(Remastered)` | the same checks; skipped when the title has no suffix |

A fourth step, searching by title alone, exists but is off: measured, it picks the
wrong song 87% of the time. Even when turned on it never writes anything; it only
sends candidates to *Lyrics Review*.

### Artist and title checks cannot be turned off

Every result of a search must pass both checks before Lydarr accepts it. Without them,
different songs by the same artist can receive the same lyric. You can adjust the
thresholds in [Settings › Matching](settings.md#matching), but not switch the checks
off.

Both names are compared without accents, punctuation or capitals, so look-alike
characters such as `‐` (a Unicode hyphen) and `’` (a curly apostrophe) do not get in
the way.

* **Title.** Suffixes in brackets at the end are removed on both sides. Titles shorter
  than 10 characters must then match exactly; longer ones must be at least 90% alike.
  This keeps `Dreamer` from matching `Daydreamer`, and `Cars` from matching `Cars 2`.
* **Artist.** One name must contain the other as whole words: `Soraya` matches
  `Soraya Arnelas` and `SANTA FE FEAT. SORAYA`, but `Rain` never matches
  `Raining Blood`. If the shorter name has fewer than 4 characters, the names must
  match exactly.

Lydarr does not transliterate. If LRCLIB knows an artist under another name, add it
as an alias in [Settings › Matching](settings.md#matching). Aliases are only tried
when the name on the tag finds nothing, and the title is checked just as strictly.

### Synced, plain or instrumental

| LRCLIB has | Lydarr keeps | On disk |
|---|---|---|
| A synced lyric that fits your file | synced | `<audio>.lrc` |
| Only plain text, or a synced lyric for another version | plain | `<audio>.txt` |
| An instrumental mark | instrumental | no file |
| An entry with no lyric and no mark | possible instrumental, for you to confirm | no file |
| Nothing | not found, retried later | no file |

An entry whose only "lyric" is filler, such as `Instrumental` or `__`, is treated as a
possible instrumental, not as a lyric.

### Versions and duration

LRCLIB stores the duration of the file that was used to make each synced lyric. A
live take, a radio edit or an extended mix of the same song can have very different
timing, so a synced lyric is only used when it fits your file:

* its duration may differ from your file's by at most **2 seconds** (*Synced lyric
  tolerance*, the same margin LRCLIB itself uses), and
* its last sung line must not come after your file ends.

When the synced lyric does not fit, Lydarr keeps the plain text of that entry as a
fallback and keeps looking; a later step may find a synced lyric that does fit.

A synced lyric whose last sung line comes before **30%** of your file (*Synced lyric
ends early*) is kept, but sent to *Lyrics Review* for you to decide by listening: it
may be from a shorter version, or from a mix with a long instrumental ending.

### When Lydarr asks again

LRCLIB keeps growing, so what is missing today may appear later. The *Find lyrics*
task (weekly by default) looks up what is still missing and writes what it finds.

| Status | Asked again | Setting |
|---|---|---|
| Not found, possible instrumental | 7 days after the last try | *Retry what was not found* |
| Plain | 30 days after the last try, only looking for a synced version | *Upgrade plain to synced* and *Upgrade cadence* |
| Synced, instrumental | never | |
| Decided by you in *Lyrics Review* | never | |

A retry never makes things worse: if the better lyric does not arrive, what you had is
kept.

## What Lydarr protects

### Lyrics you made

A lyric you made, or one you edited with another program and Lydarr kept as yours,
is **never overwritten automatically**: no task and no retry touches it.

* If it is plain, the monthly retry still looks for a synced version. When one fits,
  it waits in *Lyrics Review*, where you choose **Use the synced one** or
  **Keep mine**. Lydarr does not write it on its own.
* The only way to replace your lyrics in bulk is **Search lyrics again** on an artist
  or an album, ticking **Also replace the lyrics you made**. The box starts unticked,
  and the window shows how many lyrics are affected before you confirm.

What happens when you edit a `.lrc` or `.txt` with another program is set by
*Edited with another tool* in [Settings › Writing](settings.md#writing): **Protect
it** (the default) keeps your file as a lyric you made; **Rewrite from the database**
puts Lydarr's copy back, and yours goes to the recycle bin.

### The recycle bin

**Lydarr sets files aside instead of deleting them**, as long as the recycle bin is
on, which is the default. What goes there:

* a lyric file Lydarr replaces, or a plain `.txt` that gives way to a synced `.lrc`;
* a lyric file whose audio is gone, or a loose `.lrc` that no audio in its folder
  claims;
* files you delete from *My Own Collection*, including audio that Lidarr does not
  know;
* files you set aside from your library when they are not music.

Lydarr never sets aside a file that Lidarr names: before moving anything, it asks
whether a track in Lidarr points to that path.

The recycle bin keeps the folder structure, so you can see where each file came from:
`.lydarr-recycle/Artist/Album (2020)/01 Track.lrc`. You can restore files from
*My Own Collection › Recycle bin*. The *Clean up* task deletes for good what has been
there for more than seven days.

| | Where the recycle bin is |
|---|---|
| With your own collection | inside it, under the name you choose in [Settings › Library](settings.md#library) |
| Without one | a hidden `.lydarr-recycle` folder in each Lidarr root folder |

Each recycle bin holds a small `.lydarr-bin` file that tells Lydarr the folder is a
recycle bin, so it is never scanned as music.

**You can turn the recycle bin off** in *Settings › Library › Recycle bin*. Then
everything Lydarr removes, audio and lyric files alike, is **deleted for good**.
Turning it off empties the recycle bin, and Lydarr shows how many files that is before
you confirm.

### Your own LRCLIB servers

You can put up to **two servers of your own** in front of `lrclib.net`, such as a copy
of LRCLIB on your network. `lrclib.net` always stays last: it is the one that is up to
date, while a copy is a snapshot of a date. Lydarr recognises the official server by
its address, `lrclib.net` or one of its subdomains, over HTTPS.

For each track, Lydarr asks the first server. It moves on to the next one only for
what that server did not resolve:

| A server answers with | Lydarr |
|---|---|
| A synced lyric that fits, or an instrumental | stops there |
| Plain text, or a possible instrumental | keeps it as the best so far and asks the next one |
| Nothing | asks the next one |
| No answer | notes it and asks the next one |
| A request to slow down | moves the song to the end of the queue and pauses that server only |

If no server answers, the task stops and names each server with its reason. Every
lyric remembers which server it came from. Set the list in
[Settings › Matching](settings.md#matching), or in the *Lyrics* step of the setup.

## What Lydarr writes to your library

Lydarr writes lyric files **next to the audio**, with the same name as the audio
file. Every lyric file is written to a temporary file first and then renamed into
place, so an interruption never leaves half a file. Lydarr checks that every path is inside one of
your root folders before writing, and does not write while a root folder is missing
(for example, a network share that is down).

### Lyric files

| Lyric | File | Content |
|---|---|---|
| Synced | `01 Track.lrc` | the timed lines, after a header |
| Plain | `01 Track.txt` | the text only, with no header |
| Instrumental | none | |

Plain lyrics go to `.txt` because some players, Plex among them, do not handle a `.lrc`
without timestamps; see [Integrations](integrations.md#plex). A track never has both
files: when a synced version arrives, the `.lrc` is written and the `.txt` goes to the
recycle bin.

The `.lrc` header uses the standard tags, which players hide:

```
[ar:Artist]
[ti:Title]
[al:Album]
[length:03:41]
[by:LRCLIB]
[lrclib:12345]
[re:Lydarr]
[ve:<version>]
```

`[by:]` says where the lyric came from: `LRCLIB`, or `Lydarr` for one you made.
`[lrclib:]` is the LRCLIB entry, when there is one. `[re:Lydarr]` is how Lydarr
recognises its own files if its database is ever lost; `[ve:]` is the Lydarr version
that wrote it.

Lydarr never takes over a `.txt` it did not write: next to an audio file there can be
notes or a track list. It lists it in *Problem files* and you decide.

**When Lidarr renames an album folder**, it moves the audio files but leaves the lyric
files behind. Lydarr writes the lyric again in the new place from its database and
sets aside the one left behind, so Lidarr can clean up the old folder.

### Lyrics inside the audio file

By default Lydarr does not touch the lyrics some files carry inside them.
*Embedded lyrics* in [Settings › Writing](settings.md#writing) changes that:

| Choice | Where Lydarr has the lyric | Where it does not |
|---|---|---|
| **Keep** (default) | nothing changes | nothing changes |
| **Remove** | removes every lyric inside the file | removes only junk |
| **Replace with Lydarr's** | puts Lydarr's lyric there instead: the synced one as timed lines without a header, or the plain text; none for an instrumental | removes only junk |

"Junk" is text that is not a lyric, such as a web address or a few stray characters.
Without a lyric of its own, Lydarr keeps an embedded lyric: it may be the only one
there is.

* It applies to FLAC, Ogg, Opus, MP3, M4A and WAV files, in Lidarr's folders and in
  your own collection. APE files, and files hard-linked to another copy, are never
  changed.
* When you save *Remove* or *Replace*, Lydarr asks, with the count, whether it also
  applies to the files you already have. After that, the *Embedded lyrics* task
  applies it to what changed.
* The full text of every embedded lyric Lydarr removes or replaces is kept in
  *History*, so nothing is lost.

If Lidarr's *Scrub Existing Tags* is on, Lidarr deletes every tag when it retags a
file, the lyrics inside it included. Lydarr recommends turning it off, and can do it
for you (below).

### Other files

| What | When |
|---|---|
| The recycle bin folder and its `.lydarr-bin` file | when the recycle bin is created |
| Files moved to the recycle bin | see [The recycle bin](#the-recycle-bin) |
| Renamed or moved audio files, corrected artist and title tags, new folders | only in *My Own Collection*, when you ask for it |
| Empty folders removed | only when you ask in *Empty folders*, or after you choose **Always remove them** there |

### What Lydarr changes in Lidarr

Lydarr only reads from Lidarr, **unless you ask it to change a setting**. *How your
Lidarr is set up*, in [Settings › Lidarr](settings.md#lidarr) and in the setup,
shows what Lydarr recommends, with a switch for each change it can make:

| Switch | What it changes in Lidarr | Can be undone |
|---|---|---|
| *Recycle bin* | sets Lidarr's own recycle bin to the folder you give | yes |
| *Keep your .lrc files when Lidarr downloads* | removes `lrc` from Lidarr's extra file extensions, so a downloaded `.lrc` does not replace yours | yes |
| *Delete empty folders* | turns on Lidarr's *Delete empty folders* | yes |
| *Keep the lyrics inside files when Lidarr retags* | turns off Lidarr's *Scrub Existing Tags* | yes |
| *Keep tags in sync with MusicBrainz* | sets Lidarr's *Tag Audio Files with Metadata* to sync | **no**: Lidarr rewrites the tags of every file, and tags you edited by hand are lost. It starts off and asks you to confirm |

These are the only changes Lydarr can make in Lidarr. After each one, Lydarr reads the
setting back to check that Lidarr kept it.

## If you uninstall Lydarr

Removing the Lydarr container does not touch your music. What Lydarr wrote stays,
because these are ordinary files:

| What stays | Notes |
|---|---|
| `.lrc` files | players keep reading them. Each one has `[re:Lydarr]` in its header |
| `.txt` files | players keep reading them. They have no header, so nothing marks them as Lydarr's |
| Lyrics written inside audio files | only if you chose *Replace with Lydarr's* |
| Recycle bin folders | `.lydarr-recycle` in each Lidarr root folder, or the one in your own collection, with whatever is still inside |
| Changes made in Lidarr | only the ones you switched on; Lidarr keeps them |

Without Lydarr, nothing moves the lyric files when Lidarr renames a folder: they stay
in the old folder, and Lidarr cannot delete it while they are there.

To list the `.lrc` files Lydarr wrote, for example before removing them:

```bash
grep -rl --include='*.lrc' '^\[re:Lydarr\]' /path/to/music
```

Lydarr's own data —the database, `config.xml`, logs, backups and the artwork copy—
lives in its `/config` folder. Delete that folder to remove it.
