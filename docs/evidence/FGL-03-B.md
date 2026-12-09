# FGL-03-B — SQLite 데이터베이스 구현 증적

- 작업일: 2026-12-10 (KST)
- 담당: B (상준) · 구현: Claude Code · 검증 예정: Codex
- 작업 브랜치: `feat/FGL-03-database` (기준: `origin/main` `1337bec`)
- 기준 문서 (Notion): 04. SQLite DB 및 ERD 설계 v1.1, 03. API 상세 설계 v1.2, 07. 개발 규칙 및 구현 계획 v1.2
  - 스키마는 04번 §4(컬럼), §5(FK 정책), §6(인덱스), §9(연결 PRAGMA·기동 순서)를 그대로 따랐다. 문서에 없는 컬럼·테이블은 추가하지 않았다.

## 1. 변경 파일

신규:

| 파일 | 내용 |
|---|---|
| `services/web/app/models/auth.py` | users, sessions, email_otps |
| `services/web/app/models/catalog.py` | genres, providers, user_genres, user_providers |
| `services/web/app/models/movies.py` | movies, people, movie_genres, movie_credits |
| `services/web/app/models/records.py` | user_movie_records, favorite_artists |
| `services/web/app/models/notifications.py` | notifications, batch_state |
| `services/web/app/core/migrations.py` | Alembic 설정 로더, head 일치 여부 확인 (readiness·prestart 공용) |
| `services/web/app/prestart.py` | 컨테이너 기동 게이트: 저장 경로 → `alembic upgrade head` → Seed 확인 |
| `services/web/migrations/versions/0001_initial_schema_and_catalog_seed.py` | 초기 Revision (15개 테이블 + 인덱스 + Seed) |
| `services/web/tests/test_constraints.py`, `test_migrations.py`, `test_db_engine.py`, `test_prestart.py` | 필수 테스트 |
| `docs/evidence/FGL-03-B.md` | 본 문서 |

수정:

| 파일 | 변경 |
|---|---|
| `services/web/app/core/db.py` | `create_db_engine()` (PRAGMA, BEGIN 직접 발행), 제약 이름 규칙, `get_session()` 요청 단위 세션 |
| `services/web/app/models/__init__.py` | 15개 모델 등록 |
| `services/web/app/api/health.py` | readiness가 DB 연결과 migration head를 함께 검사 |
| `services/web/migrations/env.py` | 공통 엔진 사용, `render_as_batch`, `transactional_ddl`, 테스트용 URL 우선, 로거 유지 |
| `services/web/Dockerfile` | `CMD`를 `python -m app.prestart && exec uvicorn ...`로 변경 (non-root 사용자 `app` 유지) |
| `services/web/tests/conftest.py`, `test_health.py` | 임시 파일 DB 분리, readiness 테스트 확장 |
| `ruff.toml` (공통) | `migrations/versions`를 lint 제외 목록에서 제거 — 직접 작성한 Revision도 Ruff로 검사하기 위함 |
| `README.md` (공통) | 로컬 실행 시 `alembic upgrade head` 필요하다는 한 줄 추가 |

`compose.yaml`, `.env.example`, API 계약, Frontend, AI, Game은 변경하지 않았다. 새 의존성도 없다.

## 2. 구현된 모델 (15개)

| 영역 | 테이블 | 모델 |
|---|---|---|
| 인증 | users / sessions / email_otps | `User` / `Session` / `EmailOtp` |
| 카탈로그 | genres / providers | `Genre` / `Provider` |
| 사용자 설정 | user_genres / user_providers | `UserGenre` / `UserProvider` |
| 영화·인물 | movies / people / movie_genres / movie_credits | `Movie` / `Person` / `MovieGenre` / `MovieCredit` |
| 관람 기록 | user_movie_records | `UserMovieRecord` |
| 아티스트 | favorite_artists | `FavoriteArtist` |
| 알림 | notifications / batch_state | `Notification` / `BatchState` |

