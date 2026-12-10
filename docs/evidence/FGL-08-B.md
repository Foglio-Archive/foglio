# FGL-08-B — 아티스트·개인설정·취향 리포트 API 구현 증적

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현: Claude Code · 검토: Codex (예정)

## 1. 작업 기준 커밋 및 브랜치

- 브랜치: `feat/FGL-08-artists-report`
- 기준: `origin/feat/FGL-07-records` `758e171`
- 분기 이유:
  - FGL-07-B PR #16은 열려 있고 아직 병합되지 않았다 (`gh pr view 16`: `state=OPEN`, `mergedAt=null`).
  - 그래서 지시서 2절의 "병합되지 않은 경우" 절차에 따라 `git switch -c feat/FGL-08-artists-report origin/feat/FGL-07-records`로 분기했다.
  - `git merge-base --is-ancestor 758e171 HEAD`로 FGL-07-R1 커밋이 포함된 것을 확인했다.
- 자동으로 설정된 upstream(FGL-07 브랜치)은 `git branch --unset-upstream`으로 해제했다. FGL-07 브랜치로 잘못 push되는 것을 막기 위해서다.
- 작업 전 상태:
  - `git status`가 깨끗했고, 같은 이름의 브랜치는 로컬·원격 모두 없었다.
  - `git fetch origin --prune` 결과 `origin/main`은 `90b0da2`다 (PR #13, #14 병합).
- main의 새 변경(`9a4a884..90b0da2`)은 34개 파일이 모두 Frontend이고, `services/`·`docs/contracts/` 변경은 0건이다.
  - 그래서 이번 브랜치와 겹치는 파일이 없다.
  - FGL-07이 squash 병합된 뒤에는, 이 브랜치를 새 main 위로 정리할 때 FGL-07 커밋이 중복되지 않게 FGL-08 커밋만 옮겨야 한다 (14절).

확인한 문서:

| 문서 | 확인 범위 |
|---|---|
| Notion 03 API 상세 설계 | §1 공통, §3 DTO, §6 아티스트, §7 취향 리포트, §11.1 내부 API 계약 |
| Notion 04 SQLite DB 및 ERD | §4.3 people·movie_credits, §4.5 favorite_artists, §5 FK, §8 리포트·revision 매핑 |
| Notion 01 피그마 와이어프레임 | WF-10, WF-13, WF-14 |
| UPD-006 | FGL-07 R1 검수 결과 |

- 07 개발 규칙 §7.2는 열지 않았다. 지시서의 Git·검증·증적 규칙을 기준으로 따랐다.
- 저장소: `AGENTS.md`, `docs/evidence/FGL-05-B.md`, `FGL-07-B.md`, 기존 people, movies, home, records, snapshots 서비스와 테스트.

## 2. 구현 범위와 API 목록

| Method | API | 상태 | 응답 / 오류 |
|---|---|---|---|
| GET | `/api/people/{person_id}` | 기존 FGL-05. `/person` 조회만 `fetch_person()`으로 분리했고 동작은 같다 | PersonDetail (`favorite` 연동) |
| GET | `/api/people/{person_id}/movies` | 기존 FGL-05, 변경 없음 | Page\<FilmographyItem> |
| GET | `/api/me/artists` | **신규** | 200 ArtistPage. 422, 502/503 |
| PUT | `/api/me/artists/{person_id}` | **신규** | 200 FavoriteArtist. 404, 422, 502/503, 503 DB_BUSY |
| DELETE | `/api/me/artists/{person_id}` | **신규** | 204 (반복 가능) |
| GET | `/api/me/report?year=` | **신규** | 200 TasteReport. 422 |

- 개인 설정 API(FGL-04)는 변경하지 않고 기존 회귀 테스트로 확인했다. 8절의 `tests/test_account.py`를 참고한다.
- 홈 `artists` 섹션(FGL-06)은 이미 `favorite_artists`와 `people`을 읽고 있어서 코드는 바꾸지 않았다. API 기반 회귀 테스트만 추가했다.
- 공통 사항:
  - 인증·온보딩: `OnboardedUser`. 미인증은 401, 미완료는 409 `ONBOARDING_REQUIRED`.
  - CSRF(PUT/DELETE의 Origin 검사), 공통 오류 형식, `Cache-Control: no-store`를 그대로 쓴다.
  - `person_id`는 기존 `PersonId`(1~2³¹-1) 규칙을 따른다.

응답 형태 (실제 TMDB 응답, 5절 시나리오에서 발췌):

```json
// PUT /api/me/artists/525  → 200 FavoriteArtist
{"person": {"id": 525, "name": "크리스토퍼 놀란", "original_name": "Christopher Nolan",
            "profile_url": "https://image.tmdb.org/t/p/w185/7ROU8J8CymyVMotrNqDAkLNyTTV.jpg",
            "roles": ["director", "actor"]},
 "added_at": "2026-12-10T03:44:06Z", "watched_count": 3}

// GET /api/me/artists → ArtistPage = Page<FavoriteArtist> + counts
{"items": [...], "page": 1, "page_size": 20, "total": 2, "total_pages": 1,
 "has_next": false, "truncated": false, "counts": {"all": 2, "director": 1, "actor": 2}}
```

## 3. 변경 파일

| 파일 | 내용 |
|---|---|
| `services/web/app/api/artists.py` (신규) | `/me/artists` 3개, `/me/report` 라우터 |
| `services/web/app/schemas/artists.py` (신규) | FavoriteArtist, ArtistCounts, ArtistPage |
| `services/web/app/schemas/report.py` (신규) | TasteReport, GenreStat, MonthCount, TopArtist |
| `services/web/app/services/artists.py` (신규) | 등록·삭제 트랜잭션, 목록 필터·정렬·counts |
| `services/web/app/services/report.py` (신규) | 집계 `report_data()`, `revision()`, `taste_context()`, `taste_report()` |
| `services/web/app/services/people.py` | `fetch_person()` 분리 (상세와 즐겨찾기 등록이 함께 사용) |
| `services/web/app/main.py` | 라우터 등록 |
| `services/web/tests/test_artists.py` (신규) | 33개 |
| `services/web/tests/test_report.py` (신규) | 17개 |

- DB 스키마, migration 0001, 의존성, 설정, Frontend, AI, Game, Terraform은 변경하지 않았다.
- 새 테이블·컬럼은 없다. 리포트를 따로 저장하는 테이블도 없다.

## 4. 기존 코드 재사용

| 재사용 | 위치 | 용도 |
|---|---|---|
| `filmography()` | people (FGL-05) | 역할 판정(cast → actor, job=Director → director, 그 외 crew → other), 영화별 병합, 성인 작품 제외, 관람 수 교집합 |
| `fetch_person()` | people (이번에 분리) | `/person` 조회, id 일치 검증. 404는 TmdbNotFound, 불일치는 502 |
| `_pool`, `_safe`, `page_of`, `image_bases`, `image_url`, `text` | movies | 동시성 8 제한 조회, 오류 수집, 공통 페이지, 공식 이미지 URL과 기본 주소 대체 |
| `begin_immediate`, `_locked_user` | core.db, records (FGL-04/07) | 한 번의 BEGIN IMMEDIATE와 잠금 안의 사용자 재확인(없으면 401) |
| `clock.to_db`, `clock.to_api` | core.clock | 저장(마이크로초 UTC), 응답(초 단위 UTC) |
| `PageNo`, `PageSize`, `PersonId`, `OnboardedUser`, `DbSession` | api, auth | 쿼리·경로 검증, 인증, 세션 |
| `home.artists` 섹션 | home (FGL-06) | 즐겨찾기 기반 홈 목록. 변경 없이 연결만 확인 |

## 5. 아티스트 등록 동시성 및 트랜잭션 정책

PUT `/api/me/artists/{id}` 처리 순서:

1. `uid = user.id`를 먼저 읽는다. `begin_immediate()`가 rollback으로 `user`를 만료시키기 때문이다 (FGL-07-R1).
2. 쓰기 잠금 밖에서 TMDB 데이터를 확보한다: `/person/{id}`(30분 캐시), `/person/{id}/movie_credits`, 이미지 설정.
   - 404는 404다.
   - 연결 장애는 503 `UPSTREAM_UNAVAILABLE`이다.
   - id 불일치, 빈 이름, 비정상 필모그래피는 502 `UPSTREAM_ERROR`다.
   - 어느 하나라도 실패하면 아무것도 쓰지 않는다.
3. `BEGIN IMMEDIATE` 후 사용자를 다시 확인한다.
4. `people`을 upsert한다:
   - `name`과 `profile_path`를 갱신한다.
   - `/person` 응답에는 `original_name`이 없어서, 영화 크레딧 스냅샷에서 저장된 원어 이름을 null로 덮지 않는다.
5. flush해서 FK 순서를 보장한다.
6. 즐겨찾기 행이 없을 때만 INSERT한다. 재등록은 처음 `added_at`을 유지한다.
7. 응답 DTO(역할, 관람 수, `added_at`)를 잠금 안에서 확정한 뒤 commit한다. 실패하면 인물 스냅샷과 즐겨찾기 모두 rollback된다.

- 같은 아티스트를 동시에 등록하면 PK(user_id, person_id)와 쓰기 잠금으로 직렬화된다. 결과는 1개 행이고 모든 응답의 `added_at`이 같다.
- rollback 후 ORM 객체를 읽는 경로가 없다. 경쟁 응답은 잠금 안에서 만들고, `expire_on_commit=False`라 commit 뒤에도 만료되지 않는다.
- DELETE: `uid`를 읽고 → `BEGIN IMMEDIATE` → 해당 사용자·인물의 즐겨찾기 행만 삭제 → commit. TMDB는 호출하지 않는다. people, movie_credits, 관람 기록은 그대로다.

GET `/api/me/artists`:

- 즐겨찾기와 저장된 인물, 관람 영화 ID를 DB에서 각각 한 번에 읽는다 (N+1 없음).
- 인물별 필모그래피는 기존 캐시와 동시성 8 제한으로 조회한다.
- 역할:
  - 필모그래피에 director 역할이 있으면 director, actor 역할이 있으면 actor다. 둘 다 있으면 `["director", "actor"]`.
  - 감독·배우 참여가 없고 기타 역할만 있으면 `["other"]`이며 전체 탭에만 나온다 (WF-14).
  - `known_for_department`는 쓰지 않는다.
- `watched_count`는 |내 관람 영화 ID ∩ 필모그래피 영화 ID|다. 영화 ID 집합이라 같은 영화의 감독·배우·여러 배역이 1편으로 계산되고, 관심 작품은 빠진다.
- `counts`는 역할 필터와 페이지네이션 전의 전체 즐겨찾기 기준이다.
- 필모그래피를 하나라도 확인할 수 없으면 기존 502/503을 반환한다. 0편으로 오인하지 않는다 (지시서 14절 기본 정책).
- 정렬 (먼저 정렬하고 필터를 적용한 뒤 페이지를 나눈다):

  | sort | 순서 |
  |---|---|
  | recent (기본) | `added_at`↓ (DB의 마이크로초 값) → person_id↑ |
  | name | 이름↑ (유니코드 순, 가나다) → `added_at`↓ → person_id↑ |
  | watched_count | 관람 수↓ → `added_at`↓ (WF-14 "동률 최근 등록순") → person_id↑ |

## 6. 통계 집계 규칙과 실제 계산 결과

`report_data()`는 모두 SQL 집계이며, 현재 사용자의 `status='watched'` 행만 대상으로 한다. 연도를 지정하면 `watched_date`(KST)가 `YYYY-01-01` 이상, 다음 해 `01-01` 미만인 행만 모든 항목에 똑같이 적용한다.

| 항목 | 계산 |
|---|---|
| watched_count | 기록 행 수. 기록은 (사용자, 영화)당 1행이라 재관람 PUT으로 늘지 않는다 |
| runtime_minutes / runtime_known_count | `sum(runtime_minutes)` / `count(runtime_minutes)`. 기록과 movies의 1:1 조인이라 행이 늘어나지 않는다. NULL은 합계에서 빠지고 관람 수에는 포함된다. 평균으로 채우지 않는다 |
| genres | 기록 × movie_genres × genres를 장르별 count. PK(movie_id, genre_id)라 영화당 장르는 1회다. 장르 미상 영화는 발생 횟수에 없다. 이름은 `name_ko`. 정렬은 count↓, 동률은 genre_id↑. 상위 N개로 자르지 않는다 |
| genre_count / genre_occurrences | 고유 장르 수 / 발생 횟수 합. `percentage = round(count / occurrences × 100, 2)`. 분모가 0이면 `genres=[]` |
| monthly | `substr(watched_date, 1, 7)`별 count. 연도를 지정하면 1~12월 12개(0 채움, 미래 월 포함), 전체는 실제 연월을 시간순으로 |
| available_years | 연도 필터 없이 전체 관람의 연도, 오름차순. 기록이 없으면 `[]` |
| top_artists | 기록 × movie_credits(actor, director만) × people로 `count(distinct movie_id)`. 정렬은 관람 수↓ → 이름↑ → person_id↑, 최대 3명. roles는 집계에 포함된 역할(director, actor 순). `profile_url`은 저장된 `profile_path`로 만들고 인물별 TMDB 호출은 없다 |

- TMDB 호출이 필요한 곳은 TOP3 이미지 기본 주소(`image_bases`)뿐이다.
  - TOP3가 비어 있으면 호출하지 않는다.
  - 장애가 나면 기존의 검증된 기본 주소를 쓴다. 이 경우도 테스트로 확인했다.
- 테스트로 확인한 계산 (`test_genres_runtime_and_no_join_fan_out`, 영화마다 감독 1명과 배우 2명 크레딧 포함):

  | 영화 | 장르 | 러닝타임 |
  |---|---|---|
  | A | SF, 드라마 | 169 |
  | B | SF, 액션 | 148 |
  | C | SF, 드라마 | 없음 |
  | D | 장르 없음 | 100 |

  → watched 4, runtime 417, known 3, genre_count 3, occurrences 6, SF 3 (50.0) · 드라마 2 (33.33) · 액션 1 (16.67).

- 실제 DB 대조 (사용자 D, 시나리오 15단계 이후 상태). 컨테이너 안에서 SQL 집계 없이 Python으로 원본 행을 세서 API와 비교했다:

  | 항목 | API | DB 원본 계산 |
  |---|---|---|
  | watched_count | 4 | 4 |
  | runtime_minutes | 623 | 623 |
  | runtime_known_count | 4 | 4 |
  | genre_count | 7 | 7 |
  | genre_occurrences | 12 | 12 |
  | 장르별 count (7종) | 일치 | 일치 |
  | TOP3 | (525, 3) (3895, 2) (2037, 2) | 같음 |
  | 비율 합계 | 100.0 | - |

## 7. Revision 생성 및 변경 검증

`revision(db, uid, year, data)`는 다음 입력의 canonical JSON(`sort_keys`, 공백 없음, `ensure_ascii=False`)을 SHA-256으로 해시한 hex 64자다.

| 입력 | 내용 |
|---|---|
| `v` | 입력 형식 버전 1 |
| `user` | 사용자 ID |
| `year` | 조회 연도 (전체는 null) |
| `report` | `report_data()` 결과. 이미지 URL이 아닌 `profile_path`라서 이미지 설정 응답에 따라 값이 바뀌지 않는다 |
| `watched` | 기간 내 관람의 (movie_id, watched_date, rating_half), movie_id 순 |
| `all_watched` | 전체 관람 영화 ID, 정렬. AI 추천의 관람작 제외용 |
| `genres`, `providers` | 선호 장르와 구독 OTT, 정렬 |

- 비밀번호, 토큰, 세션, OTP는 입력에 넣지 않는다. 요청 시각이나 DB 반환 순서의 영향을 받지 않는다.
- 같은 스냅샷 보장:
  - Web DB 엔진은 읽기에도 명시적 `BEGIN`을 쓰고 WAL이다.
  - `taste_context()`는 집계와 revision 입력을 commit 없이 한 읽기 트랜잭션에서 읽는다.
  - `test_report_and_revision_read_one_snapshot` 테스트: 리포트의 첫 쿼리 직후 다른 연결이 관람을 커밋해도 응답 전체(통계와 revision)가 커밋 전과 같다.
  - 이 테스트는 집계와 revision 사이에 `db.commit()`을 일부러 넣으면 실패한다. 직접 실행해 확인한 뒤 원상 복구했다.
- FGL-10 재사용: `taste_context(db, uid, year)`는 DB 원본 값과 revision을 돌려준다. `/internal/report/context`와 분석 전후 재검증에 그대로 쓸 수 있다. 내부 HTTP 엔드포인트는 구현하지 않았다.

| 검증 | 결과 |
|---|---|
| 같은 입력 반복 | 같음 (테스트, 실측 "repeat same rev: True") |
| 같은 데이터의 다른 사용자 / 다른 연도 | 다름 |
| 관람 등록 / 해제 | 변경. 해제 후 입력이 처음과 같으면 처음 값으로 돌아온다 |
| 별점 4.0 → 4.5 → 삭제 | 매번 변경. 삭제 후는 별점 등록 전 값과 같다 (결정적) |
| 구독 OTT, 선호 장르 변경 | 변경 |
| 통계에 쓰이는 영화 스냅샷 변경 (runtime) | 변경 |
| 다른 사용자가 다른 영화를 관람·평가 | 변화 없음 |

- 발견: 다른 사용자가 **같은 영화**를 관람 등록하면 공용 영화 스냅샷이 TMDB 최신값으로 갱신된다. 그 값이 이 사용자의 통계를 바꾸면 revision도 바뀐다. 통계가 실제로 달라졌으므로 맞는 동작이다 (11절).

## 8. 실행한 테스트 명령과 실제 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
72 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
538 passed in 99.89s (0:01:39)
$ .venv/Scripts/python -m pytest -q        # 2회차
538 passed in 100.14s (0:01:40)
```

- 538 = FGL-07-B-R1 기존 488 + 신규 50 (`test_artists.py` 33, `test_report.py` 17).
- 모두 가짜 TMDB 전송 계층만 써서 토큰 없이 실행된다.

지시서 15절 체크리스트:

| 영역 | 항목 | 테스트 |
|---|---|---|
| 등록·삭제 | 최초 등록 200 (인물 스냅샷과 즐겨찾기 저장) | `test_first_put_stores_the_person_and_the_favorite` |
| | 반복 등록 시 `added_at` 유지, 스냅샷 갱신, `original_name` 보존 | `test_repeat_put_keeps_added_at_and_refreshes_the_snapshot` |
| | 동시 등록 8건 → 1행 | `test_concurrent_puts_leave_one_row` |
| | 삭제 204, 반복 204, 다른 사용자·스냅샷·관람 기록 유지, TMDB 미호출 | `test_delete_only_removes_this_users_favorite` |
| | 등록 중 DB 오류 → 전체 롤백 | `test_failure_inside_the_transaction_rolls_everything_back` |
| | TMDB 404 / 장애 503 / id 불일치·빈 이름 502, 기존 스냅샷 보존 | `test_tmdb_errors_write_nothing[4]` |
| | 필모그래피 비정상 502, 아무것도 쓰지 않음 | `test_filmography_failure_is_not_registered` |
| | ORM 만료 재발 방지 (경쟁 INSERT 후 잠금 안의 행으로 응답, commit 직후 DELETE에도 정상 응답) | `test_put_race_answers_with_the_locked_row_and_survives_a_delete_after_commit` |
| | 401, 온보딩 409, CSRF 403, 잘못된 ID 422 | `test_auth_onboarding_csrf_and_ids` |
| 조회 | 역할 판정(감독, 배우, 겸업, 기타), counts, watched_count | `test_roles_counts_and_watched_counts` |
| | all/director/actor × recent/name/watched_count, counts가 필터와 무관 | `test_filters_and_sorts[6]` |
| | 페이지 간 중복 없음 | `test_pages_do_not_overlap` |
| | 필모그래피 `watched=yes` total과 일치 | `test_watched_count_matches_the_filmography` |
| | 관람 변경 시 수치 반영 | `test_watched_count_follows_watch_changes` |
| | 빈 목록, 사용자 격리 | `test_empty_list_and_isolation` |
| | 잘못된 쿼리 422 | `test_invalid_queries[5]` |
| | TMDB 장애 503 / 비정상 502 (0으로 반환하지 않음) | `test_unknown_filmography_is_an_error_not_zero[2]` |
| 리포트 | 0건 빈 통계 (전체, 연도) | `test_no_history_is_an_empty_report` |
| | 다중 장르 분모·비율, 고유 장르 수, 러닝타임 누락, 조인 중복 방지 | `test_genres_runtime_and_no_join_fan_out` |
| | 장르 동률 정렬, 비율 | `test_genre_ties_are_by_id_and_percentages_use_occurrences` |
| | 관심 제외, 사용자 격리 | `test_only_this_users_watched_rows_count` |
| | 연도 필터, 12개월, `available_years` 전체 유지 | `test_year_filter_months_and_available_years` |
| | KST 연말 경계(관람 API 14:59:59Z / 15:00:00Z) | `test_kst_year_boundary_through_the_watch_api` |
| | 잘못된 연도 422 | `test_invalid_year_is_422[5]` |
| | TOP3 상한·동점(이름, ID)·감독·배우 중복 방지·기타 역할 제외 | `test_top_artists` |
| | 즐겨찾기와 무관, 연도 적용, 후보 부족 | `test_top_artists_ignore_favorites_and_follow_the_year` |
| | TMDB 장애 중 200 | `test_report_works_while_tmdb_is_down` |
| revision | 동일·사용자·연도 | `test_revision_is_stable_and_scoped` |
| | 관람·별점·선호·스냅샷·타 사용자 | `test_revision_follows_every_input` |
| | 같은 스냅샷 | `test_report_and_revision_read_one_snapshot` |
| 회귀 | 인물 상세 favorite | `test_person_detail_favorite_follows_put_and_delete` |
| | 필모그래피 개인 관람·관심·별점 | `test_filmography_personal_fields` (+ FGL-05 `test_filmography_*`) |
| | 홈 아티스트 섹션 (등록, 중복 영화 1회, 관련 아티스트, 삭제 반영, 0명 설정 유도) | `test_home_artists_section_follows_favorites` |
| | 개인 설정 장르·OTT·닉네임 | 기존 `test_account.py`: `test_put_settings_atomic`, `test_put_providers_only_changes_providers`, `test_patch_me`, `test_users_do_not_see_each_others_settings` |
| | 인증, 영화, 홈, 기록 | 기존 488개 전체 통과 |

## 9. Docker 및 DB 보존 검증

```
$ docker compose build web && docker compose up -d web
foglio-web-1  ...  Up 6 seconds (healthy)  127.0.0.1:8000->8000/tcp
uid=10001(app) gid=999(app) groups=999(app)
live {"status":"ok"} 200
ready {"status":"ok","database":"ok","migration":"ok"} 200
alembic current / heads: 0001 (head) / 0001 (head)
```

DB 보존 (`foglio_web-data` 볼륨 유지, 삭제·초기화 없음):

- 재빌드 전후:
  - users 15, sessions 19, user_providers 19, records 11.
  - 해시 `1eca568ff3d149c2`(user_providers), `0afe9cc4ecf38f9f`(users) 동일.
- 검증 전후, 검증 사용자 D·E를 뺀 기존 행:
  - 즐겨찾기 1건 `477104769c19854c`, 관람 기록 1건 `31f2da70b1bf1365` 동일.
- `PRAGMA integrity_check` ok, `foreign_key_check` 0건.
- `docker compose restart web` 후:
  - ready 200.
  - D의 아티스트 목록, D의 리포트(revision 포함), E의 아티스트 목록이 재시작 전과 완전히 같다.
- 로그 71줄: 토큰 0, `traceback|authorization|bearer|foglio_session=|email_proof|password` 0, error/unhandled 0.

## 10. 실제 TMDB 통합 검증

- 기존 루트 `.env` 토큰을 사용했고, 값은 출력하지 않았다.
- 검증 사용자: FGL-07에서 만든 D(netflix, SF)와 E(disney_plus, 애니메이션)의 기존 세션.

| 단계 | 결과 |
|---|---|
| 2. 인물 상세 놀란(525) | 200 (1.28초, 최초 조회), favorite false, available_roles [actor, director, other] |
| 3. 감독 즐겨찾기 등록 | 200 (0.06초, 상세에서 캐시됨). 이름은 한국어 `/person`, `original_name`은 기존 크레딧 스냅샷 값 "Christopher Nolan"을 보존. roles [director, actor] (놀란의 카메오 출연 반영), watched_count 3 |
| 4. 반복 등록 | 200, `added_at` 같음 |
| 5. 목록 | [(525, 3편)], counts {all 1, director 1, actor 1} |
| 6. 배우 맷 데이먼(1892) 추가 | 200 (0.70초), [actor], 1편 (인터스텔라) |
| 6b. 역할별 | all [데이먼, 놀란] (최근순) / director [놀란] / actor [데이먼, 놀란]. counts {2, 1, 2}는 모든 탭에서 같다 |
| 6c. 놀란 필모그래피 `watched=yes` | 3편(다크 나이트, 인셉션, 인터스텔라) = watched_count 3 |
| 7–8. 프레스티지(1124) 관람, 별점 4.5 | 티켓 `000007`, 4.5 |
| 9. 목록 `sort=watched_count` | 놀란 4편, 데이먼 1편 (관람이 반영됨) |
| 10. 홈 artists | state normal, 179편. 인터스텔라의 related_artists는 [맷 데이먼(actor), 크리스토퍼 놀란(director)] (한 번만 표시) |
| 11. 전체 리포트 | 아래 표 |
| 12. 2026 리포트 | 12개월, 12월에 5. 전체 리포트와 revision이 다르다 (연도별). 반복 조회 시 revision이 같다 |
| 13. DB 원본 대조 | 모든 항목 일치 (6절) |
| 14. 별점 4.5 → 3.0 | revision 변경, 통계는 같음 |
| 15. 관람 해제 | 204. watched 5 → 4, runtime 754 → 623, revision 변경. 놀란 watched_count 4 → 3 |
| 16. 데이먼 즐겨찾기 삭제 ×2 | 204, 204. 상세 favorite false (놀란은 true 유지). 홈 179편 → 52편, 데이먼이 related_artists에서 사라짐 |
| 17. 사용자 E | 아티스트 counts 0, 리포트 watched 6, revision이 D와 다름. 놀란 상세 favorite false. E가 데이먼을 등록해도 D의 목록은 [525] 그대로 |
| 18. 재시작 | 9절대로 데이터 보존 |

11단계 전체 리포트 값:

| 항목 | 값 |
|---|---|
| watched_count | 5 |
| runtime_minutes / runtime_known_count | 754 / 5 |
| genre_count / genre_occurrences | 8 / 15 |
| genres | 범죄 3 (20.0), SF 3 (20.0), 드라마 2 (13.33), 액션 2, 스릴러 2, 모험 1 (6.67), 코미디 1, 미스터리 1 |
| monthly | [2026-12: 5] |
| top_artists | 크리스토퍼 놀란 4 (director), 마이클 케인 3 (actor), 크리스찬 베일 2 (actor), 모두 profile_url 있음 |
| 응답 시간 | 0.02초 |

검증 데이터는 개발 DB에 남겨 두었다:

- D: 즐겨찾기 놀란 1건, 프레스티지는 관람 후 해제.
- E: 즐겨찾기 데이먼 1건.
- 영화 스냅샷 1편(프레스티지), people 행 갱신(놀란, 데이먼).

## 11. 발견한 문제 및 수정 내용

| 문제 | 처리 |
|---|---|
| 새 브랜치가 FGL-07 원격 브랜치를 upstream으로 자동 추적 | `--unset-upstream`으로 해제. push는 `-u origin feat/FGL-08-artists-report`로 했다 |
| `/person`에 `original_name`이 없어 기존 원어 이름이 null로 덮일 위험 | upsert에서 `original_name`은 건드리지 않는다. 회귀 테스트 추가 |
| 테스트 DB(파일)를 테스트끼리 공유해, 다른 테스트가 저장한 인물·영화가 남아 있음 | 테스트마다 고유 ID 대역(7001~, 8101~)을 쓰고, 시드 헬퍼가 장르와 크레딧을 교체한다. 행 수 단언은 사용자로 한정한다 |
| 장르 동률 테스트 기대값을 잘못 작성 | 구현 규칙(동률 genre_id↑)에 맞게 테스트를 수정했다: 18 → 878 → 10749 |
| revision 테스트에서 "다른 사용자 변경 무관" 단언 실패 | 원인: 다른 사용자가 **같은 영화**를 관람하며 공용 스냅샷(runtime)이 갱신되어 이 사용자의 통계가 실제로 바뀌었다. 구현이 맞다. 테스트는 관련 없는 영화로 바꾸고 이 동작을 7절에 기록했다 |
| SQLAlchemy `distinct()` 컬럼식 경고 | `select(...).distinct()`로 수정 |

## 12. 설계 계약과 구현 차이

| 항목 | 구현 | 근거 / 팀 확인 |
|---|---|---|
| 아티스트 역할 `["other"]` | 감독·배우 참여가 없으면 `["other"]`이고 전체 탭에만 나온다 | WF-14 "기타 역할 인물은 전체 탭". 03 §6은 탭을 director/actor만 정의한다 |
| PersonDetail.roles | FGL-05 그대로 `known_for_department` 1개 (`available_roles`는 필모그래피 기반) | 지시서가 FGL-05 재작성을 금지했다. 즐겨찾기 목록의 roles는 필모그래피 기반이라 두 값이 다를 수 있다 (예: 놀란 상세 roles [director], 목록 [director, actor]). 통일 여부는 팀 확인 |
| 아티스트 목록 일부 실패 | 필모그래피 하나라도 실패하면 502/503 | 지시서 14절 기본 정책. 부분 결과(예: 항목별 `watched_count=null`) 계약이 필요하면 팀 검토 |
| `original_name` | `/person`에 없어서, 크레딧 스냅샷으로 저장된 적 없는 인물은 null (예: 맷 데이먼) | WF-14 영문 이름 표시는 값이 있을 때만 가능. 채우려면 `/person` en-US 추가 조회가 필요하다 (미구현) |
| 이름 정렬 | Python 문자열(유니코드) 순 | 한글은 가나다 순. 대소문자·로마자 혼합의 locale 정렬은 하지 않는다 |
| `available_years` 순서 | 오름차순 | 계약에 순서가 없다 |
| 장르 동률 | genre_id 오름차순 | 결정적 정렬을 위해 정했다 |
| 연도 범위 | 1900~2100, 그 외 422 | "비정상 연도"를 구체화했다 |
| 홈 아티스트 상한 | FGL-06 그대로 최근 등록 20명, 초과 시 truncated | 변경하지 않았다 |
| revision 형식 | SHA-256 hex 64자 | 불투명 문자열이며, 프론트는 비교만 해야 한다 |

## 13. A 담당자 전달 사항

- FavoriteArtist는 `{person: PersonSummary, added_at, watched_count}`다.
  - `person.roles`는 `director`, `actor`, 또는 `["other"]`(기타만)이다.
  - `added_at`은 초 단위 UTC다.
- ArtistPage는 공통 Page에 `counts {all, director, actor}`를 더한 것이다.
  - counts는 필터·페이지와 무관한 전체 기준이라 탭 숫자에 그대로 쓰면 된다.
  - 감독·배우를 겸한 인물은 두 탭 숫자에 모두 들어가고, all에는 한 번만 들어간다.
- `watched_count`는 인물의 전체 필모그래피 중 내가 관람한 고유 영화 수다. 역할 탭과 무관하고, 관심 작품은 빠진다.
- PersonDetail `favorite`:
  - PUT/DELETE 직후 상세를 다시 조회하면 바로 반영된다.
  - 하트 PUT은 200 FavoriteArtist, DELETE는 204(본문 파싱 금지, 반복 가능)다.
  - 오류: 404(없는 인물), 502/503(TMDB), 503 DB_BUSY.
- 리포트:
  - `year`를 생략하면 전체, 지정하면 그해 KST 관람일만이다. 연도 선택지는 `available_years`(전체 기준)를 쓴다.
  - `monthly`는 연도 지정 시 12개, 전체는 기록이 있는 연월만 시간순이다.
- 장르:
  - `genre_count`는 경험한 고유 장르 수다.
  - `genre_occurrences`는 영화별 장르 발생 횟수 합이자 도넛의 분모다.
  - `percentage = count / genre_occurrences × 100` (소수 2자리)이다.
  - 상위 3/6 + 기타 묶음과 색상은 프론트가 count로 계산한다.
- 러닝타임: `runtime_minutes`는 알려진 러닝타임 합이다. `watched_count - runtime_known_count`편이 누락됐다고 안내한다. 실제 시청 시간이 아니다.
- TOP3:
  - `top_artists[].id`로 `/api/people/{id}`(WF-10)에 진입한다.
  - `profile_url`이 null이면 대체 이미지를 쓴다.
  - 즐겨찾기와 무관한 관람 통계 순위다.
- 0건과 장애:
  - 리포트 0건은 200과 빈 통계다. 빈 상태를 표시하고 AI 버튼을 비활성화한다.
  - 리포트는 TMDB 장애 중에도 200이다.
  - 아티스트 목록의 502/503은 오류와 재시도 UI로 처리하고, 0편으로 표시하지 않는다.
- 다시 조회할 API:

  | 변경 | 재조회 |
  |---|---|
  | 관람·별점 | `/me/report`, `/me/artists` (watched_count), 상세, 필모그래피 |
  | 즐겨찾기 | `/me/artists`, 인물 상세, 홈 `artists` 섹션 |

- `revision`: 불투명 문자열로 비교만 한다. FGL-10 `/api/ai/taste` 요청에 그대로 보내면, 서버가 다르면 409 `REPORT_CHANGED`를 줄 예정이다 (FGL-10). 기간·관람이 바뀌면 기존 분석을 무효화한다.
- 프론트 타입 차이: `original_name`이 null일 수 있다. roles에 `other`가 올 수 있다. TOP3의 `roles`는 집계 역할만 담는다.

## 14. 미완료 및 미검증 항목

- FGL-07 PR #16이 병합되지 않아, 이 브랜치는 FGL-07 위에 있다. FGL-07 squash 병합 후에는 FGL-08 커밋만 새 main 위로 옮겨야 한다 (예: `git rebase --onto origin/main 758e171`). force push가 필요하면 팀 승인 후에만 한다.
- Frontend 연동 E2E: 미실행 (A 작업).
- 즐겨찾기가 수백 명일 때 목록 성능: 측정하지 않았다 (`ponytail:` 주석. 필모그래피 캐시 30분, 동시성 8).
- 아티스트 목록 부분 결과 계약: 정의하지 않았다 (12절, 팀 검토).
- `/internal/report/context` HTTP 엔드포인트, 서비스 인증, AI 분석: FGL-10 범위라 구현하지 않았다 (집계 함수만 분리).
- Notion 03, 04, 10에 반영할 내용(12절의 구현 기준)은 이번 작업에서 수정하지 않았다.
- 07 개발 규칙 §7.2 문서는 열어 보지 않았다.
- PR 생성, main 병합: 하지 않았다 (Codex 검토 후). FGL-09-B는 시작하지 않았다.

## 15. 커밋 SHA 및 push 결과

| 항목 | 값 |
|---|---|
| 구현 커밋 | `e1886bc` `feat(artists): implement favorite artists and taste reports (FGL-08)` |
| 부모 | `758e171` (`origin/feat/FGL-07-records`) |
| push | `git push -u origin feat/FGL-08-artists-report` → `* [new branch] feat/FGL-08-artists-report -> feat/FGL-08-artists-report` (일반 push, force 없음) |
| 커밋 전 점검 | `git diff --cached --check` 통과. DB, `.env`, 로그, 쿠키 파일 미포함. 토큰 형태 문자열 0건 |

- 이 SHA 기록은 별도 증적 커밋으로 추가했다.
- main push, 병합, PR 생성은 하지 않았다.

## 16. 롤백 방법과 기존 스키마 호환성

- 스키마 변경 없음 (revision 0001 그대로). 롤백은 이 브랜치의 커밋을 revert하거나 이전 이미지로 재배포하면 된다. DB 조치는 필요 없다.
- 롤백 후에도 이번 기능으로 생긴 `favorite_artists`와 `people` 행은 기존 스키마의 정상 데이터다. 기존 코드(홈 artists 섹션, 인물 상세 favorite)가 그대로 읽는다.
- revision은 저장하지 않는 계산값이라 롤백·재배포로 데이터가 남지 않는다. 입력 의미가 바뀌면 `REVISION_VERSION`을 올리면 된다.
