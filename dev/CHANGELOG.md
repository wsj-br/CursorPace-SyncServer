# Changelog

All notable changes to CursorPace Sync Server will be documented in this file.

Use conventional types (**Added**, **Changed**, **Fixed**, **Removed**), a short **scope** (API, merge, admin UI, Docker, or other subsystem), and a clear description.

Add new entries in the `## [Unreleased]` section. When releasing, move those entries to `## [x.y.z] - YYYY-MM-DD` using `dev/release-new-version-prompt.md`.

## [Unreleased]

## [0.3.2] - 2026-12-24

- **Added**: docker - `scripts/rebuild-docker.sh` stops `cp-sync`, rebuilds the image from this repository, deletes the previous image, and starts the container again while keeping the existing `/data` volume.
- **Added**: web - Usage data can preview and apply a confirmed offset correction to stored samples. Detected temporary jumps are listed, and a manual series, time range, and offset can be previewed before writing.
- **Changed**: api - pull still returns the canonical sample values after an admin correction; a later push of the old percents for the same timestamp remains a duplicate.
- **Changed**: web - The 60-day usage chart lives on **Usage data**. `/chart` redirects there.
- **Added**: web - **Correct Samples** (`/correct`) holds the correction form and a chart that highlights detected intervals. A tab pill and a dashboard note appear while an interval still needs review. The correction chart zooms to the plotted samples so those intervals stay readable.
- **Added**: web - **Keep stored values** acknowledges a detected interval and silences later notifications for that window. The choice is stored in `meta.correction_acks`.
- **Changed**: web - The Correct Samples tab count is a red pill with white text.

## [0.3.1] - 2026-12-24

- **Changed**: web - Serve Bricolage Grotesque, IBM Plex Mono, and Source Sans 3 from `/static/fonts` so the admin UI does not need Google Fonts or any other internet connection.
- **Added**: web - `/chart` plots every Cursor and Other usage sample from the last 60 days with vendored Chart.js.
- **Changed**: deps - `fastapi` 0.162.0 to 0.168.4.
- **Changed**: deps - `starlette` 1.10.0 to 1.11.2.
- **Changed**: deps - `uvicorn` 0.54.0 to 0.58.0.
- **Changed**: deps - `httpx` 0.28.1 to 0.29.0.
- **Changed**: deps - `httpx2` 2.16.0 to 2.18.2.
- **Changed**: deps - `python-multipart` 0.0.33 to 0.0.37.
- **Removed**: merge - stop dropping within-cycle samples whose `cursor` or `other` go backwards, and stop deleting stored dips on push and backup import.

## [0.3.0] - 2026-11-04

- **Security**: deps - pin `starlette` 1.10.0. The environment had unpinned 0.47.3, which still referenced deprecated `anyio.abc.BlockingPortal` and predates the `FileResponse` range-header fix.
- **Changed**: deps - pin `httpx2` 2.16.0 so Starlette's test client does not warn about plain `httpx`.
- **Changed**: web - Reword admin UI copy into complete sentences and usual terms (`Sign in`, `API token`, `usage sample`, `billing cycle`) so the strings translate without split phrases or jargon.
- **Added**: web - Translate the admin UI with `t()` catalogs in `app/locales/` and a language selector in the header and on login (`?lang=` / `cursorpace_lang` cookie).
- **Fixed**: web - Header language `<select>` uses the dark nav colors instead of a light native control fill.
- **Changed**: deps - `fastapi` 0.141.1 to 0.162.0.
- **Changed**: deps - `pytest` 9.1.1 to 9.2.0.
- **Changed**: deps - `python-multipart` 0.0.32 to 0.0.33.
- **Changed**: deps - `anyio` 4.15.1 to 4.16.0.
- **Fixed**: docker - Capture `imagetools inspect` output before parsing the digest so the release job does not exit 255 under `pipefail`.

## [0.2.2] - 2026-09-26

- **Changed**: scripts - Renamed `scripts/set-version` to `scripts/version`.
- **Added**: web - Startup log line with version and build timestamp.
- **Changed**: web - Omit `GET /healthz` from the uvicorn access log.
- **Changed**: docker - Release workflow builds `linux/amd64` and `linux/arm64` on native GitHub-hosted runners instead of QEMU.
- **Changed**: deps - `uvicorn` 0.53.0 to 0.54.0.

## [0.2.1] - 2026-09-26

- **Changed**: merge - drop within-cycle samples whose `cursor` or `other` go backwards, and purge stored dips on push and backup import.

## [0.2.0] - 2026-09-20

- **Added**: backup - Sync server zip export/import (`sync.db` + session secret).
- **Added**: backup - Optional merge when importing a CursorPace app zip.

## [0.1.1] - 2026-09-19

- **Added**: docker - `production.yml` runs the published GHCR image with a persistent production volume and restart policy.
- **Changed**: deps - `fastapi` 0.116.1 to 0.141.1.
- **Changed**: deps - `uvicorn` 0.35.0 to 0.53.0.
- **Changed**: deps - `aiosqlite` 0.20.0 to 0.22.1.
- **Changed**: deps - `pytest` 9.0.3 to 9.1.1.
- **Changed**: deps - `python-multipart` 0.0.31 to 0.0.32.
- **Security**: deps - `anyio` 4.9.0 to 4.15.1.
- **Added**: docker - Release workflow publishes `ghcr.io/wsj-br/cursorpace-syncserver` and creates the GitHub Release from `./scripts/release.sh`.
- **Added**: scripts - `scripts/clean.sh` removes Python caches, pytest leftovers, and optional local `data/` / `.venv`.
- **Added**: scripts - `scripts/upgrade-deps` bumps pinned `requirements.txt` versions from PyPI or open Dependabot alerts.
- **Changed**: deps - `pytest` 8.4.1 to 9.0.3.
- **Security**: deps - `python-multipart` 0.0.20 to 0.0.31.
- **Added**: api - `POST /api/v1/push` and `GET /api/v1/pull` merge samples and cycle bounds; `GET /healthz` is unauthenticated.
- **Added**: merge - Canonical UTC timestamps, decimal percentages, first-writer sample union, newest active cycle, and history union by start date.
- **Added**: backup - Export/import of the CursorPace zip (`manifest.json`, `settings.json`, `usage-samples.json`).
- **Added**: tokens - Admin UI to generate and revoke per-machine Bearer tokens.
- **Added**: web - Dashboard, machines, data, and backup pages on a signed session cookie.
- **Added**: docker - Image and Compose service on port `7050` with a `/data` volume for `sync.db`.
- **Added**: config - `.envrc` loads `.env` and `.env.local`; gitignore covers venv, data, secrets, and database files.
- **Added**: web - Relative timestamps, cycle display helpers, and last-N sample views on the data page.
- **Changed**: auth - First login with default password `cursorpace01` must set a new admin password before the rest of the UI.
- **Removed**: docker - `ADMIN_PASSWORD` environment variable from Compose and README.
