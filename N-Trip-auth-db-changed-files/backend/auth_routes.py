"""JSON auth endpoints with server-side sessions, Origin checks and local rate limiting."""
from collections import deque
import os
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr

import auth_service as auth

COOKIE_NAME = 'ntrip_session'
COOKIE_PATH = '/api'


def frontend_origins():
    return [origin.strip() for origin in os.getenv(
        'NTRIP_FRONTEND_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173'
    ).split(',') if origin.strip() and origin.strip() != '*']


def require_origin(request: Request):
    # Cookie-bearing state-changing requests must originate from the configured UI.
    if request.headers.get('origin') not in frontend_origins():
        raise HTTPException(403, '허용되지 않은 요청 출처입니다.')


def require_demo_access(request: Request):
    # Demo routes are explicitly enabled only for direct local development.
    if os.getenv('NTRIP_ENABLE_DEMO', '0') != '1':
        raise HTTPException(404, '데모 여행 API가 비활성화되어 있습니다.')
    if not request.client or request.client.host not in {'127.0.0.1', '::1'}:
        raise HTTPException(403, '데모 여행은 로컬 개발 환경에서만 이용할 수 있습니다.')
    # The legacy GET path can seed rows, so it also requires the approved Origin.
    require_origin(request)


class AuthRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def wrapped(request):
            try:
                response = await handler(request)
            except RequestValidationError:
                # Default validation errors may echo raw password fields.
                raise HTTPException(422, '인증 요청 형식이 올바르지 않습니다.',
                                    headers={'Cache-Control': 'no-store'}) from None
            except HTTPException as exc:
                raise HTTPException(exc.status_code, exc.detail,
                                    headers={**(exc.headers or {}), 'Cache-Control': 'no-store'}) from None
            response.headers['Cache-Control'] = 'no-store'
            return response
        return wrapped


router = APIRouter(prefix='/api/auth', tags=['auth'], route_class=AuthRoute)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)


class SignupRequest(LoginRequest):
    name: str = Field(min_length=1, max_length=50)
    password: SecretStr = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    user_id: int
    user_name: str
    user_email: str


class AccountResponse(BaseModel):
    user: UserResponse


# Bounded, process-local limiter. Do not trust unvalidated X-Forwarded-For headers.
# A shared/proxy-level limiter and request-body size limits are required for public deployments.
_attempts: dict[tuple[str, str], deque] = {}
_lock = Lock()


def rate_limit(request: Request, kind: str, limit: int):
    now = monotonic()
    key = (request.client.host if request.client else 'unknown', kind)
    with _lock:
        for existing in list(_attempts):
            if not _attempts[existing] or _attempts[existing][-1] <= now - 60:
                del _attempts[existing]
        if key not in _attempts and len(_attempts) >= 4096:
            raise HTTPException(429, '잠시 후 다시 시도해 주세요.', headers={'Retry-After': '60'})
        attempts = _attempts.setdefault(key, deque())
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= limit:
            raise HTTPException(429, '잠시 후 다시 시도해 주세요.', headers={'Retry-After': '60'})
        attempts.append(now)


def _cookie_secure():
    return os.getenv('NTRIP_COOKIE_SECURE', '1') != '0'


def _storage_error():
    return HTTPException(503, '인증 데이터베이스에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.')


@router.post('/signup', response_model=AccountResponse, status_code=201, dependencies=[Depends(require_origin)])
def signup(payload: SignupRequest, request: Request):
    rate_limit(request, 'signup', 5)
    try:
        return {'user': auth.create_account(payload.name, payload.email, payload.password.get_secret_value())}
    except auth.InvalidAccount as exc:
        raise HTTPException(400, str(exc)) from None
    except auth.DuplicateEmail:
        raise HTTPException(409, '이미 등록된 이메일입니다.') from None
    except auth.AuthStorageUnavailable:
        raise _storage_error() from None


@router.post('/login', response_model=AccountResponse, dependencies=[Depends(require_origin)])
def login(payload: LoginRequest, request: Request, response: Response):
    rate_limit(request, 'login', 10)
    try:
        result = auth.login(payload.email, payload.password.get_secret_value(), request.cookies.get(COOKIE_NAME))
    except auth.InvalidAccount:
        result = None
    except auth.AuthStorageUnavailable:
        raise _storage_error() from None
    if result is None:
        raise HTTPException(401, '이메일 또는 비밀번호가 올바르지 않습니다.')
    user, token = result
    response.set_cookie(COOKIE_NAME, token, max_age=auth.SESSION_SECONDS,
                        httponly=True, secure=_cookie_secure(), samesite='lax', path=COOKIE_PATH)
    return {'user': user}


def require_authenticated_user(request: Request):
    try:
        user = auth.get_session_user(request.cookies.get(COOKIE_NAME))
    except auth.AuthStorageUnavailable:
        raise _storage_error() from None
    if user is None:
        raise HTTPException(401, '로그인이 필요합니다.')
    return user


@router.get('/me', response_model=AccountResponse)
def current_user(user: dict = Depends(require_authenticated_user)):
    return {'user': user}


@router.post('/logout', status_code=204, response_class=Response, dependencies=[Depends(require_origin)])
def logout(request: Request):
    try:
        auth.logout(request.cookies.get(COOKIE_NAME))
    except auth.AuthStorageUnavailable:
        raise _storage_error() from None
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH, httponly=True,
                           secure=_cookie_secure(), samesite='lax')
    return response
