# FGL-11-B — 알림 API 및 개봉 알림 배치 구현 증적

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현: Claude Code · 검토: Codex (예정)

## 1. 작업 브랜치 및 시작 main SHA

- 브랜치: `feat/FGL-11-notifications`
- 시작 기준: `origin/main` `5743ed64d7f9c73455e9342a9c738fc365ed394d` (PR #23 병합)
- `git worktree add -b feat/FGL-11-notifications C:\dev\foglio\foglio-fgl11 origin/main`으로 만들었다.
  - 시작 전 같은 이름의 브랜치와 worktree는 없었다.
  - `worktree add`가 upstream을 `origin/main`으로 잡았다. main으로 잘못 push되지 않게 `git branch --unset-upstream`으로 해제했다.
- 작업 중 `origin/main`이 `c58e999`(PR #25, #26)로 바뀌었다.
  - 바뀐 파일은 `frontend/`와 `docs/`뿐이고 `services/web`은 0건이다.
  - `git merge-tree --write-tree HEAD origin/main`이 충돌 없이 끝났다. 그래서 rebase나 merge는 하지 않았다.
- FGL-06-B-R3~R5(`94a3697`, PR #24)는 시작 기준 `5743ed6`에 포함되어 있다 (`git merge-base --is-ancestor`로 확인).

## 2. 확인한 설계 문서

| 문서 | 확인 범위 |
|---|---|
| Notion 03 API 상세 설계 v1.3 | 전체. 특히 §1 공통 계약·페이지·오류, §4.1 R3~R5 품질 정책(알림 판정 제외 명시), §10 알림, §11 캐시("알림 배치는 해당 캐시 우회")·외부 HTTP·SQLite 정책 |
| Notion 04 SQLite DB 및 ERD v1.1 | 전체. §4.5 notifications·batch_state, §5 FK, §6 인덱스, §7 배치 lease 트랜잭션, §9 PRAGMA |
| Notion 10 개발 업데이트 UPD-017 | FGL-11-A 알림 목록과 읽음 처리 (#27) 전문 |
| `docs/contracts/FGL-11-notifications.md` | `origin/feat/FGL-11-notifications-ui` 브랜치의 A 계약 문서 전문 (main 미병합) |
| Notion 05 인프라 / 07 개발 규칙 | 검색 결과 발췌만 확인 (05: "배치 알림은 Web 단일 프로세스 스케줄러와 DB lease, KST 09:00 제안", 07: "FGL-11-B P0 알림·배치·읽음 API, 중복 방지 및 lease, 재실행에도 중복 없음"). 페이지 전문은 열지 않았다 |
| Notion 01 요구사항 / Figma WF-16 | 열지 않았다. Figma 문구는 A 브랜치 mock(`frontend/lib/api/mock/notifications.ts`)으로만 확인 |

- 저장소: `AGENTS.md`, `CLAUDE.md`, 기존 Web 코드(TMDB 클라이언트, `movies.kr_release`, `people.filmography`, `snapshots`, `records`, `artists`, `core/db.begin_immediate`, `core/clock`), 테스트 fixture(`conftest.py`의 `FakeClock`, `FakeTmdbHttp`).
- FGL-05~08 증적 문서는 FGL-08-B 머리말만 읽었다. 재사용 정책은 위 코드에서 직접 확인했다.

## 3. 병렬 Worktree 구성

| 항목 | FGL-09-B (기존) | FGL-11-B (이번) |
|---|---|---|
| 경로 | `C:\dev\foglio\foglio` | `C:\dev\foglio\foglio-fgl11` |
| 브랜치 | `feat/FGL-09-kino-ai` | `feat/FGL-11-notifications` |
| Python venv | 기존 | `services/web/.venv` 신규 (gitignore 대상) |
| `.env` | 기존 | 기존 `.env`를 복사해 따로 관리 (gitignore 대상, 내용 출력 안 함) |

- 기존 작업 폴더의 파일, 브랜치, stash는 건드리지 않았다. 읽기 전용 명령(`git status`, `git diff`, `git merge-tree`)만 실행했다.

## 4. Docker 및 DB 분리 방식

- Compose 프로젝트: 모든 명령에 `-p foglio-fgl11`.
- 포트: 기존 스택이 3000, 8000, 8001, 8002를 쓰고 있었다. Web만 `127.0.0.1:8100`으로 띄웠다.
  - 커밋하지 않는 override 파일(스크래치 폴더)에 `ports: !override ["127.0.0.1:8100:8000"]`를 두었다.
  - Frontend, AI, Game은 실행하지 않았다. 알림은 Web만으로 검증할 수 있다.
- 볼륨:
  - `foglio-fgl11_web-data`: 최초 기동용.
  - `foglio-fgl11_web-data-e2e`: 실제 TMDB 시나리오용. override로 새 볼륨을 붙이고 스케줄러를 껐다.
  - 기존 `foglio_web-data`는 사용하지 않았다.
- 테스트 DB:
  - 앱 DB는 기존 conftest의 임시 파일 DB를 쓴다.
  - 배치 테스트는 테스트마다 새로 migrate한 파일 SQLite를 쓴다 (`migrated_engine` fixture). 배치 모듈의 `SessionLocal`만 교체했다.

## 5. 구현 API

| Method | Path | 성공 | 오류 |
|---|---|---|---|
| GET | `/api/me/notifications?page=1&page_size=20` | 200 `NotificationPage` | 401, 409 ONBOARDING_REQUIRED, 422 |
| PATCH | `/api/me/notifications/{notification_id}` body `{"read": true}` | 200 `Notification` | 401, 403 CSRF, 404, 422 |
| POST | `/api/me/notifications/read-all` (본문 없음) | 200 `{"unread_count":0,"updated_count":n}` | 401, 403 CSRF |

- `NotificationPage`는 공통 Page(`items, page, page_size, total, total_pages, has_next, truncated`)에 `unread_count`를 더한다.
- `Notification`의 필드는 `id`(UUID), `movie_id`, `title`, `poster_url`(null 가능), `reasons`(`artist`, `watchlist` 순), `message`, `created_at`, `read_at`(null 가능), `is_read`다. 시각은 UTC `YYYY-MM-DDTHH:MM:SSZ` 형식이다.
- 정렬: `created_at DESC, id DESC`. 시각이 같은 알림도 페이지 사이에서 순서가 고정된다.
- `total`과 `unread_count`, 목록은 하나의 읽기 트랜잭션에서 조회한다. `unread_count`는 현재 페이지가 아닌 사용자 전체 기준이다.
- 제목과 포스터는 `movies` 스냅샷을 조인한다.
  - 목록과 읽음 처리는 TMDB를 호출하지 않는다 (N-14).
  - 포스터 URL은 문서화된 기본 base `https://image.tmdb.org/t/p/w342`로 만든다. `/configuration`도 부르지 않는다.
- PATCH:
  - `read`는 strict bool이고 `true`만 허용한다. `false`, `1`, `"true"`, `null`, 빈 본문, 추가 필드는 422다.
  - 최초 `read_at`만 저장한다. 다른 사용자의 알림, 없는 ID, UUID가 아닌 ID는 404다. 64자를 넘는 ID는 422다.
- read-all: 한 `BEGIN IMMEDIATE` 트랜잭션에서 `read_at IS NULL`인 본인 알림만 갱신한다.
- 메시지 (Notion 03에 문구 정의가 없어 지시서 기본 문구를 적용):

| reasons | message |
|---|---|
| `["watchlist"]` | 관심 영화가 개봉했어요. |
| `["artist"]` | 좋아하는 아티스트가 참여한 영화가 개봉했어요. |
| `["artist","watchlist"]` | 관심 영화이자 좋아하는 아티스트가 참여한 작품이 개봉했어요. |

## 6. 알림 대상 판정 정책

- 대상은 현재 관심 목록(`status='bookmarked'`)에 있는 영화와, 좋아하는 아티스트가 감독(`crew.job=Director`)하거나 출연(`cast`)한 영화다.
  - 그 외 crew 역할(Writer, Producer 등)만 있으면 제외한다 (B-20).
  - 필모그래피는 기존 `people.filmography()`(성인 작품 제외, 응답 검증 후 캐시)를 재사용했다.
- 국내 개봉일은 기존 `movies.kr_release()`를 재사용한다 (KR, type 3만, 가장 이른 날짜).
  - 해외 날짜로 대체하지 않는다. type 1, 2, 4, 5는 무시한다 (B-06, B-07).
  - 배치는 `ttl=0`으로 1시간 개봉 캐시를 우회한다 (Notion 03 §11). 이를 위해 `kr_release(movie_id, ttl=TTL_RELEASE_OTT)`에 인자를 추가했다. 기본값이 같아서 기존 호출의 동작은 바뀌지 않는다.
  - TMDB `release_date`의 앞 10자(YYYY-MM-DD)를 국내 달력 날짜로 쓴다. 기존 상세 API와 같은 해석이다.
- 결과 구분:
  - 정상 응답에 KR type 3이 없으면 "개봉일 없음"으로 확정하고, 실패로 세지 않는다.
  - TMDB 404(삭제된 영화나 인물)도 "대상 없음"으로 확정한다.
  - 503, 502, 시간 초과, 응답 검증 실패는 "미확인"이다. 체크포인트를 막는다.
- 날짜 판정(모두 KST 달력 날짜):
  - `start <= kr_date <= target`이어야 한다 (9절 범위).
  - 관계 등록 KST 날짜가 `kr_date` 이하여야 한다. 같은 날 등록은 허용한다 (B-11). 관심은 `bookmarked_at`, 아티스트는 그 인물의 `added_at`을 쓴다.
  - 아티스트가 여러 명이면 조건을 만족하는 관계가 하나만 있어도 된다.
- 생성 직전 재확인:
  - 스냅샷을 가져오기 전에 읽기로 한 번 확인한다. 아무도 해당하지 않으면 스냅샷을 가져오지도 저장하지도 않는다.
  - 쓰기 잠금 안에서 관계를 다시 읽는다. 해제된 관계(관심 해제, 관람 전환, 즐겨찾기 해제)는 반영되지 않는다 (B-12, B-13, B-19, 스냅샷 조회 중 해제 테스트).
- 중복과 병합:
  - `INSERT ... ON CONFLICT(user_id, movie_id) DO UPDATE SET reason = max(기존, 신규)`.
  - 기존 `id`, `created_at`, `read_at`은 그대로 둔다. 읽은 알림은 미확인으로 돌아가지 않는다 (B-16~B-18).

## 7. 배치 구조

`app/jobs/release_notifications.py`(Web 프로세스 안):

1. 목표 날짜 `target`을 실행 시작 때 한 번 정한다. 자정을 넘어도 바뀌지 않는다 (L-16).
2. lease를 획득하고(`BEGIN IMMEDIATE`) `last_success_date`를 읽는다. `last >= target`이면 lease를 반납하고 `already_done`.
3. 관심 목록과 즐겨찾기 관계를 한 번에 읽고 읽기 트랜잭션을 닫는다.
4. 인물별 필모그래피를 조회한다. 사용자가 여럿이어도 인물당 1회다 (B-15).
5. (영화, 사용자, 후보 사유)를 모은다. 이미 필요한 사유가 모두 담긴 알림이 있는 영화는 조회에서 뺀다 (`already_notified`).
6. 영화별 KR 개봉일을 조회한다. 영화당 1회이고 캐시는 우회한다.
7. 범위 안에 개봉한 영화마다:
   - 읽기로 관계를 확인한다.
   - 스냅샷이 없으면 DB 트랜잭션 없이 `fetch_movie_snapshot()`을 부른다.
   - 짧은 쓰기 트랜잭션 하나에서 lease 확인, 관계 재확인, 스냅샷 저장, 알림 upsert를 하고 commit한다.
8. 모든 대상을 확인했으면 체크포인트 갱신과 lease 해제를 한 트랜잭션으로 처리한다. 아니면 lease만 해제한다.

- 결과 상태: `done`, `already_done`, `locked`(다른 실행자), `incomplete`(미확인·상한·중단), `lease_lost`.
- TMDB 조회는 `ThreadPoolExecutor(notification_workers=4)`에서 20건 단위로 한다.
  - 단위마다 lease를 갱신하고 중단 요청을 확인한다.
  - 기존 TMDB 클라이언트의 동시 호출 상한(8)도 그대로 적용된다. 배치가 4개만 써서 API 요청에 여유를 남긴다.
- 수동 실행: `python -m app.jobs.release_notifications [YYYY-MM-DD]`.
  - lease, 체크포인트, 중복 규칙이 같다.
  - JSON 결과를 출력하고, `done`이나 `already_done`이면 exit 0이다.
  - 외부 공개 배치 API는 만들지 않았다.

## 8. Lease 획득·갱신·해제

모두 기존 `begin_immediate()`(busy_timeout 5초 + 재시도 2회)를 사용한 짧은 쓰기 트랜잭션이다.

| 동작 | 조건 |
|---|---|
| 획득 | 행이 없으면 생성한다. `lease_token`이 있고 `lease_until > now`이면 `None`(생략). 아니면 새 UUID 토큰과 `now + 600초` |
| 갱신 | `job_name, lease_token = 내 토큰, lease_until > now`인 행만 `now + 600초`. 0행이면 `LeaseLost`. 만료되었거나 넘어간 lease는 되살리지 않는다 |
| 쓰기 전 확인 | 알림 저장 트랜잭션 안에서 위 조건을 SELECT한다. 실패하면 rollback 후 `LeaseLost`로 실행을 멈춘다 |
| 체크포인트 | 위 조건이 맞을 때만 `last_success_date = max(coalesce(기존,''), target)`과 lease 해제를 함께 한다. 뒤로 가지 않는다 |
| 해제 | 토큰이 같을 때만 `lease_token`과 `lease_until`을 NULL로 만든다 |

- 외부 TMDB 호출 중에는 쓰기 잠금도 읽기 트랜잭션도 열어 두지 않는다 (L-18에서 실제 sqlite3 연결로 `BEGIN IMMEDIATE`를 timeout 0으로 시도해 확인했다).
- rollback 뒤에는 만료된 ORM 객체를 다시 읽지 않는다. DTO와 값은 잠금 안에서 확정한다.
- 기존 `foreign_keys`, WAL, `busy_timeout` 설정은 바꾸지 않았다.

## 9. 실패 및 재실행 정책

- 조회 범위:
  - 최초 실행(`last_success_date` 없음)은 `[target, target]`이다. 과거 개봉작은 소급 생성하지 않는다 (L-15).
  - 이후에는 `[last_success_date, target]`이다 (L-14).
- **지시서와 다른 결정**: 지시서 예시는 "마지막 성공 다음 날부터"였다. 이번 구현은 마지막 성공일도 다시 확인한다.
  - 이유: "관계 등록일과 개봉일이 같은 KST 날짜면 허용"이라는 정책은, 09:00 배치 이후 같은 날 등록된 관심이나 즐겨찾기를 다음 실행이 다시 보지 않으면 지켜지지 않는다.
  - 비용: 하루 범위 하나를 더 확인하는 정도다. 중복은 UNIQUE와 `already_notified` 제외로 막는다.
  - 팀 확인이 필요하다 (19절).
- 미확인 대상이 하나라도 있으면 체크포인트를 옮기지 않는다. 미확인 대상은 필모그래피 실패, 개봉일 조회 실패, 스냅샷 실패, DB 쓰기 실패, 조회 상한 초과, 중단이다.
  - 정상 처리된 영화의 알림은 먼저 저장된다 (L-11).
  - 재실행 때 빠진 알림만 추가된다. 기존 행은 중복되지 않고 `created_at`, `read_at`이 유지된다 (L-12).
- DB 실패: 영화 하나의 스냅샷과 알림이 같은 트랜잭션이다. 실패하면 둘 다 rollback된다 (L-13).
- 예외가 나면 lease를 해제하고 다시 raise한다. 스케줄러가 받아서 로그만 남긴다.

## 10. 스케줄러

- Web lifespan: 시작 때 `scheduler.start()`, 종료 때 `scheduler.stop()` 다음에 `tmdb.close()`.
- daemon 스레드 하나다. 300초마다 `due_target()`을 확인한다.
  - KST 09시 이후: `target = 오늘`.
  - 09시 이전: 어제가 누락되었으면 `target = 어제`로 따라잡는다. 최초 실행은 09시까지 기다린다.
  - 재기동 직후 첫 확인에서 누락을 처리한다.
- `incomplete`, `lease_lost`, 예외 뒤에는 1800초 동안 재시도하지 않는다. 예외가 스케줄러나 Web을 종료시키지 않는다 (L-20).
- 종료: 중단 신호를 보내고 최대 10초 join한다. 진행 중이던 실행은 다음 20건 단위에서 멈춘다(`incomplete`). 체크포인트는 그대로 둔다.
- `NOTIFICATION_SCHEDULER_ENABLED=false`이면 시작하지 않는다. 테스트는 conftest에서 끈다. lifespan을 쓰지 않는 `TestClient(app)`도 원래 시작하지 않는다.
- 단일 Web 프로세스 정책을 유지한다. worker가 여러 개여도 lease가 중복 실행을 막는다.
- Health Check 계약은 바꾸지 않았다. 배치 장애는 live나 ready에 반영되지 않는다.

설정값 (`app/core/config.py`, 모두 환경변수로 바꿀 수 있다):

| 변수 | 기본값 | 근거 |
|---|---|---|
| `NOTIFICATION_SCHEDULER_ENABLED` | true | 테스트·개발에서 끌 수 있게 |
| `NOTIFICATION_RUN_HOUR_KST` | 9 | Notion 03 §10 제안 |
| `NOTIFICATION_CHECK_SECONDS` | 300 | 09:00 이후 최대 5분 지연, 확인 비용은 SELECT 1회 |
| `NOTIFICATION_RETRY_SECONDS` | 1800 | TMDB 장애 때 과호출 방지, 하루 안에 여러 번 재시도 |
| `NOTIFICATION_LEASE_SECONDS` | 600 | 20건 단위 최악(5회 순차 × 15초) 80초의 7배 이상 |
| `NOTIFICATION_MAX_LOOKUPS` | 3000 | 단계별(인물, 영화) TMDB 조회 상한. 넘으면 `incomplete` |
| `NOTIFICATION_WORKERS` | 4 | TMDB 동시 상한 8의 절반 |

- 새 의존성과 인프라는 없다 (stdlib `threading`, `concurrent.futures`).

## 11. 추천 품질 필터 제외 근거

- Notion 03 §4.1에 "…개봉 알림 판정에는 품질 필터 미적용"이 명시되어 있다.
- 알림은 사용자의 명시적 관계(관심, 즐겨찾기)에서 나오는 기능이고 추천이 아니다.
- 배치는 `recommendable()`을 호출하지 않는다. `quality.py`는 변경하지 않았다 (diff 0줄).
- 유지한 공통 안전성 정책: 양의 정수 ID 검증(`positive_int`), 성인 작품 제외(필모그래피, 스냅샷 `movie_base`), 응답 자료형 검증(`credits_body`, `results`).
- 실제 TMDB 검증 영화 「동공」(1862693)은 `vote_count=0`이고 줄거리가 없다. 그래도 알림이 생성되었다 (15절). 테스트는 B-14다.

## 12. 변경 파일 목록

| 파일 | 내용 |
|---|---|
| `services/web/app/api/notifications.py` | 신규. 라우터 3개 |
| `services/web/app/schemas/notifications.py` | 신규. DTO와 PATCH 검증 |
| `services/web/app/services/notifications.py` | 신규. 목록, 개별 읽음, 전체 읽음 |
| `services/web/app/jobs/__init__.py`, `release_notifications.py` | 신규. 배치, lease, 스케줄러, CLI |
| `services/web/app/main.py` | 라우터 등록, lifespan에서 스케줄러 시작·종료 (+5줄) |
| `services/web/app/core/config.py` | 알림 설정 7개 (+9줄) |
| `services/web/app/services/movies.py` | `kr_release()`에 `ttl` 인자 (기본값 동일) |
| `services/web/tests/conftest.py` | 테스트에서 스케줄러 비활성 환경변수 (+2줄) |
| `services/web/tests/test_notifications.py` | 신규. N-01~N-14 + 보조 3개 |
| `services/web/tests/test_notification_batch.py` | 신규. B-01~B-20 + 보조 4개 |
| `services/web/tests/test_batch_lease.py` | 신규. L-01~L-20 + 보조 3개 |
| `.env.example` | 알림 설정 안내 (주석. 빈 bool 값은 파싱 오류가 나므로 값 없는 줄은 두지 않았다) |
| `docs/evidence/FGL-11-B.md` | 이 문서 |

- 마이그레이션은 없다. revision 0001과 15개 테이블을 그대로 쓴다. notifications의 UNIQUE, FK, CHECK, 인덱스 2개와 batch_state를 재사용했다.
- `compose.yaml`은 변경하지 않았다. 새 변수는 기본값이 있어서 Compose에 추가하지 않아도 된다.
- Frontend, AI, Game 코드는 변경하지 않았다.

FGL-09-B와의 충돌 가능성:

- `git merge-tree --write-tree HEAD feat/FGL-09-kino-ai`(로컬 `5ad3d9c`)를 실행했다.
- `services/web/app/core/config.py` 1곳이 충돌한다.
  - 두 브랜치 모두 `db_busy_retries` 바로 아래에 설정 블록을 추가했다 (FGL-09: `ai_web_internal_token`, `game_web_internal_token`).
  - 두 블록을 모두 남기면 해결된다.
- `main.py`, `.env.example`, `compose.yaml`은 자동 병합된다.
- 이 브랜치에서 FGL-09-B를 병합하지는 않았다.

## 13. 테스트 기준선 및 최종 결과

모두 `services/web`에서 Python 3.12.10, 별도 venv로 실행했다.

| 시점 | 명령 | 결과 |
|---|---|---|
| 기준선 (`5743ed6`을 `git archive`로 스크래치 폴더에 풀어 수정 없이 실행) | `ruff check .` / `ruff format --check .` / `pytest -q` | All checks passed / 74 files already formatted / **661 passed** (126.90초) |
| 최종 (`1558689` 내용) | `ruff check .` | All checks passed! |
| 최종 | `ruff format --check .` | 82 files already formatted |
| 최종 1회차 | `pytest -q` | **730 passed** in 135.00s |
| 최종 2회차 | `pytest -q` | **730 passed** in 134.37s |

- 수집 730개 = 기존 661 + 신규 69. failed, skip, xfail, error는 0이다. 기존 테스트는 삭제하거나 완화하지 않았다.
- 같은 코드로 그 전에도 전체를 2회 돌렸다 (730 passed 2회). 이후 로그 레벨만 바꾸고 위 최종 2회를 다시 실행했다.

수정 전 동작으로 되돌렸을 때 테스트가 실패하는지 확인했다:

- 신규 기능이라 "수정 전 코드"는 API 404, 배치 없음이므로 모든 신규 테스트가 실패한다.
- 그래서 핵심 규칙을 하나씩 깨뜨린 변이를 소스에 일시 적용하고 해당 테스트만 실행했다. 실행 뒤 원본으로 복원했고 `diff`로 동일함을 확인했다.

| 변이 | 테스트 | 결과 |
|---|---|---|
| 알림 저장 시 lease 확인 제거 | L-07 | 검출 |
| 실패가 있어도 체크포인트 갱신 | L-11/L-12 | 검출 |
| 관계 등록일 규칙 제거 | B-10/B-11 | 검출 |
| 범위를 목표일 하루로 축소 | L-14 | 검출 |
| upsert가 artist 사유를 덮어씀 | B-17 (사유 유지) | 처음에는 **미검출** → 테스트에 역방향 경우를 추가한 뒤 검출 |
| upsert가 watchlist 사유를 덮어씀 | B-17 (사유 유지) | 검출 |
| 기타 crew 역할도 인정 | B-20 | 검출 |
| 잠금 안 관계 재확인 생략 | 스냅샷 조회 중 해제 테스트 | 처음 변이 방식으로는 미검출 → 전용 테스트를 추가한 뒤 검출 |
| 읽음 반복 때 read_at 덮어씀 | N-08 | 검출 |
| unread_count를 0으로 | N-06 | 검출 |
| 전체 읽음이 읽은 알림도 갱신 | N-11/N-12 | 검출 |
| 동일 시각 보조 정렬 제거 | N-05 | 검출 |

## 14. 동시성 검증 결과

- L-04: 파일 SQLite에서 독립 세션 8개가 `threading.Barrier`로 동시에 `acquire_lease()`를 호출했다. 소유자는 정확히 1개였고, DB의 토큰이 그 소유자의 것이었다.
- L-07: 실행자 A가 TMDB 응답을 기다리는 동안 lease가 만료되고 B가 획득했다. A의 결과는 `lease_lost`였고 알림 0건, 체크포인트 NULL이었다.
- L-08: 오래된 토큰으로는 체크포인트를 갱신할 수 없었다. 새 소유자의 lease도 유지되었다.
- L-18: 필모그래피 조회와 개봉일 조회 도중에 별도 sqlite3 연결(timeout 0)이 `BEGIN IMMEDIATE`에 2/2회 성공했다. 외부 호출 중 쓰기 잠금이 없다는 뜻이다.
- B-12, B-13, 스냅샷 조회 중 해제: 외부 조회 도중 다른 세션이 관계를 지우면 알림과 스냅샷이 생기지 않았다.
- 시간 관련 테스트는 모두 기존 `FakeClock`(monkeypatch `clock.now`)으로 결정적으로 검증했다. 시스템 시간은 바꾸지 않았다.

## 15. Docker 검증 결과

- `docker compose -p foglio-fgl11 -f compose.yaml -f <scratch>/fgl11.override.yaml up --build -d web`:
  - Build 성공, `foglio-fgl11-web-1` healthy.
  - `id`는 `uid=10001(app)`(non-root).
  - `GET :8100/api/health/live` 200, `/ready` 200.
  - `alembic_version=0001`, `alembic heads`는 `0001 (head)`. 테이블 15개.
  - genres 19, providers 8.
  - `PRAGMA foreign_key_check`는 `[]`, `integrity_check`는 ok. journal wal, foreign_keys 1, busy_timeout 5000.
  - notifications DDL에 PK, CHECK 3개, FK 2개(users CASCADE, movies RESTRICT), `UNIQUE(user_id, movie_id)`, 인덱스 2개가 그대로 있다.
- 첫 기동(`web-data` 볼륨, 스케줄러 기본 on, 17시 KST):
  - 스케줄러가 기동 직후 실행해 `batch_state = ('2026-12-10', lease 없음)`이 되었다. 관계가 없어서 알림은 0건이다.
  - 앱 INFO 로그는 uvicorn 기본 설정에서 보이지 않는다. 그래서 실행 결과는 DB로 확인했다.
  - 이 때문에 `done` 이외의 결과와 스케줄러 시작은 WARNING으로 남기도록 바꿨다 (17절).
- 재시작과 유지(e2e 볼륨, 16절 시나리오 뒤):
  - `docker compose ... restart web` 뒤 A와 B의 알림, 읽음 시각, 사유가 같았다.
  - 배치 재실행은 `already_done`이었다.
- 스케줄러 on으로 재생성(같은 e2e 볼륨):
  - 로그에 `release notification scheduler started (run 09:00 KST, check every 300s)`가 찍혔다.
  - `batch_state = ('2026-12-10', None, None)`, 알림 2건, 중복 그룹 0, FK 위반 0, integrity ok.
- 기존 작업 환경:
  - `foglio-web-1`, `foglio-frontend-1`, `foglio-game-1`의 `StartedAt`이 작업 전후 같았다. `foglio_web-data`의 `CreatedAt`도 같았다.
  - `foglio-ai-1`의 `StartedAt`은 08:03:43Z에서 08:06:49Z로 바뀌었다. 이번 작업의 Docker 명령은 모두 `-p foglio-fgl11`이었고 `foglio` 프로젝트를 대상으로 한 명령은 없었다. FGL-09 작업 쪽 재시작으로 보이지만 직접 확인하지는 않았다.
  - `docker compose down -v`, 볼륨 삭제, 기존 컨테이너 중지는 하지 않았다.
- FGL-11 컨테이너와 볼륨 2개(`foglio-fgl11_web-data`, `foglio-fgl11_web-data-e2e`)는 검수용으로 남겨 두었다.

## 16. 실제 TMDB 검증 결과

- 2026-12-10 KST 기준 실제 데이터를 썼다. 조회는 컨테이너 안에서 했고 토큰은 출력하지 않았다.
  - `/discover/movie?region=KR&with_release_type=3`, 2026-12-10~12-12를 `kr_release(ttl=0)`로 다시 확인했다.
  - 오늘 KR type 3 개봉작은 **1862693 「동공」** 하나였다 (KR 2026-12-10, vote_count 0, 줄거리 없음).
  - 감독은 **권희수(3636620)**다. 실제 필모그래피 10편 중 1862693의 역할이 `director`였다.
  - 대조군은 1765072 「유 캔 씨 에브리씽」이다 (KR 2026-12-09, 어제).
- 시나리오: 새 볼륨, 스케줄러 off, 첫 실행.
  - 테스트 계정 3개는 컨테이너 안 스크립트로 만들었다. 비밀번호는 무작위로 만들었고 출력하지 않았다. 로그인은 API로 했다.

| 단계 | 결과 |
|---|---|
| 1. 계정 a, b, c 생성 후 로그인 | 200 ×3 |
| 2. a 관심 1862693, c 관심 1765072 (실제 스냅샷) | 200, 200 |
| 3. a, b 즐겨찾기 3636620 | 200 ×2, roles `["director","actor"]` |
| 4. 상세 API 국내 개봉일 | 1862693 `kr_release_date=2026-12-10`, directors `[3636620]`. 1765072 `2026-12-09` |
| 배치 전 목록 | a, b, c 모두 200 빈 목록, `unread_count=0` |
| 5. 배치 1회차 (CLI) | exit 0. `{"status":"done","window":["2026-12-10","2026-12-10"],"stats":{"persons":1,"movies":11,"release_lookups":11,"released":1,"created":2,"merged":0}}` |
| 6. 알림 목록 | a: 1862693 「동공」, `reasons=["artist","watchlist"]`, 병합 문구, 실제 포스터 URL, `unread_count=1`. b: `["artist"]` 1건. c: 0건 (어제 개봉작이고 첫 실행 범위 밖) |
| 7. 개별 읽음 ×2, `read:false` | 200, 200 (`read_at` 08:11:52Z 유지), 422 VALIDATION_ERROR |
| 8. 같은 날 재실행 | `already_done`. a는 여전히 1건, 읽음 상태 유지 |
| 9. b 전체 읽음 ×2 | `{"unread_count":0,"updated_count":1}`, 그다음 `updated_count:0` |
| 10. 다른 계정 접근 | b와 c가 a의 알림을 PATCH하면 404 NOT_FOUND. 비로그인 GET은 401 AUTH_REQUIRED |
| 11. 컨테이너 재시작 후 | a, b 목록과 읽음 시각이 같다. 재실행은 `already_done` |

- `movies` 스냅샷은 `(1862693, '동공', kr_release_date '2026-12-10', vote_count 0, overview NULL)`이다. 품질 필터 미달 작품도 알림이 생긴 실제 사례다.
- 실제 TMDB로 검증하지 못한 것(실제 데이터로 만들 수 없는 상황)은 고정 데이터 테스트로만 검증했다:
  - 여러 날 누락 뒤 따라잡기(L-14), TMDB 장애와 부분 장애 뒤 복구(L-10~L-12), lease 경합(L-04, L-07, L-08), KST 자정 경계(L-16), 사유 병합(B-17), 해외·제한 개봉 제외(B-06, B-07).
- 증적 로그는 스크래치 폴더에 UTF-8로 저장했다 (커밋하지 않음). 쿠키, 토큰, 비밀번호는 포함되지 않았다.
- 비밀번호를 담았던 임시 상태 파일은 검증 직후 삭제했다.

## 17. 기존 데이터 및 작업 환경 보존

- 기존 worktree: 파일, 브랜치, stash 변경 없음. 읽기 명령만 실행했다.
- 기존 Docker: 15절 참조. 컨테이너 중지, 볼륨 삭제, `down -v`는 하지 않았다.
- `git reset --hard`, force push, main push, AWS 명령은 없었다.

## 18. 발견된 문제 및 해결 내용

| 문제 | 해결 |
|---|---|
| 관계 등록일 이후 개봉이라 아무도 해당하지 않는 아티스트 영화도 스냅샷이 저장됨 (B-10에서 발견) | 스냅샷을 가져오기 전에 관계를 읽고, 잠금 안에서도 해당자가 있을 때만 저장 |
| 사유 병합 테스트가 "덮어쓰기"와 "OR 병합"을 구분하지 못함 (변이 검증에서 발견) | 기존 사유가 사라진 뒤 다른 사유가 추가되는 경우를 양방향으로 추가 |
| 앱 INFO 로그가 uvicorn 기본 설정에서 보이지 않아 배치 실패가 운영 로그에 남지 않음 (Docker에서 발견) | `incomplete`와 `lease_lost`는 WARNING, 스케줄러 시작도 1줄 WARNING |
| `worktree add`가 upstream을 origin/main으로 설정 | `--unset-upstream`으로 해제 |
| 첫 변이 검증 스크립트가 실행 파일 경로 오류로 중단되어, 변이 1개가 소스에 남음 | 백업에서 즉시 복원하고 `diff`로 확인. 이후 try/finally로 다시 실행 |

## 19. 성능 및 외부 API 호출량

- 실행 1회의 TMDB 호출:
  - 즐겨찾기 인물 수 × `movie_credits`. 필모그래피 30분 캐시를 공유한다.
  - 알림이 아직 없는 후보 영화 수 × `release_dates`. 캐시를 우회한다.
  - 해당자가 있고 스냅샷이 없는 아티스트 영화 × (`/movie/{id}`+credits, `release_dates`).
- 사용자가 여럿이어도 영화와 인물당 1회만 조회한다 (B-15에서 호출 수로 확인).
- 이미 필요한 사유가 다 있는 알림은 재조회하지 않는다 (B-16, L-12).
- 실제 검증 1회: 인물 1, 후보 영화 11, `release_dates` 11회, 스냅샷 0회(관심 등록 때 저장됨).
  - 실행 시간은 따로 재지 않았다. 직전 API 호출(08:11:47Z)부터 알림 생성 시각(08:11:51Z)까지 4초 이내였다.
- 규모 추정 (측정 아님): 즐겨찾기 인물 100명 × 필모그래피 40편이면 하루 약 4,000회다. 동시 4개, 호출당 약 0.3초면 약 5분이다.
  - 상한 3,000을 넘으면 `incomplete`이고 체크포인트가 멈춘다.
  - 운영 규모에서는 상한 조정이나 단계별 분할을 검토해야 한다. 상한은 매일 같은 앞쪽 대상(ID 순)을 다시 보는 방식이라, 대상이 상한을 계속 넘으면 하루가 완료되지 않는다.
- 목록 API: 인덱스 `idx_notifications_user_created`를 쓰는 COUNT 2회와 페이지 조회 1회. 외부 호출 없음.

## 20. Notion 계약 변경 또는 확인 필요 사항

1. **조회 범위**: 마지막 성공일을 다시 확인하는 `[last_success, target]` 방식으로 구현했다. 지시서 예시는 다음 날부터다. 같은 날 등록 허용 정책 때문이다 (9절). 팀 확인이 필요하다.
2. **메시지 문구**: Notion 03에 정의가 없어 지시서 기본 문구를 썼다.
   - A의 mock(WF-16 기준)은 "좋아하는 감독의 신작이 개봉했어요!", "보고 싶은 목록의 영화가 개봉했어요!"다.
   - `artist` 사유에는 배우도 포함되므로 "감독"은 정확하지 않다. 서버 `message`를 그대로 표시할지, 문구를 확정할지 A와 협의가 필요하다.
3. 09시 이전 재기동 때 어제 누락분을 즉시 처리하는 규칙(`due_target`). Notion에는 "누락 날짜는 체크포인트 이후 재확인"만 있다.
4. 배치 설정 기본값(10절)과 TMDB 조회 상한 3,000은 구현 제안값이다.
5. 포스터 URL은 `/configuration` 대신 기본 base(`w342`)를 쓴다. TMDB 장애 때도 목록 지연이 없게 하기 위해서다.
6. Notion 04 §7의 "lease_token 일치 시 알림 upsert 및 완료 체크포인트 갱신"을 그대로 구현했다. 스키마 변경은 없다.
7. A 계약 문서 4절의 확인 요청에 대한 답:
   - PATCH 본문은 JSON `{"read":true}`이고 맞다.
   - 정렬은 `created_at` 내림차순, 같으면 `id` 내림차순이다.
   - `poster_url`은 null을 허용한다.
   - 모두 읽음은 현재 사용자의 미확인 알림만 변경한다.

## 21. A 담당자(Frontend) 전달사항

- **목록**: `GET /api/me/notifications?page=1&page_size=20` (page_size 1~50).
  - 응답은 `{items, page, page_size, total, total_pages, has_next, truncated:false, unread_count}`다.
  - 알림이 없으면 200 `items: []`, `unread_count: 0`이다. 이것이 정상 빈 상태다.
  - 401은 로그인 필요, 409 `ONBOARDING_REQUIRED`는 초기 설정 필요다.
- **item**: `{id, movie_id, title, poster_url|null, reasons, message, created_at, read_at|null, is_read}`.
  - 알림을 누르면 `/movies/{movie_id}`로 이동한다.
  - `poster_url`이 null이면 기존 포스터 대체 이미지를 쓴다.
- **reasons 표시**:
  - `artist`는 "좋아하는 아티스트"(감독 또는 배우), `watchlist`는 "보고 싶은 목록"이다.
  - 두 개가 오면 둘 다 표시한다. 배열 순서는 항상 `artist`, `watchlist`다.
  - `message`는 서버가 사유에 맞춰 만든다 (5절 표).
- **개별 읽음**: `PATCH /api/me/notifications/{id}`, JSON `{"read": true}`.
  - 200 응답은 갱신된 item이다. 반복해도 최초 `read_at`이 유지된다.
  - 다른 사용자의 알림이나 없는 알림은 404다. `true` 이외 값은 422다. 읽지 않음으로 되돌리는 기능은 없다.
- **전체 읽음**: `POST /api/me/notifications/read-all`, 본문 없음.
  - 응답은 `{"unread_count":0,"updated_count":n}`이고, 반복하면 `updated_count:0`이다.
- **unread_count**: 현재 페이지가 아닌 사용자 전체의 미확인 수다. 배지에 이 값을 쓴다.
- 읽음 처리 뒤에는 응답 item으로 해당 항목을 바꾸고, `unread_count`는 목록을 다시 조회해 맞춘다. 전체 읽음은 응답의 `unread_count`를 그대로 쓰면 된다.
- 상태 변경 요청은 기존처럼 같은 출처의 `/api`와 세션 쿠키로 보낸다. Origin 검사가 있다.
- **polling**: 로그인 상태에서 화면이 보이는 동안 약 60초 주기, 화면 진입 때, 포커스 복귀 때 조회한다. 로그아웃하거나 401을 받으면 polling을 멈춘다.
- 알림은 하루 1회(09:00 KST) 생성된다. 같은 영화에 사유가 나중에 추가되어도 새 알림이 생기지 않는다. 기존 알림의 `reasons`만 늘고, `created_at`과 읽음 상태는 유지된다. 이미 읽은 알림이 다시 미확인이 되지 않는다.

## 22. 미완료 및 미검증 항목

- PR 생성, main 병합, CI 실행은 하지 않았다. Codex 검수 후 진행한다.
- Notion 05, 07 전문과 01 요구사항, Figma WF-16 원본은 열지 않았다 (2절).
- A의 Frontend(PR #27)와 실제 API의 브라우저 연동(E2E)은 검증하지 않았다. Frontend 코드는 변경하지 않았다.
- 실제 TMDB 장애, 여러 날 누락, 실제 lease 경합은 실제 환경에서 재현하지 않았다. 자동화 테스트로만 검증했다.
- 운영 규모의 TMDB 호출량과 실행 시간은 측정하지 않았다 (19절 추정치).
- 스케줄러가 09:00 정각에 실제로 동작하는 장면은 관찰하지 않았다. 기동 직후 실행(17시 KST, `due_target`)과 단위 테스트로 확인했다.
- FGL-09-B와 병합할 때 `config.py`에서 단순 충돌 1건이 예상된다 (12절).
- EKS와 Kubernetes 환경은 검증하지 않았다.

## 23. 커밋 및 push 결과

- 구현 커밋: `15586894923cdf828ae68165b2ab5a9bf3467aa3` `feat(notifications): implement notification APIs and release batch (FGL-11)`
- 증적 커밋: 이 문서를 추가하는 `docs(evidence): record FGL-11-B verification results`. SHA는 push 결과 보고에 기록한다.
- push: `git push -u origin feat/FGL-11-notifications` (일반 push).

---

# FGL-11-B-R1 — 알림 API 안정화 및 최신 main 통합

작업일: 2026-12-11 KST (UTC 2026-12-10 17~19시). 위 1~23절의 최초 증적은 그대로 두고 R1 결과만 아래에 추가한다. 작업 위치는 FGL-11 전용 worktree `C:\dev\foglio\foglio-fgl11`의 `feat/FGL-11-notifications` 브랜치이다. 기본 폴더 `C:\dev\foglio\foglio`는 다른 작업(FGL-13) 브랜치이므로 사용하지 않았다.

## R1-1. 기준 브랜치 및 최신 main SHA

- 작업 브랜치: `feat/FGL-11-notifications` (R1 시작 시 HEAD `2b842cf`, origin/main보다 56커밋 뒤처짐).
- 통합한 origin/main: `833d53d` (Merge PR #39 `fix/FGL-10-taste-revision`). 그 사이 병합된 PR #27(FGL-11-A 알림 UI, `1676af8`), #38(`11c3917`), #39 등을 포함한다.
- push 직전 `git fetch origin` 결과는 R1-24절에 기록한다.

## R1-2. main 통합 결과

- 통합 커밋: `f360efe` `merge: integrate latest main into FGL-11 notifications` (일반 merge, rebase·force 없음).
- `git merge-base --is-ancestor origin/main HEAD` → exit 0. `git diff --check` → 출력 없음.
- 통합 직후 `git diff origin/main --stat`에는 FGL-11 파일 14개만 남았다. main의 FGL-09-B, FGL-10-A/B, FGL-11-A, R5 품질 정책, OTT 매핑, CI, digest 고정, FGL-12~16 변경은 그대로 유지됐다.
- 통합 직후 기준선(R1 수정 전):

| 대상 | 결과 |
|---|---|
| Web | ruff check 통과, ruff format 88 files 통과, pytest 808 passed ×2 |
| AI | ruff 통과, pytest 219 passed ×2 |
| Game | ruff 통과, pytest 94 passed ×2 |
| Frontend | `npm ci`(peer 경고만), lint, typecheck(`next typegen && tsc --noEmit`), build 통과 |

## R1-3. 충돌 파일 및 해결 근거

- 충돌은 `services/web/app/core/config.py` 1건이었다. FGL-11의 알림 설정 블록과 FGL-09의 `ai_web_internal_token`, `game_web_internal_token` 블록이 같은 위치에 추가된 단순 충돌이다. 두 블록을 모두 남겼다 (최초 증적 12절에서 예상한 충돌).
- `main.py`, `movies.py`, `conftest.py`, `.env.example`, `compose.yaml`, `pr-check.yml`은 자동 병합됐고 main 쪽 내용이 유지됐는지 diff로 확인했다.

## R1-4. R1-01~R1-07 반영 결과

| 항목 | 결과 | 커밋 |
|---|---|---|
| R1-04 최신 main 통합 | 반영 | `f360efe` |
| R1-01 조회 상한 초과 안정화 | 반영 (스키마 변경 없음) | `91c71a6` |
| R1-02 스케줄러 안전 종료 | 반영 | `91c71a6` |
| R1-03 Docker 환경변수 전달 | 반영 | `b86f494`, `77ff1ca` |
| R1-05 필모그래피 최신성 | 반영 | `b86f494` |
| R1-06 실제 Frontend E2E | 16개 시나리오 실행, A 쪽 문제 1건 기록 (R1-21) | 코드 변경 없음 |
| R1-07 증적 및 일반 push | 이 절, R1-24 | `docs(evidence)` 커밋 |

## R1-5. 변경 파일 목록 (`f360efe..HEAD`, 증적 제외)

| 파일 | 변경 |
|---|---|
| `compose.yaml` | web `environment`에만 `NOTIFICATION_*` 7개 추가 (`${VAR:-기본값}`) |
| `.env.example` | 알림 변수 7개를 기본값과 같은 명시 값으로 정리, 빈 값은 기동 오류라는 설명 |
| `services/web/app/core/config.py` | 알림 설정 범위 검증(`Field`), workers 검증을 필드 단위로 이동 |
| `services/web/app/jobs/release_notifications.py` | 진행 상태 행, 단계 분리, 중단 처리, 스케줄러 종료 |
| `services/web/app/main.py` | lifespan 종료 시 스레드가 끝난 경우에만 TMDB client close |
| `services/web/app/services/people.py` | `filmography(person_id, ttl=...)` 인자 추가 (기본값은 기존과 동일) |
| `services/web/tests/test_batch_r1.py` | 신규 45개 테스트 (CAP, STOP, 최신성, 설정) |

API 라우터, 스키마, 알림 서비스, 마이그레이션, Frontend는 변경하지 않았다.

## R1-6. 조회 상한 초과 해결 구조

기존 문제: `_capped()`가 정렬된 앞쪽 N건만 조회했다. 개봉하지 않은 앞쪽 영화가 매번 다시 뽑혀 뒤쪽 후보에 영원히 도달하지 못하고 체크포인트도 멈출 수 있었다.

해결:

- 기존 `batch_state` 테이블에 **진행 상태 행**을 둔다. 새 컬럼이나 revision은 없다.
  - `release_notifications:person:<id>`: 해당 인물의 필모그래피를 이 대상 날짜 기준으로 모두 해결함.
  - `release_notifications:movie:<id>`: 해당 영화가 이번 창(window) 안에 국내 개봉하지 않음을 정상 조회로 확인함.
  - 두 행 모두 `last_success_date`에 대상 날짜를 저장한다. 값이 대상 날짜 이상이면 다음 실행에서 건너뛴다.
- 실행 순서:
  1. 인물 단계: `todo_persons = 좋아하는 인물 − 완료 인물`을 상한까지 조회한다.
  2. 영화 단계: `todo_movies = 후보 − 이미 알림이 충족된 영화 − 완료 영화`를 상한까지 조회한다.
  3. 청크마다 "창 안에 개봉하지 않음"이 확인된 영화를 즉시 완료로 기록한다 (`mark_progress`).
  4. 실행이 미완료로 끝나면, 출연·연출 영화가 모두 해결된 인물만 완료로 기록한다.
- 외부 API 실패(타임아웃, 5xx, 잘못된 응답)는 완료로 기록하지 않는다. 다음 실행에서 그 대상만 다시 조회한다.
- 모든 대상이 해결된 실행에서만 체크포인트를 전진시킨다. 같은 트랜잭션에서 그 날짜 이하의 진행 상태 행을 삭제한다 (`release_lease(success_date=...)`).
- 진행 상태 쓰기는 `begin_immediate()` 안에서 lease를 다시 확인한 뒤에만 한다 (`check_lease`). TMDB 호출은 쓰기 잠금 밖에서 끝난 뒤이다. lease를 잃은 실행은 아무것도 쓰지 못한다 (CAP-14).
- 상한은 그대로 유지한다 (`NOTIFICATION_MAX_LOOKUPS`, 기본 3000, 최소 1). 넘는 대상은 버리지 않고 `persons_capped`/`movies_capped` 통계와 `incomplete` 상태로 남겨 다음 실행이 이어서 처리한다.
- 실행 중 관계가 추가되면 다음 실행의 후보에 포함되고 (CAP-11), 삭제되면 알림을 만들지 않는다 (CAP-12). 알림 생성 직전 현재 관계 스냅샷을 다시 읽는 기존 구조를 그대로 쓴다.

스키마 변경 여부: **없음**. revision 0001은 수정하지 않았다. 진행 상태 행은 기존 `batch_state(job_name PK, last_success_date, lease_*)` 구조에 그대로 들어간다.

## R1-7. 재시작 후 복구 방식

- 진행 상태는 DB에 있으므로 컨테이너 재시작 뒤에도 남는다. 다음 실행은 완료 행을 건너뛰고 남은 대상만 조회한다 (CAP-10, STOP-10).
- 중단된 실행은 lease를 해제하고 체크포인트를 움직이지 않는다 (STOP-07). 다음 스케줄러 점검(기본 300초) 또는 재기동 직후 실행이 이어받는다.
- 여러 날이 밀린 경우에도 창 전체를 한 대상으로 처리하므로 상한 아래에서 나누어 끝까지 진행한다 (CAP-13).
- 체크포인트를 강제로 초기화하는 코드나 절차는 없다.

## R1-8. 스케줄러 안전 종료 정책

- 정지 요청 뒤에는 새 TMDB 호출을 시작하지 않는다. 각 조회 직전에 정지 여부를 확인하고, 정지 후 돌아온 청크 결과는 버린다 (`STOPPED`).
- 정지 요청 뒤에는 진행 상태, 알림, 체크포인트를 쓰지 않는다. 스냅샷 조회 뒤에도 한 번 더 확인한다 (STOP-04/06).
- `Scheduler.stop()`은 최대 `SHUTDOWN_WAIT = 8.0`초 기다린다. 스레드가 끝나지 않으면 경고 로그를 남기고 `False`를 반환하며 스레드 참조를 유지한다. 참조가 남아 있는 동안 `start()`는 새 스레드를 만들지 않는다 (STOP-08/09).
- lifespan은 `stop()`이 `True`일 때만 TMDB client를 닫는다. 스레드가 살아 있으면 client를 닫지 않고 프로세스 종료에 맡긴다 (STOP-08).
- SIGTERM: uvicorn이 PID 1로 실행되어 SIGTERM으로 lifespan 종료가 실행된다. Docker 실측에서 실행 중 SIGTERM 후 exit 0, 3,189ms에 종료됐다 (R1-15).
- grace period 차이 (인프라 미변경, 기록만):
  - Docker Compose 기본 stop grace는 10초이다. `SHUTDOWN_WAIT` 8초는 그 안에 들어간다.
  - Notion 05 4절은 `terminationGracePeriodSeconds` 60초를 제안한다. 저장소에는 아직 Kubernetes manifest가 없어 실제 값은 확인하지 못했다. manifest가 생기면 60초(또는 최소 10초 이상)인지 확인해야 한다.
  - 진행 중인 TMDB 호출은 중단하지 않는다. 최악의 경우 한 호출이 타임아웃 5초 × 재시도 2회 + 대기로 8초를 넘을 수 있다. 이때는 `stop()`이 `False`를 반환하고 client를 닫지 않은 채 프로세스가 종료된다. 쓰기는 정지 확인 때문에 일어나지 않는다.

## R1-9. Docker 환경변수 변경

- `compose.yaml` web 서비스에만 추가했다. AI, Game, Frontend에는 넣지 않았다 (테스트로 확인).

| 변수 | 기본값 | 검증 |
|---|---|---|
| `NOTIFICATION_SCHEDULER_ENABLED` | `true` | bool |
| `NOTIFICATION_RUN_HOUR_KST` | `9` | 0~23 |
| `NOTIFICATION_CHECK_SECONDS` | `300` | ≥ 1 |
| `NOTIFICATION_RETRY_SECONDS` | `1800` | ≥ 1 |
| `NOTIFICATION_LEASE_SECONDS` | `600` | ≥ 60 |
| `NOTIFICATION_MAX_LOOKUPS` | `3000` | ≥ 1 |
| `NOTIFICATION_WORKERS` | `4` | ≥ 1, ≤ `TMDB_MAX_CONCURRENCY` |

- compose 기본값은 `Settings` 기본값과 같다 (테스트 `test_compose_defaults_equal_the_settings_defaults`).
- 잘못된 값은 기동 시 `ValidationError`로 멈추고 필드 이름을 보여 준다. workers 상한 검사는 필드 검증기로 옮겨, 오류 메시지에 다른 설정값(토큰 등)이 나오지 않게 했다 (`77ff1ca`, `test_settings_errors_never_echo_other_secrets`).
- `.env.example`은 빈 값 대신 기본값과 같은 명시 값을 넣었다. Web은 `.env`를 읽으므로 빈 bool/정수는 기동 오류가 되기 때문이다.
- Docker 실측 (`docker compose run`의 Python 한 줄로 `Settings` 값만 출력, 전체 `docker compose config`는 저장하지 않음):
  - 기본: `True 9 300 1800 600 3000 4`
  - override: `True 7 60 900 300 50 2`
  - 비활성: `False ...`
  - 잘못된 값 `maybe`, `24`, workers `99`, max_lookups `0`: 각각 exit 1, 해당 필드 이름이 포함된 ValidationError.
  - workers `99`는 처음 확인할 때 model_validator 오류가 입력 dict 전체의 축약 repr을 출력했다 (내부 토큰 값이 섞일 수 있는 형태). `77ff1ca`로 고친 이미지에서 다시 실행해 `notification_workers` / `must not exceed TMDB_MAX_CONCURRENCY` / `input_value='99'`만 출력되는 것을 확인했다.

## R1-10. 필모그래피 최신성 정책

- 배치는 `filmography(person_id, ttl=0)`으로 TMDB를 새로 읽는다. 공용 캐시는 읽지도 덮어쓰지도 않는다.
- 다른 호출자(`artists.py`, `people.py`의 화면 API)는 기존 TTL 캐시를 그대로 쓴다 (테스트로 확인).
- 응답 검증 실패는 실패로 처리하고 캐시에 저장하지 않는다. 필모그래피 조회 실패 시 체크포인트는 움직이지 않는다.
- 개봉일(release_dates)도 배치에서 매번 새로 읽는다 (최초 구현과 동일).
- R5 품질 필터는 적용하지 않는다. 성인물 제외는 유지한다. 연출(director)과 출연(actor) 크레딧만 사유로 인정한다 (제작 등은 제외, 테스트로 확인).

## R1-11. API 및 DB 계약 변경 여부

- API 계약: **변경 없음**. 경로, DTO, 상태 코드, 오류 코드는 최초 구현과 같다.
- DB 스키마: **변경 없음**. 새 revision 없음. `batch_state`에 진행 상태 행이 추가로 생길 수 있고, 실행이 완료되면 지워진다.

## R1-12. 수정 전 회귀 검출 결과

R1 코드 커밋 전 HEAD(`f360efe`)에 새 테스트 파일만 올려 실행했다 (브랜치 reset 없이 파일 복사로 실행).

- 결과: 44개 중 **26 failed, 18 passed** (당시 44개, 이후 비밀값 테스트 1개 추가).
- 검출된 항목:

| §14 항목 | 실패한 테스트 |
|---|---|
| 상한 초과 시 뒤쪽 후보 미처리 | cap03, cap06, cap07, cap08, cap10, cap11, cap13, cap14 |
| 종료 중 저장 | stop02, stop03, stop04 |
| 스레드보다 먼저 client close / 중복 스레드 | stop01, stop08 ×3 |
| 필모그래피 캐시 | new_film_missing_from_the_cached_filmography |
| compose 환경변수 미전달 / 잘못된 값 허용 | compose 테스트 2개, invalid settings 8개 |

다섯 항목 모두 수정 전 코드에서 실패하고 수정 후 통과했다.

## R1-13. Web·AI·Game 테스트 결과

| 서비스 | ruff check | ruff format | pytest 1회 | pytest 2회 |
|---|---|---|---|---|
| Web (`91c71a6` 기준) | 통과 | 89 files 통과 | 852 passed | 852 passed |
| Web (`77ff1ca` 기준, 최종) | 통과 | 89 files 통과 | 853 passed (163.16s) | 853 passed (131.55s) |
| AI | 통과 | 통과 | 219 passed | 219 passed |
| Game | 통과 | 통과 | 94 passed | 94 passed |

- Web 증가분: 기준선 808 → 853 (R1 테스트 45개). 기존 테스트는 삭제하거나 완화하지 않았다. skip/xfail 추가 없음.
- 테스트는 TMDB를 가짜 응답으로 대체하며 실제 AWS·OpenAI 자격 증명을 쓰지 않는다.

## R1-14. Frontend 검증 결과

- `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build` 모두 통과 (main 통합 직후, R1 코드 커밋 후 각 1회).
- Frontend 코드는 변경하지 않았다.

## R1-15. Docker 통합 결과

Compose 프로젝트 `foglio-fgl11`, 커밋하지 않는 override 파일로 호스트 포트만 바꿨다 (Frontend 3100, Web 8100, AI 8101, Game 8102). 기존 `foglio`, `foglio-fgl09-r2` 스택은 건드리지 않았다.

- 이미지 4개 빌드, 컨테이너 4개 healthy.
- Health 8개 (Frontend `/health/live`, `/health/ready`, Web/AI/Game `/api/health/live`, `/api/health/ready`): 기동 직후와 작업 종료 시 모두 200.
- 실행 사용자: web, ai, game `uid=10001(app)`, frontend `uid=1000(node)`. root 없음.
- DB (`web-data-e2e` 볼륨): alembic `0001 (head)`, 테이블 15개, 장르 19, OTT 8, `integrity_check ok`, `foreign_key_check` 빈 결과.
  - OTT 8개는 이 볼륨에서 매핑이 비어 있고 비활성이다. 작업 전과 같다. 매핑은 FGL-05 CLI(`providers sync`)로 활성화하며 R1은 건드리지 않았다.
- 스케줄러 on/off: 기본 on에서 `scheduler started (run 09:00 KST, check every 300s)` 로그 확인. `NOTIFICATION_SCHEDULER_ENABLED=false`는 Settings 값 `False`로 전달됨을 확인했고 (R1-9), E2E 동안 Web은 비활성으로 띄워 배치는 CLI 1회만 실행했다.
- 종료·복구 (성능용 별도 볼륨 `web-data-r1`):
  - 실행 중 SIGTERM → exit 0. 로그 `release notifications incomplete target=2026-12-11`. 체크포인트 유지(12-09), lease 해제, 진행 상태 행 80개 유지, 알림 없음.
  - 두 번째 중단: 3,189ms 만에 종료, exit 0. `movies_resumed 80`, 진행 상태 행 180개.
  - 스케줄러로 재기동: 106초 만에 완료. 체크포인트 `2026-12-11`, 진행 상태 행 0개, 알림 2건(h: 관심+아티스트, i: 아티스트), 중복 0, integrity ok.

## R1-16. 실제 TMDB 검증 결과

- 실제 TMDB 토큰은 기존 로컬 `.env`의 값을 썼다. 값은 출력하거나 저장하지 않았다.
- 기준 시각 KST 2026-12-11 03~04시. 근처 실제 국내 개봉작: 1862693 「동공」(12-10), 1846761 「숲」(12-12). 12-11 개봉작은 없다.
- E2E 볼륨 실행 (배치 CLI 1회): `done` 1.3초, 창 `[2026-12-10, 2026-12-11]`, 인물 1, 영화 11, 개봉일 조회 11, 개봉 1, 생성 3, 병합 2. 병합된 기존 알림 2건은 `created_at`과 `read_at`이 그대로였다.
- 성능 볼륨 실행: 인기 인물 25명 + 1명, 북마크 31편, 영화 후보 1,532편 (R1-18).

## R1-17. Frontend E2E 결과

내장 브라우저(Chromium)로 `http://localhost:3100`에 접속해 A의 실제 알림 UI(PR #27, main 병합본)와 R1 Web API를 연결해 확인했다. 테스트 전용 계정(`@example.test`)과 이 세션에서 생성한 비밀번호를 썼다. 비밀번호, 쿠키, 세션 값은 기록하지 않았다. 스크린샷은 저장소에 넣지 않았다.

테스트 데이터: 사용자 d(관심+좋아하는 아티스트), e(관심만), f(아티스트만), g(알림 23건, 포스터 없음). d/e/f의 관계 생성 시각은 테스트를 위해 12-10으로 당겼다. g의 알림 23건은 가짜 영화 ID(990001~990023)로 넣은 fixture이다.

| ID | 시나리오 | 결과 |
|---|---|---|
| E2E-01 | 로그인 후 알림 아이콘 표시 | Pass |
| E2E-02 | 배치 전 빈 상태 "새 알림이 없어요." | Pass |
| E2E-03 | 배치 후 새로고침 없이 배지 갱신 | Pass (polling 약 60초 후 "읽지 않은 알림 1개") |
| E2E-04 | 관심 사유만 (e) | Pass ("관심 영화가 개봉했어요.") |
| E2E-05 | 아티스트 사유만 (f) | Pass ("좋아하는 아티스트가 참여한 영화가 개봉했어요.") |
| E2E-06 | 두 사유 병합 (d) | Pass (메시지 1건, 포스터, "동공 · 오늘") |
| E2E-07 | 알림 클릭 → 상세 이동 | Pass (`/movies/1862693`) |
| E2E-08 | 개별 읽음 | Pass (PATCH 200, 배지 제거) |
| E2E-09 | 전체 읽음 (g) | Pass (200, 배지 제거) |
| E2E-10 | 새로고침 후 읽음 유지 | Pass (d, g) |
| E2E-11 | 페이지네이션 | Pass (20건 → "알림 더 보기" → 23건, 버튼 사라짐, 최신순) |
| E2E-12 | 포스터 없음 자리 표시자 | Pass (자리 표시자 20개, img 0개) |
| E2E-13 | 60초 polling | Pass (E2E-03과 같은 관찰) |
| E2E-14 | 사용자 간 격리 | Pass (e에게 d의 사유가 보이지 않음) |
| E2E-15 | 로그아웃 후 polling 중지 | Pass (70초 동안 요청 없음) |
| E2E-15 | 세션 만료(401) | **Fail (A 쪽)**: 패널에 "로그인이 필요해요." 표시, 그러나 배지 "1" 유지, 60초마다 401 요청 계속 (R1-21) |
| E2E-16 | Web 장애 → 오류·재시도 → 복구 | Pass (500 → "알림을 불러오지 못했어요" + 다시 시도 → Web 재기동 후 20건 정상) |

관찰: 로그인 API가 200을 돌려준 뒤 로그인 화면이 이동하지 않은 경우가 2번 있었다 (브라우저 창이 숨겨진 상태). 세 번째는 정상 이동했고 재현되지 않아 결함으로 판정하지 않았다.

## R1-18. 성능과 호출 수

성능 볼륨(`web-data-r1`), 실제 TMDB, workers 4.

| 실행 | 결과 | 시간 | 주요 통계 |
|---|---|---|---|
| 상한 없음(3000) | done | 80.6초 | 인물 26, 영화 1,532, 개봉일 조회 1,531, 개봉 1, 기존 알림 1 |
| 상한 400 run1 | incomplete | 19.6초 | `movies_capped 1131` |
| 상한 400 run2 (재기동 후) | incomplete | 23.8초 | `persons_resumed 1`, `movies_resumed 400` |
| 상한 400 run3 | incomplete | 18.6초 | |
| 상한 400 run4 | done | 16.2초 | 개봉일 조회 331 |

- 상한 400의 개봉일 조회 합계 400+400+400+331 = 1,531. 상한 없음과 같다. 같은 영화를 두 번 조회하지 않았다.
- 필모그래피 조회는 26+25+24+23 = 98회. 영화가 모두 해결되기 전까지 인물을 다시 읽기 때문이다 (상한 없음은 26회).
- 결과 알림은 상한 유무와 관계없이 같았고 중복 0, 진행 상태 행 0.

## R1-19. 기존 데이터 보존 확인

- 기존 `foglio`, `foglio-fgl09-r2` 컨테이너의 `StartedAt`과 `foglio_web-data`, `foglio-fgl09-r2_web-data` 볼륨의 `CreatedAt`이 작업 전 기록과 같다. 다른 프로젝트 컨테이너도 재시작하지 않았다.
- `foglio-fgl11_web-data-e2e`의 기존 사용자 3명과 기존 알림 a, b의 `created_at`, `read_at`이 R1 배치 뒤에도 같다.
- 볼륨 삭제, `docker compose down -v`, DB 초기화는 하지 않았다. 새 볼륨 `foglio-fgl11_web-data-r1`(성능·종료 검증용)만 만들었고 검수용으로 남겨 두었다.
- 실제 `.env`는 커밋하지 않았다.

## R1-20. 발견한 문제 및 해결 내용

| 문제 | 원인 | 해결 |
|---|---|---|
| 상한 초과 시 뒤쪽 후보에 도달하지 못함 | 앞쪽 N건만 반복 선택 | 진행 상태 행과 단계 분리 (R1-6) |
| 종료 중 저장 가능 | 정지 확인 없이 청크 결과 저장 | 정지 확인과 결과 폐기 (R1-8) |
| 스레드보다 client를 먼저 닫음 | `stop()` 결과와 무관하게 close | `stop()`이 True일 때만 close |
| 배치가 오래된 필모그래피 캐시 사용 | 공용 TTL 캐시 공유 | `ttl=0` 경로 (R1-10) |
| compose에서 알림 변수 미전달 | web environment에 없음 | 7개 추가 (R1-9) |
| 설정 오류 메시지에 다른 값 일부 노출 가능 | model_validator 오류가 입력 전체 repr 출력 | field_validator로 이동 (`77ff1ca`) |
| CAP-07 첫 작성 실패 | client가 500을 재시도해 성공 | 테스트를 3회 연속 500으로 수정 |

## R1-21. A 담당자 전달사항

- **세션 만료(401) 처리** — 재현: 로그인 후 세션이 서버에서 만료되거나 폐기되면, 다음 polling이 401을 받는다. 패널은 "로그인이 필요해요. 다시 로그인해 주세요."를 보여 주지만 배지는 마지막 미확인 수("1")를 계속 보여 주고, 60초마다 401 요청이 계속 나간다 (실측 401 3회).
  - 파일: `frontend/lib/api/useNotifications.ts`
  - 원인: `load()`의 `catch`가 `error`만 바꾸고 이전 `data`(미확인 수)를 유지한다. `setInterval`은 401에서도 멈추지 않는다.
  - 최소 수정안: `catch`에서 `isApiError(error) && error.status === 401`이면 `data`를 비우고 polling을 멈춘다 (예: `stoppedRef`를 두고 `refreshVisible`에서 확인, 또는 `/login`으로 이동). 최초 증적 21절의 "401을 받으면 polling을 멈춘다" 전달사항과 같다.
- 그 밖의 알림 UI 동작(빈 상태, 사유별 메시지, 병합, 읽음, 전체 읽음, 페이지네이션, 자리 표시자, 오류·재시도, 로그아웃 후 중지)은 실제 API와 일치했다.
- API 계약은 바뀌지 않았으므로 Frontend 타입 변경은 필요 없다.

## R1-22. Notion 반영 필요사항

Notion은 수정하지 않았다. 05, 07, 08은 이번에 실제로 열어 확인했다 (2026-12-10T11:34Z 기준 내용). 02, 03, 04, 10은 이번에 다시 열지 않았고, 최초 증적 2절에서 확인한 03, 04 내용을 기준으로 한다.

| 문서 | 반영 내용 |
|---|---|
| 02 기술스택 | 변경 없음. 내부 스케줄러 + SQLite lease + 프론트 polling 구조 유지 |
| 03 API 설계 | API 계약 변경 없음. 배치 예외 처리(외부 실패는 재시도, 체크포인트 미전진) 문구 추가 제안 |
| 04 DB 설계 | 스키마 변경 없음. `batch_state`의 진행 상태 행(`release_notifications:person:*`, `:movie:*`)과 완료 시 삭제 규칙 추가 필요 |
| 05 인프라 | 6절 "Web 단일 프로세스 스케줄러와 DB lease, KST 09:00"과 일치. `NOTIFICATION_*` 7개를 Web ConfigMap 대상에 추가 필요. 4절 grace 60초 제안과 `SHUTDOWN_WAIT` 8초의 관계(R1-8) 기록 필요 |
| 07 개발 규칙 | 4.2절 "DB 쓰기 트랜잭션 안에서 외부 API 호출 금지"를 지킴. FGL-11-B 상태를 "R1 반영, Codex 재검수 대기"로 갱신 필요 |
| 08 테스트 계획 | API-12(배치 재실행/부분 실패, 미처리 시 체크포인트 미전진)에 CAP/STOP 결과와 E2E-01~16 결과 기록 필요. UI-12는 E2E-15(401) Fail 1건 포함 |
| 10 개발 업데이트 | R1-21의 A 전달사항(401 처리) 추가 필요 |

## R1-23. 미완료 및 미검증 사항

- PR 생성, main 병합, CI 실행은 하지 않았다. Codex 재검수 후 진행한다.
- 스케줄러의 실제 09:00 KST 정각 실행은 관찰하지 않았다. 실행 hour를 바꾼 기동 실행과 단위 테스트로 확인했다.
- Kubernetes manifest가 저장소에 없어 `terminationGracePeriodSeconds`와 실제 Pod 종료는 검증하지 않았다 (EKS 미검증).
- 정지 후 진행 중이던 TMDB 호출은 재시도까지 포함해 최악의 경우 수십 초 이어질 수 있다. 이때 `stop()`은 False를 반환하고 client는 프로세스 종료에 맡긴다. 쓰기는 하지 않는다.
- 개봉했지만 알림 대상이 아닌 영화(현재 관계 없음)는 같은 대상 날짜를 재시도할 때마다 다시 조회된다. 창 안 개봉작 수로 제한된다.
- 실제 TMDB 장애는 인위적으로 만들지 않았다. Web 컨테이너 중지로 Frontend 오류 경로만 확인했다.
- E2E-15 세션 만료 처리 결함은 A 담당 영역이라 수정하지 않았다 (R1-21).
- 로그인 직후 화면 미이동 관찰 2건은 재현되지 않아 원인을 확인하지 못했다.
- Notion 02, 03, 04, 10은 이번에 다시 열지 않았다.

## R1-24. 커밋 SHA 및 push 결과

| 커밋 | 내용 |
|---|---|
| `f360efe` | merge: integrate latest main into FGL-11 notifications |
| `b86f494` | fix(notifications): propagate scheduler settings and refresh release data (FGL-11) |
| `91c71a6` | fix(notifications): bound batch progress and harden scheduler shutdown (FGL-11) |
| `77ff1ca` | fix(config): check notification_workers per field so errors show no secrets (FGL-11) |
| 이 문서 | docs(evidence): record FGL-11-B R1 verification results |

- push: `git push origin feat/FGL-11-notifications` (일반 push). 결과 SHA는 최종 보고에 기록한다.

---

# FGL-11-B-R2 — 알림 배치 최종 안정화

작업일: 2026-12-11 KST. R1 Codex 재검수에서 지적된 백엔드 경계 조건 3건만 수정했다. 위 R1 증적은 바꾸지 않았다. 이번 R2에서는 **전체 테스트를 실행하지 않았다.** R1의 Web 853, AI 219, Game 94 통과 기록은 R1 시점(`77ff1ca`) 결과이며 R2에서 다시 검증한 값이 아니다.

## R2-1. 작업 시작 기준 SHA

- 브랜치 `feat/FGL-11-notifications`, 시작 HEAD `eb270d2` (원격과 같음).
- origin/main `833d53d` (R1 통합 기준과 같음, `git rev-list --left-right --count origin/main...HEAD` → `0 7`). main 추가 통합은 필요 없었다.

## R2-2. 수정 방법

### R2-01 최초 미완료 배치의 날짜 범위

- 문제: 성공 체크포인트가 없으면 `start = target`이었다. 첫 실행이 미완료로 끝난 뒤 날짜가 바뀌면 전날이 창에서 빠졌다.
- 수정: 체크포인트가 없을 때의 창 시작일을 `batch_state`의 `release_notifications:pending_start` 행(`last_success_date` = 시작일)에 저장한다 (`_first_start`).
  - 첫 실행: 대상 날짜를 저장한다.
  - 이후 실행: 저장된 시작일부터 새 대상 날짜까지를 창으로 쓴다. 재시작 후에도 DB에서 복구된다.
  - 손으로 더 이른 날짜를 지정하면 시작일을 앞당기고, 이전 시작일 기준의 진행 상태 행을 같은 트랜잭션에서 지운다 (창이 넓어졌으므로 "창 안 개봉 없음" 판정을 재사용하지 않는다).
  - 쓰기는 lease 확인 뒤 `begin_immediate` 안에서만 한다.
- 진행 상태는 대상 날짜별로 남으므로(`last_success_date >= target`), 날짜가 바뀌면 이전 날짜의 진행 상태는 새 창에 재사용되지 않는다.
- 배치가 모두 끝난 실행에서만 체크포인트가 전진하고, 같은 트랜잭션에서 `pending_start`와 진행 상태 행이 지워진다 (기존 `release_lease(success_date)`의 접두사 삭제 규칙에 포함).
- 체크포인트가 이미 있으면 기존 정책(`[last, target]`)을 그대로 쓰고 `pending_start`를 만들지 않는다.
- 첫 실행 이전 날짜의 backfill은 하지 않는다. 조회 상한은 그대로다.

### R2-02 완료 처리된 아티스트의 신규 즐겨찾기

- 문제: 인물 진행 상태 행이 "이 대상 날짜에 처리 끝"만 뜻했다. 처리된 인물에 새 사용자가 즐겨찾기를 추가해도 다시 조회하지 않았다.
- 수정: 인물 진행 상태 행 이름에 그 인물의 현재 즐겨찾기 지문을 붙인다: `release_notifications:person:<id>:<fingerprint>`.
  - 지문 = 즐겨찾기 행의 `user_id|added_at`을 정렬해 SHA-256 앞 16자리. 실행 시작 시 관계를 읽을 때 계산한다. 로그에는 출력하지 않는다.
  - 다음 실행에서 지문이 같을 때만 완료로 본다. 사용자 추가, 삭제, 삭제 후 재등록(added_at 변경)이 있으면 지문이 달라져 그 인물만 다시 조회한다.
  - 관계가 그대로인 인물은 기존처럼 건너뛴다. 모든 인물을 매번 무효화하지 않으므로 R1의 상한 진행 보장이 유지된다.
  - 실행 중 관계가 바뀌면, 시작 시점 지문으로 저장된 행이 다음 실행에서 맞지 않아 다시 조회된다.
- 알림 생성 직전 현재 관계 재조회, 등록일(KST) ≤ 개봉일 규칙, lease 확인, UNIQUE + OR 병합, `created_at`/`read_at` 유지는 그대로다.
- 컬럼 의미는 바꾸지 않았다. `job_name`(Text PK)에 키를 넣고 `last_success_date`는 기존처럼 대상 날짜다. R1 형식(`person:<id>`)의 행은 지문이 없어 일치하지 않으므로 다시 조회된다 (안전한 방향).

### R2-03 종료 직전 진행 상태 및 체크포인트 보호

- `_process()`가 끝난 뒤 체크포인트 갱신 직전에 종료 요청을 다시 확인한다. 요청이 있으면 체크포인트 없이 lease만 해제하고 `incomplete`로 끝낸다.
- `mark_progress(..., stop)`: 트랜잭션을 시작하기 직전에 종료 요청을 확인하고, 요청이 있으면 아무것도 쓰지 않는다 (인물·영화 진행 상태 모두).
- 실행 시작 시 종료 요청이 이미 있으면 `pending_start`도 쓰지 않는다.
- 알림 저장은 R1처럼 영화마다 쓰기 직전(스냅샷 조회 후 포함) 종료 요청을 확인한다.
- 경합 경계: 종료 요청은 **각 쓰기 트랜잭션(`BEGIN IMMEDIATE`) 시작 직전**에 확인한다. 요청이 그 뒤에 들어오면 이미 시작한 짧은 트랜잭션(TMDB 호출 없음)은 원자적으로 commit되거나 오류 시 rollback된다. 그다음 쓰기는 시작하지 않는다.
- 이미 저장된 진행 상태는 지우지 않는다. 재시작하면 남은 대상만 이어서 처리한다.
- R1 정책(종료 대기 8초, 스레드 참조 유지, 중복 스레드 금지, 스레드 종료 전 client close 금지, TMDB timeout/재시도)은 바꾸지 않았다.

## R2-3. 변경 파일 목록

| 파일 | 변경 |
|---|---|
| `services/web/app/jobs/release_notifications.py` | `PENDING_START`, `_first_start`, 즐겨찾기 지문, `mark_progress(stop)`, `run()` 종료 확인 |
| `services/web/tests/test_batch_r2.py` | 신규 16개 테스트 |
| `services/web/tests/test_batch_r1.py` | `progress_rows` 헬퍼만 수정: `pending_start` 행은 진행 상태가 아니므로 제외. R1 테스트 본문과 판정은 그대로 |

## R2-4. 신규 회귀 테스트 (`tests/test_batch_r2.py`, 16개)

| 테스트 | 대응 ID |
|---|---|
| `test_date01_unfinished_first_run_resumes_on_the_same_day` | DATE-01 |
| `test_date02_date05_next_day_still_covers_the_unfinished_first_day` | DATE-02, DATE-05 |
| `test_date03_restart_recovers_the_unfinished_first_day` | DATE-03 |
| `test_date04_several_missed_days_after_an_unfinished_first_run` | DATE-04 |
| `test_date06_finished_run_clears_the_unfinished_window` | DATE-06 |
| `test_date07_runs_after_a_checkpoint_keep_their_window` | DATE-07 |
| `test_rel01_rel02_rel03_new_fan_of_a_resolved_artist_is_notified` | REL-01, 02, 03 |
| `test_rel04_removed_favorite_gets_nothing` | REL-04 |
| `test_rel05_re_registered_favorite_counts_from_its_new_date` | REL-05 |
| `test_rel06_unchanged_favorites_reuse_the_resolved_artist` | REL-06 |
| `test_rel07_new_artist_reason_merges_and_keeps_read_state` | REL-07 |
| `test_rel08_small_cap_still_reaches_every_new_fan` | REL-08 |
| `test_stop_r2_01_r2_06_stop_after_process_keeps_the_checkpoint` | STOP-R2-01, 06 |
| `test_stop_r2_02_r2_04_r2_05_stop_before_person_progress` | STOP-R2-02, 04, 05, 06 |
| `test_stop_r2_03_stop_before_movie_progress` | STOP-R2-03, 05 |
| `test_stop_r2_07_without_a_stop_request_the_run_finishes` | STOP-R2-07 |

- 시간은 FakeClock, TMDB는 fake 응답을 쓴다. 상한은 1~2건이다. 종료 시점은 `_process`/`mark_progress` 래퍼에서 Event를 세워 결정적으로 만든다. sleep은 없다.
- 결과: `pytest -q tests/test_batch_r2.py` → **16 passed** (2.77s, 3.35s, 4.58s로 3회 실행).

## R2-5. 기존 관련 회귀 테스트

```
pytest -q tests/test_batch_r1.py tests/test_batch_lease.py tests/test_notification_batch.py tests/test_notifications.py
```

- 결과: **114 passed** (11.56s).
- 헬퍼 수정 전 첫 실행에서는 R1 테스트 5개가 실패했다 (cap14 mid-lookup, stop02, stop04, stop11, filmography_failure). 모두 `progress_rows`가 새 `pending_start` 행을 진행 상태로 셌기 때문이다. 헬퍼에서 그 행만 제외한 뒤 통과했다. 테스트 판정은 바꾸지 않았다.

## R2-6. 수정 전 실패 재현

수정 파일을 스크래치 폴더에 복사해 두고, `release_notifications.py`만 `HEAD`(R1, `eb270d2`) 내용으로 되돌려 R2 테스트를 실행한 뒤 수정본으로 복원했다 (`cmp`로 동일 확인). 브랜치 reset은 하지 않았다.

- 결과: **9 failed, 7 passed**.

| 결함 | 수정 전 실패한 테스트 |
|---|---|
| 1. 최초 미완료 배치의 날짜 변경 | date02 (창 `('2026-12-11','2026-12-11')`), date03, date04 |
| 2. 완료된 아티스트의 신규 사용자 | rel01 (b의 알림 없음), rel07 (사유 병합 없음), rel08 |
| 3. 체크포인트 갱신 직전 종료 | stop_r2_01 (`done`이 됨), stop_r2_02 (인물 진행 상태 저장됨), stop_r2_03 (`done`이 됨) |

- 수정 전에도 통과한 7개(date01, date06, date07, rel04, rel05, rel06, stop_r2_07)는 기존 동작 보존 확인용이다.
- 참고: 처음 작성한 date07이 테스트 데이터 오류(창 안 개봉작만 있어 진행 상태 행이 생기지 않음)로 수정 전 코드에서도 실패했다. 창 밖 영화 2편을 추가해 고친 뒤 위 결과를 다시 측정했다.

## R2-7. Ruff

```
ruff check app/jobs/release_notifications.py tests/test_batch_r2.py tests/test_batch_r1.py
ruff format --check app/jobs/release_notifications.py tests/test_batch_r2.py tests/test_batch_r1.py
```

- `All checks passed!`, `3 files already formatted`.

## R2-8. DB 및 공개 API 계약

- 공개 API: **변경 없음**.
- DB 스키마: **변경 없음**. 새 테이블, 컬럼, Alembic revision 없음. revision 0001 그대로.
- `batch_state`에 생길 수 있는 행: `release_notifications`(체크포인트·lease, 기존), `release_notifications:pending_start`(신규, 첫 완료 전까지), `release_notifications:person:<id>:<fingerprint>`(R1 형식에서 지문 추가), `release_notifications:movie:<id>`(R1과 같음). 체크포인트 전진 시 함께 지워진다.

## R2-9. 미실행 검증 항목

R2 범위 제한에 따라 다음은 실행하지 않았다.

- 인자 없는 Web 전체 pytest, AI·Game 전체 pytest
- Frontend `npm ci`, lint, typecheck, build
- Docker 재빌드, 통합 검증, Health Check
- 실제 TMDB 호출, 실제 Bedrock·OpenAI 호출
- 브라우저 E2E (R1의 E2E-15 세션 만료 401 결함은 A 담당이며 미수정)

전체 회귀는 PR 생성 후 GitHub Actions 결과로 확인한다. Notion은 수정하지 않았다. 04 DB 설계에는 `pending_start` 행과 인물 지문 규칙을 추가 반영해야 한다.

## R2-10. 커밋 및 push

| 커밋 | 내용 |
|---|---|
| `912d1af` | fix(notifications): keep unfinished windows, new favorites and stop guards (FGL-11) |
| 이 문서 | docs(evidence): record FGL-11-B R2 targeted regression checks |

- 권장 커밋은 R2-01/02와 R2-03을 나누는 것이었다. 세 수정이 같은 함수(`run`, `_process`, `mark_progress`)에 겹쳐 있어 코드와 테스트를 커밋 1개로 묶었다.
- push: `git push origin feat/FGL-11-notifications` (일반 push). 결과는 최종 보고에 기록한다.