별도 tickets, ratings, AI 채팅, 퀴즈 테이블은 없다. BOOLEAN은 설계대로 `INTEGER` + `CHECK (x IN (0, 1))`이다.

주요 제약 (모두 DB 레벨):

- `users.email` UNIQUE, `sessions.token_hash` UNIQUE, `email_otps.proof_hash` UNIQUE(NULL 허용)
- `user_movie_records`: PK(user_id, movie_id) — 관람/관심은 한 행이라 공존 불가, UNIQUE(ticket_id), UNIQUE(user_id, ticket_number), `ticket_number > 0`, 상태별 필드 형태 CHECK(04번 §4.4 DDL과 동일), `rating_half IS NULL OR (typeof = 'integer' AND 1~10)`
- `notifications`: UNIQUE(user_id, movie_id), 사유 플래그 0/1, `artist_reason + watchlist_reason >= 1`
- FK: users → 자식 CASCADE, genres → user_genres/movie_genres RESTRICT, genres → movies.primary_genre_id SET NULL, providers → user_providers RESTRICT, movies → records/notifications RESTRICT, movies → movie_genres/credits CASCADE, people → favorite_artists/credits RESTRICT
- 인덱스 13개 (04번 §6과 동일, PK/UQ 자동 인덱스와 중복 없음). DESC 인덱스 6개 포함.
- 모든 제약에 이름 규칙(`pk_`, `uq_`, `ck_`, `fk_`) 적용 — 이후 SQLite batch migration에서 제약을 지정할 수 있도록.

## 3. Alembic Revision

- Revision: `0001` — `initial schema and catalog seed` (down_revision 없음, 단일 head)
- `alembic revision --autogenerate`로 생성 후 수정:
  - autogenerate가 DESC 인덱스 6개를 건너뛰어(SQLite 리플렉션 한계) `op.create_index(..., sa.text("... DESC"))`로 직접 추가
  - Seed 추가, downgrade는 자식 → 부모 순 `drop_table`
- `render_as_batch=True` (SQLite ALTER 제약 대응), `transactional_ddl=True` — 실패한 migration은 `alembic_version`을 포함해 전부 롤백된다 (테스트로 확인).
- 운영 코드에 `create_all()` 없음. 스키마는 Alembic으로만 생성된다.

## 4. Seed

| 대상 | 수량 | 값 |
|---|---:|---|
| genres | 19 | 작업 지시서 표의 TMDB ID / 한국어 / 영어 |
| providers | 8 | netflix, disney_plus, wavve, watcha, tving, coupang_play, apple_tv, prime_video |

- providers: `tmdb_provider_ids_json='[]'`, `logo_path=NULL`, `available_for_filter=0` (TMDB 실제 응답 검증 전)
- `INSERT ... ON CONFLICT DO NOTHING` — 재실행해도 중복·덮어쓰기 없음. 외부 API 인증 불필요.
- Seed 데이터는 migration 파일에 고정 (앱 코드 변경이 과거 Revision에 영향 주지 않도록).

## 5. DB 엔진 설정

`create_db_engine()`을 앱, Alembic, 테스트가 함께 사용한다.

- 모든 연결: `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`
- 파일 DB만 `PRAGMA journal_mode=WAL` (메모리 DB는 `memory`)
- sqlite3 드라이버의 legacy 트랜잭션 모드(DDL·SELECT에 BEGIN을 생략)를 끄고 SQLAlchemy가 `BEGIN`을 직접 발행한다 (SQLAlchemy SQLite 문서 권장 방식). 이 덕분에 PRAGMA는 트랜잭션 밖에서 적용되고 DDL도 트랜잭션에 포함된다.
- `get_session()`: 오류 시 rollback, 항상 close.

## 6. 실행한 명령과 결과

`services/web`에서, 임시 DB(`DATABASE_URL=sqlite:///<scratch>/verify.db`, 저장소 밖)를 대상으로 실행:

