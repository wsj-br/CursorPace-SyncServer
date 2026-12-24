"""FastAPI app: route wiring, startup (migrate + seed admin)."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import aiosqlite
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from uvicorn.logging import AccessFormatter, DefaultFormatter

from . import backup as backup_mod
from . import db as db_mod
from . import ui as ui_mod
from .i18n import (
    get_direction,
    get_locale,
    get_ui_languages,
    reset_locale,
    set_locale,
    t,
)
from .auth import (
    DEFAULT_ADMIN_PASSWORD,
    SESSION_COOKIE,
    create_session_value,
    generate_token,
    hash_admin_password,
    hash_token,
    is_default_admin_password,
    load_session,
    validate_new_admin_password,
    verify_admin_password,
)
from .config import (
    Settings,
    ensure_data_dir,
    get_settings,
    load_or_create_secret_key,
    write_secret_key,
)
from .correct import (
    CORRECTION_ACKS_KEY,
    detect_offset_candidates,
    find_candidate,
    parse_correction_acks,
    pending_candidates,
    preview_correction,
    serialize_correction_acks,
)
from .merge import (
    CANONICAL_FORMAT,
    normalize_decimal,
    normalize_timestamp,
    pick_active_cycle,
    pick_cycle_start_utc,
    union_cycle_history,
    utc_now_canonical,
)
from .version import load_release_info

HERE = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=str(HERE / "templates"))
TEMPLATES.env.filters["utc_display"] = ui_mod.format_utc_display
TEMPLATES.env.filters["utc_iso"] = ui_mod.format_utc_iso
TEMPLATES.env.filters["relative"] = ui_mod.format_relative
TEMPLATES.env.filters["cycle_display"] = ui_mod.format_cycle_display
TEMPLATES.env.filters["status_mod"] = ui_mod.status_modifier
TEMPLATES.env.filters["intfmt"] = ui_mod.format_int

INVALID_TOKEN_DETAIL = "Invalid or missing API token"
LANG_COOKIE = "cursorpace_lang"
SOURCE_LOCALE = "en"
CHART_WINDOW_DAYS = 60
_CONSOLE_TIME_FMT = "%H:%M:%S"
_WARNED_LOCALES: set[str] = set()
_UVICORN_DEFAULT_FMT = "%(levelprefix)s %(asctime)s %(message)s"
_UVICORN_ACCESS_FMT = (
    '%(levelprefix)s %(asctime)s %(client_addr)s - "%(request_line)s" %(status_code)s'
)
_UVICORN_ERROR = logging.getLogger("uvicorn.error")
_UVICORN_ACCESS = logging.getLogger("uvicorn.access")


class HealthzAccessFilter(logging.Filter):
    """Drop Docker/Compose healthcheck noise from the uvicorn access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple) or len(args) < 3:
            return True
        full_path = args[2]
        if not isinstance(full_path, str):
            return True
        return full_path.split("?", 1)[0] != "/healthz"


# ---------------------------------------------------------------------------
# Pydantic models (API shape, spec 8.1)
# ---------------------------------------------------------------------------


class SampleIn(BaseModel):
    ts: Any
    cursor: Any
    other: Any


class ActiveCycleIn(BaseModel):
    cycle_start: str
    next_renewal: str


class PushIn(BaseModel):
    machine_name: str = Field(min_length=1, max_length=64)
    cycle_start_utc: str | None = None
    active_cycle: ActiveCycleIn | None = None
    cycle_history: list[ActiveCycleIn] = Field(default_factory=list)
    samples: list[SampleIn] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def enable_console_timestamps() -> None:
    """Add a local HH:MM:SS prefix to uvicorn error and access logs."""
    replacements: dict[str, tuple[type[logging.Formatter], str]] = {
        "uvicorn": (DefaultFormatter, _UVICORN_DEFAULT_FMT),
        "uvicorn.error": (DefaultFormatter, _UVICORN_DEFAULT_FMT),
        "uvicorn.access": (AccessFormatter, _UVICORN_ACCESS_FMT),
    }
    for name, (formatter_cls, fmt) in replacements.items():
        uv_logger = logging.getLogger(name)
        for handler in uv_logger.handlers:
            use_colors = getattr(handler.formatter, "use_colors", None)
            handler.setFormatter(
                formatter_cls(fmt=fmt, datefmt=_CONSOLE_TIME_FMT, use_colors=use_colors)
            )
    if not any(isinstance(item, HealthzAccessFilter) for item in _UVICORN_ACCESS.filters):
        _UVICORN_ACCESS.addFilter(HealthzAccessFilter())


def presence_status(last_seen_utc: str | None, now: datetime | None = None) -> str:
    if not last_seen_utc:
        return ui_mod.STATUS_NEVER
    try:
        text = last_seen_utc.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        seen = datetime.fromisoformat(text)
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
    except ValueError:
        return ui_mod.STATUS_STALE
    now = now or datetime.now(timezone.utc)
    delta = (now - seen).total_seconds()
    if delta < 0:
        return ui_mod.STATUS_ACTIVE
    if delta <= 15 * 60:
        return ui_mod.STATUS_ACTIVE
    if delta <= 24 * 3600:
        return ui_mod.STATUS_RECENT
    return ui_mod.STATUS_STALE


