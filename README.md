# N-Trip 실행 방법

## 실행 환경

- Python 3.12
- Node.js 20.19 이상
- MySQL 8 및 MySQL Workbench

## 1. 데이터베이스

MySQL Workbench에서 MySQL 서버에 연결하고 `backend/init.sql`을 열어 전체 실행한다.

일반 모드(`n_trip`)와 데모 모드(`n_trip_demo`) 데이터베이스가 생성된다.

## 2. 백엔드 (Windows CMD)

```cmd
cd backend
copy .env.example .env
notepad .env
```

`.env`의 `DB_USER`와 `DB_PASSWORD`를 본인의 MySQL 계정 정보로 수정한다. `DB_NAME=n_trip`은 유지한다.

```cmd
py -m pip install -r requirements.txt -r requirements-auth.txt
py -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## 3. 프론트엔드 (새 CMD)

프로젝트 루트에서 새 CMD를 열고 실행한다.

```cmd
cd frontend
copy .env.example .env
npm install
npm run dev
```

## 4. 접속

두 CMD 창을 열린 상태로 유지하고 브라우저에서 접속한다.

- 주소: http://localhost:5173
- 일반 모드: 회원가입 후 로그인
- 데모 모드: '데모 화면 둘러보기' 선택 (여행자 전환 가능)

데모 데이터는 일반 사용자 데이터와 분리되며, 데모에 새로 진입하면 초기 상태가 구성된다.
