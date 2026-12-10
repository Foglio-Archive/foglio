# FGL-06-B — 홈 콘텐츠 및 탐색 API 구현 증적

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현: Claude Code · 독립 검수: Codex (예정)
- 브랜치: `feat/FGL-06-home`
  - 기준: `origin/feat/FGL-05-tmdb` `208eff3`. 작업 전 `git status`가 깨끗했고, `git fetch` 후 원격 커밋이 예상과 같았다.
  - 같은 이름의 로컬·원격 브랜치는 없었다.
- 선행 PR #9, #10, #11은 병합하지 않았다 (병합을 기다리지 않고 진행).
- 확인한 문서:
  - Notion: 03 API 상세 설계 v1.3 §1·§3·§4.1·§11·"FGL-05-B 구현 확정", 01 피그마 와이어프레임 WF-04·WF-04A~G, 07 개발 규칙 FGL-06-B.
  - 저장소: `AGENTS.md`, `docs/evidence/FGL-05-B.md`.
  - Notion "10. 개발 업데이트"의 UPD-002 항목은 03 문서의 "FGL-05-B 구현 확정" 절과 같은 내용으로 확인했다.

## 1. 구현 기능 및 API

| Method | Path | 인증 | 응답 |
|---|---|---|---|
| GET | `/api/home/sections/{section}` | 로그인 + 온보딩 (`OnboardedUser`) | `SectionPage` |

- `section`은 다음 10종이다: `popular`, `my_ott`, `trending`, `taste`, `now_playing`, `upcoming`, `artists`, `genres`, `classics`, `curation`.
- 쿼리:

| 파라미터 | 값 | 사용하는 섹션 |
|---|---|---|
| `page` | 1~10000 | 전체 |
| `page_size` | 1~50, 기본 20 | 전체 |
| `period` | `day` / `week`, 기본 `day` | trending만 |
| `provider_codes` | 쉼표 구분 | my_ott만 |
| `genre_id` | 양의 정수 | genres만, 필수 |
| `theme_id` | `lingering` / `space` / `visual` | curation만, 필수 |

- 홈 더보기는 같은 엔드포인트를 같은 조건으로 다시 호출한다. 별도 구현은 없다.
- 응답은 `Cache-Control: no-store`다 (기존 공통 미들웨어).
- `SectionPage`:
  - 기존 Page 필드(`items`, `page`, `page_size`, `total`, `total_pages`, `has_next`, `truncated`)에 `section`과 `state`를 더했다.
  - `items`의 각 항목은 `MovieSummary`에 `rank`, `reason`, `kr_release_date`, `related_artists`를 더한 것이다. 해당 섹션이 쓰지 않는 필드는 `null`이다.
- `state`:

| 값 | 조건 |
|---|---|
| `no_subscriptions` | my_ott에서 구독이 없거나 검증된 매핑이 있는 구독이 없을 때 |
| `no_preferences` | taste에서 선호 장르와 높은 개인 별점이 모두 없을 때, artists에서 즐겨찾기 인물이 없을 때 |
| `empty` | 정상 조회했지만 결과가 없을 때 (`total=0`, 또는 1페이지가 비었을 때) |
| `normal` | 그 외 |

## 2. 변경 파일

| 파일 | 내용 |
|---|---|
| `services/web/app/api/home.py` (신규) | 라우터. 기존 `PageNo`, `PageSize` 검증을 재사용한다 |
| `services/web/app/schemas/home.py` (신규) | `SectionName`, `SectionState`, `SectionItem`, `SectionPage` |
| `services/web/app/services/home.py` (신규) | 10개 섹션, 쿼리 조합 검증, 응답 조립 |
| `services/web/app/services/movies.py` | `unique_movies`(성인 영화·중복 ID 제거), `scan_pages`(1페이지 후 나머지를 병렬 조회), `verified_ott_movies`(내 OTT 점진 검증). `upstream_page`가 같은 페이지 안의 중복 ID를 제거한다 |
| `services/web/app/core/cache.py` | `get_or_load` single-flight (동시에 들어온 같은 요청의 중복 upstream 호출 제거) |
| `services/web/app/core/clock.py` | `KST`, `kst_today()` |
| `services/web/app/main.py` | home 라우터 등록 |
| `services/web/tests/test_home.py` (신규) | 63개 |
| `services/web/tests/test_tmdb_client.py` | single-flight 2개 추가 |

- 의존성, 설정, `.env.example`, `compose.yaml`, 스키마, migration 0001은 변경하지 않았다.
- Frontend, AI, Game, Terraform도 변경하지 않았다.

선행 작업(FGL-05) 코드에 대한 영향:

- `upstream_page`의 중복 ID 제거는 `/api/movies`(discover)와 `/similar`에도 적용된다. 같은 페이지 안에서 반복된 ID만 빠진다.
- single-flight는 모든 TMDB 호출에 적용된다. 실패 시에는 대기하던 요청이 각자 다시 호출하고, 오류는 캐시하지 않는다 (기존 정책과 같다).
- `/api/movies?scope=my_ott`의 알고리즘은 바꾸지 않았다.
- FGL-05 테스트 284개가 모두 통과했다 (5장).

## 3. 섹션별 데이터 소스와 선정 조건

공통 TMDB 파라미터: `language=ko-KR`, `region=KR`(지원하는 엔드포인트), `include_adult=false`(discover). 성인 영화와 중복 영화 ID는 제외한다.

| 섹션 | TMDB 호출 | 선정·정렬 | 페이지네이션 |
|---|---|---|---|
| popular | `/movie/popular` | TMDB 순서 | TMDB 페이지 매핑. 10,000건 초과면 `truncated=true`, `total=null` |
| now_playing | `/movie/now_playing` (region=KR) | TMDB 순서 | 같음 |
| genres | `/discover/movie` `with_genres={genre_id}`, popularity.desc | 장르는 DB 카탈로그 19개만 허용 | 같음 |
| curation | `/discover/movie` + 서버 고정 규칙 (아래 표) | popularity.desc. `reason`에 규칙을 표시 | 같음 |
| trending | `/trending/movie/{day\|week}` 1페이지 | TMDB 순서 상위 10개. `rank` 1~10 | 10개 목록 안에서 페이지 (`total`은 최대 10) |
| my_ott | `/discover/movie` (구독 provider OR, KR, flatrate) + 작품별 `/movie/{id}/watch/providers` | KR flatrate가 확인된 작품만. TMDB popularity 순서 | 6장 |
| upcoming | `/movie/upcoming` (region=KR) 최대 5페이지 + 작품별 `/movie/{id}/release_dates` | KR type 3 날짜가 오늘(KST) 이후인 작품. `kr_release_date` 오름차순, 같으면 ID 순 | 후보 목록 안에서 페이지 |
| classics | `/movie/top_rated` 최대 5페이지 | 사용자 관람작 제외. TMDB 평점 내림차순, 투표 수 내림차순, ID 순 | 후보 목록 안에서. 5페이지 제한이면 `truncated=true` |
| taste | `/movie/{seed}/recommendations` + `/discover/movie`(선호 장르 OR, `vote_count.gte=20`) | 출처를 번갈아 섞고 중복 제거, 관람작 제외, `reason` 제공 | 후보 목록 안에서 |
| artists | 즐겨찾기 인물별 `/person/{id}/movie_credits` | 감독(job=Director)·배우 참여작만. 영화 ID로 병합, `related_artists` 제공. popularity 내림차순, ID 순 | 후보 목록 안에서 |