def resolve_ui_locale(
    requested: str | None,
    *,
    available: list[dict[str, Any]] | None = None,
) -> str | None:
    if requested is None:
        return None
    needle = requested.strip().replace("_", "-")
    if not needle:
        return None
    rows = available if available is not None else get_ui_languages()
    codes = [str(row.get("code", "")) for row in rows if row.get("code")]
    if not codes:
        if needle.lower() == SOURCE_LOCALE.lower():
            return SOURCE_LOCALE
        return None
    exact = {code.lower(): code for code in codes}
    hit = exact.get(needle.lower())
    if hit is not None:
        return hit
    subtag = needle.split("-", 1)[0].lower()
    matches = [code for code in codes if code.split("-", 1)[0].lower() == subtag]
    if len(matches) == 1:
        return matches[0]
    return None


def _warn_unavailable_locale(code: str) -> None:
    if code in _WARNED_LOCALES:
        return
    _WARNED_LOCALES.add(code)
    _UVICORN_ERROR.warning(
        "Unknown UI language %s; using %s", code, SOURCE_LOCALE
    )


def _accept_language_codes(header: str | None) -> list[str]:
    if not header:
        return []
    codes: list[str] = []
    for part in header.split(","):
        code = part.split(";", 1)[0].strip()
        if code:
            codes.append(code)
    return codes


def choose_request_locale(request: Request) -> str:
    explicit = request.query_params.get("lang")
    if explicit is not None:
        matched = resolve_ui_locale(explicit)
        if matched:
            return matched
        _warn_unavailable_locale(explicit)
        return SOURCE_LOCALE
    stored = request.cookies.get(LANG_COOKIE)
    if stored:
        matched = resolve_ui_locale(stored)
        if matched:
            return matched
        _warn_unavailable_locale(stored)
        return SOURCE_LOCALE
    for code in _accept_language_codes(request.headers.get("accept-language")):
        matched = resolve_ui_locale(code)
        if matched:
            return matched
    return SOURCE_LOCALE


def _local_valid(value: str) -> bool:
    try:
        datetime.fromisoformat(value.strip().removesuffix("Z"))
    except ValueError:
        return False
    return True


def _open_db(settings: Settings) -> aiosqlite.Connection:
    # NOTE: aiosqlite connections must be awaited exactly once (the worker
    # thread cannot be started twice), so this returns the un-awaited
    # connection for use as `async with _open_db(...) as conn:`.
    return aiosqlite.connect(str(db_mod.db_path_for(settings.data_dir)))


async def _read_cycle_state(
    conn: aiosqlite.Connection,
) -> tuple[str | None, dict[str, str] | None, list[dict[str, str]]]:
    raw_start = await db_mod.get_meta(conn, "cycle_start_utc")
    raw_active = await db_mod.get_meta(conn, "active_cycle")
    raw_history = await db_mod.get_meta(conn, "cycle_history")
    active = json.loads(raw_active) if raw_active else None
    history = json.loads(raw_history) if raw_history else []
    return raw_start, active, history if isinstance(history, list) else []


async def _merge_samples(
    conn: aiosqlite.Connection,
    incoming: list[tuple[str, str, str, str]],
) -> tuple[int, int]:
    """Union samples by canonical ts; first writer wins.

    ``duplicates`` counts timestamp clashes only. Incoming rows that pass
    timestamp and decimal validation are stored even when ``cursor`` or
    ``other`` is lower than an earlier sample.
    """
    return await db_mod.insert_samples_ignore(conn, incoming)


def _session(request: Request) -> dict | None:
    settings: Settings = request.app.state.settings
    return load_session(settings.secret_key, request.cookies.get(SESSION_COOKIE))


def _admin_gate(
    request: Request, *, allow_setup: bool = False
) -> RedirectResponse | None:
    session = _session(request)
    if session is None:
        return RedirectResponse("/login", status_code=303)
    if session.get("must_change") and not allow_setup:
        return RedirectResponse("/change-password", status_code=303)
    return None


def _signed_redirect(
    path: str, secret_key: str, *, must_change: bool = False
) -> RedirectResponse:
    resp = RedirectResponse(path, status_code=303)
    resp.set_cookie(
        SESSION_COOKIE,
        create_session_value(secret_key, must_change=must_change),
        httponly=True,
        samesite="lax",
    )
    return resp


def _html(
    request: Request,
    template_name: str,
    active_page: str,
    status_code: int = 200,
    **context: Any,
) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request,
        template_name,
        {
            "active_page": active_page,
            "correction_alert_count": getattr(
                request.state, "correction_alert_count", 0
            ),
            **context,
        },
        status_code=status_code,
    )


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


