"""Pure sample-offset detection and correction. No I/O, no SQL."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from .merge import CANONICAL_FORMAT, normalize_decimal, normalize_timestamp

CORRECTION_ACKS_KEY = "correction_acks"


JUMP_MIN = Decimal("8")
STABLE_MAX = Decimal("0.05")
SERIES_FIELDS = ("cursor", "other")
_QUANTUM = Decimal("0.0001")


def _series_value(sample: dict[str, str], series: str) -> Decimal:
    return Decimal(sample[series])


def _other_series(series: str) -> str:
    if series == "cursor":
        return "other"
    if series == "other":
        return "cursor"
    raise ValueError(f"unknown series: {series!r}")


def _plain(value: Decimal) -> str:
    return format(value, "f")


def normalize_offset(raw: object) -> str:
    """Validate a positive offset with at most 4 fractional digits."""
    text = normalize_decimal(raw)
    value = Decimal(text)
    if value <= 0:
        raise ValueError("offset must be greater than 0")
    return text


def _corrected_percent(raw: str, offset: Decimal) -> str:
    try:
        value = Decimal(raw) - offset
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"invalid decimal: {raw!r}") from exc
    if value < 0:
        raise ValueError("corrected value would be negative")
    if value.as_tuple().exponent < -4:
        value = value.quantize(_QUANTUM, rounding=ROUND_HALF_UP)
    return normalize_decimal(_plain(value))


def candidate_id(series: str, start_ts: str, end_ts: str) -> str:
    return f"{series}|{start_ts}|{end_ts}"


def _has_fractional_seconds(raw: str) -> bool:
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1]
    time_part = text.split("T", 1)[-1]
    return "." in time_part


def _inclusive_end(raw: str) -> str:
    """If ``raw`` has no fractional seconds, include the whole last second."""
    end = normalize_timestamp(raw)
    if _has_fractional_seconds(raw):
        return end
    dt = datetime.strptime(end, CANONICAL_FORMAT).replace(tzinfo=timezone.utc)
    return dt.replace(microsecond=999999).strftime(CANONICAL_FORMAT)


def preview_correction(
    samples: list[dict[str, str]],
    *,
    series: str,
    start_ts: str,
    end_ts: str,
    offset: object,
) -> list[dict[str, str]]:
    """Return copies of samples in [start_ts, end_ts] with ``series`` reduced.

    Raises ValueError on bad series, timestamps, offset, empty window, or a
    negative corrected value.
    """
    if series not in SERIES_FIELDS:
        raise ValueError(f"unknown series: {series!r}")
    start = normalize_timestamp(start_ts)
    end = _inclusive_end(end_ts)
    if end < start:
        raise ValueError("end timestamp is before start timestamp")
    offset_text = normalize_offset(offset)
    offset_value = Decimal(offset_text)
    rows: list[dict[str, str]] = []
    for sample in samples:
        ts = normalize_timestamp(sample["ts"])
        if ts < start or ts > end:
            continue
        cursor = sample["cursor"]
        other = sample["other"]
        if series == "cursor":
            cursor = _corrected_percent(cursor, offset_value)
        else:
            other = _corrected_percent(other, offset_value)
        rows.append(
            {
                "ts": ts,
                "cursor": cursor,
                "other": other,
                "old_cursor": sample["cursor"],
                "old_other": sample["other"],
            }
        )
    if not rows:
        raise ValueError("no usage samples in that time range")
    return rows


def detect_offset_candidates(
    samples: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Find temporary offsets: jump, elevated run, then a return toward baseline."""
    ordered = sorted(samples, key=lambda sample: normalize_timestamp(sample["ts"]))
    found: list[dict[str, Any]] = []
    for series in SERIES_FIELDS:
        other = _other_series(series)
        index = 1
        while index < len(ordered):
            previous = ordered[index - 1]
            current = ordered[index]
            jump = _series_value(current, series) - _series_value(previous, series)
            other_delta = abs(
                _series_value(current, other) - _series_value(previous, other)
            )
            if jump < JUMP_MIN or other_delta > STABLE_MAX:
                index += 1
                continue
            pre_value = _series_value(previous, series)
            end_index = index
            while end_index + 1 < len(ordered):
                nxt = _series_value(ordered[end_index + 1], series)
                if nxt < pre_value + JUMP_MIN:
                    break
                end_index += 1
            last_elevated = _series_value(ordered[end_index], series)
            revert_index: int | None = None
            for later in range(end_index + 1, len(ordered)):
                value = _series_value(ordered[later], series)
                dropped = last_elevated - value
                if dropped < JUMP_MIN:
                    continue
                if abs(value - pre_value) < abs(value - last_elevated):
                    revert_index = later
                    break
            if revert_index is None:
                index += 1
                continue
            start_ts = normalize_timestamp(ordered[index]["ts"])
            end_ts = normalize_timestamp(ordered[end_index]["ts"])
            offset = _plain(jump)
            try:
                preview = preview_correction(
                    ordered,
                    series=series,
                    start_ts=start_ts,
                    end_ts=end_ts,
                    offset=offset,
                )
            except ValueError:
                index += 1
                continue
            found.append(
                {
                    "id": candidate_id(series, start_ts, end_ts),
                    "series": series,
                    "start_ts": start_ts,
                    "end_ts": end_ts,
                    "offset": offset,
                    "pre_ts": normalize_timestamp(previous["ts"]),
                    "revert_ts": normalize_timestamp(ordered[revert_index]["ts"]),
                    "sample_count": len(preview),
                }
            )
            index = end_index + 1
    return found


def find_candidate(
    samples: list[dict[str, str]], candidate_key: str
) -> dict[str, Any] | None:
    for candidate in detect_offset_candidates(samples):
        if candidate["id"] == candidate_key:
            return candidate
    return None


def parse_correction_acks(raw: str | None) -> list[str]:
    """Return stored acknowledgement ids. Invalid payloads become an empty list."""
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    ids: list[str] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, str) or not item or item in seen:
            continue
        seen.add(item)
        ids.append(item)
    return ids


def serialize_correction_acks(ids: list[str]) -> str:
    return json.dumps(parse_correction_acks(json.dumps(ids)))


def pending_candidates(
    candidates: list[dict[str, Any]], acked_ids: list[str] | set[str]
) -> list[dict[str, Any]]:
    acked = set(acked_ids)
    return [candidate for candidate in candidates if candidate.get("id") not in acked]
