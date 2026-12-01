# N-Trip auth-db 수정본

기준: `feature/DB` / `54c6997e3ca86663db303dea191a08f38a4accb5`.
이전 ChatGPT 패키지의 해시를 확인하고 GitHub 원본 대비 역방향 Patch를 검증했다. 인증 UI 개선 전의 원본 파일들을 복원한 뒤 기능 연결만 수정했다.

## 유지

- 기존 환전 지원 목록 API, 드롭다운, 목록 장애 시 KRW fallback, 재조회, 외화 검증.
- 기존 currency.py, expense.py, expense_service.py 및 정산 알고리즘, DB connection factory, 기존 프론트엔드 공통 UI 및 styles.css, 기존 package.json/lockfile/requirements.txt.

## 신규

- MySQL users.user_email(unique), users.demo_key(unique), trips.demo_key(unique), auth_sessions.
- 신규 설치용 init.sql 및 기존 설치용 001_auth.sql.
- FastAPI JSON signup/login/me/logout, Argon2id, 서버 세션·쿠키, Origin 검사, 로컬 rate limit.
- 기존 로그인/회원가입 화면의 기능 연결, AuthContext, ProtectedRoute, 기존 AppLayout의 인증 상태/로그아웃.
- 데모 시딩의 이름 기반 연결을 고유 demo_key로 변경. 기존 legacy 행은 삭제하지 않고 자동 채택하지 않음.
- 별도 requirements-auth.txt(Argon2) 및 requirements-auth-test.txt(httpx, 테스트용). 기존 requirements.txt의 인코딩과 내용은 보존.
- 인증 계약, DB 마이그레이션, 보안 문서, 단위/HTTP/DB 대체 테스트, 선택적 MySQL 실연동 테스트.

## 이전 버전에서 복원/제거

- 로그인·회원가입 전용 디자인 개선을 원본 UI로 복원, 실제 API 호출 및 성공/실패 상태만 추가.
- `frontend/src/features/auth/auth-refinement.css`, `frontend/tests/authFields.test.js` 삭제(이전 패키지 추가 파일만 해당).
- `frontend/src/utils/validation.js`는 GitHub 원본과 바이트 일치하도록 복원. 기존 validation.test.js 보존.

## 제한

실제 팀 DB나 GitHub 원격은 수정하지 않았다. 실제 MySQL, 전체 Vite 빌드, 브라우저 통합 검증은 미완료. 실제 사용자별 여행 CRUD는 다른 팀원 담당 영역으로 유지하고 로컬 데모와 분리했다. API/DB/세션 계약은 팀 검토 대상이다. 자세한 결과는 TEST_REPORT.md와 SECURITY_REVIEW.md.
