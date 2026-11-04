"""Backup export/import of the app and sync-server zip formats (spec section 7)."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from datetime import datetime

from .i18n import t
from .merge import (
    normalize_decimal,
    normalize_timestamp,
    utc_now_canonical,
)


FORMAT_VERSION = 1
PRODUCT = "CursorPace"
SERVER_FORMAT_VERSION = 1
SERVER_PRODUCT = "CursorPaceSyncServer"
SERVER_DB_ENTRY = "sync.db"
SERVER_SECRET_ENTRY = "secret_key"
SERVER_REQUIRED_TABLES = frozenset({"samples", "meta", "devices"})


def _renewal_day(cycle_start_local: str) -> int:
    # cycle_start is local wall-clock ISO; day number is the date's day.
    return datetime.fromisoformat(cycle_start_local).day


def build_export_zip(
    *,
    samples: list[dict[str, str]],
    cycle_start_utc: str | None,
    active_cycle: dict[str, str] | None,
    cycle_history: list[dict[str, str]],
) -> bytes:
    ordered = sorted(samples, key=lambda s: s["ts"])

    manifest = {
        "formatVersion": FORMAT_VERSION,
        "product": PRODUCT,
        "createdUtc": utc_now_canonical(),
    }

    if active_cycle is not None:
        active_out = {
            "renewalDay": _renewal_day(active_cycle["cycle_start"]),
            "cycleStart": active_cycle["cycle_start"],
            "nextRenewal": active_cycle["next_renewal"],
        }
    else:
        active_out = None
    history_out = [
        {
            "renewalDay": _renewal_day(e["cycle_start"]),
            "cycleStart": e["cycle_start"],
            "nextRenewal": e["next_renewal"],
        }
        for e in sorted(cycle_history, key=lambda e: e["cycle_start"])
    ]
    settings: dict[str, object] = {
        "version": 2,
        "activeCycle": active_out,
        "cycleHistory": history_out,
    }
    if active_cycle is not None:
        settings["cursorAccountConnected"] = True

    # usage-samples: numbers as JSON numbers (spec allows numbers).
    usage_samples_list: list[dict[str, object]] = []
    for s in ordered:
        try:
            cursor_num: object = float(s["cursor"])
            other_num: object = float(s["other"])
            # Keep ints as ints for cleaner output.
            if float(s["cursor"]).is_integer():
                cursor_num = int(float(s["cursor"]))
            if float(s["other"]).is_integer():
                other_num = int(float(s["other"]))
        except ValueError:
            cursor_num = s["cursor"]
            other_num = s["other"]
        usage_samples_list.append(
            {"ts": s["ts"], "cursor": cursor_num, "other": other_num}
        )
    usage = {
        "version": 1,
        "cycleStartUtc": cycle_start_utc,
        "samples": usage_samples_list,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        zf.writestr("settings.json", json.dumps(settings, indent=2))
        zf.writestr("usage-samples.json", json.dumps(usage, indent=2))
    return buf.getvalue()


def _validate_local_bounds(start: object, end: object) -> bool:
    if not isinstance(start, str) or not isinstance(end, str):
        return False
    try:
        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end)
    except ValueError:
        return False
    return end_dt > start_dt


def parse_import_zip(data: bytes) -> dict[str, object]:
    """Parse a CursorPace app backup zip. Raises ValueError with a message."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError(t("This is not a valid ZIP file.")) from exc

    with zf:
        names = set(zf.namelist())
        if SERVER_DB_ENTRY in names:
            raise ValueError(
                t("This is a sync server backup. Use the sync server backup import.")
            )

        # manifest.json: allowed to be missing (old backups).
        if "manifest.json" in names:
            try:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError(t("manifest.json is invalid.")) from exc
            if manifest.get("product") != PRODUCT:
                raise ValueError(
                    t(
                        "Unsupported product: {product}.",
                        product=manifest.get("product"),
                    )
                )
            version = manifest.get("formatVersion", 1)
            if isinstance(version, bool) or not isinstance(version, int):
                raise ValueError(t("formatVersion is invalid."))
            if version > FORMAT_VERSION:
                raise ValueError(
                    t("Unsupported formatVersion: {version}.", version=version)
                )

        # settings.json bounds (missing -> no cycles).
        active_cycle: dict[str, str] | None = None
        cycle_history: list[dict[str, str]] = []
        if "settings.json" in names:
            try:
                settings = json.loads(
                    zf.read("settings.json").decode("utf-8")
                )
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError(t("settings.json is invalid.")) from exc
            raw_active = settings.get("activeCycle")
            if isinstance(raw_active, dict):
                start = raw_active.get("cycleStart")
                end = raw_active.get("nextRenewal")
                if _validate_local_bounds(start, end):
                    assert isinstance(start, str) and isinstance(end, str)
                    active_cycle = {
                        "cycle_start": start,
                        "next_renewal": end,
                    }
            raw_history = settings.get("cycleHistory")
            if isinstance(raw_history, list):
                for entry in raw_history:
                    if not isinstance(entry, dict):
                        continue
                    start = entry.get("cycleStart")
                    end = entry.get("nextRenewal")
                    if _validate_local_bounds(start, end):
                        assert isinstance(start, str) and isinstance(
                            end, str
                        )
                        cycle_history.append(
                            {
                                "cycle_start": start,
                                "next_renewal": end,
                            }
                        )

        # usage-samples.json (missing -> empty samples).
        samples: list[dict[str, str]] = []
        cycle_start_utc: str | None = None
        if "usage-samples.json" in names:
            try:
                usage = json.loads(
                    zf.read("usage-samples.json").decode("utf-8")
                )
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError(t("usage-samples.json is invalid.")) from exc
            raw_cycle = usage.get("cycleStartUtc")
            if raw_cycle is not None:
                if not isinstance(raw_cycle, str):
                    raise ValueError(t("cycleStartUtc is invalid."))
                try:
                    cycle_start_utc = normalize_timestamp(raw_cycle)
                except ValueError as exc:
                    raise ValueError(
                        t("cycleStartUtc is invalid: {value}.", value=raw_cycle)
                    ) from exc
            raw_samples = usage.get("samples", [])
            if not isinstance(raw_samples, list):
                raise ValueError(t("The usage samples list is invalid."))
            for i, entry in enumerate(raw_samples):
                if not isinstance(entry, dict):
                    raise ValueError(
                        t(
                            "Usage sample {index} is not an object.",
                            index=i + 1,
                        )
                    )
                for field in ("ts", "cursor", "other"):
                    if field not in entry:
                        raise ValueError(
                            t(
                                "Usage sample {index} is missing the field {field}.",
                                index=i + 1,
                                field=field,
                            )
                        )
                try:
                    ts = normalize_timestamp(str(entry["ts"]))
                except ValueError as exc:
                    raise ValueError(
                        t(
                            "Usage sample {index} has an invalid timestamp.",
                            index=i + 1,
                        )
                    ) from exc
                try:
                    cursor = normalize_decimal(entry["cursor"])
                    other = normalize_decimal(entry["other"])
                except ValueError as exc:
                    raise ValueError(
                        t(
                            "Usage sample {index} has an invalid number.",
                            index=i + 1,
                        )
                    ) from exc
                samples.append(
                    {"ts": ts, "cursor": cursor, "other": other}
                )
            samples.sort(key=lambda s: s["ts"])

    return {
        "samples": samples,
        "cycle_start_utc": cycle_start_utc,
        "active_cycle": active_cycle,
        "cycle_history": cycle_history,
    }


