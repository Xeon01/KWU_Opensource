"""Authenticated travel membership and invitations."""
from contextlib import suppress, contextmanager
import re

import auth_service
from database import in_demo_mode


class TripNotFound(Exception):
    pass


class TripAccessDenied(Exception):
    pass


class TripConflict(Exception):
    pass


class TripStorageUnavailable(Exception):
    pass


class InvalidTrip(ValueError):
    pass


class TripParticipantNotFound(Exception):
    pass


class TripParticipantAlreadyExists(Exception):
    pass


def _open_connection(connect_fn):
    try:
        return connect_fn()
    except Exception as exc:
        raise TripStorageUnavailable(
            "MySQL 연결에 실패했습니다. backend/.env 설정을 확인해 주세요."
        ) from exc


def list_authenticated_trips(user_id: int, connect_fn) -> list[dict]:
    """List non-demo trips in which the signed-in user is a participant."""
    connection = _open_connection(connect_fn)
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT t.trip_id, t.trip_name, t.settlement_currency, t.trip_user_id AS owner_id "
            "FROM trip_participants AS p JOIN trips AS t ON t.trip_id = p.trip_id "
            "WHERE p.user_id = %s AND p.active = 1 AND t.demo_key IS NULL "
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


def create_authenticated_trip(
    user_id: int, trip_name: str, settlement_currency: str, connect_fn
) -> dict:
    """Create a non-demo trip and register the creator as its first participant."""
    if not isinstance(trip_name, str):
        raise InvalidTrip("여행 이름은 1자 이상 100자 이하로 입력해 주세요.")
    cleaned_name = trip_name.strip()
    if not 1 <= len(cleaned_name) <= 100:
        raise InvalidTrip("여행 이름은 1자 이상 100자 이하로 입력해 주세요.")

    if not isinstance(settlement_currency, str):
        raise InvalidTrip("정산 통화는 영문 3자리 코드여야 합니다.")
    cleaned_currency = settlement_currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", cleaned_currency):
        raise InvalidTrip("정산 통화는 영문 3자리 코드여야 합니다.")

    connection = _open_connection(connect_fn)
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "INSERT INTO trips (trip_name, trip_user_id, settlement_currency) "
            "VALUES (%s, %s, %s)",
            (cleaned_name, user_id, cleaned_currency),
        )
        trip_id = cursor.lastrowid
        cursor.execute(
            "INSERT INTO trip_participants (trip_id, user_id) VALUES (%s, %s)",
            (trip_id, user_id),
        )
        connection.commit()
        return {
            "trip_id": trip_id,
            "trip_name": cleaned_name,
            "owner_id": user_id,
            "settlement_currency": cleaned_currency,
        }
    except InvalidTrip:
        with suppress(Exception):
            connection.rollback()
        raise
    except Exception as exc:
        with suppress(Exception):
            connection.rollback()
        raise TripStorageUnavailable(
            "여행을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요."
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
            "SELECT 1 AS member FROM trip_participants WHERE trip_id = %s AND user_id = %s AND active = 1",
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


def list_trip_participants(trip_id: int, user_id: int, connect_fn, *, include_inactive=False, include_pending=False) -> dict:
    """Return trip metadata and non-demo participants if user_id is a member."""
    connection = _open_connection(connect_fn)
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT trip_id, trip_name, trip_user_id, settlement_currency, demo_key "
            "FROM trips WHERE trip_id = %s",
            (trip_id,),
        )
        trip_row = cursor.fetchone()
        if not trip_row or trip_row["demo_key"] is not None:
            raise TripNotFound("여행을 찾을 수 없습니다.")

        cursor.execute(
            "SELECT 1 AS member FROM trip_participants WHERE trip_id = %s AND user_id = %s AND active = 1",
            (trip_id, user_id),
        )
        if cursor.fetchone() is None:
            raise TripAccessDenied("해당 여행에 접근할 권한이 없습니다.")

        cursor.execute(
            "SELECT u.user_id, u.user_name, u.user_email, tp.active "
            "FROM trip_participants tp "
            "JOIN users u ON u.user_id = tp.user_id "
            "WHERE tp.trip_id = %s AND u.demo_key IS NULL " + ("" if include_inactive else "AND tp.active = 1 ") +
            "ORDER BY (u.user_id = %s) DESC, u.user_id ASC",
            (trip_id, trip_row["trip_user_id"]),
        )
        members = cursor.fetchall()
        pending_invitations = []
        # Pending invitees are visible to the owner only, and never counted as participants.
        if include_pending and trip_row["trip_user_id"] == user_id:
            cursor.execute(
                "SELECT u.user_id, u.user_name, u.user_email "
                "FROM trip_invitations i JOIN users u ON u.user_id = i.user_id "
                "WHERE i.trip_id = %s AND u.demo_key IS NULL ORDER BY u.user_id",
                (trip_id,),
            )
            pending_invitations = cursor.fetchall()
        return {
            "trip_id": trip_row["trip_id"],
            "pending_invitations": pending_invitations,
            "trip_name": trip_row["trip_name"],
            "owner_id": trip_row["trip_user_id"],
            "settlement_currency": trip_row["settlement_currency"],
            "participants": [
                {
                    "user_id": r["user_id"],
                    "user_name": r["user_name"],
                    "user_email": r["user_email"],
                    "active": bool(r["active"]),
                }
                for r in members
            ],
        }
    except (TripNotFound, TripAccessDenied, TripStorageUnavailable):
        raise
    except Exception as exc:
        raise TripStorageUnavailable(
            "참가자 정보를 조회하지 못했습니다. 잠시 후 다시 시도해 주세요."
        ) from exc
    finally:
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        with suppress(Exception):
            connection.close()



