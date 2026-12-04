"""FastAPI routes for calendar-based trip schedule management."""
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from auth_routes import require_authenticated_user, require_demo_access, require_origin
import schedule_service
from schedule_service import (
    InvalidSchedule,
    ScheduleNotFound,
    ScheduleStorageUnavailable,
)
from trip_context import (
    DEMO_TRIPS,
    TripAccessDenied,
    TripConflict,
    TripNotFound,
    TripStorageUnavailable,
)


class ScheduleRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def wrapped(request):
            try:
                response = await handler(request)
            except HTTPException as exc:
                raise HTTPException(
                    exc.status_code,
                    exc.detail,
                    headers={**(exc.headers or {}), "Cache-Control": "no-store"},
                ) from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return wrapped


router = APIRouter(tags=["schedules"])
trip_router = APIRouter(
    prefix="/api/trips/{trip_id}/schedules",
    route_class=ScheduleRoute,
)


class ScheduleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    category: str = Field(default="general", min_length=1, max_length=30)
    location_name: str | None = Field(default=None, max_length=150)
    latitude: float | Decimal | None = Field(default=None, allow_inf_nan=False)
    longitude: float | Decimal | None = Field(default=None, allow_inf_nan=False)
    start_at: str = Field(min_length=1, max_length=64)
    end_at: str | None = Field(default=None, max_length=64)
    all_day: bool = False
    color: str | None = Field(default=None, max_length=7)


class SchedulePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, min_length=1, max_length=30)
    location_name: str | None = Field(default=None, max_length=150)
    latitude: float | Decimal | None = Field(default=None, allow_inf_nan=False)
    longitude: float | Decimal | None = Field(default=None, allow_inf_nan=False)
    start_at: str | None = Field(default=None, min_length=1, max_length=64)
    end_at: str | None = Field(default=None, max_length=64)
    all_day: bool | None = None
    color: str | None = Field(default=None, max_length=7)


def _translate_domain_error(exc: Exception) -> HTTPException:
    if isinstance(exc, InvalidSchedule):
        return HTTPException(400, str(exc))
    if isinstance(exc, TripAccessDenied):
        return HTTPException(403, str(exc))
    if isinstance(exc, (TripNotFound, ScheduleNotFound)):
        return HTTPException(404, str(exc))
    if isinstance(exc, TripConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, (TripStorageUnavailable, ScheduleStorageUnavailable)):
        return HTTPException(503, str(exc))
    return HTTPException(500, "일정 요청을 처리하지 못했습니다.")


def _resolve_trip_access(trip_id: str, request: Request, *, require_csrf: bool) -> dict:
    if trip_id in DEMO_TRIPS:
        require_demo_access(request)
        try:
            return schedule_service.resolve_trip_for_demo(trip_id)
        except (TripNotFound, TripConflict, TripStorageUnavailable) as exc:
            raise _translate_domain_error(exc) from None

    user = require_authenticated_user(request)
    if require_csrf:
        require_origin(request)
    if not (trip_id.isascii() and trip_id.isdigit() and int(trip_id) > 0):
        raise HTTPException(404, "여행을 찾을 수 없습니다.")

    try:
        return schedule_service.resolve_trip_for_user(int(trip_id), user["user_id"])
    except (TripNotFound, TripAccessDenied, TripStorageUnavailable) as exc:
        raise _translate_domain_error(exc) from None


@router.get("/api/schedules/categories")
def get_schedule_categories():
    return {"categories": schedule_service.list_categories()}


@trip_router.post("", status_code=201)
def create_schedule_route(trip_id: str, payload: ScheduleCreateRequest, request: Request):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=True)
    try:
        schedule = schedule_service.create_schedule(trip_ctx, payload.model_dump())
    except (InvalidSchedule, TripConflict, TripStorageUnavailable, ScheduleStorageUnavailable) as exc:
        raise _translate_domain_error(exc) from None
    return {
        "message": "일정이 등록되었습니다.",
        "trip_id": trip_id,
        "schedule": schedule,
    }


@trip_router.get("")
def list_schedules_route(
    trip_id: str,
    request: Request,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None),
):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=False)
    try:
        schedules = schedule_service.list_schedules(
            trip_ctx, start=start, end=end, category=category, q=q
        )
    except (InvalidSchedule, TripConflict, TripStorageUnavailable, ScheduleStorageUnavailable) as exc:
        raise _translate_domain_error(exc) from None
    return {
        "trip_id": trip_id,
        "database_trip_id": trip_ctx["trip_id"],
        "filters": {
            "start": start,
            "end": end,
            "category": category,
            "q": q,
        },
        "schedules": schedules,
    }


@trip_router.get("/calendar")
def get_calendar_route(
    trip_id: str,
    request: Request,
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    category: str | None = Query(default=None),
):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=False)
    try:
        return schedule_service.get_calendar_view(
            trip_ctx, year=year, month=month, start=start, end=end, category=category
        )
    except (InvalidSchedule, TripConflict, TripStorageUnavailable, ScheduleStorageUnavailable) as exc:
        raise _translate_domain_error(exc) from None


@trip_router.get("/{schedule_id}")
def get_schedule_route(
    trip_id: str,
    request: Request,
    schedule_id: int = Path(gt=0),
):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=False)
    try:
        schedule = schedule_service.get_schedule(trip_ctx, schedule_id)
    except (ScheduleNotFound, TripConflict, TripStorageUnavailable, ScheduleStorageUnavailable) as exc:
        raise _translate_domain_error(exc) from None
    return {"trip_id": trip_id, "schedule": schedule}


@trip_router.put("/{schedule_id}")
def replace_schedule_route(
    trip_id: str,
    payload: ScheduleCreateRequest,
    request: Request,
    schedule_id: int = Path(gt=0),
):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=True)
    try:
        schedule = schedule_service.update_schedule(
            trip_ctx, schedule_id, payload.model_dump(), partial=False
        )
    except (
        InvalidSchedule,
        ScheduleNotFound,
        TripConflict,
        TripStorageUnavailable,
        ScheduleStorageUnavailable,
    ) as exc:
        raise _translate_domain_error(exc) from None
    return {
        "message": "일정이 수정되었습니다.",
        "trip_id": trip_id,
        "schedule": schedule,
    }


@trip_router.patch("/{schedule_id}")
def patch_schedule_route(
    trip_id: str,
    payload: SchedulePatchRequest,
    request: Request,
    schedule_id: int = Path(gt=0),
):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=True)
    try:
        schedule = schedule_service.update_schedule(
            trip_ctx,
            schedule_id,
            payload.model_dump(exclude_unset=True),
            partial=True,
        )
    except (
        InvalidSchedule,
        ScheduleNotFound,
        TripConflict,
        TripStorageUnavailable,
        ScheduleStorageUnavailable,
    ) as exc:
        raise _translate_domain_error(exc) from None
    return {
        "message": "일정이 수정되었습니다.",
        "trip_id": trip_id,
        "schedule": schedule,
    }


@trip_router.delete("/{schedule_id}", status_code=204, response_class=Response)
def delete_schedule_route(
    trip_id: str,
    request: Request,
    schedule_id: int = Path(gt=0),
):
    trip_ctx = _resolve_trip_access(trip_id, request, require_csrf=True)
    try:
        schedule_service.delete_schedule(trip_ctx, schedule_id)
    except (ScheduleNotFound, TripConflict, TripStorageUnavailable, ScheduleStorageUnavailable) as exc:
        raise _translate_domain_error(exc) from None
    return Response(status_code=204)


router.include_router(trip_router)