| 명령 | 결과 |
|---|---|
| `ruff check .` | All checks passed! |
| `ruff format --check .` | 27 files already formatted |
| `pytest -q` | **69 passed** (2026-12-10 Codex 검수 보완 후 재실행; 최초 커밋 `b838086` 시점 63건) |
| `alembic upgrade head` | `Running upgrade -> 0001, initial schema and catalog seed` |
| `alembic upgrade head` (재실행) | 적용할 Revision 없음 (no-op) |
| `alembic current` | `0001 (head)` |
| `alembic heads` | `0001 (head)` |

### pytest 69건 (전부 통과)

| 파일 | 건수 | 검증 내용 |
|---|---:|---|
| `test_migrations.py` | 14 | 신규 DB에 테이블 15개, 인덱스 13개 이름, DESC 인덱스 6개의 테이블·컬럼 순서·DESC 여부(`PRAGMA index_xinfo`), 장르 19, OTT 8(빈 배열·NULL·0), upgrade 재실행 no-op, downgrade base → 재upgrade, 실패한 migration 전체 롤백, 모델과 migration 일치(compare_metadata) |
| `test_constraints.py` | 44 | 아래 표 |
| `test_db_engine.py` | 4 | 파일 DB PRAGMA (1, 5000, wal), 메모리 DB (1, 5000, memory), 앱 엔진 PRAGMA, 세션 오류 시 rollback·close |
| `test_health.py` | 4 | live 200, ready 200(DB·migration ok), migration 미완료 시 503, DB 장애 시 503 |
| `test_prestart.py` | 3 | 신규 DB migrate+seed 후 0 반환, 저장 경로 없으면 1, Seed 누락 시 1 |

모든 테스트 DB는 pytest 임시 디렉터리의 파일이고 운영 DB(`/data/foglio.db`)와 분리되어 있다. downgrade는 테스트 전용 DB에서만 실행했다.

### DB 제약 테스트 (`test_constraints.py`)

| 항목 | 테스트 | 결과 |
|---|---|---|
| 중복 이메일 차단 | `test_duplicate_email_rejected` | 통과 |
| users CHECK (avatar 0/9, onboarding 2) 및 기본값 1/0/1 | `test_user_checks` ×3, `test_user_defaults` | 통과 |
| 세션 token_hash 유일 | `test_session_token_hash_unique` | 통과 |
| OTP proof_hash 유일(NULL 다수 허용), attempts 0~5 | `test_otp_proof_hash_unique_but_nullable`, `test_otp_attempts_range` | 통과 |
| FK 위반 차단 (세션·장르·OTT·영화) | `test_fk_violations_rejected` | 통과 |
| users 삭제 시 CASCADE | `test_delete_user_cascades` | 통과 |
| movies RESTRICT / CASCADE | `test_delete_movie_restricted_by_records`, `test_delete_movie_cascades_genres_and_credits` | 통과 |
| genres RESTRICT, primary_genre_id SET NULL | `test_genre_restrict_and_primary_genre_set_null` | 통과 |
| people RESTRICT | `test_delete_person_restricted` | 통과 |
| 복합 PK (user_genres, user_providers, favorite_artists, movie_genres) | `test_composite_primary_keys` | 통과 |
| movie_credits 역할별 PK, role CHECK | `test_movie_credit_same_person_multiple_roles` | 통과 |
| 관람·관심 공존 불가(사용자별 영화 기록 1행) | `test_one_record_per_user_movie` | 통과 |
| 상태별 필드 형태 위반 10가지 | `test_record_status_shape` ×10 | 통과 |
| 사용자별 티켓 번호 중복 차단, 번호 > 0 | `test_ticket_number_unique_per_user` | 통과 |
| 티켓 ID 유일 | `test_ticket_id_unique` | 통과 |
| 별점 1·10 허용 / 0·11·-1·4.5·'abc' 거부 | `test_rating_half_bounds_accepted` ×2, `test_rating_half_rejected` ×5 | 통과 |
| 알림 사용자·영화 중복 차단, 사유 플래그 | `test_notification_unique_per_user_movie`, `test_notification_reason_flags` ×3 | 통과 |
| movies CHECK (runtime, rating_10, vote_count) | `test_movie_checks` ×3 | 통과 |

