"""Admin HTML: labels, empty states, timestamps, and theme assets."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app import i18n
from app.auth import DEFAULT_ADMIN_PASSWORD
from app.config import Settings
from app.i18n import get_locale
from app.main import (
    HealthzAccessFilter,
    LANG_COOKIE,
    create_app,
    enable_console_timestamps,
    resolve_ui_locale,
)
from app.version import COPYRIGHT, GITHUB_URL, LICENSE_URL, load_release_info


def make_app(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        port=7050,
        secret_key="test-secret",
    )
    return create_app(settings)


def login(client: TestClient) -> None:
    response = client.post(
        "/login",
        data={"password": DEFAULT_ADMIN_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/change-password"
    changed = client.post(
        "/change-password",
        data={"password": "chosen-admin-pass", "confirm": "chosen-admin-pass"},
        follow_redirects=False,
    )
    assert changed.status_code == 303
    assert changed.headers["location"] == "/"


def test_dashboard_empty_states_and_last_activity_label(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        login(client)
        html = client.get("/").text
        assert "Last activity" in html
        assert "Last push" not in html
        assert "No current billing cycle" in html
        assert "No usage samples yet" in html
        assert 'aria-current="page"' in html
        assert client.get("/tokens").text.count("No tokens yet") == 1
        assert "No machines yet" in client.get("/machines").text
        data = client.get("/data").text
        assert "No usage samples yet" in data
        assert "No usage samples in the last 60 days" in data
        assert 'href="/chart"' not in html
        assert 'href="/correct"' in html
        assert "Correct Samples" in html
        assert "nav-pill" not in html
        assert "Some usage samples may need a correction." not in html
        correct = client.get("/correct").text
        assert "No temporary offsets detected" in correct
        redirected = client.get("/chart", follow_redirects=False)
        assert redirected.status_code == 303
        assert redirected.headers["location"] == "/data"
        backup = client.get("/backup").text
        assert 'href="/backup/export"' in backup
        assert 'href="/backup/export-server"' in backup
        assert "<a href=\"/backup/export\"><button>" not in backup
        assert 'name="merge"' in backup
        assert 'action="/backup/import-server"' in backup
        assert "Import replaces usage samples and billing-cycle data" in backup
        assert "manifest.json" in backup
        assert "usage-samples.json" in backup
        assert "sync.db" in backup
        assert "{manifest}" not in backup
        assert "input[type=\"checkbox\"]" in client.get("/static/styles.css").text


def test_theme_assets_follow_color_scheme(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        css = client.get("/static/styles.css").text
        assert "prefers-color-scheme: dark" in css
        assert "--bg:" in css
        assert ".nav-end .lang-switch select" in css
        assert "color-scheme: dark" in css
        assert ".topbar .nav-link .nav-pill" in css
        assert "background-color: #b42318" in css
        assert "color: #ffffff" in css
        js = client.get("/static/app.js").text
        assert "Intl.DateTimeFormat" in js
        assert client.get("/static/cursor_pace.png").status_code == 200
        assert client.get("/static/cursor_pace.ico").status_code == 200
        chart_lib = client.get("/static/chart.umd.min.js")
        assert chart_lib.status_code == 200
        assert "Chart.js v4.6.3" in chart_lib.text
        chart_js = client.get("/static/chart.js")
        assert chart_js.status_code == 200
        assert "correctionBands" in chart_js.text
        assert client.get("/static/chart.js.LICENSE").status_code == 200
        fonts_css = client.get("/static/fonts.css")
        assert fonts_css.status_code == 200
        assert "Source Sans 3" in fonts_css.text
        assert "Bricolage Grotesque" in fonts_css.text
        assert "IBM Plex Mono" in fonts_css.text
        assert "fonts.googleapis.com" not in fonts_css.text
        assert "fonts.gstatic.com" not in fonts_css.text
        latin = client.get("/static/fonts/source-sans-3-latin.woff2")
        assert latin.status_code == 200
        assert latin.content[:4] == b"wOF2"
        assert client.get("/static/fonts/OFL-SourceSans3.txt").status_code == 200
        login_html = client.get("/login").text
        assert "/static/fonts.css" in login_html
        assert "fonts.googleapis.com" not in login_html
        assert "fonts.gstatic.com" not in login_html
        assert "/static/cursor_pace.png" in login_html
        assert 'rel="icon"' in login_html
        assert "cursorpace01" in login_html
        assert 'class="login-top"' in login_html
        assert 'name="lang"' in login_html
        assert 'name="lang"' not in login_html[login_html.find('class="site-footer"'):]
        release = load_release_info()
        assert f'href="{GITHUB_URL}"' in login_html
        assert "Github" in login_html
        assert 'class="site-footer-octocat"' in login_html
        assert COPYRIGHT in login_html
        assert f'href="{LICENSE_URL}"' in login_html
        assert f"Version {release.version}" in login_html
        assert f"Built: {release.build_timestamp}" in login_html
        assert 'class="site-footer"' in login_html
        login(client)
        dash = client.get("/").text
        assert "/static/fonts.css" in dash
        assert "fonts.googleapis.com" not in dash
        assert 'class="brand-mark"' in dash
        assert "/static/cursor_pace.png" in dash
        assert "Refresh" in dash
        assert 'name="lang"' in dash[:dash.find('id="main"')]
        assert 'name="lang"' not in dash[dash.find('class="site-footer"'):]
        assert 'class="btn-icon"' in dash
        assert f'href="{GITHUB_URL}"' in dash
        assert "Github" in dash
        assert 'class="site-footer-octocat"' in dash
        assert COPYRIGHT in dash
        assert f'href="{LICENSE_URL}"' in dash
        assert f"Version {release.version}" in dash
        assert f"Built: {release.build_timestamp}" in dash
        assert 'class="site-footer"' in dash


def test_dashboard_and_data_render_friendly_timestamps(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        login(client)
        created = client.post(
            "/tokens", data={"name": "desk"}, follow_redirects=True
        )
        match = re.search(r'class="token">([^<]+)', created.text)
        assert match, created.text
        token = match.group(1)
        payload = {
            "machine_name": "desk",
            "cycle_start_utc": "2026-08-15T00:00:00.000000Z",
            "active_cycle": {
                "cycle_start": "2026-08-15T01:00:00",
                "next_renewal": "2026-09-15T01:00:00",
            },
            "cycle_history": [
                {
                    "cycle_start": "2026-07-15T01:00:00",
                    "next_renewal": "2026-08-15T01:00:00",
                }
            ],
            "samples": [
                {"ts": "2026-09-01T10:00:00Z", "cursor": "12.50", "other": "3.25"}
            ],
        }
        pushed = client.post(
            "/api/v1/push",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert pushed.status_code == 200, pushed.text

        dash = client.get("/").text
        assert "Last activity" in dash
        assert 'data-utc' in dash
        assert 'datetime="2026-09-01T10:00:00.000000Z"' in dash
        assert "15 Aug 2026, 01:00" in dash
        assert "account local time" in dash

        machines = client.get("/machines").text
        assert "chip-active" in machines or "chip-recent" in machines
        assert 'data-relative' in machines

        data = client.get("/data").text
        assert "Cursor usage (%)" in data
        assert "15 Aug 2026, 01:00" in data
        assert 'datetime="2026-09-01T10:00:00.000000Z"' in data
        assert "1 Sep 2026, 10:00 UTC" in data
        assert "Correct usage samples" not in data


def test_chart_requires_login_and_plots_recent_samples(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        blocked = client.get("/data", follow_redirects=False)
        assert blocked.status_code == 303
        assert blocked.headers["location"] == "/login"
        blocked_chart = client.get("/chart", follow_redirects=False)
        assert blocked_chart.status_code == 303
        assert blocked_chart.headers["location"] == "/login"

        login(client)
        empty = client.get("/data")
        assert empty.status_code == 200
        assert "No usage samples in the last 60 days" in empty.text
        assert 'id="usage-chart"' not in empty.text

        created = client.post(
            "/tokens", data={"name": "desk"}, follow_redirects=True
        )
        match = re.search(r'class="token">([^<]+)', created.text)
        assert match, created.text
        token = match.group(1)
        now = datetime.now(timezone.utc)
        recent_ts = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        old_ts = (now - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = {
            "machine_name": "desk",
            "samples": [
                {"ts": old_ts, "cursor": "9.00", "other": "1.00"},
                {"ts": recent_ts, "cursor": "12.50", "other": "3.25"},
            ],
        }
        pushed = client.post(
            "/api/v1/push",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert pushed.status_code == 200, pushed.text

        page = client.get("/data").text
        assert 'id="usage-chart"' in page
        assert "Cursor usage (%)" in page
        assert "Other usage (%)" in page
        assert "/static/chart.umd.min.js" in page
        assert "/static/chart.js" in page
        assert "12.50" in page
        assert "3.25" in page
        recent_canonical = (now - timedelta(days=2)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        chart_json = re.search(
            r'id="chart-samples">(.*?)</script>', page, re.S
        )
        assert chart_json, page
        assert recent_canonical in chart_json.group(1)
        old_canonical = (now - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%S")
        assert old_canonical not in chart_json.group(1)
        assert 'aria-current="page"' in page
        redirected = client.get("/chart", follow_redirects=False)
        assert redirected.status_code == 303
        assert redirected.headers["location"] == "/data"


def test_console_logs_include_clock_time():
    access = logging.getLogger("uvicorn.access")
    error = logging.getLogger("uvicorn")
    access_handler = logging.StreamHandler()
    error_handler = logging.StreamHandler()
    access.addHandler(access_handler)
    error.addHandler(error_handler)
    try:
        enable_console_timestamps()
        assert access_handler.formatter is not None
        assert error_handler.formatter is not None
        assert access_handler.formatter.datefmt == "%H:%M:%S"
        assert error_handler.formatter.datefmt == "%H:%M:%S"
        record = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg='%s - "%s %s HTTP/%s" %d',
            args=("127.0.0.1:1", "GET", "/machines", "1.1", 200),
            exc_info=None,
        )
        formatted = access_handler.formatter.format(record)
        assert re.search(r"\d{2}:\d{2}:\d{2}", formatted)
        assert "GET /machines" in formatted
        assert any(isinstance(item, HealthzAccessFilter) for item in access.filters)
        healthz_filter = next(
            item for item in access.filters if isinstance(item, HealthzAccessFilter)
        )
        healthz = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg='%s - "%s %s HTTP/%s" %d',
            args=("127.0.0.1:1", "GET", "/healthz", "1.1", 200),
            exc_info=None,
        )
        healthz_query = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg='%s - "%s %s HTTP/%s" %d',
            args=("127.0.0.1:1", "GET", "/healthz?ready=1", "1.1", 200),
            exc_info=None,
        )
        assert healthz_filter.filter(healthz) is False
        assert healthz_filter.filter(healthz_query) is False
        assert healthz_filter.filter(record) is True
    finally:
        access.removeHandler(access_handler)
        error.removeHandler(error_handler)


def test_startup_logs_version_and_build(tmp_path):
    release = load_release_info()
    messages: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            messages.append(record.getMessage())

    handler = Capture()
    logger = logging.getLogger("uvicorn.error")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        app = make_app(tmp_path)
        with TestClient(app):
            pass
    finally:
        logger.removeHandler(handler)
    assert any(
        release.version in message and release.build_timestamp in message
        for message in messages
    )


def test_first_login_forces_password_change(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        login_page = client.get("/login")
        assert login_page.status_code == 200
        assert "cursorpace01" in login_page.text

        wrong = client.post("/login", data={"password": "nope"})
        assert wrong.status_code == 200
        assert "Incorrect password." in wrong.text

        signed_in = client.post(
            "/login",
            data={"password": DEFAULT_ADMIN_PASSWORD},
            follow_redirects=False,
        )
        assert signed_in.status_code == 303
        assert signed_in.headers["location"] == "/change-password"

        blocked = client.get("/", follow_redirects=False)
        assert blocked.status_code == 303
        assert blocked.headers["location"] == "/change-password"
        assert client.get("/tokens", follow_redirects=False).headers["location"] == (
            "/change-password"
        )
        assert client.get("/chart", follow_redirects=False).headers["location"] == (
            "/change-password"
        )
        assert client.get("/correct", follow_redirects=False).headers["location"] == (
            "/change-password"
        )

        form = client.get("/change-password")
        assert form.status_code == 200
        assert "Choose a new password" in form.text

        keep_default = client.post(
            "/change-password",
            data={
                "password": DEFAULT_ADMIN_PASSWORD,
                "confirm": DEFAULT_ADMIN_PASSWORD,
            },
        )
        assert keep_default.status_code == 200
        assert "default password" in keep_default.text

        mismatch = client.post(
            "/change-password",
            data={"password": "new-secret-1", "confirm": "new-secret-2"},
        )
        assert mismatch.status_code == 200
        assert "do not match" in mismatch.text

        too_short = client.post(
            "/change-password",
            data={"password": "short", "confirm": "short"},
        )
        assert too_short.status_code == 200
        assert "at least" in too_short.text

        saved = client.post(
            "/change-password",
            data={"password": "chosen-admin-pass", "confirm": "chosen-admin-pass"},
            follow_redirects=False,
        )
        assert saved.status_code == 303
        assert saved.headers["location"] == "/"
        assert "Dashboard" in client.get("/").text
        assert "cursorpace01" not in client.get("/login").text

        client.post("/logout")
        still_default = client.post(
            "/login",
            data={"password": DEFAULT_ADMIN_PASSWORD},
            follow_redirects=False,
        )
        assert still_default.status_code == 200
        assert "Incorrect password." in still_default.text

        with_new = client.post(
            "/login",
            data={"password": "chosen-admin-pass"},
            follow_redirects=False,
        )
        assert with_new.status_code == 303
        assert with_new.headers["location"] == "/"


def test_resolve_ui_locale_matches_codes_and_unique_subtags():
    rows = [
        {"code": "en", "label": "English"},
        {"code": "pt-BR", "label": "Português (Brasil)"},
        {"code": "zh-Hans", "label": "简体中文"},
        {"code": "zh-Hant", "label": "繁體中文"},
    ]
    assert resolve_ui_locale("PT-br", available=rows) == "pt-BR"
    assert resolve_ui_locale("pt", available=rows) == "pt-BR"
    assert resolve_ui_locale("zh", available=rows) is None
    assert resolve_ui_locale("zz", available=rows) is None


def test_language_query_sets_cookie_and_resets_locale(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        page = client.get("/login?lang=pt-BR")
        assert page.status_code == 200
        assert page.cookies.get(LANG_COOKIE) == "pt-BR"
        assert 'class="login-top"' in page.text
        assert 'name="lang"' in page.text
        footer = page.text[page.text.find('class="site-footer"'):]
        assert 'name="lang"' not in footer
        assert get_locale() == "en"
        english = client.get("/login?lang=en")
        assert english.cookies.get(LANG_COOKIE) == "en"
        assert "Language" in english.text
        assert "Administrator sign-in" in english.text


def test_login_error_uses_selected_locale(tmp_path):
    locale_path = Path(i18n.__file__).resolve().parent / "locales" / "pt-BR.json"
    previous = locale_path.read_text(encoding="utf-8") if locale_path.is_file() else None
    locale_path.write_text(
        json.dumps(
            {
                "Incorrect password.": "Senha incorreta",
                "Administrator sign-in": "Login administrativo",
            }
        ),
        encoding="utf-8",
    )
    i18n._json_cache.pop("pt-BR", None)
    try:
        app = make_app(tmp_path)
        with TestClient(app) as client:
            page = client.get("/login?lang=pt-BR")
            assert "Login administrativo" in page.text
            assert "Admin login" not in page.text
            wrong = client.post("/login", data={"password": "nope"})
            assert "Senha incorreta" in wrong.text
            assert "Incorrect password." not in wrong.text
    finally:
        if previous is None:
            locale_path.unlink(missing_ok=True)
        else:
            locale_path.write_text(previous, encoding="utf-8")
        i18n._json_cache.pop("pt-BR", None)


SPIKE_SAMPLES = [
    {"ts": "2026-12-21T22:00:01.138830Z", "cursor": "61.5806", "other": "75.3273"},
    {"ts": "2026-12-21T22:49:21.887745Z", "cursor": "76.2592", "other": "75.3273"},
    {"ts": "2026-12-21T23:00:01.184074Z", "cursor": "77.4317", "other": "75.3273"},
    {"ts": "2026-12-22T00:00:00.903448Z", "cursor": "78.4883", "other": "75.3273"},
    {"ts": "2026-12-22T00:56:59.698957Z", "cursor": "81.5175", "other": "75.3273"},
    {"ts": "2026-12-23T10:37:46.892841Z", "cursor": "68.0597", "other": "75.3273"},
]


def _seed_token(client: TestClient) -> str:
    created = client.post("/tokens", data={"name": "desk"}, follow_redirects=True)
    match = re.search(r'class="token">([^<]+)', created.text)
    assert match, created.text
    return match.group(1)


def test_data_correction_requires_login(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        blocked = client.get("/correct", follow_redirects=False)
        preview = client.post("/correct/preview", follow_redirects=False)
        apply = client.post("/correct/apply", follow_redirects=False)
        acknowledge = client.post("/correct/acknowledge", follow_redirects=False)
        assert blocked.status_code == 303
        assert blocked.headers["location"] == "/login"
        assert preview.status_code == 303
        assert preview.headers["location"] == "/login"
        assert apply.status_code == 303
        assert apply.headers["location"] == "/login"
        assert acknowledge.status_code == 303
        assert acknowledge.headers["location"] == "/login"


def test_correct_page_lists_detected_offset_and_preview_apply(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        login(client)
        empty = client.get("/correct").text
        assert "Correct usage samples" in empty
        assert "No temporary offsets detected" in empty

        token = _seed_token(client)
        pushed = client.post(
            "/api/v1/push",
            json={
                "machine_name": "desk",
                "cycle_start_utc": "2026-12-02T21:19:47.000000Z",
                "samples": SPIKE_SAMPLES,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert pushed.status_code == 200, pushed.text

        dash = client.get("/").text
        assert "Some usage samples may need a correction." in dash
        assert 'href="/correct"' in dash
        assert "nav-pill" in dash
        assert ">1</span>" in dash

        data = client.get("/data").text
        assert "Correct usage samples" not in data
        assert "14.6786" not in data

        page = client.get("/correct").text
        assert "14.6786" in page
        assert "Preview correction" in page
        assert 'id="usage-chart"' in page
        assert 'data-highlight="1"' in page
        assert 'id="chart-candidates"' in page
        assert "76.2592" in page
        assert "Keep stored values" in page
        assert "nav-pill" in page

        preview = client.post(
            "/correct/preview",
            data={
                "series": "cursor",
                "start": "2026-12-21T22:49:21Z",
                "end": "2026-12-22T00:56:59Z",
                "offset": "14.6786",
            },
        )
        assert preview.status_code == 200
        assert "Correction preview" in preview.text
        assert "61.5806" in preview.text
        assert "66.8389" in preview.text
        assert 'id="chart-focus"' in preview.text

        refused = client.post(
            "/correct/apply",
            data={
                "series": "cursor",
                "start": "2026-12-21T22:49:21.887745Z",
                "end": "2026-12-22T00:56:59.698957Z",
                "offset": "14.6786",
            },
        )
        assert refused.status_code == 200
        assert "Confirm that this correction updates the stored usage samples." in refused.text

        applied = client.post(
            "/correct/apply",
            data={
                "series": "cursor",
                "start": "2026-12-21T22:49:21.887745Z",
                "end": "2026-12-22T00:56:59.698957Z",
                "offset": "14.6786",
                "confirm": "1",
            },
        )
        assert applied.status_code == 200
        assert "Updated 4 usage samples." in applied.text
        assert "No temporary offsets detected" in applied.text
        assert "nav-pill" not in applied.text

        pulled = client.get(
            "/api/v1/pull", headers={"Authorization": f"Bearer {token}"}
        ).json()
        cursors = {row["ts"]: row["cursor"] for row in pulled["samples"]}
        assert cursors["2026-12-21T22:49:21.887745Z"] == "61.5806"
        assert cursors["2026-12-22T00:56:59.698957Z"] == "66.8389"
        assert cursors["2026-12-23T10:37:46.892841Z"] == "68.0597"

        again = client.post(
            "/api/v1/push",
            json={
                "machine_name": "desk",
                "samples": [
                    {
                        "ts": "2026-12-21T22:49:21.887745Z",
                        "cursor": "76.2592",
                        "other": "75.3273",
                    }
                ],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert again.status_code == 200
        assert again.json()["duplicates"] == 1
        pulled_again = client.get(
            "/api/v1/pull", headers={"Authorization": f"Bearer {token}"}
        ).json()
        kept = {row["ts"]: row["cursor"] for row in pulled_again["samples"]}
        assert kept["2026-12-21T22:49:21.887745Z"] == "61.5806"


def test_acknowledge_silences_correction_notifications(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        login(client)
        token = _seed_token(client)
        pushed = client.post(
            "/api/v1/push",
            json={"machine_name": "desk", "samples": SPIKE_SAMPLES},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert pushed.status_code == 200, pushed.text
        page = client.get("/correct").text
        match = re.search(r'name="candidate_id" value="([^"]+)"', page)
        assert match, page
        candidate_id = match.group(1)

        acked = client.post(
            "/correct/acknowledge",
            data={"candidate_id": candidate_id},
        )
        assert acked.status_code == 200
        assert "Notifications for that interval are silenced." in acked.text
        assert "Silenced" in acked.text
        assert ">Keep stored values</button>" not in acked.text
        assert "nav-pill" not in acked.text
        assert "14.6786" in acked.text

        dash = client.get("/").text
        assert "Some usage samples may need a correction." not in dash
        assert "nav-pill" not in dash

        pulled = client.get(
            "/api/v1/pull", headers={"Authorization": f"Bearer {token}"}
        ).json()
        cursors = {row["ts"]: row["cursor"] for row in pulled["samples"]}
        assert cursors["2026-12-21T22:49:21.887745Z"] == "76.2592"
