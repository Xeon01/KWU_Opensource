# 지출 페이지 백엔드 연결 (공유 로컬 데모)

1. 기존 DB라면 [로컬 실행 안내](../README-LOCAL-SETUP.md)를 먼저 읽고 테스트 DB에 인증 마이그레이션을 적용한다. 신규 DB는 새 `backend/init.sql`을 사용한다.
2. `backend/.env`를 구성한다. 로컬 시연에서만 `NTRIP_ENABLE_DEMO=1`, `NTRIP_COOKIE_SECURE=0`, `NTRIP_FRONTEND_ORIGINS=http://localhost:5173`을 설정한다.
3. 백엔드: `cd backend`, 가상환경에서 `python -m pip install -r requirements.txt -r requirements-auth.txt`, `uvicorn main:app --host 127.0.0.1 --port 8000 --reload`.
4. 프론트엔드: `cd frontend`, `.env`에 `VITE_API_BASE_URL=http://localhost:8000`, `npm ci`, `npm run dev`. 기존 `.env`를 직접 갱신한다. 브라우저 역시 `http://localhost:5173`을 사용한다.
5. 로그인 화면에서 데모 화면 둘러보기를 선택한 후 `/trips/demo-jeju/expenses`로 이동한다. 현재 여행 정보는 공유 데모이며 개인 계정의 여행이 아니다.

`GET /api/currencies`는 기존 Frankfurter 지원 통화 조회 함수를 재사용한다. 목록 실패 시 KRW 지출은 계속 가능하고, 지원 여부가 확인되지 않은 외화는 제출할 수 없다. 실제 결제일 환산은 기존 백엔드 모듈을 사용한다.

데모 참가자와 여행은 새 demo_key로 구별해 이름이 같은 실제/legacy 계정을 사용하지 않는다. 이전 데모 레코드는 삭제하지 않지만 새 데모에 자동 편입하지 않는다. 자세한 내용은 [로컬 실행 안내](../README-LOCAL-SETUP.md). 데모 API는 허용된 Origin과 loopback 클라이언트 및 명시적 로컬 데모 설정을 요구한다.