## 7. Docker 검증 (프로젝트 루트)

기존 `foglio_web-data` 볼륨에는 FGL-01에서 생긴 0바이트 `foglio.db`만 있었다(데이터 없음, `docker compose exec web ls -la /data`로 확인). 볼륨은 삭제하지 않고 그대로 migration했다. `docker compose down -v`는 사용하지 않았다.

| 명령 | 결과 |
|---|---|
| `docker compose config --quiet` | 오류 없음 |
| `docker compose build web` | `Image foglio-web Built` |
| `docker compose up -d web` | Recreated → Started, `Up (healthy)` |
| `docker compose ps` | web `Up (healthy)`, `127.0.0.1:8000->8000/tcp` (ai/game/frontend도 healthy 유지) |
| `docker compose logs --tail=100 web` | 아래 순서 확인 |

기동 로그 (최초 기동, 빈 DB):

```text
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, initial schema and catalog seed
INFO  [prestart] catalog seed ok: genres=19 providers=8
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     127.0.0.1:... - "GET /api/health/ready HTTP/1.1" 200 OK
```

순서: 저장 경로 확인 → `alembic upgrade head` → Seed 확인 → Uvicorn → readiness 200.

| Health Check | HTTP | 응답 |
|---|---|---|
| `GET http://localhost:8000/api/health/live` | 200 | `{"status":"ok"}` |
| `GET http://localhost:8000/api/health/ready` | 200 | `{"status":"ok","database":"ok","migration":"ok"}` |

### Migration 실패 시 기동 차단

```powershell
docker compose run --rm --no-deps -e DATABASE_URL=sqlite:////nonexistent/foglio.db web
```

→ `RuntimeError: SQLite directory does not exist: /nonexistent`, 종료 코드 1, Uvicorn 미기동. (임시 컨테이너, `web-data` 볼륨의 DB 미사용)

### 컨테이너 재생성 후 데이터 유지

1. 실행 중인 web 컨테이너에서 확인용 행 추가: `users`(`persist-check`) 1행, `user_providers`(`persist-check`, `netflix`) 1행
2. `docker compose up -d --force-recreate web` → 새 컨테이너 `Up (healthy)`. 로그에는 migration 재실행 없음(이미 head), `catalog seed ok: genres=19 providers=8`
3. 새 컨테이너에서 조회:

```text
user [('persist-check', 'persist@example.test', 1)]
provider [('persist-check', 'netflix')]
genres 19 providers 8
alembic [('0001',)]
journal ('wal',)
```

- `/data`: `foglio.db`, `foglio.db-wal`, `foglio.db-shm` 모두 소유자 `app`, 프로세스 `uid=10001(app)` (non-root)
- 재생성 후 live/ready 모두 200
- 확인 후 `persist-check` 사용자를 삭제했다. `user_providers` 행은 CASCADE로 함께 삭제됨(0건)을 확인했다.

AI·Game의 Dockerfile, Health Check, Compose 설정은 변경하지 않았다 (DB 볼륨·`DATABASE_URL` 없음 유지).

## 8. 발견된 문제와 해결

