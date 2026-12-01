# DB 설치와 인증 마이그레이션 (MySQL 8.x)

## 원본 구조 보존

기존 `users.user_id` INT PK, `user_password`, `user_name`을 보존한다. `trips`, `trip_participants`, `expenses`, `expense_participants`의 원래 PK/FK와 데이터/금액 컬럼은 변경하지 않았다.

| 테이블 | 추가 내용 |
|---|---|
| users | `user_email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_general_ci NULL` + unique, `demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL` + unique |
| trips | `demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL` + unique |
| auth_sessions | `session_hash CHAR(64)` PK, `user_id` FK(users, ON DELETE CASCADE), `created_at`, `expires_at` DATETIME(6), 사용자/만료 인덱스 |

실제 가입 계정의 email은 API에서 필수이며 demo_key는 NULL이다. 기존 레코드들은 모두 그대로 두며 새 컬럼은 NULL이다. 데모 생성은 전용 demo_key로만 기존 행을 찾거나 새로운 행을 생성한다. 이전 코드가 이름만으로 만든 레코드는 실제 계정과 구분할 확실한 키가 없으므로 임의로 데모로 확정하지 않는다. 따라서 이전 demo-jeju 지출은 DB에서 삭제되지 않지만 새 데모 화면에서는 자동으로 나타나지 않을 수 있다. 기존 데모를 연결해야 한다면 DB 담당자가 해당 계정 ID·여행 ID·참가자 및 지출 FK를 직접 확인한 뒤, 별도의 승인된 트랜잭션에서 올바른 users.demo_key(`demo-jeju:user1`, `demo-jeju:user2`) 및 trips.demo_key(`demo-jeju`)를 설정해야 한다. 실제 계정 이메일 또는 외부 참가자가 섞인 경우 연결 금지. 이 작업은 자동 실행하지 않는다.

## 신규 설치 (아직 DB가 없을 때)

로컬 테스트 MySQL의 새 `n_trip` DB에만 적용한다. `init.sql`은 DB 이름을 n_trip으로 지정하므로 다른 DB에 그대로 실행하지 않는다.

```bash
mysql -h localhost -u YOUR_LOCAL_DB_USER -p < backend/init.sql
```

기존 DB는 이 명령만 실행해서는 컬럼이 추가되지 않는다.

## 기존 설치 (DB 담당자 승인 후, 로컬 복사본에서 먼저 검증)

1. 앱 서버를 중지하고 다른 쓰기 작업을 중단한다. 팀원들과 API/DB 계약을 합의한다.
2. 대상 DB를 명시해 기존 데이터를 백업한다. `mysqldump -h localhost -u YOUR_LOCAL_DB_USER -p --single-transaction --routines --triggers n_trip > ntrip-before-auth.sql`. 백업은 비밀 데이터로 관리하고 GitHub에 올리지 않는다.
3. `SHOW CREATE TABLE users; SHOW CREATE TABLE trips;` 및 다른 테이블의 FK를 확인한다. 기본 원본 스키마 또는 이 마이그레이션의 부분 적용 상태만 지원한다. 이미 인증 컬럼/인덱스/세션 테이블이 다른 정의로 존재하면 중단하고 DBA가 조정한다. 이메일과 demo_key에 값이 있다면 중복/충돌을 사전 확인한다(원본은 해당 컬럼 없음).
4. `mysql -h localhost -u YOUR_LOCAL_DB_USER -p n_trip < backend/migrations/001_auth.sql`로 실행한다. `--force`를 쓰지 않는다. SQL은 현재 DB의 information_schema를 조회해 컬럼/인덱스가 없을 때만 추가하며, 알려진 원본/자체 부분 적용 상태에서 반복 실행 가능하도록 설계되었다. 다만 기존 객체의 이름만 같고 정의가 다른 상태는 자동 수정하지 않으므로 전후 `SHOW CREATE TABLE`을 위 표와 대조해야 한다.
5. 원본 데이터 건수, 기존 PK/FK, 새 unique 인덱스, 세션 FK를 검증한다. 테스트 회원가입, 중복 가입, 로그인, `/me`, 로그아웃, 데모 지출을 확인한다.

MySQL DDL은 자동 커밋될 수 있으므로 단순 ROLLBACK으로 모두 복구된다고 가정하지 않는다. 오류가 나면 중단, 백업과 실제 스키마를 비교한 뒤 이 마이그레이션의 정확한 부분 적용 상태인 경우만 재실행한다. 복구 시에는 승인된 별도 DB에 백업을 복원하고 검증한 후 전환한다. 새 계정이 이미 추가되었다면 구 백업 복원 시 해당 데이터가 손실될 수 있으므로 별도 백업·검토가 필요하다. 원래 데이터 삭제나 운영 DB 마이그레이션을 이번 작업에서 실행한 적은 없다.

## 실제 MySQL 통합 테스트 (선택, 로컬 전용)

MySQL 8.x의 별도 폐기 가능한 로컬 인스턴스를 준비한다. 기본 서버 DB 설정과 별개로 테스트 계정을 사용한다. 테스트는 자체 난수 이름 `n_trip_auth_test_<random>` DB 두 개만 생성하고, 끝날 때 자신이 생성한 DB만 삭제한다. CREATE/DROP DATABASE 권한이 있는 테스트 전용 계정이 필요하다. 테스트가 중단된 경우 생성된 테스트 DB만 직접 확인·정리한다. 기존 n_trip DB는 대상이 아니다.

```bash
cd backend
python -m pip install -r requirements.txt -r requirements-auth.txt -r requirements-auth-test.txt
export NTRIP_TEST_DB_USER=YOUR_DISPOSABLE_TEST_USER
export NTRIP_TEST_DB_HOST=127.0.0.1
export NTRIP_TEST_DB_PORT=3306
read -s 'NTRIP_TEST_DB_PASSWORD?Local test DB password: '
export NTRIP_TEST_DB_PASSWORD
NTRIP_RUN_MYSQL_TESTS=1 python -m unittest test_auth_mysql -v
unset NTRIP_TEST_DB_PASSWORD
```

위 `read -s 'VAR?Prompt'`는 macOS 기본 zsh용이다. 테스트는 원본 스키마 fixture를 사용한 신규/기존 DB 경로, 마이그레이션 재실행, 기존 PK/FK 레코드 보존, 가입/로그인/중복/세션/데모 지출을 시험하도록 작성했다. **현재 ChatGPT 환경에는 MySQL 서버 및 mysql-connector가 없어 이 시험은 실행하지 못했다.** 실제 MySQL SQL, 인덱스/DDL/동시성/locking 보장은 이 시험과 팀 DB 검토에서 확인할 사항이다.
