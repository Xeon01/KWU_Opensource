from datetime import datetime, date
from decimal import Decimal
import secrets

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import get_db_connection
from expense import ExpenseBook
from expense_service import register_expense

app = FastAPI(
    title="N-Trip API",
    description="N-Trip 여행 지출 및 정산 API (MySQL 저장)",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 프론트엔드의 demo-jeju 문자열을 실제 MySQL 여행 레코드로 연결한다.
DEMO_TRIPS = {
    "demo-jeju": {
        "name": "제주에서 보내는 가을",
        "participants": ["user1", "user2"],
        "settlement_currency": "KRW",
    }
}


class ExpenseBookRequest(BaseModel):
    participants: list[str]
    settlement_currency: str = "KRW"


class ExpenseRequest(BaseModel):
    description: str = Field(min_length=1, max_length=50)
    original_amount: float = Field(gt=0)
    expense_currency: str = Field(min_length=3, max_length=3)
    paid_at: str
    paid_by: str
    participants: list[str]


def _connection_or_503():
    try:
        return get_db_connection()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="MySQL 연결에 실패했습니다. backend/.env 설정을 확인해 주세요.") from exc


def _ensure_demo_trip(alias: str):
    """demo-jeju용 테스트 계정·여행·참가자를 멱등적으로 준비한다."""
    config = DEMO_TRIPS.get(alias)
    if config is None:
        raise HTTPException(status_code=404, detail="지원하지 않는 데모 여행 ID입니다.")

    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        user_ids = {}
        for username in config["participants"]:
            cursor.execute("SELECT user_id FROM users WHERE user_name = %s ORDER BY user_id LIMIT 1", (username,))
            row = cursor.fetchone()
            if row:
                user_ids[username] = row["user_id"]
            else:
                # 이 값은 로그인용 비밀번호가 아닌 데모 계정의 임의 placeholder다.
                cursor.execute(
                    "INSERT INTO users (user_password, user_name) VALUES (%s, %s)",
                    (secrets.token_urlsafe(32), username),
                )
                user_ids[username] = cursor.lastrowid

        cursor.execute("SELECT trip_id FROM trips WHERE trip_name = %s ORDER BY trip_id LIMIT 1", (config["name"],))
        trip = cursor.fetchone()
        if trip:
            trip_id = trip["trip_id"]
        else:
            cursor.execute(
                "INSERT INTO trips (trip_name, trip_user_id, settlement_currency) VALUES (%s, %s, %s)",
                (config["name"], user_ids[config["participants"][0]], config["settlement_currency"]),
            )
            trip_id = cursor.lastrowid

        for username, user_id in user_ids.items():
            cursor.execute(
                "INSERT IGNORE INTO trip_participants (trip_id, user_id) VALUES (%s, %s)",
                (trip_id, user_id),
            )
        connection.commit()
        return {
            "trip_id": trip_id,
            "participants": config["participants"],
            "user_ids": user_ids,
            "settlement_currency": config["settlement_currency"],
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _get_trip_context(alias: str):
    seeded = _ensure_demo_trip(alias)
    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT settlement_currency FROM trips WHERE trip_id = %s", (seeded["trip_id"],))
        trip = cursor.fetchone()
        if not trip:
            raise HTTPException(status_code=404, detail="여행 정보를 찾을 수 없습니다.")
        return seeded | {"settlement_currency": trip["settlement_currency"]}
    finally:
        cursor.close()
        connection.close()


def _resolve_user_ids(cursor, trip_id: int, names: list[str]):
    if not names or len(set(names)) != len(names):
        raise ValueError("분담 참가자는 한 명 이상이어야 하며 중복될 수 없습니다.")
    resolved = {}
    for name in names:
        cursor.execute(
            """SELECT u.user_id FROM users u
               JOIN trip_participants tp ON tp.user_id = u.user_id
               WHERE tp.trip_id = %s AND u.user_name = %s
               ORDER BY u.user_id LIMIT 1""",
            (trip_id, name),
        )
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"'{name}'은(는) 해당 여행의 참가자가 아닙니다.")
        resolved[name] = row["user_id"]
    return resolved


@app.get("/")
def home():
    return {"message": "N-Trip Backend is running!"}


@app.get("/api/health")
def health_check():
    connection = _connection_or_503()
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()
        return {"status": "ok", "message": "Backend and MySQL are working"}
    finally:
        connection.close()


