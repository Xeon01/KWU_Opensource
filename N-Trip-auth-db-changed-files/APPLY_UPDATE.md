# N-Trip auth-db 적용 및 macOS 실행

## 어느 Patch를 적용할 것인가?

- GitHub 원본 `feature/DB`에 적용: `N-Trip-auth-db-update.patch` (기존 환전 + 이번 인증).
- 앞선 `N-Trip-update.patch` 또는 이전 변경 ZIP을 정확히 적용한 상태: `N-Trip-auth-db-incremental.patch` (인증 추가 및 이전 UI 개선 제거). 둘 중 하나만 적용한다.
- ZIP은 기존 원본 기준 변경 파일 또는 이전 패키지 기준 후속 파일만 담는다. 후속 ZIP은 파일 삭제를 수행하지 않으므로 아래 삭제 목록을 확인한다. Patch 방식 권장.

원본 커밋: `54c6997e3ca86663db303dea191a08f38a4accb5`. 팀에서 적용 브랜치를 합의하고 최신 변경 충돌을 확인한다. 원격 저장소를 자동 변경하지 않는다.

```bash
git clone https://github.com/Xeon01/KWU_Opensource.git
cd KWU_Opensource
git fetch origin
git switch -c feature/auth-db-currency origin/feature/DB
git status --short
git rev-parse HEAD
git apply --check ~/Downloads/N-Trip-auth-db-update.patch
git apply ~/Downloads/N-Trip-auth-db-update.patch
git status --short
git diff
```

최신 원본이 달라 충돌이 생기면 강제로 덮어쓰지 않는다. 검토 및 테스트 후 팀원 승인하에 수동 commit/push/PR.

이전 패키지에 적용할 경우 깨끗한 해당 작업 브랜치에서 `git apply --check ~/Downloads/N-Trip-auth-db-incremental.patch` 후 같은 파일을 `git apply`한다. ZIP으로 적용할 경우 이전 패키지 전용 `frontend/src/features/auth/auth-refinement.css`, `frontend/tests/authFields.test.js`를 제거하고, 복원된 `validation.js`를 반영한다. GitHub 원본 기준 패키지에는 두 파일이 처음부터 존재하지 않는다. `validation.js`는 GitHub 원본과 같으므로 원본 기준 ZIP에는 들어가지 않는다.

## DB 준비

`DATABASE_MIGRATION.md`를 먼저 읽고 로컬 전용 MySQL 8.x에 신규 설치 또는 기존 DB 마이그레이션을 실행한다. 실제 팀 DB에는 승인 없이 적용하지 않는다.

## 백엔드

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-auth.txt -r requirements-auth-test.txt
cp -n .env.example .env
```

`.env`를 직접 편집하여 테스트 DB 설정과 아래 새 설정을 추가한다. 이미 `.env`가 있다면 `cp -n`은 덮어쓰지 않으므로 직접 수정해야 한다. 비밀 값은 공유/commit 금지.

```dotenv
DB_HOST=localhost
DB_PORT=3306
DB_USER=YOUR_LOCAL_DB_USER
DB_PASSWORD=YOUR_LOCAL_DB_PASSWORD
DB_NAME=n_trip
NTRIP_FRONTEND_ORIGINS=http://localhost:5173
NTRIP_COOKIE_SECURE=0
NTRIP_ENABLE_DEMO=1
```

`NTRIP_COOKIE_SECURE=0` 및 `NTRIP_ENABLE_DEMO=1`은 로컬 시연에서만 사용한다. 운영 배포는 보안 검토 완료 후에만 진행한다.

```bash
python -m unittest test_expense_service test_currency_api test_auth test_auth_mysql -v
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

마지막 MySQL 통합 테스트는 기본 skip. 실제 MySQL 시험을 위한 별도 테스트 계정 및 실행 명령은 DATABASE_MIGRATION.md 참고.

## 프론트엔드

새 터미널, 프로젝트 루트에서:

```bash
cd frontend
cp -n .env.example .env
```

기존 `.env`도 `VITE_API_BASE_URL=http://localhost:8000`으로 바꾼다(이전 패키지의 127.0.0.1 주소와 혼용하지 않음).

```bash
npm ci
npm test
npm run build
npm run dev
```

Node.js 20.19 이상. 실제 브라우저 접속은 `http://localhost:5173/login`으로 한다. 회원가입에서 테스트 계정 생성 → 로그인 → 대시보드 → 새로고침 및 프로필 확인 → 로그아웃 → 로그인 화면 확인. 데모 입장과 지출 드롭다운도 확인한다. 회원 계정과 공유 데모 여행은 별개이며 개인별 여행 관리 기능이 완성되었다고 가정하지 않는다.

## 전체 ZIP 재구성

원본 48개 전체를 ChatGPT 작업 환경으로 다운로드하지 못했다. `N-Trip-auth-db-rebuild-complete.sh`와 `N-Trip-auth-db-update.patch`를 같은 디렉터리에 두고 인터넷이 연결된 Mac에서 `bash N-Trip-auth-db-rebuild-complete.sh` 실행. 정확한 원본 커밋에 Patch를 적용한 로컬 ZIP을 생성하는 스크립트이며 원격 Push/Merge를 하지 않는다. 해당 스크립트의 실제 원격 재구성은 현재 환경에서 미검증이다.
