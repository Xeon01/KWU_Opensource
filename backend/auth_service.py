"""MySQL-backed accounts and opaque sessions. No HTTP/UI or demo identity coupling."""
from contextlib import contextmanager, suppress
from hashlib import sha256
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from database import get_db_connection

SESSION_HOURS = 8
SESSION_SECONDS = SESSION_HOURS * 3600
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
# Equalize the expensive verification step for nonexistent accounts.
_DUMMY_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z", re.ASCII)
_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z", re.ASCII)


class InvalidAccount(ValueError):
    pass


class DuplicateEmail(Exception):
    pass


class AuthStorageUnavailable(Exception):
    pass


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise InvalidAccount("올바른 이메일 주소를 입력해 주세요.")
    local, domain = email.rsplit('@', 1)
    if len(local) > 64 or local.startswith('.') or local.endswith('.') or '..' in local:
        raise InvalidAccount("올바른 이메일 주소를 입력해 주세요.")
    if any(len(label) > 63 or label.startswith('-') or label.endswith('-') for label in domain.split('.')):
        raise InvalidAccount("올바른 이메일 주소를 입력해 주세요.")
    return email


def token_digest(token: str | None) -> str | None:
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        return None
    return sha256(token.encode('ascii')).hexdigest()


@contextmanager
def _db(*, write=False):
    """Reuse the project's connection factory; close/rollback even on cursor errors."""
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
        if isinstance(exc, (DuplicateEmail, InvalidAccount)):
            raise
        raise AuthStorageUnavailable() from exc
    finally:
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        if connection is not None:
            with suppress(Exception):
                connection.close()


def _public_user(row):
    return {key: row[key] for key in ('user_id', 'user_name', 'user_email')}


def create_account(name: str, email: str, password: str):
    name, email = name.strip(), normalize_email(email)
    if not name or len(name) > 50:
        raise InvalidAccount("이름은 1~50자로 입력해 주세요.")
    if not 8 <= len(password) <= 128:
        raise InvalidAccount("비밀번호는 8~128자로 입력해 주세요.")
    # Hash before opening a database transaction. Password is never logged or returned.
    password_hash = PASSWORD_HASHER.hash(password)
    with _db(write=True) as cursor:
        try:
            cursor.execute(
                "INSERT INTO users (user_name, user_email, user_password) VALUES (%s, %s, %s)",
                (name, email, password_hash),
            )
        except Exception as exc:
            if getattr(exc, 'errno', None) == 1062:
                raise DuplicateEmail() from exc
            raise
        user = {'user_id': cursor.lastrowid, 'user_name': name, 'user_email': email}
    return user


def _verify_password(stored_hash, password):
    # Legacy/demo placeholders are never accepted as hashes.
    valid_format = isinstance(stored_hash, str) and stored_hash.startswith('$argon2id$')
    try:
        verified = PASSWORD_HASHER.verify(stored_hash if valid_format else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return valid_format and verified


def login(email: str, password: str, previous_token: str | None = None):
    email = normalize_email(email)
    if not 1 <= len(password) <= 128:
        return None
    # Do not hold database locks during the password hashing work.
    with _db() as cursor:
        cursor.execute(
            "SELECT user_id, user_name, user_email, user_password FROM users "
            "WHERE user_email = %s AND demo_key IS NULL", (email,),
        )
        row = cursor.fetchone()
    verified = _verify_password(row['user_password'] if row else None, password)
    if not row or not verified:
        return None
    token = secrets.token_urlsafe(32)
    old_hash = token_digest(previous_token)
    with _db(write=True) as cursor:
        # Recheck the account/hash before creating a session (e.g. concurrent password change).
        cursor.execute(
            "SELECT user_id FROM users WHERE user_id = %s AND user_email = %s "
            "AND BINARY user_password = %s AND demo_key IS NULL FOR UPDATE",
            (row['user_id'], email, row['user_password']),
        )
        if cursor.fetchone() is None:
            return None
        if old_hash:
            cursor.execute("DELETE FROM auth_sessions WHERE session_hash = %s", (old_hash,))
        cursor.execute("DELETE FROM auth_sessions WHERE expires_at <= UTC_TIMESTAMP(6)")
        cursor.execute(
            "INSERT INTO auth_sessions (session_hash, user_id, created_at, expires_at) "
            "VALUES (%s, %s, UTC_TIMESTAMP(6), DATE_ADD(UTC_TIMESTAMP(6), INTERVAL 8 HOUR))",
            (token_digest(token), row['user_id']),
        )
    return _public_user(row), token


def get_session_user(token: str | None):
    digest = token_digest(token)
    if not digest:
        return None
    with _db() as cursor:
        cursor.execute(
            "SELECT u.user_id, u.user_name, u.user_email FROM auth_sessions s "
            "JOIN users u ON u.user_id = s.user_id "
            "WHERE s.session_hash = %s AND s.expires_at > UTC_TIMESTAMP(6) "
            "AND u.user_email IS NOT NULL AND u.demo_key IS NULL", (digest,),
        )
        row = cursor.fetchone()
        return _public_user(row) if row else None


def logout(token: str | None):
    digest = token_digest(token)
    if digest:
        with _db(write=True) as cursor:
            cursor.execute("DELETE FROM auth_sessions WHERE session_hash = %s", (digest,))
