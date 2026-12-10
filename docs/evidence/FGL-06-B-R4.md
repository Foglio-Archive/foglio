# FGL-06-B-R4 — 콘텐츠 품질 필터 확대 및 최신 main 통합 검증

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현·테스트: Claude Code · 최종 검수: Codex (예정)
- 브랜치: `fix/FGL-06-popular-quality` (기존 브랜치 재사용, 새 브랜치 없음)

## 1. 작업 목적과 정책 변경 배경

- R3에서는 추천형 7종(popular, my_ott, taste, classics, genres, curation, similar)에만 공통 품질 필터를 적용했다. 순위·일정형(trending, now_playing, upcoming)은 정보 제공형으로 보고 제외했다.
- R4 정책: trending, now_playing, upcoming도 홈에서 사용자에게 노출되는 큐레이션이므로 같은 기준을 적용한다.
- 이로써 적용 대상은 10종이 된다.
- 함께 한 일:
  - 최신 main(FGL-08 아티스트·리포트, A의 장르 더보기 수정, FGL-07-A 연동)과 통합했다.
  - 전체 회귀, Docker, 실제 TMDB 검증을 수행했다.

## 2. 기존 R3 증적

- [docs/evidence/FGL-06-B-R3.md](FGL-06-B-R3.md)
- R3 커밋: 구현 `2958d75`, 증적 `d7f87b3`.
- R3 문서는 수정하지 않았다. R3 당시 결과(535 tests 등)는 그 문서에 그대로 남아 있다.

## 3. 최신 main 통합 결과

