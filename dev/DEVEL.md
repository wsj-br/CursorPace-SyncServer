# Development guide — CursorPace Sync Server

How to go from a clean `git clone` to a running server, tests, and Docker image.

## Prerequisites

- Python 3.12+
- Docker + Docker Compose plugin (for container steps only)
- Normal internet access (PyPI + Docker Hub)

## 1. Clone and set up the virtualenv

```bash
git clone <repo-url> CursorPace-SyncServer
cd CursorPace-SyncServer
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Run the server locally

```bash
./scripts/dev.sh
```

`scripts/dev.sh` uses `$DATA_DIR` and `$PORT` from the environment (or
`.env` / `.env.local`), defaulting to `./data` and `7050`, and enables
uvicorn `--reload`. On startup the console logs the version and build
timestamp. `GET /healthz` is omitted from the access log.

To change the version shown in the UI footer:

```bash
./scripts/version          # current version and build timestamp
./scripts/version 1.2.3
```

Then open `http://127.0.0.1:7050/login` and sign in with `cursorpace01`.
The first login asks you to choose a new admin password.

The admin UI loads Bricolage Grotesque, IBM Plex Mono, and Source Sans 3 from
`app/static/fonts/` via `/static/fonts.css`. After PyPI packages are installed,
the running server does not need internet access.

| Env var | Meaning |
|---|---|
| `DATA_DIR` | Directory holding `sync.db` and `.secret_key` (default `/data`) |
| `PORT` | Listen port (default `7050`) |

To simulate a second machine, create a token per machine under **Tokens** and
use each token as `Authorization: Bearer <token>` against `/api/v1/push` and
`/api/v1/pull`.

## 3. Run the tests

```bash
source .venv/bin/activate
pytest -q
```

What the suite covers:

- `tests/test_merge.py` — timestamp/decimal normalization, cycle-winner and
  history-union rules (spec §6)
- `tests/test_api.py` — 401s, two-machine convergence, idempotent re-push,
  newer-cycle-wins (spec §8, §12)
- `tests/test_backup.py` — app and sync-server zip round-trip, merge vs
  replace import, bad manifest/product rejection (spec §7)

A fast syntax-only check without dependencies:

```bash
python3 -m py_compile app/*.py tests/*.py
```

```bash
./scripts/clean.sh
./scripts/clean.sh --purge-data    # also wipe ./data (sync.db and .secret_key)
./scripts/clean.sh --purge-venv
```

`.env` / `.env.local` are never removed. `--purge-data` only deletes a
`DATA_DIR` that resolves inside the repository.

## 4. Manual web-UI checklist

Automated tests don't cover the UI; verify by hand:

1. An incorrect password on `/login` re-renders with an error.
2. First login with `cursorpace01` redirects to `/change-password`; the rest of
   the UI stays blocked until a new password is saved.
3. **Tokens** → generate → the API token is shown once → paste into a push call.
4. **Machines** shows the device as Active after a push/pull.
5. **Usage data** shows bounds, counts, the last-20 table, and Cursor and
   Other usage for the last 60 days, or an empty chart state when that window
   has no samples. `/chart` redirects here.
6. **Correct Samples** highlights detected intervals on a usage chart. Preview
   a candidate or enter series, start, end, and offset, then confirm **Apply
   correction**. While an interval still needs review, the dashboard shows a
   note and the Correct Samples tab shows a count pill. **Keep stored values**
   silences later notifications for that interval without changing samples.
7. **Backup** → export the app backup zip (expect `manifest.json`,
   `settings.json`, `usage-samples.json`), re-import replace and merge, then
   export/import a sync-server zip (`manifest.json`, `sync.db`, `secret_key`)
   and confirm tokens and samples match the backup.
8. Header and login **Language** selector changes labels on reload; `?lang=`
   sets the `cursorpace_lang` cookie. English (`en`) is the source locale.
   Push/pull API details stay English.

## 5. Build and test the Docker image locally

`docker-compose.yml` is the local development example. Build the image from
the working tree and start the container:

```bash
docker compose up --build -d
docker compose logs -f sync
```

To rebuild from the working tree and put `cp-sync` back on the new image:

```bash
./scripts/rebuild-docker.sh
```

The script stops `cp-sync` if it is running, builds the image from this
repository, deletes the previous image, and starts the container again.
Existing `/data` mounts are kept. Use `--dry-run` to print the steps, or
`--no-cache` to rebuild without the Docker layer cache.

Check that the container is up and the healthcheck passes:

```bash
curl http://127.0.0.1:7050/healthz   # {"status":"ok"}
docker inspect --format='{{json .State.Health.Status}}' cp-sync
```

Stop and remove the container:

```bash
docker compose down
```

## 6. Publish a release

Before preparing a new release, run `./scripts/upgrade-deps` to refresh the
`requirements.txt` pins before tagging. Use `--dry-run` to preview changes:

```bash
./scripts/upgrade-deps --dry-run          # every pin to current PyPI
./scripts/upgrade-deps --alerts --dry-run # only open Dependabot alerts
./scripts/upgrade-deps --alerts           # apply alert upgrades, then pytest
./scripts/upgrade-deps                    # apply every pin upgrade, then pytest
./scripts/upgrade-deps anyio --set anyio==4.14.2
```

`--alerts` queries GitHub via `gh`. `--set name==version` skips PyPI for that
package. The script writes Unreleased changelog bullets and reverts the pin
files if pytest fails.

1. Set `VERSION` in `app/version.py` with `./scripts/version x.y.z` and commit it.
2. Follow `dev/release-new-version-prompt.md` to write
   `release-notes/RELEASE_NOTES_<version>.md` and move changelog bullets.
3. Commit those files on a clean tree.
4. Run `./scripts/release.sh` (or `--dry-run` first). It tags `v<version>` at HEAD
   and pushes the tag; `.github/workflows/release.yml` then runs tests, publishes
   `ghcr.io/<owner>/<repo>:<version>` (and `latest`) to GHCR, and creates the
   GitHub Release from the notes file.

Re-running `./scripts/release.sh` for the same version deletes the existing
GitHub release and tag, then retags HEAD.


## Troubleshooting

- `No module named pip` on minimal Ubuntu images: `apt-get install -y python3-venv python3-pip`,
  or create the venv with `python3 -m venv --without-pip` and bootstrap via
  `https://bootstrap.pypa.io/get-pip.py`.
- `401 {"detail": "Invalid or missing API token"}`: wrong/revoked token or
  missing `Authorization: Bearer` header. Tokens are `sha256`-hashed at rest;
  revocation takes effect immediately.
- Sessions lost on restart: `$DATA_DIR/.secret_key` was deleted. A new key is
  created on the next boot and existing admin cookies no longer verify.
- `curl` of `/` returns 303: expected — unauthenticated browsers
  redirect to `/login`.
