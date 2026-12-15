from decimal import Decimal, InvalidOperation
import re
import requests
from datetime import datetime

FRANKFURTER_V2_BASE_URL = "https://api.frankfurter.dev/v2"
_THREE_LETTER_CODE_RE = re.compile(r"[A-Za-z]{3}\Z", re.ASCII)

'''
지출 DATA 양식
{
    "ID": "UserId"
    "Time":"Time" #Year,month,day,time
    "Currency":"BTC" #KRW, USD 등등
    "amount":"1000.99"
}
'''


def _to_decimal(value: Decimal | float | int | str) -> Decimal:
    '''입력 금액을 부동소수점 오차 없이 유한한 Decimal로 변환한다.'''
    if isinstance(value, bool):
        raise ValueError("금액은 숫자여야 합니다.")
    try:
        if isinstance(value, Decimal):
            amount = value
        elif isinstance(value, (int, float)):
            amount = Decimal(str(value))
        elif isinstance(value, str):
            amount = Decimal(value.strip())
        else:
            raise ValueError("금액은 숫자여야 합니다.")
    except InvalidOperation as exc:
        raise ValueError("금액 형식이 올바르지 않습니다.") from exc

    if not amount.is_finite():
        raise ValueError("금액은 유한한 숫자여야 합니다.")
    return amount


def _validate_currency_code(code: str) -> str:
    '''세 글자 영문 통화 코드를 검증하고 대문자로 반환한다.'''
    if not isinstance(code, str):
        raise ValueError("통화 코드는 문자열이어야 합니다.")
    cleaned = code.strip().upper()
    if len(cleaned) != 3 or not cleaned.isascii() or not cleaned.isalpha():
        raise ValueError("통화 코드는 영문 3자리여야 합니다.")
    return cleaned


def _extract_v2_rate(data, expected_quote: str) -> tuple[Decimal, str | None]:
    '''Frankfurter v2 단일/배열 응답에서 환율(Decimal)과 날짜를 추출한다.'''
    target = expected_quote.strip().upper()
    entry = None

    if isinstance(data, dict):
        entry = data
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and str(item.get("quote", "")).strip().upper() == target:
                entry = item
                break
        if entry is None:
            raise ValueError(f"응답에 대상 통화({target}) 환율이 없습니다.")
    else:
        raise ValueError("지원하지 않는 환율 응답 형식입니다.")

    if "quote" in entry and entry["quote"] is not None:
        if str(entry["quote"]).strip().upper() != target:
            raise ValueError("응답 통화가 일치하지 않습니다.")

    if "rate" not in entry or entry["rate"] is None:
        raise ValueError("환율 값이 누락되었습니다.")

    rate = _to_decimal(entry["rate"])
    if rate <= 0:
        raise ValueError("환율은 0보다 커야 합니다.")

    rate_date = entry.get("date")
    return rate, str(rate_date) if rate_date is not None else None


def get_exchange_rate(
    raw_currency: str,
    base_currency: str,
    time: str | None = None,
) -> dict | None:
    '''
    Frankfurter API v2로 두 통화 간의 최신 또는 특정 날짜 환율 정보를 조회한다.
    동일 통화면 외부 API 호출 없이 rate=Decimal('1')을 반환한다.
    '''
    src = _validate_currency_code(raw_currency)
    dst = _validate_currency_code(base_currency)
    date_str = _format_date(time) if time is not None else None

    if src == dst:
        return {
            "base": src,
            "quote": dst,
            "date": date_str,
            "rate": Decimal("1"),
        }

    url = f"{FRANKFURTER_V2_BASE_URL}/rate/{src}/{dst}"
    request_kwargs = {"timeout": 10}
    if date_str is not None:
        request_kwargs["params"] = {"date": date_str}

    try:
        response = requests.get(url, **request_kwargs)
        response.raise_for_status()
        data = response.json(parse_float=Decimal)
        rate, response_date = _extract_v2_rate(data, dst)
        return {
            "base": src,
            "quote": dst,
            "date": response_date or date_str,
            "rate": rate,
        }
    except Exception as e:
        label = f"결제 시점({time}) " if time is not None else ""
        print(f"{label}환율 조회 실패 ({src} -> {dst}): {e}")
        return None