| 항목 | 값 |
|---|---|
| 작업 전 상태 | 작업 트리 깨끗. 로컬 HEAD = 원격 `origin/fix/FGL-06-popular-quality` = `d7f87b3` |
| `git fetch origin --prune` 후 main | `5ae2570` (`Merge pull request #19 …/feat/FGL-07-records-connect`) |
| main에만 있던 커밋 | FGL-08 `5f7cc20` (#18), A의 장르 더보기 `bc791d3` (#20), FGL-07-A 연동 (#17, #19) 등 |
| 통합 방식 | `git merge origin/main` (일반 merge, 이력 유지) → 병합 커밋 `938f9c7` |
| 충돌 | **없음** (자동 병합) |
| 확인 | `git merge-base --is-ancestor origin/main HEAD` 성공 |

R4 변경 전 기준 (병합 직후):

```
$ .venv/Scripts/ruff check .                → All checks passed!
$ .venv/Scripts/ruff format --check .       → 74 files already formatted
$ .venv/Scripts/python -m pytest --collect-only -q → 622 tests collected
$ .venv/Scripts/python -m pytest -q         → 622 passed in 101.60s
```

622 = FGL-07까지 488 + FGL-08 87 + R3 47 (예상 합계와 일치).

## 4. 병합 충돌 여부

없다. R3 품질 필터, FGL-07 기록, FGL-08 아티스트·리포트, A의 Frontend·장르 더보기 수정이 모두 그대로 유지됐다.

## 5. 변경 파일

| 파일 | 변경 |
|---|---|
| `services/web/app/services/home.py` | trending 재작성 (품질 필터, 최대 5페이지, 필터 후 순위). now_playing에 `keep=recommendable`. upcoming은 `/release_dates` 조회 전에 품질 필터 |
| `services/web/tests/test_quality.py` | R4 신규 테스트와 R3 테스트 3개 수정 (11절) |
| `docs/evidence/FGL-06-B-R4.md` | 이 문서 |

- `quality.py`(R3 `recommendable()`)는 그대로 재사용했다. 새 품질 함수는 없다.
- 스키마, migration, API 경로, DTO, Frontend, AI, Game은 변경하지 않았다.

## 6. 최종 품질 정책 적용표

| 기능 | 정책 | 적용 단계 |
|---|---|---|
| popular, genres, curation, similar | 공통 품질 필터 | R3 |
| my_ott | 공통 필터 → KR 정액제 확인 | R3 |
| taste | 모든 후보 소스에 필터, 관람작 제외 | R3 |
| classics | 필터 후 평점순, 관람작 제외 | R3 |
| **trending (day/week)** | 필터 후 TOP 10, 필터 후 순위 | **R4** |
| **now_playing** | 필터 후 원본 순서 | **R4** |
| **upcoming** | 필터 → 국내 개봉일 조회 → 개봉일순 | **R4** |
| 홈 artists, 일반 탐색·제목 검색·탐색 my_ott, 영화·인물 상세, 필모그래피, 아티스트 즐겨찾기, 관람·관심·티켓·별점, 취향 리포트, 개인 집계 | 미적용 | 유지 |

- 개봉 알림 대상 판정은 아직 구현되지 않은 기능이다 (해당 코드 없음).

## 7. Trending 순위와 조회 상한

- 경로: 기존 `/trending/movie/{day|week}`, `language=ko-KR`.
  - TMDB 목록 조회는 `get_list()`(목록 형식 검증 후 캐시)로 바꿨다. 그래서 요청에 `page`가 붙고 캐시 키가 달라졌다.
  - day와 week는 경로가 달라 캐시가 분리된다.
- 처리 순서:
  1. 페이지 1부터 하나씩 읽는다.
  2. 성인 작품 제외, 중복 제거, `recommendable()`을 적용한다.
  3. 통과작이 10편이면 멈춘다.
  4. 최대 `TRENDING_MAX_PAGES = 5`페이지(원본 후보 약 100편)까지만 읽는다.
- 순위:
  - 필터를 통과한 작품에 TMDB 상대 순서대로 1~10을 부여한다. 빈 번호가 없다.
  - 페이지가 바뀌어도 순위는 그대로다 (`page_size=5`면 1~5위, 6~10위).
  - 평점이나 투표 수로 다시 정렬하지 않는다.
- 결과가 10편 미만일 때:
  - TMDB 목록을 끝까지 읽었으면 정확한 total을 준다.
  - 5페이지 상한에 걸려 읽지 않은 페이지가 남았으면 `truncated=true`, `total=null`.
  - 부족한 자리를 미달 작품으로 채우지 않는다.
  - 10편을 확보하면 `total=10`이다.
- 오류:
  - 1페이지 실패는 기존과 같은 502/503이다.
  - 2페이지 이후 실패는 이미 읽은 결과만 쓰고 `truncated=true`로 표시한다 (기존 `scan_pages`와 같은 부분 실패 규칙).

## 8. Now Playing 적용 방식

- 기존 `/movie/now_playing`(`ko-KR`, `KR`)과 `upstream_page()`를 그대로 쓰고 `keep=recommendable`만 추가했다.
- 필터는 페이지를 자르기 전에 적용하고, 원본 순서를 유지한다.
- 상한은 기존 25페이지다.
- 읽지 않은 페이지가 있으면 `total=null`, `has_next`는 실제로 읽은 다음 유효 작품이 있을 때만 true다 (R3 공통 규칙).

## 9. Upcoming 적용 방식

처리 순서:

1. `/movie/upcoming`을 기존 `scan_pages`로 최대 5페이지 조회한다.
2. 성인 작품 제외, 중복 제거.
3. `recommendable()`.
4. **통과 작품만** `/release_dates`를 조회한다.
5. 국내 일반 극장(type 3) 개봉일이 KST 오늘 이후인 작품만 남긴다.
6. 개봉일 오름차순으로 정렬한다.
7. 페이지를 나눈다.

- 기존 부분 실패 계약을 유지한다: 일부 조회 실패는 `truncated`, 전부 실패는 502/503, 통과 후보가 없으면 정상 빈 목록.
- 조회 상한은 기존 5페이지 그대로다. 개봉 예정작 전용 예외 기준은 만들지 않았다 (18절에 실측 보고).

## 10. 기존 API 계약 유지

- 경로, 요청 파라미터, `SectionPage`/`SectionItem`/`MovieSummary` DTO는 바뀌지 않았다. 내부 `overview` 필드는 응답에 나오지 않는다 (테스트 C-02, C-03).
- 의미가 바뀐 점:
  - trending의 `rank`는 필터 후 순위다.
  - trending 결과가 10편 미만일 수 있다.
  - now_playing과 upcoming의 결과 수가 줄 수 있다.
  - now_playing의 `total`이 TMDB 값(예: 100)에서 null 또는 정확한 필터 후 수로 바뀐다.

## 11. 신규 및 수정 테스트

`tests/test_quality.py`가 47개에서 61개로 늘었다 (+14).

| ID | 테스트 |
|---|---|
| T-01~T-04 | `test_trending_ranks_follow_the_filter[day/week]`, `test_recommendation_lists_keep_only_policy_a[trending]` |
| T-05, T-06 | `test_trending_reads_on_until_ten_then_stops` (2페이지에서 10편 확보 후 중단) |
| T-07, T-08, T-09 | `test_trending_scan_limit_and_short_lists`, `test_trending_now_playing_and_upcoming_are_filtered_too` |
| T-10, T-11 | `test_trending_pages_keep_ranks` |
| T-12 | `test_trending_failures` (1페이지 503 → 503, 2페이지 503 → 부분 결과와 truncated) |
| T-13 | `test_trending_day_and_week_are_cached_apart` |
| | 기존 `test_home::test_trending_top_ten_with_fixed_ranks` 통과 |
| N-01, N-03 | `test_recommendation_lists_keep_only_policy_a[now_playing]` |
| N-02, N-04~N-08 | `test_now_playing_request_and_paging` (요청 조건, 추가 페이지, 홈 10 = 더보기 앞 10, 다음 페이지 없음, 25페이지 상한, 503) |
| U-01~U-04 | `test_upcoming_filters_before_the_date_lookup` (99표 제외, 100표 통과, 미달 작품 `/release_dates` 0회) |
| U-05~U-09 | 기존 `test_home::test_upcoming_uses_kr_theatrical_date_and_kst_today` (type 3, 지난 개봉 제외, KR 없음 제외, 날짜순, KST 경계) |
| U-10, U-13, U-14 | `test_upcoming_empty_limit_and_home_row` |
| U-11, U-12 | 기존 `test_home::test_upcoming_lookup_failure_is_not_a_missing_date` |
| C-01 | `test_recommendable_is_the_one_shared_check` |
| C-02, C-03 | `test_recommendation_lists_keep_only_policy_a` (페이지 키, `overview` 미노출) |
| C-04 | `test_search_and_browse_are_unchanged` |
| C-05, C-06 | `test_favorite_artist_movies_are_unchanged` |
| C-07, C-08, C-09 | `test_records_and_detail_keep_low_quality_titles`. R4에서 별점 등록과 `/api/me/report` 집계(미달 작품 포함, 관람 1편·169분) 단언을 추가했다 |
| C-10 | 기존 `test_home::test_personal_fields_never_leak_between_users`, `test_report::test_only_this_users_watched_rows_count`, `test_artists::test_empty_list_and_isolation` |
| A-10 | `test_taste_context_contract_after_the_merge` (신규: revision과 API가 같고 필드 집합이 같음) |

R3 테스트 수정 (R4 정책 변경에 해당하는 범위만):

- `test_information_lists_are_unchanged` → `test_trending_now_playing_and_upcoming_are_filtered_too`.
  - 같은 미달 작품이 이제 세 섹션에서 빠지는지 확인한다.
- `test_tmdb_total_is_not_reused_while_pages_are_unread`.
  - "필터 없는 목록은 TMDB total 유지"를 보는 비교 대상을 now_playing에서 일반 탐색 `/api/movies`로 바꿨다. now_playing이 이제 필터 대상이기 때문이다.
- `test_records_and_detail_keep_low_quality_titles`: 별점과 리포트 단언을 추가했다 (기준 강화).
- `SOURCE`에 trending과 now_playing을 추가해, 7종 공통 테스트가 9종에서 돌도록 했다.
- 즐겨찾기 아티스트, 검색, 필모그래피, 관람 기록 보호 테스트는 그대로다.

## 12. 변경 전 회귀 테스트 검출 결과

`home.py`만 병합 직후 상태(`938f9c7`)로 되돌리고 신규·수정 테스트를 실행한 뒤 R4 코드를 복원했다.

```
$ .venv/Scripts/python -m pytest -q tests/test_quality.py -p no:randomly
12 failed, 48 passed
```

| 실패 테스트 | 원인 |
|---|---|
| `recommendation_lists[trending]`, `[now_playing]` | 미달 작품이 그대로 노출됨 |
| `trending_now_playing_and_upcoming_are_filtered_too` | 같은 이유 |
| `trending_ranks_follow_the_filter[day]`, `[week]` | 같은 이유 |
| `trending_reads_on_until_ten_then_stops` | 같은 이유 |
| `trending_scan_limit_and_short_lists` | 같은 이유 |
| `now_playing_request_and_paging` | 같은 이유 |
| `upcoming_filters_before_the_date_lookup` | 같은 이유 |
| `upcoming_empty_limit_and_home_row` | 같은 이유 |
| `trending_pages_keep_ranks`, `trending_failures` | 이전 코드는 `page` 파라미터 없이 1페이지만 요청해서, 페이지별 응답을 주는 가짜 TMDB에서 `KeyError: 'page'`가 났다. 페이지 단위 조회 자체가 없던 동작이다 |

- 통과한 48개:
  - R3에서 이미 통과하던 테스트 (추천형 7종, 공통 함수, 보호).
  - `trending_day_and_week_are_cached_apart`: 기존에도 경로별 캐시라 통과.
  - C-01.
- A-10 테스트는 수정 전 측정 이후에 추가했다. 통합 계약 확인용이라 R4 변경과 무관하다.

## 13. 전체 테스트 실행 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .                      → All checks passed!
$ .venv/Scripts/ruff format --check .             → 74 files already formatted
$ .venv/Scripts/python -m pytest --collect-only -q → 636 tests collected
$ .venv/Scripts/python -m pytest -q -rsx          → 636 passed in 100.23s   # 1회차
$ .venv/Scripts/python -m pytest -q -rsx          → 636 passed in 95.11s    # 2회차
```

- 636 = 통합 직후 622 + R4 신규 14. skip과 xfail은 0건이다.
- Frontend (`frontend/`, `package.json` 스크립트 그대로):

  | 명령 | 결과 |
  |---|---|
  | `npm run lint` | eslint 오류 없음 |
  | `npm run typecheck` | `next typegen && tsc --noEmit` 통과 |
  | `npm run build` | 성공 |

  - E2E 스크립트는 `package.json`에 없어서 실행하지 않았다.

## 14. FGL-08 통합 회귀 검증

636개 전체 통과에 FGL-08 테스트 87개가 포함된다. 항목별 대응:

| ID | 검증 |
|---|---|
| A-01, A-02 | `test_people_snapshots::test_person_detail`, `test_artists::test_detail_and_favorite_roles_match[both/director/actor/other-only/none]` |
| A-03 | `test_people_snapshots::test_filmography_*`, `test_artists::test_filmography_personal_fields`. 실측 `/api/people/525/movies` 200, 66편 |
| A-04 | `test_artists::test_first_put_stores_the_person_and_the_favorite`, `test_roles_counts_and_watched_counts` |
| A-05 | `test_artists::test_delete_only_removes_this_users_favorite` |
| A-06 | `test_artists::test_home_artists_section_follows_favorites`. 실측 홈 artists 200, 52편 |
| A-07 | `test_report::test_genres_runtime_and_no_join_fan_out` 등 |
| A-08 | `test_quality::test_records_and_detail_keep_low_quality_titles`. 실측은 아래 |
| A-09 | `test_report::test_revision_follows_every_input` |
| A-10 | `test_quality::test_taste_context_contract_after_the_merge` |
| A-11 | `test_report::test_only_this_users_watched_rows_count`, `test_artists::test_empty_list_and_isolation` |
| A-12 | `test_people_snapshots::test_snapshot_is_atomic_and_idempotent`, `test_partial_failure_keeps_existing_snapshot` |

A-08 실측 (검증 사용자 E):

- 품질 미달 작품 29751(놀란 필모그래피 중 비추천 작품)을 관람 등록했다: 200, 티켓 `000007`.
- 리포트 `watched_count` 6 → 7, `runtime` 870 → 915.
- 관람을 해제(204)하자 6으로 돌아왔고 revision도 처음 값과 같아졌다.

## 15. 담당자 A Frontend 연동 확인

- A의 R3-01 수정 (`bc791d3`, PR #20): 홈 장르 더보기가 `frontend/lib/api/discover.ts`에서 `getHomeSection("genres", { genreId })`로 홈 섹션 API를 부른다.
  - 홈 장르 행과 더보기가 같은 API·같은 조건을 쓴다.
  - 일반 장르 탐색은 `collectionQuery.ts`의 `genre_ids` 파라미터로 `/api/movies`를 부른다.
- 코드 확인 결과:

  | 항목 | 위치 | 결과 |
  |---|---|---|
  | trending 순위 | `components/home/HomeSections.tsx:78` | 서버 `item.rank`를 표시한다 (`padStart(2,"0")`) |
  | 카드 수 | 같은 곳 | `items.map`으로 받은 수만큼 그린다. 10개 고정 아님 |
  | 다음 5개 버튼 | 같은 곳 80행 | `items.length <= 5`면 비활성 |
  | 자체 필터·재정렬 | - | 없음 (`recommendable`, `vote_count` 비교, 순위 재계산 없음) |
  | 스켈레톤 10개 | `DiscoverView.tsx:83`, `SearchView.tsx:81` | 로딩 상태 전용 |

- 실제 HTTP (재빌드한 frontend 컨테이너의 같은 출처 rewrites `http://127.0.0.1:3000/api/...` vs Web 직접 호출, 사용자 D):

  | 섹션 | 상태 | ID | 결과 |
  |---|---|---|---|
  | trending day | 200/200 | 같음 | rank 1~10, total 10 |
  | trending week | 200/200 | 같음 | rank 1~10 |
  | now_playing | 200/200 | 같음 | `total=null`, `has_next=true` |
  | upcoming | 200/200 | 같음 | 4편, total 4, `has_next=false` |

- 실제 브라우저 화면 확인(로그인 세션 필요)은 하지 않았다. A 담당자 확인 항목으로 넘긴다.
- Frontend 수정이 필요한 문제는 발견하지 못했다.

## 16. Docker 및 DB 보존 결과

- DB: 볼륨 `foglio_web-data`의 `/data/foglio.db`. 볼륨을 삭제하거나 초기화하지 않았다.
- 재빌드 전 기록 (정렬된 전체 행 SHA-256 앞 16자):

| 테이블 | 행 | 해시 |
|---|---|---|
| users | 15 | 52a380a06e1981a9 |
| sessions | 19 | e9282b1708983328 |
| user_providers | 19 | 1eca568ff3d149c2 |
| user_genres | 16 | a7470e1cf319264f |
| user_movie_records | 11 | db961f094c88d7b3 (watched 11, rated 2, tickets 11) |
| favorite_artists | 3 | 2c4cc8566d7b42c3 |
| movies / movie_genres | 10 / 28 | a612eed36aaa4ba8 / 0bd57c024aa4a73f |
| people / movie_credits | 107 / 111 | a86827702f11938e / e9da14e402168998 |
| genres / providers | 19 / 8 | 2f57421fd241569e / 903a97b2d94bc5f2 |

- 활성 KR OTT 매핑: 7개.
- `integrity_check` ok, `foreign_key_check` 0, alembic `0001`.

```
$ docker compose config --quiet                    → OK
$ docker compose build web frontend                → Image foglio-web Built, Image foglio-frontend Built
$ docker compose up -d web frontend                → web Up (healthy), frontend Up
uid=10001(app) gid=999(app) groups=999(app)
live {"status":"ok"} 200 · ready {"status":"ok","database":"ok","migration":"ok"} 200
alembic current: 0001 (head) · genres 19 · providers 8 · frontend / 200
```

- 재빌드 직후 (기능 검증 전) 위 표와 **모든 테이블 행 수와 해시가 같다** (`diff` 결과 차이 없음).
  - 확인 시점: 병합 이미지 재빌드 후와 R4 이미지 재빌드 후 두 번.
- 이후 기능 검증으로 생긴 변경은 검증 계정 E와 공용 스냅샷에만 있다:
  - movies 10 → 11 (29751 스냅샷).
  - movie_genres, people, movie_credits 증가 (같은 스냅샷).
  - users 해시 변경: E의 `next_ticket_no` 7 → 8.
  - user_movie_records와 favorite_artists는 해시까지 같다 (관람 해제로 원상 복구).
- `docker compose logs --tail=100 web` 57줄: 토큰 0, `traceback|authorization|bearer|foglio_session=|password|otp` 0, error·exception 0.

## 17. 실제 TMDB 변경 전후 비교

- 방법:
  - 컨테이너 안에서 실제 서비스 함수(`home.section`, `movies.similar`)를 사용자 D로 호출했다 (첫 페이지 20편, trending은 10편).
  - 변경 전은 병합 이미지(`938f9c7`), 변경 후는 R4 이미지다. 약 20분 간격.
- 미달 판정과 제외 사유:
  - TMDB 원본 응답으로 같은 규칙을 적용했다.
  - 제외 사유는 작품별 **독립 집계**다. 한 작품이 투표 수와 줄거리에 모두 걸리면 두 칸에 각각 센다.
  - 사유 집계는 변경 후 실행 때 읽은 원본 후보 전체 기준이다.
- 같은 스냅샷 여부: 10개 섹션 모두, 변경 전 결과 중 기준을 통과한 작품이 변경 후 목록에 같은 순서로 남아 있다.

### 17.1 신규 적용 기능

| 항목 | Trending day | Trending week | Now Playing | Upcoming |
|---|---|---|---|---|
| 필터 전 결과 수 (첫 페이지) | 10 | 10 | 20 | 20 (total 22) |
| 필터 후 결과 수 | 10 | 10 | 20 (2페이지 8, 합계 28) | 4 (total 4) |
| 필터 전 결과 중 미달 수 | 5 | 4 | 6 | 16 |
| 읽은 원본 후보 / 통과 | 20 / 11 | 20 / 13 | 40 / 26 | 24 / 5 |
| 투표 수 부족 (원본 후보) | 8 | 7 | 14 | 19 |
| 한국어 줄거리 부족 | 4 | 3 | 1 | 1 |
| 포스터 부족 | 0 | 0 | 0 | 0 |
| 첫 작품 (전 → 후) | 어벤져스: 둠스데이 → 은행 털이 가이드 | 어벤져스: 둠스데이 → 클레이페이스 | 어벤져스: 둠스데이 → 헝거게임 50번째 추첨의 날 | 어벤져스: 둠스데이 → 파더랜드 |
| TMDB 호출 수 (캐시 미스, 전 → 후) | 2 → 2 | 2 → 2 | 3 → 3 | 27 → 8 (`/release_dates` 24 → 5) |
| 응답 시간 (캐시 미스 3회, 후) | 0.48/0.41/0.34초 | 0.43/0.37/0.34초 | 0.62/0.58/0.58초 | 0.70/0.70/0.70초 (전 1.21/1.22/1.20) |
| 캐시 적중 | 0.001초 | 0.001초 | 0.001~0.002초 | 0.001~0.002초 |
| 순위 | 1~10 연속 | 1~10 연속 | - | - |

- 호출 수에는 캐시를 비운 상태의 `/configuration` 1회가 포함된다.
- trending day·week 모두 1페이지에서 10편을 확보해 추가 페이지를 읽지 않았다.

### 17.2 기존 추천 기능 재검증 (10종 전체, 변경 후)

| 섹션 | 결과 | 미달 | 중복 | 홈 10 = 더보기 앞 10 | 2페이지 (편수/겹침) |
|---|---|---|---|---|---|
| popular | 20 | 0 | 0 | 예 | 20/0 |
| my_ott | 20 | 0 | 0 | 예 | 20/0 |
| taste | 20 | 0 | 0 | 예 | 20/0 |
| classics | 20 | 0 | 0 | 예 | 20/0 |
| genres (878) | 20 | 0 | 0 | 예 | 20/0 |
| curation (space) | 20 | 0 | 0 | 예 | 20/0 |
| similar (157336) | 20 | 0 | 0 | 예 | 20/0 |
| trending day / week | 10 / 10 | 0 | 0 | 예 | 0 (TOP 10) |
| now_playing | 20 | 0 | 0 | 예 | 8/0 |
| upcoming | 4 | 0 | 0 | 예 | 0 |

- 미달 0은 제목, 포스터 경로, 한국어 줄거리, 100표 이상을 모두 확인한 결과다.
- 성인 작품은 `unique_movies`가 제외하고, 측정 스크립트에서도 성인 플래그를 별도로 확인했다.

### 17.3 보호 대상 실측 (사용자 D, HTTP)

| 대상 | 결과 |
|---|---|
| 일반 장르 탐색 `/api/movies?genre_ids=878` | 50편 중 투표 100 미만 6편 포함 (어벤져스: 둠스데이 0표, 듄: 파트 3 5표 등) |
| 제목 검색 `q=어벤져스: 둠스데이` | [1003596] |
| 상세 `/api/movies/1003596` | 200, vote_count 0 |
| 필모그래피 `/api/people/525/movies` | 66편, 비추천 작품 29751(2페이지)·789323(1페이지) 포함. 놀란 필모그래피의 감독·배우 참여작 중 비추천 37편 |
| 홈 artists | 52편 중 투표 100 미만 33편, 29751·789323·80337 포함 |
| 리포트 | 14절 A-08 (E: 미달 작품 관람 시 6 → 7) |

## 18. 개봉 예정작 투표 수 기준의 영향

`/movie/upcoming` 5페이지 스캔 결과 (실제 TMDB, 2026-12-10 KST):

| 항목 | 값 |
|---|---|
| TMDB 개봉 예정 후보 (전체 페이지, 성인·중복 제외) | 24 (TMDB 2페이지가 전부, truncated 아님) |
| 국내 극장 개봉일이 오늘 이후인 후보 | 22 |
| 그중 투표 100건 이상 | **4** |
| 그중 한국어 줄거리 있음 | 21 |
| 그중 포스터 있음 | 22 |
| 그중 공통 기준 모두 충족 | **4** (파더랜드 12-23, 천사의 알 12-30, 글로리아! 12-30, 와일드우드 2027-01-06) |
| 국내 예정 22편의 투표 수 분포 | 0표 13편, 1~3표 4편, 72, 106, 125, 384, 645 |

- 결론: 결과가 22편에서 4편으로 준 것은 거의 전부 **투표 수 100건 기준** 때문이다.
  - 22편 중 18편이 투표 수로 빠졌다.
  - 한국어 줄거리 부족은 1편, 포스터 부족은 0편이다.
- 기준은 완화하지 않았다. 개봉 예정작 전용 예외(예: upcoming은 투표 수 조건 제외)를 둘지는 팀이 결정할 사항이다 (22절).

## 19. 성능 및 외부 API 호출 수

| 기능 | 캐시 미스 (3회) | 캐시 적중 (3회) | 호출 수 / 조회 페이지 |
|---|---|---|---|
| popular | 1.19/0.55/0.54초 | 0.001초 | 3 (목록 2페이지) |
| trending day | 0.48/0.41/0.34초 | 0.001초 | 2 (1페이지) |
| trending week | 0.43/0.37/0.34초 | 0.001초 | 2 (1페이지) |
| now_playing | 0.62/0.58/0.58초 | 0.001~0.002초 | 3 (2페이지, 추가 페이지 없음) |
| upcoming | 0.70/0.70/0.70초 | 0.001~0.002초 | 8 (`/release_dates` 5회, 변경 전 24회) |
| my_ott | 2.43/1.84/1.89초 | 0.003~0.004초 | 39 (OTT 조회 36회) |
| taste | 0.73/0.72/0.72초 | 0.003초 | 6 |
| genres | 0.53/0.53/0.53초 | 0.002초 | 3 |

- 첫 회가 느린 것은 커넥션 준비 때문이다.

통합 후 개인 API 응답 시간 (HTTP 3회, 사용자 D):

| API | 응답 시간 |
|---|---|
| `/api/me/report` | 0.032 / 0.011 / 0.011초 |
| `/api/me/artists` | 0.011 / 0.008 / 0.010초 |
| `/api/people/525/movies` | 0.011 / 0.009 / 0.009초 (캐시 적중) |
| 필모그래피 캐시 미스 (190, 947, 1892) | 0.63 / 0.36 / 0.21초. 적중 시 0.010~0.012초 |

- 낮은 통과율 (가짜 TMDB, 자동화 테스트로만 확인. 실제 외부 지연은 재현하지 않음):

  | 섹션 | 상한 |
  |---|---|
  | trending | 5페이지 |
  | now_playing | 25페이지 |
  | upcoming | 5페이지, `/release_dates` 0회 |
  | my_ott (R3) | 5페이지, OTT 조회 0회 |

- 캐시 TTL, 동시 요청 공유, 오류 미캐시 정책은 변경하지 않았다.
  - trending은 `get_list`의 `list_page` 형식 검증 뒤에만 캐시한다.
  - day/week 캐시 분리는 테스트 T-13으로 확인했다.

## 20. 발견한 문제와 해결

| 문제 | 해결 |
|---|---|
| R3 테스트 2개가 trending·now_playing·upcoming을 "필터 제외" 대상으로 검증하고 있었다 | R4 정책에 맞게 수정했다 (11절). 검증 기준은 낮추지 않았다 |
| 병합 커밋 메시지에 저장소 커밋 규칙의 Co-Authored-By 줄이 빠졌다 | push 전에 병합 커밋 메시지만 amend로 보완했다 (`938f9c7`). 원격에 올라가지 않은 커밋이다 |
| 실측 필모그래피 조회 시 첫 페이지(50편)만 보고 29751이 없다고 판단할 뻔했다 | 2페이지까지 조회해 포함을 확인했다 |
| A-10(`taste_context`)을 직접 확인하는 테스트가 없었다 | 계약 테스트 1개를 추가했다 |

## 21. 미완료 및 미검증 사항

- 실제 브라우저 화면 검증(로그인 후 홈 TOP 10, 개봉 예정 D-day, 더보기)은 하지 않았다. Frontend는 코드 확인, lint·typecheck·build, 같은 출처 API 호출 비교까지만 했다.
- Frontend E2E 스크립트가 저장소에 없어 실행하지 않았다.
- 낮은 통과율에서 now_playing이 25페이지를 순차 조회할 때의 실제 지연: 실데이터에서 발생하지 않아 측정하지 못했다 (테스트로 상한만 확인).
- 개봉 알림 대상 판정 기능은 아직 없어서 해당 보호 검증은 대상이 없다.
- Notion 문서는 수정하지 않았다 (22절).
- PR 생성, main 병합: 하지 않았다. FGL-09-B, FGL-10-B, 티켓 이미지 작업은 시작하지 않았다.

## 22. Notion 반영 필요 사항

| 문서 | 반영할 내용 |
|---|---|
| 01 요구사항·와이어프레임 | 홈 TOP 10은 "품질 기준을 통과한 트렌딩 TOP 10"이다 (10편 미만 가능). 현재 상영작과 개봉 예정작은 품질 기준 통과작만 보이고, 개봉 예정이 없으면 빈 상태 |
| 03 API 설계 §4.1 | 품질 필터 대상 7종 → 10종. trending `rank`는 필터 후 순위, 최대 5페이지 조회. now_playing·upcoming 필터. upcoming은 필터 후 `/release_dates` 조회. 검증되지 않은 결과는 `total=null`. 검색·기록·리포트·artists는 미적용 |
| 07 개발 규칙·작업 계획 | `quality.recommendable()`이 홈 큐레이션 공통 기준이다 (FGL-09/10에서 재사용) |
| 08 테스트·운영 | R4 테스트 ID(T/N/U/C/A)와 대응 테스트(11절, 14절). 개봉 예정작 결과 수 모니터링 |
| 10 개발 업데이트 | FGL-06-B-R4 결과와 팀 결정 요청: **개봉 예정작에 투표 수 100건 기준을 유지할지** (현재 22편 중 4편만 노출) |

## 23. 담당자 A 전달 사항

- Frontend 자체 품질 필터는 필요 없다. 기존 API 호출 방식과 DTO는 그대로다.
- TOP 10:
  - 순위는 서버가 준 `rank`를 그대로 쓴다 (현재 코드가 그렇게 하고 있다).
  - 10편 미만일 수 있다. 카드 수를 10개로 고정하지 않는다 (현재 `items.map`, 다음 5개 버튼은 5편 이하일 때 비활성).
- 결과 감소:
  - 현재 상영작과 개봉 예정작은 결과가 줄 수 있다. 실측 시점 개봉 예정작은 4편이었다.
  - 0편이면 정상 빈 목록(200, `state=empty`)이다. 502/503 오류 화면과 구분한다.
- `total=null`, `has_next`, `truncated` 계약은 기존과 같다.
  - now_playing은 이제 `total=null`이 나올 수 있다 (이전에는 TMDB의 100).
- 개봉 예정작의 D-day는 기존대로 `kr_release_date`(KST)로 표시한다.
- 실제 브라우저 확인 요청:
  - 홈 TOP 10 오늘/이번 주 탭 전환.
  - 개봉 예정 4편과 빈 목록 표시.
  - 현재 상영작 더보기의 `total=null` 처리.
- 현재 확인한 범위에서 Frontend 코드 수정이 필요한 문제는 없다.

## 24. 커밋 및 push 결과

| 항목 | 값 |
|---|---|
| 병합 커밋 | `938f9c7` `Merge origin/main into fix/FGL-06-popular-quality (FGL-06-B-R4)` (부모 `d7f87b3`, `5ae2570`) |
| R4 구현 커밋 | `76aeb32` `fix(home): extend content quality policy to trending and release sections (FGL-06)` |
| 구현 push | `git push origin fix/FGL-06-popular-quality` → `d7f87b3..76aeb32  fix/FGL-06-popular-quality -> fix/FGL-06-popular-quality` (일반 push, fast-forward) |
| 증적 커밋 | `docs(evidence): record FGL-06-B-R4 integration and regression checks` (이 문서. SHA는 최종 보고에 기록) |
| 커밋 전 점검 | `git diff --check`, `git diff --cached --check` 통과. 작업 파일만 stage했고 토큰 형태 문자열 0건 |

- force push, PR 생성, main 병합은 하지 않았다.
- `git log --oneline origin/main..HEAD` 기준 이 브랜치의 main 대비 커밋은 R3 2개(`2958d75`, `d7f87b3`), 병합 `938f9c7`, R4 `76aeb32`, 증적 커밋이다.
