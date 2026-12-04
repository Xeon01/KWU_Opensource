"""Run real FastAPI routes with a disposable SQLite adapter for MySQL SQL calls.

This is NOT a MySQL integration test. The adapter translates the few SQL dialect
features used here; production code, JSON handling, Argon2 and sessions are real.
"""
from contextlib import ExitStack, closing
from decimal import Decimal
from datetime import datetime
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth_routes
import auth_service
import main

ORIGIN = 'http://localhost:5173'
BASE = 'http://localhost:8000'
PAYLOAD = {'name': '여행자', 'email': 'traveler@example.com', 'password': 'test-passphrase-123'}
LOGIN = {'email': PAYLOAD['email'], 'password': PAYLOAD['password']}
USER_KEYS = {'user_id', 'user_name', 'user_email'}
DEMO = '/api/trips/demo-jeju'
BOOK = {'participants': ['user1', 'user2'], 'settlement_currency': 'KRW'}
EXPENSE = {'description': 'test hotel', 'original_amount': 123.45, 'expense_currency': 'KRW',
           'paid_at': '2026-11-15', 'paid_by': 'user1', 'participants': ['user1', 'user2']}

# Explicit test schema. MySQL DDL, collation, locks and engine semantics are not tested here.
SCHEMA = '''
CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, user_password TEXT NOT NULL,
    user_name TEXT NOT NULL, user_email TEXT COLLATE NOCASE UNIQUE, demo_key TEXT UNIQUE);
CREATE TABLE auth_sessions (session_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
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
'''


class DuplicateKeyForTest(Exception):
    errno = 1062


class CursorAdapter:
    def __init__(self, cursor):
        self.raw = cursor

    def execute(self, sql, parameters=()):
        sql = re.sub(r'\s+FOR UPDATE\s*$', '', sql, flags=re.I)
        sql = sql.replace('BINARY user_password', 'user_password')
        sql = sql.replace('DATE_ADD(UTC_TIMESTAMP(6), INTERVAL 8 HOUR)', "strftime('%Y-%m-%d %H:%M:%f','now','+8 hours')")
        sql = sql.replace('UTC_TIMESTAMP(6)', "strftime('%Y-%m-%d %H:%M:%f','now')")
        sql = sql.replace('ON DUPLICATE KEY UPDATE user_id = user_id', 'ON CONFLICT(demo_key) DO NOTHING')
        sql = sql.replace('ON DUPLICATE KEY UPDATE trip_id = trip_id', 'ON CONFLICT(demo_key) DO NOTHING')
        sql = sql.replace('%s', '?')
        # Avoid registering process-global SQLite adapters.
        args = tuple(str(x) if isinstance(x, Decimal) else x.isoformat(sep=' ') if isinstance(x, datetime) else x for x in parameters)
        try:
            self.raw.execute(sql, args)
        except sqlite3.IntegrityError as exc:
            if 'UNIQUE constraint failed' in str(exc):
                raise DuplicateKeyForTest() from exc
            raise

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