def getCurrency(
    base_currency: str,
    raw_currency: str,
    amount: Decimal | float | int | str,
) -> Decimal | None:
    '''
    여러 가지 통화로 지출된 값을 베이스 환율로 변환해 반환
    출력형식: Decimal (부동소수점 오차 방지)
    '''
    amount_dec = _to_decimal(amount)
    base_currency = _validate_currency_code(base_currency)
    raw_currency = _validate_currency_code(raw_currency)

    # 기준 통화와 결제 통화가 같으면 외부 API 호출 없이 Decimal 금액 그대로 반환
    if base_currency == raw_currency:
        return amount_dec

    url = f"{FRANKFURTER_V2_BASE_URL}/rate/{raw_currency}/{base_currency}"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()  # HTTP 에러(예: 404, 500) 발생 시 예외 처리
        # JSON 내 소수(float 토큰)를 float으로 거치지 않고 바로 Decimal로 파싱한다.
        data = response.json(parse_float=Decimal)

        exchange_rate, _ = _extract_v2_rate(data, base_currency)
        converted_amount = amount_dec * exchange_rate

        return converted_amount

    except Exception as e:
        print(f"환율 변환 실패 ({raw_currency} -> {base_currency}): {e}")
        return None


def parse_payment_datetime(time_str: str) -> datetime:
    '''
    다양한 날짜/시간 문자열을 naive datetime으로 검증·변환한다.
    '''
    if not isinstance(time_str, str) or not time_str.strip():
        raise ValueError("결제일 문자열이 비어 있습니다.")

    cleaned = time_str.strip()
    # ISO-8601 형식(예: 2026-11-26, 2026-11-26T13:50:00) 우선 지원
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        parsed = None

    if parsed is not None:
        if parsed.tzinfo is not None:
            raise ValueError("결제일시에 시간대(timezone)를 포함할 수 없습니다.")
        return parsed

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue

    # 잘못된 날짜 문자열이 API URL 경로에 그대로 들어가지 않도록 예외를 발생시킨다.
    raise ValueError(f"지원하지 않는 날짜 형식입니다: {time_str}")


def _format_date(time_str: str) -> str:
    '''
    다양한 날짜/시간 문자열에서 YYYY-MM-DD 형식을 추출
    '''
    return parse_payment_datetime(time_str).date().isoformat()


def getCurrencyfromTime(
    base_currency: str,
    raw_currency: str,
    amount: Decimal | float | int | str,
    time: str,
) -> Decimal | None:
    '''
    여러 가지 통화로 지출된 값을 결제 시점(과거 날짜) 환율로 변환해 반환
    출력형식: Decimal (부동소수점 오차 방지)
    '''
    amount_dec = _to_decimal(amount)
    base_currency = _validate_currency_code(base_currency)
    raw_currency = _validate_currency_code(raw_currency)
    date_str = _format_date(time)

    # 동일 통화는 환산이 불필요하므로 외부 API 호출 없이 즉시 반환한다.
    if base_currency == raw_currency:
        return amount_dec

    try:
        url = f"{FRANKFURTER_V2_BASE_URL}/rate/{raw_currency}/{base_currency}"
        params = {"date": date_str}

        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        # JSON 응답의 환율 소수를 float 대신 Decimal로 직접 파싱해 정밀도 손실을 막는다.
        data = response.json(parse_float=Decimal)

        exchange_rate, _ = _extract_v2_rate(data, base_currency)
        return amount_dec * exchange_rate

    except Exception as e:
        print(f"결제 시점({time}) 환율 변환 실패 ({raw_currency} -> {base_currency}): {e}")
        return None


def get_supported_currencies():
    '''
    Frankfurter API v2에서 지원하는 3자리 통화 코드 목록({코드: 이름})을 반환한다.
    '''
    url = f"{FRANKFURTER_V2_BASE_URL}/currencies"

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()  # HTTP 에러 발생 시 예외 처리
        raw = response.json()
        if not isinstance(raw, list) or not raw:
            raise ValueError("empty or invalid v2 currencies payload")

        currencies: dict[str, str] = {}
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("invalid currency entry")
            raw_code = item.get("iso_code")
            raw_name = item.get("name")
            if not isinstance(raw_code, str) or not _THREE_LETTER_CODE_RE.fullmatch(raw_code.strip()):
                # v2에는 4글자 이상 자산 코드 등이 포함될 수 있어 DB CHAR(3) 규격에 맞는 3자리 통화만 포함한다.
                continue
            if not isinstance(raw_name, str) or not raw_name.strip():
                raise ValueError("invalid currency name")
            code = raw_code.strip().upper()
            label = raw_name.strip()
            if code in currencies and currencies[code] != label:
                raise ValueError("conflicting currency names")
            currencies[code] = label

        if not currencies:
            raise ValueError("no valid 3-letter currencies")
        return currencies

    except Exception as e:
        print(f"통화 목록을 가져오는 중 오류가 발생했습니다: {e}")
        return None
