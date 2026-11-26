# N-Trip 로컬 실행 안내 (Windows)

팀원 각자의 PC에서 프론트엔드, 백엔드, MySQL을 독립 실행하는 방법입니다.
각 PC의 데이터베이스는 서로 공유되지 않습니다.

## 준비물
- Git
- Node.js (프로젝트의 Vite 버전과 호환되는 버전)
- Python
- MySQL Server 및 MySQL Workbench

## 1. 저장소 받기
```bash
git clone <GitHub 저장소 주소>
cd ntrip
```

## 2. MySQL 데이터베이스 및 테이블 생성
1. MySQL Workbench에서 본인 로컬 MySQL 서버에 연결합니다.
2. `backend/init.sql` 파일을 엽니다. (File > Open SQL Script)
3. 번개 모양 실행 버튼을 눌러 전체 스크립트를 실행합니다.
4. Schemas 새로고침 후 `n_trip` 아래에 5개 테이블이 생성됐는지 확인합니다.

이 스크립트는 테이블 구조만 생성하며 사용자/여행/지출 데이터는 넣지 않습니다.

## 3. 백엔드 환경 설정 및 실행
`backend/.env.example`을 복사해 같은 폴더에 `.env`라는 이름으로 저장합니다.
`.env`의 `DB_PASSWORD`를 본인 로컬 MySQL 비밀번호로 수정합니다.

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload
```

백엔드 확인:
- http://127.0.0.1:8000/
- http://127.0.0.1:8000/docs
- http://127.0.0.1:8000/api/health

## 4. 프론트엔드 환경 설정 및 실행
새 터미널을 열고 프로젝트 루트에서 실행합니다.

`frontend/.env.example`을 복사해 `frontend/.env`로 저장합니다.

```powershell
cd frontend
npm install
npm run dev
```

브라우저에서 Vite가 출력한 주소(보통 http://localhost:5173)에 접속합니다.

## 주의
- `.env`, `venv/`, `node_modules/`, `__pycache__/`는 GitHub에 올리지 않습니다.
- 각 팀원은 자기 PC의 MySQL 비밀번호를 사용합니다. 비밀번호를 서로 공유하거나 GitHub에 커밋하지 마세요.
- 현재 백엔드의 `demo-jeju` 경로는 `user1`, `user2` 데모 참여자를 자동 생성합니다. DB 초기화 직후 API를 호출하면 데모 여행 데이터가 생성됩니다.
- 이 구성은 로컬 개발/시연용입니다. 공개 서비스 배포 전에는 사용자 인증 및 권한 검증을 별도로 구현해야 합니다.
