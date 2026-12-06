"""Shared trip resolution and fail-closed demo trip seeding."""
from contextlib import suppress
import secrets


DEMO_TRIPS = {
    "demo-jeju": {
        "name": "제주에서 보내는 가을",
        "participants": ["user1", "user2"],
        "settlement_currency": "KRW",
    }
}


class TripNotFound(Exception):
    pass


class TripAccessDenied(Exception):
    pass


class TripConflict(Exception):
    pass


class TripStorageUnavailable(Exception):
    pass


def _open_connection(connect_fn):
    try:
        return connect_fn()
    except Exception as exc:
        raise TripStorageUnavailable(
            "MySQL 연결에 실패했습니다. backend/.env 설정을 확인해 주세요."
        ) from exc


def ensure_demo_trip(alias: str, connect_fn) -> dict:
    """Seed explicitly identified demo rows only; never adopt a real/legacy user by name."""
    config = DEMO_TRIPS.get(alias)
    if config is None:
        raise TripNotFound("지원하지 않는 데모 여행 ID입니다.")

    connection = _open_connection(connect_fn)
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
                raise TripConflict("데모 사용자 정보가 충돌합니다.")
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
        if (
            not trip
            or trip["trip_user_id"] != owner_id
            or trip["settlement_currency"] != config["settlement_currency"]
        ):
            raise TripConflict("데모 여행 정보가 충돌합니다.")
        trip_id = trip["trip_id"]
        cursor.execute(
            "SELECT user_id FROM trip_participants WHERE trip_id = %s FOR UPDATE",
            (trip_id,),
        )
        existing_ids = {row["user_id"] for row in cursor.fetchall()}
        if not existing_ids <= set(user_ids.values()):
            raise TripConflict("데모 여행에 다른 계정이 포함되어 있습니다.")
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
            "owner_id": owner_id,
            "settlement_currency": config["settlement_currency"],
        }
    except (TripNotFound, TripConflict, TripStorageUnavailable):
        with suppress(Exception):
            connection.rollback()
        raise
    except Exception as exc:
        with suppress(Exception):
            connection.rollback()
        raise TripStorageUnavailable(
            "데모 여행을 준비하지 못했습니다. DB 마이그레이션을 확인해 주세요."
        ) from exc
    finally:
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        with suppress(Exception):
            connection.close()


def list_authenticated_trips(user_id: int, connect_fn) -> list[dict]:
    """List non-demo trips in which the signed-in user is a participant."""
    connection = _open_connection(connect_fn)
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT t.trip_id, t.trip_name, t.settlement_currency "
            "FROM trip_participants AS p JOIN trips AS t ON t.trip_id = p.trip_id "
            "WHERE p.user_id = %s AND t.demo_key IS NULL "
            "ORDER BY t.trip_id DESC",
            (user_id,),
        )
        return cursor.fetchall()
    except Exception as exc:
        raise TripStorageUnavailable(
            "내 여행을 조회하지 못했습니다. 잠시 후 다시 시도해 주세요."
        ) from exc
    finally:
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        with suppress(Exception):
            connection.close()


def resolve_authenticated_trip(trip_id: int, user_id: int, connect_fn) -> dict:
    """Resolve a non-demo trip and verify the authenticated user is a participant."""
    connection = _open_connection(connect_fn)
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT trip_id, trip_name, trip_user_id, settlement_currency, demo_key "
            "FROM trips WHERE trip_id = %s",
            (trip_id,),
        )
        row = cursor.fetchone()
        if not row or row["demo_key"] is not None:
            raise TripNotFound("여행을 찾을 수 없습니다.")

        cursor.execute(
            "SELECT 1 AS member FROM trip_participants WHERE trip_id = %s AND user_id = %s",
            (trip_id, user_id),
        )
        if cursor.fetchone() is None:
            raise TripAccessDenied("해당 여행에 접근할 권한이 없습니다.")

        return {
            "trip_id": row["trip_id"],
            "public_trip_id": str(row["trip_id"]),
            "actor_user_id": user_id,
            "allowed_user_ids": None,
        }
    except (TripNotFound, TripAccessDenied, TripStorageUnavailable):
        raise
    except Exception as exc:
        raise TripStorageUnavailable(
            "여행 정보를 조회하지 못했습니다. 잠시 후 다시 시도해 주세요."
        ) from exc
    finally:
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        with suppress(Exception):
            connection.close()