class ConnectionAdapter:
    def __init__(self, db_file):
        self.raw = sqlite3.connect(db_file, detect_types=sqlite3.PARSE_DECLTYPES)
        self.raw.row_factory = sqlite3.Row
        self.raw.execute('PRAGMA foreign_keys = ON')

    def cursor(self, dictionary=False):
        return CursorAdapter(self.raw.cursor())

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.db = Path(folder) / 'auth-test.sqlite'
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript(SCHEMA)
        self.stack.enter_context(patch.object(auth_service, 'get_db_connection', side_effect=lambda: ConnectionAdapter(self.db)))
        self.stack.enter_context(patch.object(main, 'get_db_connection', side_effect=lambda: ConnectionAdapter(self.db)))
        self.stack.enter_context(patch.dict(os.environ, {'NTRIP_COOKIE_SECURE': '0', 'NTRIP_ENABLE_DEMO': '1', 'NTRIP_FRONTEND_ORIGINS': ORIGIN}))
        auth_routes._attempts.clear()
        self.addCleanup(auth_routes._attempts.clear)
        self.client = self.stack.enter_context(TestClient(main.app, base_url=BASE, headers={'Origin': ORIGIN}, client=('127.0.0.1', 12345)))

    def sql(self, query, params=()):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        try:
            cursor = conn.execute(query, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.commit()
            return rows
        finally:
            conn.close()

    def signup(self, **changes):
        return self.client.post('/api/auth/signup', json=PAYLOAD | changes)

    def login(self, **changes):
        return self.client.post('/api/auth/login', json=LOGIN | changes)

    def register_and_login(self):
        self.assertEqual(self.signup().status_code, 201)
        response = self.login()
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def test_signup_hash_and_public_json(self):
        response = self.signup(email=' Traveler@EXAMPLE.COM ', name=' 여행자 ')
        self.assertEqual(response.status_code, 201, response.text)
        user = response.json()['user']
        self.assertEqual(set(user), USER_KEYS)
        self.assertEqual(user['user_email'], PAYLOAD['email'])
        self.assertEqual(user['user_name'], PAYLOAD['name'])
        row = self.sql('SELECT * FROM users')[0]
        self.assertTrue(row['user_password'].startswith('$argon2id$'))
        self.assertTrue(auth_service.PASSWORD_HASHER.verify(row['user_password'], PAYLOAD['password']))
        self.assertNotEqual(row['user_password'], PAYLOAD['password'])
        self.assertIsNone(row['demo_key'])
        self.assertNotIn('set-cookie', response.headers)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_duplicate_email_casefold(self):
        self.assertEqual(self.signup().status_code, 201)
        self.assertEqual(self.signup(email='TRAVELER@EXAMPLE.COM').status_code, 409)
        self.assertEqual(len(self.sql('SELECT * FROM users')), 1)

    def test_signup_validation(self):
        for data, code in [({'email': 'bad..email@example.com'}, 400), ({'email': 'a@-bad.example'}, 400),
                           ({'name': '  '}, 400), ({'password': 'short'}, 422), ({'password': 'x'*129}, 422),
                           ({'name': 'x'*51}, 422), ({'unexpected': 'x'}, 422)]:
            auth_routes._attempts.clear()
            with self.subTest(data=list(data)):
                self.assertEqual(self.signup(**data).status_code, code)
        self.assertEqual(self.sql('SELECT * FROM users'), [])

    def test_login_cookie_and_stored_digest(self):
        response = self.register_and_login()
        self.assertEqual(set(response.json()['user']), USER_KEYS)
        cookie = response.headers['set-cookie'].lower()
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=lax', cookie)
        self.assertIn('path=/api', cookie)
        self.assertIn('max-age=28800', cookie)
        self.assertNotIn('; secure', cookie)
        raw = self.client.cookies.get(auth_routes.COOKIE_NAME)
        row = self.sql('SELECT * FROM auth_sessions')[0]
        self.assertEqual(row['session_hash'], auth_service.token_digest(raw))
        self.assertNotEqual(row['session_hash'], raw)
        self.assertEqual(self.client.get('/api/auth/me').json(), response.json())
        self.assertNotIn(raw, response.text)

    def test_secure_cookie_default(self):
        self.assertEqual(self.signup().status_code, 201)
        with patch.dict(os.environ, {'NTRIP_COOKIE_SECURE': '1'}):
            response = self.login()
        self.assertIn('; Secure', response.headers['set-cookie'])

    def test_login_invalid_credentials_generic(self):
        self.assertEqual(self.signup().status_code, 201)
        wrong = self.login(password='incorrect')
        absent = self.login(email='absent@example.com')
        self.assertEqual((wrong.status_code, absent.status_code), (401, 401))
        self.assertEqual(wrong.json(), absent.json())
        self.assertEqual(self.sql('SELECT * FROM auth_sessions'), [])

    def test_legacy_and_demo_accounts_cannot_authenticate(self):
        # Legacy placeholder: no email; corrupted demo row with email is still excluded.
        self.sql('INSERT INTO users (user_name,user_password) VALUES (?,?)', ('user1', 'placeholder'))
        digest = auth_service.PASSWORD_HASHER.hash(PAYLOAD['password'])
        self.sql('INSERT INTO users (user_name,user_email,user_password,demo_key) VALUES (?,?,?,?)',
                 ('user1', PAYLOAD['email'], digest, 'demo-jeju:user1'))
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.sql('SELECT * FROM auth_sessions'), [])

    def test_malformed_body_does_not_echo_secrets(self):
        marker = 'PRIVATE_TEST_VALUE'
        response = self.client.post('/api/auth/signup', json={'email': 'bad', 'password': {'nested': marker}, 'name': 'x'})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(marker, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        bad = self.client.post('/api/auth/login', content='{"password":"'+marker, headers={'Content-Type': 'application/json'})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn(marker, bad.text)

    def test_csrf_rejects_missing_or_untrusted_origin(self):
        for origin in ('https://example.invalid', 'null', ''):
            response = self.client.post('/api/auth/signup', json=PAYLOAD, headers={'Origin': origin})
            self.assertEqual(response.status_code, 403)
        with TestClient(main.app, base_url=BASE) as client:
            self.assertEqual(client.post('/api/auth/signup', json=PAYLOAD).status_code, 403)
        self.assertEqual(self.sql('SELECT * FROM users'), [])
        self.register_and_login()
        self.assertEqual(self.client.post('/api/auth/logout', headers={'Origin': 'https://example.invalid'}).status_code, 403)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)

    def test_session_rotation_and_revocation(self):
        self.register_and_login()
        old = self.client.cookies.get(auth_routes.COOKIE_NAME)
        self.assertEqual(self.login().status_code, 200)
        new = self.client.cookies.get(auth_routes.COOKIE_NAME)
        self.assertNotEqual(old, new)
        self.assertEqual(len(self.sql('SELECT * FROM auth_sessions')), 1)
        with TestClient(main.app, base_url=BASE) as other:
            self.assertEqual(other.get('/api/auth/me', headers={'Cookie': f'{auth_routes.COOKIE_NAME}={old}'}).status_code, 401)
        result = self.client.post('/api/auth/logout')
        self.assertEqual(result.status_code, 204)
        self.assertEqual(result.content, b'')
        self.assertIn('Max-Age=0', result.headers['set-cookie'])
        self.assertEqual(self.sql('SELECT * FROM auth_sessions'), [])
        self.assertEqual(self.client.get('/api/auth/me', headers={'Cookie': f'{auth_routes.COOKIE_NAME}={new}'}).status_code, 401)

    def test_expired_and_forged_session(self):
        self.register_and_login()
        self.sql('UPDATE auth_sessions SET expires_at = ?', ('2000-01-01 00:00:00',))
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        forged = secrets.token_urlsafe(32)
        self.assertEqual(self.client.get('/api/auth/me', headers={'Cookie': f'{auth_routes.COOKIE_NAME}={forged}'}).status_code, 401)

    def test_two_accounts_are_independent(self):
        first = self.register_and_login().json()['user']
        with TestClient(main.app, base_url=BASE, headers={'Origin': ORIGIN}) as second:
            payload = PAYLOAD | {'email': 'second@example.com'}
            self.assertEqual(second.post('/api/auth/signup', json=payload).status_code, 201)
            self.assertEqual(second.post('/api/auth/login', json={'email': payload['email'], 'password': payload['password']}).status_code, 200)
            other = second.get('/api/auth/me').json()['user']
            self.assertNotEqual(first['user_id'], other['user_id'])
            self.assertEqual(self.client.get('/api/auth/me').json()['user'], first)
            second.post('/api/auth/logout')
            self.assertEqual(self.client.get('/api/auth/me').status_code, 200)

    def test_database_failure_is_sanitized(self):
        self.register_and_login()
        with patch.object(auth_service, 'get_db_connection', side_effect=RuntimeError('private database diagnostic')):
            for response in (self.signup(email='other@example.com'), self.login(), self.client.get('/api/auth/me'), self.client.post('/api/auth/logout')):
                self.assertEqual(response.status_code, 503)
                self.assertNotIn('private database diagnostic', response.text)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)

    def test_login_rate_limit(self):
        # Invalid but well-shaped email avoids unnecessary hashing for limit test.
        for _ in range(10):
            self.assertEqual(self.login(email='not-email').status_code, 401)
        result = self.login(email='not-email')
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers['retry-after'], '60')

    def test_sql_injection_is_not_interpolated(self):
        self.assertEqual(self.signup(name="name'); DROP TABLE users; --").status_code, 201)
        self.assertEqual(len(self.sql('SELECT * FROM users')), 1)
        self.assertEqual(self.login(email="' OR 1=1 --").status_code, 401)

    def test_demo_disabled_remote_and_untrusted_origin(self):
        with patch.dict(os.environ, {'NTRIP_ENABLE_DEMO': '0'}):
            self.assertEqual(self.client.get(DEMO+'/expenses').status_code, 404)
        with TestClient(main.app, base_url=BASE, client=('192.0.2.1', 1234), headers={'Origin': ORIGIN}) as remote:
            self.assertEqual(remote.get(DEMO+'/expenses').status_code, 403)
        self.assertEqual(self.client.post(DEMO+'/expense-book', json=BOOK, headers={'Origin': 'https://example.invalid'}).status_code, 403)
        self.assertEqual(self.client.get('/api/trips/123/expenses').status_code, 404)
        with TestClient(main.app, base_url=BASE, client=('127.0.0.1', 12345)) as no_origin:
            self.assertEqual(no_origin.get(DEMO+'/expenses').status_code, 403)
        self.assertEqual(self.sql('SELECT * FROM users'), [])

    def test_demo_seed_does_not_reuse_named_real_or_legacy_accounts(self):
        response = self.signup(name='user1')
        self.assertEqual(response.status_code, 201)
        real_id = response.json()['user']['user_id']
        self.sql('INSERT INTO users (user_name,user_password) VALUES (?,?)', ('user2', 'legacy'))
        self.sql('INSERT INTO trips (trip_name,trip_user_id,settlement_currency) VALUES (?,?,?)', ('제주에서 보내는 가을', real_id, 'KRW'))
        book = self.client.post(DEMO+'/expense-book', json=BOOK)
        self.assertEqual(book.status_code, 200, book.text)
        trip_id = book.json()['database_trip_id']
        self.assertEqual(self.client.post(DEMO+'/expense-book', json=BOOK).json()['database_trip_id'], trip_id)
        users = self.sql('SELECT * FROM users WHERE demo_key IS NOT NULL')
        self.assertEqual(len(users), 2)
        self.assertNotIn(real_id, [u['user_id'] for u in users])
        self.assertTrue(all(u['user_email'] is None for u in users))
        self.assertEqual(len(self.sql('SELECT * FROM trips')), 2)

    def test_demo_expense_and_krw_storage(self):
        self.assertEqual(self.client.post(DEMO+'/expense-book', json=BOOK).status_code, 200)
        with patch('currency.requests.get', side_effect=AssertionError('KRW must not call FX')) as request:
            result = self.client.post(DEMO+'/expenses', json=EXPENSE)
            self.assertEqual(result.status_code, 200, result.text)
            request.assert_not_called()
        rows = self.client.get(DEMO+'/expenses').json()['expenses']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['amount'], EXPENSE['original_amount'])
        self.assertEqual(sum(rows[0]['shares'].values()), EXPENSE['original_amount'])
        self.assertEqual(len(self.sql('SELECT * FROM expense_participants')), 2)

    def test_demo_mixed_members_fail_closed(self):
        real_id = self.signup().json()['user']['user_id']
        trip_id = self.client.post(DEMO+'/expense-book', json=BOOK).json()['database_trip_id']
        self.sql('INSERT INTO trip_participants (trip_id,user_id) VALUES (?,?)', (trip_id, real_id))
        self.assertEqual(self.client.get(DEMO+'/expenses').status_code, 409)
        self.assertEqual(self.client.post(DEMO+'/expenses', json=EXPENSE).status_code, 409)
        self.assertEqual(self.sql('SELECT * FROM expenses'), [])

    def test_currency_router_remains_in_main(self):
        with patch('currency_routes.get_supported_currencies', return_value={'KRW': 'Won', 'USD': 'Dollar'}):
            response = self.client.get('/api/currencies')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['currencies'], [{'code': 'KRW','name':'Won'}, {'code':'USD','name':'Dollar'}])


if __name__ == '__main__':
    unittest.main()
