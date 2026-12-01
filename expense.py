"""여행별 지출·환산·정산을 정산 통화의 소수 넷째 자리까지 처리한다."""
from collections.abc import Mapping
from copy import deepcopy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache
from datetime import datetime
from math import isfinite


_AMOUNT_SCALE = 10_000
_AMOUNT_STEP = Decimal('0.0001')
_MAX_AMOUNT_UNITS = 999_999_999_999_999  # DB의 DECIMAL(15,4) 범위


def _valid_participant_id(value):
    """DB의 양수 정수 ID와 기존 문자열 ID를 검증한다."""
    return (type(value) is int and value > 0) or (
        isinstance(value, str) and bool(value.strip())
    )


def _members(values):
    """참가자 ID가 비어 있거나 중복되지 않는지 검사한다."""
    if isinstance(values, (str, bytes)):
        raise ValueError('participants must be a sequence of participant IDs')
    result = tuple(values)
    if not result or any(not _valid_participant_id(v) for v in result):
        raise ValueError('participant IDs must be positive integers or nonempty strings')
    if len(set(result)) != len(result):
        raise ValueError('duplicate participant IDs')
    return result


def _currency_code(value):
    """세 글자 통화 코드를 대문자로 정규화한다."""
    if not isinstance(value, str):
        raise ValueError('통화 코드는 문자열이어야 합니다.')
    code = value.strip().upper()
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        raise ValueError('통화 코드는 USD처럼 영문 세 글자여야 합니다.')
    return code


def _positive_decimal(value):
    """지출 원금 또는 환산액을 양수 Decimal로 변환한다."""
    if type(value) not in (int, float, Decimal):
        raise ValueError('금액과 환율은 숫자여야 합니다.')
    amount = Decimal(str(value))
    if not amount.is_finite() or amount <= 0:
        raise ValueError('금액과 환율은 유한한 양수여야 합니다.')
    try:
        number = float(amount)
    except OverflowError as error:
        raise ValueError('금액 또는 환율이 허용 범위를 벗어났습니다.') from error
    if not isfinite(number) or number == 0:
        raise ValueError('금액 또는 환율이 허용 범위를 벗어났습니다.')
    return amount


def _minor_units(value):
    """유한한 금액을 검증하고 정산 통화의 0.0001 단위 정수로 변환한다."""
    if type(value) not in (int, float, Decimal):
        raise ValueError('amount must be numeric')
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError('amount must be finite')
    numerator, denominator = amount.as_integer_ratio()
    units, remainder = divmod(numerator * _AMOUNT_SCALE, denominator)
    if remainder:
        raise ValueError('amount must have at most four decimal places')
    return units


def _money(value, *, zero=False):
    """지출액 또는 부담액을 검증하고 정산 통화의 0.0001 단위 정수로 반환한다."""
    units = _minor_units(value)
    if units < (0 if zero else 1):
        raise ValueError('amount is below the allowed minimum')
    if units > _MAX_AMOUNT_UNITS:
        raise ValueError('금액이 DECIMAL(15,4) 저장 범위를 벗어났습니다.')
    return units


def _share_units(shares, participants):
    """새 사용자 지정 부담액을 내부 정수 단위로 변환한다."""
    if not isinstance(shares, Mapping):
        raise ValueError('부담액은 참가자 ID와 금액으로 구성된 사전이어야 합니다.')
    if any(not _valid_participant_id(person) for person in shares):
        raise ValueError('부담액의 참가자 ID가 유효하지 않습니다.')
    if set(shares) != set(participants):
        raise ValueError('shares must match beneficiaries exactly')
    return {person: _money(shares[person], zero=True) for person in participants}


def _public_expense(expense):
    """지출 내역을 복사하고 금액을 정산 통화 단위 float로 변환한다."""
    result = deepcopy(expense)
    result['amount'] /= _AMOUNT_SCALE
    result['shares'] = {person: units / _AMOUNT_SCALE for person, units in result['shares'].items()}
    return result


def minimize_transfers(balances, *, strategy='exact'):
    """잔액이 양수이면 받을 돈, 음수이면 보낼 돈이다.

    정확 탐색은 잔액이 0이 아닌 참가자가 최대 12명일 때 송금 횟수를 최소화한다.
    더 큰 모임에서는 strategy='greedy'를 지정할 수 있다. 이 방식은 최소 송금 횟수를 보장하지 않는다.
    """
    units = {person: _minor_units(value) for person, value in balances.items()}
    return _settle_units(units, strategy=strategy)


