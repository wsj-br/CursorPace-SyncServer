# CursorPace Sync Server 0.3.0 Release Notes

## Highlights

- The admin UI is translated. The header and the login page include a
  Language selector. `?lang=` and the `cursorpace_lang` cookie select the
  locale. Catalogs ship for English, Portuguese (Brazil), German, Spanish,
  French, Hindi, Japanese, Korean, and Chinese (Simplified and Traditional).
  The selector uses the dark navigation colors. Push and pull API errors stay
  in English.
- Admin pages use complete sentences and ordinary terms (`Sign in`,
  `API token`, `usage sample`, `billing cycle`).
- Runtime dependencies are updated, including Starlette 1.10.0 for the
  `FileResponse` range-header fix and FastAPI 0.162.0.
- The release workflow captures `imagetools inspect` output before parsing
  the image digest, so the publish job no longer fails under `pipefail`.

## Why this release matters

Operators can use the admin UI in their language, and the published image
includes current FastAPI plus the Starlette range-header fix.

## Detailed Changes

See [`dev/CHANGELOG.md`](https://github.com/wsj-br/CursorPace-SyncServer/blob/main/dev/CHANGELOG.md#030---2026-11-04) for the full list of changes in this release.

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
CURSORPACE_VERSION=0.3.0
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
