"""Run real FastAPI schedule routes with a disposable SQLite adapter for MySQL SQL calls."""
from contextlib import ExitStack, closing
from datetime import datetime
from decimal import Decimal
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth_routes
import auth_service
import main
import schedule_service

ORIGIN = "http://localhost:5173"
BASE = "http://localhost:8000"
USER_A = {"name": "여행자A", "email": "a@example.com", "password": "test-passphrase-123"}
USER_B = {"name": "여행자B", "email": "b@example.com", "password": "test-passphrase-456"}

SCHEMA = """
CREATE TABLE users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_password TEXT NOT NULL,
    user_name TEXT NOT NULL,
    user_email TEXT COLLATE NOCASE UNIQUE,
    demo_key TEXT UNIQUE
);
CREATE TABLE auth_sessions (
    session_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE trips (
    trip_id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_name TEXT NOT NULL,
    trip_user_id INTEGER NOT NULL REFERENCES users(user_id),
    settlement_currency TEXT NOT NULL DEFAULT 'KRW',
    demo_key TEXT UNIQUE
);
CREATE TABLE trip_participants (
    trip_id INTEGER REFERENCES trips(trip_id),
    user_id INTEGER REFERENCES users(user_id),
    PRIMARY KEY (trip_id, user_id)
);
CREATE TABLE schedules (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(trip_id) ON DELETE CASCADE,
    created_by INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    location_name TEXT NULL,
    latitude NUMERIC NULL,
    longitude NUMERIC NULL,
    start_at TIMESTAMP NOT NULL,
    end_at TIMESTAMP NOT NULL,
    all_day INTEGER NOT NULL DEFAULT 0,
    color TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (trip_id, created_by) REFERENCES trip_participants(trip_id, user_id)
);
"""


class DuplicateKeyForTest(Exception):
    errno = 1062


class CursorAdapter:
    def __init__(self, cursor):
        self.raw = cursor

    def execute(self, sql, parameters=()):
        sql = re.sub(r"\s+FOR UPDATE\s*$", "", sql, flags=re.I)
        sql = sql.replace("BINARY user_password", "user_password")
        sql = sql.replace(
            "DATE_ADD(UTC_TIMESTAMP(6), INTERVAL 8 HOUR)",
            "strftime('%Y-%m-%d %H:%M:%f','now','+8 hours')",
        )
        sql = sql.replace("UTC_TIMESTAMP(6)", "strftime('%Y-%m-%d %H:%M:%f','now')")
        sql = sql.replace(
            "ON DUPLICATE KEY UPDATE user_id = user_id",
            "ON CONFLICT(demo_key) DO NOTHING",
        )
        sql = sql.replace(
            "ON DUPLICATE KEY UPDATE trip_id = trip_id",
            "ON CONFLICT(demo_key) DO NOTHING",
        )
        sql = sql.replace("%s", "?")
        args = tuple(
            str(x)
            if isinstance(x, Decimal)
            else x.isoformat(sep=" ")
            if isinstance(x, datetime)
            else x
            for x in parameters
        )
        try:
            self.raw.execute(sql, args)
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise DuplicateKeyForTest() from exc
            raise

    @property
    def lastrowid(self):
        return self.raw.lastrowid

    @property
    def rowcount(self):
        return self.raw.rowcount

    def fetchone(self):
        row = self.raw.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(row) for row in self.raw.fetchall()]

    def close(self):
        self.raw.close()


class ConnectionAdapter:
    def __init__(self, db_file):
        self.raw = sqlite3.connect(db_file)
        self.raw.row_factory = sqlite3.Row
        self.raw.execute("PRAGMA foreign_keys = ON")

    def cursor(self, dictionary=False):
        return CursorAdapter(self.raw.cursor())

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


class ScheduleApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.db = Path(folder) / "schedule-test.sqlite"
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript(SCHEMA)

        for module in (auth_service, schedule_service, main):
            self.stack.enter_context(
                patch.object(
                    module,
                    "get_db_connection",
                    side_effect=lambda: ConnectionAdapter(self.db),
                )
            )
        self.stack.enter_context(
            patch.dict(
                os.environ,
                {
                    "NTRIP_COOKIE_SECURE": "0",
                    "NTRIP_ENABLE_DEMO": "1",
                    "NTRIP_FRONTEND_ORIGINS": ORIGIN,
                },
            )
        )
        auth_routes._attempts.clear()
        self.addCleanup(auth_routes._attempts.clear)
        self.client = self.stack.enter_context(
            TestClient(
                main.app,
                base_url=BASE,
                headers={"Origin": ORIGIN},
                client=("127.0.0.1", 12345),
            )
        )

    def sql(self, query, params=()):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            cursor = conn.execute(query, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.commit()
            return rows
        finally:
            conn.close()

    def _new_client(self, *, client_addr=("127.0.0.1", 12345), headers=None):
        hdrs = {"Origin": ORIGIN} if headers is None else headers
        return self.stack.enter_context(
            TestClient(main.app, base_url=BASE, headers=hdrs, client=client_addr)
        )

    def _signup_and_login(self, client, user_payload):
        res = client.post("/api/auth/signup", json=user_payload)
        self.assertEqual(res.status_code, 201, res.text)
        user = res.json()["user"]
        login = client.post(
            "/api/auth/login",
            json={"email": user_payload["email"], "password": user_payload["password"]},
        )
        self.assertEqual(login.status_code, 200, login.text)
        return user

    def _create_trip(self, owner_id: int, name: str = "가을 제주 여행", extra_members=()):
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            cur = conn.execute(
                "INSERT INTO trips (trip_name, trip_user_id, settlement_currency) VALUES (?, ?, 'KRW')",
                (name, owner_id),
            )
            trip_id = cur.lastrowid
            conn.execute(
                "INSERT INTO trip_participants (trip_id, user_id) VALUES (?, ?)",
                (trip_id, owner_id),
            )
            for member_id in extra_members:
                conn.execute(
                    "INSERT INTO trip_participants (trip_id, user_id) VALUES (?, ?)",
                    (trip_id, member_id),
                )
            conn.commit()
            return trip_id
        finally:
            conn.close()

    def test_list_my_trips_requires_session_and_never_lists_demo_or_other_trips(self):
        self.assertEqual(self.client.get("/api/trips").status_code, 401)
        user_a = self._signup_and_login(self.client, USER_A)
        client_b = self._new_client()
        user_b = self._signup_and_login(client_b, USER_B)
        self.assertEqual(self.client.get("/api/trips").json(), {"trips": []})

        private_a = self._create_trip(user_a["user_id"], "A 여행")
        shared = self._create_trip(user_b["user_id"], "공동 여행", (user_a["user_id"],))
        private_b = self._create_trip(user_b["user_id"], "B 여행")
        demo = self._create_trip(user_a["user_id"], "데모")
        self.sql("UPDATE trips SET demo_key = 'test-demo' WHERE trip_id = ?", (demo,))

        result = self.client.get("/api/trips")
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertEqual(result.json(), {"trips": [
            {"trip_id": shared, "trip_name": "공동 여행", "settlement_currency": "KRW"},
            {"trip_id": private_a, "trip_name": "A 여행", "settlement_currency": "KRW"},
        ]})
        self.assertEqual([trip["trip_id"] for trip in client_b.get("/api/trips").json()["trips"]],
                         [private_b, shared])

    def test_categories_endpoint(self):
        res = self.client.get("/api/schedules/categories")
        self.assertEqual(res.status_code, 200)
        cats = res.json()["categories"]
        codes = [item["code"] for item in cats]
        self.assertEqual(
            codes,
            ["general", "transport", "lodging", "food", "sightseeing", "shopping"],
        )
        for item in cats:
            self.assertIn("label", item)
            self.assertRegex(item["default_color"], r"^#[0-9A-F]{6}$")

    def test_authenticated_trip_full_crud_lifecycle(self):
        user = self._signup_and_login(self.client, USER_A)
        trip_id = self._create_trip(user["user_id"])

        created = self.client.post(
            f"/api/trips/{trip_id}/schedules",
            json={
                "title": "  성산일출봉 일출  ",
                "description": "이른 아침 등반",
                "category": "sightseeing",
                "location_name": "성산일출봉",
                "latitude": 33.458056,
                "longitude": 126.9425,
                "start_at": "2026-11-13T06:30:00",
                "end_at": "2026-11-13T08:30:00",
                "all_day": False,
                "color": "#059669",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.headers["cache-control"], "no-store")
        item = created.json()["schedule"]
        sid = item["id"]
        self.assertEqual(item["title"], "성산일출봉 일출")
        self.assertEqual(item["trip_id"], str(trip_id))
        self.assertEqual(item["database_trip_id"], trip_id)
        self.assertEqual(item["created_by"], USER_A["name"])
        self.assertEqual(item["created_by_id"], user["user_id"])
        self.assertEqual(item["effective_color"], "#059669")
        self.assertAlmostEqual(item["latitude"], 33.458056)

        listed = self.client.get(f"/api/trips/{trip_id}/schedules")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["schedules"]), 1)

        fetched = self.client.get(f"/api/trips/{trip_id}/schedules/{sid}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["schedule"]["id"], sid)

        replaced = self.client.put(
            f"/api/trips/{trip_id}/schedules/{sid}",
            json={
                "title": "우도 페리 탑승",
                "category": "transport",
                "start_at": "2026-11-13T09:00",
            },
        )
        self.assertEqual(replaced.status_code, 200, replaced.text)
        rep_item = replaced.json()["schedule"]
        self.assertEqual(rep_item["title"], "우도 페리 탑승")
        self.assertEqual(rep_item["category"], "transport")
        self.assertIsNone(rep_item["description"])
        self.assertIsNone(rep_item["location_name"])
        self.assertIsNone(rep_item["color"])
        self.assertEqual(rep_item["effective_color"], "#3B82F6")
        self.assertEqual(rep_item["end_at"], "2026-11-13T10:00:00")

        patched = self.client.patch(
            f"/api/trips/{trip_id}/schedules/{sid}",
            json={
                "start_at": "2026-11-13T09:30:00",
                "end_at": "2026-11-13T11:00:00",
                "description": "현장 매표",
                "location_name": "성산포항",
            },
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        p_item = patched.json()["schedule"]
        self.assertEqual(p_item["title"], "우도 페리 탑승")
        self.assertEqual(p_item["start_at"], "2026-11-13T09:30:00")
        self.assertEqual(p_item["end_at"], "2026-11-13T11:00:00")
        self.assertEqual(p_item["description"], "현장 매표")
        self.assertEqual(p_item["location_name"], "성산포항")

        cleared = self.client.patch(
            f"/api/trips/{trip_id}/schedules/{sid}",
            json={"description": None, "location_name": None},
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["schedule"]["description"])
        self.assertIsNone(cleared.json()["schedule"]["location_name"])

        deleted = self.client.delete(f"/api/trips/{trip_id}/schedules/{sid}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(deleted.content, b"")
        self.assertEqual(self.client.get(f"/api/trips/{trip_id}/schedules/{sid}").status_code, 404)

    def test_calendar_view_monthly_and_custom_range_with_multiday(self):
        user = self._signup_and_login(self.client, USER_A)
        trip_id = self._create_trip(user["user_id"])

        # 1. Single-day timed schedule
        self.assertEqual(
            self.client.post(
                f"/api/trips/{trip_id}/schedules",
                json={
                    "title": "점심 흑돼지",
                    "category": "food",
                    "start_at": "2026-11-12T12:00:00",
                    "end_at": "2026-11-12T13:30:00",
                },
            ).status_code,
            201,
        )
        # 2. Single-day all-day schedule on same day (should sort before timed)
        self.assertEqual(
            self.client.post(
                f"/api/trips/{trip_id}/schedules",
                json={
                    "title": "제주 도착일",
                    "category": "general",
                    "start_at": "2026-11-12",
                    "all_day": True,
                },
            ).status_code,
            201,
        )
        # 3. Multi-day all-day schedule crossing month boundary Nov -> Dec
        self.assertEqual(
            self.client.post(
                f"/api/trips/{trip_id}/schedules",
                json={
                    "title": "서귀포 숙소 체크인",
                    "category": "lodging",
                    "start_at": "2026-11-29",
                    "end_at": "2026-12-02",
                    "all_day": True,
                },
            ).status_code,
            201,
        )
        # 4. Outside-range schedule (October)
        self.assertEqual(
            self.client.post(
                f"/api/trips/{trip_id}/schedules",
                json={
                    "title": "사전 항공권 예약",
                    "category": "transport",
                    "start_at": "2026-10-15T10:00:00",
                },
            ).status_code,
            201,
        )

        nov = self.client.get(f"/api/trips/{trip_id}/schedules/calendar?year=2026&month=11")
        self.assertEqual(nov.status_code, 200, nov.text)
        body = nov.json()
        self.assertEqual(
            body["range"],
            {"start": "2026-11-01", "end": "2026-11-30", "year": 2026, "month": 11},
        )
        self.assertEqual(body["summary"]["total_count"], 3)
        self.assertEqual(body["summary"]["days_with_schedules"], 3)
        self.assertEqual(body["summary"]["by_category"], {"general": 1, "food": 1, "lodging": 1})

        # Verify FullCalendar exclusive end dates for all-day events
        events_by_title = {e["title"]: e for e in body["events"]}
        self.assertEqual(events_by_title["제주 도착일"]["start"], "2026-11-12")
        self.assertEqual(events_by_title["제주 도착일"]["end"], "2026-11-13")
        self.assertTrue(events_by_title["제주 도착일"]["allDay"])
        self.assertEqual(events_by_title["서귀포 숙소 체크인"]["start"], "2026-11-29")
        self.assertEqual(events_by_title["서귀포 숙소 체크인"]["end"], "2026-12-03")
        self.assertFalse(events_by_title["점심 흑돼지"]["allDay"])
        self.assertEqual(events_by_title["점심 흑돼지"]["start"], "2026-11-12T12:00:00")

        # Verify days map clamped to November and sorted (all_day first)
        self.assertEqual(list(body["days"].keys()), ["2026-11-12", "2026-11-29", "2026-11-30"])
        self.assertEqual(
            [item["title"] for item in body["days"]["2026-11-12"]],
            ["제주 도착일", "점심 흑돼지"],
        )

        # Custom range crossing month boundary with category filter
        custom = self.client.get(
            f"/api/trips/{trip_id}/schedules/calendar?start=2026-11-30&end=2026-12-03&category=lodging"
        )
        self.assertEqual(custom.status_code, 200, custom.text)
        c_body = custom.json()
        self.assertEqual(
            c_body["range"],
            {"start": "2026-11-30", "end": "2026-12-03", "year": None, "month": None},
        )
        self.assertEqual(
            list(c_body["days"].keys()),
            ["2026-11-30", "2026-12-01", "2026-12-02"],
        )
        self.assertEqual(c_body["summary"]["total_count"], 1)

        # Invalid calendar query combinations
        for query in (
            "",
            "year=2026",
            "month=11",
            "year=2026&month=13",
            "year=2026&month=11&start=2026-11-01&end=2026-11-30",
            "start=2026-11-10&end=2026-11-05",
            "start=2026-01-01&end=2027-01-05",
        ):
            with self.subTest(query=query):
                res = self.client.get(f"/api/trips/{trip_id}/schedules/calendar?{query}")
                self.assertEqual(res.status_code, 400)

    def test_list_filtering_overlap_category_and_keyword_escaping(self):
        user = self._signup_and_login(self.client, USER_A)
        trip_id = self._create_trip(user["user_id"])

        self.assertEqual(
            self.client.post(
                f"/api/trips/{trip_id}/schedules",
                json={
                    "title": "렌터카 50%_할인 이용",
                    "category": "transport",
                    "start_at": "2026-11-10T10:00:00",
                    "end_at": "2026-11-15T18:00:00",
                },
            ).status_code,
            201,
        )
        self.assertEqual(
            self.client.post(
                f"/api/trips/{trip_id}/schedules",
                json={
                    "title": "렌터카 5000할인 행사",
                    "category": "shopping",
                    "start_at": "2026-11-12T11:00:00",
                    "end_at": "2026-11-12T12:00:00",
                },
            ).status_code,
            201,
        )

        # Overlap query for mid-trip dates should include the Nov 10-15 spanning schedule
        overlap = self.client.get(
            f"/api/trips/{trip_id}/schedules?start=2026-11-13&end=2026-11-14"
        )
        self.assertEqual(overlap.status_code, 200)
        self.assertEqual(len(overlap.json()["schedules"]), 1)
        self.assertEqual(overlap.json()["schedules"][0]["title"], "렌터카 50%_할인 이용")

        # LIKE wildcard escaping: '50%_' must not match '5000'
        escaped = self.client.get(
            f"/api/trips/{trip_id}/schedules",
            params={"q": "50%_"},
        )
        self.assertEqual(escaped.status_code, 200)
        self.assertEqual(len(escaped.json()["schedules"]), 1)
        self.assertEqual(escaped.json()["schedules"][0]["title"], "렌터카 50%_할인 이용")

        # Category filter
        cat = self.client.get(f"/api/trips/{trip_id}/schedules?category=shopping")
        self.assertEqual(cat.status_code, 200)
        self.assertEqual(len(cat.json()["schedules"]), 1)

        # SQL injection attempt in search query
        sqli = self.client.get(
            f"/api/trips/{trip_id}/schedules",
            params={"q": "x' OR 1=1 --"},
        )
        self.assertEqual(sqli.status_code, 200)
        self.assertEqual(sqli.json()["schedules"], [])

    def test_validation_rules(self):
        user = self._signup_and_login(self.client, USER_A)
        trip_id = self._create_trip(user["user_id"])

        bad_400_cases = [
            {"title": "   ", "start_at": "2026-11-12T10:00:00"},
            {
                "title": "역전 시간",
                "start_at": "2026-11-12T15:00:00",
                "end_at": "2026-11-12T14:00:00",
            },
            {"title": "시간대 포함", "start_at": "2026-11-12T10:00:00+09:00"},
            {"title": "잘못된 카테고리", "start_at": "2026-11-12", "category": "invalid"},
            {"title": "잘못된 색상", "start_at": "2026-11-12", "color": "#12345"},
            {"title": "위도만 입력", "start_at": "2026-11-12", "latitude": 33.4},
            {
                "title": "위도 범위 초과",
                "start_at": "2026-11-12",
                "latitude": 91.0,
                "longitude": 126.9,
            },
            {
                "title": "경도 범위 초과",
                "start_at": "2026-11-12",
                "latitude": 33.4,
                "longitude": -181.0,
            },
        ]
        for payload in bad_400_cases:
            with self.subTest(title=payload.get("title")):
                res = self.client.post(f"/api/trips/{trip_id}/schedules", json=payload)
                self.assertEqual(res.status_code, 400, res.text)

        # Extra unknown field -> 422
        extra = self.client.post(
            f"/api/trips/{trip_id}/schedules",
            json={"title": "추가 필드", "start_at": "2026-11-12", "unknown": "bad"},
        )
        self.assertEqual(extra.status_code, 422)

        # Default end_at for timed (+1h) and all_day (23:59:59)
        timed = self.client.post(
            f"/api/trips/{trip_id}/schedules",
            json={"title": "1시간 기본", "start_at": "2026-11-12T10:00:00"},
        )
        self.assertEqual(timed.status_code, 201)
        self.assertEqual(timed.json()["schedule"]["end_at"], "2026-11-12T11:00:00")

        all_day = self.client.post(
            f"/api/trips/{trip_id}/schedules",
            json={"title": "종일 기본", "start_at": "2026-11-12", "all_day": True},
        )
        self.assertEqual(all_day.status_code, 201)
        self.assertEqual(all_day.json()["schedule"]["start_at"], "2026-11-12T00:00:00")
        self.assertEqual(all_day.json()["schedule"]["end_at"], "2026-11-12T23:59:59")

    def test_auth_authorization_isolation_and_csrf(self):
        # Unauthenticated
        self.assertEqual(self.client.get("/api/trips/1/schedules").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/trips/1/schedules",
                json={"title": "무인증", "start_at": "2026-11-12"},
            ).status_code,
            401,
        )

        client_a = self._new_client()
        user_a = self._signup_and_login(client_a, USER_A)
        trip_a1 = self._create_trip(user_a["user_id"], name="여행 A1")
        trip_a2 = self._create_trip(user_a["user_id"], name="여행 A2")

        created = client_a.post(
            f"/api/trips/{trip_a1}/schedules",
            json={"title": "A1 전용 일정", "start_at": "2026-11-12"},
        )
        self.assertEqual(created.status_code, 201)
        sid = created.json()["schedule"]["id"]

        # Cross-trip schedule access -> 404
        self.assertEqual(
            client_a.get(f"/api/trips/{trip_a2}/schedules/{sid}").status_code,
            404,
        )
        self.assertEqual(
            client_a.delete(f"/api/trips/{trip_a2}/schedules/{sid}").status_code,
            404,
        )

        # Non-participant user B -> 403
        client_b = self._new_client()
        self._signup_and_login(client_b, USER_B)
        self.assertEqual(client_b.get(f"/api/trips/{trip_a1}/schedules").status_code, 403)
        self.assertEqual(
            client_b.get(f"/api/trips/{trip_a1}/schedules/calendar?year=2026&month=11").status_code,
            403,
        )
        self.assertEqual(
            client_b.post(
                f"/api/trips/{trip_a1}/schedules",
                json={"title": "권한 없음", "start_at": "2026-11-12"},
            ).status_code,
            403,
        )

        # CSRF check on mutations
        for origin in ("https://evil.example", "null"):
            self.assertEqual(
                client_a.post(
                    f"/api/trips/{trip_a1}/schedules",
                    json={"title": "CSRF", "start_at": "2026-11-12"},
                    headers={"Origin": origin},
                ).status_code,
                403,
            )
            self.assertEqual(
                client_a.patch(
                    f"/api/trips/{trip_a1}/schedules/{sid}",
                    json={"title": "CSRF"},
                    headers={"Origin": origin},
                ).status_code,
                403,
            )
            self.assertEqual(
                client_a.delete(
                    f"/api/trips/{trip_a1}/schedules/{sid}",
                    headers={"Origin": origin},
                ).status_code,
                403,
            )

        # Numeric ID of demo-jeju trip must NOT be accessible via authenticated numeric route
        demo_book = self.client.post(
            "/api/trips/demo-jeju/expense-book",
            json={"participants": ["user1", "user2"], "settlement_currency": "KRW"},
        )
        self.assertEqual(demo_book.status_code, 200)
        demo_db_id = demo_book.json()["database_trip_id"]
        self.assertEqual(
            client_a.get(f"/api/trips/{demo_db_id}/schedules").status_code,
            404,
        )

    def test_demo_trip_schedule_and_fail_closed(self):
        with patch.dict(os.environ, {"NTRIP_ENABLE_DEMO": "0"}):
            self.assertEqual(
                self.client.get("/api/trips/demo-jeju/schedules").status_code,
                404,
            )
        remote = self._new_client(client_addr=("192.0.2.1", 1234))
        self.assertEqual(remote.get("/api/trips/demo-jeju/schedules").status_code, 403)

        no_origin = self._new_client(headers={})
        self.assertEqual(no_origin.get("/api/trips/demo-jeju/schedules").status_code, 403)

        created = self.client.post(
            "/api/trips/demo-jeju/schedules",
            json={
                "title": "한라산 어리목 탐방",
                "category": "sightseeing",
                "start_at": "2026-11-14T09:00:00",
                "end_at": "2026-11-14T15:00:00",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        sid = created.json()["schedule"]["id"]
        demo_db_id = created.json()["schedule"]["database_trip_id"]
        self.assertEqual(created.json()["schedule"]["trip_id"], "demo-jeju")

        cal = self.client.get("/api/trips/demo-jeju/schedules/calendar?year=2026&month=11")
        self.assertEqual(cal.status_code, 200)
        self.assertEqual(cal.json()["summary"]["total_count"], 1)

        patched = self.client.patch(
            f"/api/trips/demo-jeju/schedules/{sid}",
            json={"title": "한라산 영실 탐방"},
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["schedule"]["title"], "한라산 영실 탐방")

        # Mixed real user in demo trip must fail closed with 409
        real_id = self.client.post("/api/auth/signup", json=USER_A).json()["user"]["user_id"]
        self.sql(
            "INSERT INTO trip_participants (trip_id, user_id) VALUES (?, ?)",
            (demo_db_id, real_id),
        )
        self.assertEqual(self.client.get("/api/trips/demo-jeju/schedules").status_code, 409)

    def test_database_failure_is_sanitized(self):
        user = self._signup_and_login(self.client, USER_A)
        trip_id = self._create_trip(user["user_id"])

        with patch.object(
            schedule_service,
            "get_db_connection",
            side_effect=RuntimeError("private schedule db diagnostic"),
        ):
            res = self.client.get(f"/api/trips/{trip_id}/schedules")
            self.assertEqual(res.status_code, 503)
            self.assertNotIn("private schedule db diagnostic", res.text)
            self.assertEqual(res.headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
