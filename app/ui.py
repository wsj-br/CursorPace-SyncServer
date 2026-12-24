"""View-only formatting helpers for the admin UI. No I/O, no merge rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .i18n import t


STATUS_ACTIVE = "Active"
STATUS_RECENT = "Recent"
STATUS_STALE = "Stale"
STATUS_NEVER = "Never"


def _month_label(month: int) -> str:
    return (
        t("Jan"),
        t("Feb"),
        t("Mar"),
        t("Apr"),
        t("May"),
        t("Jun"),
        t("Jul"),
        t("Aug"),
        t("Sep"),
        t("Oct"),
        t("Nov"),
        t("Dec"),
    )[month - 1]


def _clock_label(dt: datetime) -> str:
    return t(
        "{day} {month} {year}, {time}",
        day=dt.day,
        month=_month_label(dt.month),
        year=dt.year,
        time=f"{dt:%H:%M}",
    )


def presence_label(status: str) -> str:
    if status == STATUS_ACTIVE:
        return t("Active")
    if status == STATUS_RECENT:
        return t("Recent")
    if status == STATUS_STALE:
        return t("Inactive")
    return t("Never connected")


def js_ui_strings() -> dict[str, str]:
    return {
        "justNow": t("just now"),
        "minuteAgo": t("1 minute ago"),
        "minutesAgo": t("{minutes} minutes ago"),
        "hourAgo": t("1 hour ago"),
        "hoursAgo": t("{hours} hours ago"),
        "yesterday": t("yesterday"),
        "daysAgo": t("{days} days ago"),
        "copied": t("Copied"),
        "copyFailed": t("Copy failed"),
        "cursorUsage": t("Cursor usage (%)"),
        "otherUsage": t("Other usage (%)"),
        "usagePercent": t("Usage (%)"),
        "correctedCursor": t("Corrected Cursor (%)"),
        "correctedOther": t("Corrected Other (%)"),
        "correctionInterval": t("Correction interval"),
    }


def parse_utc_instant(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc_iso(raw: str | None) -> str:
    """Machine-readable UTC instant for <time datetime>."""
    dt = parse_utc_instant(raw)
    if dt is None:
        return (raw or "").strip()
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def format_utc_display(raw: str | None) -> str:
    """Friendly UTC fallback, e.g. '18 Sep 2026, 14:48 UTC'."""
    dt = parse_utc_instant(raw)
    if dt is None:
        return (raw or "").strip()
    return t("{when} UTC", when=_clock_label(dt))


def format_relative(raw: str | None, now: datetime | None = None) -> str:
    dt = parse_utc_instant(raw)
    if dt is None:
        return t("Never")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)
    delta = now - dt
    seconds = int(delta.total_seconds())
    if seconds < 45:
        return t("just now")
    minutes = max(1, seconds // 60)
    if minutes < 60:
        return t("1 minute ago") if minutes == 1 else t("{minutes} minutes ago", minutes=minutes)
    hours = seconds // 3600
    if hours < 24:
        return t("1 hour ago") if hours == 1 else t("{hours} hours ago", hours=hours)
    days = seconds // 86400
    if days == 1:
        return t("yesterday")
    if days < 7:
        return t("{days} days ago", days=days)
    return format_utc_display(raw)


def format_cycle_display(raw: str | None) -> str:
    """Account wall-clock time; do not convert to the viewer's timezone."""
    if not raw:
        return ""
    text = raw.strip()
    if not text:
        return ""
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(candidate)
    except ValueError:
        return text
    label = _clock_label(dt)
    if dt.tzinfo is None:
        return label
    offset = dt.utcoffset()
    if offset is None:
        return label
    if offset == timedelta(0):
        return t("{when} UTC", when=label)
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    suffix = f"UTC{sign}{hours}"
    if minutes:
        suffix += f":{minutes:02d}"
    return t("{when} ({offset})", when=label, offset=suffix)


def status_modifier(status: str) -> str:
    return {
        STATUS_ACTIVE: "active",
        STATUS_RECENT: "recent",
        STATUS_STALE: "stale",
        STATUS_NEVER: "never",
    }.get(status, "never")


def format_int(value: object) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)