curation 서버 고정 규칙 (사용자 입력은 TMDB 쿼리로 넘기지 않고, 허용된 `theme_id` 3개만 쓴다):

| theme_id | 화면 | discover 조건 | reason |
|---|---|---|---|
| lingering | 여운이 오래 남는 영화 | `with_genres=18`, `vote_average.gte=7.5`, `vote_count.gte=1000` | `드라마 · TMDB 평점 7.5/10 이상 · 투표 1,000건 이상` |
| space | 우주로 떠나는 영화 | `with_keywords=9882\|3801\|14626` (space, space travel, astronaut. 실응답 `/keyword/9882` 등으로 확인), `vote_count.gte=200` | `TMDB 키워드 space · space travel · astronaut` |
| visual | 영상미에 빠져드는 순간 | `with_genres=14\|16\|12`, `vote_average.gte=7.5`, `vote_count.gte=1000` | `판타지 · 애니메이션 · 모험 · TMDB 평점 7.5/10 이상 · 투표 1,000건 이상` |

- `reason`은 선정 규칙 자체를 적는다. "여운", "영상미" 같은 작품 특성을 사실처럼 쓰지 않는다. Bedrock은 호출하지 않는다.

taste 세부 규칙:

- 시드: 관람 완료이면서 개인 별점 4.0 이상(`rating_half >= 8`)인 작품. 별점 내림차순, 최근 관람 순, ID 순으로 최대 3편이다. 각 시드의 recommendations 1페이지를 쓴다.
- 선호 장르: `user_genres`를 OR로 discover한다. 페이지 수는 5에서 시드 수를 뺀 만큼이다 (복합 개인화 필터 5페이지 상한 유지).
- 순서: 시드1, 시드2, …, 장르 목록을 한 건씩 번갈아 넣는다. 먼저 나온 출처의 `reason`을 유지한다.
- `reason`: `높게 평가한 영화: {제목}` 또는 `선호 장르: {일치 장르 한글명}`.
- 시드가 TMDB에서 404이면 추천 없음으로 처리한다 (장애 아님).
- 이 섹션은 FGL-09/10의 AI 추천과 무관한 규칙 기반 섹션이다.

## 4. 확정 계약과 미확정 정책

확정 (03 v1.3 그대로): 엔드포인트, 쿼리 6종, section 10종, SectionPage 추가 필드와 state 4종, 섹션별 TMDB 호출, trending 상위 10 고정과 rank, 관람작 제외(taste, classics), 더보기는 같은 API 재호출.

미확정이라 구현 기준을 정한 것 (A와 설계 담당자 확인 필요):

| 항목 | 구현 기준 | 근거 |
|---|---|---|
| trending `period` 기본값 | `day` | Figma "오늘/이번 주"에서 오늘이 먼저 |
| 알 수 없는 section | 422 `VALIDATION_ERROR` (path Literal) | 기존 enum 검증과 같은 방식 |
| 다른 섹션 전용 쿼리 지정 (예: popular + period) | 400 `INVALID_QUERY` | "유효하지 않은 조합을 조용히 무시하지 않는다" |
| genres에 `genre_id` 없음, curation에 `theme_id` 없음 | 400 `INVALID_QUERY` | 03은 "genre_id 지정 시"라고만 쓴다. 장르 목록은 catalog 담당 |
| 쿼리 형식 오류(비정수, 범위 밖 page_size, 허용 밖 period·theme) | 422 `VALIDATION_ERROR` | 기존 `/api/movies`와 같은 기준 |
| 카탈로그에 없는 장르, 구독하지 않은 OTT | 400 `INVALID_QUERY` | 기존 `/api/movies`와 같은 기준 |
| "높은 개인 별점" | 4.0 이상, 시드 최대 3편 | 03·01에 수치 없음 |
| taste 정렬 | 출처를 번갈아 섞음 | 03·01에 규칙 없음 |
| curation 규칙 | 3장 표 | 01은 "규칙 기반 장르/키워드"라고만 쓴다 |
| artists 순서와 범위 | 감독·배우만, popularity 순, 즐겨찾기 최대 20명(초과 시 `truncated`). 관람작은 제외하지 않고 `watched=true`로 표시 | 03 "즐겨찾기 인물 작품, 중복 제거" |
| home my_ott 순서 | TMDB discover popularity 순서 (6장 점진 검증 때문). `/api/movies?scope=my_ott`는 서버 정렬을 유지 | 검증 기준은 같다 |
| 확장 필드의 미사용 값 | `null` (빈 배열 아님) | 03 "items별 optional" |
| upcoming 제한 개봉(type 2)만 있는 작품 | 제외. `kr_release_date`는 type 3만 쓴다 | FGL-05 계약과 같다 |
| upcoming 오늘 개봉 | 포함 (오늘 ≥ KST 오늘) | 01 "D-DAY 표시". D-day 계산은 프론트가 한다 (필드 미추가) |
| 섹션 간 중복 방지 (01 "지나친 중복 방지") | 구현하지 않음. 섹션은 서로 독립된 API다 | 12장 후속 |

