from decimal import Decimal, InvalidOperation
import requests
from datetime import datetime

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


def getCurrency(
    base_currency: str,
    raw_currency: str,
    amount: Decimal | float | int | str,
) -> Decimal | None:
    '''
    여러 가지 통화로 지출된 값을 베이스 환율로 변환해 반환
    출력형식: Decimal (부동소수점 오차 방지)
    '''

    url = "https://api.frankfurter.dev/v1/latest"

    amount_dec = _to_decimal(amount)
    base_currency = base_currency.strip().upper()
    raw_currency = raw_currency.strip().upper()

    # 기준 통화와 결제 통화가 같으면 외부 API 호출 없이 Decimal 금액 그대로 반환
    if base_currency == raw_currency:
        return amount_dec

    params = {
        "base": raw_currency,
        "symbols": base_currency,
    }
    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()  # HTTP 에러(예: 404, 500) 발생 시 예외 처리
        # JSON 내 소수(float 토큰)를 float으로 거치지 않고 바로 Decimal로 파싱한다.
        data = response.json(parse_float=Decimal)

        # 환율이 정수로 응답되는 경우도 안전하게 Decimal로 통일해 금액을 계산한다.
        exchange_rate = Decimal(data["rates"][base_currency])
        converted_amount = amount_dec * exchange_rate

        return converted_amount

    except Exception as e:
        print(f"환율 변환 실패 ({raw_currency} -> {base_currency}): {e}")
        return None


def _format_date(time_str: str) -> str:
    '''
    다양한 날짜/시간 문자열에서 YYYY-MM-DD 형식을 추출
    '''
    if not isinstance(time_str, str) or not time_str.strip():
        raise ValueError("결제일 문자열이 비어 있습니다.")

    cleaned = time_str.strip()
    # ISO-8601 형식(예: 2026-11-26, 2026-11-26T13:50:00) 우선 지원
    try:
        return datetime.fromisoformat(cleaned).date().isoformat()
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    # 잘못된 날짜 문자열이 API URL 경로에 그대로 들어가지 않도록 예외를 발생시킨다.
    raise ValueError(f"지원하지 않는 날짜 형식입니다: {time_str}")


def getCurrencyfromTime(
    base_currency: str,
    raw_currency: str,
    amount: Decimal | float | int | str,
    time: str,
) -> Decimal | None:
    '''
    여러 가지 통화로 지출된 값을 결제 시점(과거 날짜) 환율로 변환해 반환
    출력형식: Decimal (부동소수점 오차 방지)
    중앙유럽 표준시(CET/CEST, 독일 프랑크푸르트 시간) 기준
    '''
    amount_dec = _to_decimal(amount)
    base_currency = base_currency.strip().upper()
    raw_currency = raw_currency.strip().upper()

    # 동일 통화는 환산이 불필요하므로 날짜 파싱/외부 API 호출 없이 즉시 반환한다.
    if base_currency == raw_currency:
        return amount_dec

    try:
        date_str = _format_date(time)
        url = f"https://api.frankfurter.dev/v1/{date_str}"
        params = {
            "base": raw_currency,
            "symbols": base_currency,
        }

        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        # JSON 응답의 환율 소수를 float 대신 Decimal로 직접 파싱해 정밀도 손실을 막는다.
        data = response.json(parse_float=Decimal)

        exchange_rate = Decimal(data["rates"][base_currency])
        return amount_dec * exchange_rate

    except Exception as e:
        print(f"결제 시점({time}) 환율 변환 실패 ({raw_currency} -> {base_currency}): {e}")
        return None


def get_supported_currencies():

    '''
    지원하는 통화 목록을 반환
    출력예시:
    {
        "AUD": "Australian Dollar",
        "CAD": "Canadian Dollar",
        "CHF": "Swiss Franc",
        "EUR": "Euro",
        "GBP": "British Pound",
        "KRW": "South Korean Won",
        "USD": "United States Dollar"
    }
    '''
    url = "https://api.frankfurter.dev/v1/currencies"

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status() # HTTP 에러 발생 시 예외 처리
        currencies = response.json()

        return currencies

    except Exception as e:
        print(f"통화 목록을 가져오는 중 오류가 발생했습니다: {e}")
        return None

'''
실행 테스트용 예시코드
supported_currencies = get_supported_currencies()

if supported_currencies:
    print(f"총 {len(supported_currencies)}개의 통화를 지원합니다.\n")
    
    # 5개만 예시로 출력하거나 전체를 출력할 수 있습니다.
    for symbol, name in supported_currencies.items():
        print(f"{symbol} : {name}")
        
'''