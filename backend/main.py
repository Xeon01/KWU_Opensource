import os
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import FastAPI, HTTPException, Depends, Path, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from currency import parse_payment_datetime
from database import get_db_connection, DEMO_MODE, in_demo_mode
from expense import ExpenseBook, minimize_transfers
from expense_service import CurrencyServiceError, register_expense
from currency_routes import router as currency_router
from auth_routes import (
    router as auth_router,
    frontend_origins,
    require_authenticated_user,
    require_origin,
)
from schedule_routes import router as schedule_router
from weather_routes import router as weather_router
from trip_context import (
    InvalidTrip,
    TripAccessDenied,
    TripConflict,
    TripNotFound,
    TripParticipantAlreadyExists,
    TripParticipantNotFound,
    TripStorageUnavailable,
    add_trip_participant_by_email,
    create_authenticated_trip,
    list_authenticated_trips,
    list_trip_participants,
    list_invitations, respond_to_invitation, remove_participant, delete_trip,
)

app = FastAPI(
    title="N-Trip API",
    description="N-Trip 여행 지출 및 정산 API (MySQL 저장)",
    version="1.1.0",
)

@app.middleware("http")
async def select_demo_database(request: Request, call_next):
    demo = request.headers.get("X-NTrip-Demo") == "1"
    if demo and (os.getenv("NTRIP_ENABLE_DEMO", "1") != "1"
                 or not request.client
                 or request.client.host not in {"127.0.0.1", "::1"}):
        return JSONResponse(status_code=403, content={"detail": "데모 모드는 로컬 실행에서만 이용할 수 있습니다."})
    marker = DEMO_MODE.set(demo)
    try:
        return await call_next(request)
    finally:
        DEMO_MODE.reset(marker)


app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(currency_router)
app.include_router(auth_router)
app.include_router(schedule_router)
app.include_router(weather_router)


_MAX_DB_DECIMAL = Decimal("99999999999.9999")


def _to_decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


class TripCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trip_name: str = Field(min_length=1, max_length=100)
    settlement_currency: str = Field(default="KRW", min_length=3, max_length=3)


class ExpenseRequest(BaseModel):
    description: str = Field(min_length=1, max_length=50)
    category: Literal["food", "transport", "lodging", "shopping", "sightseeing", "other"] = "other"
    original_amount: Decimal = Field(gt=0, max_digits=15, decimal_places=4, allow_inf_nan=False)
    expense_currency: str = Field(min_length=3, max_length=3)
    paid_at: str
    paid_by: int | str
    participants: list[int | str]


class ParticipantInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=254)


def _connection_or_503():
    try:
        return get_db_connection()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="MySQL 연결에 실패했습니다. backend/.env 설정을 확인해 주세요.") from exc


def _resolve_user_ids(context, keys: list[str]):
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("분담 참가자는 한 명 이상이어야 하며 중복될 수 없습니다.")
    if not set(keys) <= set(context["user_id_by_key"]):
        raise ValueError("해당 여행의 참가자가 아닙니다.")
    return {key: context["user_id_by_key"][key] for key in keys}


def _normalize_member_key(value: int | str) -> str:
    if isinstance(value, bool):
        raise ValueError("참가자 ID 형식이 올바르지 않습니다.")
    cleaned = str(value).strip()
    if not cleaned:
        raise ValueError("참가자 ID가 비어 있습니다.")
    return cleaned


