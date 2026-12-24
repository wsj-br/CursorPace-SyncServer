# CursorPace Sync Server

<p align="center">
  <img src="app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>


<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

A lightweight server that lets multiple [CursorPace](https://github.com/wsj-br/CursorPace) desktop instances share one
canonical usage dataset. Each machine pushes its usage samples and billing-cycle
bounds, and pulls the merged state back.

<small id="lang-list">[English](./README.md) · [Português (Brasil)](./translated-docs/README.pt-BR.md) · [Deutsch](./translated-docs/README.de.md) · [Español](./translated-docs/README.es.md) · [Français](./translated-docs/README.fr.md) · [हिन्दी](./translated-docs/README.hi.md) · [日本語](./translated-docs/README.ja.md) · [한국어](./translated-docs/README.ko.md) · [简体中文](./translated-docs/README.zh-Hans.md) · [繁體中文](./translated-docs/README.zh-Hant.md)</small>



## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Connecting CursorPace apps](#connecting-cursorpace-apps)
- [Upgrading](#upgrading)
- [API summary](#api-summary)
- [Backup and restore](#backup-and-restore)
- [Development](#development)
- [License](#license)

## Features

- One shared dataset per server; samples from all machines are merged.
- Per-machine Bearer tokens, issued and revoked from the admin web UI.
- Admin UI for devices, usage data with a 60-day chart, sample correction, and backups, with a language selector.
- **Correct Samples** lists detected temporary offsets, highlights those intervals on a usage chart, and can preview and apply a confirmed correction. The dashboard and the Correct Samples tab notify you while an interval still needs review. If the stored values should stay, acknowledge that interval to silence later notifications.
- Import and export of the CursorPace app backup zip and a full server snapshot.
- Single Docker container, SQLite storage, no external services. UI fonts are shipped in the image.

The server never talks to Cursor. Desktop clients fetch usage themselves and
replicate only samples and cycle bounds/history.

> **Security note:** the server speaks plain HTTP and is intended for a trusted
> LAN. TLS is out of scope; put it behind your own reverse proxy if you need it.

## Quick start

Requirements: Docker with the Compose plugin.

The published image is `ghcr.io/wsj-br/cursorpace-syncserver` (version tags plus
`latest`). `production.yml` runs it without a local build, keeps the SQLite
database and session key in a named `/data` volume, and restarts the container
after a host or Docker restart.

1. In the deployment directory on the server, download the Compose file:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. Optionally create `.env` next to it to pin a release and/or change the host
   port:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. Pull and start:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. Open `http://server:7050/login` (or your `SYNC_PORT`) and sign in with the
   default password `cursorpace01`. You must choose a new admin password
   immediately.

## Configuration

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `CURSORPACE_VERSION` | no | `latest` | Production Compose image tag. Pin a release tag for reproducible upgrades. |
| `SYNC_PORT` | no | `7050` | Production Compose host port. |
| `DATA_DIR` | no | `/data` | Holds `sync.db` and the session file `.secret_key`; keep it on a volume. |
| `PORT` | no | `7050` | Container listen port. |

On first boot the server stores a hash of the default admin password and writes
a random session secret to `$DATA_DIR/.secret_key` (mode `0600`) if missing.

The admin header and login screen include a **Language** selector. `?lang=` and
the `cursorpace_lang` cookie choose among the locales in
`app/locales/ui-languages.json`. Push/pull API error text stays in English.

## Connecting CursorPace apps

1. In **Tokens**, create one API token per machine and copy it when it is shown.
2. In each CursorPace app's Settings, set the sync URL to `http://server:7050`
   (use your `SYNC_PORT` if different) and paste that machine's token.

## Upgrading

Set the desired `CURSORPACE_VERSION` in `.env` and run the pull and `up -d`
commands from [Quick start](#quick-start). The named volume keeps `sync.db`,
tokens, samples, cycle data, and the session secret across updates.

## API summary

Base path `/api/v1`. Authenticated routes need `Authorization: Bearer <token>`.

| Method and path | Auth | Description |
|---|---|---|
| `GET /healthz` | none | Returns `{"status": "ok"}`. |
| `POST /api/v1/push` | Bearer | Merges samples and cycle bounds (spec §6.3). Every sample that passes timestamp and decimal validation is stored, including in-cycle rows whose cursor or other percentage went down. Max 50,000 samples per request. |
| `GET /api/v1/pull` | Bearer | Returns the full canonical state (spec §6.4), including values rewritten by an admin correction. |

The full contract is in [`dev/sync-server-implementation-plan.md`](dev/sync-server-implementation-plan.md).

## Backup and restore

The **Backup** page handles two zip kinds:

- **CursorPace app backup**
  - **Export app backup** downloads `cursorpace-backup-<stamp>.zip`
    (`manifest.json`, `settings.json`, `usage-samples.json`).
  - **Import app backup** accepts app-produced zips. By default it replaces usage
    samples and billing-cycle data in one transaction. Select the merge option to
    union samples (first writer wins) and cycle bounds using the same rules as
    push, including keeping within-cycle decreases. API tokens are not changed.
- **Sync server backup**
  - **Export server backup** downloads `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`, `sync.db`, `secret_key`).
  - **Import server backup** replaces the database, API tokens, admin password,
    and session secret. Confirm on the form before submitting.

## Development

Local setup, tests, image builds, and release workflows are documented in
[`dev/DEVEL.md`](dev/DEVEL.md). To rebuild the local image and recreate
`cp-sync`, run `./scripts/rebuild-docker.sh`. Changes are tracked in
[`dev/CHANGELOG.md`](dev/CHANGELOG.md).

## License

Copyright © 2026, Waldemar Scudeller Jr.

Released under the [MIT License](LICENSE).

The admin UI vendors Bricolage Grotesque, IBM Plex Mono, and Source Sans 3 under the SIL Open Font License 1.1. License texts are in `app/static/fonts/`.
