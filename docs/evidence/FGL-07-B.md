# FGL-07-B — 관람·관심·별점·티켓 API 구현 증적

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현: Claude Code · 검토: ChatGPT/Codex (예정)
- 브랜치: `feat/FGL-07-records`
  - 기준: `main` `9a4a884` (UPD-005, PR #9~#12 squash 병합 후).
  - 작업 전 `git status`가 깨끗했고, `git fetch --prune` 후 `git pull --ff-only`로 main을 갱신했다.
  - 같은 이름의 브랜치는 없었다.
- 확인한 문서:
  - Notion: 03 API 상세 설계 §1·§5, 04 SQLite DB 및 ERD §4.3·§4.4·§7, 10 개발 업데이트 UPD-001~005.
  - 저장소: `AGENTS.md`.
  - 07 개발 규칙 §7.2는 지시서의 규칙(트랜잭션, 테스트, Git)을 기준으로 따랐다.

## 1. 구현 API

| Method | Path | 응답 | 오류 |
|---|---|---|---|
| GET | `/api/me/watched` | `WatchedPage` | 401, 409 온보딩, 422 |
| PUT | `/api/me/watched/{movie_id}` | 200 `MovieRecord` | 404, 502/503, 503 DB_BUSY |
| DELETE | `/api/me/watched/{movie_id}` | 204 | - |
| PUT | `/api/me/watched/{movie_id}/rating` | 200 `MovieRecord` | 409 WATCH_REQUIRED, 422 |
| DELETE | `/api/me/watched/{movie_id}/rating` | 204 | - |
| GET | `/api/me/watchlist` | `Page<WatchlistItem>` | 400, 422, 502/503 (my_ott 전체 실패) |
| PUT | `/api/me/watchlist/{movie_id}` | 200 `MovieRecord` | 409 ALREADY_WATCHED, 404, 502/503 |
| DELETE | `/api/me/watchlist/{movie_id}` | 204 | - |

공통:

- 기존 `OnboardedUser`(세션과 온보딩), `DbSession`, CSRF 미들웨어, 공통 오류 형식, `Cache-Control: no-store`를 그대로 쓴다.
- `movie_id`는 기존 `MovieId` 규칙(1~2³¹-1)을 따른다.
- 사용자 ID는 세션에서만 얻는다.

DTO (`app/schemas/records.py`, 03 §5 그대로):

| DTO | 필드 |
|---|---|
| `MovieRecord` | movie_id, watched, bookmarked, ticket_id, ticket_number(6자리 이상 문자열), watched_date(KST), personal_rating |
| `WatchedItem` | movie(MovieSummary), record, runtime_minutes, directors, primary_genre_id, primary_genre_name_en |
| `WatchedPage` | Page + collection_total |
| `WatchlistItem` | movie, bookmarked_at, providers, providers_status |

정렬:

| 대상 | 정렬 | 기준 |
|---|---|---|
| 관람 | recent (기본) | 관람일↓ → 관람 시각↓ → 영화 ID |
| | oldest | 관람일↑ → 관람 시각↑ → 영화 ID |
| | personal_rating | 개인 별점↓ (없으면 마지막) → 최근 관람 → 영화 ID |
| | tmdb_rating | TMDB 평점↓ (투표 0건은 마지막) → 최근 관람 → 영화 ID |
| 관심 | recent (기본) | 등록 시각↓ |
| | title | 제목 (SQLite 유니코드 순서, 가나다 순) |
| | rating | TMDB 평점↓ (투표 0건은 마지막) → 등록 시각↓ |
| | release_desc | 개봉일↓ (없으면 마지막) |

- 관심 목록의 모든 정렬은 마지막에 영화 ID로 동점을 정한다.
- 관심 목록의 `scope`와 `provider_codes` 검증은 FGL-05 `flatrate_ids`, `parse_csv_codes`를 재사용한다.

## 2. 변경 파일

| 파일 | 내용 |
|---|---|
| `services/web/app/api/records.py` (신규) | 라우터 8개 |
| `services/web/app/schemas/records.py` (신규) | DTO, `RatingPut`(엄격한 숫자와 0.5 단위 검증) |
| `services/web/app/services/records.py` (신규) | 쓰기 트랜잭션, 목록 조회, 내 OTT 필터 |
| `services/web/app/services/snapshots.py` | `write_movie_snapshot()` 분리. 호출자의 트랜잭션 안에서 쓰고, 커밋은 호출자가 한다. 기존 `store_movie_snapshot()`은 이를 감싸며 동작이 같다 |
| `services/web/app/services/movies.py` | 영화 상세의 OTT 목록 조립을 `availability()`, `subscribed_codes()`로 분리해 관심 목록에서 재사용. 상세 응답은 그대로다 |
| `services/web/app/main.py` | 라우터 등록 |
| `services/web/tests/test_records.py` (신규) | 54개 |

- DB 스키마, migration 0001, 의존성, 설정, Frontend, AI, Game, Terraform은 변경하지 않았다.
- 별도의 tickets, ratings, watchlist 테이블은 없다. 모두 `user_movie_records` 한 행이다.

## 3. 트랜잭션 및 동시성 처리

공통 원칙:

- TMDB 호출은 DB 쓰기 잠금 밖에서 끝낸다.
- 쓰기는 FGL-04-R1의 `begin_immediate()` 한 번으로 시작한다. 엔진 begin 이벤트에서 `BEGIN IMMEDIATE`를 한 번만 실행하고, 중첩 BEGIN은 없다.
- 잠금을 얻은 뒤 사용자 행과 기록 행을 다시 읽는다 (`populate_existing`).
- 예외가 나면 요청 세션의 `get_session()`이 전체를 rollback한다.
- busy_timeout 5초에 재시도 2회, 그래도 실패하면 503 `DB_BUSY`다 (기존 계약과 같다).

관람 등록 (`put_watched`):

1. 기존 기록을 읽는다. 이미 watched면 그대로 반환하고 TMDB를 호출하지 않는다.
2. `fetch_movie_snapshot()`으로 영화, 크레딧, KR 개봉 정보를 가져온다. 잠금 밖이다.
   - 없는 영화와 성인 영화는 404다.
   - TMDB 장애인데 영화 스냅샷이 이미 DB에 있으면, 기존 스냅샷을 그대로 두고 진행한다.
   - 스냅샷이 없으면 502/503이다.
3. `BEGIN IMMEDIATE` 후 사용자와 기록을 다시 확인한다. 그사이 다른 요청이 관람 처리했으면 그 기록을 반환한다.
4. 스냅샷을 upsert한다: movies, people, movie_genres, 감독과 배우 10명의 movie_credits.
5. `users.next_ticket_no`를 읽고 1 증가시킨다. 쓰기 잠금 안이라 원자적이다.
6. UUID4 티켓을 만들고, 새 행을 넣거나 bookmarked 행을 watched로 전환한다 (`bookmarked_at=NULL`).
7. 한 번 커밋한다. 중간에 실패하면 스냅샷, 번호 증가, 기록이 모두 롤백된다.

다른 쓰기:

| 작업 | 처리 |
|---|---|
| 관람 해제 | `status='watched'` 조건 DELETE. 티켓과 별점이 함께 사라진다. 관심은 복원하지 않고, 번호는 재사용하지 않는다 |
| 별점 등록 | `status='watched'` 조건의 원자적 UPDATE. 영향받은 행이 0개면 rollback 후 409 `WATCH_REQUIRED` |
| 별점 삭제 | 같은 조건으로 NULL을 쓴다. 행이 없어도 204 |
| 관심 등록 | 잠금 밖에서 스냅샷을 가져오고, 잠금 안에서 다시 확인한다. watched면 409, bookmarked면 처음 `bookmarked_at`을 유지, 없으면 INSERT |

- 관심과 관람이 공존할 수 없는 것은 PK(user_id, movie_id)와 상태 CHECK가 보장한다.
- 같은 영화에 동시에 들어온 요청은 쓰기 잠금으로 직렬화된다.

검증 (자동화 테스트, 같은 파일 DB에 실제 스레드 동시 요청):

| 상황 | 결과 |
|---|---|
| 같은 사용자, 다른 영화 8편 동시 등록 | 번호 1~8, UUID 8개 모두 다름, `next_ticket_no=9` |
| 같은 영화 8번 동시 등록 | 티켓 1장 |
| 두 사용자 × 4편 동시 등록 | 사용자마다 1~4 |
| 관람과 관심 동시 요청 (5회) | 항상 watched 1행, 티켓 1장 |
| 관람 해제와 별점 동시 요청 (5회) | 결과는 [200, 204](별점 먼저) 또는 [204, 409](해제 먼저)이고, 행은 남지 않음 |
| 트랜잭션 중간 실패 (`kst_today` 예외 주입) | 번호 증가, 기록, 스냅샷 모두 롤백. 재시도하면 000001 |

## 4. 실제 실행 테스트 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
65 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
483 passed in 75.09s (0:01:15)
$ .venv/Scripts/python -m pytest -q        # 2회차
483 passed in 82.50s (0:01:22)
```

- 기존 429개는 모두 통과했다. 신규는 `tests/test_records.py` 54개다.
- 모두 가짜 TMDB 전송 계층만 써서 토큰 없이 실행된다.

지시서 16절 항목별 테스트:

| 영역 | 항목 | 테스트 |
|---|---|---|
| 관람·티켓 | 최초 등록 (스냅샷: 장르 순서, 감독 1, 배우 10, 포스터, 러닝타임) | `test_first_watch_issues_a_ticket_and_stores_the_snapshot` |
| | KST 날짜 경계 (14:59:59Z / 15:00:00Z) | `test_watched_date_is_the_kst_calendar_day` |
| | 재등록 시 티켓·날짜·별점 유지, TMDB 미호출 | `test_repeat_put_keeps_ticket_date_and_rating` |
| | 사용자별 번호, 6자리 이상 (1234567 잘림 없음) | `test_ticket_numbers_are_per_user_and_never_truncated` |
| | 다른 영화 동시 등록, 같은 영화 동시 등록, 사용자 간 동시 등록 | `test_concurrent_*` 3개 |
| | 해제 후 재등록 시 새 번호·UUID, 미평가, 반복 DELETE 204 | `test_unwatch_then_rewatch_issues_a_new_ticket` |
| | 관심에서 관람 전환, 해제 후 관심 미복원 | `test_bookmark_becomes_watched_and_is_not_restored` |
| | 중간 실패 롤백 | `test_failure_inside_the_transaction_rolls_everything_back` |
| | TMDB 장애 중 조회·재등록 멱등, 저장된 스냅샷으로 등록, 미저장 영화 503 | `test_tmdb_outage_keeps_records_and_idempotency` |
| | 없는 영화·성인 영화 404 | `test_unknown_and_adult_movies_are_not_found` |
| 별점 | 10개 값 | `test_every_half_star_value[1..10]` |
| | 정수 입력, 수정, 삭제, 반복 삭제 | `test_integer_rating_update_and_delete` |
| | 문자열, bool, null, 0, 5.5, 4.7, -1, 0.25, 10, 누락, 추가 필드, 배열 → 422 | `test_invalid_ratings_are_422` (13) |
| | NaN, Infinity → 422 | `test_non_finite_rating_is_422` |
| | 미관람·관심 상태 409 | `test_rating_requires_a_watched_movie` |
| | 해제와 별점 동시 요청 | `test_concurrent_unwatch_and_rating_stay_consistent` |
| 관심 | 등록, 중복 PUT, 최초 시각 유지, 반복 DELETE | `test_bookmark_is_idempotent_and_keeps_its_first_time` |
| | 관람작 409, 관심 DELETE가 티켓에 영향 없음 | `test_watchlist_rejects_watched_movies_and_leaves_tickets_alone` |
| | 관심과 관람 동시 요청 | `test_concurrent_bookmark_and_watch_end_watched_with_one_ticket` |
| | 내 OTT 정액제, 사용자 격리, 미구독 OTT 400 | `test_watchlist_my_ott_is_flatrate_on_the_users_subscriptions` |
| | 제공처 부분·전체 장애, scope=all은 `unavailable` | `test_watchlist_provider_failures` |
| | 구독 없음이면 빈 결과, TMDB 미호출 | `test_watchlist_my_ott_without_subscriptions_is_empty` |
| 조회·권한 | 관람 정렬 4종 (평점 누락 마지막, 동점 최근순) | `test_watched_sorts` |
| | WatchedItem 형태 | `test_watched_item_shape` |
| | 관심 정렬 4종 | `test_watchlist_sorts` |
| | 페이지네이션, `collection_total` | `test_paging_and_collection_total` |
| | 빈 목록, 잘못된 쿼리 | `test_empty_lists`, `test_invalid_list_queries` |
| | 사용자 A/B 격리 | `test_users_cannot_see_or_change_each_others_records` |
| | 401, 온보딩 409, CSRF 403, 415, 잘못된 ID 422 | `test_auth_onboarding_and_csrf` |
| | 상세·홈(popular, classics 제외)·아카이브 일치 | `test_detail_home_and_lists_show_the_same_record` |

## 5. Docker 및 실제 TMDB 검증

```
$ docker compose build web && docker compose up -d web        # Built, Started
uid=10001(app) gid=999(app) groups=999(app)
live {"status":"ok"} 200
ready {"status":"ok","database":"ok","migration":"ok"} 200
$ docker compose exec web alembic current / heads
0001 (head) / 0001 (head)
```

DB 보존 (`foglio_web-data` 볼륨 유지, 삭제·초기화 없음):

- 재빌드 전후 동일: users 13, sessions 17, user_providers 17, 해시 `cf501a9e1ba8af48` / `b14825e00395befb`.
- 검증 흐름 후 기존 행만 계산: 사용자 13명, 구독 17건이 같은 해시이고, 기존 기록 1건도 유지됐다.
- `PRAGMA integrity_check` ok, `foreign_key_check` 0건, 중복 ticket_id 0건.

실제 TMDB 흐름 (기존 루트 `.env` 토큰 사용, 값은 출력하지 않음):

- 사용자 D: netflix, SF. 사용자 E: disney_plus, 애니메이션. 둘 다 API로 가입하고 온보딩했다.

| 단계 | 결과 |
|---|---|
| 1. 상세 인터스텔라 | 200, watched/bookmarked false |
| 2. 관심 등록, 반복 | 200 bookmarked, 같은 응답 |
| 3. 관심 목록 | OTT netflix flatrate(`subscribed=true`)와 wavve flatrate, `providers_status=available`. my_ott는 인터스텔라 |
| 4. 관람 등록 | 관심에서 전환. `000001`, 관람일 `2026-12-10`, `bookmarked=false`. 반복하면 같은 티켓 |
| 4c. 관람작 관심 등록 | 409 `ALREADY_WATCHED` |
| 5. 별점 4.5 | 200. `"4.5"` 문자열은 422, 미관람 인셉션은 409 `WATCH_REQUIRED` |
| 6. 상세 | watched true, personal_rating 4.5 (관람 목록과 같은 값) |
| 7. 인셉션, 다크 나이트 관람 | `000002`, `000003`. 다크 나이트 별점 5 |
| 8. 관람 목록 정렬 4종 | 아래 표 |
| 8b. page_size 1, 2페이지 | 인셉션, has_next true, total_pages 3 |
| 8c. 항목 | 인셉션 runtime 148, primary_genre 28/Action, 감독 크리스토퍼 놀란, 공식 poster URL |
| 9. 관람 해제, 반복 | 204, 204. 상세 watched/bookmarked false, 별점 null (관심 미복원) |
| 10. 재등록 | 새 UUID, `000004`, 미평가 |
| 11. 사용자 E 동시 요청 11개 | 다른 영화 5편 + 같은 영화 6회. 모두 200, 번호 1~6 중복 없음, 같은 영화는 티켓 1장(`000004`), `collection_total=6` |
| 재시작 | `docker compose restart web` 후 D, E의 관람 목록 record가 재시작 전과 같다. D `next_ticket_no=5`, E `=7` |

8단계 정렬 결과:

| 정렬 | 순서 |
|---|---|
| recent | 다크 나이트 → 인셉션 → 인터스텔라 |
| oldest | 그 반대 |
| personal_rating | 다크 나이트(5.0) → 인터스텔라(4.5) → 인셉션(없음) |
| tmdb_rating | 다크 나이트(4.3) → 인터스텔라(4.3) → 인셉션(4.2) |

- 스냅샷: 인터스텔라, 인셉션, 다크 나이트 모두 장르 3, 감독 1, 배우 10, poster_path가 있다.
- 로그 80줄 검사: 토큰 0건, 이번 흐름의 비밀번호·OTP·proof 0건, `traceback|authorization|bearer|foglio_session=|email_proof` 0건, warning·error 0건.

## 6. 설계 계약과 구현 차이 및 구현 기준

| 항목 | 구현 | 근거 / 영향 |
|---|---|---|
| `year`, `q` 필터 (03 §5, P1) | **미구현**. 쿼리를 받지 않고, `collection_total`은 항상 `total`과 같다 | 지시서 12절 "P1, 구현 여부 명시". 의미(관람 연도와 개봉 연도)를 정한 뒤 추가하면 된다 |
| 관람 등록 시 TMDB 장애 | 영화 스냅샷이 DB에 이미 있으면 기존 스냅샷으로 등록한다. 없으면 502/503 | 04 §4.3 "실패 시 기존 스냅샷 보존". 처음 보는 영화는 ID를 검증할 수 없다 |
| 스냅샷 완전성 | 상세, 크레딧, release_dates가 모두 성공해야 저장한다 (FGL-05와 같음). release_dates만 실패해도 새 영화 등록은 503 | 부분 응답으로 기존 값을 덮지 않는다. 등록 가능성은 조금 낮아진다 (후속 검토) |
| 관심 등록 스냅샷 | 처음 관심 등록할 때도 스냅샷을 확보한다 (지시서 11절) | 관심 목록이 TMDB 없이 표시된다 |
| 다른 사용자 리소스 | 기록 키가 (세션 사용자, 영화)라서 타인의 기록을 가리킬 수 없다. 타인이 본 영화에 DELETE하면 자기 행이 없으니 204, 별점은 409 | 03 §1 "타인 리소스 404"는 ID 기반 리소스 기준이다. 여기서는 404를 쓸 대상이 없다 |
| 별점 0 | 422 | 지시서 10절 (허용 0.5~5.0). 03 §5 "별점 0은 미평가 아님; null만 미평가"는 0을 저장하라는 뜻이 아니라고 해석했다 |
| 422 메시지 | 0.5 단위 위반은 `0.5 단위의 0.5~5.0만 가능합니다.`. 자료형 오류는 Pydantic 기본 문구(영문, 예: `Input should be a valid number`) | 기존 공통 오류 변환 방식과 같다 |
| 시각 형식 | DB `watched_at`, `bookmarked_at`은 마이크로초 UTC다. API `bookmarked_at`은 초 단위(`2026-12-10T02:37:36Z`, `clock.to_api`) | 기존 `created_at`과 같다 |
| 관심 my_ott | 관심 작품 전체의 KR flatrate를 확인한다 (작품별 1시간 캐시, 동시 8) | 관심 목록이 수백 편으로 커지면 확인 범위를 나눠야 한다 (`ponytail:` 주석) |
| 관심 목록 OTT | 현재 페이지 항목만 TMDB watch/providers로 조회한다. 실패한 항목은 `providers_status=unavailable`이고 목록은 200 | 03 §3 Metadata status |
| TMDB 장애 중 목록 이미지 | `/configuration` 실패 시 기본 이미지 주소를 쓴다 (기존 로직). 장애 중에도 관람 목록은 200 | 장애 중 응답은 `/configuration` 재시도 시간만큼 느려질 수 있다 (실측하지 않음) |

## 7. 기존 기능과의 연동

- 개인 필드는 모두 같은 `user_movie_records` 행에서 읽는다:
  - 영화 상세, 목록, 홈, 필모그래피의 `watched`, `bookmarked`, `personal_rating` (`personal_fields`).
  - 홈 classics와 taste의 관람작 제외 (`watched_ids`).
  - taste의 별점 시드 (`rating_half >= 8`).
- 확인: `test_detail_home_and_lists_show_the_same_record` 테스트와 5절 실측(상세와 목록의 별점 4.5가 같았다).
- 사용자별 응답은 공용 TMDB 캐시에 넣지 않는다. 캐시에는 TMDB 원본(스냅샷 조회, watch/providers)만 들어간다.

## 8. A 담당자 전달 사항

- 엔드포인트와 DTO는 03 §5와 같다.
- 응답 코드:
  - PUT은 200 `MovieRecord`, DELETE는 항상 204(반복 가능).
  - 별점 입력은 JSON 숫자만 받는다. 문자열이나 bool은 422다.
  - 409 `WATCH_REQUIRED`(미관람 별점), 409 `ALREADY_WATCHED`(관람작 관심 등록).
  - 처음 보는 영화를 TMDB 장애 중에 등록하면 503 `UPSTREAM_UNAVAILABLE`이다.
- 티켓:
  - `ticket_number`는 문자열이다 (`"000032"`, 7자리 이상도 그대로).
  - `watched_date`는 KST 날짜다.
  - 관람 해제 후 재등록하면 번호와 UUID가 새로 나오고 별점은 초기화된다.
- 아카이브와 컬렉션 모두 `GET /api/me/watched`를 쓴다. 아카이브는 `sort=recent`다.
- `collection_total`은 필터 전 전체 관람 수다. `year`, `q`는 아직 없다 (P1).
- 관심 목록:
  - `scope=my_ott&provider_codes=` 규칙은 영화 탐색과 같다.
  - 일부 OTT 조회가 실패하면 `truncated=true`, `total=null`이다.
  - 항목별 `providers_status`(available, empty, unavailable)를 표시해야 한다.
- 성공 후 다시 불러올 화면: 상세, 홈, 관심, 컬렉션, 아카이브, 리포트(03 §5).
- 첫 관람·관심 등록은 TMDB 스냅샷 때문에 약 0.6~0.8초가 걸렸다 (실측: 인셉션 0.82초, 다크 나이트 0.57초). 반복 등록, 별점, 해제는 약 0.01~0.05초다.

## 9. 미완료 및 미검증 사항

- `year`, `q` 필터: P1, 미구현.
- Frontend 연동 E2E: 미실행 (A 작업, UPD-001~003 병행).
- 계정 삭제 시 CASCADE: 기능 범위 밖이라 미검증.
- 관심 my_ott는 수백 편 규모에서의 성능을 측정하지 않았다.
- TMDB 장애 중 목록 응답 지연: 실측하지 않았다 (자동화 테스트로 200만 확인).
- 6절의 구현 기준(장애 중 기존 스냅샷 사용, 별점 0 거부, 422 문구)은 팀 확인 후 Notion 03에 반영해야 한다. 이번 작업에서 Notion은 수정하지 않았다.
- 검증 데이터: 사용자 D, E와 관람 9건, 영화 스냅샷 8편이 개발 Docker DB에 남아 있다. 삭제하지 않았다.
- PR 생성, main 병합: 하지 않았다 (ChatGPT 검토 단계에서 진행). FGL-08-B는 시작하지 않았다.

## 10. 커밋 SHA와 원격 push 결과

| 항목 | 값 |
|---|---|
| 구현 커밋 | `5cd1db9` `feat(records): implement watched, watchlist, ratings and tickets (FGL-07)` |
| 부모 | `9a4a884` (main) |
| push | `git push -u origin feat/FGL-07-records` → `* [new branch] feat/FGL-07-records -> feat/FGL-07-records` (일반 push, force 없음) |
| 커밋 전 점검 | `git diff --cached --check` 통과. DB, `.env`, 로그, 쿠키 파일 미포함. 토큰 형태 문자열 0건 |

- 이 SHA 기록은 별도 증적 커밋으로 추가했다 (FGL-06과 같은 방식).
- main push, 병합, PR 생성은 하지 않았다.
