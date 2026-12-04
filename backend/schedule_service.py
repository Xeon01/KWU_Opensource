"""MySQL-backed calendar schedule management service. No HTTP/FastAPI coupling."""
import calendar
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

from database import get_db_connection
from trip_context import (
    TripAccessDenied,
    TripConflict,
    TripNotFound,
    TripStorageUnavailable,
    ensure_demo_trip,
    resolve_authenticated_trip,
)


SCHEDULE_CATEGORIES = {
    "general": {"code": "general", "label": "일반", "default_color": "#64748B"},
    "transport": {"code": "transport", "label": "이동/교통", "default_color": "#3B82F6"},
    "lodging": {"code": "lodging", "label": "숙소", "default_color": "#8B5CF6"},
    "food": {"code": "food", "label": "식사/카페", "default_color": "#F97316"},
    "sightseeing": {"code": "sightseeing", "label": "관광/액티비티", "default_color": "#10B981"},
    "shopping": {"code": "shopping", "label": "쇼핑", "default_color": "#EC4899"},
}

MAX_CALENDAR_SPAN_DAYS = 366

_DATE_ONLY_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z", re.ASCII)
_HEX_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}\Z", re.ASCII)
_COORD_SCALE = Decimal("0.000001")


class InvalidSchedule(ValueError):
    pass


class ScheduleNotFound(Exception):
    pass


class ScheduleStorageUnavailable(Exception):
    pass


@contextmanager
def _db(*, write: bool = False):
    """Open a DB connection via get_db_connection(); roll back and close safely."""
    connection = cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        yield cursor
        if write:
            connection.commit()
    except Exception as exc:
        if connection is not None:
            with suppress(Exception):
                connection.rollback()
        if isinstance(
            exc,
            (
                InvalidSchedule,
                ScheduleNotFound,
                TripNotFound,
                TripAccessDenied,
                TripConflict,
                TripStorageUnavailable,
            ),
        ):
            raise
        raise ScheduleStorageUnavailable(
            "일정 데이터를 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."
        ) from exc
    finally:
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        if connection is not None:
            with suppress(Exception):
                connection.close()


def resolve_trip_for_demo(alias: str) -> dict:
    seeded = ensure_demo_trip(alias, get_db_connection)
    return {
        "trip_id": seeded["trip_id"],
        "public_trip_id": alias,
        "actor_user_id": seeded["owner_id"],
        "allowed_user_ids": set(seeded["user_ids"].values()),
    }


def resolve_trip_for_user(trip_id: int, user_id: int) -> dict:
    return resolve_authenticated_trip(trip_id, user_id, get_db_connection)


def list_categories() -> list[dict]:
    return [dict(item) for item in SCHEDULE_CATEGORIES.values()]


def parse_schedule_datetime(value: str, *, end_of_day: bool = False) -> tuple[datetime, bool]:
    """Parse a naive date or datetime string; return (datetime, is_date_only)."""
    if not isinstance(value, str) or not value.strip():
        raise InvalidSchedule("일정 일시를 입력해 주세요.")
    cleaned = value.strip()

    if _DATE_ONLY_RE.fullmatch(cleaned):
        try:
            parsed_date = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise InvalidSchedule("올바른 날짜 형식이 아닙니다.") from exc
        if end_of_day:
            return datetime(parsed_date.year, parsed_date.month, parsed_date.day, 23, 59, 59), True
        return datetime(parsed_date.year, parsed_date.month, parsed_date.day, 0, 0, 0), True

    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise InvalidSchedule("올바른 일정 일시 형식이 아닙니다.") from exc

    if parsed.tzinfo is not None:
        raise InvalidSchedule("일정 일시에 시간대(timezone)를 포함할 수 없습니다.")

    return parsed.replace(microsecond=0), False