def _apply_release_globals() -> None:
    info = load_release_info()
    TEMPLATES.env.globals["app_version"] = info.version
    TEMPLATES.env.globals["build_timestamp"] = info.build_timestamp
    TEMPLATES.env.globals["github_url"] = info.github_url
    TEMPLATES.env.globals["license_url"] = info.license_url
    TEMPLATES.env.globals["copyright"] = info.copyright
    TEMPLATES.env.globals["t"] = t
    TEMPLATES.env.globals["get_ui_languages"] = get_ui_languages
    TEMPLATES.env.globals["get_locale"] = get_locale
    TEMPLATES.env.globals["get_direction"] = get_direction
    TEMPLATES.env.globals["presence_label"] = ui_mod.presence_label
    TEMPLATES.env.globals["js_ui_strings"] = ui_mod.js_ui_strings


def create_app(settings: Settings | None = None) -> FastAPI:
    enable_console_timestamps()
    _apply_release_globals()
    resolved = settings or get_settings()
    release = load_release_info()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_data_dir(resolved.data_dir)
        settings = resolved
        if not settings.secret_key:
            settings = replace(
                settings,
                secret_key=load_or_create_secret_key(settings.data_dir),
            )
        app.state.settings = settings
        await db_mod.init_db(db_mod.db_path_for(settings.data_dir))
        # Seed the default admin hash if none is stored yet.
        async with _open_db(settings) as conn:
            existing = await db_mod.get_meta(conn, "admin_hash")
            if not existing:
                await db_mod.set_meta(
                    conn, "admin_hash", hash_admin_password(DEFAULT_ADMIN_PASSWORD)
                )
                await conn.commit()
        _UVICORN_ERROR.info("--------------------------------")
        _UVICORN_ERROR.info(
            "CursorPace Sync Server version %s, built %s",
            release.version,
            release.build_timestamp,
        )
        _UVICORN_ERROR.info("--------------------------------")
        yield

    app = FastAPI(
        title="CursorPace Sync Server",
        version=release.version,
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    @app.middleware("http")
    async def ui_locale_middleware(request: Request, call_next):
        locale = choose_request_locale(request)
        token = set_locale(locale)
        try:
            response = await call_next(request)
        finally:
            reset_locale(token)
        explicit = request.query_params.get("lang")
        if explicit is not None and not request.url.path.startswith("/static"):
            matched = resolve_ui_locale(explicit) or SOURCE_LOCALE
            response.set_cookie(
                LANG_COOKIE,
                matched,
                max_age=60 * 60 * 24 * 365,
                samesite="lax",
                path="/",
            )
        return response

    @app.middleware("http")
    async def correction_alert_middleware(request: Request, call_next):
        request.state.correction_alert_count = 0
        path = request.url.path
        if (
            request.method in ("GET", "POST")
            and not path.startswith("/static")
            and not path.startswith("/api/")
            and path not in {"/healthz", "/login", "/change-password"}
        ):
            session = None
            try:
                session = _session(request)
            except Exception:
                session = None
            if session and not session.get("must_change"):
                try:
                    request.state.correction_alert_count = (
                        await _pending_correction_count()
                    )
                except Exception:
                    request.state.correction_alert_count = 0
        return await call_next(request)

    # -- health ----------------------------------------------------------
    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # -- API auth dependency ---------------------------------------------
    async def current_device(
        authorization: str | None = Header(default=None),
    ) -> db_mod.Device:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL)
        raw = authorization.removeprefix("Bearer ").strip()
        if not raw:
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL)
        token_hash = hash_token(raw)
        async with _open_db(resolved) as conn:
            device = await db_mod.get_device_by_token_hash(conn, token_hash)
        if device is None:
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL)
        return device

    # -- push -------------------------------------------------------------
    @app.post("/api/v1/push")
    async def push(body: PushIn, device: db_mod.Device = Depends(current_device)):
        if not body.machine_name.strip():
            raise HTTPException(status_code=422, detail="machine_name required")
        if len(body.samples) > 50_000:
            raise HTTPException(status_code=413, detail="Too many samples (max 50000)")

        # Normalize / validate inputs with 400s naming the index.
        normalized: list[tuple[str, str, str]] = []
        for i, s in enumerate(body.samples):
            if s.ts is None or s.cursor is None or s.other is None:
                raise HTTPException(
                    status_code=400, detail=f"samples[{i}]: missing field"
                )
            try:
                ts = normalize_timestamp(str(s.ts))
            except ValueError:
                raise HTTPException(
                    status_code=400, detail=f"samples[{i}]: invalid ts"
                )
            try:
                cursor = normalize_decimal(s.cursor)
                other = normalize_decimal(s.other)
            except ValueError:
                raise HTTPException(
                    status_code=400, detail=f"samples[{i}]: invalid decimal"
                )
            normalized.append((ts, cursor, other))

        pushed_start: str | None = None
        if body.cycle_start_utc is not None:
            try:
                pushed_start = normalize_timestamp(body.cycle_start_utc)
            except ValueError:
                raise HTTPException(
                    status_code=400, detail="invalid cycle_start_utc"
                )

        pushed_active: dict[str, str] | None = None
        if body.active_cycle is not None:
            if not _local_valid(
                body.active_cycle.cycle_start
            ) or not _local_valid(body.active_cycle.next_renewal):
                raise HTTPException(
                    status_code=400, detail="invalid active_cycle datetime"
                )
            pushed_active = {
                "cycle_start": body.active_cycle.cycle_start,
                "next_renewal": body.active_cycle.next_renewal,
            }
        pushed_history: list[dict[str, str]] = []
        for i, h in enumerate(body.cycle_history):
            if not _local_valid(h.cycle_start) or not _local_valid(h.next_renewal):
                raise HTTPException(
                    status_code=400, detail=f"cycle_history[{i}]: invalid datetime"
                )
            pushed_history.append(
                {"cycle_start": h.cycle_start, "next_renewal": h.next_renewal}
            )

        now = utc_now_canonical()
        async with _open_db(resolved) as conn:
            stored_start, stored_active, stored_history = await _read_cycle_state(conn)
            merged_start = pick_cycle_start_utc(stored_start, pushed_start)
            merged_active = pick_active_cycle(stored_active, pushed_active)
            merged_history = union_cycle_history(stored_history, pushed_history)

            accepted, duplicates = await _merge_samples(
                conn,
                [
                    (ts, cursor, other, body.machine_name)
                    for ts, cursor, other in normalized
                ],
            )
            if merged_start is not None:
                await db_mod.set_meta(conn, "cycle_start_utc", merged_start)
            if merged_active is not None:
                await db_mod.set_meta(conn, "active_cycle", json.dumps(merged_active))
            await db_mod.set_meta(
                conn, "cycle_history", json.dumps(merged_history)
            )
            total = await db_mod.count_samples(conn)
            await db_mod.update_device_seen(
                conn,
                device_id=device.id,
                name=body.machine_name,
                last_seen_utc=now,
                last_sample_count=total,
                last_push_count=len(normalized),
            )
            await conn.commit()

        return {
            "accepted": accepted,
            "duplicates": duplicates,
            "total_samples": total,
            "server_time": now,
        }

    # -- pull -------------------------------------------------------------
    @app.get("/api/v1/pull")
    async def pull(device: db_mod.Device = Depends(current_device)):
        now = utc_now_canonical()
        async with _open_db(resolved) as conn:
            stored_start, stored_active, stored_history = await _read_cycle_state(conn)
            samples = await db_mod.get_all_samples(conn)
            total = len(samples)
            await db_mod.update_device_seen(
                conn,
                device_id=device.id,
                last_seen_utc=now,
                last_sample_count=total,
            )
            await conn.commit()
        return {
            "cycle_start_utc": stored_start,
            "active_cycle": stored_active,
            "cycle_history": stored_history,
            "samples": samples,
            "server_time": now,
        }

    # -- web UI -----------------------------------------------------------
    def _device_rows(devices: list[db_mod.Device]) -> list[dict[str, Any]]:
        rows = []
        for d in devices:
            rows.append(
                {
                    "id": d.id,
                    "name": d.name,
                    "token_prefix": d.token_prefix,
                    "created_utc": d.created_utc,
                    "last_seen_utc": d.last_seen_utc,
                    "status": presence_status(d.last_seen_utc),
                    "last_sample_count": d.last_sample_count,
                    "last_push_count": d.last_push_count,
                }
            )
        return rows

    async def _using_default_password() -> bool:
        async with _open_db(resolved) as conn:
            stored = await db_mod.get_meta(conn, "admin_hash")
        return stored is not None and verify_admin_password(
            DEFAULT_ADMIN_PASSWORD, stored
        )

    def _login_page(
        request: Request,
        *,
        error: str | None = None,
        using_default: bool,
        status_code: int = 200,
    ) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "login.html",
            {"error": error, "using_default": using_default},
            status_code=status_code,
        )

    @app.get("/login", response_class=HTMLResponse)
    async def login_get(request: Request):
        return _login_page(
            request, using_default=await _using_default_password()
        )

    @app.post("/login", response_class=HTMLResponse)
    async def login_post(request: Request, password: str = Form(default="")):
        async with _open_db(resolved) as conn:
            stored = await db_mod.get_meta(conn, "admin_hash")
        ok = stored is not None and verify_admin_password(password, stored)
        using_default = stored is not None and verify_admin_password(
            DEFAULT_ADMIN_PASSWORD, stored
        )
        if not ok:
            return _login_page(
                request, error=t("Incorrect password."), using_default=using_default
            )
        must_change = is_default_admin_password(password)
        target = "/change-password" if must_change else "/"
        settings: Settings = request.app.state.settings
        return _signed_redirect(
            target, settings.secret_key, must_change=must_change
        )

    @app.get("/change-password", response_class=HTMLResponse)
    async def change_password_get(request: Request):
        gate = _admin_gate(request, allow_setup=True)
        if gate:
            return gate
        session = _session(request)
        if not session or not session.get("must_change"):
            return RedirectResponse("/", status_code=303)
        return TEMPLATES.TemplateResponse(
            request, "change_password.html", {"error": None}
        )

    @app.post("/change-password", response_class=HTMLResponse)
    async def change_password_post(
        request: Request,
        password: str = Form(default=""),
        confirm: str = Form(default=""),
    ):
        gate = _admin_gate(request, allow_setup=True)
        if gate:
            return gate
        session = _session(request)
        if not session or not session.get("must_change"):
            return RedirectResponse("/", status_code=303)
        error = validate_new_admin_password(password, confirm)
        if error:
            return TEMPLATES.TemplateResponse(
                request,
                "change_password.html",
                {"error": error},
                status_code=200,
            )
        async with _open_db(resolved) as conn:
            await db_mod.set_meta(
                conn, "admin_hash", hash_admin_password(password)
            )
            await conn.commit()
        settings: Settings = request.app.state.settings
        return _signed_redirect("/", settings.secret_key, must_change=False)

    @app.post("/logout")
    async def logout():
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            devices = await db_mod.list_devices(conn)
            stored_start, stored_active, stored_history = await _read_cycle_state(conn)
            total = await db_mod.count_samples(conn)
            earliest, latest = await db_mod.sample_bounds(conn)
        last_activity = None
        seen_times = [d.last_seen_utc for d in devices if d.last_seen_utc]
        if seen_times:
            last_activity = max(seen_times)
        rows = _device_rows(devices)
        active_count = sum(1 for r in rows if r["status"] == ui_mod.STATUS_ACTIVE)
        return _html(
            request,
            "dashboard.html",
            "dashboard",
            device_count=len(devices),
            total_samples=total,
            active_cycle=stored_active,
            cycle_start_utc=stored_start,
            last_activity=last_activity,
            history_count=len(stored_history),
            active_count=active_count,
            earliest=earliest,
            latest=latest,
        )

    @app.get("/tokens", response_class=HTMLResponse)
    async def tokens_get(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            devices = await db_mod.list_devices(conn)
        return _html(
            request,
            "tokens.html",
            "tokens",
            devices=_device_rows(devices),
            error=None,
            name="",
        )

    @app.post("/tokens", response_class=HTMLResponse)
    async def tokens_post(request: Request, name: str = Form(default="")):
        gate = _admin_gate(request)
        if gate:
            return gate
        clean = name.strip()
        if not clean or len(clean) > 64:
            async with _open_db(resolved) as conn:
                devices = await db_mod.list_devices(conn)
            return _html(
                request,
                "tokens.html",
                "tokens",
                status_code=200,
                devices=_device_rows(devices),
                error=t("Enter a machine name from 1 to 64 characters."),
                name=name,
            )
        raw, token_hash, prefix = generate_token()
        now = utc_now_canonical()
        async with _open_db(resolved) as conn:
            new_id = await db_mod.create_device(
                conn,
                name=clean,
                token_hash=token_hash,
                token_prefix=prefix,
                created_utc=now,
            )
            await conn.commit()
        return _html(
            request,
            "token_created.html",
            "tokens",
            raw_token=raw,
            device_name=clean,
            device_id=new_id,
        )

    @app.post("/tokens/{device_id}/delete")
    async def tokens_delete(request: Request, device_id: int):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            await db_mod.delete_device(conn, device_id)
            await conn.commit()
        return RedirectResponse("/tokens", status_code=303)

    @app.get("/machines", response_class=HTMLResponse)
    async def machines(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            devices = await db_mod.list_devices(conn)
        return _html(
            request,
            "machines.html",
            "machines",
            devices=_device_rows(devices),
        )

    def _chart_window() -> tuple[datetime, datetime, str]:
        now = datetime.now(timezone.utc)
        since = now - timedelta(days=CHART_WINDOW_DAYS)
        return now, since, since.strftime(CANONICAL_FORMAT)

    async def _load_correction_state(
        conn: aiosqlite.Connection,
    ) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[str]]:
        samples = await db_mod.get_all_samples(conn)
        acked = parse_correction_acks(
            await db_mod.get_meta(conn, CORRECTION_ACKS_KEY)
        )
        candidates = detect_offset_candidates(samples)
        return samples, candidates, acked

    async def _pending_correction_count() -> int:
        async with _open_db(resolved) as conn:
            _samples, candidates, acked = await _load_correction_state(conn)
        return len(pending_candidates(candidates, acked))

    def _annotate_candidates(
        candidates: list[dict[str, Any]], acked: list[str]
    ) -> list[dict[str, Any]]:
        acked_ids = set(acked)
        rows = []
        for candidate in candidates:
            row = dict(candidate)
            row["acknowledged"] = candidate["id"] in acked_ids
            rows.append(row)
        return rows

    def _correction_chart_window(
        samples: list[dict[str, str]],
        candidates: list[dict[str, Any]],
        preview_start: str | None,
    ) -> tuple[list[dict[str, str]], datetime, datetime]:
        now, since, _since_utc = _chart_window()
        for candidate in candidates:
            pre = ui_mod.parse_utc_instant(str(candidate.get("pre_ts") or ""))
            if pre is not None and pre < since:
                since = pre
        if preview_start:
            try:
                start = ui_mod.parse_utc_instant(normalize_timestamp(preview_start))
            except ValueError:
                start = ui_mod.parse_utc_instant(preview_start)
            if start is not None and start < since:
                since = start
        since_utc = since.strftime(CANONICAL_FORMAT)
        window = [sample for sample in samples if sample["ts"] >= since_utc]
        if not window and samples:
            window = samples
        until = now
        if window:
            first = ui_mod.parse_utc_instant(window[0]["ts"])
            last = ui_mod.parse_utc_instant(window[-1]["ts"])
            pad = timedelta(hours=12)
            if first is not None:
                since = first - pad
            if last is not None:
                until = last + pad
        return window, since, until

    def _chart_focus(
        *,
        series: str | None,
        start: str | None,
        end: str | None,
        offset: str | None,
    ) -> dict[str, str] | None:
        if not series or not start or not end or not offset:
            return None
        return {
            "series": series,
            "start_ts": start,
            "end_ts": end,
            "offset": offset,
            "acknowledged": False,
        }

    async def _data_page(
        request: Request,
        *,
        message: str | None = None,
        error: str | None = None,
    ) -> HTMLResponse:
        now, since, since_utc = _chart_window()
        async with _open_db(resolved) as conn:
            _, stored_active, stored_history = await _read_cycle_state(conn)
            sample_count = await db_mod.count_samples(conn)
            earliest, latest = await db_mod.sample_bounds(conn)
            recent = await db_mod.get_recent_samples(conn, 20)
            chart_samples = await db_mod.get_samples_since(conn, since_utc)
        return _html(
            request,
            "data.html",
            "data",
            active_cycle=stored_active,
            history_count=len(stored_history),
            history=stored_history,
            sample_count=sample_count,
            earliest=earliest,
            latest=latest,
            recent=recent,
            chart_samples=chart_samples,
            chart_days=CHART_WINDOW_DAYS,
            chart_since_ms=int(since.timestamp() * 1000),
            chart_until_ms=int(now.timestamp() * 1000),
            message=message,
            error=error,
        )

    async def _correct_page(
        request: Request,
        *,
        message: str | None = None,
        error: str | None = None,
        preview_rows: list[dict[str, str]] | None = None,
        preview_series: str | None = None,
        preview_start: str | None = None,
        preview_end: str | None = None,
        preview_offset: str | None = None,
    ) -> HTMLResponse:
        async with _open_db(resolved) as conn:
            samples, candidates, acked = await _load_correction_state(conn)
        annotated = _annotate_candidates(candidates, acked)
        chart_samples, since, until = _correction_chart_window(
            samples, annotated, preview_start
        )
        return _html(
            request,
            "correct.html",
            "correct",
            correction_alert_count=len(pending_candidates(candidates, acked)),
            candidates=annotated,
            chart_samples=chart_samples,
            chart_candidates=annotated,
            chart_focus=_chart_focus(
                series=preview_series,
                start=preview_start,
                end=preview_end,
                offset=preview_offset,
            ),
            chart_since_ms=int(since.timestamp() * 1000),
            chart_until_ms=int(until.timestamp() * 1000),
            message=message,
            error=error,
            preview_rows=preview_rows or [],
            preview_series=preview_series,
            preview_start=preview_start,
            preview_end=preview_end,
            preview_offset=preview_offset,
        )

    def _correction_fields(
        *,
        candidate_id: str | None,
        series: str | None,
        start: str | None,
        end: str | None,
        offset: str | None,
        samples: list[dict[str, str]],
    ) -> tuple[str, str, str, str]:
        if candidate_id:
            candidate = find_candidate(samples, candidate_id)
            if candidate is None:
                raise ValueError(t("That correction candidate is no longer available."))
            return (
                str(candidate["series"]),
                str(candidate["start_ts"]),
                str(candidate["end_ts"]),
                str(candidate["offset"]),
            )
        if not series or not start or not end or not offset:
            raise ValueError(
                t("Choose a detected candidate or enter series, start, end, and offset.")
            )
        return series, start, end, offset

    @app.get("/data", response_class=HTMLResponse)
    async def data_page(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        return await _data_page(request)

    @app.get("/correct", response_class=HTMLResponse)
    async def correct_page(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        return await _correct_page(request)

    @app.post("/correct/preview", response_class=HTMLResponse)
    async def correct_preview(
        request: Request,
        candidate_id: str | None = Form(default=None),
        series: str | None = Form(default=None),
        start: str | None = Form(default=None),
        end: str | None = Form(default=None),
        offset: str | None = Form(default=None),
    ):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            samples = await db_mod.get_all_samples(conn)
        try:
            series_value, start_value, end_value, offset_value = _correction_fields(
                candidate_id=candidate_id,
                series=series,
                start=start,
                end=end,
                offset=offset,
                samples=samples,
            )
            preview_rows = preview_correction(
                samples,
                series=series_value,
                start_ts=start_value,
                end_ts=end_value,
                offset=offset_value,
            )
        except ValueError as exc:
            return await _correct_page(request, error=str(exc))
        return await _correct_page(
            request,
            preview_rows=preview_rows,
            preview_series=series_value,
            preview_start=start_value,
            preview_end=end_value,
            preview_offset=offset_value,
        )

    @app.post("/correct/apply", response_class=HTMLResponse)
    async def correct_apply(
        request: Request,
        series: str | None = Form(default=None),
        start: str | None = Form(default=None),
        end: str | None = Form(default=None),
        offset: str | None = Form(default=None),
        confirm: str | None = Form(default=None),
    ):
        gate = _admin_gate(request)
        if gate:
            return gate
        if not _truthy_form(confirm):
            return await _correct_page(
                request,
                error=t("Confirm that this correction updates the stored usage samples."),
            )
        async with _open_db(resolved) as conn:
            samples = await db_mod.get_all_samples(conn)
            try:
                series_value, start_value, end_value, offset_value = _correction_fields(
                    candidate_id=None,
                    series=series,
                    start=start,
                    end=end,
                    offset=offset,
                    samples=samples,
                )
                preview_rows = preview_correction(
                    samples,
                    series=series_value,
                    start_ts=start_value,
                    end_ts=end_value,
                    offset=offset_value,
                )
            except ValueError as exc:
                return await _correct_page(request, error=str(exc))
            updated = 0
            for row in preview_rows:
                if await db_mod.update_sample_values(
                    conn, row["ts"], row["cursor"], row["other"]
                ):
                    updated += 1
            remaining = detect_offset_candidates(await db_mod.get_all_samples(conn))
            remaining_ids = {str(item["id"]) for item in remaining}
            acked = [
                item
                for item in parse_correction_acks(
                    await db_mod.get_meta(conn, CORRECTION_ACKS_KEY)
                )
                if item in remaining_ids
            ]
            await db_mod.set_meta(
                conn, CORRECTION_ACKS_KEY, serialize_correction_acks(acked)
            )
            await conn.commit()
        return await _correct_page(
            request,
            message=t(
                "Updated {count} usage samples.",
                count=updated,
            ),
        )

    @app.post("/correct/acknowledge", response_class=HTMLResponse)
    async def correct_acknowledge(
        request: Request,
        candidate_id: str | None = Form(default=None),
    ):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            samples, candidates, acked = await _load_correction_state(conn)
            candidate = (
                find_candidate(samples, candidate_id) if candidate_id else None
            )
            if candidate is None:
                return await _correct_page(
                    request,
                    error=t("That correction candidate is no longer available."),
                )
            if candidate["id"] not in acked:
                acked.append(str(candidate["id"]))
            remaining_ids = {str(item["id"]) for item in candidates}
            acked = [item for item in acked if item in remaining_ids]
            await db_mod.set_meta(
                conn, CORRECTION_ACKS_KEY, serialize_correction_acks(acked)
            )
            await conn.commit()
        return await _correct_page(
            request,
            message=t(
                "Notifications for that interval are silenced. The stored samples are unchanged."
            ),
        )

    @app.get("/chart")
    async def chart_page(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        return RedirectResponse("/data", status_code=303)

    def _backup_page(
        request: Request,
        *,
        message: str | None = None,
        error: str | None = None,
    ) -> HTMLResponse:
        return _html(
            request, "backup.html", "backup", message=message, error=error
        )

    def _truthy_form(value: str | None) -> bool:
        return value in ("1", "on", "true", "yes")

    @app.get("/backup", response_class=HTMLResponse)
    async def backup_page(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        return _backup_page(request)

    @app.get("/backup/export")
    async def backup_export(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        async with _open_db(resolved) as conn:
            stored_start, stored_active, stored_history = await _read_cycle_state(conn)
            samples = await db_mod.get_all_samples(conn)
        payload = backup_mod.build_export_zip(
            samples=samples,
            cycle_start_utc=stored_start,
            active_cycle=stored_active,
            cycle_history=stored_history,
        )
        stamp = utc_now_canonical().replace(":", "").replace("-", "")
        return Response(
            content=payload,
            media_type="application/zip",
            headers={
                "Content-Disposition": (
                    f"attachment; filename=cursorpace-backup-{stamp}.zip"
                )
            },
        )

    @app.get("/backup/export-server")
    async def backup_export_server(request: Request):
        gate = _admin_gate(request)
        if gate:
            return gate
        settings: Settings = request.app.state.settings
        db_bytes = await db_mod.snapshot_database(
            db_mod.db_path_for(resolved.data_dir)
        )
        payload = backup_mod.build_server_export_zip(
            db_bytes=db_bytes,
            secret_key=settings.secret_key,
        )
        stamp = utc_now_canonical().replace(":", "").replace("-", "")
        return Response(
            content=payload,
            media_type="application/zip",
            headers={
                "Content-Disposition": (
                    f"attachment; filename=cursorpace-sync-backup-{stamp}.zip"
                )
            },
        )

    @app.post("/backup/import", response_class=HTMLResponse)
    async def backup_import(
        request: Request,
        file: UploadFile = File(...),
        merge: str | None = Form(default=None),
    ):
        gate = _admin_gate(request)
        if gate:
            return gate
        raw = await file.read()
        try:
            parsed = backup_mod.parse_import_zip(raw)
        except ValueError as exc:
            return _backup_page(request, error=str(exc))
        samples = parsed["samples"]
        assert isinstance(samples, list)
        history = parsed["cycle_history"]
        if not isinstance(history, list):
            history = []
        do_merge = _truthy_form(merge)
        async with _open_db(resolved) as conn:
            if do_merge:
                stored_start, stored_active, stored_history = (
                    await _read_cycle_state(conn)
                )
                pushed_start = parsed["cycle_start_utc"]
                pushed_active = parsed["active_cycle"]
                merged_start = pick_cycle_start_utc(
                    stored_start,
                    str(pushed_start) if isinstance(pushed_start, str) else None,
                )
                merged_active = pick_active_cycle(
                    stored_active,
                    pushed_active if isinstance(pushed_active, dict) else None,
                )
                merged_history = union_cycle_history(stored_history, history)
                accepted, duplicates = await _merge_samples(
                    conn,
                    [
                        (s["ts"], s["cursor"], s["other"], "")
                        for s in samples  # type: ignore[misc]
                    ],
                )
                if merged_start is not None:
                    await db_mod.set_meta(
                        conn, "cycle_start_utc", merged_start
                    )
                if merged_active is not None:
                    await db_mod.set_meta(
                        conn, "active_cycle", json.dumps(merged_active)
                    )
                await db_mod.set_meta(
                    conn, "cycle_history", json.dumps(merged_history)
                )
                await conn.commit()
                message = t(
                    "Merge complete. New usage samples: {accepted}. "
                    "Already stored: {duplicates}. "
                    "Past billing cycles: {history}.",
                    accepted=accepted,
                    duplicates=duplicates,
                    history=len(merged_history),
                )
            else:
                await db_mod.clear_samples(conn)
                cycle_start_utc = parsed["cycle_start_utc"]
                accepted, _duplicates = await _merge_samples(
                    conn,
                    [
                        (s["ts"], s["cursor"], s["other"], "")
                        for s in samples  # type: ignore[misc]
                    ],
                )
                if cycle_start_utc is not None:
                    await db_mod.set_meta(
                        conn, "cycle_start_utc", str(cycle_start_utc)
                    )
                else:
                    await conn.execute(
                        "DELETE FROM meta WHERE key = 'cycle_start_utc'"
                    )
                active_cycle = parsed["active_cycle"]
                if active_cycle is not None:
                    await db_mod.set_meta(
                        conn, "active_cycle", json.dumps(active_cycle)
                    )
                else:
                    await conn.execute(
                        "DELETE FROM meta WHERE key = 'active_cycle'"
                    )
                await db_mod.set_meta(
                    conn, "cycle_history", json.dumps(history)
                )
                await conn.commit()
                message = t(
                    "Import complete. Usage samples: {accepted}. "
                    "Past billing cycles: {history}.",
                    accepted=accepted,
                    history=len(history),
                )
        return _backup_page(request, message=message)

    @app.post("/backup/import-server", response_class=HTMLResponse)
    async def backup_import_server(
        request: Request,
        file: UploadFile = File(...),
        confirm: str | None = Form(default=None),
    ):
        gate = _admin_gate(request)
        if gate:
            return gate
        if not _truthy_form(confirm):
            return _backup_page(
                request,
                error=t(
                    "Confirm that this import replaces the database, API tokens, "
                    "administrator password, and session secret."
                ),
            )
        raw = await file.read()
        try:
            parsed = backup_mod.parse_server_import_zip(raw)
        except ValueError as exc:
            return _backup_page(request, error=str(exc))
        db_bytes = parsed["db_bytes"]
        secret = parsed["secret_key"]
        assert isinstance(db_bytes, bytes)
        assert isinstance(secret, str)
        dest = db_mod.db_path_for(resolved.data_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".restore-", suffix=".db", dir=str(dest.parent)
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_bytes(db_bytes)
            os.replace(tmp_path, dest)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        write_secret_key(resolved.data_dir, secret)
        request.app.state.settings = replace(
            request.app.state.settings, secret_key=secret
        )
        await db_mod.init_db(dest)
        resp = _backup_page(
            request,
            message=t(
                "Restored the sync server backup. API tokens, the administrator "
                "password, and the session secret now match the ZIP file."
            ),
        )
        resp.set_cookie(
            SESSION_COOKIE,
            create_session_value(secret, must_change=False),
            httponly=True,
            samesite="lax",
        )
        return resp

    # Store lifespan manually for older TestClient without lifespan support:
    # TestClient in recent httpx-based versions handles lifespan via `with`.
    # uvicorn uses the lifespan passed to the FastAPI constructor above.

    return app


# Default app instance for `uvicorn app.main:app`.
app = create_app()
