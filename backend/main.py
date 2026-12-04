from datetime import datetime
from decimal import Decimal
import secrets

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from currency import parse_payment_datetime
from database import get_db_connection
from expense import ExpenseBook
from expense_service import CurrencyServiceError, register_expense
from currency_routes import router as currency_router
from auth_routes import router as auth_router, frontend_origins, require_demo_access

app = FastAPI(
    title="N-Trip API",
    description="N-Trip 여행 지출 및 정산 API (MySQL 저장)",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(currency_router)
app.include_router(auth_router)

# 프론트엔드의 demo-jeju 문자열을 실제 MySQL 여행 레코드로 연결한다.
DEMO_TRIPS = {
    "demo-jeju": {
        "name": "제주에서 보내는 가을",
        "participants": ["user1", "user2"],
        "settlement_currency": "KRW",
    }
}


_MAX_DB_DECIMAL = Decimal("99999999999.9999")


def _to_decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


class ExpenseBookRequest(BaseModel):
    participants: list[str]
    settlement_currency: str = "KRW"


class ExpenseRequest(BaseModel):
    description: str = Field(min_length=1, max_length=50)
    original_amount: Decimal = Field(gt=0, max_digits=15, decimal_places=4, allow_inf_nan=False)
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
    """Seed explicitly identified demo rows only; never adopt a real/legacy user by name."""
    config = DEMO_TRIPS.get(alias)
    if config is None:
        raise HTTPException(status_code=404, detail="지원하지 않는 데모 여행 ID입니다.")

    connection = _connection_or_503()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        user_ids = {}
        for username in config["participants"]:
            key = f"{alias}:{username}"
            # A unique demo_key serializes concurrent creation without name collisions.
            cursor.execute(
                "INSERT INTO users (user_password, user_name, demo_key) VALUES (%s, %s, %s) "
                "ON DUPLICATE KEY UPDATE user_id = user_id",
                (secrets.token_urlsafe(32), username, key),
            )
            cursor.execute(
                "SELECT user_id, user_name, user_email FROM users WHERE demo_key = %s FOR UPDATE",
                (key,),
            )
            row = cursor.fetchone()
            if not row or row["user_email"] is not None or row["user_name"] != username:
                raise HTTPException(409, "데모 사용자 정보가 충돌합니다.")
            user_ids[username] = row["user_id"]

        owner_id = user_ids[config["participants"][0]]
        cursor.execute(
            "INSERT INTO trips (trip_name, trip_user_id, settlement_currency, demo_key) "
            "VALUES (%s, %s, %s, %s) ON DUPLICATE KEY UPDATE trip_id = trip_id",
            (config["name"], owner_id, config["settlement_currency"], alias),
        )
        cursor.execute(
            "SELECT trip_id, trip_user_id, settlement_currency FROM trips WHERE demo_key = %s FOR UPDATE",
            (alias,),
        )
        trip = cursor.fetchone()
        if not trip or trip["trip_user_id"] != owner_id or trip["settlement_currency"] != config["settlement_currency"]:
            raise HTTPException(409, "데모 여행 정보가 충돌합니다.")
        trip_id = trip["trip_id"]
        cursor.execute("SELECT user_id FROM trip_participants WHERE trip_id = %s FOR UPDATE", (trip_id,))
        existing_ids = {row["user_id"] for row in cursor.fetchall()}
        if not existing_ids <= set(user_ids.values()):
            raise HTTPException(409, "데모 여행에 다른 계정이 포함되어 있습니다.")
        for user_id in user_ids.values():
            if user_id not in existing_ids:
                cursor.execute(
                    "INSERT INTO trip_participants (trip_id, user_id) VALUES (%s, %s)",
                    (trip_id, user_id),
                )
        connection.commit()
        return {
            "trip_id": trip_id,
            "participants": config["participants"],
            "user_ids": user_ids,
            "settlement_currency": config["settlement_currency"],
        }
    except HTTPException:
        connection.rollback()
        raise
    except Exception as exc:
        connection.rollback()
        raise HTTPException(503, "데모 여행을 준비하지 못했습니다. DB 마이그레이션을 확인해 주세요.") from exc
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def _get_trip_context(alias: str):
    return _ensure_demo_trip(alias)


def _resolve_user_ids(context, names: list[str]):
    if not names or len(set(names)) != len(names):
        raise ValueError("분담 참가자는 한 명 이상이어야 하며 중복될 수 없습니다.")
    if not set(names) <= set(context["user_ids"]):
        raise ValueError("해당 데모 여행의 참가자가 아닙니다.")
    return {name: context["user_ids"][name] for name in names}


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


@app.post("/api/trips/{trip_id}/expense-book", dependencies=[Depends(require_demo_access)])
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


@app.post("/api/trips/{trip_id}/expenses", dependencies=[Depends(require_demo_access)])
def create_expense(trip_id: str, request: ExpenseRequest):
    context = _get_trip_context(trip_id)
    if request.paid_by not in request.participants:
        raise HTTPException(status_code=400, detail="결제자는 분담 참가자 목록에도 포함되어야 합니다.")

    # 기존 환율 모듈과 ExpenseBook의 검증·분담 계산을 그대로 재사용한다.
    book = ExpenseBook(context["participants"], settlement_currency=context["settlement_currency"])
    try:
        payment_datetime = parse_payment_datetime(request.paid_at)
        result = register_expense(
            book=book,
            description=request.description,
            original_amount=request.original_amount,
            expense_currency=request.expense_currency,
            paid_at=request.paid_at,
            paid_by=request.paid_by,
            participants=request.participants,
        )
    except CurrencyServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    converted_amount = _to_decimal(result["amount"])
    if converted_amount > _MAX_DB_DECIMAL or any(_to_decimal(v) > _MAX_DB_DECIMAL for v in result["shares"].values()):
        raise HTTPException(status_code=400, detail="환산된 지출 금액이 저장 가능한 최대 범위를 초과했습니다.")

    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        user_ids = _resolve_user_ids(context, request.participants)
        if request.paid_by not in user_ids:
            raise ValueError("결제자는 해당 여행의 참가자여야 합니다.")

        # 현재 DB 스키마에는 description 컬럼이 없어 expense_category에 화면의 지출 내용을 저장한다.
        cursor.execute(
            """INSERT INTO expenses
               (trip_id, expense_category, paid_by, original_amount, expense_currency, amount, paid_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                context["trip_id"], request.description.strip(), user_ids[request.paid_by],
                request.original_amount, request.expense_currency.strip().upper(),
                converted_amount, payment_datetime,
            ),
        )
        expense_id = cursor.lastrowid

        for participant_name, share_amount in result["shares"].items():
            cursor.execute(
                """INSERT INTO expense_participants
                   (expense_id, trip_id, user_id, share_amount)
                   VALUES (%s, %s, %s, %s)""",
                (expense_id, context["trip_id"], user_ids[participant_name], _to_decimal(share_amount)),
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


@app.get("/api/trips/{trip_id}/expenses", dependencies=[Depends(require_demo_access)])
def get_expenses(trip_id: str):
    context = _get_trip_context(trip_id)
    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT e.expense_id, e.expense_category, payer.user_name AS paid_by, payer.user_id AS payer_id,
                      e.original_amount, e.expense_currency, e.amount, e.paid_at
               FROM expenses e
               JOIN users payer ON payer.user_id = e.paid_by
               WHERE e.trip_id = %s ORDER BY e.paid_at DESC, e.expense_id DESC""",
            (context["trip_id"],),
        )
        rows = cursor.fetchall()
        expenses = []
        for row in rows:
            if row["payer_id"] not in context["user_ids"].values():
                raise HTTPException(409, "데모 지출 데이터에 다른 계정이 포함되어 있습니다.")
            cursor.execute(
                """SELECT u.user_id, u.user_name, ep.share_amount
                   FROM expense_participants ep
                   JOIN users u ON u.user_id = ep.user_id
                   WHERE ep.expense_id = %s AND ep.trip_id = %s
                   ORDER BY u.user_id""",
                (row["expense_id"], context["trip_id"]),
            )
            shares_rows = cursor.fetchall()
            if any(item["user_id"] not in context["user_ids"].values() for item in shares_rows):
                raise HTTPException(409, "데모 지출 데이터에 다른 계정이 포함되어 있습니다.")
            participants = [item["user_name"] for item in shares_rows]
            expenses.append({
                "id": row["expense_id"],
                "description": row["expense_category"],
                "paid_by": row["paid_by"],
                "participants": participants,
                "shares": {item["user_name"]: _to_decimal(item["share_amount"]) for item in shares_rows},
                "original_amount": _to_decimal(row["original_amount"]),
                "expense_currency": row["expense_currency"],
                "amount": _to_decimal(row["amount"]),
                "paid_at": row["paid_at"].isoformat(sep=" ") if isinstance(row["paid_at"], datetime) else str(row["paid_at"]),
            })
        return {"trip_id": trip_id, "database_trip_id": context["trip_id"], "expenses": expenses}
    finally:
        cursor.close()
        connection.close()