## 5. 테스트 명령 및 실제 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
61 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
349 passed in 39.22s
$ .venv/Scripts/python -m pytest -q        # 2회차
349 passed in 40.26s
```

- 기존 284개는 모두 유지됐다. 신규는 65개(`test_home.py` 63 + `test_tmdb_client.py` 2)다. 모두 가짜 TMDB 전송 계층만 쓰며 실제 토큰 없이 실행된다.
- 지시서 10장 필수 항목과 테스트 대응:

| # | 항목 | 테스트 (`tests/test_home.py`) |
|---|---|---|
| 1 | 10개 section 정상 응답 | `test_every_section_returns_a_section_page[10종]` |
| 2 | 비로그인·온보딩 전 | `test_login_and_onboarding_required` (401/409, TMDB 호출 없음) |
| 3 | 잘못된 section·쿼리 | `test_invalid_section_and_queries` (17케이스: 422 8, 400 9) |
| 4 | 페이지네이션·안정 순서 | `test_pagination_is_stable_and_has_no_overlap` |
| 5 | 홈·더보기 일치 | `test_home_row_is_the_head_of_the_more_page[popular, trending, classics, my_ott, upcoming]` |
| 6 | 중복 제거 | `test_duplicate_movie_ids_are_removed`, 페이지 간 중복(4), artists 병합(18) |
| 7 | 일간·주간 TOP 10 | `test_trending_top_ten_with_fixed_ranks` |
| 8, 9, 10, 11 | 구독 격리, OR, 대여·구매 제외, 광고형 1796 미매핑 | `test_my_ott_is_per_user_or_and_flatrate_only` |
| 11, 12 | 쿠팡플레이·구독 없음 | `test_my_ott_without_usable_subscription` (no_subscriptions 3케이스, TMDB 호출 없음) |
| - | 점진 검증·정확한 total | `test_my_ott_stops_checking_once_the_page_is_full`, `test_my_ott_complete_scan_has_exact_total` |
| 13 | 선호 장르 추천 | `test_taste_from_preferred_genres` |
| 14 | 개인 별점 추천 | `test_taste_from_high_personal_ratings` (4.5는 시드, 3.0은 제외) |
| 15 | 관람작 제외 | `test_taste_interleaves_sources_and_excludes_watched`, `test_watched_titles_are_left_out_of_classics` |
| 16 | 선호 정보 없음 | `test_no_preferences` (taste, artists) |
| 17 | 국내 개봉일·KST 경계 | `test_upcoming_uses_kr_theatrical_date_and_kst_today` (14:59:59Z / 15:00:00Z), `test_upcoming_lookup_failure_is_not_a_missing_date` |
| 18 | 아티스트 작품 중복 제거 | `test_artists_merge_movies_and_stay_per_user` |
| 19 | 장르 19개·잘못된 ID | `test_every_catalog_genre_is_accepted`, (3)의 genre 케이스 |
| 20 | 테마 3종·잘못된 ID | `test_curation_themes_use_server_rules[3종]`, (3)의 theme 케이스 |
| 21 | 전체·부분 장애 | `test_upstream_failures_are_errors_not_empty[4종]`, `test_my_ott_outage_versus_partial_versus_empty`, upcoming 장애 |
| 22 | 정상 빈 결과 구분 | `test_normal_empty_section`, my_ott empty |
| 23 | 캐시 적중·만료 | `test_cache_hit_and_expiry` (301초 후 재호출) |
| 24 | 실패 캐시 방지 | `test_failures_are_not_cached`, `test_single_flight_failure_is_not_shared_or_cached` |
| 25 | 사용자 간 누출 방지 | `test_personal_fields_never_leak_between_users`, artists·my_ott 사용자별 |
| 26 | FGL-03~05 회귀 | 전체 349 통과 |
| - | 동시 동일 요청 | `test_concurrent_identical_requests_share_one_upstream_call` (5스레드 → upstream 1회) |
| - | 읽기 API 무쓰기·OpenAPI | `test_reads_write_nothing`, `test_openapi_lists_the_section_route` |

회귀 확인 (변경 전 코드로 되돌려 실행):

- `cache.py`를 이전 버전으로 되돌리면 `test_concurrent_identical_requests_share_one_upstream_call`이 실패한다.

## 6. Docker 검증 결과

```
$ docker compose build web            # Image foglio-web Built
$ docker compose up -d web            # Up (healthy)
$ docker compose exec -T web id
uid=10001(app) gid=999(app) groups=999(app)
live {"status":"ok"} 200
ready {"status":"ok","database":"ok","migration":"ok"} 200
```

DB 상태 (`foglio_web-data` 볼륨 유지, 삭제·초기화 없음):

| 시점 | 상태 |
|---|---|
| 빌드 전 | alembic `0001`, genres 19, providers 8; users 10, sessions 14, movies 0, user_providers 14; 해시 user_providers `f671fe57da1f208b`, users `dba643a3c622910e`; OTT 매핑 7개 활성, coupang_play `[]` 0 |
| 재빌드 직후 | 위와 같음 (모든 수치와 해시 동일) |
| 검증 흐름 후 | users 13, sessions 17, user_providers 17, movies 1, favorite_artists 1, user_movie_records 1 (검증용 사용자 3명과 7장의 테스트 데이터) |
| 검증 후 기존 행만 | 기존 10명 사용자 해시 `dba643a3c622910e`, 기존 구독 14건 해시 `f671fe57da1f208b`로 **변경 없음** |

## 7. 실제 TMDB 검증 결과

토큰: 기존 루트 `.env`의 `TMDB_API_TOKEN`을 사용했다 (값은 출력하지 않음).

검증 사용자 3명 (API로 가입하고 온보딩함):

| 사용자 | 구독 | 선호 장르 | 기록 |
|---|---|---|---|
| A | netflix, wavve | SF(878) | 아래 테스트 데이터 |
| B | disney_plus | 애니메이션(16) | 없음 |
| C | 없음 | 없음 | 없음 |

- 관람·즐겨찾기 API는 FGL-07/08 범위라 아직 없다. 그래서 A의 데이터는 컨테이너 안 스크립트로 직접 넣었다:
  - FGL-05 `refresh_movie_snapshot(157336)`로 실제 TMDB 데이터(movies, 놀란 525를 포함한 people)를 저장했다.
  - A의 관람 기록: 인터스텔라, 별점 4.5.
  - A의 즐겨찾기: 크리스토퍼 놀란(525).
  - FGL-07/08 API는 구현하지 않았다.

섹션별 state와 항목 수 (page_size=20):

| 사용자 | popular | my_ott | trending | taste | now_playing | upcoming | artists | genres | classics | curation |
|---|---|---|---|---|---|---|---|---|---|---|
| A | normal 20 | normal 20 | normal 10 | normal 20 | normal 20 | normal 20 | normal 20 | normal 20 | normal 20 | normal 20 |
| B | normal 20 | normal 20 | normal 10 | normal 20 | normal 20 | normal 20 | **no_preferences** 0 | normal 20 | normal 20 | normal 20 |
| C | normal 20 | **no_subscriptions** 0 | normal 10 | **no_preferences** 0 | normal 20 | normal 20 | **no_preferences** 0 | normal 20 | normal 20 | normal 20 |

응답 내용은 컨테이너 안에서 TMDB 원본과 독립 대조했다:

| 섹션 | 결과 |
|---|---|
| my_ott | A 1·2페이지 40편, wavve 필터 20편, B 20편 모두 해당 provider의 KR flatrate. 페이지 간 중복 0. A의 40편 = netflix만 20 + wavve만 12 + 둘 다 8 (OR 동작). 1796에만 있는 작품 0편. B `provider_codes=netflix`는 400 `INVALID_QUERY` |
| trending | day 10편이 TMDB 순서와 같고 rank 1~10. `page=2&page_size=5`는 (6~10위)이며 rank가 유지됐다. week는 TMDB week 순서와 같고 day와 다르다 |
| upcoming (KST 2026-12-10) | 22편 (원본 24편 중 KR type 3 날짜가 1996·2021인 2편 제외). 모든 `kr_release_date`가 `release_dates` 재조회 값과 같고 오늘 이후이며 날짜 순이다. 예: 어벤져스: 둠스데이, 듄: 파트 3 `2026-12-16` |
| taste | A: 관람한 인터스텔라 제외. `높게 평가한 영화: 인터스텔라` 항목은 모두 인터스텔라 recommendations에 있다. 첫 항목이 recommendations 1위다. `선호 장르: SF`와 번갈아 나온다. `truncated=true`(recommendations 18페이지 중 1페이지만 사용). B: `선호 장르: 애니메이션`, 전 항목에 장르 16 포함 |
| artists | A: 52편 모두 놀란이 감독이나 배우로 참여한 작품. `related_artists`는 놀란과 역할. 상위는 오디세이, 인터스텔라(`watched=true`), 오펜하이머, 인셉션, 다크 나이트 |
| classics | A 1·2페이지에 인터스텔라 없음. 평점 비증가, 페이지 간 중복 0. B에도 인터스텔라 없음 (top_rated 5페이지 밖) |
| genres | 878 전 항목에 SF, 16 전 항목에 애니메이션 |
| curation | space: 프로젝트 헤일메리, 듄, 인터스텔라, 어벤져스: 인피니티 워 등 172편. lingering: 전 항목 드라마, 530편. visual: 전 항목이 판타지·애니메이션·모험 중 하나, 275편 |
| 홈(10) vs 더보기(20) | popular, classics, upcoming, taste, my_ott 모두 홈 10개 = 더보기 앞 10개 |
| 격리 | B와 C의 모든 응답에 watched·bookmarked·personal_rating 없음. A는 인터스텔라만 `watched=true`, `personal_rating=4.5` |
| 기타 | 비로그인 401, popular+period 400, `cache-control: no-store`, ready/live 200 |

여러 섹션 동시 요청 (A, 재시작 직후 캐시 없음, page_size=10, 10개 동시 호출):

```
trending 0.66s  popular 0.78s  now_playing 0.57s  genres 0.63s  artists 0.69s
curation 0.74s  my_ott 1.58s  classics 1.43s  taste 1.76s  upcoming 2.43s
wall 2864 ms (전 섹션 200)
같은 10개 재요청: 각 0.009~0.016s (wall 631 ms는 Windows에서 curl 10개를 띄우는 시간 포함)
```

로그: 256줄을 검사했다.

- **TMDB 토큰 0건**.
- 이번 흐름의 비밀번호, OTP, proof 0건.
- `traceback`, `authorization`, `bearer`, `foglio_session=`, `email_proof` 0건, warning·error 0건.

## 8. 내 OTT 성능 개선 전후 측정

- 조건은 모두 같다:
  - 같은 사용자 (netflix + wavve).
  - `page_size=20`, 1페이지.
  - 시행마다 `docker compose restart web`으로 프로세스 캐시를 비웠다.
  - `curl time_total`, 각 3회.
- 정액제 검증은 생략하지 않았다. 반환하는 작품은 모두 작품별 KR flatrate를 확인한 것이다.

| 요청 | 첫 요청 (캐시 없음) | 재요청 (캐시 적중) |
|---|---|---|
| **개선 전**: `/api/movies?scope=my_ott` (FGL-05 이미지) | 4.80 / 4.69 / 4.41초 | 0.009 / 0.009 / 0.013초 |
| **개선 후**: `/api/home/sections/my_ott` | **2.75 / 2.55 / 2.56초** (약 43% 감소) | 0.013 / 0.013 / 0.012초 |
| 참고: 개선 후 `/api/movies?scope=my_ott` (알고리즘 변경 없음) | 4.42 / 4.57 / 4.52초 | 0.011 / 0.010 / 0.010초 |
| 참고: 홈 my_ott 2페이지를 캐시 없이 바로 요청 | 4.19 / 4.54 / 4.17초 | 0.014 / 0.016 / 0.013초 |
| 참고: 홈 동시 로딩 (page_size=10) | 1.58초 | - |

개선 내용:

1. **점진 검증 (`verified_ott_movies`)**:
   - discover를 TMDB popularity 순서로 한 페이지씩 읽는다.
   - 요청 페이지를 채우고 다음 페이지 존재(`has_next`)를 확인할 만큼(`page × page_size + 1`편) 확인되면 멈춘다. 이전에는 5페이지 100편을 모두 확인했다.
   - 순서가 TMDB 순서로 고정돼 있어 페이지를 옮겨도 같은 앞부분을 다시 읽는다. 작품별 결과는 1시간 캐시되므로 이어지는 페이지는 빠르다 (실측 1페이지 이후 2페이지 0.80초).
   - 전체를 확인하지 않았으면 `total`과 `total_pages`는 null이다. 5페이지 제한에 걸렸거나 일부 조회가 실패하면 `truncated=true`다.
2. **single-flight**: 동시에 들어온 같은 TMDB 요청은 첫 호출을 기다려 결과를 공유한다. 예를 들어 홈과 더보기가 동시에 열리거나 사용자들이 같은 목록을 요청할 때다. 실패는 공유하거나 캐시하지 않는다.
3. 유지한 것:
   - 동시 호출 상한 8 (`TMDB_MAX_CONCURRENCY`)과 고정 크기 스레드풀. 무제한 스레드는 만들지 않는다.
   - 429·Retry-After 정책, 캐시 TTL.

- 목표 수치는 지시서에 따로 없었다. 1페이지 첫 요청 약 2.6초는 discover 2페이지와 작품 약 40편 확인(동시 8)에 걸리는 시간이다.
- 더 줄이려면 동시 호출 수를 올려야 하는데 TMDB 요청 제한 위험이 있어 하지 않았다 (12장).

## 9. 캐시 및 외부 장애 처리

캐시 정책:

- 캐시에는 TMDB 원본만 넣는다. 키는 `("tmdb", path, 정렬된 파라미터)`다. TTL은 FGL-05와 같다: 목록 300초, 상세·인물 1,800초, OTT·개봉 3,600초, 메타 86,400초.
- 섹션 결과(사용자 필터와 개인 필드가 적용된 DTO)는 캐시하지 않는다. 매 요청마다 캐시된 TMDB 데이터에 사용자 DB 상태(관람, 구독, 즐겨찾기, 별점, 선호 장르)를 적용한다.
- 외부 호출 중에는 DB 쓰기 트랜잭션이 없다. 섹션은 읽기 쿼리만 한다 (`test_reads_write_nothing`).

장애 처리:

| 상황 | 처리 |
|---|---|
| 목록 자체 실패 (popular, now_playing, genres, curation, trending, discover 1페이지) | 503 `UPSTREAM_UNAVAILABLE` 또는 502 `UPSTREAM_ERROR`. 잘못된 JSON, `results` 형식 오류, 음수 total은 502 (500이나 빈 결과 아님) |
| 작품별 조회 (my_ott flatrate, upcoming release_dates, taste 출처, artists 필모그래피) | 모두 실패하면 502/503. 일부만 실패하면 확인된 결과만 반환하고 `truncated=true`, `total=null` |
| 확인했지만 해당 없음 (my_ott에 flatrate 작품 없음, 개봉일 없음) | 정상 결과. 빈 목록이면 `state=empty` |
| 2페이지 이후 목록 조회 실패 (`scan_pages`) | `truncated=true` |
| 섹션 간 | 섹션마다 별도 요청이라 한 섹션의 장애가 다른 섹션에 영향을 주지 않는다 (테스트와 실측 모두 각자 200) |
| 실패한 응답 | 캐시하지 않는다. 다음 요청이 다시 조회한다 |

- liveness·readiness에 TMDB 호출은 추가하지 않았다.

## 10. 사용자별 데이터 격리

- user_id는 세션(`OnboardedUser`)에서만 얻는다. 쿼리로 받는 사용자 식별자는 없다.
- watched, bookmarked, personal_rating은 응답 항목 ID들에 대해 요청 사용자 기준으로 한 번 조회한다 (`personal_fields`).
- 관람 제외(taste, classics), 구독(my_ott), 즐겨찾기(artists), 선호 장르·별점 시드(taste)는 모두 요청 사용자 행만 읽는다.
- 확인: 테스트(25번 항목, artists·my_ott 사용자별)와 7장 실측(B와 C에 A의 기록이 나타나지 않음).

## 11. A 담당자 전달 사항

- 엔드포인트: `GET /api/home/sections/{section}`. 홈 행과 더보기 화면 모두 이 API를 쓴다. 홈은 작은 `page_size`(예: 10), 더보기는 20.
- 쿼리 예시:
  - `trending?period=week`
  - `genres?genre_id=878` (catalog 장르 19개)
  - `curation?theme_id=space`
  - `my_ott?provider_codes=netflix` (구독 OTT만 허용)
- 섹션 전용 쿼리를 다른 섹션에 붙이면 400이다. 필터를 바꿀 때 불필요한 쿼리를 남기지 않아야 한다.
- `state`별 UI:
  - `no_subscriptions`: OTT 구독 설정 유도 (+ 버튼 모달).
  - `no_preferences`: taste는 선호 장르나 별점을 등록하라는 안내, artists는 좋아하는 아티스트를 등록하라는 안내.
  - `empty`: 결과 없음.
  - 502/503은 섹션별 오류와 재시도로 처리한다. 섹션은 독립적으로 로딩한다.
- 확장 필드:
  - trending `rank`(1~10).
  - taste·curation `reason`. curation의 reason은 선정 규칙 문구다.
  - upcoming `kr_release_date` (D-DAY는 프론트가 KST 기준으로 계산한다. 오늘 개봉이면 D-DAY).
  - artists `related_artists[]` (id, name, profile_url, roles).
  - 해당 없는 섹션에서는 모두 `null`이다.
- 결과 수:
  - my_ott, taste, classics는 보통 `total=null`이고, 대부분 `truncated=true`다.
  - "상위 결과" 안내와 `has_next` 기반 더보기를 쓴다.
- 지연: 캐시가 없을 때 my_ott 첫 요청은 약 1.6~2.8초, upcoming 약 2.4초, taste·classics 약 1.4~1.8초다. 섹션별 로딩 표시가 필요하다. 재요청은 약 0.01초다.
- artists와 taste의 별점 시드는 FGL-07(관람·별점)과 FGL-08(즐겨찾기) API가 생긴 뒤에야 실제 사용자가 채울 수 있다. 그전에는 일반 사용자에게 artists가 `no_preferences`로 나온다.

## 12. 미완료 및 후속 작업

- Frontend 연동 E2E: 미실행 (A 작업).
- 섹션 간 지나친 중복 방지 (01 WF-04 문구): 미구현. 섹션이 독립 API라서, 필요하면 프론트 표시 단계나 별도 정책으로 결정한다.
- 성능:
  - 홈 my_ott 2페이지를 캐시 없이 바로 요청하면 약 4.2~4.5초다.
  - upcoming 첫 요청은 약 2.4초다 (작품별 release_dates 약 24건).
  - 더 줄이려면 TMDB 요청 제한 범위 안에서 동시 호출 수를 조정하거나 미리 가열(warm-up)하는 방법이 있다. 둘 다 미적용이다.
- 4장의 미확정 정책(기본값, 오류 코드, taste 기준, curation 규칙)은 팀 확인 후 Notion 03에 반영해야 한다. 이번 작업에서 Notion은 수정하지 않았다.
- 검증용 데이터(사용자 3명, 인터스텔라 스냅샷, A의 관람 1건과 즐겨찾기 1건)는 개발용 Docker DB에 남아 있다. 삭제하지 않았다.
- FGL-07-B는 시작하지 않았다.

## 13. 커밋 SHA와 push 결과

- 브랜치: `feat/FGL-06-home` (기준 `origin/feat/FGL-05-tmdb` `208eff3`).
- 커밋 전 확인:
  - `git status`: 의도한 10개 파일만 스테이징됐다.
  - `git diff --cached --check`: 통과.
  - DB, `.env`, 로그, 쿠키 파일 없음. 토큰 형태 문자열 없음.

```
$ git log --oneline -1
a4dd92c feat(home): implement home sections and discovery APIs (FGL-06)
$ git push -u origin feat/FGL-06-home
 * [new branch]      feat/FGL-06-home -> feat/FGL-06-home
