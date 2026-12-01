# 인증 보안 검토

## 실제 구현 및 테스트한 방어

- 비밀번호 Argon2id (memory_cost=65536 KiB, time_cost=3, parallelism=4) 및 난수 salt. 기존 users.user_password에 해시 저장. 기존 데모/legacy placeholder는 인증 대상이 아니다. 사용자 확인은 이메일 unique 제약 및 parameter binding을 활용한다.
- 무작위 32-byte 세션 토큰, DB에는 SHA-256 digest, 8시간 절대 만료, 로그아웃/재로그인 시 기존 토큰 폐기. 로그인 응답 JSON에 토큰·비밀번호·해시 없음.
- `/me`는 세션 검증; 없는/만료/위조 세션 401. 실제 다른 계정의 세션과 분리. 가입과 인증 실패, 세션 무효화 등을 FastAPI 실제 라우트+SQLite adapter로 검증함.
- Origin 정확 일치 검사, 제한된 CORS, HttpOnly·SameSite=Lax·Secure 기본 쿠키. POST와 DB를 시딩할 수 있는 demo GET에 Origin 검사를 수행한다. 422 응답 입력 반사 제거. 비밀번호 원문 로그를 남기지 않는 코드 구조.
- 프로세스별 IP 기반 요청 제한(로그인 10회/60초, 가입 5회/60초, bounded map); 다른 worker/프록시/분산 공격 전체를 막는 운영용 제한이 아님.
- 실제 user_id와 데모를 demo_key로 분리; demo API는 기본 off, 명시적 환경 설정과 loopback 및 Origin이 모두 필요. 실제 여행 CRUD API 미구현; 프론트엔드 ProtectedRoute는 서버 권한 대체 아님. 데모 데이터에 실제 사용자 멤버가 섞이면 409로 중단한다.

## 남은 위험 및 공개 배포 금지

현재 코드는 과제/로컬 검토용이며 공개 서비스 수준 검증이 완료되지 않았다. MySQL 실제 DDL·SQL·트랜잭션·동시 등록 및 동시 데모 생성 검증, 브라우저에서 쿠키/CORS/CSRF 실제 흐름, HTTPS·프록시 설정, HTTP body 크기 제한, 분산 rate limiting, 계정 복구/이메일 소유 검증, 비밀번호 차단 목록 및 더 강한 최소 길이 정책, 보안 의존성 점검, 운영 관측 및 비밀 관리가 남아 있다. 가입의 중복 이메일 409는 계정 존재 정보 노출을 수반하므로 공개 배포 정책에서 재검토한다. 인증 시도의 시간차·리소스 고갈 방어가 완전하다고 주장하지 않는다. 인증 DB 장애로 로그인/로그아웃 요청 결과가 불확실할 수 있으며 서버 `/me` 재검증이 필요하다.

로컬 데모는 공유 자료이고 개인별 여행 기능이 아니다. 기존 데모 경로에 실제 여행 API를 추가하는 경우 서버의 인증 및 membership 권한 확인을 별도로 구현해야 한다. 공개 운영 시 `NTRIP_ENABLE_DEMO=0`, `NTRIP_COOKIE_SECURE=1` 및 정확한 HTTPS 허용 origin을 사용해야 한다. reverse proxy가 loopback 클라이언트로 보이게 할 수 있으므로 loopback 검사만 믿고 데모를 공개하지 않는다.
