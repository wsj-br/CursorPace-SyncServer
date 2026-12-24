"""Offset detection and preview for stored usage samples."""

from __future__ import annotations

from app.correct import (
    detect_offset_candidates,
    parse_correction_acks,
    pending_candidates,
    preview_correction,
    serialize_correction_acks,
)


def _sample(ts: str, cursor: str, other: str) -> dict[str, str]:
    return {"ts": ts, "cursor": cursor, "other": other}


DEC21_SPIKE = [
    _sample("2026-12-21T22:00:01.138830Z", "61.5806", "75.3273"),
    _sample("2026-12-21T22:49:21.887745Z", "76.2592", "75.3273"),
    _sample("2026-12-21T23:00:01.184074Z", "77.4317", "75.3273"),
    _sample("2026-12-22T00:00:00.903448Z", "78.4883", "75.3273"),
    _sample("2026-12-22T00:56:59.698957Z", "81.5175", "75.3273"),
    _sample("2026-12-23T10:37:46.892841Z", "68.0597", "75.3273"),
]


def test_detects_temporary_cursor_offset_on_21_dec():
    found = detect_offset_candidates(DEC21_SPIKE)
    assert len(found) == 1
    candidate = found[0]
    assert candidate["series"] == "cursor"
    assert candidate["start_ts"] == "2026-12-21T22:49:21.887745Z"
    assert candidate["end_ts"] == "2026-12-22T00:56:59.698957Z"
    assert candidate["offset"] == "14.6786"
    assert candidate["sample_count"] == 4
    preview = preview_correction(
        DEC21_SPIKE,
        series=candidate["series"],
        start_ts=candidate["start_ts"],
        end_ts=candidate["end_ts"],
        offset=candidate["offset"],
    )
    assert [row["cursor"] for row in preview] == [
        "61.5806",
        "62.7531",
        "63.8097",
        "66.8389",
    ]
    assert all(row["other"] == "75.3273" for row in preview)


def test_lone_drop_is_not_a_temporary_offset():
    samples = [
        _sample("2026-12-16T22:00:00.628712Z", "30.9192", "29.3091"),
        _sample("2026-12-17T19:24:01.438818Z", "25.7660", "29.3091"),
        _sample("2026-12-17T19:59:59.451362Z", "25.7660", "29.3091"),
        _sample("2026-12-19T22:00:00.000000Z", "26.8800", "29.3091"),
    ]
    assert detect_offset_candidates(samples) == []


def test_preview_rejects_negative_corrected_value():
    samples = [_sample("2026-12-21T22:49:21.887745Z", "10.0000", "75.3273")]
    try:
        preview_correction(
            samples,
            series="cursor",
            start_ts="2026-12-21T22:49:21.887745Z",
            end_ts="2026-12-21T22:49:21.887745Z",
            offset="14.6786",
        )
    except ValueError as exc:
        assert "negative" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_manual_window_preview_subtracts_offset():
    preview = preview_correction(
        DEC21_SPIKE,
        series="cursor",
        start_ts="2026-12-21T22:49:21Z",
        end_ts="2026-12-22T00:56:59Z",
        offset="14.6786",
    )
    assert len(preview) == 4
    assert preview[0]["old_cursor"] == "76.2592"
    assert preview[0]["cursor"] == "61.5806"
    assert preview[-1]["cursor"] == "66.8389"


def test_correction_acks_round_trip_and_pending_filter():
    found = detect_offset_candidates(DEC21_SPIKE)
    candidate_id = found[0]["id"]
    stored = serialize_correction_acks([candidate_id, candidate_id, ""])
    assert parse_correction_acks(stored) == [candidate_id]
    assert parse_correction_acks("not-json") == []
    assert parse_correction_acks('{"id": "x"}') == []
    assert pending_candidates(found, [candidate_id]) == []
    assert pending_candidates(found, []) == found
