# Security policy

## Reporting a vulnerability

Please do not report security problems in public issues.

Report them privately through GitHub: open the repository's **Security** tab and click
**Report a vulnerability**. Only the maintainers see the report. If you cannot use
GitHub, write to contact@lydarr.app.

What helps:

* The Lydarr version, as shown in *System › About*.
* How Lydarr is installed: Docker, the host and its architecture.
* The steps that reproduce the problem.
* What an attacker could do with it, and from where: your local network, the internet,
  or only with the API key.

Do not paste API keys, tokens or passwords: Lydarr's API key, your Lidarr API key or
your Plex token. Lydarr masks the keys it knows in its logs, but read any log before
you attach it.

## Supported versions

Fixes go into the latest release. Update to it before you report.

How Lydarr protects your installation is described in [docs/security.md](docs/security.md).