def _resolve_expense_trip_context(trip_id: str, request: Request, *, require_csrf: bool, include_inactive=False, include_pending=False) -> dict:
    user = require_authenticated_user(request)
    if require_csrf:
        require_origin(request)
    if not (trip_id.isascii() and trip_id.isdigit() and int(trip_id) > 0):
        raise HTTPException(404, "여행을 찾을 수 없습니다.")

    try:
        info = list_trip_participants(
            int(trip_id), user["user_id"], get_db_connection,
            include_inactive=include_inactive, include_pending=include_pending,
        )
    except TripNotFound as exc:
        raise HTTPException(404, str(exc)) from None
    except TripAccessDenied as exc:
        raise HTTPException(403, str(exc)) from None
    except TripStorageUnavailable as exc:
        raise HTTPException(503, str(exc)) from None

    members = [
        {
            "key": str(m["user_id"]),
            "user_id": m["user_id"],
            "user_name": m["user_name"],
            "user_email": m["user_email"],
            "active": m["active"],
        }
        for m in info["participants"]
    ]
    return {
        "is_demo": in_demo_mode(),
        "public_trip_id": trip_id,
        "trip_id": info["trip_id"],
        "trip_name": info["trip_name"],
        "owner_id": info["owner_id"],
        "settlement_currency": info["settlement_currency"],
        "participants": [m["key"] for m in members],
        "user_ids": {m["key"]: m["user_id"] for m in members},
        "members": members,
        "pending_invitations": info["pending_invitations"],
        "member_by_key": {m["key"]: m for m in members},
        "key_by_user_id": {m["user_id"]: m["key"] for m in members},
        "user_id_by_key": {m["key"]: m["user_id"] for m in members},
    }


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


@app.get("/api/trips")
def list_trips(response: Response, user: dict = Depends(require_authenticated_user)):
    headers = {"Cache-Control": "no-store"}
    try:
        trips = list_authenticated_trips(user["user_id"], get_db_connection)
    except TripStorageUnavailable:
        raise HTTPException(503, "내 여행을 조회할 수 없습니다.", headers=headers) from None
    response.headers.update(headers)
    return {"trips": trips}


@app.post("/api/trips", status_code=201, dependencies=[Depends(require_origin)])
def create_trip(
    payload: TripCreateRequest,
    response: Response,
    user: dict = Depends(require_authenticated_user),
):
    headers = {"Cache-Control": "no-store"}
    try:
        trip = create_authenticated_trip(
            user["user_id"],
            payload.trip_name,
            payload.settlement_currency,
            get_db_connection,
        )
    except InvalidTrip as exc:
        raise HTTPException(400, str(exc), headers=headers) from None
    except TripStorageUnavailable:
        raise HTTPException(503, "여행을 생성할 수 없습니다.", headers=headers) from None
    response.headers.update(headers)
    return {"message": "여행이 생성되었습니다.", "trip": trip}


