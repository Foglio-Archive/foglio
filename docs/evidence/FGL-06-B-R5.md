# FGL-06-B-R5 — 최종 품질 정책 보완 및 통합 검증

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현·테스트: Claude Code · 최종 검수: Codex (예정)
- 브랜치: `fix/FGL-06-popular-quality` (기존 브랜치 재사용, 새 브랜치 없음)
- 이전 증적:
  - [FGL-06-B-R3.md](FGL-06-B-R3.md)
  - [FGL-06-B-R4.md](FGL-06-B-R4.md)
  - 두 문서는 수정하지 않았다. 과거 측정값도 그대로 남아 있다.

## 1. 작업 목적

R4 Codex 검수 결과와 사용자 확정 정책을 반영하는 FGL-06 콘텐츠 품질 개선의 마지막 작업이다.

- 개봉 예정작의 투표 수 제한을 제거했다.
- 이를 위해 공통 함수 `recommendable()`을 재사용하고 `min_votes` 인자를 추가했다.
- Trending에서 추가 페이지 장애가 날 때의 처리를 보완했다.

## 2. 사용자 확정 품질 정책

| 대상 | 제목 | 포스터 | 한국어 줄거리 | 최소 투표 수 |
|---|---|---|---|---|
| 개봉 예정작 (upcoming) | 필수 | 필수 | 필수 | **없음** |
| 나머지 9종 | 필수 | 필수 | 필수 | 100 |

- 나머지 9종: popular, my_ott, taste, classics, genres, curation, similar, trending, now_playing.
- 모든 대상에서 영화 ID 검증, 성인 작품 제외, 중복 제외를 그대로 유지한다.
- 개봉 예정작은 다음도 기존과 같다:
  - 국내 일반 극장(type 3) 개봉일이 KST 오늘 이후인 작품만.
  - 개봉일 오름차순.
  - 후보 조회는 TMDB 5페이지까지.
- 검색, 탐색, 상세, 필모그래피, 홈 artists, 기록, 티켓, 별점, 리포트에는 필터를 적용하지 않는다 (R3/R4와 같음).

## 3. Codex R4 검수 지적 사항

| 지적 | R5 조치 |
|---|---|
| 개봉 예정작에 투표 수 100건 기준을 적용하면 노출 작품이 크게 준다 (R4 실측 22편 중 4편) | 사용자 결정으로 upcoming만 투표 수 제한을 없앴다 (7, 8절) |
| Trending에서 앞 페이지에 통과작이 없고 이후 페이지가 실패하면 200 빈 목록이 나온다. 외부 장애가 "추천작 없음"으로 보인다 | 통과작이 하나도 없는 상태의 실패는 502/503으로 반환한다 (9절) |

## 4. 최신 main SHA

- 통합한 main: `bf4f435` (`Merge pull request #21 …/feat/FGL-08-report-artists`).
- 작업 완료 후 `git fetch origin --prune`으로 다시 확인했다:
  - `origin/main`은 여전히 `bf4f435`다.
  - `git merge-base --is-ancestor origin/main HEAD` 성공.
  - `git log HEAD..origin/main` 0건.

## 5. 병합 결과 및 충돌 여부