```

- 일반 push다. main 병합, PR 생성, 강제 push, 브랜치 삭제는 하지 않았다. PR은 Codex 검수 후에 만든다.
- 이 기록은 다음 문서 커밋으로 추가했다.

## 14. R1 — Codex 검수 보완 (FGL-06-B-R1)

- 기준: `feat/FGL-06-home` `52f4b57`. 같은 브랜치에서 작업했고, 새 브랜치는 만들지 않았다.
- 범위: R1-01~04만 수정했다.
  - Frontend, AI, Game, DB 스키마, migration은 변경하지 않았다.
  - 1~13장의 정책(TOP 10 기본 day, taste 4.0점 이상 최대 3편, curation 3종, 섹션 간 중복 허용)은 유지했다.
  - Redis는 도입하지 않았다.

### 14.1 수정 사항별 반영

| 항목 | 반영 | 내용 |
|---|---|---|
| R1-01 페이지네이션 중복 | 반영 | 아래 R1-01 |
| R1-02 single-flight | 반영 | 아래 R1-02 |
| R1-03 응답 자료형 | 반영 | 아래 R1-03 |
| R1-04 탐색 상한 | 반영 | 아래 R1-04 |

R1-01 페이지네이션 중복 (`upstream_page`):

- 방식:
  - TMDB 1페이지부터 필요한 페이지까지 앞부분을 모두 읽는다.
  - 그 범위에서 성인 영화와 중복 ID를 제거한 뒤 slicing한다. 페이지 사이의 중복과 같은 페이지 안의 중복이 모두 사라진다.
  - 페이지 크기와 관계없이 같은 순서가 되므로, 홈 행은 더보기 결과의 앞부분과 같다.
  - 제거 때문에 모자라면 다음 페이지를 하나씩 더 읽는다.
- 후보 범위 상한: TMDB 25페이지(500편), `LIST_MAX_PAGES`. 이보다 뒤는 `truncated=true`이고 `has_next=false`다.
- `total` 규칙:
  - 아무것도 제거하지 않았으면 TMDB의 `total_results`.
  - 제거가 있었지만 모든 페이지를 읽었으면 정확한 건수.
  - 그 외에는 `total`과 `total_pages`가 `null`.
- 2페이지 이후 조회가 실패하면 그 앞 페이지까지만 쓴다 (`scan_pages`). 중간 페이지만 빠져 순서가 밀리는 일이 없다.

R1-02 single-flight (`TTLCache.get_or_load`):

- 캐시 조회와 로딩 담당자 결정을 한 잠금 안에서 처리한다. 방금 끝난 로딩을 다시 하지 않는다.
- 로딩 중에 들어온 요청은 담당자의 결과나 예외를 공유한다 (`concurrent.futures.Future`). 실패하면 외부 호출 1번에 대기자 모두가 같은 오류를 받는다.
- 실패는 TTL 캐시에 저장하지 않는다. 그다음 신규 요청은 다시 조회한다.
- 대기 시간(30초)이 지나면 대기자는 직접 조회하지 않고 `LoadTimeout`을 받는다. TMDB 클라이언트가 이를 503 `UPSTREAM_UNAVAILABLE`로 바꾼다.
- `load()`는 잠금 밖에서 실행한다.

R1-03 응답 자료형:

- `count()`: `total_pages`와 `total_results`가 음수가 아닌 정수가 아니면 502다. 문자열, 음수, bool, 실수, 누락이 해당한다.
- 적용한 곳: `upstream_page`, `scan_pages`, `_candidates`, `verified_ott_movies`.
- `kr_entry()`:
  - KR 항목 누락은 `{}`(정상 빈 결과)다. KR이 객체가 아니면 502다.
  - offer 필드(`flatrate`, `buy` 등)가 없거나 `null`이면 빈 목록이다. 배열이 아니면 502다.
- 캐시 정책:
  - `tmdb.get(..., check=)`로 목록 페이지와 watch/providers 본문을 캐시하기 전에 검증한다. 잘못된 본문은 캐시하지 않는다.
  - 이전에는 형식이 잘못된 본문도 최대 1시간 캐시됐다.
- 내 OTT 작품별 판정:

| 상황 | 결과 |
|---|---|
| 정상 빈 결과 | `state=empty` |
| 일부 작품 형식 오류 | 확인된 것만 반환, `truncated=true` |
| 전체 형식 오류 | 502 |

R1-04 탐색 상한 (`verified_ott_movies`):

- 5페이지 상한에 도달했고 TMDB 다음 페이지가 남아 있으면 `truncated=true`다. 5페이지째에 요청 페이지가 정확히 채워진 경우도 포함한다.
- 상한 전에 요청 페이지를 채우고 멈추면 `truncated=false`, `total=null`이다.
- 5페이지째가 TMDB 마지막 페이지면 `complete`이고 `total`이 정확하다.
- `has_next`는 확인된 후보 범위 안에서 계산한다 (기존과 같다).

### 14.2 선행 작업(FGL-05) 영향

`/api/movies`(일반 탐색):

- 후보 범위가 TMDB 500페이지(10,000편)에서 25페이지(500편)로 줄었다. 그 뒤는 `truncated=true`다.
- 이유:
  - 중복을 제거하려면 앞 페이지를 모두 읽어야 한다.
  - 상한이 500페이지면 요청 한 번에 최대 500회 upstream 호출이 생길 수 있다 ("무제한 탐색 금지").
- 팀 확인이 필요하다 (Notion 03 §4.1 반영 대상).

`/api/movies/{id}/similar`:

- 같은 규칙이 적용된다.
- 실제 인터스텔라 similar는 TMDB 25페이지 500건 중 67건이 중복이었다. 이제 433편이 한 번씩만 나온다.

기존 테스트 1개를 수정했다:

- `test_unreachable_totals_are_not_claimed`의 가짜 응답이 모든 페이지에 같은 영화 1편을 반환하고 있었다.
- 새 규칙에서는 25페이지가 모두 같은 영화라 실제로 다음 결과가 없으므로, 페이지마다 다른 영화를 반환하도록 가짜 응답만 고쳤다.
- 검증 의도(도달할 수 없는 total을 주장하지 않고 `has_next=true`)와 단언문은 그대로다.

FGL-06에서 내가 추가했던 `test_single_flight_failure_is_not_shared_or_cached`는 R1-02 정책에 맞게 교체했다.

- 이전 기대: 대기자가 각자 재호출한다 (3회).
- 새 기대: 대기자가 실패를 공유한다 (1회).

### 14.3 테스트

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
61 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
391 passed in 44.29s
$ .venv/Scripts/python -m pytest -q        # 2회차
391 passed in 44.29s
```

