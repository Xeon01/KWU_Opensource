# Decimal: 금액 계산에서 소수점 오차를 줄이기 위한 자료형
# ROUND_HALF_UP: 소수점 넷째 자리까지 반올림할 때 사용하는 방식
from decimal import Decimal, ROUND_HALF_UP

# isfinite: 숫자가 무한대(inf)나 NaN이 아닌 정상적인 숫자인지 확인
from math import isfinite

# currency.py에서 결제일 기준 환율 변환 함수를 가져온다.
# 이 함수는 원래 통화의 금액을 정산 통화 기준 금액으로 변환한다.
from currency import getCurrencyfromTime

# expense.py에서 지출과 정산을 관리하는 ExpenseBook 클래스를 가져온다.
from expense import ExpenseBook


def register_expense(
    book: ExpenseBook,
    description: str,
    original_amount: float,
    expense_currency: str,
    paid_at: str,
    paid_by: str,
    participants: list[str],
):
    """
    외화로 결제한 지출을 등록하는 통합 함수

    이 함수는 currency.py와 expense.py를 연결하는 역할을 한다.

    [처리 순서]
    1. 사용자가 입력한 지출 정보 확인
    2. 정산 통화 확인
    3. 결제일 기준 환율로 원래 금액 환산
    4. 환산된 금액의 소수점 자리 정리
    5. expense.py의 ExpenseBook에 지출 등록

    주의:
    - 환율 계산은 currency.py에서만 수행한다.
    - expense.py에는 환산이 완료된 금액을 전달한다.
    - 따라서 두 모듈의 역할이 중복되지 않는다.

    Parameters:
        book:
            지출을 저장하고 정산을 관리하는 ExpenseBook 객체

        description:
            지출 내용 (예: 호텔 숙박비, 식사 비용)

        original_amount:
            사용자가 실제로 지출한 원래 금액

        expense_currency:
            실제 결제에 사용한 통화 코드 (예: USD, JPY)

        paid_at:
            지출이 발생한 날짜
            (예: "2026-11-15")

        paid_by:
            지출을 결제한 사용자 ID

        participants:
            해당 지출을 함께 부담할 사용자 ID 목록

    Returns:
        ExpenseBook.add_expense()가 반환하는 지출 정보
    """

    # --------------------------------------------------
    # 1. 입력된 지출 금액 검증
    # --------------------------------------------------

    # 입력된 금액을 float 형태로 변환한다.
    # 문자열 "100.5"처럼 입력된 경우에도 숫자로 처리할 수 있다.
    try:
        original_amount = float(original_amount)

    except (TypeError, ValueError):
        # 숫자로 변환할 수 없는 값이 들어오면 오류를 발생시킨다.
        raise ValueError("지출 금액은 숫자여야 합니다.")

    # 금액이 무한대 또는 NaN인지 확인하고,
    # 0 이하의 금액이 입력되지 않았는지도 확인한다.
    if not isfinite(original_amount) or original_amount <= 0:
        raise ValueError("지출 금액은 0보다 커야 합니다.")

    # 통화 코드를 대문자로 통일한다.
    # 예: "usd" → "USD"
    # 앞뒤 공백도 제거한다.
    expense_currency = expense_currency.strip().upper()

    # 통화 코드가 비어 있는 경우 오류를 발생시킨다.
    if not expense_currency:
        raise ValueError("지출 통화를 입력해야 합니다.")

    # 결제일이 입력되지 않은 경우에도 오류를 발생시킨다.
    # 결제일은 과거 환율을 조회할 때 필요하다.
    if not paid_at or not paid_at.strip():
        raise ValueError("결제일을 입력해야 합니다.")

    # --------------------------------------------------
    # 2. 정산 통화 확인
    # --------------------------------------------------

    # ExpenseBook 객체에 설정된 정산 통화를 가져온다.
    # 예를 들어 정산 통화가 KRW라면 모든 지출을 원화 기준으로 계산한다.
    settlement_currency = book.settlement_currency.upper()

    # --------------------------------------------------
    # 3. 환율 모듈을 이용한 금액 변환
    # --------------------------------------------------

    # currency.py의 getCurrencyfromTime()을 호출한다.
    #
    # 첫 번째 인자: 최종적으로 변환할 통화 (정산 통화)
    # 두 번째 인자: 실제 결제에 사용한 통화
    # 세 번째 인자: 원래 지출 금액
    # 네 번째 인자: 실제 결제 날짜
    #
    # 예: 100 USD를 2026-11-15 기준 KRW로 변환
    converted_amount = getCurrencyfromTime(
        settlement_currency,
        expense_currency,
        original_amount,
        paid_at,
    )

    # 환율 API 요청 실패 등으로 환산 결과가 없으면
    # 지출을 등록하지 않고 오류를 발생시킨다.
    if converted_amount is None:
        raise ValueError("환율 정보를 가져오지 못했습니다.")

    # --------------------------------------------------
    # 4. 환산 금액의 소수점 자리 정리
    # --------------------------------------------------

    # Decimal을 사용해 금액 계산에서 발생할 수 있는
    # 부동소수점 오차를 줄인다.
    #
    # 정산 모듈은 금액을 소수점 넷째 자리까지 관리하므로
    # 동일한 기준으로 금액을 정리한다.
    converted_amount = Decimal(str(converted_amount)).quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP,
    )

    # --------------------------------------------------
    # 5. 정산 모듈에 지출 등록 요청
    # --------------------------------------------------

    # 환율 변환이 끝났으므로 이제 정산 모듈에 전달한다.
    #
    # add_expense()는 전달받은 금액을 정산 통화 기준으로
    # 저장하고, 지출을 부담할 참가자들의 분담 금액을 계산한다.
    #
    # 여기서는 환율을 다시 계산하지 않는다.
    return book.add_expense(
        description=description,
        amount=converted_amount,
        paid_by=paid_by,
        participants=participants,
    )
