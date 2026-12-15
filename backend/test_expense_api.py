"""Tests for expense API amount/Decimal, paid_at validation, and FX error status codes."""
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
import requests

import auth_routes
from currency import getCurrencyfromTime, parse_payment_datetime
from expense import ExpenseBook
from expense_service import CurrencyServiceError, register_expense
import main

ORIGIN = "http://localhost:5173"
BASE = "http://localhost:8000"
DEMO_EXPENSES = "/api/trips/demo-jeju/expenses"

SCHEMA = """
CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, user_password TEXT NOT NULL,
    user_name TEXT NOT NULL, user_email TEXT COLLATE NOCASE UNIQUE, demo_key TEXT UNIQUE);
CREATE TABLE trips (trip_id INTEGER PRIMARY KEY AUTOINCREMENT, trip_name TEXT NOT NULL,
    trip_user_id INTEGER NOT NULL REFERENCES users(user_id), settlement_currency TEXT NOT NULL, demo_key TEXT UNIQUE);
CREATE TABLE trip_participants (trip_id INTEGER REFERENCES trips(trip_id), user_id INTEGER REFERENCES users(user_id), PRIMARY KEY(trip_id,user_id));
CREATE TABLE expenses (expense_id INTEGER PRIMARY KEY AUTOINCREMENT, trip_id INTEGER NOT NULL,
    expense_category TEXT NOT NULL, paid_by INTEGER NOT NULL, original_amount NUMERIC NOT NULL,
    expense_currency TEXT NOT NULL, amount NUMERIC NOT NULL, paid_at TIMESTAMP NOT NULL,
    UNIQUE(expense_id,trip_id), FOREIGN KEY(trip_id,paid_by) REFERENCES trip_participants(trip_id,user_id));
CREATE TABLE expense_participants (expense_id INTEGER, trip_id INTEGER, user_id INTEGER, share_amount NUMERIC NOT NULL,
    PRIMARY KEY(expense_id,user_id), FOREIGN KEY(expense_id,trip_id) REFERENCES expenses(expense_id,trip_id),
    FOREIGN KEY(trip_id,user_id) REFERENCES trip_participants(trip_id,user_id));
"""


class _CursorAdapter:
    def __init__(self, cursor):
        self.raw = cursor

    def execute(self, sql, parameters=()):
        sql = re.sub(r"\s+FOR UPDATE\s*$", "", sql, flags=re.I)
        sql = sql.replace("ON DUPLICATE KEY UPDATE user_id = user_id", "ON CONFLICT(demo_key) DO NOTHING")
        sql = sql.replace("ON DUPLICATE KEY UPDATE trip_id = trip_id", "ON CONFLICT(demo_key) DO NOTHING")
        sql = sql.replace("%s", "?")
        args = tuple(
            str(x) if isinstance(x, Decimal) else x.isoformat(sep=" ") if isinstance(x, datetime) else x
            for x in parameters
        )
        self.raw.execute(sql, args)

    @property
    def lastrowid(self):
        return self.raw.lastrowid

    def fetchone(self):
        row = self.raw.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(row) for row in self.raw.fetchall()]

    def close(self):
        self.raw.close()


class _ConnectionAdapter:
    def __init__(self, db_file):
        self.raw = sqlite3.connect(db_file)
        self.raw.row_factory = sqlite3.Row
        self.raw.execute("PRAGMA foreign_keys = ON")

    def cursor(self, dictionary=False):
        return _CursorAdapter(self.raw.cursor())

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


class ExpenseApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.db = Path(folder) / "expense-test.sqlite"
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript(SCHEMA)
        self.stack.enter_context(
            patch.object(main, "get_db_connection", side_effect=lambda: _ConnectionAdapter(self.db))
        )
        self.stack.enter_context(
            patch.dict(os.environ, {"NTRIP_ENABLE_DEMO": "1", "NTRIP_FRONTEND_ORIGINS": ORIGIN})
        )
        auth_routes._attempts.clear()
        self.client = self.stack.enter_context(
            TestClient(main.app, base_url=BASE, headers={"Origin": ORIGIN}, client=("127.0.0.1", 12345))
        )

    def _payload(self, **overrides):
        base = {
            "description": "저녁 식사",
            "original_amount": 100,
            "expense_currency": "KRW",
            "paid_at": "2026-11-15",
            "paid_by": "user1",
            "participants": ["user1", "user2"],
        }
        return base | overrides

    def test_decimal_precision_and_scale_validation(self):
        too_many_decimals = self.client.post(DEMO_EXPENSES, json=self._payload(original_amount=12.34567))
        self.assertEqual(too_many_decimals.status_code, 422)

        overflow_whole = self.client.post(DEMO_EXPENSES, json=self._payload(original_amount=100000000000))
        self.assertEqual(overflow_whole.status_code, 422)

        ok = self.client.post(DEMO_EXPENSES, json=self._payload(original_amount="12.3456"))
        self.assertEqual(ok.status_code, 200, ok.text)
        rows = self.client.get(DEMO_EXPENSES).json()["expenses"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["original_amount"], 12.3456)
        self.assertEqual(rows[0]["amount"], 12.3456)

    def test_converted_amount_overflow_returns_400(self):
        with patch("currency.requests.get") as mock_get:
            mock_get.return_value.json.return_value = {
                "date": "2026-11-15",
                "base": "USD",
                "quote": "KRW",
                "rate": Decimal("1300"),
            }
            response = self.client.post(
                DEMO_EXPENSES,
                json=self._payload(original_amount=100000000, expense_currency="USD"),
            )
        self.assertEqual(response.status_code, 400)

    def test_paid_at_validation_is_consistent_across_currencies(self):
        with self.assertRaises(ValueError):
            getCurrencyfromTime("KRW", "KRW", Decimal("10"), "not-a-date")

        bad_same_currency = self.client.post(DEMO_EXPENSES, json=self._payload(paid_at="not-a-date"))
        self.assertEqual(bad_same_currency.status_code, 400)

        tz_aware = self.client.post(DEMO_EXPENSES, json=self._payload(paid_at="2026-11-15T12:00:00+09:00"))
        self.assertEqual(tz_aware.status_code, 400)

        for valid_date in ("2026/11/15", "2026.11.15", "2026-11-15 14:30:00"):
            with self.subTest(paid_at=valid_date), patch("currency.requests.get") as mock_get:
                mock_get.return_value.json.return_value = {
                    "date": "2026-11-15",
                    "base": "USD",
                    "quote": "KRW",
                    "rate": Decimal("1300"),
                }
                res = self.client.post(
                    DEMO_EXPENSES,
                    json=self._payload(expense_currency="USD", paid_at=valid_date),
                )
                self.assertEqual(res.status_code, 200, res.text)
                mock_get.assert_called_once_with(
                    "https://api.frankfurter.dev/v2/rate/USD/KRW",
                    params={"date": "2026-11-15"},
                    timeout=10,
                )

        self.assertEqual(parse_payment_datetime("2026/11/15"), datetime(2026, 11, 15, 0, 0))

    def test_fx_upstream_failure_returns_503_and_preserves_value_error_contract(self):
        book = ExpenseBook(["user1", "user2"])
        with patch("currency.requests.get", side_effect=requests.Timeout("upstream timeout")):
            with self.assertRaises(CurrencyServiceError):
                register_expense(book, "hotel", Decimal("10"), "USD", "2026-11-15", "user1", ["user1", "user2"])
            self.assertEqual(book.get_expenses(), [])

            response = self.client.post(
                DEMO_EXPENSES,
                json=self._payload(expense_currency="USD"),
            )
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