- 349개에서 1개 교체, 42개 추가 → 391개.

| 파일 | 테스트 | 확인 내용 |
|---|---|---|
| `test_movies.py` | `test_duplicates_across_tmdb_pages_never_repeat` (탐색·유사작 × page_size 7·20) | 페이지 경계 중복과 같은 페이지 내 중복 |
| | `test_dropped_titles_make_an_unread_total_unknown` | 제거가 있으면 `total=null` |
| | `test_plain_lists_read_at_most_25_upstream_pages` | 상한, 25페이지 이후 빈 결과 |
| | `test_malformed_total_pages_is_an_upstream_error` | 4 API × 5 형식, 502, 미캐시 |
| `test_home.py` | `test_home_popular_never_repeats_a_title_across_pages` | 홈 popular 중복 없음 |
| | `test_watch_provider_shapes` (9) | KR·offer 자료형 |
| | `test_one_malformed_title_is_a_partial_result` | 일부 형식 오류 |
| | `test_my_ott_scan_limit_versus_page_filled_early` | 5페이지째 정확 충족 경계 |
| | `test_my_ott_fifth_page_being_the_last_is_complete` | 5페이지째가 마지막 |
| `test_tmdb_client.py` | `test_single_flight_failure_is_shared_once_then_retried` | 실패 공유, 재시도, 회복 |
| | `test_single_flight_waiter_timeout_does_not_call_upstream` | 대기 시간 초과 |
| | `test_single_flight_lookup_and_leader_choice_are_atomic` | 경쟁 조건 |
| | `test_get_or_load_success_failure_and_recovery` | 성공, 실패, 회복 |