| 항목 | 값 |
|---|---|
| 작업 전 | 작업 트리 깨끗. 로컬 = 원격 브랜치 = `c02d6b6` (R4 증적 커밋) |
| main에만 있던 커밋 | FGL-08-A 연동 (`0158dea`, `ecbd3ac`, `658476c`, #21 병합 `bf4f435`). Frontend 파일만 변경 (47개 파일, `frontend/tests/fgl08.e2e.mjs` 신규). `services/`와 `docs/contracts/`는 변경 없음 |
| 통합 | `git merge origin/main` (일반 merge) → `8e2ec78` |
| 충돌 | **없음** |

R5 변경 전 기준선 (병합 직후):

```
$ cd services/web
$ .venv/Scripts/ruff check .                        → All checks passed!
$ .venv/Scripts/ruff format --check .               → 74 files already formatted
$ .venv/Scripts/python -m pytest --collect-only -q  → 636 tests collected
$ .venv/Scripts/python -m pytest -q -rsx            → 636 passed in 118.74s
```

main에서 추가된 백엔드 테스트는 없다. 기준선은 R4와 같은 636개다.

## 6. 변경 파일

| 파일 | 변경 |
|---|---|
| `services/web/app/services/quality.py` | `recommendable(movie, *, min_votes=RECOMMENDATION_MIN_VOTES)`. 기본값 100 유지 |
| `services/web/app/services/home.py` | `upcoming()`만 `recommendable(m, min_votes=0)` 사용. `trending()`의 실패 조건을 `if not read`에서 `if not top`으로 변경. docstring 갱신 |
| `services/web/tests/test_quality.py` | R5 테스트 추가, R4 upcoming 테스트 기대값 수정 (11절) |
| `docs/evidence/FGL-06-B-R5.md` | 이 문서 |

- 스키마, migration, API 경로, DTO, Frontend, AI, Game은 변경하지 않았다.

## 7. 공통 품질 함수 변경

```python
def recommendable(movie: dict, *, min_votes: int = RECOMMENDATION_MIN_VOTES) -> bool:
    ...
        and movie["vote_count"] >= min_votes
```

- 키워드 전용 인자를 하나 추가했다.
- 바꾸지 않은 것:
  - 다른 호출부 (기본값 100 사용).
  - 제목, 포스터 경로(`_IMAGE_PATH`), 한국어 줄거리 검사.
  - `parse_movie()`의 `vote_count` 정규화 (int가 아니면 0).
  - ID와 성인 작품 검사 위치.
- 품질 검사 자체는 HTTP 호출도 DB 접근도 하지 않는다.
- upcoming 전용 품질 함수를 따로 만들지 않았다.

## 8. 개봉 예정작 투표 수 제한 제거

처리 순서:

1. `scan_pages("/movie/upcoming")` (5페이지 상한, 응답 구조 검증).
2. 성인 작품 제외, 중복 제거.
3. `recommendable(m, min_votes=0)` (제목, 포스터, 한국어 줄거리).
4. 통과한 작품만 `/release_dates` 조회.
5. KR type 3 개봉일이 KST 오늘 이후인 작품만 남긴다.
6. 개봉일순으로 정렬한다.
7. 페이지를 나눈다.

- 품질 미달 작품은 여전히 `/release_dates`를 조회하지 않는다.
- 조회 실패 처리(일부 실패는 `truncated`, 전부 실패는 502/503)와 캐시 정책은 그대로다.
- 투표 수 0인 작품은 기존 DTO 규칙대로 `rating=null`이다.

## 9. Trending 장애 처리 변경

```python
except TmdbError:
    if not top:   # R4: if not read
        raise
    failed = True
    break
```

| 상황 | R4 | R5 |
|---|---|---|
| 1페이지 장애 | 502/503 | 502/503 |
| 이후 페이지 장애, 통과작 없음 | **200 빈 목록** | **502/503** |
| 이후 페이지 장애, 통과작 있음 | 200 부분 결과, truncated | 같음 |
| 모든 페이지 정상, 통과작 없음 | 200 빈 목록 | 같음 |
| 5페이지 상한 도달, 남은 페이지 있음 | 200, truncated, total null | 같음 |
| 10편 확보 | 200, total 10 | 같음 |

- 바뀌지 않은 동작:
  - TMDB 상대 순서와 필터 후 순위 1~10.
  - 5페이지 상한, day/week 캐시 분리.
  - `get_list`의 실패 미캐시.
  - TMDB 클라이언트의 재시도와 동시 요청 공유.

## 10. 기존 품질 정책 보호

- 9종의 투표 수 100건 기준:
  - `test_the_other_sections_keep_the_vote_floor`가 9종 각각에서 99표 작품은 빠지고 100표 작품은 남는지 확인한다.
  - 실제 TMDB에서도 9종 결과에 투표 수 미달 작품이 0건이다 (18절).
  - trending과 now_playing 결과의 최소 투표 수는 각각 124, 107이다.
- 비필터 대상 보호: R3/R4 테스트를 그대로 유지했고 모두 통과한다.
  - `test_search_and_browse_are_unchanged`
  - `test_favorite_artist_movies_are_unchanged`
  - `test_records_and_detail_keep_low_quality_titles` (기록, 티켓, 별점, 리포트)
  - `test_taste_context_contract_after_the_merge`
  - `test_home::test_personal_fields_never_leak_between_users`
  - report와 artists 격리 테스트.

## 11. 신규 및 수정 테스트 목록

`tests/test_quality.py`: 61개 → 86개 (+25). 전체는 636개 → **661개**다.

| 테스트 | 개수 | 대응 ID |
|---|---|---|
| `test_policy_a_without_the_vote_floor[votes-0/votes-99/no-poster/bad-poster/foreign-overview/no-title/english-title]` | 7 | Q-03~Q-09. 각 케이스에서 Q-01(기본 99 실패)과 Q-02(기본 100 통과)도 함께 단언 |
| `test_the_other_sections_keep_the_vote_floor[9종]` | 9 | 6.4 (9종 99/100 경계) |
| `test_trending_outage_with_nothing_found_is_an_error[page1/page2/page4 × 503/502]` | 6 | T-01~T-05 (실패한 페이지에서 조회 중단) |
| `test_trending_outage_after_some_titles_is_partial[503/502]` | 2 | T-06, T-07 (`truncated=true`, `total=null`, `total_pages=null`, `has_next=false`) |
| `test_trending_recovers_after_an_outage` | 1 | T-09 (정상 상한, 통과작 0 → truncated), T-10 (장애 후 회복, 1~10위) |

수정한 테스트 `test_upcoming_filters_before_the_date_lookup`:

- R4에서는 99표 작품이 제외된다고 기대했다. R5 정책에 따라 0, 1, 99, 100표 작품이 모두 포함되도록 기대값을 바꿨다.
- 기존 단언(줄거리, 포스터 미달 작품 제외와 `/release_dates` 미호출, 날짜순)은 유지했다.
- 다음 확인을 추가했다:
  - 제목 없음, 성인, 잘못된 포스터 확장자 제외.
  - 페이지 간 중복 작품을 한 번만 조회.
  - 투표 0표 작품의 `rating=null`.
  - 장애 시 503 (정상 빈 목록과 구분).

R5 요구 ID별 대응:

| ID | 테스트 |
|---|---|
| U-01~U-04 (0/1/99/100표 포함) | `test_upcoming_filters_before_the_date_lookup` |
| U-05~U-08 (줄거리, 포스터, 제목, 성인 제외) | 같은 테스트 |
| U-09 (페이지 간 중복) | 같은 테스트. 작품 6이 두 페이지에 있어도 1회 조회, 1회 노출 |
| U-10, U-11 (미달 작품 조회 생략, 0표 통과작 조회) | 같은 테스트 |
| U-12~U-14 (KR 개봉일 없음, 이미 개봉, KST 경계) | `test_home::test_upcoming_uses_kr_theatrical_date_and_kst_today` |
| U-15 (개봉일 오름차순) | 위 두 테스트 |
| U-16, U-17 (5페이지 상한, 홈 = 더보기) | `test_upcoming_empty_limit_and_home_row` |
| U-18, U-19 (일부 또는 전체 조회 실패) | `test_home::test_upcoming_lookup_failure_is_not_a_missing_date` |
| U-20 (빈 목록과 장애 구분) | `test_upcoming_empty_limit_and_home_row` (빈 목록은 `state=empty`), `test_upcoming_filters_before_the_date_lookup` (장애는 503) |
| T-08 (정상, 통과작 없음 → 200 빈 목록) | `test_trending_scan_limit_and_short_lists` (R4) |
| T-11 (TOP 10 1~10위) | `test_trending_ranks_follow_the_filter`, `test_trending_pages_keep_ranks` (R4), `test_home::test_trending_top_ten_with_fixed_ranks` |
| T-12 (day/week 분리) | `test_trending_day_and_week_are_cached_apart` (R4) |

- T-05 "연속 여러 페이지 모두 미달 후 장애"는 page4 케이스다 (1~3페이지 미달, 4페이지 장애).
- 503은 TMDB 클라이언트가 재시도한다. 그래서 테스트는 요청 횟수가 아니라 요청한 페이지 번호 집합(1..실패 페이지)을 확인한다.

## 12. 변경 전 회귀 검출 결과

`quality.py`와 `home.py`만 병합 직후 상태(`8e2ec78`, R4 코드)로 되돌리고 R5 테스트 파일을 실행했다. 이후 R5 코드를 복원하고 `git diff`로 확인했다.

```
$ .venv/Scripts/python -m pytest -q tests/test_quality.py -p no:randomly
13 failed, 73 passed
```

| 실패 테스트 | 원인 |
|---|---|
| `test_upcoming_filters_before_the_date_lookup` | R4 코드가 0, 1, 99표 작품(6, 7, 3)을 제외했다. 실제 결과는 100표 작품 4와 1, 2편뿐이었다 (pytest: `(4, '2026-12-20') != (3, '2026-12-12')`, 기대값보다 3편 적음) |
| `test_policy_a_without_the_vote_floor[7개]` | R4 `recommendable()`에 `min_votes` 인자가 없어 `TypeError`가 났다 |
| `test_trending_outage_with_nothing_found_is_an_error[page2/page4 × 503/502]` (4개) | R4 코드가 통과작 0편 상태의 이후 페이지 장애를 **200 빈 목록**으로 반환했다 |
| `test_trending_recovers_after_an_outage` | 같은 이유 (첫 요청이 503이 아니라 200) |

변경 전에도 통과한 보호 테스트:

| 테스트 | 이유 |
|---|---|
| `…nothing_found…[page1-*]` | 1페이지 장애는 R4도 오류였다 |
| `test_trending_outage_after_some_titles_is_partial[*]` | 부분 결과는 R4부터 지원했다 |
| `test_the_other_sections_keep_the_vote_floor[*]` (9개) | 9종의 기준은 바뀌지 않아야 한다 |

- 기존 R3/R4 테스트도 모두 통과했다.

## 13. 전체 pytest 및 Ruff 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .                        → All checks passed!
$ .venv/Scripts/ruff format --check .               → 74 files already formatted
$ .venv/Scripts/python -m pytest --collect-only -q  → 661 tests collected
$ .venv/Scripts/python -m pytest -q -rsx            → 661 passed in 132.65s   # 1회차
$ .venv/Scripts/python -m pytest -q -rsx            → 661 passed in 128.87s   # 2회차
```

- 661 = R4 636 + R5 신규 25. main 추가분은 0이다.
- skip과 xfail은 0건이다. 삭제한 테스트는 없다.

## 14. Frontend 정적 검사 결과

`frontend/`에서 `package.json`의 스크립트를 그대로 실행했다.

| 명령 | 결과 |
|---|---|
| `npm run lint` | eslint 오류·경고 출력 없음 |
| `npm run typecheck` | `✓ Types generated successfully`, `tsc --noEmit` 통과 |
| `npm run build` | `✓ Compiled successfully`, 빌드 성공 |

코드 확인 (수정 없음):

- `components/home/HomeSections.tsx:78`
  - trending은 서버가 준 `item.rank`를 표시하고, 받은 개수만큼 카드를 그린다.
  - 다음 버튼은 5편 이하이면 비활성이다.
- `HomeSections.tsx:88-89`
  - 개봉 예정 행은 `dDay(item.kr_release_date)`를 캡션으로 쓴다.
  - 평점을 표시하지 않으므로 0표(`rating=null`)여도 영향이 없다.
- `PosterRow.tsx:25`의 `yearAndRating`은 `rating === null`이면 평점을 생략한다 (기존 대체 표시).
- `DiscoverView.tsx:34, 78`: 개봉 예정 더보기는 홈 섹션 `upcoming`을 쓰고 개봉일순으로 표시한다.
- Frontend 자체 품질 필터나 순위 재계산은 없다.

## 15. E2E 및 브라우저 확인 결과

`frontend/tests/fgl08.e2e.mjs`는 **실행하지 않았다.** 사유:

- 실행 방식:
  - `npm` 스크립트가 없다.
  - 이미 로그인된 Playwright `page`를 받는 모듈(`verifyFgl08(page)`)이다 (`docs/evidence/FGL-08-A.md` 155행).
- 실행 조건: 다음 데이터를 미리 준비한 전용 계정이 필요하다.
  - 관람 3편, 러닝타임 합계 448분.
  - 즐겨찾기 2명(525 포함).
  - 스크립트 69~70행에서 이 값을 고정 단언한다.
  - 기존 검증 계정 D와 E는 이 조건과 다르다.
  - 계정을 새로 만들고 로그인하려면 사용자의 계정 생성과 인증 절차가 필요하다.
- 부작용:
  - 실행하면 `docs/evidence/FGL-08-A/*.jpg`(A 담당자 증적 이미지)를 덮어쓴다.
  - 그러면 A의 파일을 수정하게 된다.

실제 브라우저 화면도 확인하지 않았다 (로그인 세션 필요). 대신 다음을 확인했다:

- 재빌드한 frontend 컨테이너의 같은 출처 rewrites(`127.0.0.1:3000/api/...`)와 Web 직접 호출(`:8000`)을 사용자 D로 비교했다.

| 섹션 | 상태 | ID | 결과 |
|---|---|---|---|
| trending day | 200/200 | 같음 | 1~10위, total 10, 최소 투표 124 |
| trending week | 200/200 | 같음 | 1~10위, total 10 |
| now_playing | 200/200 | 같음 | 20편, `total=null`, `has_next=true`, 최소 투표 107 |
| upcoming (`page_size=30`) | 200/200 | 같음 | 21편, total 21, `state=normal`. 개봉일 정렬 OK (2026-12-16 ~ 2027-01-06). 0표 12편 (`rating=null` 12), 100표 미만 17편 |

- 응답 필드 집합은 기존 `SectionItem`과 같다.
- Frontend 수정이 필요한 문제는 발견하지 못했다.
- A 담당자의 브라우저 확인 항목은 21절에 있다.

## 16. Docker 검증 결과

```
$ docker compose config --quiet              → OK
$ docker compose build web frontend          → Image foglio-web Built, Image foglio-frontend Built
$ docker compose up -d web frontend          → web Healthy, frontend Started
$ docker compose exec -T web id              → uid=10001(app) gid=999(app)
GET :8000/api/health/live   200 {"status":"ok"}
GET :8000/api/health/ready  200 {"status":"ok","database":"ok","migration":"ok"}
GET :3000/health/live 200 · :3000/health/ready 200 · :3000/ 200
$ docker compose exec -T web alembic current → 0001 (head)
```

- 장르 19개, OTT 8개, 활성 국내 OTT 매핑 7개.
- `docker compose logs --tail=200 web` 64줄:
  - `traceback|authorization|bearer|foglio_session=|password|otp|토큰 형태` 0건.
  - 5xx 0건, error·exception 0건.
- `docker compose down -v`와 `docker volume rm`은 실행하지 않았다.

## 17. DB 보존 결과

- 볼륨 `foglio_web-data`, `/data/foglio.db`.
- 재빌드 전 상태 (정렬된 전체 행 SHA-256 앞 16자):

| 테이블 | 행 | 해시 |
|---|---|---|
| users | 15 | e5533ec5a215fdda |
| sessions | 19 | e9282b1708983328 |
| user_providers / user_genres | 19 / 16 | 1eca568ff3d149c2 / a7470e1cf319264f |
| user_movie_records | 11 | db961f094c88d7b3 (watched 11, bookmarked 0, rated 2, tickets 11) |
| favorite_artists | 3 | 2c4cc8566d7b42c3 |
| movies / movie_genres | 11 / 29 | a1096ce55f6b67cf / 373aa126a9f9d34c |
| people / movie_credits | 116 / 122 | caa4b156a4e64cd3 / 89bb94c8c4d9a67b |
| genres / providers | 19 / 8 | 2f57421fd241569e / 903a97b2d94bc5f2 |

- 무결성: `integrity_check` ok, `foreign_key_check` 0, alembic `0001`.
- R4 최종 상태와 비교하면 users, movies, people 해시가 R4 증적의 재빌드 전 값과 다르다.
  - R4 검증(사용자 E의 티켓 번호, 29751 스냅샷)으로 생긴 변경이다. R4 증적 16절에 기록돼 있다.
- 비교 결과:
  - R5 재빌드 직후: 위 표와 `diff` 결과 **모든 행 수와 해시가 같다**.
  - 기능 검증을 모두 마친 뒤 다시 비교해도 같다.
  - R5 검증은 읽기 전용 호출만 했으므로 사용자, 기록, 즐겨찾기 데이터가 전혀 바뀌지 않았다.

## 18. 실제 TMDB 변경 전후 결과

- 방법:
  - 컨테이너 안에서 실제 서비스 함수를 사용자 D로 호출했다.
  - 변경 전은 R4 이미지, 변경 후는 R5 이미지다. 같은 날 약 30분 간격이다.
  - 미달 판정은 TMDB 원본에 같은 규칙을 적용했다.

### 18.1 개봉 예정작 R4/R5 비교

| 항목 | R4 증적 보고 | R5 실제 측정 |
|---|---:|---:|
| 국내 개봉 예정 후보 | 22편 | 22편 |
| 투표 수 100건 이상 | 4편 | 4편 |
| 한국어 줄거리 보유 | 21편 | 21편 |
| 포스터 보유 | 22편 | 22편 |
| 최종 노출 가능 작품 | 4편 | **21편** |
| 투표 수 0건 포함 작품 | 0편 | 12편 |
| 투표 수 1~99건 포함 작품 | 0편 | 5편 |
| `/release_dates` 호출 수 | 5회 | 23회 |
| 캐시 미스 응답 | 약 0.7초 (오늘 R4 이미지 재측정 0.82/0.86/0.92초) | 1.30/1.23/1.24초 |

같은 스냅샷으로 비교했다 (`scan_pages` 결과 하나에 두 규칙 적용, 2026-12-10 KST):

- TMDB 후보 24편, truncated 아님, 개봉일 조회 오류 0건.
- 국내 예정 22편 중 노출 작품: R4 규칙 4편, **R5 규칙 21편**.
- R5에서도 제외된 국내 예정작은 1편(1820088)이다. 한국어 줄거리가 없다.
- 개봉일 조회 대상: R4 규칙 5편, R5 규칙 23편.
  - 후보 24편 중 줄거리 미달 1편은 조회하지 않는다.
  - 23편이 각각 1회씩 조회되고 중복 조회는 없다.

### 18.2 개봉 예정작 조건 검증 (R5 HTTP 응답 21편)

- 21편 모두 제목, 포스터 URL, 한국어 줄거리를 갖고 있다. 미달 사유 집계에는 투표 수만 나온다 (정책상 허용).
- 성인 작품 0, 중복 ID 0.
- 국내 개봉일 2026-12-16 ~ 2027-01-06으로 모두 KST 오늘(2026-12-10) 이후다. 오름차순 정렬이 맞다.
- 홈 10편이 더보기 앞 10편과 같다. 2페이지(20편 기준)는 1편이고 겹침이 없다.
- 투표 100건 미만 작품 17편이 정상 포함됐다 (0표 12편).

### 18.3 기존 9개 기능 확인 (R5 이미지)

| 섹션 | 결과 | 미달 | 중복 | 홈 10 = 더보기 앞 10 | 2페이지 편수/겹침 | 첫 작품 (R4 이미지와 같음) |
|---|---|---|---|---|---|---|
| popular | 20 | 0 | 0 | 예 | 20/0 | 오디세이 |
| my_ott | 20 | 0 | 0 | 예 | 20/0 | 스파이더맨: 브랜드 뉴 데이 |
| taste | 20 | 0 | 0 | 예 | 20/0 | 배트맨 |
| classics | 20 | 0 | 0 | 예 | 20/0 | 아바타 아앙: 라스트 에어벤더 |
| genres (878) | 20 | 0 | 0 | 예 | 20/0 | 클레이페이스 |
| curation (space) | 20 | 0 | 0 | 예 | 20/0 | 프로젝트 헤일메리 |
| similar (157336) | 20 | 0 | 0 | 예 | 20/0 | 화성인 지구정복 |
| trending day | 10 | 0 | 0 | 예 | - | 은행 털이 가이드 |
| trending week | 10 | 0 | 0 | 예 | - | 클레이페이스 |
| now_playing | 20 | 0 | 0 | 예 | 8/0 | 헝거게임 50번째 추첨의 날 |

- 미달 0은 투표 100건 기준을 포함한 결과다.
- upcoming 예외가 now_playing과 trending에 적용되지 않았음을 확인했다.
  - now_playing 원본 후보 40편 중 투표 수만 미달인 작품이 13편 있는데, 모두 결과에 없다.
  - trending day는 원본 20편 중 5편, week는 4편이 같은 경우이고, 역시 결과에 없다.

### 18.4 Trending 실데이터

- day와 week 모두 1페이지에서 10편을 확보했고 순위는 1~10으로 이어진다.
- TMDB 원본 상대 순서를 유지한다 (R4와 같은 첫 작품, 같은 순서).
- `total=10`. 홈 5편과 더보기 순위가 같다.
- 실제 TMDB 장애는 일부러 만들지 않았다. 502/503과 복구는 11절의 자동화 테스트로 확인했다.

### 18.5 보호 대상 실측 (사용자 D, HTTP)

| 대상 | 결과 |
|---|---|
| 일반 장르 탐색 `/api/movies?genre_ids=878` | 200, 20편 중 투표 100 미만 4편 포함 |
| 홈 artists | 200, 20편 중 투표 100 미만 5편 포함 |
| `/api/people/525/movies` | 200 |
| `/api/me/report`, `/api/me/artists` | 200 |

## 19. 성능 및 호출 수 비교

캐시를 비운 상태(미스)와 채운 상태(적중)에서 각각 3회씩, 사용자 D로 측정했다.

| 기능 | R5 전 (R4 이미지) 미스 | R5 미스 | 적중 (R5) | 호출 수 (전 → 후) |
|---|---|---|---|---|
| upcoming | 0.82/0.86/0.92초 | 1.30/1.23/1.24초 | 0.003~0.004초 | 8 → 26 (`/release_dates` 5 → 23, 목록 2페이지) |
| trending day | 0.42/0.36/0.35초 | 0.44/0.37/0.37초 | 0.001~0.002초 | 2 → 2 (1페이지) |
| trending week | 0.49/0.36/0.36초 | 0.44/0.36/0.50초 | 0.001초 | 2 → 2 (1페이지) |
| popular | 0.99/0.55/0.55초 | 1.08/0.60/0.56초 | 0.001~0.002초 | 3 → 3 |
| my_ott | 2.59/1.98/1.78초 | 2.37/1.85/1.96초 | 0.004초 | 39 → 39 (OTT 조회 36) |
| now_playing | 0.60/0.61/0.61초 | 0.63/0.55/0.55초 | 0.002~0.003초 | 3 → 3 |

| 개인 API (HTTP, R5) | 응답 시간 |
|---|---|
| `/api/me/report` | 0.028 / 0.013 / 0.013초 |
| `/api/me/artists` | 0.50 (재시작 후 첫 호출) / 0.013 / 0.011초 |
| `/api/people/525/movies` | 0.011 / 0.011 / 0.011초 |

- 첫 회 미스가 느린 것은 커넥션 준비 때문이다.
- upcoming:
  - 캐시 미스 응답이 약 0.4초 늘었다. 개봉일 조회가 5회에서 23회로 늘었기 때문이다.
  - 조회는 기존 스레드 풀에서 병렬로 하고, 결과는 기존 TTL로 캐시된다.
  - 노출 작품을 늘리려면 필요한 비용이라 허용 범위로 판단했다.
  - 조회 상한은 늘리지 않았다 (5페이지, 최대 약 100편). 같은 작품의 개봉일을 중복 조회하지 않는다 (11절 U-09, 18.1절).
- 나머지 기능은 호출 수가 같고, 시간 차이는 측정 오차 범위다.
- 상한, 캐시 TTL, 동시 요청 공유는 변경하지 않았다:

  | 대상 | 상한 |
  |---|---|
  | upcoming, trending | 5페이지 |
  | now_playing | 25페이지 |

## 20. Notion 반영 사항

Notion 문서는 직접 수정하지 않았다. 아래 내용을 최종 검수 후 일괄 반영한다.

| 문서 | 반영할 내용 |
|---|---|
| 01 요구사항·와이어프레임 | 홈 TOP 10은 품질 기준을 통과한 트렌딩 작품이다 (10편 미만 가능). 개봉 예정작은 투표 수와 무관하게 제목, 포스터, 한국어 줄거리가 있는 국내 극장 개봉 예정작이다. 신작이라 평점이 없을 수 있다 |
| 03 API 설계 §4.1 | 아래 목록 참고 |
| 07 개발 규칙·작업 계획 | 품질 기준은 `quality.recommendable()` 하나로 관리하고, 예외는 `min_votes` 인자로만 표현한다 (별도 함수 금지) |
| 08 테스트·운영 | R5 테스트 ID(Q/U/T)와 대응 테스트(11절). 개봉 예정작은 캐시 미스 시 개봉일 조회가 약 23회 (모니터링 포인트) |
| 10 개발 업데이트 | FGL-06-B-R5 완료: 개봉 예정작 투표 수 제한 제거(실측 4편 → 21편), Trending 장애 처리 보완, FGL-06 품질 개선 최종 |

03 API 설계 §4.1에 반영할 내용:

- 품질 필터 대상 10종.
- upcoming은 투표 수 제한이 없고, 나머지 9종은 100건 이상.
- 제목, 포스터, 한국어 줄거리는 공통 기준.
- trending:
  - 필터 후 순위, 최대 5페이지 조회.
  - 통과작이 없는 상태에서 외부 장애가 나면 502/503.
  - 일부 통과작을 확보한 뒤 장애가 나면 부분 결과와 `truncated=true`.
- upcoming의 국내 개봉일 조건은 그대로다.
- 검색, 기록, 통계에는 필터를 적용하지 않는다.
- 경로와 DTO 변경 없음.

## 21. A 담당자 전달 사항

- API 경로와 DTO는 바뀌지 않았다. Frontend 자체 품질 필터는 적용하지 않는다.
- 개봉 예정작:
  - 노출 작품이 크게 늘었다 (실측 4편 → 21편).
  - 투표 0건인 신작이 포함되며, 이때 `rating=null`, `vote_count=0`이다.
  - 홈 개봉 예정 행은 D-day 캡션을 써서 영향이 없다.
  - 평점 캡션을 쓰는 곳(`yearAndRating`)은 null이면 평점을 생략한다 (현재 코드 그대로).
- D-day 계산(`kr_release_date`, KST)은 그대로다.
- Trending:
  - 순위는 서버 `rank`를 그대로 쓴다 (현재 코드 그대로). 10편 미만일 수 있다.
  - 통과작 없이 외부 장애가 나면 이제 502/503이 온다. 기존 오류 화면과 재시도 버튼으로 처리된다.
- 정상 빈 목록은 `200 + state=empty`이고, 장애는 502/503이다.
- `total=null`, `has_next`, `truncated` 계약은 기존과 같다.
- 브라우저 확인 요청:
  - 홈 개봉 예정 행: 0표 신작 포스터와 D-day.
  - 개봉 예정 더보기: 21편, 개봉일순.
  - 오늘·이번 주 탭 전환.
- `fgl08.e2e.mjs`는 B 측에서 실행하지 않았다 (15절). A 환경에서 다시 실행해 주기를 요청한다.
- Frontend 코드 수정이 필요한 문제는 확인되지 않았다.

## 22. 미완료 및 미검증 사항

- `frontend/tests/fgl08.e2e.mjs` 미실행 (사유는 15절).
- 실제 브라우저 화면 검증 미실행. 대신 코드 확인, lint·typecheck·build, frontend 프록시 HTTP 비교를 했다.
- 실제 TMDB 장애 상황의 502/503과 복구: 장애를 일부러 만들지 않았다. 자동화 테스트로만 확인했다.
- 개봉 알림 대상 판정 기능은 아직 구현되지 않아 보호 검증 대상이 없다.
- Notion은 수정하지 않았다 (20절).
- PR 생성, main 병합, FGL-09-B, FGL-10-B, 티켓 이미지 작업은 하지 않았다.

## 23. 커밋 및 push 결과

| 항목 | 값 |
|---|---|
| 병합 커밋 | `8e2ec78` `Merge origin/main into fix/FGL-06-popular-quality (FGL-06-B-R5)` (부모 `c02d6b6`, `bf4f435`) |
| R5 구현 커밋 | `5e36b3b` `fix(home): exempt upcoming films from vote threshold and harden trending errors (FGL-06)` |
| 구현 push | `git push origin fix/FGL-06-popular-quality` → `c02d6b6..5e36b3b` (일반 push, fast-forward) |
| 증적 커밋 | `docs(evidence): record FGL-06-B-R5 final regression checks` (이 문서. SHA는 최종 보고에 기록) |
| 커밋 전 점검 | `git diff --check` 통과. 작업 파일만 stage했고 토큰 형태 문자열 0건 |

- force push, PR 생성, main 병합은 하지 않았다.
