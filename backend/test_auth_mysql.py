"""Opt-in real MySQL 8 integration; only creates/deletes its own random scratch DB.
Run on a local disposable development MySQL instance, never on a team/production DB.
See DATABASE_MIGRATION.md for credentials and prerequisites.
"""
from contextlib import suppress
import os
from pathlib import Path
import secrets
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import mysql.connector

import auth_routes
import auth_service
import main
import schedule_service

HERE = Path(__file__).resolve().parent
ORIGIN = 'http://localhost:5173'


def execute_script(connection, path, database):
    # Both controlled SQL files contain only simple semicolon-terminated statements.
    text = path.read_text(encoding='utf-8').replace('CREATE DATABASE IF NOT EXISTS n_trip', f'CREATE DATABASE IF NOT EXISTS `{database}`').replace('USE n_trip;', f'USE `{database}`;')
    text = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('--'))
    cursor = connection.cursor()
    try:
        for statement in text.split(';'):
            if not statement.strip():
                continue
            cursor.execute(statement)
            if cursor.with_rows:
                cursor.fetchall()
            while cursor.nextset():
                if cursor.with_rows:
                    cursor.fetchall()
    finally:
        cursor.close()


@unittest.skipUnless(os.getenv('NTRIP_RUN_MYSQL_TESTS') == '1', 'opt-in local MySQL test (not run by default)')
class MySQLAuthIntegration(unittest.TestCase):
    def test_new_and_migrated_schema_with_real_auth(self):
        host = os.getenv('NTRIP_TEST_DB_HOST', '127.0.0.1')
        if host not in {'localhost', '127.0.0.1', '::1'}:
            self.fail('Only a local disposable MySQL instance is allowed.')
        user = os.getenv('NTRIP_TEST_DB_USER')
        if not user:
            self.fail('Set NTRIP_TEST_DB_USER explicitly; no production DB settings are inherited.')
        params = {'host': host, 'port': int(os.getenv('NTRIP_TEST_DB_PORT', '3306')), 'user': user,
                  'password': os.getenv('NTRIP_TEST_DB_PASSWORD', ''), 'connection_timeout': 5}
        admin = mysql.connector.connect(**params, autocommit=True)
        created = []
        try:
            for legacy in (True, False):
                with self.subTest(legacy=legacy):
                    name = 'n_trip_auth_test_' + secrets.token_hex(8)
                    cursor = admin.cursor()
                    try:
                        cursor.execute(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
                        created.append(name)
                        cursor.execute(f'USE `{name}`')
                    finally:
                        cursor.close()
                    if legacy:
                        execute_script(admin, HERE/'tests/fixtures/legacy_init.sql', name)
                        cursor = admin.cursor()
                        try:
                            cursor.execute('INSERT INTO users (user_id,user_password,user_name) VALUES (42,%s,%s)', ('legacy-placeholder', 'user1'))
                            cursor.execute('INSERT INTO trips (trip_id,trip_name,trip_user_id) VALUES (43,%s,42)', ('old trip',))
                            cursor.execute('INSERT INTO trip_participants (trip_id,user_id) VALUES (43,42)')
                            cursor.execute('INSERT INTO expenses (expense_id,trip_id,expense_category,paid_by,original_amount,expense_currency,amount,paid_at) VALUES (44,43,%s,42,12.3400,%s,12.3400,%s)', ('old meal','KRW','2026-11-15 00:00:00'))
                            cursor.execute('INSERT INTO expense_participants (expense_id,trip_id,user_id,share_amount) VALUES (44,43,42,12.3400)')
                        finally:
                            cursor.close()
                        execute_script(admin, HERE/'migrations/001_auth.sql', name)
                        execute_script(admin, HERE/'migrations/001_auth.sql', name)
                        execute_script(admin, HERE/'migrations/002_schedules.sql', name)
                        execute_script(admin, HERE/'migrations/002_schedules.sql', name)
                    else:
                        execute_script(admin, HERE/'init.sql', name)
                    def connect():
                        return mysql.connector.connect(**params, database=name)
                    with (
                        patch.object(auth_service, 'get_db_connection', side_effect=connect),
                        patch.object(main, 'get_db_connection', side_effect=connect),
                        patch.object(schedule_service, 'get_db_connection', side_effect=connect),
                        patch.dict(os.environ, {'NTRIP_COOKIE_SECURE':'0','NTRIP_ENABLE_DEMO':'1','NTRIP_FRONTEND_ORIGINS':ORIGIN}),
                    ):
                        auth_routes._attempts.clear()
                        with TestClient(main.app, base_url='http://localhost:8000', headers={'Origin': ORIGIN}, client=('127.0.0.1', 12345)) as client:
                            payload = {'name':'user1','email':'mysql-test@example.com','password':'mysql-test-passphrase'}
                            self.assertEqual(client.post('/api/auth/signup', json=payload).status_code, 201)
                            self.assertEqual(client.post('/api/auth/signup', json=payload).status_code, 409)
                            self.assertEqual(client.post('/api/auth/login', json={'email':payload['email'],'password':payload['password']}).status_code, 200)
                            account = client.get('/api/auth/me')
                            self.assertEqual(account.status_code, 200)
                            real_id = account.json()['user']['user_id']
                            with admin.cursor() as cursor:
                                cursor.execute('INSERT INTO trips (trip_name,trip_user_id) VALUES (%s,%s)',
                                               ('MySQL 일정 테스트', real_id))
                                trip_id = cursor.lastrowid
                                cursor.execute('INSERT INTO trip_participants (trip_id,user_id) VALUES (%s,%s)',
                                               (trip_id, real_id))
                            trips = client.get('/api/trips')
                            self.assertEqual(trips.json(), {'trips': [{
                                'trip_id': trip_id, 'trip_name': 'MySQL 일정 테스트', 'settlement_currency': 'KRW',
                            }]})
                            schedules_url = f'/api/trips/{trip_id}/schedules'
                            entry = client.post(schedules_url, json={
                                'title': 'MySQL 일정', 'start_at': '2026-11-15', 'all_day': True,
                            })
                            self.assertEqual(entry.status_code, 201, entry.text)
                            schedule_id = entry.json()['schedule']['id']
                            calendar = client.get(f'{schedules_url}/calendar?year=2026&month=11')
                            self.assertEqual(calendar.json()['days']['2026-11-15'][0]['id'], schedule_id)
                            self.assertEqual(client.delete(f'{schedules_url}/{schedule_id}').status_code, 204)
                            self.assertEqual(client.post('/api/trips/demo-jeju/expense-book',json={'participants':['user1','user2'],'settlement_currency':'KRW'}).status_code,200)
                            exp = client.post('/api/trips/demo-jeju/expenses',json={'description':'test','original_amount':12.34,'expense_currency':'KRW','paid_at':'2026-11-15','paid_by':'user1','participants':['user1','user2']})
                            self.assertEqual(exp.status_code,200,exp.text)
                            self.assertEqual(client.get('/api/trips/demo-jeju/expenses').status_code,200)
                            self.assertEqual(client.post('/api/auth/logout').status_code,204)
                            self.assertEqual(client.get('/api/auth/me').status_code,401)
                        cursor = admin.cursor(dictionary=True)
                        try:
                            cursor.execute('SELECT user_password,demo_key FROM users WHERE user_id=%s',(real_id,))
                            row = cursor.fetchone()
                            self.assertTrue(row['user_password'].startswith('$argon2id$'))
                            self.assertIsNone(row['demo_key'])
                            if legacy:
                                cursor.execute('SELECT user_id,user_email,demo_key FROM users WHERE user_id=42')
                                self.assertEqual(cursor.fetchone(),{'user_id':42,'user_email':None,'demo_key':None})
                                cursor.execute('SELECT COUNT(*) AS n FROM expense_participants WHERE expense_id=44 AND trip_id=43 AND user_id=42')
                                self.assertEqual(cursor.fetchone()['n'],1)
                        finally:
                            cursor.close()
        finally:
            auth_routes._attempts.clear()
            for name in created:
                with suppress(Exception):
                    cursor = admin.cursor()
                    try:
                        cursor.execute(f'DROP DATABASE `{name}`')
                    finally:
                        cursor.close()
            admin.close()


if __name__ == '__main__':
    unittest.main()