수정 전 코드로 실행 (`git stash push -- app`, 테스트는 새 버전, 실행 후 `stash pop`으로 복원):

```
38 failed, 6 passed
```

- 실패 38: 중복 4, total 1, 상한 1, total_pages 20, 자료형 6, 부분 결과 1, 5페이지 경계 1, 홈 popular 1, single-flight 3.
- 통과 6: 기존 동작을 유지하는지 확인하는 케이스다.
  - 정상 빈 결과 3 (KR 누락, flatrate 누락, flatrate null).
  - 5페이지째가 마지막인 경우.
  - 성공·실패·회복 기본 경로.
  - 가짜 응답만 고친 FGL-05 테스트.

### 14.4 Docker 및 데이터 유지

```
$ docker compose build web && docker compose up -d web      # Built, Started
uid=10001(app) gid=999(app) groups=999(app)
live {"status":"ok"} 200
ready {"status":"ok","database":"ok","migration":"ok"} 200
```

- 재빌드 전후 DB가 동일하다:
  - alembic `0001`, genres 19, providers 8.
  - users 13, sessions 17, movies 1, user_providers 17, favorite_artists 1, records 1.
  - 해시: user_providers `cf501a9e1ba8af48`, users `b14825e00395befb`.
  - OTT 매핑 7개 활성, coupang_play off.
