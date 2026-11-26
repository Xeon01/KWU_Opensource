# 지출 페이지 백엔드 연결

1. 백엔드 실행: `cd backend` 후 `uvicorn main:app --reload`
2. 프론트엔드 폴더에 `.env` 파일을 만들고 아래 값을 입력:
   `VITE_API_BASE_URL=http://127.0.0.1:8000`
3. 프론트엔드 실행: `cd frontend`, `npm install`, `npm run dev`
4. 브라우저에서 `http://localhost:5173/trips/demo-jeju/expenses` 접속

현재 백엔드의 ExpenseBook은 메모리 저장소입니다. 서버를 재시작하면 장부와 지출 데이터가 사라집니다.
현재 프론트엔드 로그인/데모에는 실제 사용자 ID가 없으므로 참가자 ID `user1`, `user2`를 이용한 통합 테스트 화면입니다.
각 여행 ID에 대해 장부가 자동 생성되며, 같은 서버 프로세스에서 이미 장부가 있으면 기존 장부를 사용합니다.