@app.get("/api/dashboard/summary")
def get_dashboard_summary(response: Response, user: dict = Depends(require_authenticated_user)):
    headers = {"Cache-Control": "no-store"}
    try:
        trips = list_authenticated_trips(user["user_id"], get_db_connection)
    except TripStorageUnavailable:
        raise HTTPException(503, "대시보드 정보를 조회할 수 없습니다.", headers=headers) from None

    if not trips:
        response.headers.update(headers)
        return {
            "trip_count": 0,
            "total_participants": 0,
            "companion_count": 0,
            "total_expense_count": 0,
            "total_schedule_count": 0,
            "spent_by_currency": {},
            "trips": [],
            "recent_activity": [],
        }

    trip_ids = [t["trip_id"] for t in trips]
    placeholders = ", ".join(["%s"] * len(trip_ids))
    trip_by_id = {t["trip_id"]: t for t in trips}

    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            f"SELECT trip_id, user_id FROM trip_participants WHERE active = 1 AND trip_id IN ({placeholders})",
            tuple(trip_ids),
        )
        tp_rows = cursor.fetchall()
        unique_users = set()
        participants_per_trip: dict[int, set[int]] = {tid: set() for tid in trip_ids}
        for row in tp_rows:
            unique_users.add(row["user_id"])
            participants_per_trip.setdefault(row["trip_id"], set()).add(row["user_id"])

        cursor.execute(
            f"""SELECT e.expense_id, e.trip_id, e.expense_category, e.amount, e.paid_at, u.user_name AS actor_name
                FROM expenses e
                JOIN users u ON u.user_id = e.paid_by
                WHERE e.trip_id IN ({placeholders})
                ORDER BY e.paid_at DESC, e.expense_id DESC""",
            tuple(trip_ids),
        )
        expense_rows = cursor.fetchall()

        cursor.execute(
            f"""SELECT s.schedule_id, s.trip_id, s.title, s.location_name, s.start_at, u.user_name AS actor_name
                FROM schedules s
                JOIN users u ON u.user_id = s.created_by
                WHERE s.trip_id IN ({placeholders})
                ORDER BY s.start_at DESC, s.schedule_id DESC""",
            tuple(trip_ids),
        )
        schedule_rows = cursor.fetchall()

        zero = Decimal("0.0000")
        expense_counts: dict[int, int] = {tid: 0 for tid in trip_ids}
        spent_per_trip: dict[int, Decimal] = {tid: zero for tid in trip_ids}
        spent_by_currency: dict[str, Decimal] = {}
        activities = []

        def _fmt_ts(val) -> str:
            if isinstance(val, datetime):
                return val.isoformat(sep=" ", timespec="seconds")
            return str(val).replace("T", " ")[:19]

        for row in expense_rows:
            tid = row["trip_id"]
            amt = _to_decimal(row["amount"]).quantize(Decimal("0.0001"))
            curr = trip_by_id[tid]["settlement_currency"]
            expense_counts[tid] = expense_counts.get(tid, 0) + 1
            spent_per_trip[tid] = spent_per_trip.get(tid, zero) + amt
            spent_by_currency[curr] = spent_by_currency.get(curr, zero) + amt
            activities.append(
                {
                    "id": f"expense-{row['expense_id']}",
                    "type": "expense",
                    "trip_id": tid,
                    "trip_name": trip_by_id[tid]["trip_name"],
                    "title": row["expense_category"],
                    "actor": row["actor_name"],
                    "amount": amt,
                    "currency": curr,
                    "location_name": None,
                    "timestamp": _fmt_ts(row["paid_at"]),
                }
            )

        schedule_counts: dict[int, int] = {tid: 0 for tid in trip_ids}
        for row in schedule_rows:
            tid = row["trip_id"]
            schedule_counts[tid] = schedule_counts.get(tid, 0) + 1
            activities.append(
                {
                    "id": f"schedule-{row['schedule_id']}",
                    "type": "schedule",
                    "trip_id": tid,
                    "trip_name": trip_by_id[tid]["trip_name"],
                    "title": row["title"],
                    "actor": row["actor_name"],
                    "amount": None,
                    "currency": None,
                    "location_name": row["location_name"],
                    "timestamp": _fmt_ts(row["start_at"]),
                }
            )

        activities.sort(key=lambda item: item["timestamp"], reverse=True)
        trip_summaries = [
            {
                "trip_id": t["trip_id"],
                "trip_name": t["trip_name"],
                "settlement_currency": t["settlement_currency"],
                "participant_count": len(participants_per_trip.get(t["trip_id"], set())),
                "schedule_count": schedule_counts.get(t["trip_id"], 0),
                "expense_count": expense_counts.get(t["trip_id"], 0),
                "total_spent": spent_per_trip.get(t["trip_id"], zero),
            }
            for t in trips
        ]

        companion_count = len([uid for uid in unique_users if uid != user["user_id"]])
        response.headers.update(headers)
        return {
            "trip_count": len(trips),
            "total_participants": len(unique_users),
            "companion_count": companion_count,
            "total_expense_count": len(expense_rows),
            "total_schedule_count": len(schedule_rows),
            "spent_by_currency": spent_by_currency,
            "trips": trip_summaries,
            "recent_activity": activities[:8],
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, "대시보드 정보를 조회할 수 없습니다.", headers=headers) from exc
    finally:
        cursor.close()
        connection.close()


@app.get("/api/trips/{trip_id}/participants")
def get_trip_participants(trip_id: str, request: Request, response: Response):
    headers = {"Cache-Control": "no-store"}
    context = _resolve_expense_trip_context(trip_id, request, require_csrf=False, include_pending=True)
    response.headers.update(headers)
    return {
        "trip_id": trip_id,
        "trip_name": context["trip_name"],
        "settlement_currency": context["settlement_currency"],
        "owner_id": context["owner_id"],
        "is_demo": in_demo_mode(),
        "participants": context["members"],
        "pending_invitations": context["pending_invitations"],
    }