@app.post("/api/trips/{trip_id}/expense-book")
def create_expense_book(trip_id: str, request: ExpenseBookRequest):
    seeded = _get_trip_context(trip_id)
    if set(request.participants) != set(seeded["participants"]):
        raise HTTPException(status_code=400, detail="데모 여행 참가자는 user1, user2입니다.")
    if request.settlement_currency.upper() != seeded["settlement_currency"].upper():
        raise HTTPException(status_code=400, detail="현재 데모 여행의 정산 통화는 KRW입니다.")
    return {
        "message": "MySQL 여행 장부 확인 완료",
        "trip_id": trip_id,
        "database_trip_id": seeded["trip_id"],
        "participants": seeded["participants"],
        "settlement_currency": seeded["settlement_currency"],
    }


@app.post("/api/trips/{trip_id}/expenses")
def create_expense(trip_id: str, request: ExpenseRequest):
    context = _get_trip_context(trip_id)
    if request.paid_by not in request.participants:
        raise HTTPException(status_code=400, detail="결제자는 분담 참가자 목록에도 포함되어야 합니다.")

    # 기존 환율 모듈과 ExpenseBook의 검증·분담 계산을 그대로 재사용한다.
    book = ExpenseBook(context["participants"], settlement_currency=context["settlement_currency"])
    try:
        result = register_expense(
            book=book,
            description=request.description,
            original_amount=request.original_amount,
            expense_currency=request.expense_currency,
            paid_at=request.paid_at,
            paid_by=request.paid_by,
            participants=request.participants,
        )
        payment_datetime = datetime.fromisoformat(request.paid_at)
        if isinstance(payment_datetime, date) and not isinstance(payment_datetime, datetime):
            payment_datetime = datetime.combine(payment_datetime, datetime.min.time())
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        user_ids = _resolve_user_ids(cursor, context["trip_id"], request.participants)
        if request.paid_by not in user_ids:
            raise ValueError("결제자는 해당 여행의 참가자여야 합니다.")

        # 현재 DB 스키마에는 description 컬럼이 없어 expense_category에 화면의 지출 내용을 저장한다.
        cursor.execute(
            """INSERT INTO expenses
               (trip_id, expense_category, paid_by, original_amount, expense_currency, amount, paid_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                context["trip_id"], request.description.strip(), user_ids[request.paid_by],
                Decimal(str(request.original_amount)), request.expense_currency.upper(),
                Decimal(str(result["amount"])), payment_datetime,
            ),
        )
        expense_id = cursor.lastrowid

        for participant_name, share_amount in result["shares"].items():
            cursor.execute(
                """INSERT INTO expense_participants
                   (expense_id, trip_id, user_id, share_amount)
                   VALUES (%s, %s, %s, %s)""",
                (expense_id, context["trip_id"], user_ids[participant_name], Decimal(str(share_amount))),
            )
        connection.commit()
        result["id"] = expense_id
        return {"message": "지출 등록 성공 (MySQL 저장)", "trip_id": trip_id, "expense": result}
    except (ValueError, Exception) as exc:
        connection.rollback()
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise HTTPException(status_code=500, detail="지출을 MySQL에 저장하지 못했습니다.") from exc
    finally:
        cursor.close()
        connection.close()


@app.get("/api/trips/{trip_id}/expenses")
def get_expenses(trip_id: str):
    context = _get_trip_context(trip_id)
    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT e.expense_id, e.expense_category, payer.user_name AS paid_by,
                      e.original_amount, e.expense_currency, e.amount, e.paid_at
               FROM expenses e
               JOIN users payer ON payer.user_id = e.paid_by
               WHERE e.trip_id = %s ORDER BY e.paid_at DESC, e.expense_id DESC""",
            (context["trip_id"],),
        )
        rows = cursor.fetchall()
        expenses = []
        for row in rows:
            cursor.execute(
                """SELECT u.user_name, ep.share_amount
                   FROM expense_participants ep
                   JOIN users u ON u.user_id = ep.user_id
                   WHERE ep.expense_id = %s AND ep.trip_id = %s
                   ORDER BY u.user_id""",
                (row["expense_id"], context["trip_id"]),
            )
            shares_rows = cursor.fetchall()
            participants = [item["user_name"] for item in shares_rows]
            expenses.append({
                "id": row["expense_id"],
                "description": row["expense_category"],
                "paid_by": row["paid_by"],
                "participants": participants,
                "shares": {item["user_name"]: float(item["share_amount"]) for item in shares_rows},
                "original_amount": float(row["original_amount"]),
                "expense_currency": row["expense_currency"],
                "amount": float(row["amount"]),
                "paid_at": row["paid_at"].isoformat(sep=" "),
            })
        return {"trip_id": trip_id, "database_trip_id": context["trip_id"], "expenses": expenses}
    finally:
        cursor.close()
        connection.close()