def _settle_units(balances, *, strategy):
    """정산 통화의 0.0001 단위 잔액으로 송금 계획을 계산하고 정산 통화 단위로 반환한다."""
    if strategy not in ('exact', 'greedy'):
        raise ValueError('unknown settlement strategy')
    for person, amount in balances.items():
        if not _valid_participant_id(person) or type(amount) is not int:
            raise ValueError('invalid balance')
    if sum(balances.values()) != 0:
        raise ValueError('balances must sum to zero')
    people = tuple(p for p, value in balances.items() if value)
    initial = tuple(balances[p] for p in people)
    if strategy == 'exact' and len(people) > 12:
        raise ValueError('exact settlement supports at most 12 nonzero balances; use greedy explicitly')

    @lru_cache(None)
    def solve(state):
        """현재 잔액을 모두 정리하는 최소 송금 조합을 찾는다."""
        i = next((i for i, v in enumerate(state) if v), None)
        if i is None:
            return ()
        best = None
        seen = set()
        for j in range(i + 1, len(state)):
            if state[i] * state[j] >= 0 or state[j] in seen:
                continue
            seen.add(state[j])
            updated = list(state)
            # i의 잔액을 전부 정산한다. j는 받은 금액을 다른 참가자에게 전달할 수 있다.
            updated[j] += state[i]
            updated[i] = 0
            sender, receiver = (i, j) if state[i] < 0 else (j, i)
            candidate = ((sender, receiver, abs(state[i])),) + solve(tuple(updated))
            if best is None or len(candidate) < len(best):
                best = candidate
            if state[i] + state[j] == 0:
                break
        return best

    if strategy == 'exact':
        result = solve(initial)
    else:
        state = list(initial)
        result = []
        while any(state):
            debtor = min(range(len(state)), key=state.__getitem__)
            creditor = max(range(len(state)), key=state.__getitem__)
            amount = min(-state[debtor], state[creditor])
            result.append((debtor, creditor, amount))
            state[debtor] += amount
            state[creditor] -= amount
    return [
        dict(from_person=people[i], to_person=people[j], amount=value / _AMOUNT_SCALE)
        for i, j, value in result
    ]