def _parse_date_only(value: str) -> date:
    if not isinstance(value, str) or not _DATE_ONLY_RE.fullmatch(value.strip()):
        raise InvalidSchedule("날짜는 YYYY-MM-DD 형식이어야 합니다.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise InvalidSchedule("올바른 날짜 형식이 아닙니다.") from exc


def normalize_schedule_times(
    start_raw: str | datetime,
    end_raw: str | datetime | None,
    all_day: bool,
) -> tuple[datetime, datetime]:
    if isinstance(start_raw, datetime):
        start_dt = start_raw.replace(microsecond=0)
    else:
        start_dt, _ = parse_schedule_datetime(start_raw, end_of_day=False)

    if all_day:
        start_dt = datetime(start_dt.year, start_dt.month, start_dt.day, 0, 0, 0)
        if end_raw is None:
            end_dt = datetime(start_dt.year, start_dt.month, start_dt.day, 23, 59, 59)
        elif isinstance(end_raw, datetime):
            end_dt = datetime(end_raw.year, end_raw.month, end_raw.day, 23, 59, 59)
        else:
            parsed_end, _ = parse_schedule_datetime(end_raw, end_of_day=True)
            end_dt = datetime(parsed_end.year, parsed_end.month, parsed_end.day, 23, 59, 59)
    else:
        if end_raw is None:
            end_dt = start_dt + timedelta(hours=1)
        elif isinstance(end_raw, datetime):
            end_dt = end_raw.replace(microsecond=0)
        else:
            end_dt, _ = parse_schedule_datetime(end_raw, end_of_day=True)

    if end_dt < start_dt:
        raise InvalidSchedule("종료 일시는 시작 일시보다 빠를 수 없습니다.")

    return start_dt, end_dt


def _validate_title(value) -> str:
    if not isinstance(value, str):
        raise InvalidSchedule("일정 제목은 문자열이어야 합니다.")
    cleaned = value.strip()
    if not 1 <= len(cleaned) <= 100:
        raise InvalidSchedule("일정 제목은 1~100자로 입력해 주세요.")
    return cleaned


def _validate_optional_text(value, *, max_len: int, field_label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidSchedule(f"{field_label}은(는) 문자열이어야 합니다.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise InvalidSchedule(f"{field_label}은(는) {max_len}자 이하로 입력해 주세요.")
    return cleaned


def _validate_category(value) -> str:
    if value is None:
        return "general"
    if not isinstance(value, str):
        raise InvalidSchedule("카테고리는 문자열이어야 합니다.")
    cleaned = value.strip().lower()
    if cleaned not in SCHEDULE_CATEGORIES:
        raise InvalidSchedule("지원하지 않는 일정 카테고리입니다.")
    return cleaned


def _validate_color(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidSchedule("색상 코드는 문자열이어야 합니다.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _HEX_COLOR_RE.fullmatch(cleaned):
        raise InvalidSchedule("색상 코드는 #RRGGBB 형식이어야 합니다.")
    return cleaned.upper()


def _parse_coordinate(value, *, min_val: Decimal, max_val: Decimal, label: str) -> Decimal:
    if isinstance(value, bool):
        raise InvalidSchedule(f"{label} 값이 올바르지 않습니다.")
    try:
        dec = (
            value
            if isinstance(value, Decimal)
            else Decimal(str(value).strip())
        )
    except (InvalidOperation, ValueError) as exc:
        raise InvalidSchedule(f"{label} 값이 올바르지 않습니다.") from exc
    if not dec.is_finite():
        raise InvalidSchedule(f"{label} 값이 올바르지 않습니다.")
    quantized = dec.quantize(_COORD_SCALE, rounding=ROUND_HALF_UP)
    if quantized < min_val or quantized > max_val:
        raise InvalidSchedule(f"{label} 범위가 올바르지 않습니다.")
    return quantized


def _validate_coordinates(latitude, longitude) -> tuple[Decimal | None, Decimal | None]:
    if latitude is None and longitude is None:
        return None, None
    if latitude is None or longitude is None:
        raise InvalidSchedule("위도와 경도는 함께 입력해야 합니다.")
    lat = _parse_coordinate(latitude, min_val=Decimal("-90"), max_val=Decimal("90"), label="위도")
    lon = _parse_coordinate(longitude, min_val=Decimal("-180"), max_val=Decimal("180"), label="경도")
    return lat, lon


def _validate_all_day(value) -> bool:
    if not isinstance(value, bool):
        raise InvalidSchedule("종일 여부는 boolean 값이어야 합니다.")
    return value


def _validate_schedule_payload(payload: dict) -> dict:
    all_day = _validate_all_day(payload.get("all_day", False))
    start_at, end_at = normalize_schedule_times(
        payload.get("start_at"),
        payload.get("end_at"),
        all_day,
    )
    latitude, longitude = _validate_coordinates(
        payload.get("latitude"),
        payload.get("longitude"),
    )
    return {
        "title": _validate_title(payload.get("title")),
        "description": _validate_optional_text(
            payload.get("description"), max_len=2000, field_label="일정 설명"
        ),
        "category": _validate_category(payload.get("category", "general")),
        "location_name": _validate_optional_text(
            payload.get("location_name"), max_len=150, field_label="장소명"
        ),
        "latitude": latitude,
        "longitude": longitude,
        "start_at": start_at,
        "end_at": end_at,
        "all_day": all_day,
        "color": _validate_color(payload.get("color")),
    }


def _coerce_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value.strip())
    raise ScheduleStorageUnavailable("저장된 일정 일시 형식이 올바르지 않습니다.")


def _serialize_schedule(row: dict, public_trip_id: str) -> dict:
    start_dt = _coerce_datetime(row["start_at"]).replace(microsecond=0)
    end_dt = _coerce_datetime(row["end_at"]).replace(microsecond=0)
    created_dt = _coerce_datetime(row["created_at"])
    updated_dt = _coerce_datetime(row["updated_at"])
    category = row["category"] if row["category"] in SCHEDULE_CATEGORIES else "general"
    color = row["color"]
    effective_color = color or SCHEDULE_CATEGORIES[category]["default_color"]

    return {
        "id": row["schedule_id"],
        "trip_id": public_trip_id,
        "database_trip_id": row["trip_id"],
        "title": row["title"],
        "description": row["description"],
        "category": category,
        "location_name": row["location_name"],
        "latitude": float(row["latitude"]) if row["latitude"] is not None else None,
        "longitude": float(row["longitude"]) if row["longitude"] is not None else None,
        "start_at": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "end_at": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "all_day": bool(row["all_day"]),
        "color": color,
        "effective_color": effective_color,
        "created_by": row["created_by_name"],
        "created_by_id": row["created_by"],
        "created_at": created_dt.isoformat(timespec="seconds"),
        "updated_at": updated_dt.isoformat(timespec="seconds"),
    }


def _assert_demo_member(trip_ctx: dict, user_id: int) -> None:
    allowed = trip_ctx.get("allowed_user_ids")
    if allowed is not None and user_id not in allowed:
        raise TripConflict("데모 일정 데이터에 다른 계정이 포함되어 있습니다.")


def _fetch_schedule_row(cursor, trip_id: int, schedule_id: int, *, for_update: bool = False) -> dict | None:
    sql = (
        "SELECT s.schedule_id, s.trip_id, s.created_by, u.user_name AS created_by_name, "
        "s.title, s.description, s.category, s.location_name, s.latitude, s.longitude, "
        "s.start_at, s.end_at, s.all_day, s.color, s.created_at, s.updated_at "
        "FROM schedules s "
        "JOIN users u ON u.user_id = s.created_by "
        "WHERE s.schedule_id = %s AND s.trip_id = %s"
    )
    if for_update:
        sql += " FOR UPDATE"
    cursor.execute(sql, (schedule_id, trip_id))
    return cursor.fetchone()


def to_fullcalendar_event(schedule: dict) -> dict:
    if schedule["all_day"]:
        start_date = schedule["start_at"][:10]
        end_date = date.fromisoformat(schedule["end_at"][:10])
        fc_start = start_date
        fc_end = (end_date + timedelta(days=1)).isoformat()
    else:
        fc_start = schedule["start_at"]
        fc_end = schedule["end_at"]

    return {
        "id": str(schedule["id"]),
        "title": schedule["title"],
        "start": fc_start,
        "end": fc_end,
        "allDay": schedule["all_day"],
        "color": schedule["effective_color"],
        "extendedProps": {
            "schedule_id": schedule["id"],
            "trip_id": schedule["trip_id"],
            "category": schedule["category"],
            "description": schedule["description"],
            "location_name": schedule["location_name"],
            "latitude": schedule["latitude"],
            "longitude": schedule["longitude"],
            "created_by": schedule["created_by"],
            "created_by_id": schedule["created_by_id"],
        },
    }


def build_calendar_view(
    schedules: list[dict],
    public_trip_id: str,
    database_trip_id: int,
    range_start_date: date,
    range_end_date: date,
    *,
    year: int | None = None,
    month: int | None = None,
) -> dict:
    events = [to_fullcalendar_event(item) for item in schedules]
    days: dict[str, list[dict]] = {}
    by_category: dict[str, int] = {}

    for item in schedules:
        cat = item["category"]
        by_category[cat] = by_category.get(cat, 0) + 1

        item_start = date.fromisoformat(item["start_at"][:10])
        item_end = date.fromisoformat(item["end_at"][:10])
        clamped_start = max(item_start, range_start_date)
        clamped_end = min(item_end, range_end_date)

        cursor_day = clamped_start
        while cursor_day <= clamped_end:
            key = cursor_day.isoformat()
            days.setdefault(key, []).append(item)
            cursor_day += timedelta(days=1)

    for day_key in days:
        days[day_key].sort(key=lambda s: (not s["all_day"], s["start_at"], s["id"]))

    ordered_days = {key: days[key] for key in sorted(days)}

    return {
        "trip_id": public_trip_id,
        "database_trip_id": database_trip_id,
        "range": {
            "start": range_start_date.isoformat(),
            "end": range_end_date.isoformat(),
            "year": year,
            "month": month,
        },
        "events": events,
        "days": ordered_days,
        "summary": {
            "total_count": len(schedules),
            "days_with_schedules": len(ordered_days),
            "by_category": by_category,
        },
    }


def create_schedule(trip_ctx: dict, payload: dict) -> dict:
    data = _validate_schedule_payload(payload)
    with _db(write=True) as cursor:
        cursor.execute(
            """INSERT INTO schedules
               (trip_id, created_by, title, description, category, location_name,
                latitude, longitude, start_at, end_at, all_day, color, created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))""",
            (
                trip_ctx["trip_id"],
                trip_ctx["actor_user_id"],
                data["title"],
                data["description"],
                data["category"],
                data["location_name"],
                data["latitude"],
                data["longitude"],
                data["start_at"],
                data["end_at"],
                1 if data["all_day"] else 0,
                data["color"],
            ),
        )
        schedule_id = cursor.lastrowid
        row = _fetch_schedule_row(cursor, trip_ctx["trip_id"], schedule_id)
        if not row:
            raise ScheduleStorageUnavailable("등록된 일정을 조회하지 못했습니다.")
        _assert_demo_member(trip_ctx, row["created_by"])
        return _serialize_schedule(row, trip_ctx["public_trip_id"])


def _escape_like(term: str) -> str:
    return term.replace("!", "!!").replace("%", "!%").replace("_", "!_")


def list_schedules(
    trip_ctx: dict,
    *,
    start: str | None = None,
    end: str | None = None,
    category: str | None = None,
    q: str | None = None,
) -> list[dict]:
    range_start = None
    range_end = None
    if start is not None:
        range_start, _ = parse_schedule_datetime(start, end_of_day=False)
    if end is not None:
        range_end, _ = parse_schedule_datetime(end, end_of_day=True)
    if range_start is not None and range_end is not None and range_end < range_start:
        raise InvalidSchedule("조회 종료 일시는 시작 일시보다 빠를 수 없습니다.")

    clean_category = None
    if category is not None and category.strip():
        clean_category = _validate_category(category)

    clean_q = None
    if q is not None:
        stripped_q = q.strip()
        if stripped_q:
            if len(stripped_q) > 100:
                raise InvalidSchedule("검색어는 100자 이하로 입력해 주세요.")
            clean_q = f"%{_escape_like(stripped_q)}%"

    clauses = ["s.trip_id = %s"]
    params: list = [trip_ctx["trip_id"]]

    if range_start is not None:
        clauses.append("s.end_at >= %s")
        params.append(range_start)
    if range_end is not None:
        clauses.append("s.start_at <= %s")
        params.append(range_end)
    if clean_category is not None:
        clauses.append("s.category = %s")
        params.append(clean_category)
    if clean_q is not None:
        clauses.append(
            "(s.title LIKE %s ESCAPE '!' OR COALESCE(s.description, '') LIKE %s ESCAPE '!' "
            "OR COALESCE(s.location_name, '') LIKE %s ESCAPE '!')"
        )
        params.extend([clean_q, clean_q, clean_q])

    sql = (
        "SELECT s.schedule_id, s.trip_id, s.created_by, u.user_name AS created_by_name, "
        "s.title, s.description, s.category, s.location_name, s.latitude, s.longitude, "
        "s.start_at, s.end_at, s.all_day, s.color, s.created_at, s.updated_at "
        "FROM schedules s "
        "JOIN users u ON u.user_id = s.created_by "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY s.start_at ASC, s.end_at ASC, s.schedule_id ASC"
    )

    with _db() as cursor:
        cursor.execute(sql, tuple(params))
        rows = cursor.fetchall()
        schedules = []
        for row in rows:
            _assert_demo_member(trip_ctx, row["created_by"])
            schedules.append(_serialize_schedule(row, trip_ctx["public_trip_id"]))
        return schedules


def get_calendar_view(
    trip_ctx: dict,
    *,
    year: int | None = None,
    month: int | None = None,
    start: str | None = None,
    end: str | None = None,
    category: str | None = None,
) -> dict:
    has_ym = year is not None or month is not None
    has_range = start is not None or end is not None

    if has_ym and has_range:
        raise InvalidSchedule("year/month와 start/end 조회 조건은 함께 사용할 수 없습니다.")

    if has_ym:
        if year is None or month is None:
            raise InvalidSchedule("year와 month를 모두 입력해 주세요.")
        if not 1970 <= year <= 2100:
            raise InvalidSchedule("연도는 1970~2100 범위여야 합니다.")
        if not 1 <= month <= 12:
            raise InvalidSchedule("월은 1~12 범위여야 합니다.")
        last_day = calendar.monthrange(year, month)[1]
        range_start_date = date(year, month, 1)
        range_end_date = date(year, month, last_day)
    elif has_range:
        if start is None or end is None:
            raise InvalidSchedule("start와 end 날짜를 모두 입력해 주세요.")
        range_start_date = _parse_date_only(start)
        range_end_date = _parse_date_only(end)
        if range_end_date < range_start_date:
            raise InvalidSchedule("조회 종료 날짜는 시작 날짜보다 빠를 수 없습니다.")
        if (range_end_date - range_start_date).days + 1 > MAX_CALENDAR_SPAN_DAYS:
            raise InvalidSchedule("캘린더 조회 기간은 최대 366일까지 가능합니다.")
    else:
        raise InvalidSchedule("year/month 또는 start/end 조회 기간을 지정해 주세요.")

    schedules = list_schedules(
        trip_ctx,
        start=range_start_date.isoformat(),
        end=range_end_date.isoformat(),
        category=category,
    )
    return build_calendar_view(
        schedules,
        trip_ctx["public_trip_id"],
        trip_ctx["trip_id"],
        range_start_date,
        range_end_date,
        year=year if has_ym else None,
        month=month if has_ym else None,
    )


def get_schedule(trip_ctx: dict, schedule_id: int) -> dict:
    with _db() as cursor:
        row = _fetch_schedule_row(cursor, trip_ctx["trip_id"], schedule_id)
        if not row:
            raise ScheduleNotFound("일정을 찾을 수 없습니다.")
        _assert_demo_member(trip_ctx, row["created_by"])
        return _serialize_schedule(row, trip_ctx["public_trip_id"])


def update_schedule(
    trip_ctx: dict,
    schedule_id: int,
    payload: dict,
    *,
    partial: bool = False,
) -> dict:
    with _db(write=True) as cursor:
        existing = _fetch_schedule_row(
            cursor, trip_ctx["trip_id"], schedule_id, for_update=True
        )
        if not existing:
            raise ScheduleNotFound("일정을 찾을 수 없습니다.")
        _assert_demo_member(trip_ctx, existing["created_by"])

        if partial:
            existing_start = _coerce_datetime(existing["start_at"]).replace(microsecond=0)
            existing_end = _coerce_datetime(existing["end_at"]).replace(microsecond=0)
            merged = {
                "title": payload["title"] if "title" in payload else existing["title"],
                "description": payload["description"] if "description" in payload else existing["description"],
                "category": payload["category"] if "category" in payload else existing["category"],
                "location_name": payload["location_name"] if "location_name" in payload else existing["location_name"],
                "latitude": payload["latitude"] if "latitude" in payload else existing["latitude"],
                "longitude": payload["longitude"] if "longitude" in payload else existing["longitude"],
                "all_day": payload["all_day"] if "all_day" in payload else bool(existing["all_day"]),
                "start_at": payload["start_at"] if "start_at" in payload else existing_start,
                "end_at": payload["end_at"] if "end_at" in payload else existing_end,
                "color": payload["color"] if "color" in payload else existing["color"],
            }
            data = _validate_schedule_payload(merged)
        else:
            data = _validate_schedule_payload(payload)

        cursor.execute(
            """UPDATE schedules
               SET title = %s,
                   description = %s,
                   category = %s,
                   location_name = %s,
                   latitude = %s,
                   longitude = %s,
                   start_at = %s,
                   end_at = %s,
                   all_day = %s,
                   color = %s,
                   updated_at = UTC_TIMESTAMP(6)
               WHERE schedule_id = %s AND trip_id = %s""",
            (
                data["title"],
                data["description"],
                data["category"],
                data["location_name"],
                data["latitude"],
                data["longitude"],
                data["start_at"],
                data["end_at"],
                1 if data["all_day"] else 0,
                data["color"],
                schedule_id,
                trip_ctx["trip_id"],
            ),
        )
        updated = _fetch_schedule_row(cursor, trip_ctx["trip_id"], schedule_id)
        if not updated:
            raise ScheduleStorageUnavailable("수정된 일정을 조회하지 못했습니다.")
        return _serialize_schedule(updated, trip_ctx["public_trip_id"])


def delete_schedule(trip_ctx: dict, schedule_id: int) -> None:
    with _db(write=True) as cursor:
        existing = _fetch_schedule_row(
            cursor, trip_ctx["trip_id"], schedule_id, for_update=True
        )
        if not existing:
            raise ScheduleNotFound("일정을 찾을 수 없습니다.")
        _assert_demo_member(trip_ctx, existing["created_by"])
        cursor.execute(
            "DELETE FROM schedules WHERE schedule_id = %s AND trip_id = %s",
            (schedule_id, trip_ctx["trip_id"]),
        )