def build_server_export_zip(*, db_bytes: bytes, secret_key: str) -> bytes:
    manifest = {
        "formatVersion": SERVER_FORMAT_VERSION,
        "product": SERVER_PRODUCT,
        "createdUtc": utc_now_canonical(),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        zf.writestr(SERVER_DB_ENTRY, db_bytes)
        zf.writestr(SERVER_SECRET_ENTRY, secret_key.strip() + "\n")
    return buf.getvalue()


def _require_server_tables(db_bytes: bytes) -> None:
    conn = sqlite3.connect(":memory:")
    try:
        try:
            conn.deserialize(db_bytes)
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        except sqlite3.Error as exc:
            raise ValueError(t("sync.db is not a valid SQLite database.")) from exc
    finally:
        conn.close()
    missing = sorted(SERVER_REQUIRED_TABLES - tables)
    if missing:
        raise ValueError(
            t("sync.db is missing tables: {tables}.", tables=", ".join(missing))
        )


def parse_server_import_zip(data: bytes) -> dict[str, object]:
    """Parse a sync-server backup zip. Raises ValueError with a message."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError(t("This is not a valid ZIP file.")) from exc

    with zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            if SERVER_DB_ENTRY not in names and (
                "usage-samples.json" in names or "settings.json" in names
            ):
                raise ValueError(
                    t("This is a CursorPace app backup. Use the app backup import.")
                )
            raise ValueError(t("The ZIP file is missing manifest.json."))
        try:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(t("manifest.json is invalid.")) from exc
        product = manifest.get("product")
        if product == PRODUCT:
            raise ValueError(
                t("This is a CursorPace app backup. Use the app backup import.")
            )
        if product != SERVER_PRODUCT:
            raise ValueError(
                t("Unsupported product: {product}.", product=product)
            )
        version = manifest.get("formatVersion", 1)
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError(t("formatVersion is invalid."))
        if version > SERVER_FORMAT_VERSION:
            raise ValueError(
                t("Unsupported formatVersion: {version}.", version=version)
            )

        if SERVER_DB_ENTRY not in names:
            if "usage-samples.json" in names or "settings.json" in names:
                raise ValueError(
                    t("This is a CursorPace app backup. Use the app backup import.")
                )
            raise ValueError(t("The ZIP file is missing sync.db."))
        if SERVER_SECRET_ENTRY not in names:
            raise ValueError(t("The ZIP file is missing secret_key."))

        db_bytes = zf.read(SERVER_DB_ENTRY)
        try:
            secret_key = zf.read(SERVER_SECRET_ENTRY).decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise ValueError(t("secret_key is invalid.")) from exc
        if not secret_key:
            raise ValueError(t("secret_key is empty."))
        _require_server_tables(db_bytes)

    return {"db_bytes": db_bytes, "secret_key": secret_key}
