"""API tests: auth, merge convergence, idempotency (spec 8 + 12)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import db as db_mod
from app.auth import generate_token
from app.config import Settings
from app.main import create_app
from app.merge import utc_now_canonical


def make_app(tmp_path: Path) -> tuple[FastAPI, str]:
    settings = Settings(
        data_dir=tmp_path,
        port=7050,
        secret_key="test-secret",
    )
    app = create_app(settings)
    db_path = db_mod.db_path_for(tmp_path)

    async def seed() -> str:
        await db_mod.init_db(db_path)
        raw, token_hash, prefix = generate_token()
        async with aiosqlite.connect(str(db_path)) as conn:
            await db_mod.create_device(
                conn,
                name="seed",
                token_hash=token_hash,
                token_prefix=prefix,
                created_utc=utc_now_canonical(),
            )
            await conn.commit()
        return raw

    return app, asyncio.run(seed())


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_healthz(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}


def test_invalid_token_401(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        r = client.get("/api/v1/pull")
        assert r.status_code == 401
        assert r.json() == {"detail": "Invalid or missing API token"}
        r = client.get("/api/v1/pull", headers={"Authorization": "Bearer nope"})
        assert r.status_code == 401


def test_push_pull_converge_and_idempotent(tmp_path):
    app, token = make_app(tmp_path)
    headers = auth(token)
    active = {"cycle_start": "2026-08-15T01:00:00", "next_renewal": "2026-09-15T01:00:00"}

    body_a = {
        "machine_name": "machine-a",
        "cycle_start_utc": "2026-08-15T00:00:00.000000Z",
        "active_cycle": active,
        "cycle_history": [],
        "samples": [
            {"ts": "2026-09-01T10:00:00Z", "cursor": "12.50", "other": "3.25"},
            {"ts": "2026-09-02T10:00:00Z", "cursor": "13.00", "other": "3.50"},
        ],
    }
    with TestClient(app) as client:
        r = client.post("/api/v1/push", json=body_a, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["accepted"] == 2
        assert r.json()["total_samples"] == 2

        body_b = {
            "machine_name": "machine-b",
            "cycle_start_utc": "2026-08-15T00:00:00.000000Z",
            "active_cycle": active,
            "cycle_history": [],
            "samples": [
                {"ts": "2026-09-02T10:00:00Z", "cursor": "13.00", "other": "3.50"},
                {"ts": "2026-09-03T10:00:00Z", "cursor": "14.00", "other": "4.00"},
            ],
        }
        r = client.post("/api/v1/push", json=body_b, headers=headers)
        assert r.json()["accepted"] == 1
        assert r.json()["duplicates"] == 1
        assert r.json()["total_samples"] == 3

        # Re-push identical data is idempotent.
        r = client.post("/api/v1/push", json=body_b, headers=headers)
        assert r.json()["accepted"] == 0
        assert r.json()["total_samples"] == 3

        pulled = client.get("/api/v1/pull", headers=headers).json()
        assert len(pulled["samples"]) == 3
        assert pulled["active_cycle"] == active


def test_newer_active_cycle_wins(tmp_path):
    app, token = make_app(tmp_path)
    headers = auth(token)
    old = {"cycle_start": "2026-07-15T01:00:00", "next_renewal": "2026-08-15T01:00:00"}
    new = {"cycle_start": "2026-08-15T01:00:00", "next_renewal": "2026-09-15T01:00:00"}
    with TestClient(app) as client:
        client.post(
            "/api/v1/push",
            json={"machine_name": "m", "active_cycle": old, "samples": []},
            headers=headers,
        )
        client.post(
            "/api/v1/push",
            json={"machine_name": "m", "active_cycle": new, "samples": []},
            headers=headers,
        )
        pulled = client.get("/api/v1/pull", headers=headers).json()
        assert pulled["active_cycle"] == new
        # Pushing the older one again must not regress.
        client.post(
            "/api/v1/push",
            json={"machine_name": "m", "active_cycle": old, "samples": []},
            headers=headers,
        )
        assert client.get("/api/v1/pull", headers=headers).json()["active_cycle"] == new


def test_bad_timestamp_400_names_index(tmp_path):
    app, token = make_app(tmp_path)
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/push",
            json={
                "machine_name": "m",
                "samples": [{"ts": "bogus", "cursor": "1", "other": "1"}],
            },
            headers=auth(token),
        )
        assert r.status_code == 400
        assert "samples[0]" in r.json()["detail"]


def test_push_stores_within_cycle_decrease_and_pre_cycle(tmp_path):
    app, token = make_app(tmp_path)
    headers = auth(token)
    cycle = "2026-09-01T00:00:00.000000Z"
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/push",
            json={
                "machine_name": "m",
                "cycle_start_utc": cycle,
                "samples": [
                    {
                        "ts": "2026-08-31T18:00:00Z",
                        "cursor": "90",
                        "other": "90",
                    },
                    {
                        "ts": "2026-09-26T18:11:00Z",
                        "cursor": "70.145",
                        "other": "67.0545",
                    },
                    {
                        "ts": "2026-09-26T18:12:00Z",
                        "cursor": "69.7225",
                        "other": "67.0545",
                    },
                    {
                        "ts": "2026-09-26T18:13:00Z",
                        "cursor": "71",
                        "other": "66.5",
                    },
                ],
            },
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert r.json()["accepted"] == 4
        assert r.json()["duplicates"] == 0
        assert r.json()["total_samples"] == 4
        pulled = client.get("/api/v1/pull", headers=headers).json()
        by_ts = {s["ts"]: s for s in pulled["samples"]}
        assert by_ts["2026-08-31T18:00:00.000000Z"]["cursor"] == "90"
        assert by_ts["2026-09-26T18:12:00.000000Z"]["cursor"] == "69.7225"
        assert by_ts["2026-09-26T18:13:00.000000Z"]["other"] == "66.5"


def test_push_after_stored_peak_inserts_later_lower_readings(tmp_path):
    app, token = make_app(tmp_path)
    headers = auth(token)
    cycle = "2026-09-01T00:00:00.000000Z"
    with TestClient(app) as client:
        peak = client.post(
            "/api/v1/push",
            json={
                "machine_name": "m",
                "cycle_start_utc": cycle,
                "samples": [
                    {
                        "ts": "2026-09-26T18:11:00Z",
                        "cursor": "81.5175",
                        "other": "75.3273",
                    }
                ],
            },
            headers=headers,
        )
        assert peak.status_code == 200, peak.text
        later = client.post(
            "/api/v1/push",
            json={
                "machine_name": "m",
                "cycle_start_utc": cycle,
                "samples": [
                    {
                        "ts": "2026-09-27T12:00:00Z",
                        "cursor": "68.0597",
                        "other": "70.1",
                    },
                    {
                        "ts": "2026-09-28T12:00:00Z",
                        "cursor": "78.0688",
                        "other": "72",
                    },
                ],
            },
            headers=headers,
        )
        assert later.status_code == 200, later.text
        assert later.json()["accepted"] == 2
        assert later.json()["duplicates"] == 0
        pulled = client.get("/api/v1/pull", headers=headers).json()
        by_ts = {s["ts"]: s for s in pulled["samples"]}
        assert by_ts["2026-09-26T18:11:00.000000Z"]["cursor"] == "81.5175"
        assert by_ts["2026-09-27T12:00:00.000000Z"]["cursor"] == "68.0597"
        assert by_ts["2026-09-28T12:00:00.000000Z"]["cursor"] == "78.0688"


def test_push_same_ts_is_duplicate_and_keeps_stored_values(tmp_path):
    app, token = make_app(tmp_path)
    headers = auth(token)
    cycle = "2026-09-01T00:00:00.000000Z"
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/push",
            json={
                "machine_name": "m",
                "cycle_start_utc": cycle,
                "samples": [
                    {
                        "ts": "2026-09-26T18:11:00Z",
                        "cursor": "70.145",
                        "other": "67.0545",
                    }
                ],
            },
            headers=headers,
        )
        assert first.status_code == 200, first.text
        again = client.post(
            "/api/v1/push",
            json={
                "machine_name": "other-machine",
                "cycle_start_utc": cycle,
                "samples": [
                    {
                        "ts": "2026-09-26T18:11:00Z",
                        "cursor": "1",
                        "other": "2",
                    }
                ],
            },
            headers=headers,
        )
        assert again.status_code == 200, again.text
        assert again.json()["accepted"] == 0
        assert again.json()["duplicates"] == 1
        pulled = client.get("/api/v1/pull", headers=headers).json()
        assert len(pulled["samples"]) == 1
        assert pulled["samples"][0]["cursor"] == "70.145"
        assert pulled["samples"][0]["other"] == "67.0545"
