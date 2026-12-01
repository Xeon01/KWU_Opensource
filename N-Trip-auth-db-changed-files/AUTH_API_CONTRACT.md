# N-Trip 인증 API 계약 (팀 검토용)

기준: feature/DB / `54c6997e3ca86663db303dea191a08f38a4accb5`.
기존 저장소에 인증 계약이 없어서 이메일 로그인 및 불투명 서버 세션을 제안·구현했습니다. 팀 합의가 완료된 계약이라고 주장하지 않습니다.

## 엔드포인트

| Method | Path | 성공 | 요청 JSON | 응답 |
|---|---|---|---|---|
| POST | `/api/auth/signup` | 201 | `name`, `email`, `password` (문자열) | `{"user": {...}}` |
| POST | `/api/auth/login` | 200 | `email`, `password` (문자열) | `{"user": {...}}` + 세션 쿠키 |
| GET | `/api/auth/me` | 200 | 없음 | `{"user": {...}}` |
| POST | `/api/auth/logout` | 204 | 없음 | 응답 본문 없음 + 쿠키 삭제 |

예시 요청 (가상 테스트 값):

```json
{"name":"여행자","email":"traveler@example.com","password":"test-passphrase-123"}
```

성공 JSON (회원가입, 로그인, 현재 사용자):

```json
{"user":{"user_id":123,"user_name":"여행자","user_email":"traveler@example.com"}}
```

`user_id`는 양의 정수(기존 INT PK), `user_name`은 표시 이름, `user_email`은 정규화한 ASCII 이메일이다. 가입은 자동 로그인하지 않는다. 로그인 직후 React가 `/me`를 다시 호출해 실제 쿠키 동작을 확인한 뒤 이동한다. 이름은 1~50자, 이메일은 최대 254자(공백 제거, 소문자 정책), 비밀번호는 기존 과제 UI와 호환되는 8~128자이다. 이메일 소유 검증은 구현하지 않았다. 실제 공개 서비스에는 별도의 정책(더 강한 최소 길이, 차단 목록, 소유 확인 등)이 필요하다.

DB 컬럼 `user_password`에는 Argon2id 해시만 저장한다. 원문 및 해시는 응답하지 않는다. Pydantic `SecretStr` 및 인증 라우트 검증 오류 처리로 422 응답에 입력 원문이 반사되지 않는다.

## 오류

`{"detail":"안내 문구"}`. 400(형식 또는 값), 401(로그인 실패/인증 필요), 403(허용하지 않는 Origin), 409(이메일 중복), 422(요청 스키마 오류), 429(시도 제한), 503(DB 문제). 401 로그인 실패는 존재하지 않는 이메일/틀린 비밀번호 모두 동일 메시지. DB 원문 오류/스택 및 해시 미반환. 인증 응답 `Cache-Control: no-store`.

## 세션 및 브라우저 연결

- `ntrip_session` = 32바이트 난수의 URL-safe 문자열. DB `auth_sessions.session_hash`에는 SHA-256 digest만 저장.
- 절대 만료 8시간(UTC), 로그인 성공 시 기존 쿠키에 대응하는 세션 삭제 후 신규 세션 발행, 로그아웃 시 서버 세션 삭제. 만료 세션은 사용 불가, 로그인 때 정리. 다른 브라우저의 세션은 별개.
- 쿠키: `HttpOnly; SameSite=Lax; Path=/api; Max-Age=28800`, 기본 Secure. 로컬 HTTP 테스트에서만 `NTRIP_COOKIE_SECURE=0`.
- `NTRIP_FRONTEND_ORIGINS`에 정확한 허용 출처를 쉼표로 지정. POST는 Origin 헤더가 정확히 허용 목록에 있어야 한다. GET `/me`는 개인 정보이며 CORS 허용 출처로 제한되고 세션을 반드시 확인한다. React의 authService는 공통 request()를 사용하며 `credentials: 'include'`를 설정한다. 프론트엔드와 API를 같은 호스트명(localhost/localhost)으로 실행. 서로 다른 포트는 다른 origin이지만 동일 site이다.
- 브라우저 localStorage/sessionStorage에 비밀번호·세션 토큰을 저장하지 않는다. DemoContext의 기존 이름 저장은 시연 전용이다. AuthContext는 서버 `/me` 응답으로 상태를 복원하고 60초/포커스 시 재검증한다.

## 향후 다른 팀원의 권한 확인

`from auth_routes import require_authenticated_user` 후 `Depends(require_authenticated_user)`를 실제 계정용 FastAPI 라우트에 사용하면 검증된 사용자 딕셔너리를 받을 수 있다. 단순히 로그인 여부만으로 여행 접근을 허용하지 말고 서버에서 해당 `user_id`가 `trip_participants`/소유자에 해당하는지 검증해야 한다. 상태 변경 라우트에는 `Depends(require_origin)`도 적용한다. 기존 여행 API는 실제 계정용 CRUD가 아니라 `demo-jeju` 공유 시연 데이터만 지원하므로 이번에 실제 사용자 여행 CRUD를 추가하지 않았다. 데모는 `NTRIP_ENABLE_DEMO=1` 및 직접 loopback 클라이언트, 허용 Origin을 모두 만족할 때만 사용 가능. 실제 사용자 데이터로 데모를 만들지 않는다.
