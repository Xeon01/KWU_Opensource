"""Isolated, editable demonstration workspaces. Never write to the real database."""
import secrets
from decimal import Decimal
import auth_service as auth
from database import in_demo_mode

# Schedule: day, start, end, title, category, place, latitude, longitude, creator.
# Coordinates are illustrative map pins. All dates are local trip dates.
TRIPS = [
    ("오사카 2박 3일 여행", "JPY", (1, 2, 3), [
        (11, "10:00", "11:30", "오사카 도착", "transport", "간사이 국제공항", 34.4347, 135.244, 1),
        (11, "14:00", "15:00", "숙소 체크인", "lodging", "난바", 34.6655, 135.5010, 1),
        (11, "18:00", "20:00", "도톤보리 저녁 식사", "food", "도톤보리", 34.6687, 135.5013, 2),
        (12, "09:00", "12:00", "오사카성 구경", "sightseeing", "오사카성", 34.6873, 135.5262, 1),
        (12, "14:00", "15:30", "카페 탐방", "food", "신사이바시", 34.6749, 135.5009, 2),
        (13, "11:00", "13:00", "시장 쇼핑", "shopping", "구로몬 시장", 34.6654, 135.5062, 3),
        (13, "17:00", "18:30", "귀국 출발", "transport", "간사이 국제공항", 34.4347, 135.244, 1),
    ], [
        (11, "14:00", "숙박", "lodging", 1, 27000, "JPY", 27000, (1,2,3)),
        (11, "19:00", "저녁 식사", "food", 2, 12000, "JPY", 12000, (1,2,3)),
        (12, "09:00", "교통비", "transport", 3, 6000, "JPY", 6000, (1,2,3)),
        (12, "14:30", "카페", "food", 1, 4500, "JPY", 4500, (1,2)),
        (13, "11:00", "기념품 (개인)", "shopping", 3, 3000, "JPY", 3000, (3,)),
        (11, "07:00", "공항 교통비 (시연용 환율)", "transport", 1, 90000, "KRW", 9000, (1,2,3)),
        (13, "12:00", "점심 식사", "food", 2, 6000, "JPY", 6000, (2,3)),
    ]),
    ("제주 힐링 여행", "KRW", (1, 2), [
        (14, "10:00", "11:00", "제주 도착", "transport", "제주국제공항", 33.5104, 126.4913, 1),
        (14, "12:00", "13:30", "시장 점심", "food", "동문시장", 33.5126, 126.5281, 2),
        (14, "15:00", "17:00", "해변 산책", "sightseeing", "협재해수욕장", 33.3941, 126.2396, 1),
        (14, "18:00", "19:00", "숙소 체크인", "lodging", "애월", 33.4646, 126.3294, 1),
        (15, "10:00", "12:00", "성산일출봉 방문", "sightseeing", "성산일출봉", 33.4580, 126.9426, 2),
        (15, "14:00", "15:30", "오션뷰 카페", "food", "월정리", 33.5569, 126.7958, 2),
    ], [
        (14, "08:00", "항공권", "transport", 1, 180000, "KRW", 180000, (1,2)),
        (14, "10:30", "렌터카", "transport", 2, 84000, "KRW", 84000, (1,2)),
        (14, "18:00", "숙박", "lodging", 1, 130000, "KRW", 130000, (1,2)),
        (14, "12:00", "식사", "food", 2, 48000, "KRW", 48000, (1,2)),
        (15, "14:30", "카페", "food", 1, 16000, "KRW", 16000, (1,2)),
        (15, "15:00", "기념품 (개인)", "shopping", 2, 22000, "KRW", 22000, (2,)),
    ]),
    ("나 홀로 부산 여행", "KRW", (1,), [
        (16, "10:00", "11:00", "부산 도착", "transport", "부산역", 35.1151, 129.0413, 1),
        (16, "12:00", "13:30", "시장 점심", "food", "자갈치시장", 35.0967, 129.0305, 1),
        (16, "15:00", "17:00", "해변 산책", "sightseeing", "광안리 해수욕장", 35.1532, 129.1189, 1),
        (17, "10:00", "12:00", "해운대 구경", "sightseeing", "해운대 해수욕장", 35.1587, 129.1604, 1),
        (17, "14:00", "15:30", "카페 탐방", "food", "해리단길", 35.1661, 129.1587, 1),
        (17, "17:00", "18:00", "집으로 출발", "transport", "부산역", 35.1151, 129.0413, 1),
    ], [
        (16, "08:00", "KTX 왕복", "transport", 1, 119600, "KRW", 119600, (1,)),
        (16, "18:00", "숙박", "lodging", 1, 95000, "KRW", 95000, (1,)),
        (16, "12:30", "식사", "food", 1, 26000, "KRW", 26000, (1,)),
        (17, "14:30", "카페", "food", 1, 8500, "KRW", 8500, (1,)),
        (17, "10:00", "교통비", "transport", 1, 12000, "KRW", 12000, (1,)),
        (17, "15:00", "쇼핑", "shopping", 1, 32000, "KRW", 32000, (1,)),
    ]),
]


