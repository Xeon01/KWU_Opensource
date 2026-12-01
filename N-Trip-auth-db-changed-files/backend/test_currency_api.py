import asyncio
from decimal import Decimal
import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
import requests
from currency_routes import router
from currency import getCurrencyfromTime
from expense import ExpenseBook, minimize_transfers
from expense_service import register_expense

app = FastAPI()
app.include_router(router)


async def get_catalogue():
    """Exercise the real FastAPI ASGI route without a DB, server, or extra dependencies."""
    sent = []

    async def receive():
        return {'type': 'http.request', 'body': b'', 'more_body': False}

    async def send(message):
        sent.append(message)

    await app({
        'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
        'http_version': '1.1', 'method': 'GET', 'scheme': 'http',
        'path': '/api/currencies', 'raw_path': b'/api/currencies', 'query_string': b'',
        'root_path': '', 'headers': [], 'client': ('127.0.0.1', 12345),
        'server': ('127.0.0.1', 8000),
    }, receive, send)
    status = next(m['status'] for m in sent if m['type'] == 'http.response.start')
    body = b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
    return status, json.loads(body)


class CurrencyApiTests(unittest.TestCase):
    @patch('currency.requests.get')
    def test_provider_mapping_and_sorted_response(self, request):
        request.return_value.json.return_value = {'USD': 'US Dollar', 'jpy': ' Yen ', 'KRW': 'Won', 'EUR': 'Euro'}
        status, body = asyncio.run(get_catalogue())
        self.assertEqual(status, 200)
        self.assertEqual(body, {'currencies': [
            {'code': 'EUR', 'name': 'Euro'}, {'code': 'JPY', 'name': 'Yen'},
            {'code': 'KRW', 'name': 'Won'}, {'code': 'USD', 'name': 'US Dollar'},
        ]})
        request.assert_called_once_with('https://api.frankfurter.dev/v1/currencies', timeout=10)

    @patch('currency_routes.get_supported_currencies', return_value={'USD': 'Dollar', ' usd ': 'Dollar'})
    def test_duplicate_normalized_codes(self, _):
        self.assertEqual(asyncio.run(get_catalogue()), (200, {'currencies': [{'code': 'USD', 'name': 'Dollar'}]}))

    def test_invalid_and_empty_catalogue(self):
        for invalid in (None, {}, [], {'US': 'Dollar'}, {'１２３': 'X'}, {'USD': ''}, {'USD': 1}, {'USD': 'A', 'usd': 'B'}):
            with self.subTest(invalid=invalid), patch('currency_routes.get_supported_currencies', return_value=invalid):
                status, body = asyncio.run(get_catalogue())
                self.assertEqual(status, 503)
                self.assertIn('detail', body)
                self.assertNotIn('currencies', body)

    @patch('currency.requests.get', side_effect=requests.Timeout('test timeout'))
    def test_timeout_returns_503(self, _):
        status, body = asyncio.run(get_catalogue())
        self.assertEqual(status, 503)
        self.assertNotIn('test timeout', body['detail'])

    @patch('currency.requests.get')
    def test_upstream_http_error(self, request):
        request.return_value.raise_for_status.side_effect = requests.HTTPError('test upstream error')
        status, _ = asyncio.run(get_catalogue())
        self.assertEqual(status, 503)

    @patch('currency.requests.get', side_effect=AssertionError('same-currency requests must not call API'))
    def test_krw_conversion_without_network(self, request):
        self.assertEqual(getCurrencyfromTime('KRW', 'KRW', Decimal('12.3456'), '2026-11-15'), Decimal('12.3456'))
        request.assert_not_called()

    @patch('currency.requests.get')
    def test_historical_conversion_unchanged(self, request):
        request.return_value.json.return_value = {'date': '2026-11-13', 'rates': {'KRW': Decimal('1300.1234')}}
        book = ExpenseBook(['user1', 'user2'])
        result = register_expense(book, 'hotel', Decimal('10'), 'USD', '2026-11-15', 'user1', ['user1', 'user2'])
        self.assertEqual(result['amount'], Decimal('13001.2340'))
        self.assertEqual(sum(result['shares'].values()), result['amount'])
        request.assert_called_once_with('https://api.frankfurter.dev/v1/2026-11-15', params={'base': 'USD', 'symbols': 'KRW'}, timeout=10)

    @patch('currency.requests.get')
    def test_unsupported_foreign_currency_not_registered(self, request):
        request.return_value.raise_for_status.side_effect = requests.HTTPError('unsupported')
        book = ExpenseBook(['user1', 'user2'])
        with self.assertRaises(ValueError):
            register_expense(book, 'hotel', 10, 'ZZZ', '2026-11-15', 'user1', ['user1', 'user2'])
        self.assertEqual(book.get_expenses(), [])

    def test_existing_exact_settlement(self):
        self.assertEqual(minimize_transfers({'a': Decimal('10.0001'), 'b': Decimal('-10.0001')}),
                         [{'from_person': 'b', 'to_person': 'a', 'amount': Decimal('10.0001')}])


if __name__ == '__main__':
    unittest.main()
