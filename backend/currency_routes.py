"""Expose the currency catalogue and Frankfurter v2 exchange rate lookup."""
import re
from fastapi import APIRouter, HTTPException, Query
from currency import get_exchange_rate, get_supported_currencies

router = APIRouter()


@router.get('/api/currencies')
def list_currencies():
    """Return provider-supported currency codes and names, without DB access."""
    try:
        raw = get_supported_currencies()
        if not isinstance(raw, dict) or not raw:
            raise ValueError('empty or invalid catalogue')
        currencies = {}
        for key, name in raw.items():
            if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z]{3}', key.strip()):
                raise ValueError('invalid currency code')
            if not isinstance(name, str) or not name.strip():
                raise ValueError('invalid currency name')
            code, label = key.strip().upper(), name.strip()
            if code in currencies and currencies[code] != label:
                raise ValueError('conflicting currency names')
            currencies[code] = label
    except Exception as exc:
        raise HTTPException(status_code=503, detail='지원 통화 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.') from exc
    return {'currencies': [{'code': code, 'name': currencies[code]} for code in sorted(currencies)]}


@router.get('/api/currencies/rate')
def lookup_exchange_rate(
    base: str = Query(min_length=3, max_length=3),
    quote: str = Query(min_length=3, max_length=3),
    date: str | None = Query(default=None),
):
    """Return latest or historical exchange rate between base and quote currencies."""
    try:
        result = get_exchange_rate(base, quote, date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if result is None:
        raise HTTPException(status_code=503, detail='환율 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.')
    return {
        'base': result['base'],
        'quote': result['quote'],
        'date': result['date'],
        'rate': str(result['rate']),
    }
