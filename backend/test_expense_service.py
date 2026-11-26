from decimal import Decimal
import unittest
from unittest.mock import patch

from expense import ExpenseBook
from expense_service import register_expense


class TestExpenseService(unittest.TestCase):

    # 테스트에 사용할 ExpenseBook 객체를 생성하는 함수
    def setUp(self):
        self.book = ExpenseBook(
            participants=["user1", "user2"],
            settlement_currency="KRW"
        )

    # 테스트 1: 환율 변환 후 지출이 정상적으로 등록되는지 확인
    @patch("expense_service.getCurrencyfromTime")
    def test_register_expense_success(self, mock_currency):

        # 실제 환율 API 대신 가상의 환산 결과(Decimal)를 사용한다.
        # 100 USD를 1300.1234 환율로 변환한 금액이라고 가정한다.
        mock_currency.return_value = Decimal("130012.34")

        result = register_expense(
            book=self.book,
            description="호텔 숙박비",
            original_amount=100,
            expense_currency="USD",
            paid_at="2026-11-15",
            paid_by="user1",
            participants=["user1", "user2"],
        )

        # 환율 함수가 Decimal 원금과 함께 올바른 인자로 호출되었는지 확인한다.
        mock_currency.assert_called_once_with(
            "KRW",
            "USD",
            Decimal("100"),
            "2026-11-15",
        )

        # 지출 등록 결과가 Decimal 금액으로 반환되었는지 확인한다.
        self.assertIsNotNone(result)
        self.assertEqual(result["amount"], Decimal("130012.34"))
        self.assertEqual(
            result["shares"],
            {"user1": Decimal("65006.17"), "user2": Decimal("65006.17")},
        )

        # ExpenseBook에 지출이 하나 등록되었는지 확인한다.
        expenses = self.book.get_expenses()
        self.assertEqual(len(expenses), 1)

        print("\n[테스트 1 성공]")
        print("환율 변환 및 지출 등록 정상")


    # 테스트 2: 환율 정보를 가져오지 못하면 지출 등록을 중단하는지 확인
    @patch("expense_service.getCurrencyfromTime")
    def test_register_expense_currency_failure(self, mock_currency):

        # 환율 API 실패 상황을 가정한다.
        # currency.py는 환율 변환에 실패하면 None을 반환한다.
        mock_currency.return_value = None

        # ValueError가 발생하는지 확인한다.
        with self.assertRaises(ValueError):
            register_expense(
                book=self.book,
                description="식사 비용",
                original_amount=50,
                expense_currency="USD",
                paid_at="2026-11-15",
                paid_by="user1",
                participants=["user1", "user2"],
            )

        # 환율 변환 실패 시 지출이 등록되지 않아야 한다.
        expenses = self.book.get_expenses()
        self.assertEqual(len(expenses), 0)

        print("\n[테스트 2 성공]")
        print("환율 변환 실패 시 지출 등록 중단 정상")


    # 테스트 3: 잘못된 지출 금액을 입력하면 거부하는지 확인
    @patch("expense_service.getCurrencyfromTime")
    def test_register_expense_invalid_amount(self, mock_currency):

        # 금액이 잘못되었으므로 환율 함수는 호출되지 않아야 한다.
        with self.assertRaises(ValueError):
            register_expense(
                book=self.book,
                description="잘못된 지출",
                original_amount=-100,
                expense_currency="USD",
                paid_at="2026-11-15",
                paid_by="user1",
                participants=["user1", "user2"],
            )

        mock_currency.assert_not_called()

        # 잘못된 금액으로 지출이 등록되지 않았는지 확인한다.
        expenses = self.book.get_expenses()
        self.assertEqual(len(expenses), 0)

        print("\n[테스트 3 성공]")
        print("잘못된 지출 금액 검증 정상")


# 이 파일을 직접 실행했을 때 테스트를 시작한다.
if __name__ == "__main__":
    unittest.main(verbosity=2)
