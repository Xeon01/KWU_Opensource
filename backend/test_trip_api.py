"""Unit tests for POST /api/trips and trip listing integration."""
from contextlib import ExitStack, closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth_routes
import auth_service
import database
import main
import schedule_service
from test_schedule_api import (
    BASE,
    ConnectionAdapter,
    ORIGIN,
    SCHEMA,
    USER_A,
    USER_B,
)


class TripApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.db = Path(folder) / "trip-test.sqlite"
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript(SCHEMA)

        for module in (database, auth_service, schedule_service, main):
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

    def _new_client(self, *, headers=None):
        hdrs = {"Origin": ORIGIN} if headers is None else headers
        return self.stack.enter_context(
            TestClient(main.app, base_url=BASE, headers=hdrs, client=("127.0.0.1", 12345))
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

    def test_create_trip_and_list_and_schedule(self):
        self._signup_and_login(self.client, USER_A)

        created = self.client.post(
            "/api/trips",
            json={"trip_name": "  도쿄 여행  ", "settlement_currency": "jpy"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.headers["cache-control"], "no-store")
        trip = created.json()["trip"]
        self.assertGreater(trip["trip_id"], 0)
        self.assertEqual(trip["trip_name"], "도쿄 여행")
        self.assertEqual(trip["settlement_currency"], "JPY")

        listed = self.client.get("/api/trips")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["trips"], [trip])

        schedule = self.client.post(
            f"/api/trips/{trip['trip_id']}/schedules",
            json={
                "title": "나리타 도착",
                "category": "transport",
                "start_at": "2026-12-20T10:00:00",
                "end_at": "2026-12-20T11:30:00",
            },
        )
        self.assertEqual(schedule.status_code, 201, schedule.text)

    def test_create_trip_defaults_currency_to_krw(self):
        self._signup_and_login(self.client, USER_A)

        created = self.client.post("/api/trips", json={"trip_name": "부산 주말 여행"})
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["trip"]["settlement_currency"], "KRW")

    def test_create_trip_validation_errors(self):
        self._signup_and_login(self.client, USER_A)

        self.assertEqual(
            self.client.post("/api/trips", json={"trip_name": "   "}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/trips", json={"trip_name": "가" * 101}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/trips", json={"trip_name": "여행", "settlement_currency": "123"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/trips", json={"trip_name": "여행", "settlement_currency": "US"}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/trips", json={"trip_name": "여행", "trip_user_id": 99}
            ).status_code,
            422,
        )

    def test_create_trip_requires_auth_and_origin(self):
        unauth = self.client.post("/api/trips", json={"trip_name": "비로그인 여행"})
        self.assertEqual(unauth.status_code, 401)

        self._signup_and_login(self.client, USER_A)
        res = self.client.post("/api/trips", json={"trip_name": "유저A 여행"})
        self.assertEqual(res.status_code, 201)

        no_origin = self._new_client(headers={})
        no_origin.cookies = self.client.cookies
        self.assertEqual(
            no_origin.post("/api/trips", json={"trip_name": "출처 없음"}).status_code,
            403,
        )

        wrong_origin = self._new_client(headers={"Origin": "https://evil.example"})
        wrong_origin.cookies = self.client.cookies
        self.assertEqual(
            wrong_origin.post("/api/trips", json={"trip_name": "잘못된 출처"}).status_code,
            403,
        )

        other_client = self._new_client()
        self._signup_and_login(other_client, USER_B)
        other_list = other_client.get("/api/trips")
        self.assertEqual(other_list.status_code, 200)
        self.assertEqual(other_list.json()["trips"], [])

    def test_create_trip_db_failure_sanitized(self):
        self._signup_and_login(self.client, USER_A)

        with patch.object(
            main,
            "get_db_connection",
            side_effect=RuntimeError("secret db detail"),
        ):
            res = self.client.post("/api/trips", json={"trip_name": "오류 테스트"})
            self.assertEqual(res.status_code, 503)
            self.assertEqual(res.headers["cache-control"], "no-store")
            self.assertNotIn("secret db detail", res.text)


if __name__ == "__main__":
    unittest.main()
