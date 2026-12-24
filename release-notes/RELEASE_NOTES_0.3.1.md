# CursorPace Sync Server 0.3.1 Release Notes

## Highlights

- Push and dataset import keep every sample that passes timestamp and
  decimal validation, including within-cycle rows whose `cursor` or `other`
  percentage went down. Stored dips are no longer deleted.
- The admin UI has a Chart page that plots every Cursor and Other usage
  sample from the last 60 days.
- Admin pages load Bricolage Grotesque, IBM Plex Mono, and Source Sans 3
  from the server, so the UI works on a LAN with no internet access.
- Runtime dependencies are updated, including FastAPI 0.168.4, Starlette
  1.11.2, and uvicorn 0.58.0.

## Why this release matters

The shared dataset now keeps usage decreases that CursorPace actually
reported, so machines that pull after a dip stay aligned with the source
samples. Operators can also review the last 60 days of usage in the admin
UI without leaving the LAN.

## Detailed Changes

See [`dev/CHANGELOG.md`](https://github.com/wsj-br/CursorPace-SyncServer/blob/main/dev/CHANGELOG.md#031---2026-12-24) for the full list of changes in this release.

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
CURSORPACE_VERSION=0.3.1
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
