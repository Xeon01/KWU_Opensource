# N-Trip 로컬 실행

Node.js 20.19 이상, Python 3.12 및 로컬 MySQL 8을 준비합니다. `DBRef` 통합 코드를 기준으로 아래 명령을 실행합니다.

## MySQL

신규 로컬 DB에는 `backend/init.sql`을 실행합니다. 기본 DB 이름은 `n_trip`입니다.

```bash
mysql -u root -p < backend/init.sql
```

이미 사용 중인 개발 DB는 실행 전 백업하고, 현재 스키마와 선택한 DB를 확인합니다. 기존 인증 이전 스키마에는 `001_auth.sql`을 먼저 적용하고 `002_schedules.sql`을 적용합니다. 001이 적용된 DB에는 002부터 적용할 수 있습니다. MySQL DDL 적용 전 사본에서 시험합니다.

```bash
mysql -u root -p n_trip < backend/migrations/001_auth.sql
mysql -u root -p n_trip < backend/migrations/002_schedules.sql
```

## 백엔드

```bash
cd backend
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-auth.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

실행 전 `.env`에 로컬 MySQL 접속값을 적습니다. Windows PowerShell에서는 복사에 `Copy-Item .env.example .env`, 가상환경 활성화에 `.\.venv\Scripts\Activate.ps1`을 사용합니다. `http://localhost:8000/api/health`에서 연결을 확인할 수 있습니다.

## 프론트엔드

다른 터미널을 열어 저장소 루트에서 실행합니다.

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

`http://localhost:5173`에 접속해 가입과 로그인을 확인합니다. 브라우저 주소와 API 주소의 호스트는 같은 값으로 맞춥니다. `.env.example`은 HTTPS를 쓰지 않는 로컬 환경에 맞춰져 있습니다.

- 회원 계정의 대시보드에는 참가자로 등록된 여행이 표시됩니다. 새 계정에 등록된 여행이 없으면 빈 목록이 정상입니다. 여행 생성과 참가자 초대 화면은 연결 대기입니다.
- 로컬 데모를 이용하려면 백엔드의 `NTRIP_ENABLE_DEMO=1` 설정을 사용합니다. 데모 여행은 일정·지출 API 첫 사용 시 초기화됩니다.
- 테스트는 프론트엔드 `npm test`, 빌드는 `npm run build`를 실행합니다. 백엔드는 `python -m pip install -r requirements-auth-test.txt` 설치 후 아래 테스트를 실행합니다.

```bash
python -m unittest test_expense_service test_currency_api test_auth test_expense_api test_schedule_api -v
```

실제 MySQL 통합 테스트 `test_auth_mysql`은 별도의 폐기 가능한 로컬 MySQL에서만 실행하며, `NTRIP_RUN_MYSQL_TESTS=1`과 `NTRIP_TEST_DB_*`를 지정해야 합니다.