1. **DESC 인덱스 6개가 autogenerate에서 누락** — SQLite가 DESC 인덱스 컬럼을 리플렉션하지 못해 Alembic이 건너뜀. Revision에 직접 추가하고, `test_desc_index_definition`에서 `PRAGMA index_xinfo`로 실제 컬럼 구성·순서·DESC 여부를 확인한다(아래 §8-1 참고). 같은 이유로 `compare_metadata`가 이 6개를 삭제·재생성 쌍으로 잘못 보고하므로 일치 테스트에서 이 6개만 제외했다(원본 diff를 출력해 이 6개 외 차이가 없음을 확인).
2. **migration이 non-transactional DDL로 동작** — sqlite3 드라이버의 legacy 모드는 DDL에 BEGIN을 생략해, 중간 실패 시 일부 테이블만 남을 수 있었다. 엔진이 BEGIN을 직접 발행하도록 바꾸고 `transactional_ddl=True` 설정. `users` 테이블을 미리 만들어 충돌시키는 테스트로 전체 롤백(`alembic_version`도 없음)을 확인.
3. **prestart 로그가 사라짐** — Alembic `env.py`의 `fileConfig()`가 기존 로거를 비활성화하고 root 레벨을 WARN으로 바꿔, 성공 로그와 **실패 로그까지** 출력되지 않았다. `disable_existing_loggers=False` 및 prestart 로거 레벨 명시로 해결, 성공·실패 로그 모두 확인.
4. **테스트 헬퍼가 `vars()`로 ORM 내부 상태까지 복사** — 키워드 인자 기반 헬퍼로 수정.
5. Git Bash의 `/tmp` 경로를 Windows Python이 열지 못해 autogenerate가 실패 — 임시 DB를 Windows 경로로 지정해 해결 (코드 변경 없음).

## 8-1. Codex 검수 보완 (2026-12-10)

**지적 사항**: `test_indexes_created()`가 인덱스 이름의 존재 여부만 확인했다.

**원인과 정정**: 최초 작업 때 DESC 검증 코드를 넣으려 했지만, `ruff format`이 대상 줄을 바꾼 뒤라 문자열 치환이 적용되지 않았다. 그런데도 이 문서의 최초 버전에는 "DESC 컬럼 DDL 확인"이라고 적었다. **커밋 `b838086` 시점에는 DESC 인덱스 정의를 검증하는 테스트가 없었다**는 점을 바로잡는다.

**수정 내용** (`services/web/tests/test_migrations.py`):

- `DESC_INDEXES`를 `인덱스 이름 → (테이블, [(컬럼, desc)] 키 순서)` 형태로 바꿨다.
- `test_desc_index_definition`을 추가했다. 6개 인덱스 각각에 대해 `sqlite_master.tbl_name`으로 대상 테이블을 확인하고, `PRAGMA index_xinfo`의 key 컬럼(`key=1`)을 `seqno` 순으로 읽어 컬럼 이름·순서·DESC 플래그가 기대값과 정확히 일치하는지 검증한다.
- 기존 `test_indexes_created`(13개 이름 확인)와 `compare_metadata` 제외 목록은 유지했다. ORM 모델과 Migration 스키마는 변경하지 않았다.

**테스트가 실제로 잡아내는지 확인**: 임시 테스트 파일로 `idx_records_watched`를 (1) `watched_date`의 DESC 제거, (2) 컬럼 순서 변경, (3) `movie_id` 누락 버전으로 다시 만들었고, 세 경우 모두 `test_desc_index_definition`이 AssertionError로 실패했다. 임시 파일은 확인 후 삭제했고 커밋에 포함하지 않았다.

**재검증** (`services/web`):

| 명령 | 결과 |
|---|---|
| `ruff check .` | All checks passed! |
| `ruff format --check .` | 27 files already formatted |
| `pytest -q` | 69 passed |

Docker·Alembic CLI 검증은 이번 수정(테스트 파일만 변경)과 무관해 다시 실행하지 않았다. §6~7의 결과는 `b838086` 기준이다.

## 9. 미완료 및 후속 확인 항목

### 후속 구현 주의사항 (Codex 검수 반영)