@app.post("/api/trips/{trip_id}/participants", status_code=201, dependencies=[Depends(require_origin)])
def invite_trip_participant(
    trip_id: str,
    payload: ParticipantInviteRequest,
    response: Response,
    user: dict = Depends(require_authenticated_user),
):
    headers = {"Cache-Control": "no-store"}
    if not (trip_id.isascii() and trip_id.isdigit() and int(trip_id) > 0):
        raise HTTPException(404, "여행을 찾을 수 없습니다.", headers=headers)

    try:
        member = add_trip_participant_by_email(
            int(trip_id), user["user_id"], payload.email, get_db_connection
        )
    except InvalidTrip as exc:
        raise HTTPException(400, str(exc), headers=headers) from None
    except TripAccessDenied as exc:
        raise HTTPException(403, str(exc), headers=headers) from None
    except (TripNotFound, TripParticipantNotFound) as exc:
        raise HTTPException(404, str(exc), headers=headers) from None
    except TripParticipantAlreadyExists as exc:
        raise HTTPException(409, str(exc), headers=headers) from None
    except TripStorageUnavailable:
        raise HTTPException(503, "참가자를 추가할 수 없습니다.", headers=headers) from None

    response.headers.update(headers)
    return {
        "message": "초대를 보냈습니다. 상대방의 수락을 기다려 주세요.",
        "invitation": member,
    }


class InvitationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accept: bool


def _membership_call(fn, *args):
    try:
        return fn(*args, get_db_connection)
    except InvalidTrip as exc:
        raise HTTPException(400, str(exc)) from None
    except TripAccessDenied as exc:
        raise HTTPException(403, str(exc)) from None
    except (TripNotFound, TripParticipantNotFound) as exc:
        raise HTTPException(404, str(exc)) from None
    except (TripConflict, TripParticipantAlreadyExists) as exc:
        raise HTTPException(409, str(exc)) from None
    except TripStorageUnavailable as exc:
        raise HTTPException(503, str(exc)) from None


@app.get("/api/invitations")
def get_invitations(response: Response, user: dict = Depends(require_authenticated_user)):
    response.headers["Cache-Control"] = "no-store"
    return {"invitations": _membership_call(list_invitations, user["user_id"])}


@app.post("/api/invitations/{trip_id}/respond", dependencies=[Depends(require_origin)], status_code=204)
def reply_invitation(trip_id: int, payload: InvitationResponse, user: dict = Depends(require_authenticated_user)):
    _membership_call(respond_to_invitation, trip_id, user["user_id"], payload.accept)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@app.delete("/api/trips/{trip_id}/participants/{target_id}", dependencies=[Depends(require_origin)], status_code=204)
def kick_participant(trip_id: int, target_id: int, user: dict = Depends(require_authenticated_user)):
    _membership_call(remove_participant, trip_id, user["user_id"], target_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@app.delete("/api/trips/{trip_id}", dependencies=[Depends(require_origin)], status_code=204)
def delete_trip_route(trip_id: int, user: dict = Depends(require_authenticated_user)):
    _membership_call(delete_trip, trip_id, user["user_id"])
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


def _prepare_expense_payload(context: dict, request: ExpenseRequest, headers: dict):
    try:
        paid_by_key = _normalize_member_key(request.paid_by)
        participant_keys = [_normalize_member_key(p) for p in request.participants]
        user_ids = _resolve_user_ids(context, participant_keys)
        if paid_by_key not in context["user_id_by_key"]:
            raise ValueError("결제자는 해당 여행의 참가자여야 합니다.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc), headers=headers) from exc

    book = ExpenseBook(context["participants"], settlement_currency=context["settlement_currency"])
    try:
        payment_datetime = parse_payment_datetime(request.paid_at)
        result = register_expense(
            book=book,
            description=request.description,
            original_amount=request.original_amount,
            expense_currency=request.expense_currency,
            paid_at=request.paid_at,
            paid_by=paid_by_key,
            participants=participant_keys,
        )
    except CurrencyServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers=headers) from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc), headers=headers) from exc

    converted_amount = _to_decimal(result["amount"])
    if converted_amount > _MAX_DB_DECIMAL or any(_to_decimal(v) > _MAX_DB_DECIMAL for v in result["shares"].values()):
        raise HTTPException(
            status_code=400,
            detail="환산된 지출 금액이 저장 가능한 최대 범위를 초과했습니다.",
            headers=headers,
        )
    return paid_by_key, participant_keys, user_ids, payment_datetime, converted_amount, result


