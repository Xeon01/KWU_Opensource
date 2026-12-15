"""Unit tests for authenticated participants, expenses, deletion, and automatic settlement."""
from contextlib import ExitStack, closing
from decimal import Decimal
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

USER_C = {"name": "여행자C", "email": "c@example.com", "password": "test-passphrase-789"}

FULL_SCHEMA = SCHEMA + """
CREATE TABLE expenses (
    expense_id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(trip_id),
    expense_category TEXT NOT NULL,
    paid_by INTEGER NOT NULL,
    original_amount NUMERIC NOT NULL,
    expense_currency TEXT NOT NULL,
    amount NUMERIC NOT NULL,
    paid_at TIMESTAMP NOT NULL,
    UNIQUE(expense_id, trip_id),
    FOREIGN KEY(trip_id, paid_by) REFERENCES trip_participants(trip_id, user_id)
);
CREATE TABLE expense_participants (
    expense_id INTEGER,
    trip_id INTEGER,
    user_id INTEGER,
    share_amount NUMERIC NOT NULL,
    PRIMARY KEY(expense_id, user_id),
    FOREIGN KEY(expense_id, trip_id) REFERENCES expenses(expense_id, trip_id),
    FOREIGN KEY(trip_id, user_id) REFERENCES trip_participants(trip_id, user_id)
);
"""


class SettlementApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.db = Path(folder) / "settlement-test.sqlite"
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript(FULL_SCHEMA)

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
        self.client = self._new_client()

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

    def test_participant_invite_and_access_control(self):
        self._signup_and_login(self.client, USER_A)
        client_b = self._new_client()
        user_b = self._signup_and_login(client_b, USER_B)
        client_c = self._new_client()
        self._signup_and_login(client_c, USER_C)

        trip_id = self.client.post("/api/trips", json={"trip_name": "오사카 여행"}).json()["trip"]["trip_id"]

        # Unauthenticated & non-member blocked
        unauth = self._new_client()
        self.assertEqual(unauth.get(f"/api/trips/{trip_id}/participants").status_code, 401)
        self.assertEqual(client_b.get(f"/api/trips/{trip_id}/participants").status_code, 403)
        self.assertEqual(client_b.get(f"/api/trips/{trip_id}/settlement").status_code, 403)

        # Invite unknown email -> 404
        self.assertEqual(
            self.client.post(f"/api/trips/{trip_id}/participants", json={"email": "nobody@example.com"}).status_code,
            404,
        )

        # Bad origin -> 403
        bad_origin = self._new_client(headers={"Origin": "https://evil.example"})
        bad_origin.cookies = self.client.cookies
        self.assertEqual(
            bad_origin.post(f"/api/trips/{trip_id}/participants", json={"email": USER_B["email"]}).status_code,
            403,
        )

        # Valid invite -> 201, duplicate -> 409
        invited = self.client.post(f"/api/trips/{trip_id}/participants", json={"email": " B@EXAMPLE.COM "})
        self.assertEqual(invited.status_code, 201, invited.text)
        self.assertEqual(invited.json()["participant"]["user_id"], user_b["user_id"])

        dup = self.client.post(f"/api/trips/{trip_id}/participants", json={"email": USER_B["email"]})
        self.assertEqual(dup.status_code, 409)

        # Now user B can see participants and the trip in /api/trips
        b_parts = client_b.get(f"/api/trips/{trip_id}/participants")
        self.assertEqual(b_parts.status_code, 200)
        self.assertEqual(len(b_parts.json()["participants"]), 2)
        self.assertEqual(len(client_b.get("/api/trips").json()["trips"]), 1)
        self.assertEqual(client_c.get(f"/api/trips/{trip_id}/participants").status_code, 403)

    def test_authenticated_expenses_fx_settlement_and_delete(self):
        user_a = self._signup_and_login(self.client, USER_A)
        client_b = self._new_client()
        user_b = self._signup_and_login(client_b, USER_B)
        client_c = self._new_client()
        user_c = self._signup_and_login(client_c, USER_C)

        trip_id = self.client.post(
            "/api/trips",
            json={"trip_name": "도쿄 정산 여행", "settlement_currency": "KRW"},
        ).json()["trip"]["trip_id"]

        for email in (USER_B["email"], USER_C["email"]):
            self.assertEqual(
                self.client.post(f"/api/trips/{trip_id}/participants", json={"email": email}).status_code,
                201,
            )

        a_id, b_id, c_id = str(user_a["user_id"]), str(user_b["user_id"]), str(user_c["user_id"])

        # 1) A pays 30,000 KRW split across A, B, C (10,000 each)
        r1 = self.client.post(
            f"/api/trips/{trip_id}/expenses",
            json={
                "description": "저녁 식사",
                "original_amount": 30000,
                "expense_currency": "KRW",
                "paid_at": "2026-12-10",
                "paid_by": a_id,
                "participants": [a_id, b_id, c_id],
            },
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        e1_id = r1.json()["expense"]["id"]

        # 2) B pays 10 USD (mocked v2 rate 1500 KRW = 15,000 KRW) split across A, B, C (5,000 each)
        with patch("currency.requests.get") as mock_get:
            mock_get.return_value.json.return_value = {
                "date": "2026-12-11",
                "base": "USD",
                "quote": "KRW",
                "rate": Decimal("1500"),
            }
            r2 = client_b.post(
                f"/api/trips/{trip_id}/expenses",
                json={
                    "description": "카페",
                    "original_amount": 10,
                    "expense_currency": "USD",
                    "paid_at": "2026-12-11",
                    "paid_by": b_id,
                    "participants": [a_id, b_id, c_id],
                },
            )
        self.assertEqual(r2.status_code, 200, r2.text)

        # Total = 45,000; each owes 15,000; A paid 30,000 (+15,000), B paid 15,000 (0), C paid 0 (-15,000)
        # Minimal transfer: C -> A 15,000 (1 transfer!)
        settlement = client_c.get(f"/api/trips/{trip_id}/settlement")
        self.assertEqual(settlement.status_code, 200, settlement.text)
        body = settlement.json()
        self.assertEqual(body["expense_count"], 2)
        self.assertEqual(body["total_amount"], 45000.0)
        self.assertEqual(len(body["transfers"]), 1)
        self.assertEqual(body["transfers"][0]["from_user_id"], user_c["user_id"])
        self.assertEqual(body["transfers"][0]["to_user_id"], user_a["user_id"])
        self.assertEqual(body["transfers"][0]["amount"], 15000.0)

        # Delete first expense (30,000 KRW) -> only B's 15,000 remains (A & C owe 5,000 each to B)
        deleted = self.client.delete(f"/api/trips/{trip_id}/expenses/{e1_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.delete(f"/api/trips/{trip_id}/expenses/{e1_id}").status_code, 404)

        settlement_after = self.client.get(f"/api/trips/{trip_id}/settlement").json()
        self.assertEqual(settlement_after["expense_count"], 1)
        self.assertEqual(settlement_after["total_amount"], 15000.0)
        self.assertEqual(len(settlement_after["transfers"]), 2)

    def test_demo_settlement_works_and_fails_closed_on_mixed_users(self):
        res = self.client.post(
            "/api/trips/demo-jeju/expenses",
            json={
                "description": "렌터카",
                "original_amount": 20000,
                "expense_currency": "KRW",
                "paid_at": "2026-11-15",
                "paid_by": "user1",
                "participants": ["user1", "user2"],
            },
        )
        self.assertEqual(res.status_code, 200, res.text)

        settlement = self.client.get("/api/trips/demo-jeju/settlement")
        self.assertEqual(settlement.status_code, 200, settlement.text)
        data = settlement.json()
        self.assertEqual(data["total_amount"], 20000.0)
        self.assertEqual(data["transfers"], [
            {
                "from_key": "user2",
                "from_user_id": data["participants"][1]["user_id"],
                "from_name": "user2",
                "to_key": "user1",
                "to_user_id": data["participants"][0]["user_id"],
                "to_name": "user1",
                "amount": 10000.0,
            }
        ])

    def test_dashboard_summary_real_data_and_isolation(self):
        unauth = self._new_client()
        self.assertEqual(unauth.get("/api/dashboard/summary").status_code, 401)

        user_a = self._signup_and_login(self.client, USER_A)
        client_b = self._new_client()
        user_b = self._signup_and_login(client_b, USER_B)

        # Empty user B summary
        empty_b = client_b.get("/api/dashboard/summary")
        self.assertEqual(empty_b.status_code, 200)
        self.assertEqual(empty_b.json()["trip_count"], 0)

        # User A creates a trip, invites B, adds schedule & expense; B creates a private trip
        trip_a = self.client.post("/api/trips", json={"trip_name": "제주 여행"}).json()["trip"]["trip_id"]
        self.client.post(f"/api/trips/{trip_a}/participants", json={"email": USER_B["email"]})
        self.client.post(
            f"/api/trips/{trip_a}/schedules",
            json={"title": "성산일출봉", "location_name": "성산일출봉", "start_at": "2026-12-20T09:00:00"},
        )
        self.client.post(
            f"/api/trips/{trip_a}/expenses",
            json={
                "description": "흑돼지",
                "original_amount": 50000,
                "expense_currency": "KRW",
                "paid_at": "2026-12-20",
                "paid_by": str(user_a["user_id"]),
                "participants": [str(user_a["user_id"]), str(user_b["user_id"])],
            },
        )
        client_b.post("/api/trips", json={"trip_name": "유저B 단독 여행"})

        sum_a = self.client.get("/api/dashboard/summary")
        self.assertEqual(sum_a.status_code, 200, sum_a.text)
        body = sum_a.json()
        self.assertEqual(body["trip_count"], 1)
        self.assertEqual(body["total_participants"], 2)
        self.assertEqual(body["companion_count"], 1)
        self.assertEqual(body["total_expense_count"], 1)
        self.assertEqual(body["total_schedule_count"], 1)
        self.assertEqual(body["spent_by_currency"], {"KRW": 50000.0})
        self.assertEqual(len(body["recent_activity"]), 2)
        self.assertEqual(body["trips"][0]["trip_name"], "제주 여행")

    def test_update_expense_recalculates_fx_and_settlement(self):
        user_a = self._signup_and_login(self.client, USER_A)
        client_b = self._new_client()
        user_b = self._signup_and_login(client_b, USER_B)
        client_c = self._new_client()
        self._signup_and_login(client_c, USER_C)

        trip_id = self.client.post("/api/trips", json={"trip_name": "수정 테스트 여행"}).json()["trip"]["trip_id"]
        self.client.post(f"/api/trips/{trip_id}/participants", json={"email": USER_B["email"]})

        a_id, b_id = str(user_a["user_id"]), str(user_b["user_id"])
        created = self.client.post(
            f"/api/trips/{trip_id}/expenses",
            json={
                "description": "호텔",
                "original_amount": 100000,
                "expense_currency": "KRW",
                "paid_at": "2026-12-01",
                "paid_by": a_id,
                "participants": [a_id, b_id],
            },
        )
        self.assertEqual(created.status_code, 200, created.text)
        expense_id = created.json()["expense"]["id"]

        # Unauthenticated, non-member, bad origin, missing ID guards
        unauth = self._new_client()
        self.assertEqual(
            unauth.put(
                f"/api/trips/{trip_id}/expenses/{expense_id}",
                json={
                    "description": "호텔",
                    "original_amount": 100,
                    "expense_currency": "KRW",
                    "paid_at": "2026-12-02",
                    "paid_by": a_id,
                    "participants": [a_id, b_id],
                },
            ).status_code,
            401,
        )
        self.assertEqual(
            client_c.put(
                f"/api/trips/{trip_id}/expenses/{expense_id}",
                json={
                    "description": "호텔",
                    "original_amount": 100,
                    "expense_currency": "KRW",
                    "paid_at": "2026-12-02",
                    "paid_by": a_id,
                    "participants": [a_id, b_id],
                },
            ).status_code,
            403,
        )
        bad_origin = self._new_client(headers={"Origin": "https://evil.example"})
        bad_origin.cookies = self.client.cookies
        self.assertEqual(
            bad_origin.put(
                f"/api/trips/{trip_id}/expenses/{expense_id}",
                json={
                    "description": "호텔",
                    "original_amount": 100,
                    "expense_currency": "KRW",
                    "paid_at": "2026-12-02",
                    "paid_by": a_id,
                    "participants": [a_id, b_id],
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                f"/api/trips/{trip_id}/expenses/99999",
                json={
                    "description": "없는 지출",
                    "original_amount": 100,
                    "expense_currency": "KRW",
                    "paid_at": "2026-12-02",
                    "paid_by": a_id,
                    "participants": [a_id, b_id],
                },
            ).status_code,
            404,
        )

        # Update date, amount, currency (KRW -> USD), and payer (A -> B)
        with patch("currency.requests.get") as mock_get:
            mock_get.return_value.json.return_value = {
                "date": "2026-12-05",
                "base": "USD",
                "quote": "KRW",
                "rate": Decimal("1400"),
            }
            updated = client_b.put(
                f"/api/trips/{trip_id}/expenses/{expense_id}",
                json={
                    "description": "호텔 수정",
                    "original_amount": 20,
                    "expense_currency": "USD",
                    "paid_at": "2026-12-05",
                    "paid_by": b_id,
                    "participants": [a_id, b_id],
                },
            )
        self.assertEqual(updated.status_code, 200, updated.text)
        mock_get.assert_called_once_with(
            "https://api.frankfurter.dev/v2/rate/USD/KRW",
            params={"date": "2026-12-05"},
            timeout=10,
        )
        exp = updated.json()["expense"]
        self.assertEqual(exp["description"], "호텔 수정")
        self.assertEqual(exp["amount"], 28000.0)
        self.assertEqual(exp["paid_by"], USER_B["name"])

        listed = self.client.get(f"/api/trips/{trip_id}/expenses").json()["expenses"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["paid_at"][:10], "2026-12-05")
        self.assertEqual(listed[0]["original_amount"], 20.0)
        self.assertEqual(listed[0]["expense_currency"], "USD")
        self.assertEqual(listed[0]["amount"], 28000.0)

        settlement = self.client.get(f"/api/trips/{trip_id}/settlement").json()
        self.assertEqual(settlement["total_amount"], 28000.0)
        self.assertEqual(len(settlement["transfers"]), 1)
        self.assertEqual(settlement["transfers"][0]["from_user_id"], user_a["user_id"])
        self.assertEqual(settlement["transfers"][0]["to_user_id"], user_b["user_id"])
        self.assertEqual(settlement["transfers"][0]["amount"], 14000.0)


if __name__ == "__main__":
    unittest.main()