@contextmanager
def membership_transaction(connect_fn):
    connection = _open_connection(connect_fn)
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        yield cursor
        connection.commit()
    except (InvalidTrip, TripNotFound, TripAccessDenied, TripConflict,
            TripParticipantNotFound, TripParticipantAlreadyExists):
        connection.rollback()
        raise
    except Exception as exc:
        connection.rollback()
        raise TripStorageUnavailable("여행 정보를 처리하지 못했습니다.") from exc
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def _lock_trip(cursor, trip_id, owner_id=None):
    cursor.execute("SELECT trip_user_id, demo_key FROM trips WHERE trip_id = %s FOR UPDATE", (trip_id,))
    row = cursor.fetchone()
    if not row or row["demo_key"] is not None:
        raise TripNotFound("여행을 찾을 수 없습니다.")
    if owner_id is not None and row["trip_user_id"] != owner_id:
        raise TripAccessDenied("호스트만 이용할 수 있습니다.")
    return row


def add_trip_participant_by_email(trip_id, actor_user_id, email, connect_fn):
    """Create a pending invitation only; no membership until recipient accepts."""
    try:
        cleaned_email = auth_service.normalize_email(email)
    except auth_service.InvalidAccount as exc:
        raise InvalidTrip(str(exc)) from None
    with membership_transaction(connect_fn) as cursor:
        _lock_trip(cursor, trip_id, actor_user_id)
        cursor.execute("SELECT user_id, user_name, user_email FROM users WHERE user_email = %s AND demo_key IS NULL", (cleaned_email,))
        target = cursor.fetchone()
        if not target:
            raise TripParticipantNotFound("가입된 이메일을 찾을 수 없습니다.")
        uid = target["user_id"]
        if in_demo_mode():
            cursor.execute(
                "SELECT 1 AS member FROM demo_workspace_members a "
                "JOIN demo_workspace_members b ON b.workspace_id = a.workspace_id "
                "WHERE a.user_id = %s AND b.user_id = %s", (actor_user_id, uid),
            )
            if not cursor.fetchone():
                raise TripParticipantNotFound("현재 데모의 여행자 이메일을 입력해 주세요.")
        cursor.execute("SELECT 1 AS member FROM trip_participants WHERE trip_id = %s AND user_id = %s AND active = 1", (trip_id, uid))
        if cursor.fetchone():
            raise TripParticipantAlreadyExists("이미 참가 중입니다.")
        cursor.execute("SELECT 1 AS pending FROM trip_invitations WHERE trip_id = %s AND user_id = %s", (trip_id, uid))
        if cursor.fetchone():
            raise TripParticipantAlreadyExists("이미 초대가 발송되었습니다.")
        cursor.execute("INSERT INTO trip_invitations (trip_id, user_id) VALUES (%s, %s)", (trip_id, uid))
        return {"trip_id": trip_id, **target}


def list_invitations(user_id, connect_fn):
    with membership_transaction(connect_fn) as cursor:
        cursor.execute(
            "SELECT t.trip_id, t.trip_name, t.settlement_currency, u.user_name AS host_name "
            "FROM trip_invitations i JOIN trips t ON t.trip_id = i.trip_id "
            "JOIN users u ON u.user_id = t.trip_user_id "
            "WHERE i.user_id = %s AND t.demo_key IS NULL ORDER BY t.trip_id DESC", (user_id,))
        return cursor.fetchall()


def respond_to_invitation(trip_id, user_id, accept, connect_fn):
    with membership_transaction(connect_fn) as cursor:
        _lock_trip(cursor, trip_id)
        cursor.execute("SELECT 1 AS pending FROM trip_invitations WHERE trip_id = %s AND user_id = %s FOR UPDATE", (trip_id, user_id))
        if not cursor.fetchone():
            raise TripNotFound("받은 초대가 없습니다.")
        if accept:
            cursor.execute("SELECT active FROM trip_participants WHERE trip_id = %s AND user_id = %s", (trip_id, user_id))
            if cursor.fetchone():
                cursor.execute("UPDATE trip_participants SET active = 1 WHERE trip_id = %s AND user_id = %s", (trip_id, user_id))
            else:
                cursor.execute("INSERT INTO trip_participants (trip_id, user_id) VALUES (%s, %s)", (trip_id, user_id))
        cursor.execute("DELETE FROM trip_invitations WHERE trip_id = %s AND user_id = %s", (trip_id, user_id))


def remove_participant(trip_id, owner_id, target_id, connect_fn):
    """Retain historical financial/schedule references, revoke active membership."""
    with membership_transaction(connect_fn) as cursor:
        _lock_trip(cursor, trip_id, owner_id)
        if owner_id == target_id:
            raise InvalidTrip("호스트 본인은 추방할 수 없습니다.")
        cursor.execute("UPDATE trip_participants SET active = 0 WHERE trip_id = %s AND user_id = %s AND active = 1", (trip_id, target_id))
        if cursor.rowcount != 1:
            raise TripParticipantNotFound("참가자를 찾을 수 없습니다.")
        cursor.execute("DELETE FROM trip_invitations WHERE trip_id = %s AND user_id = %s", (trip_id, target_id))


def delete_trip(trip_id, owner_id, connect_fn):
    with membership_transaction(connect_fn) as cursor:
        _lock_trip(cursor, trip_id, owner_id)
        for table in ("trip_invitations", "expense_participants", "expenses", "schedules", "trip_participants", "trips"):
            cursor.execute(f"DELETE FROM {table} WHERE trip_id = %s", (trip_id,))