def _enrich_expense_result(context, result, expense_id, paid_by_key, participant_keys, user_ids):
    result["id"] = expense_id
    result["paid_by_id"] = context["user_id_by_key"][paid_by_key]
    result["paid_by"] = context["member_by_key"][paid_by_key]["user_name"]
    result["participant_ids"] = [user_ids[key] for key in participant_keys]
    result["participants"] = [context["member_by_key"][key]["user_name"] for key in participant_keys]
    result["shares"] = {
        context["member_by_key"][key]["user_name"]: share_val
        for key, share_val in result["shares"].items()
    }
    return result


@app.post("/api/trips/{trip_id}/expenses")
def create_expense(trip_id: str, request: ExpenseRequest, http_request: Request, response: Response):
    headers = {"Cache-Control": "no-store"}
    context = _resolve_expense_trip_context(trip_id, http_request, require_csrf=True)
    paid_by_key, participant_keys, user_ids, payment_datetime, converted_amount, result = (
        _prepare_expense_payload(context, request, headers)
    )

    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        # 기존 expense_category는 지출 내용으로 유지하고 category에 실제 분류를 저장한다.
        cursor.execute(
            """INSERT INTO expenses
               (trip_id, expense_category, category, paid_by, original_amount, expense_currency, amount, paid_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                context["trip_id"],
                request.description.strip(),
                request.category,
                context["user_id_by_key"][paid_by_key],
                request.original_amount,
                request.expense_currency.strip().upper(),
                converted_amount,
                payment_datetime,
            ),
        )
        expense_id = cursor.lastrowid

        for participant_key, share_amount in result["shares"].items():
            cursor.execute(
                """INSERT INTO expense_participants
                   (expense_id, trip_id, user_id, share_amount)
                   VALUES (%s, %s, %s, %s)""",
                (expense_id, context["trip_id"], user_ids[participant_key], _to_decimal(share_amount)),
            )
        connection.commit()
        result["category"] = request.category
        _enrich_expense_result(context, result, expense_id, paid_by_key, participant_keys, user_ids)
        response.headers.update(headers)
        return {
            "message": "지출 등록 성공 (MySQL 저장)",
            "trip_id": trip_id,
            "settlement_currency": context["settlement_currency"],
            "expense": result,
        }
    except (ValueError, Exception) as exc:
        connection.rollback()
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc), headers=headers) from exc
        raise HTTPException(status_code=500, detail="지출을 MySQL에 저장하지 못했습니다.", headers=headers) from exc
    finally:
        cursor.close()
        connection.close()


@app.put("/api/trips/{trip_id}/expenses/{expense_id}")
def update_expense_route(
    trip_id: str,
    request: ExpenseRequest,
    http_request: Request,
    response: Response,
    expense_id: int = Path(gt=0),
):
    headers = {"Cache-Control": "no-store"}
    context = _resolve_expense_trip_context(trip_id, http_request, require_csrf=True)
    paid_by_key, participant_keys, user_ids, payment_datetime, converted_amount, result = (
        _prepare_expense_payload(context, request, headers)
    )

    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT expense_id FROM expenses WHERE expense_id = %s AND trip_id = %s",
            (expense_id, context["trip_id"]),
        )
        if cursor.fetchone() is None:
            raise HTTPException(404, "지출 내역을 찾을 수 없습니다.", headers=headers)

        cursor.execute(
            """UPDATE expenses
               SET expense_category = %s,
                   category = %s,
                   paid_by = %s,
                   original_amount = %s,
                   expense_currency = %s,
                   amount = %s,
                   paid_at = %s
               WHERE expense_id = %s AND trip_id = %s""",
            (
                request.description.strip(),
                request.category,
                context["user_id_by_key"][paid_by_key],
                request.original_amount,
                request.expense_currency.strip().upper(),
                converted_amount,
                payment_datetime,
                expense_id,
                context["trip_id"],
            ),
        )
        cursor.execute(
            "DELETE FROM expense_participants WHERE expense_id = %s AND trip_id = %s",
            (expense_id, context["trip_id"]),
        )
        for participant_key, share_amount in result["shares"].items():
            cursor.execute(
                """INSERT INTO expense_participants
                   (expense_id, trip_id, user_id, share_amount)
                   VALUES (%s, %s, %s, %s)""",
                (expense_id, context["trip_id"], user_ids[participant_key], _to_decimal(share_amount)),
            )
        connection.commit()
        result["category"] = request.category
        _enrich_expense_result(context, result, expense_id, paid_by_key, participant_keys, user_ids)
        response.headers.update(headers)
        return {
            "message": "지출이 수정되었습니다.",
            "trip_id": trip_id,
            "settlement_currency": context["settlement_currency"],
            "expense": result,
        }
    except HTTPException:
        connection.rollback()
        raise
    except ValueError as exc:
        connection.rollback()
        raise HTTPException(status_code=400, detail=str(exc), headers=headers) from exc
    except Exception as exc:
        connection.rollback()
        raise HTTPException(status_code=500, detail="지출을 수정하지 못했습니다.", headers=headers) from exc
    finally:
        cursor.close()
        connection.close()


@app.get("/api/trips/{trip_id}/expenses")
def get_expenses(trip_id: str, request: Request, response: Response):
    headers = {"Cache-Control": "no-store"}
    context = _resolve_expense_trip_context(trip_id, request, require_csrf=False)
    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT e.expense_id, e.expense_category, e.category, payer.user_name AS paid_by, payer.user_id AS payer_id,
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
                """SELECT u.user_id, u.user_name, ep.share_amount
                   FROM expense_participants ep
                   JOIN users u ON u.user_id = ep.user_id
                   WHERE ep.expense_id = %s AND ep.trip_id = %s
                   ORDER BY u.user_id""",
                (row["expense_id"], context["trip_id"]),
            )
            shares_rows = cursor.fetchall()
            participants = [item["user_name"] for item in shares_rows]
            participant_ids = [item["user_id"] for item in shares_rows]
            expenses.append({
                "id": row["expense_id"],
                "description": row["expense_category"],
                "category": row["category"],
                "paid_by": row["paid_by"],
                "paid_by_id": row["payer_id"],
                "participants": participants,
                "participant_ids": participant_ids,
                "shares": {item["user_name"]: _to_decimal(item["share_amount"]) for item in shares_rows},
                "original_amount": _to_decimal(row["original_amount"]),
                "expense_currency": row["expense_currency"],
                "amount": _to_decimal(row["amount"]),
                "paid_at": row["paid_at"].isoformat(sep=" ") if isinstance(row["paid_at"], datetime) else str(row["paid_at"]),
            })
        response.headers.update(headers)
        return {
            "trip_id": trip_id,
            "database_trip_id": context["trip_id"],
            "trip_name": context["trip_name"],
            "settlement_currency": context["settlement_currency"],
            "expenses": expenses,
        }
    finally:
        cursor.close()
        connection.close()


@app.delete("/api/trips/{trip_id}/expenses/{expense_id}", status_code=204, response_class=Response)
def delete_expense_route(
    trip_id: str,
    request: Request,
    expense_id: int = Path(gt=0),
):
    headers = {"Cache-Control": "no-store"}
    context = _resolve_expense_trip_context(trip_id, request, require_csrf=True)
    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT expense_id FROM expenses WHERE expense_id = %s AND trip_id = %s",
            (expense_id, context["trip_id"]),
        )
        if cursor.fetchone() is None:
            raise HTTPException(404, "지출 내역을 찾을 수 없습니다.", headers=headers)

        cursor.execute(
            "DELETE FROM expense_participants WHERE expense_id = %s AND trip_id = %s",
            (expense_id, context["trip_id"]),
        )
        cursor.execute(
            "DELETE FROM expenses WHERE expense_id = %s AND trip_id = %s",
            (expense_id, context["trip_id"]),
        )
        connection.commit()
        return Response(status_code=204, headers=headers)
    except HTTPException:
        connection.rollback()
        raise
    except Exception as exc:
        connection.rollback()
        raise HTTPException(500, "지출을 삭제하지 못했습니다.", headers=headers) from exc
    finally:
        cursor.close()
        connection.close()


@app.get("/api/trips/{trip_id}/settlement")
def get_trip_settlement(trip_id: str, request: Request, response: Response):
    headers = {"Cache-Control": "no-store"}
    context = _resolve_expense_trip_context(trip_id, request, require_csrf=False, include_inactive=True)
    connection = _connection_or_503()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT expense_id, paid_by, amount FROM expenses WHERE trip_id = %s",
            (context["trip_id"],),
        )
        expense_rows = cursor.fetchall()

        cursor.execute(
            "SELECT expense_id, user_id, share_amount FROM expense_participants WHERE trip_id = %s",
            (context["trip_id"],),
        )
        share_rows = cursor.fetchall()

        zero = Decimal("0.0000")
        totals = {
            member["key"]: {"paid": zero, "owed": zero}
            for member in context["members"]
        }
        total_amount = zero

        for row in expense_rows:
            payer_id = row["paid_by"]
            amount_dec = _to_decimal(row["amount"]).quantize(Decimal("0.0001"))
            total_amount += amount_dec
            payer_key = context["key_by_user_id"].get(payer_id)
            if payer_key is not None:
                totals[payer_key]["paid"] += amount_dec

        for row in share_rows:
            uid = row["user_id"]
            share_dec = _to_decimal(row["share_amount"]).quantize(Decimal("0.0001"))
            member_key = context["key_by_user_id"].get(uid)
            if member_key is not None:
                totals[member_key]["owed"] += share_dec

        balances_by_key = {}
        participant_summaries = []
        for member in context["members"]:
            key = member["key"]
            paid = totals[key]["paid"]
            owed = totals[key]["owed"]
            balance = paid - owed
            balances_by_key[key] = balance
            participant_summaries.append(
                {
                    "key": key,
                    "user_id": member["user_id"],
                    "user_name": member["user_name"],
                    "user_email": member["user_email"],
                    "active": member["active"],
                    "paid": paid,
                    "owed": owed,
                    "balance": balance,
                }
            )

        strategy = "exact" if sum(balance != 0 for balance in balances_by_key.values()) <= 12 else "greedy"
        raw_transfers = minimize_transfers(balances_by_key, strategy=strategy)
        transfers = []
        for transfer in raw_transfers:
            from_member = context["member_by_key"][transfer["from_person"]]
            to_member = context["member_by_key"][transfer["to_person"]]
            transfers.append(
                {
                    "from_key": from_member["key"],
                    "from_user_id": from_member["user_id"],
                    "from_name": from_member["user_name"],
                    "to_key": to_member["key"],
                    "to_user_id": to_member["user_id"],
                    "to_name": to_member["user_name"],
                    "amount": transfer["amount"],
                }
            )

        response.headers.update(headers)
        return {
            "trip_id": trip_id,
            "database_trip_id": context["trip_id"],
            "trip_name": context["trip_name"],
            "settlement_currency": context["settlement_currency"],
            "is_demo": context["is_demo"],
            "expense_count": len(expense_rows),
            "total_amount": total_amount,
            "minimum_guaranteed": strategy == "exact",
            "participants": participant_summaries,
            "transfers": transfers,
        }
    finally:
        cursor.close()
        connection.close()