class ExpenseBook:
    """한 여행의 지출을 메모리에 저장하며, 조회 결과는 복사본으로 반환한다."""

    def __init__(self, participants, *, settlement_currency='KRW'):
        """참가자 목록과 비어 있는 여행 지출 장부를 초기화한다."""
        self._participants = _members(participants)
        self._settlement_currency = _currency_code(settlement_currency)
        self._expenses = {}
        self._next_id = 1

    @property
    def participants(self):
        """장부에 등록된 참가자 ID 목록을 반환한다."""
        return self._participants

    @property
    def settlement_currency(self):
        """이 여행의 정산 통화를 반환한다."""
        return self._settlement_currency

    def _validated(self, description, amount, paid_by, participants, shares=None):
        """지출 정보를 검증하고 참가자별 부담액을 계산한다."""
        participants = _members(participants)
        shares_units = None if shares is None else _share_units(shares, participants)
        return self._build_expense(description, _money(amount), paid_by, participants, shares_units)

    def _build_expense(self, description, amount, paid_by, participants, shares):
        """내부 정수 단위로 지출 내역을 구성하고 부담액 합계를 검증한다."""
        if not isinstance(description, str) or not description.strip():
            raise ValueError('description is required')
        description = description.strip()
        if len(description) > 50:
            raise ValueError('지출 내용은 50자 이내로 입력해 주세요.')
        members = participants
        if not _valid_participant_id(paid_by):
            raise ValueError('결제자 ID가 유효하지 않습니다.')
        if paid_by not in self._participants or not set(members) <= set(self._participants):
            raise ValueError('payer and beneficiaries must belong to this trip')
        if shares is None:
            quotient, remainder = divmod(amount, len(members))
            allocation = {p: quotient + (i < remainder) for i, p in enumerate(members)}
        else:
            if set(shares) != set(members):
                raise ValueError('shares must match beneficiaries exactly')
            allocation = {p: shares[p] for p in members}
            if sum(allocation.values()) != amount:
                raise ValueError('shares must sum to amount')
        return dict(
            description=description,
            amount=amount,
            paid_by=paid_by,
            participants=list(members),
            shares=allocation,
            allocation='equal' if shares is None else 'custom',
        )

    def add_expense(
        self, description, amount, paid_by, participants, *,
        shares=None, expense_currency=None, paid_at=None,
    ):
        """통화를 지정하면 amount를 원본 금액으로 받아 결제일 환율로 등록한다.

        shares는 정산 통화 기준 금액이다.
        expense_service에서 이미 환산한 금액은 통화·결제일을 생략해 전달한다.
        """
        participants = _members(participants)
        conversion = {}
        if expense_currency is not None:
            self._validated(description, amount, paid_by, participants)
            conversion = self._convert_expense(amount, expense_currency, paid_at)
            amount = conversion.pop('amount')
        elif paid_at is not None:
            raise ValueError('결제일과 함께 지출 통화를 지정해 주세요.')
        expense = self._validated(description, amount, paid_by, participants, shares)
        expense.update(conversion)
        return self._register_expense(expense)

    def _register_expense(self, expense):
        """검증된 지출에 ID를 부여하고 장부에 저장한다."""
        expense_id = self._next_id
        expense['id'] = expense_id
        result = _public_expense(expense)
        self._expenses[expense_id] = expense
        self._next_id += 1
        return result

    def _convert_expense(self, original_amount, expense_currency, paid_at):
        """currency 모듈에서 결제일 기준 환산액을 받아 소수 넷째 자리로 정리한다."""
        currency = _currency_code(expense_currency)
        if not isinstance(paid_at, str):
            raise ValueError('결제일을 ISO 날짜 또는 날짜·시간 문자열로 입력해 주세요.')
        payment = datetime.fromisoformat(paid_at)
        if payment.tzinfo is not None:
            raise ValueError('결제 장소의 현지 날짜·시간을 입력해 주세요.')
        original = _positive_decimal(original_amount)
        if currency == self.settlement_currency:
            converted = original
        else:
            from currency import getCurrencyfromTime

            converted = getCurrencyfromTime(
                self.settlement_currency,
                currency,
                float(original),
                payment.date().isoformat(),
            )
            if converted is None:
                raise ValueError('결제일 기준 환율 정보를 가져오지 못했습니다.')
            converted = _positive_decimal(converted)
        try:
            converted = converted.quantize(_AMOUNT_STEP, rounding=ROUND_HALF_UP)
        except InvalidOperation as error:
            raise ValueError('환산 금액이 허용 범위를 벗어났습니다.') from error
        return dict(
            amount=converted,
            original_amount=float(original),
            expense_currency=currency,
            settlement_currency=self.settlement_currency,
            paid_at=payment.isoformat(sep=' '),
        )

    def get_expense(self, expense_id):
        """ID로 지출 한 건을 조회한다."""
        if type(expense_id) is not int or expense_id not in self._expenses:
            raise KeyError(expense_id)
        return _public_expense(self._expenses[expense_id])

    def get_expenses(self):
        """등록된 지출 내역 전체를 조회한다."""
        return [_public_expense(expense) for expense in self._expenses.values()]

    def update_expense(self, expense_id, **changes):
        """지출을 수정한다. 환산 지출의 amount는 원본 통화 금액이다.

        금액·통화·결제일을 바꿀 때만 다시 환산한다.
        사용자 지정 부담액도 바뀌면 shares를 전달하고, 균등 분배는 None을 지정한다.
        """
        if type(expense_id) is not int or expense_id not in self._expenses:
            raise KeyError(expense_id)
        old = self._expenses[expense_id]
        allowed = {
            'description', 'amount', 'paid_by', 'participants', 'shares',
            'expense_currency', 'paid_at',
        }
        if not changes.keys() <= allowed:
            raise ValueError('unknown expense field')
        description = changes.get('description', old['description'])
        paid_by = changes.get('paid_by', old['paid_by'])
        participants = _members(changes.get('participants', old['participants']))
        shares = old['shares'] if old['allocation'] == 'custom' else None
        if 'shares' in changes:
            new_shares = changes['shares']
            shares = None if new_shares is None else _share_units(new_shares, participants)

        amount = old['amount']
        conversion = {}
        currency_changes = changes.keys() & {'amount', 'expense_currency', 'paid_at'}
        if currency_changes:
            if 'expense_currency' in changes or 'original_amount' in old:
                original = changes.get(
                    'amount', old.get('original_amount', Decimal(amount) / _AMOUNT_SCALE)
                )
                self._validated(description, original, paid_by, participants)
                conversion = self._convert_expense(
                    original,
                    changes.get('expense_currency', old.get('expense_currency')),
                    changes.get('paid_at', old.get('paid_at')),
                )
                amount = _money(conversion.pop('amount'))
            else:
                if 'paid_at' in changes:
                    raise ValueError('결제일과 함께 지출 통화를 지정해 주세요.')
                amount = _money(changes['amount'])
        validated = self._build_expense(description, amount, paid_by, participants, shares)
        updated = old | validated | conversion
        result = _public_expense(updated)
        self._expenses[expense_id] = updated
        return result

    def delete_expense(self, expense_id):
        """ID로 지출을 삭제하고 삭제한 내역을 반환한다."""
        old = self.get_expense(expense_id)
        del self._expenses[expense_id]
        return old

    def summary(self):
        """개인별 결제액, 부담액, 잔액과 전체 지출을 집계한다."""
        return self._public_summary(self._summary_units())

    def _public_summary(self, report):
        """정수 단위 집계를 정산 통화 단위 float로 변환한다."""
        return {
            'total': report['total'] / _AMOUNT_SCALE,
            'settlement_currency': self.settlement_currency,
            'people': {
                person: {key: value / _AMOUNT_SCALE for key, value in row.items()}
                for person, row in report['people'].items()
            },
        }

    def _summary_units(self):
        """정산 통화의 0.0001 단위 정수로 결제액, 부담액, 잔액을 집계한다."""
        people = {p: dict(paid=0, owed=0, balance=0) for p in self.participants}
        for expense in self._expenses.values():
            people[expense['paid_by']]['paid'] += expense['amount']
            for person, amount in expense['shares'].items():
                people[person]['owed'] += amount
        for row in people.values():
            row['balance'] = row['paid'] - row['owed']
        return dict(total=sum(e['amount'] for e in self._expenses.values()), people=people)

    def settle(self, *, strategy='exact'):
        """개인별 잔액으로 송금 계획을 계산해 집계 결과와 함께 반환한다."""
        units = self._summary_units()
        report = self._public_summary(units)
        report['transfers'] = _settle_units(
            {p: row['balance'] for p, row in units['people'].items()},
            strategy=strategy,
        )
        report['strategy'] = strategy
        report['minimum_guaranteed'] = strategy == 'exact'
        return report