- FGL-06 이전부터 있던 구독 14건의 해시는 여전히 `f671fe57da1f208b`다.
- `foglio_web-data` 볼륨을 유지했다.
- 로그 261줄 검사: 토큰 0건, `traceback|authorization|bearer|foglio_session=|email_proof` 0건, warning·error 0건.

### 14.5 실제 TMDB 확인 (사용자 A, netflix + wavve)

| 요청 | 읽은 페이지 | 항목 수 / 고유 | 마지막 페이지 |
|---|---|---|---|
| 홈 popular (page_size 20) | 25 | 500 / 500 | `truncated=true`, `has_next=false`, `total=null` |
| 홈 now_playing | 5 | 100 / 100 | `total=100` |
| 홈 my_ott | 4 | 64 / 64 | 5페이지 상한, `truncated=true` |
| 유사작 157336 | 22 | 433 / 433 | 원본 25페이지 500건 중 중복 67건 |
| `/api/movies` (page_size 50) | 10 | 500 / 500 | `truncated=true` |

- 홈 popular의 홈 행(10)은 더보기(20)의 앞 10개와 같았다.

### 14.6 응답 시간 (같은 조건: 같은 사용자, 시행마다 재시작으로 캐시 비움, 3회)

| 요청 | FGL-06 (8장) 첫 요청 | R1 첫 요청 | R1 재요청 |
|---|---|---|---|
| 홈 my_ott page_size=20 | 2.75 / 2.55 / 2.56초 | 2.90 / 2.57 / 2.56초 | 0.011 / 0.011 / 0.013초 |
| `/api/movies?scope=my_ott` | 4.42 / 4.57 / 4.52초 | 4.67 / 4.61 / 4.83초 | 0.008 / 0.009 / 0.009초 |
| 홈 popular page_size=20 | - | 0.68 / 0.71 / 0.68초 | 0.009 / 0.011 / 0.009초 |
| 홈 popular page=10 (앞 10페이지 필요) | - | 1.31 / 1.26 / 1.18초 | 0.010 / 0.009 / 0.009초 |

- my_ott는 측정 오차 범위 안에서 변화가 없다.
- popular 깊은 페이지를 캐시 없이 바로 요청하면 앞 페이지를 함께 읽는 비용이 든다. 순서대로 넘기면 앞 페이지가 캐시돼 있어 추가 호출은 1페이지뿐이다.

### 14.7 미완료 및 확인 필요

- 일반 목록 후보 범위 25페이지(500편)와 그 `total` 규칙: 팀 확인 후 Notion 03에 반영해야 한다.
- 대기 시간 초과(30초) 시 503: 실제 TMDB 지연 상황에서는 재현하지 않았다. 테스트로만 확인했다.
- PR 생성, main 병합, FGL-07-B: 하지 않았다.

