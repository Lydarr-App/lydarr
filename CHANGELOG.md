# Changelog

All notable changes to Lydarr are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and Lydarr uses
[semantic versioning](https://semver.org/).

## [1.1.1] - 2026-12-24

### Changed

- Artwork that Lidarr does not hand over comes straight from where Lidarr found it,
  fanart.tv or Cover Art Archive, instead of through Lidarr's image server.
- Lyrics Review lists its cases by artist, album and title, and deciding one moves on to
  the next. Search now stays on the case, to show what it found.
- Choose another… shows each candidate's album, duration and LRCLIB number, and whether
  its lyric is the same as the one in use.
- The documentation is split into pages under [docs](docs/), with a short README.

### Fixed

- Lyrics Review no longer puts lyrics of this same recording under Another Version when
  LRCLIB's duration is two seconds off.
- After an update, an open tab reloads into the new version by itself, or shows a band
  with Reload if something is unsaved. Coming from 1.1.0, reload once by hand.
- Five texts in the interface pointed to the wrong place or named a service Lydarr does
  not use.

## [1.1.0] - 2026-12-23

### Added

- Lyrics Review has a mini player: listen to the track while you check its lyric, with
  the line being sung highlighted.
- Choose another… lets you listen before you pick: the player follows each candidate's
  lyric.
- Formats the browser can't play (APE, ALAC, WavPack, WMA, DSD, AIFF) are converted on
  the fly so you can listen to them.
- System › Backup: list, download, delete and restore your database backups from the
  interface, with each step of a restore on screen.
- What's new: a window with the release notes after each update. Open it again from
  About.
- Lydarr warns you when its database was already used by a newer version.
- The recycle bin says why each file ended up there.
- Library hygiene: keep a file by its name next to the music, such as the folder.jpg
  Plex reads, and see the list in Settings.
- An artist's page suggests the other name LRCLIB knows them by.
- Covers that Lidarr keeps behind its login arrive anyway.
- Log out from the header.

### Fixed

- The lyrics percentage is the same on every screen, and instrumental tracks are left
  out of it.
- Lyrics Review shows tenths of a second, in step with the highlighted line.
- Library hygiene sets aside only the files it shows, and leaves alone what Lidarr keeps
  next to the music.
- Windows no longer close when you select text and release the mouse outside.
- A user named "local" can sign in.
- Very large batches, over 32,766 files, no longer fail.

### Security

- Downloading a backup no longer includes your credentials.

## [1.0.5] - 2026-11-25

Includes 1.0.4, which was not released.

### Changed

- The README and the example compose file show how to mount your own collection, and
  that you can have several, each at its own path in the container.
- The README has a Troubleshooting section: why the first scan is slow, the thousands of
  files in Needs review during the first pass, tasks waiting their turn, `localhost` as
  the Lidarr address, Your networks behind Docker on Windows, `/config` on a Windows
  drive seen from WSL, artist aliases, and how long a read message stays in Messages.
- The scan is called *Reading & hashing files* in Tasks, which is what takes the time.
- A screen that is slow to load no longer sends you to Tasks: it says Lydarr took long
  to answer and may be busy with a scan.
- An artist's page says that tracks without a file are pending in Lidarr.
- The Validation tab of a track says the same as Lyrics Review, including *ends early*
  and *other version*.
- High-resolution covers show: the largest cover shown goes from 2 MB to 10 MB, and you
  can change it in Settings › Library › Scanning.
- The missing-files message reads as a sentence: how many, why they wait for two scans,
  and which ones.

### Fixed

- The sync waits for Lidarr when it is busy refreshing, rescanning, retagging, renaming,
  moving or importing, instead of reading its records halfway through a rewrite.
- A track that arrives without its file keeps it until a second read confirms the loss.
- Refreshing an artist or an album while Lidarr is busy answers with what Lidarr is
  doing, instead of reporting Lidarr as down.
- In the recycle bin, an entry's panel says what it is, when it was set aside and where
  it came from.
- Your networks with more than one network no longer locks out someone who is inside
  one of them.
- Two networks in `LOCAL_NETWORKS` no longer fall back to any private address.
- Artists no longer flickers while a pass runs.
- Renaming a collection file by changing only its capitals works, also on drives that
  ignore case.

### Security

- Every response carries `X-Content-Type-Options: nosniff`.

## [1.0.3] - 2026-11-20

Includes 1.0.1 and 1.0.2, which were not released.

### Changed

- The first installation explains itself: Artists fills in while the sync runs, the
  first-pass banner warns that a large library takes a while to scan, and Start
  explains the three stages.
- Check now and Check for updates say what they found, when they can ask again, and if
  the last check failed.
- Check for updates is on by default, as in the *arr apps. A new installation asks for
  the first time once setup and the first scan are done.
- A tab with an old API key says so and offers to reload.
- The page shown when an update of the database fails says it in plain words, that your
  data is safe, and how to go back to the previous version.
- The User-Agent sent to LRCLIB carries Lydarr's site and contact address.
- The image carries the OCI labels that link it to its repository: source, description
  and license.
- The license is stated explicitly: `AGPL-3.0-or-later`.
- The README says what Lydarr needs in time, memory, CPU and disk; where lyrics go
  (`.lrc` for synced, `.txt` for plain); that you can put your own LRCLIB servers or
  mirrors in front of `lrclib.net`; that the recycle bin is on by default and can be
  turned off; and that `/config` is best on a local disk.

### Fixed

- Wave64 in `.wav`, E-AC3 in `.ac3` and MPEG-TS in `.mp2` files are read.
- Scan progress moves with every file, per root folder.
- The first scan no longer fills the system's page cache with the audio it hashes.
- Check and import lyric files no longer makes the interface say Lydarr is not
  answering.
- A multi-disc album is scanned once when refreshed, not once per disc.

Versions before 1.0.3 were development builds and were never released.
