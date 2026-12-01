# N-Trip auth-db 검증 결과

기준 GitHub 커밋: `54c6997e3ca86663db303dea191a08f38a4accb5`. 이전 변경 패키지 SHA-256 전부 일치. 원본 48개 파일 중 24개 파일을 정확하게 복원하고 Git Blob SHA 검증했다. 모든 기존 수정 대상 파일은 원본 바이트와 대조했다. `requirements.txt`는 원본 UTF-16LE BOM/CRLF를 복원했으며 SHA 일치 확인, 변경하지 않았다. 전체 48개 복제는 완료하지 못했다.

## 실제 테스트

| 구분 | 실행 | 결과 |
|---|---|---|
| GitHub 원본 프론트엔드 | `npm test` | 10 통과 |
| GitHub 원본 지출 테스트 | `python -m unittest test_expense_service -v` | 3 통과 |
| 이전 수정본 프론트엔드 | `npm test` | 21 통과 |
| 이전 수정본 백엔드 | `python -m unittest test_expense_service test_currency_api -v` | 12 통과 |
| 최종 프론트엔드 | `npm test` | 26 통과, 실패 0 |
| 최종 백엔드 | `PYTHONPATH=. python /tmp/ntrip2/verify/run_without_mysql.py` | 32 통과, 실패 0, MySQL 실연동 시험 1 skip |
| Python 구문 | `ast.parse` | 확보한 12개 Python 파일 통과 |
| JS/JSX 구문 | TypeScript parser | 확보한 20개 파일 통과, 상대 경로는 복원본 및 원본 트리로 확인 |
| npm registry | `npm ping --fetch-retries=0 --fetch-timeout=5000` | EAI_AGAIN(DNS) |
| npm ci | `npm ci --offline --ignore-scripts --no-audit --no-fund` | 원본 package-lock 미복원/의존성 미설치로 실패 |
| Vite 전체 빌드 | `npm run build` | Vite 미설치로 실패 |

최종 실행한 테스트 58개 통과(프론트엔드 26 + 백엔드 32), 실패 0. 별도로 실제 MySQL 통합 테스트 1개는 skip. 이전 UI 개선 전용 4개 테스트를 제거했고, 원본 검증 10개/환전 프론트엔드 7개/신규 인증 JSON 계약 9개가 통과했다. 백엔드는 기존 12개 및 신규 인증·데모·API 연결 20개가 통과했다.

인증 테스트의 실제 FastAPI `main.app`, Pydantic, Argon2id, TestClient, SQL 파라미터 바인딩 및 격리된 SQLite 저장 어댑터를 사용했다. MySQL connector가 없어서 테스트 런처에서만 드라이버 import stub을 사용했으며, 실제 접속 시에는 반드시 실패하도록 만들었다. 모든 DB 접근은 테스트 fixture에 주입한 연결만 사용했다. SQLite 어댑터가 MySQL 문법 일부를 변환하므로 MySQL DDL/locking/동시성/precision 검증이 아니다. 이전 환율 테스트의 네트워크는 mock이다. `test_auth_mysql.py`는 실제 환경용으로 작성했으나 이곳에서는 실행하지 못했다.

검증 사례: 가입 저장·해시, 중복 이메일·정규화, 잘못된 요청/비밀번호, 422 비밀값 반사 방지, 쿠키 속성·세션 digest, 만료·재로그인 교체·로그아웃·재사용 거부, 계정 간 분리, DB 장애, Origin/CSRF, rate limit, SQL 바인딩, demo_key 분리/충돌 차단 및 지출 저장, 기존 환율 API 연결. 프론트엔드는 인증 API 요청/응답 JSON과 transport 계약·오류 처리 단위 시험이며 실제 브라우저 조작 시험은 아니다.

## 환경 및 제한

GitHub clone, codeload ZIP 다운로드 DNS 차단. MySQL 서버/클라이언트 및 mysql-connector-python 미설치, 실제 DB 통합 검증 미실행. Node 22.16.0. Python 환경 FastAPI 0.128.2, Pydantic 2.13.5, argon2-cffi 25.1.0, httpx 0.28.1, requests 2.32.5(원본 requirements.txt 지정 버전과 다름). 의존성을 원격 레지스트리에서 새로 설치하지 못했다. 전체 React/Vite 빌드 및 브라우저 UI/실제 CORS·쿠키 검증 미완료. 실제 Frankfurter 요청도 미검증. 모든 로그는 별도의 verification ZIP에 제공한다.

원본 및 이전 수정본 각각에 Patch 적용·파일 바이트 비교, ZIP 파일 CRC 및 압축 해제 비교는 패키징 로그 `patch-and-zip-check.log` 참고. GitHub 원격과 팀 DB는 변경하지 않았다. 공개 서비스 배포가 아니라 팀 검토용 수정 패키지다.
