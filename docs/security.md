# Security

This page covers who can open Lydarr, how the API is protected, how to get back in if
you are locked out, and every connection Lydarr makes to the outside.

## Two doors, two credentials

Opening the web interface and talking to the API are different things, with different
credentials:

| Door | What it asks for |
|---|---|
| The web interface, from one of your networks | nothing, with *Authentication Required* set to *Except on your networks* |
| The web interface, from anywhere else | username and password |
| The API, `/api/v1` | **the API key, always**, in the `X-Api-Key` header, from any address |
| Artwork and audio for the interface | the API key or the interface's session |
| The [LRCLIB-compatible API](integrations.md#lrclib-compatible-api) | the API key, also accepted in the URL as `?api_key=`. Can be turned off |
| The [Lidarr webhook](integrations.md#lidarr-webhook) | its own token, only in the `X-Webhook-Token` header |
| `/ping` | nothing |

When you open the interface, Lydarr gives it a session —a cookie— and the API key, and
the interface then uses the key like any other client. Being on your network is never
a credential for the API: a web page you open from your network could otherwise make
your browser act on Lydarr. The session cookie is `HttpOnly` and `SameSite=Lax`, so
another site cannot use it.

A session lasts 24 hours without use and renews itself while you use Lydarr. A failed
sign-in waits one second before answering. Lydarr stores only a hash of your password,
never the password itself.

**Log out** is the power icon at the top right, next to your username. It only appears
where Lydarr asks for a password: from your networks it would sign you in again on its
own. It closes the session in that browser and does not change the API key.

### `/ping`

`/ping` is the only route open without any credential, as in Lidarr, Sonarr and
Radarr: a Docker health check or an uptime monitor needs to know whether Lydarr is up
without having the key. It answers `{"status": "OK"}` and nothing else: no version, no
counts, no state of Lidarr.

## Settings › General › Security

All of these are in [Settings › General](settings.md#general), under *Security*.

### Authentication Required

| Choice | Who has to sign in |
|---|---|
| **Except on your networks** (default) | everyone except those who arrive from one of *Your networks* |
| **Always** | everyone |

It applies to the web interface only; the API always needs its key. *Always* can only
be chosen with a username and password set, and **Remove sign-in** is refused while it
is *Always*: in both cases nobody could get in.

### Your networks

The addresses let in without a password, separated by commas, such as
`192.168.1.0/24, 192.168.2.0/24`.

* **Left empty, any private address counts as yours**: `10.0.0.0/8`, `172.16.0.0/12`,
  `192.168.0.0/16`, their IPv6 equivalents and link-local addresses. That includes
  other containers on the same Docker host, so write your own network.
* Trailing zeros set the mask, as in Plex: `10.20.30.0` is `10.20.30.0/24`, and
  `10.20.0.0` is `10.20.0.0/16`.
* `0.0.0.0` is refused: it is the whole internet. A public network can be at most a
  `/16` (a `/32` in IPv6); a private one can be any size.
* The machine itself (`127.0.0.1`, `::1`) always counts as yours.
* **A request that came through a reverse proxy never counts as yours**, even from
  home: Lydarr sees the proxy's headers (`X-Forwarded-For`, `Forwarded`, `X-Real-IP`)
  and asks for the password.
* Without a password set, Lydarr refuses to save a list that would leave out the
  device you are saving it from.

### Host names

The names you use to reach Lydarr, such as your domain. With any name in the list,
the interface refuses every other name. A new installation starts with `lydarr`, the
container's name.

This protects against **DNS rebinding**: a malicious website you open from your
network can make a name of its own point to Lydarr's address, and your browser then
treats that page as Lydarr itself. It is a weakness of browsers, not of Lydarr, and
this list is how Lydarr closes it. **Keep at least one name in it**, even if Lydarr
never leaves your network: left empty, every name is accepted.

* IP addresses and `localhost` always work, so if you only use the IP address,
  `lydarr` is fine.
* `*.example.com` accepts every subdomain of `example.com`, but not `example.com`
  itself.
* Opening Lydarr by a name not in the list shows "*name* is not in Host names". Open
  it by its IP address and add the name.

### Username and password

Used where *Authentication Required* asks for them. Changing the password closes the
sessions opened with the old one. It does **not** change the API key: if someone you
want out had access, press **Regenerate** on the API key too. **Remove sign-in**
removes the username and password.

### API key

The key other apps use to talk to Lydarr, and that the interface receives when you
open it. Lydarr generates it on its first start and keeps it in `config.xml`. It never
expires, and it is never written to the log.

**If Lydarr has been open on your network without a password, regenerate the API key
when you turn sign-in on**: anyone who opened the interface from your network could
have read it. Players that use the [LRCLIB-compatible API](integrations.md#lrclib-compatible-api)
with the old key then need the new one.

### Webhook token

What Lidarr sends so Lydarr knows an event really came from it. It is different from
the API key: all it can do is tell Lydarr that something changed in Lidarr. It is
never written to the log, and it has its own **Regenerate** button.

## Opening Lydarr from outside your network

**Put Lydarr behind a reverse proxy that serves HTTPS** —Nginx Proxy Manager,
Traefik, Caddy—, with a domain such as `lydarr.example.com`, and set a username and a
password. Do not open port 8585 on your router: over plain HTTP the password, and the
API key the interface receives, travel in the clear.

* A Let's Encrypt certificate is enough. Put the domain in *Host names*.
* Requests through the proxy always ask for the username and password, even from home.
  At home you can still open Lydarr by its IP address without one.
* To serve Lydarr under a path, such as `https://example.com/lydarr`, set *URL base*
  in *Settings › General* and restart Lydarr.
* Players do not need any of this: the LRCLIB-compatible API only asks for the API
  key, wherever the request comes from.

**Behind Docker on Windows (WSL or Docker Desktop)**, every browser can reach Lydarr
from the same Docker gateway address, so *Your networks* cannot tell your devices
apart. *System › About* shows the address Lydarr sees. Set a username and a password
instead.

## Locked out?

Like Lidarr, Lydarr keeps what it needs to start and let you in in **`config.xml`**,
in its config folder (*System › About* shows the path): the port, the bind address,
the URL base, the API key, the instance name, the log level, *Authentication
Required*, *Your networks* and *Host names*. If the interface will not let you in,
that file is the way back. Lydarr reads it when it starts, so stop Lydarr before
editing it and start it after.

Your password cannot be recovered, because Lydarr only keeps a hash of it. It can be
replaced.

* **"*name* is not in Host names".** You opened Lydarr by a name it does not know.
  Open it by its IP address —that always works— and add the name in *Settings ›
  General › Host names*. Or add it to `<AllowedHosts>` in `config.xml`, separated by
  commas.
* ***Authentication Required* is *Except on your networks*.** Open Lydarr from one of
  your networks: it lets you in without a password, and you can set a new one in
  *Settings › General › Security*. The old one is not asked for. If your address is
  not in *Your networks*, add it to `<TrustedNetworks>` in `config.xml`.
* **It is *Always*, and you have the API key** —it is `<ApiKey>` in `config.xml`. Set
  a new password through the API:

  ```bash
  curl -X PUT http://your-server:8585/api/v1/settings \
    -H "X-Api-Key: <your API key>" -H "Content-Type: application/json" \
    -d '{"auth_password": "<new>", "auth_password_confirm": "<new>"}'
  ```

* **Otherwise**, switch it back to *Except on your networks* in `config.xml` and open
  Lydarr from your network:

  ```bash
  docker stop lydarr
  # in /path/to/lydarr/config/config.xml:
  #   <AuthenticationRequired>DisabledForLocalAddresses</AuthenticationRequired>
  docker start lydarr
  ```

  The other value is `Enabled`, which means *Always*.

If `config.xml` cannot be read, or has a value Lydarr cannot use in *Authentication
Required*, *Your networks* or *Host names*, Lydarr asks everyone for a username and
password rather than letting anyone in, and says so in *System › Messages*. If you
delete the file, Lydarr writes a new one at the next start, with default values and
a **new API key**.

## What Lydarr connects to

Lydarr has **no telemetry**: no analytics, no usage statistics, no crash reports. It
never sends your library, your settings or your keys to anyone but the service they
belong to. The interface loads nothing from outside either: its fonts and icons are
part of the image.

These are all the connections Lydarr makes:

| Destination | When | What it sends |
|---|---|---|
| **Lidarr**, at the address you give | the sync every hour, a check every 60 seconds that it is up, artwork during the sync, and the changes you ask for in *How your Lidarr is set up* | your Lidarr API key, in the `X-Api-Key` header |
| **LRCLIB**: `lrclib.net` and up to two servers of your own | when lyrics are looked up —the *Find lyrics* task, the buttons that search, a Lidarr import announced by the webhook— and when you press **Test** in the server list | the artist, title, album and duration of the track being looked up |
| **fanart.tv** (`assets.fanart.tv`) and **Cover Art Archive** (`coverartarchive.org`, which hands the image over from `archive.org`) | during the sync, only for an image Lidarr already chose and did not hand over itself | a request for that image |
| **GitHub** (`api.github.com`) | *Check for updates*: daily at 08:00 and once after Lydarr starts, once set up | nothing about your installation, not even your version |
| **Plex**, at the address you give | only if you set it up: after a writing pass that changed lyrics, every hour if albums are still waiting, and when you test the connection | your Plex token, in the `X-Plex-Token` header, and the paths of the albums to refresh |

Requests to LRCLIB, fanart.tv and Cover Art Archive identify Lydarr in their User-Agent,
as LRCLIB asks: `Lydarr/<version> (https://lydarr.app; contact@lydarr.app)`, where `<version>`
is the Lydarr version you run. That is Lydarr's version and its project address, not yours.

Like any request over the internet, each of these services sees the public IP address
Lydarr connects from.

Links in the interface —to MusicBrainz, to an LRCLIB entry, to a release on GitHub—
open only when you click them.

### LRCLIB

LRCLIB asks clients to identify themselves, to wait between requests and to send them
one at a time. Lydarr waits 300 ms between requests by default (*Delay between
requests* in [Settings › Matching](settings.md#matching), never less than 200 ms),
sends one request at a time to each server, and honours `Retry-After`. If a server
keeps failing, Lydarr stops asking it for a while and checks every 60 seconds whether
it is back. Your own servers are asked first, in order; see
[How Lydarr works](how-it-works.md#your-own-lrclib-servers).

Lydarr does not check LRCLIB in a loop: it only asks when there are lyrics to look up.

### Artwork

Lydarr keeps a copy of the artwork in `/config/mediacover`, so pages do not ask Lidarr
each time. It gets the images from Lidarr's API. When Lidarr does not hand one over,
it fetches the same original image Lidarr chose, straight from where it came from:
fanart.tv for artist images and Cover Art Archive for album covers. Only those two
addresses, over `https`, and Cover Art Archive's redirects only to `archive.org`'s own
servers. They are written into Lydarr and are not a setting, so nothing can point them
elsewhere. Lydarr does not use an API key for either, and does not ask them for any
image Lidarr did not choose.

### Check for updates

Lydarr asks GitHub for the latest published release and compares it with its own
version on your machine. It only tells you —in *System › About* and in *Messages*—; it
never downloads or installs anything. It asks at most once every five minutes, also
when you press **Check now**.

* Turn it off in *Tasks › Check for updates*.
* The `UPDATE_CHECK_URL` environment variable points it to another address. Left empty,
  or not starting with `http://` or `https://`, it uses GitHub's. It is a container
  setting, so it cannot be changed through the API.
* The address is masked in Lydarr's log.

### Proxy and certificates

*Settings › General › Outgoing connections* applies to every connection above:

* **Proxy**, for networks that do not let Lydarr out directly.
* **Verify certificates**, on by default. Turn it off only if your Lidarr uses a
  self-signed certificate; it then applies to every connection, not only Lidarr.