### 14.8 커밋 SHA와 push 결과

```
$ git log --oneline -1
51eecb8 fix(home): harden pagination and concurrent cache loading (FGL-06)
$ git push
   52f4b57..51eecb8  feat/FGL-06-home -> feat/FGL-06-home
```

- 커밋 전 확인:
  - `git diff --cached --check`: 통과.
  - 스테이징된 7개 파일 중 DB, `.env`, 로그, 쿠키 파일은 없다. 토큰 형태 문자열 0건.
- 일반 push다. PR 생성, main 병합, 강제 push, 브랜치 삭제는 하지 않았다. 이 기록은 다음 문서 커밋으로 추가했다.

## 15. R2 — 최종 경계 조건 보완 (FGL-06-B-R2)

- 기준: `feat/FGL-06-home` `f1b8f4e`. 같은 브랜치에서 작업했고, 새 브랜치는 만들지 않았다.
- 500편(TMDB 25페이지) 탐색 상한은 유지했다.
- 성능 최적화, DB, Frontend, main 병합은 변경하지 않았고, FGL-07-B는 시작하지 않았다.

### 15.1 변경 사항

| 항목 | 이전 (R1) | 변경 |
|---|---|---|
| `upstream_page()`의 `has_next` | `len(movies) > end or n < limit`. 다음 TMDB 페이지가 있기만 하면 true였다. 그 페이지가 모두 중복이나 성인 영화여도 true였고, 다음 Foglio 페이지는 비었다. | 요청 범위 다음 1편(`end + 1`)까지 읽는다. 제거로 모자라면 25페이지 상한 안에서 한 페이지씩 더 읽는다. `has_next = len(movies) > end`이므로, 다음 고유 작품을 실제로 읽었을 때만 true다. |
| OTT 응답의 `provider_id` | 캐시 전에 KR과 offer 배열만 검사했다. 배열·객체 `provider_id`는 `set` 조회에서 `TypeError`를 냈다 (500). 문자열·bool은 일치하지 않아 정상 빈 결과가 됐다. `8.0`은 8과 같다고 처리됐다. | `kr_entry()`가 캐시 저장 전에 모든 offer 종류(flatrate, buy, rent, ads, free)의 각 항목을 검사한다. 항목이 객체가 아니거나 `provider_id`가 양의 정수가 아니면(배열, 객체, 문자열, bool, 실수, 0 이하, null, 누락) 502이고, 캐시하지 않는다. |

화면별 영향:

| 화면 | 형식 오류 시 결과 |
|---|---|
| 내 OTT | 한 작품만 오류면 부분 결과(`truncated=true`), 모두 오류면 502 |
| 영화 상세 | 페이지는 200이고 `providers_status="unavailable"` |
| `/api/movies?scope=my_ott` | 502 |

비용: 페이지 경계에 맞는 요청(예: 1페이지 page_size 20)은 다음 1편을 확인하려고 TMDB 1페이지를 더 읽는다. 순서대로 넘기면 그 페이지는 다음 요청에서 캐시로 재사용된다.

### 15.2 테스트

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
61 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
429 passed in 149.71s (0:02:29)
$ .venv/Scripts/python -m pytest -q        # 2회차
429 passed in 73.36s (0:01:13)
```

- 기존 391개에 38개를 추가했다 (실행 시간 차이는 PC 부하 때문이다).

| 파일 | 테스트 | 확인 내용 |
|---|---|---|
| `test_movies.py` | `test_has_next_needs_a_real_next_unique_title[duplicates, adult]` | 2페이지가 중복이나 성인 영화뿐이면 `has_next=false`, `total=20` |
| | `test_has_next_reads_past_duplicate_pages_to_a_new_title` | 중복 페이지 2개를 지나 4페이지의 새 작품까지 읽음 |
| | `test_has_next_stops_at_the_25_page_limit` | 25페이지에서 멈춤 |
| | `test_detail_with_malformed_provider_ids_marks_providers_unavailable` (8) | 상세 providers unavailable, 미캐시 |
| `test_home.py` | `test_malformed_provider_ids_are_upstream_errors` (12형식 × flatrate·buy = 24) | 502, 미캐시 |
| | `test_malformed_provider_id_on_one_title_is_partial` | 부분 결과 |
| | `test_my_ott_search_with_malformed_provider_id_is_502` | `/api/movies?scope=my_ott` |

수정 전 코드로 실행 (`git stash push -- app`, 테스트는 새 버전, 실행 후 `stash pop`으로 복원):

```
38 failed, 1 passed, 179 deselected
```

- 신규 38개가 모두 실패했다. 1 passed는 `-k` 조건에 함께 걸린 기존 테스트다.
- 수정 전 코드에서 배열·객체 `provider_id`는 `unhandled TypeError`(500) 로그를 남겼다.

### 15.3 Docker와 실제 TMDB 확인

- 재빌드 후 live와 ready 모두 200이다.
- DB가 동일하다: alembic `0001`, users 13, user_providers 17, 해시 `cf501a9e1ba8af48` / `b14825e00395befb`.
- 로그에 traceback·error 0건.

`has_next`가 false가 될 때까지 넘긴 결과 (사용자 A, page_size 20):

| 요청 | 페이지 | 항목 / 고유 | 마지막 페이지 항목 | 결과 |
|---|---|---|---|---|
| 홈 popular | 25 | 500 / 500 | 20 | `truncated=true` |
| 홈 now_playing | 5 | 100 / 100 | 20 | `total=100` |
| 유사작 157336 | 22 | 433 / 433 | 13 | `truncated=true` |
| 홈 my_ott | 4 | 64 / 64 | 4 | `truncated=true` |

- 빈 마지막 페이지가 없다. `has_next=true` 다음 페이지에는 항상 작품이 있었다.

### 15.4 커밋 SHA와 push 결과

```
$ git log --oneline -1
7a5e210 fix(home): validate pagination boundaries and provider IDs (FGL-06)
$ git push
   f1b8f4e..7a5e210  feat/FGL-06-home -> feat/FGL-06-home
```

- 커밋 전 확인:
  - `git diff --cached --check`: 통과.
  - 스테이징된 4개 파일 중 DB, `.env`, 로그, 쿠키 파일은 없다. 토큰 형태 문자열 0건.
- 일반 push다. PR 생성, main 병합, 강제 push, 브랜치 삭제는 하지 않았다. 이 기록은 다음 문서 커밋으로 추가했다.
