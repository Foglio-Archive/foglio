# FGL-06-B-R3 — 공통 콘텐츠 품질 정책 및 추천 필터 개선 증적

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현: Claude Code · 검토: Codex (예정)
- 브랜치: `fix/FGL-06-popular-quality`
  - 최신 `origin/main` `4af0326`(FGL-07 PR #16 병합분)에서 분기했다.
  - 이전 R3 지시서로 만든 브랜치나 작업은 없었다.
- 작업 전 상태:
  - `git status`가 깨끗했다.
  - `git fetch origin --prune` 결과 main이 `90b0da2`에서 `4af0326`으로 갱신됐다.
  - `git pull --ff-only`로 로컬 main을 맞춘 뒤 분기했다.
- 진행 중인 PR #17(Frontend)과 #18(FGL-08)은 수정하지 않았다. FGL-07·08 브랜치에서 분기하지 않았다.

## 1. 문제의 원인과 A 담당자 확인 요청

- A 담당자 확인 요청: FGL-05/06-A 연동 중 홈 인기 영화 첫 작품이 `2 Aile Arasında`로 나왔다.
  - 한국어 제목·줄거리와 국내 OTT 정보가 없었다.
  - 다른 목록에도 번역되지 않은 제목이 있었다.
- 원인:
  - TMDB `language=ko-KR`은 번역이 없으면 원어 값을 그대로 돌려준다.
  - `region=KR`은 개봉 지역 기준일 뿐, 한국어 정보가 있다는 보장이 없다.
  - 그런데 추천형 목록은 TMDB 응답을 성인 작품·중복만 걸러 그대로 노출했다.
- 변경 전 실측 (실제 TMDB, 사용자 D 기준):
  - popular 첫 작품: `1301248 2 Aile Arasında` (한국어 줄거리 없음).
  - 첫 20편 중 8편이 품질 기준 미달 (줄거리 미번역, 투표 수 부족).

## 2. A/B/C 콘텐츠 품질 정책

| 정책 | 대상 | 규칙 |
|---|---|---|
| A 추천형 | 서비스가 능동적으로 추천·큐레이션하는 목록 | 기존 규칙(양의 정수 ID, 성인 제외, 중복 제거)에 더해 `recommendable()` 통과 필수 |
| B 정보 제공형 | 순위, 상영·개봉 일정, 좋아하는 인물 작품 | 기존 정책 유지. 번역·포스터·투표 수 부족만으로 제외하지 않음 |
| C 검색·기록형 | 탐색, 검색, 상세, 필모그래피, 개인 기록 | 품질 필터 미적용. 저장·발급 조건에도 쓰지 않음 |

`recommendable()` 조건 (A):

| 항목 | 기준 |
|---|---|
| 제목 | 공백이 아닌 제목. 한국어 제목이 없으면 원제를 쓴다. 영문·숫자 제목 허용 (WALL·E, 1917) |
| 포스터 | 기존 `_IMAGE_PATH` 검증(TMDB 파일 경로 형식)을 재사용. null이거나 형식이 다르면 제외 |
| 줄거리 | 공백이 아닌 문자열이고 한글 음절(가-힣)을 하나 이상 포함 |
| 투표 수 | `vote_count ≥ 100` (평점이 아니라 투표 수). `parse_movie()`가 정수가 아닌 값(문자열·실수·null)을 0으로 바꾸고, bool은 1 이하라 모두 제외 |
| ID, 성인 | 기존 `parse_movie()`(양의 정수 ID 아니면 502)와 `unique_movies()`(성인 제외, 중복 제거)를 재사용 |
| 제작 국가 | 제한 없음. 한국 영화와 해외 영화에 같은 기준 적용 |

- 한계: 한글 포함 여부는 번역 여부를 가리는 휴리스틱이다. 번역 품질은 판정하지 않는다.
  - 한국어와 외국어가 섞인 줄거리도 통과한다.
  - 코드에 `ponytail:` 주석으로 남겼다.
- 한국어 제목은 권장 사항이라 제외 조건이나 재정렬 조건으로 쓰지 않았다. 하드코딩한 허용 목록도 없다.

## 3. 기능별 적용 및 제외 목록

| 기능 | 정책 | 이번 작업 |
|---|---|---|
| 홈 popular | A | 적용 (`/movie/popular` 순서 유지) |
| 홈 my_ott | A | 적용 (품질 판정 → KR flatrate 확인 순서) |
| 홈 taste | A | 적용 (모든 후보 소스) |
| 홈 classics | A | 적용 (`/movie/top_rated` 기준과 평점순 유지) |
| 홈 genres | A | 적용 (요청 장르 조건 유지) |
| 홈 curation | A | 적용 (테마 규칙과 추천 이유 유지) |
| 영화 상세의 비슷한 영화 | A | 적용 (원본 영화 제외) |
| 홈 trending / now_playing / upcoming / artists | B | 변경 없음 |
| `GET /api/movies` (탐색·제목 검색·my_ott 필터), 영화 상세, 필모그래피 | C | 변경 없음 |
| `/api/me/watched`, `/api/me/watchlist`, 관람·관심·별점·티켓 | C | 변경 없음 |
| `/api/me/artists`, `/api/me/report` | C | main에 아직 없음 (FGL-08 PR #18 미병합). 이번 작업에서 가져오지 않았다 |
| 키노 AI(FGL-09), AI 취향 분석(FGL-10), 퀴즈, 개봉 알림 | - | 이번 작업 범위 아님 |

## 4. 변경 파일과 공통 함수 재사용

| 파일 | 변경 |
|---|---|
| `services/web/app/services/quality.py` (신규) | `RECOMMENDATION_MIN_VOTES=100`, `contains_hangul()`, `recommendable(movie)`. DB, HTTP, 사용자 정보에 접근하지 않는 순수 함수다 |
| `services/web/app/services/movies.py` | 3곳 변경 (아래) |
| `services/web/app/services/home.py` | 6개 섹션에 `recommendable` 적용. discover 추천 목록(genres, taste)에 `vote_count.gte=100` 지정 |
| `services/web/tests/conftest.py` | 가짜 TMDB 영화 `tmdb_movie()`에 한국어 `overview` 기본값 추가. 기존 테스트 영화가 정상 추천 작품이 되도록 |
| `services/web/tests/test_home.py` | taste discover의 `vote_count.gte` 기대값 20 → 100 |
| `services/web/tests/test_quality.py` (신규) | 47개 |

`movies.py` 변경 내용:

- `parse_movie()`:
  - 내부 dict에 `overview`를 추가했다.
  - 공개 `MovieSummary`·`SectionItem` DTO, 상세, 스냅샷 저장은 필요한 필드만 골라 쓰므로 영향이 없다.
  - 목록 응답에 이미 들어 있는 줄거리를 쓰므로 상세 API를 추가로 호출하지 않는다.
- `upstream_page()`와 `verified_ott_movies()`:
  - 선택 인자 `keep`을 추가했다. 기본값 None이라 기존 호출자(now_playing, 탐색)는 그대로다.
  - 품질 필터 적용 순서는 다음과 같다.
    1. 원본 구조 검증
    2. 성인 제외
    3. 중복 제거
    4. `keep`
    5. (my_ott) OTT 확인
    6. 순서 유지
    7. 페이지 자르기
- `similar()`:
  - `keep = 원본 영화 아님 and recommendable`.
  - `quality.py`가 `movies.py`를 import하므로 순환 import를 피하려고 함수 안에서 import한다.

- 미번역 정상 작품은 필터에서 제외된다.
- 외부 응답의 구조 오류는 기존 검증대로 502다. ID 오류는 `parse_movie`, 목록 형식은 `list_page`가 처리한다.

## 5. 페이지네이션과 조회 상한

| 섹션 | 조회 방식 | 상한 | 변경 |
|---|---|---|---|
| popular, genres, curation, similar | `upstream_page` | 25페이지 (`LIST_MAX_PAGES`) | 필터를 페이지 자르기 전에 적용. 앞부분이 부족하면 다음 TMDB 페이지를 읽는 기존 동작을 그대로 쓴다 |
| my_ott | `verified_ott_movies` | 5페이지 (`MAX_UPSTREAM_PAGES`) | 품질 탈락 작품은 OTT 조회를 하지 않는다 |
| classics | `scan_pages` | 5페이지 | 필터 후 평점순 |
| taste | 추천 3개 + discover | 5페이지 예산 | 각 소스 목록에 필터를 건 뒤 기존 교차 병합 |

- 상한은 늘리지 않았다.
- 전체 결과 수 처리:
  - `keep`이 있는 목록은 TMDB `total_results`를 쓰지 않는다. 읽지 않은 페이지에 탈락 작품이 있을 수 있기 때문이다.
  - 모든 TMDB 페이지를 읽었을 때만 정확한 `total`을 주고, 그 외에는 `total=null`, `total_pages=null`이다.
- `has_next`는 다음 유효 작품을 실제로 읽었을 때만 true다.
- `truncated`는 기존 그대로다: 상한 도달 시 미탐색 페이지가 남아 있으면 true.
- 유효 작품이 없으면 200과 빈 목록(`state=empty`)이다. TMDB 장애는 기존대로 502/503이다.

## 6. 테스트 명령과 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
67 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
535 passed in 93.92s (0:01:33)
$ .venv/Scripts/python -m pytest -q        # 2회차
535 passed in 90.01s (0:01:30)
```

- 535 = 최신 main 기존 488 + 신규 47.
- 작업 전 main에서 `pytest -q`는 `488 passed`였다.

| 영역 | 테스트 |
|---|---|
| §20 공통 함수 | `test_policy_a_rejects` (15): 외국어·영어·null·공백·숫자 줄거리, 제목 없음·null, 포스터 없음·잘못된 경로, 투표 0·99·누락·문자열·실수·bool |
| | `test_policy_a_accepts` (7): 한국어, 영문 제목, 숫자 제목, 원제만, 투표 100, 한국 영화, 해외 영화 |
| | `test_contains_hangul` |
| §21 추천형 7종 | `test_recommendation_lists_keep_only_policy_a` (7종 각각): 통과 작품 포함, 미달·성인·중복 제외, 원본 순서(classics는 평점순), 페이지 필드, DTO에 overview 없음 |
| | `test_my_ott_checks_ott_only_for_passing_titles`: 탈락 작품 OTT 조회 0회, 대여·구매·미구독 제외 |
| | `test_my_ott_all_failing_quality_stays_within_five_pages`: 5페이지 상한, OTT 조회 0 |
| | `test_taste_filters_every_source_and_still_drops_watched`: 추천·discover 두 소스, 관람작 제외, 중복 1회, 추천 이유 |
| | `test_classics_is_not_loosened` |
| | `test_genre_and_theme_conditions_are_kept`: 장르 878·100표, lingering 1000표, space 키워드·200표 유지 |
| | `test_similar_drops_the_source_movie_and_keeps_404`: 원본 제외, 404, 빈 목록 |
| | `test_personal_fields_stay_on_recommendations` |
| §22 페이지네이션 | `test_short_first_page_reads_further_pages` |
| | `test_all_pages_read_gives_the_exact_total`: 다음 페이지가 모두 미달인 경우 |
| | `test_page_sizes_read_one_sequence`: 홈 10 = 더보기 20의 앞 10, 5개씩 4페이지 = 20개, 중복 없음 |
| | `test_tmdb_total_is_not_reused_while_pages_are_unread` |
| | `test_scan_limit_and_truncation`: 25페이지 상한, truncated |
| | `test_nothing_passing_is_empty_and_an_outage_is_an_error` |
| §23 보호 | `test_information_lists_are_unchanged`: trending 순위, 낮은 투표 수 now_playing, 투표 0 upcoming |
| | `test_favorite_artist_movies_are_unchanged`: 홈 artists, 필모그래피 |
| | `test_search_and_browse_are_unchanged`: 일반 탐색, 태국어 제목 검색, 탐색 my_ott |
| | `test_records_and_detail_keep_low_quality_titles`: 상세 대체값, 관람 등록·티켓, 관심 등록, 관람·관심 목록 |

- 기존 인증, DB, 홈, 영화, 기록 테스트는 모두 통과했다.
- 품질 미달 작품의 리포트 집계 회귀 테스트는 실행하지 않았다. `/api/me/report`(FGL-08)가 main에 없기 때문이다.

## 7. 수정 전 회귀 테스트 검출 결과

`home.py`와 `movies.py`를 `4af0326` 원본으로 되돌리고 `quality.py`와 신규 테스트만 둔 상태에서 실행했다. 실행 후 수정본을 복원했다.

```
$ .venv/Scripts/python -m pytest -q tests/test_quality.py -p no:randomly
37 failed, 10 passed
```

| 결과 | 테스트 | 이유 |
|---|---|---|
| 실패 37 | 추천형 7종, my_ott 2개, taste, classics, genres/curation 조건, similar, 개인 필드, 페이지네이션 5개 | 필터가 없어 미달 작품이 그대로 나오고, TMDB total 60이 그대로 쓰인다 |
| 실패 (위 37에 포함) | `test_policy_a_*` 중 18개 | 원본 `parse_movie`에 `overview`가 없어 판정할 수 없다 |
| 통과 10 | `test_policy_a_rejects` 제목·포스터 4종, `test_contains_hangul` | 줄거리 판정 전에 False가 되거나 순수 함수라서 |
| | `test_page_sizes_read_one_sequence` | 기존에도 지키던 일관성 |
| | §23 보호 4종 | 원래 동작을 유지하는지 확인하는 테스트라 변경 전후 모두 통과해야 한다 |

## 8. 실제 TMDB 변경 전후 결과

- 측정 방법:
  - 컨테이너 안에서 실제 서비스 함수(`home.section`, `movies.similar`)를 사용자 D(구독 netflix, 선호 SF, 4.0 이상 별점 보유)로 호출했다.
  - 첫 페이지 20편 기준이다.
  - 품질 미달 판정에는 TMDB 원본 응답(줄거리, 포스터 경로, 투표 수)을 같은 규칙으로 썼다.
  - 스크립트: 로컬 임시 파일 `r3measure.py` (저장소 미포함).
- 측정 시점: 변경 전은 main 이미지, 변경 후는 이 브랜치 이미지다. 약 1시간 간격이다.
- 같은 스냅샷 여부:
  - popular 변경 전 통과작 12편이 변경 후 목록에 모두 같은 순서로 있다.
  - 정보 제공형 3종은 ID 목록이 완전히 같다.
  - 따라서 TMDB 후보는 사실상 같은 스냅샷이다.

| 섹션 | 변경 전 첫 작품 | 변경 후 첫 작품 | 품질 미달 수 (20편 중) | 첫 요청 시간 (캐시 미스 3회) | 캐시 적중 | TMDB 호출 수 (전 → 후) |
|---|---|---|---|---|---|---|
| popular | 1301248 2 Aile Arasında | 1368337 오디세이 | 8 → 0 | 0.95/0.57/0.57 → 1.00/0.56/0.56초 | 0.001 → 0.002초 | 3 → 3 |
| my_ott | 969681 스파이더맨: 브랜드 뉴 데이 | 같음 | 3 → 0 | 2.57/2.05/1.98 → 2.41/1.78/1.92초 | 0.003 → 0.004초 | 43 → 39 |
| taste | 268 배트맨 | 같음 | 4 → 0 | 0.84/0.75/0.76 → 0.79/0.72/0.72초 | 0.003초 | 6 → 6 |
| classics | 1560520 배트맨: 나이트폴 파트 1 | 980431 아바타 아앙: 라스트 에어벤더 | 2 → 0 | 0.56/0.56/0.55 → 0.54/0.54/0.54초 | 0.002초 | 6 → 6 |
| genres (878) | 1003596 어벤져스: 둠스데이 | 1400940 클레이페이스 | 4 → 0 | 0.73/0.56/0.54 → 0.53/0.54/0.56초 | 0.001 → 0.002초 | 3 → 3 |
| curation (space) | 687163 프로젝트 헤일메리 | 같음 | 0 → 0 | 0.63/0.56/0.55 → 0.55/0.55/0.54초 | 0.002초 | 3 → 3 |
| similar (157336) | 8337 화성인 지구정복 | 같음 | 6 → 0 | 0.56/0.55/0.56 → 0.55/0.54/0.53초 | 0.002 → 0.001초 | 3 → 3 |

- 호출 수에는 캐시를 비운 상태의 `/configuration` 1회가 포함된다.
- 추가 확인:
  - 추천형 7종 모두 변경 후 20편 전원이 기준을 충족한다.
  - 7종 모두 다음 페이지가 20편이고 1페이지와 겹치지 않는다. `has_next=true`.
  - HTTP로 확인한 홈 10편이 더보기 20편의 앞 10편과 같다 (6개 섹션과 similar).
  - 유사작 목록에 원본 영화 157336은 없다.
- my_ott: 반환 20편 모두 컨테이너에서 실제 `/watch/providers` KR flatrate를 다시 조회했다. 20편 모두 netflix(8)로 확인됐다.
- popular 첫 작품 오디세이(1368337)의 상세 `GET /api/movies/1368337`은 200이고 한국어 줄거리를 반환했다.
  - 줄거리 시작 부분: "10년간 이어진 트로이 전쟁을 승리로 이끈 영웅…".
- 변경 전 첫 작품 `2 Aile Arasında`(1301248)는 검색·상세에 그대로 남아 있다.
  - 상세 200 (overview 빈 값).
  - `GET /api/movies?q=2 Aile Arasında` → [1301248].
  - 일반 탐색 `GET /api/movies?sort=popular` 첫 페이지에 포함.
- taste:
  - 겹치는 16편 사이의 순서가 일부 바뀌었다. 각 소스 목록을 필터한 뒤 교차 병합하므로, 탈락 작품이 차례를 차지하지 않아 위치가 당겨진다.
  - discover 하한을 20표에서 100표로 올린 영향도 있다.
  - "소스별로 하나씩 번갈아" 규칙과 소스 안의 TMDB 순서는 유지된다.
- curation space: 변경 전 `total=172`(TMDB 값)에서 변경 후 `total=null`로 바뀌었다 (5절 규칙).
- 결과가 20편보다 적은 섹션은 이번 측정에서 없었다.

## 9. 응답 시간과 외부 호출 수

- 캐시 미스 3회의 차이는 0.1초 이내로, 측정 오차 수준이다. 첫 회가 느린 것은 커넥션 준비 때문이고 변경 전후 모두 같다.
- 캐시 적중 시 TMDB 호출은 0회, 응답은 1~7ms다 (전후 동일).
- my_ott:
  - 첫 페이지(20편)의 TMDB 호출이 43회에서 39회로 줄었다. 품질 탈락 후보의 OTT 조회가 빠졌기 때문이다.
  - 탐색 페이지 수는 같았다 (discover 2페이지).
- popular, genres, similar: 필터로 빠진 작품이 있어도 첫 20편 + 다음 1편이 TMDB 2페이지 안에서 채워져, 추가 페이지 조회는 없었다.
- 탐색 상한은 늘리지 않았다.
  - 통과율이 매우 낮은 목록은 25페이지까지 한 페이지씩 더 읽을 수 있다.
  - 이 최악의 경우는 테스트로 상한만 확인했다 (`test_scan_limit_and_truncation`). 실측 지연은 없다.

## 10. 정보 제공형과 개인 기록 보호 검증

- 실측: trending, now_playing, upcoming의 20편(trending 10편) ID와 순서가 변경 전후 완전히 같다.
  - 품질 기준 미달 작품도 그대로 남아 있다: trending 5편, now_playing 6편, upcoming 16편.
- HTTP 확인 (사용자 D):

  | API | 결과 |
  |---|---|
  | `/api/me/watched` | 200, 4편 (기존 기록 그대로) |
  | `/api/movies?q=` | 미번역 작품 검색됨 |
  | 일반 탐색 | 미번역 작품 포함 |

- 테스트: 23절 항목 모두 (6절 표).
- 품질 필터는 DB 저장이나 기록 발급의 조건이 아니다. 기록 API 코드는 변경하지 않았다.

## 11. Docker 및 DB 보존

```
$ docker compose build web && docker compose up -d web     # Built, Started
uid=10001(app) gid=999(app) groups=999(app)
live {"status":"ok"} 200 · ready {"status":"ok","database":"ok","migration":"ok"} 200
alembic current: 0001 (head) · alembic heads: 0001 (head)
```

- 변경 전후 DB 상태가 같다 (볼륨 `foglio_web-data` 유지, 초기화 없음):
  - users 15, sessions 19, movies 10, user_providers 19, favorite_artists 3, records 11.
  - 해시 `1eca568ff3d149c2` / `0afe9cc4ecf38f9f`.
- `integrity_check` ok, `foreign_key_check` 0.
- `docker compose logs --tail=100 web` 13줄: 토큰 0, `traceback|authorization|bearer|foglio_session=|password` 0, error 0.
- 홈, 탐색, 검색, 상세, 유사작, 관람 목록 API 모두 200.

## 12. A 담당자 전달 사항

- 품질 기준은 홈 추천형 6종(popular, my_ott, taste, classics, genres, curation)과 영화 상세의 비슷한 영화에만 서버에서 적용된다.
- API 경로와 공개 DTO는 그대로다 (`MovieSummary`, `SectionItem`에 필드 추가 없음).
- 화면 처리:
  - 프론트에 별도 품질 필터를 추가하지 말고, 서버가 준 순서를 그대로 표시한다.
  - 추천형 목록의 결과 수가 줄 수 있다.
- 전체 건수:
  - 추천형 목록은 이제 대부분 `total=null`, `total_pages=null`이다 (예: curation도 172 → null).
  - PR #17은 이미 null 전체 건수를 `has_next`로 처리하고 있어 코드 변경이 필요 없다. diff에서 nullable 처리와 `has_next=false` 중단 검증을 확인했다.
- `has_next`와 `truncated`의 의미는 기존과 같다.
- 정보 제공형 화면(trending, now_playing, upcoming, artists)에는 미번역·포스터 없는 작품이 계속 나온다. 누락 정보 대체 표시를 유지해야 한다.
- 국내 OTT 정보가 없어도 my_ott 외 추천형 섹션에서는 정상 작품일 수 있다.
- 일반 탐색, 검색, 상세, 필모그래피, 개인 기록은 필터가 없다.
- 실제 화면 연동 검증은 A 담당자에게 넘긴다.

## 13. FGL-09/10 재사용 방법

- `app.services.quality.recommendable(parse_movie(raw))` 하나로 추천형 품질을 판정한다.
- ID와 성인 여부는 `parse_movie`(양의 정수 ID가 아니면 `TmdbBadResponse`)와 `unique_movies`가 처리한다.
- FGL-09 키노 AI:
  1. 모델이 제안한 ID를 Web 서비스가 TMDB 목록·상세로 조회한다 (`parse_movie`).
  2. `recommendable`로 판정한다.
  3. 관람작을 제외한다 (`UserMovieRecord`, 홈 taste와 같은 방식).
  4. OTT 추천이면 `kr_watch_providers` + `offer_list(..., "flatrate")`로 KR 정액제를 확인한다.
- FGL-10 AI 취향 분석: 같은 판정에 미관람 조건과 `report_revision` 검증(FGL-08 `taste_context`)을 더한다.
- AI 서비스는 Web 내부 API로 검증된 후보만 받는다. 이번 작업에서 AI 코드나 내부 API는 만들지 않았다.

## 14. 설계 차이와 팀 결정 필요 사항

| 항목 | 구현 | 팀 확인 |
|---|---|---|
| total | 필터가 있는 목록은 모든 TMDB 페이지를 읽었을 때만 정확한 total, 그 외 null | 지시서 18절 그대로. 추천형 화면에서 건수 표시가 사라진다 |
| discover 추천 목록의 투표 하한 | genres에 `vote_count.gte=100`을 TMDB 조건으로 추가. taste discover는 20 → 100. 서버 필터와 같은 기준이라 결과는 같고 빈 페이지 탐색만 준다 | 해당 discover 캐시 키(파라미터)가 바뀐다. 기존 캐시는 TTL로 자연 만료 |
| curation의 TMDB 조건 | 변경 없음 (lingering·visual 1000표, space 200표 ≥ 100) | 없음 |
| taste 병합 위치 | 필터 후 교차 병합이라 탈락 작품이 차례를 쓰지 않는다 | 규칙은 유지 |
| 줄거리 한글 판정 | 한글 음절 1자 이상 | 휴리스틱 (2절 한계) |
| popular 한국어 제목 우선 | 정렬 조건으로 쓰지 않음 | 지시서 9절대로. 필요하면 후속 검토 |
| 유사작 상세 오류 격리 | 기존대로 상세와 별도 API (상세 본문은 영향 없음) | 없음 |

## 15. 미검증 사항

- 품질 미달 작품의 취향 리포트·즐겨찾기 회귀 테스트: FGL-08 미병합으로 main에 API가 없어 실행하지 않았다.
- Frontend 실제 화면 연동 E2E: 미실행 (A 담당자 몫).
- 통과율이 매우 낮은 목록에서 25페이지를 순차 조회할 때의 실측 지연: 이번 실데이터에서는 발생하지 않아 측정하지 못했다.
- Notion 01·03·07과 FGL-05/06-A 업데이트 문서는 이번에 다시 열지 않았다. 정책은 지시서 본문을 기준으로 했다. PR #17은 diff만 확인했다.
- PR 생성, main 병합: 하지 않았다 (Codex 검수 후). FGL-09-B는 시작하지 않았다.

## 16. 커밋 SHA, push 결과, 롤백

| 항목 | 값 |
|---|---|
| 구현 커밋 | `2958d75` `fix(movies): apply content quality policies to recommendations (FGL-06)` |
| 부모 | `4af0326` (origin/main) |
| push | `git push -u origin fix/FGL-06-popular-quality` → `* [new branch] fix/FGL-06-popular-quality -> fix/FGL-06-popular-quality` (일반 push) |
| 커밋 전 점검 | `git diff --check`, `git diff --cached --check` 통과. 작업 파일 7개만 stage했고 토큰 형태 문자열 0건 |

- 이 SHA 기록은 별도 증적 커밋으로 추가했다.
- main push, 병합, force push, PR 생성은 하지 않았다.
- 롤백:
  - 이 브랜치의 커밋을 revert하거나 이전 이미지로 재배포한다.
  - 스키마·migration·저장 데이터 변경이 없으므로 DB 조치는 필요 없다.
  - 캐시는 메모리 TTL이라 재시작으로 비워진다.