def _ensure_demo():
    if not in_demo_mode():
        raise auth.InvalidAccount("데모 모드에서만 이용할 수 있습니다.")


def _session(cursor, user_id, previous_token):
    token = secrets.token_urlsafe(32)
    old = auth.token_digest(previous_token)
    if old:
        cursor.execute("DELETE FROM auth_sessions WHERE session_hash = %s", (old,))
    cursor.execute("DELETE FROM auth_sessions WHERE expires_at <= UTC_TIMESTAMP(6)")
    cursor.execute(
        "INSERT INTO auth_sessions (session_hash, user_id, created_at, expires_at) "
        "VALUES (%s, %s, UTC_TIMESTAMP(6), DATE_ADD(UTC_TIMESTAMP(6), INTERVAL 8 HOUR))",
        (auth.token_digest(token), user_id),
    )
    return token


def start(previous_token=None):
    _ensure_demo()
    workspace = secrets.token_hex(16)
    members = {}
    with auth._db(write=True) as cursor:
        for n in range(1, 4):
            name = f"여행자{n}"
            email = f"traveler{n}.{workspace}@example.invalid"
            cursor.execute(
                "INSERT INTO users (user_name, user_email, user_password) VALUES (%s, %s, %s)",
                (name, email, "!demo-session-only"),
            )
            uid = cursor.lastrowid
            members[n] = dict(user_id=uid, user_name=name, user_email=email)
            cursor.execute("INSERT INTO demo_workspace_members (workspace_id, user_id) VALUES (%s, %s)", (workspace, uid))
        # Insert Osaka last so the richest example is the first dashboard card.
        for title, currency, participant_numbers, schedules, expenses in reversed(TRIPS):
            cursor.execute(
                "INSERT INTO trips (trip_name, trip_user_id, settlement_currency) VALUES (%s, %s, %s)",
                (title, members[1]["user_id"], currency),
            )
            trip_id = cursor.lastrowid
            for n in participant_numbers:
                cursor.execute("INSERT INTO trip_participants (trip_id, user_id) VALUES (%s, %s)", (trip_id, members[n]["user_id"]))
            # Traveler 1 has already invited traveler 3 to the two-person Jeju trip.
            # Pending invitation only; membership is granted by the existing acceptance API.
            if title == "제주 힐링 여행":
                cursor.execute("INSERT INTO trip_invitations (trip_id, user_id) VALUES (%s, %s)",
                               (trip_id, members[3]["user_id"]))
            for day, start_at, end_at, name, cat, place, lat, lon, creator in schedules:
                cursor.execute(
                    "INSERT INTO schedules (trip_id, created_by, title, category, location_name, latitude, longitude, "
                    "start_at, end_at, all_day, created_at, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 0, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
                    (trip_id, members[creator]["user_id"], name, cat, place, lat, lon,
                     f"2026-12-{day:02d} {start_at}:00", f"2026-12-{day:02d} {end_at}:00"),
                )
            for day, time, label, category, payer, original, code, total, shares in expenses:
                cursor.execute(
                    "INSERT INTO expenses (trip_id, expense_category, category, paid_by, original_amount, expense_currency, amount, paid_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (trip_id, label, category, members[payer]["user_id"], original, code, total, f"2026-12-{day:02d} {time}:00"),
                )
                expense_id = cursor.lastrowid
                # Allocate exact shares in 0.0001 units, preserving the original total.
                units = total * 10000
                share, remainder = divmod(units, len(shares))
                for i, n in enumerate(shares):
                    amount = Decimal(share + int(i < remainder)) / Decimal(10000)
                    cursor.execute(
                        "INSERT INTO expense_participants (expense_id, trip_id, user_id, share_amount) VALUES (%s, %s, %s, %s)",
                        (expense_id, trip_id, members[n]["user_id"], str(amount)),
                    )
        token = _session(cursor, members[1]["user_id"], previous_token)
    return {**members[1], "is_demo": True}, token


def switch(user_id, previous_token):
    _ensure_demo()
    with auth._db(write=True) as cursor:
        cursor.execute(
            "SELECT u.user_id, u.user_name, u.user_email FROM demo_workspace_members a "
            "JOIN demo_workspace_members b ON b.workspace_id = a.workspace_id "
            "JOIN users u ON u.user_id = b.user_id WHERE a.user_id = %s ORDER BY u.user_id",
            (user_id,),
        )
        members = cursor.fetchall()
        if not members:
            raise auth.InvalidAccount("데모 여행자를 찾을 수 없습니다.")
        index = next(i for i, member in enumerate(members) if member["user_id"] == user_id)
        target = members[(index + 1) % len(members)]
        token = _session(cursor, target["user_id"], previous_token)
    return {**target, "is_demo": True}, token
