# CursorPace Sync Server 0.3.2 Release Notes

## Highlights

- The admin UI has a **Correct Samples** page that lists detected temporary
  usage offsets, highlights those intervals on a chart, and lets you preview
  and apply a confirmed correction to stored samples. You can also enter a
  series, time range, and offset by hand.
- **Keep stored values** acknowledges a detected interval so later
  notifications for that window stay silent. While an interval still needs
  review, the dashboard shows a note and the Correct Samples tab shows a
  count pill.
- After a correction, pull returns the rewritten sample values. A later push
  of the old percents for the same timestamp remains a duplicate, so the
  shared dataset keeps the corrected numbers.
- The 60-day usage chart now lives on **Usage data**. `/chart` redirects
  there.
- `./scripts/rebuild-docker.sh` stops the local `cp-sync` container, rebuilds
  the image from this repository, and starts the container again while
  keeping the existing `/data` volume.

## Why this release matters

Operators can correct temporary usage offsets in the shared dataset and
acknowledge intervals that should stay as stored, so machines that pull
afterward receive the intended sample values.

## Detailed Changes

See [`dev/CHANGELOG.md`](https://github.com/wsj-br/CursorPace-SyncServer/blob/main/dev/CHANGELOG.md#032---2026-12-24) for the full list of changes in this release.

---

## Install

Use the production Compose file to run the published image without building
locally:

```bash
curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
  -o cursorpace-syncserver.yml
```

Create `.env` in the same directory to pin this release and optionally change
the host port:

```dotenv
CURSORPACE_VERSION=0.3.2
SYNC_PORT=7050
```

`CURSORPACE_VERSION` defaults to `latest` when omitted. Pull and start the
server:

```bash
docker compose -f cursorpace-syncserver.yml pull
docker compose -f cursorpace-syncserver.yml up -d
docker compose -f cursorpace-syncserver.yml ps
```

The named volume keeps the database, tokens, samples, cycle data, and session
secret across updates. Open `http://server:7050/login` (or the configured
`SYNC_PORT`) and sign in with `cursorpace01`. The first boot requires choosing
a new admin password.

---

## Documentation

- [README](https://github.com/wsj-br/CursorPace-SyncServer/blob/main/README.md) — first run, env vars, API summary, tokens, backup.
- [Development](https://github.com/wsj-br/CursorPace-SyncServer/blob/main/dev/DEVEL.md) — venv, tests, Docker, troubleshooting.

---

## License

MIT © [Waldemar Scudeller Jr.](https://github.com/wsj-br/CursorPace-SyncServer)