- **관람 등록 API의 `BEGIN IMMEDIATE` (FGL-07-B)**: `create_db_engine()`은 트랜잭션이 시작될 때마다 `begin` 이벤트에서 `BEGIN`을 직접 실행한다. 관람 등록에서 쓰기 잠금을 먼저 잡으려고 세션 안에서 `BEGIN IMMEDIATE`를 따로 실행하면, 이미 열린 트랜잭션 안에서 BEGIN이 한 번 더 실행되어 `cannot start a transaction within a transaction` 오류가 난다. 해당 연결·트랜잭션에서는 엔진이 `BEGIN` 대신 `BEGIN IMMEDIATE`를 실행하도록(예: 실행 옵션으로 `begin` 이벤트의 동작을 바꾸는 방식) 구현해 BEGIN이 중복 실행되지 않게 해야 한다.
- **API 입력 자료형 검증**: SQLite는 컬럼 타입 친화성(affinity)에 따라 값을 바꿔 저장한다. 예를 들어 INTEGER 컬럼에 문자열 `'9'`이나 실수 `9.0`을 넣으면 정수 9로 바뀌어 `rating_half`의 `typeof = 'integer'` CHECK를 통과한다(4.5나 `'abc'`처럼 정수로 바뀌지 않는 값만 DB에서 거부된다). 별점(0.5 단위 숫자), 영화·장르·인물 ID(양의 정수), avatar_id 등은 Pydantic 모델에서 엄격한 자료형(예: `StrictInt`, 문자열 거부)으로 따로 검증해야 한다.
- **후속 batch migration과 FK CASCADE**: 모든 연결이 `foreign_keys=ON`인 상태에서 batch mode가 부모 테이블(users, movies 등)을 재생성(새 테이블 생성 → 복사 → 기존 테이블 DROP)하면, DROP 시점에 `ON DELETE CASCADE` 자식 행(sessions, user_movie_records, movie_genres 등)이 삭제되거나 RESTRICT로 Migration이 실패할 수 있다. 부모 테이블을 바꾸는 Revision은 작성 전 DB를 백업하고, SQLite 공식 테이블 재생성 절차(`PRAGMA foreign_keys=OFF` → 재생성 → `PRAGMA foreign_key_check` → `foreign_keys=ON`)를 따르며, 테스트 DB에서 자식 행 보존을 검증한 뒤 적용한다. `PRAGMA foreign_keys`는 트랜잭션 안에서 바꿀 수 없으므로 Migration 트랜잭션 밖에서 처리하는 방법도 함께 설계해야 한다.

위 앞의 두 항목은 임시 DB(저장소 밖)에서 직접 확인했다: `rating_half`에 `'9'`와 `9.0`을 넣으면 둘 다 `(9, 'integer')`로 저장되어 CHECK를 통과했고, 엔진 트랜잭션 안에서 `BEGIN IMMEDIATE`를 실행하면 `OperationalError: cannot start a transaction within a transaction`이 발생했다. 세 항목 모두 이번 작업에서는 구현하지 않았다.

### 기타


- **GitHub Actions 미실행**: 원격 push 후 PR을 열어야 `pr-check.yml`이 실행된다. 로컬에서는 같은 명령(ruff, pytest, docker build web)을 통과했다.
- **autogenerate 주의**: 향후 `alembic revision --autogenerate`는 DESC 인덱스 6개의 삭제·재생성을 잘못 제안한다. `migrations/env.py`에 주석으로 남겼으며, 생성된 Revision에서 해당 줄을 지워야 한다.
- 닉네임 길이, 이메일 정규화, UUID·날짜 형식 등은 설계상 애플리케이션 검증 항목이라 DB 제약에 넣지 않았다 (FGL-04-B 이후).
- 세션·OTP 만료 행 정리, DB 백업 절차는 이번 범위 밖.
- TMDB Provider ID·로고는 실제 API 검증 전이라 빈 값으로 두었다.

## 10. Git

- 커밋 메시지: `feat(db): implement SQLite schema and initial migrations (FGL-03)`
- 원격 작업 브랜치: `origin/feat/FGL-03-database` (main 직접 push·병합·강제 push 없음)
- 커밋 SHA는 본 문서가 포함된 커밋이므로 최종 보고에 기재한다.
