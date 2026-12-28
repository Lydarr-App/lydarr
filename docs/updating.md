# Updating

Lydarr does not update itself. It is distributed as a Docker image, so updating means
pulling the new image and recreating the container.

## Knowing there is a new version

The *Check for updates* task asks GitHub whether a newer Lydarr has been released: every
day at 08:00, and shortly after Lydarr starts, once the first sync and scan have
finished. It is on by default. When there is one:

* *System › About* says *Lydarr x.y.z is available*, with a link to its release notes.
* *System › Messages* shows *A newer version is available*.

*Latest release* in *System › About* has a **Check now** button. To turn the check off,
or change when it runs, use *System › Tasks › Check for updates*. It only tells you;
nothing is downloaded.

All releases and their notes are on
[GitHub](https://github.com/Lydarr-App/lydarr/releases).

## The image

The image is `ghcr.io/lydarr-app/lydarr`, for `linux/amd64`. Each release is published
with its version number as the tag, such as `1.1.1`, and as `latest`.

| Tag | Use it when |
|---|---|
| `latest` | You want every new release when you pull |
| a version, such as `1.1.1` | You want to choose when to move to the next one |

## Update with Docker Compose

```bash
docker compose pull lydarr
docker compose up -d lydarr
```

`pull` only downloads the new image: the **old version keeps running** until `up -d`
recreates the container. *Compose Up* in VS Code does that second step, and so does
updating the stack in Portainer with the option to pull the image again.

With a version tag, change the tag in your compose file first, then run the same two
commands.

Everything Lydarr keeps is in `/config`, so recreating the container loses nothing.

## What happens when the new version starts

### The database is backed up before it changes

Some versions change the structure of the database. When Lydarr starts on one of them,
it **first** copies the database into the backups folder, then updates it:

* The copy is a plain `.db` file named
  `lydarr_pre_migration_v<version>_<date>_<time>.db`, where `<version>` is the version
  that is starting. *System › Backup* lists it as *Before an update*.
* If the copy cannot be made, nothing is updated and Lydarr does not start.
* If the update fails halfway, Lydarr puts the copy back, so the database is exactly as
  it was, and does not start. The technical log says why.

Before changing anything, Lydarr also checks that the database is not damaged. If it
is, it does not touch it and does not start: restore a backup, as described
[below](#restore-by-hand).

A version that does not change the database starts without a copy.

### What's new

The first time you open Lydarr after an update, *What's new* opens on its own with the
notes of every version you have not seen. Closing it marks them as seen. To read them
again, press **What's new** in *System › About*.

### Check that it worked

*System › About* shows the version that is running. *System › Messages* shows anything
the new version found that needs your attention.

## Backups

Lydarr backs up its database every night at 01:00 to `/config/backups` (or to
`BACKUPS_DIR`, if you set it) and keeps 14 days of them. Change how long in *Settings ›
General › Keep backups for*, and when in *System › Tasks › Database backup*. A nightly
backup is a `.zip` with the database and `config.xml`.

If the database fails its integrity check, the nightly backup is not made and the older
ones are kept, so a damaged database never pushes good backups out. *System › Messages*
says so: see [Troubleshooting](troubleshooting.md#messages-and-bands).

*System › Backup* lists every backup, with when it was made, its kind, the version that
made it and its size:

| Kind | Made |
|---|---|
| *Backup* | Every night, or with **Back up now** |
| *Before an update* | When a new version changes the database |
| *Before a restore* | Right before a restore replaces the database |

From each row you can **Download**, **Restore…** or **Delete…** it.

### What a downloaded backup leaves out

Anyone with Lydarr's API key can download a backup, so the downloaded copy leaves out
your Lidarr API key, your Plex token, your password, the webhook token and Lydarr's own
session secret, and hides any username and password written inside a URL. Restored on a
new installation, it asks for the Lidarr API key and the Plex token again.

The copies in the backups folder itself are complete. Keep that folder private.

## Restore from System › Backup

**Restore…** opens a confirmation. Restoring puts back the database from that moment
—lyrics, decisions, settings and history— and **Lydarr restarts to do it**:

1. *Check the backup* — Lydarr checks that it is a Lydarr database, that it is not
   damaged and that it does not come from a newer version.
2. *Restart Lydarr*
3. *Restore the database* — the current database is saved first, as one more backup
   (*Before a restore*), so a restore can be undone by restoring that one.
4. *Reload the page*

The window cannot be closed while this runs. If Lydarr has not come back after three
minutes, it says so: check whatever runs the container, then reload the page.

When it is done, *System › Messages* says which backup Lydarr started with. If the
restore failed, Lydarr kept the database it had, and the message says why.

What a restore **keeps as it is now**, so you sign in and reach Lydarr exactly as
before:

* `config.xml`: the port, the API key, *Authentication Required*, *Your networks* and
  *Host names*;
* your username and password;
* the webhook token;
* whether the recycle bin is on;
* *Ask players for the API key*.

A backup from an older version is updated when Lydarr starts, as after any update. A
backup from a newer version is refused.

To restore a backup from another machine, copy it into the backups folder and it appears
in the list.

**Restore…** only appears when something will start Lydarr again after it stops, which
is the case in the official image. Without that, the page says so: restore by hand.

## Restore by hand

When Lydarr will not start, or to go back to the database as it was before an update,
restore from the command line. Use the paths of your own compose file:

```bash
docker stop lydarr
cd /path/to/lydarr/config
mv lydarr.db lydarr.db.broken
rm -f lydarr.db-wal lydarr.db-shm
unzip -p backups/lydarr_backup_v<version>_<date>_<time>.zip lydarr.db > lydarr.db
chmod 600 lydarr.db
docker start lydarr
```

A *Before an update* or *Before a restore* backup is a plain `.db`: copy it as
`lydarr.db` instead of unzipping:

```bash
cp backups/lydarr_pre_migration_v<version>_<date>_<time>.db lydarr.db
```

## Going back to an older version

An older version cannot always read a database a newer one has used:

| The newer version | Running the older image |
|---|---|
| changed the database | Lydarr does not start, and says the database comes from a newer version. Nothing is changed |
| did not change it | Lydarr starts, and *System › Messages* says the database was already used by a newer version |

To go back after an update that changed the database:

1. Stop Lydarr.
2. Put back the *Before an update* backup that the update made, as described in
   [Restore by hand](#restore-by-hand). It holds the database as it was before the
   update. Whatever happened since —new lyrics, decisions— is lost.
3. Set the older version's tag in your compose file and run `docker compose up -d
   lydarr`.