def _read_participants(prompt):
    """쉼표로 구분된 참가자 ID를 읽고 앞뒤 공백을 제거한다."""
    return [person.strip() for person in input(prompt).split(',')]


def _read_expense_fields():
    """터미널에서 지출 등록과 수정에 공통으로 필요한 값을 읽는다."""
    return dict(
        description=input('Description: '),
        amount=Decimal(input('KRW: ')),
        paid_by=input('Payer ID: ').strip(),
        participants=_read_participants('Beneficiary IDs (comma separated): '),
    )


def main():
    """터미널에서 실행하는 예제다. 서비스에서는 모임 모듈이 참가자 ID를 제공한다."""
    import json
    while True:
        try:
            book = ExpenseBook(_read_participants('Participant IDs (comma separated): '))
            break
        except (ValueError, TypeError) as error:
            print('Invalid input:', error)
        except (EOFError, KeyboardInterrupt):
            return
    while True:
        try:
            command = input('add / list / update / delete / settle / quit: ').strip()
            if command == 'quit':
                break
            if command in ('add', 'update'):
                expense_id = int(input('Expense ID: ')) if command == 'update' else None
                fields = _read_expense_fields()
                if expense_id is None:
                    result = book.add_expense(**fields)
                else:
                    result = book.update_expense(expense_id, **fields, shares=None)
            elif command == 'delete':
                result = book.delete_expense(int(input('Expense ID: ')))
            elif command == 'list':
                result = book.get_expenses()
            elif command == 'settle':
                result = book.settle()
            else:
                print('Unknown command')
                continue
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except (ValueError, KeyError, TypeError, InvalidOperation) as error:
            print('Invalid input:', error)
        except (EOFError, KeyboardInterrupt):
            return


if __name__ == '__main__':
    main()
