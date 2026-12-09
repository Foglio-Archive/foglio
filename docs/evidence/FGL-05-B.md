# FGL-05-B — TMDB 연동 및 영화·인물 API 구현 증적

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현: Claude Code · 독립 검수: Codex
- 브랜치: `feat/FGL-05-tmdb`
  - 기준은 `origin/feat/FGL-04-auth` `8f41944`다.
  - FGL-03 PR #9가 아직 OPEN이고 FGL-04도 main에 병합되지 않아서 인증 브랜치에서 분기했다.
  - 같은 이름의 로컬·원격 브랜치가 없음을 확인한 뒤 만들었다.

## 1. 작업 범위 및 기준 설계

- 기준 문서 (Notion, 작업 시작 시 조회):
  - 03. API 상세 설계 v1.3: §1.1 Page, §3 공통 DTO, §4.1·4.2 탐색·상세, §6 아티스트, §11 캐시·외부 HTTP.
  - 10. 개발 업데이트 UPD-001 (FGL-04 인증 전달, 검수 대기).
  - 저장소: `docs/evidence/FGL-03-B.md`, `FGL-04-B.md`, 기존 모델(`movies`, `people`, `movie_genres`, `movie_credits`, `user_movie_records`, `favorite_artists`, `providers`).
- 구현 범위: 엔드포인트 5개, TMDB 공통 클라이언트, 인메모리 캐시, OTT 매핑 동기화 도구, DB 스냅샷 공통 로직.
- 범위 밖으로 둔 것:
  - 홈 섹션(FGL-06-B).
  - 관람·관심·별점·티켓·즐겨찾기 변경 API.
  - Frontend, AI, Game 코드.
  - 스키마와 revision 0001 (변경 없음).

## 2. 변경 파일

| 파일 | 내용 |
|---|---|
| `services/web/app/clients/tmdb.py` (신규) | TMDB v3 클라이언트, 오류 타입, TTL 상수 |
| `services/web/app/core/cache.py` (신규) | 스레드 안전 TTL+LRU 캐시 |
| `services/web/app/schemas/movies.py` (신규) | Page, MovieSummary, MovieDetail, PersonSummary, ProviderAvailability, Trailer, PersonDetail, FilmographyItem |
| `services/web/app/services/movies.py` (신규) | 이미지 URL, 파싱, 개인화 일괄 조회, 검색·상세·비슷한 영화 |
| `services/web/app/services/people.py` (신규) | 인물 상세, 필모그래피 병합·필터·정렬 |
| `services/web/app/services/snapshots.py` (신규) | 영화·인물 스냅샷 조회와 원자적 저장 (후속 관람 등록용) |
| `services/web/app/services/providers.py` (신규) | 검증된 KR OTT 매핑 동기화와 조회 CLI |
| `services/web/app/api/movies.py`, `app/api/people.py` (신규) | 라우터 |
| `services/web/app/main.py` | 라우터 등록, 종료 시 HTTP 풀 정리(lifespan) |
| `services/web/app/core/config.py` | `tmdb_timeout_seconds=5.0`, `tmdb_max_concurrency=8` |
| `services/web/requirements.txt` | `urllib3==2.8.0` 고정 (boto3 의존성으로 이미 설치돼 있던 버전) |
| `services/web/tests/conftest.py` | 가짜 TMDB 전송 계층, 온보딩 클라이언트, TMDB 응답 빌더 |
| `services/web/tests/test_tmdb_client.py`, `test_movies.py`, `test_people_snapshots.py` (신규) | 테스트 115개 |

- `compose.yaml`, `.env.example`: 변경 없음. 기존 `TMDB_API_TOKEN`을 그대로 쓴다. 새 설정 2개는 기본값이 있어 넣지 않았다 (FGL-04 15장과 같은 기준).

## 3. TMDB Client 구성

- HTTP 라이브러리:
  - 이미 설치된 `urllib3`(boto3/botocore 의존성)의 `PoolManager`를 프로세스 전역에서 재사용한다. 새 라이브러리는 추가하지 않았다. httpx는 런타임 의존성에 없다.
  - 앱 종료 시 lifespan에서 `tmdb.close()`로 풀을 정리한다.
- 인증: `Authorization: Bearer <TMDB_API_TOKEN>`(API Read Access Token).
- 공통 파라미터:
  - `language=ko-KR`.
  - `region=KR`은 search와 discover에 쓴다.
  - `watch_region=KR`은 OTT 필터와 제공처 목록에 쓴다.
  - `include_adult=false`는 search와 discover에 쓴다. 상세와 필모그래피는 응답의 `adult`로 걸러낸다.
- 타임아웃: 요청당 5초 (`TMDB_TIMEOUT_SECONDS`).
- 재시도:
  - 429, 500, 502, 503, 504와 네트워크·타임아웃 오류만 최대 2회 재시도한다 (총 3회).
  - 대기 시간은 `0.25 × 2^n`초 + jitter(0~0.25초)다.
  - `Retry-After`가 있으면 그 값을 쓴다. 5초를 넘으면 기다리지 않고 바로 503을 낸다 (요청 스레드를 오래 잡지 않기 위해).
- 동시 호출 제한: `BoundedSemaphore(8)` (`TMDB_MAX_CONCURRENCY`). 5초 안에 슬롯을 못 얻으면 503이다.
- 오류 매핑:

| 상황 | 응답 |
|---|---|
| TMDB 404 | 404 `NOT_FOUND` |
| JSON이 아님, 객체가 아님, 필수 필드 누락·형식 오류, 그 밖의 4xx | 502 `UPSTREAM_ERROR` |
| 타임아웃, 네트워크 오류, 재시도 후에도 429/5xx, 401/403(토큰 문제), 토큰 미설정, 동시 호출 포화 | 503 `UPSTREAM_UNAVAILABLE` + `Retry-After: 5` |

- 로그: 예외 종류, HTTP 상태, 경로(숫자 ID만 포함)만 남긴다. 토큰, 헤더, upstream 본문은 남기지 않는다 (테스트로 확인).
- 토큰 미설정이나 TMDB 장애는 영화 API만 503으로 만든다. liveness·readiness에는 영향이 없다 (테스트와 Docker로 확인).

## 4. 캐시 정책

- `app/core/cache.py`: `OrderedDict` 기반 TTL+LRU이고 잠금 하나로 보호한다. 기본 최대 2,048항목이다.
  - 가득 차면 먼저 만료 항목을 지우고, 그래도 넘치면 가장 오래 안 쓴 항목을 버린다.
- 키: `("tmdb", path, 정렬된 파라미터)`. 언어·지역·페이지가 파라미터에 들어 있어 키에 포함된다.

| 데이터 | TTL |
|---|---|
| search/discover/similar 페이지, 검색 후보 목록 | 300초 |
| `/movie/{id}`(+credits), videos, `/person/{id}`, `movie_credits` | 1,800초 |
| `release_dates`, `watch/providers` | 3,600초 |
| `/configuration`, `/watch/providers/movie` | 86,400초 |

- 성공한 응답만 저장한다. 오류(404 포함)와 파싱 실패는 저장하지 않는다 (테스트로 확인).
- 캐시에는 TMDB 원본(사용자 무관)만 넣는다. watched, bookmarked, personal_rating, subscribed, favorite는 요청마다 SQLite에서 읽어 응답 직전에 합친다.
  - 테스트에서 상세가 한 번만 호출돼 공유되는 상황에서도 두 사용자의 개인화 값이 섞이지 않음을 확인했다.
- Redis 등 외부 캐시는 없다. Web 단일 replica 전제다 (`ponytail:` 주석).

## 5. 신규 엔드포인트 및 DTO

| Method | Path | 인증 | 응답 |
|---|---|---|---|
| GET | `/api/movies` | 로그인 + 온보딩 | `Page<MovieSummary>` |
| GET | `/api/movies/{movie_id}` | 로그인 + 온보딩 | `MovieDetail` |
| GET | `/api/movies/{movie_id}/similar` | 로그인 + 온보딩 | `Page<MovieSummary>` |
| GET | `/api/people/{person_id}` | 로그인 + 온보딩 | `PersonDetail` |
| GET | `/api/people/{person_id}/movies` | 로그인 + 온보딩 | `Page<FilmographyItem>` |

- DTO 필드는 03 §1.1, §3, §4.2, §6을 그대로 따른다. 키 집합은 테스트로 고정했다.
- 카탈로그 두 개(`/api/catalog/*`)는 그대로다 (로그인 필요, 온보딩 전 허용).
- 입력 검증:

| 입력 | 오류 |
|---|---|
| `q` 100자 초과; `page` < 1; `page_size` 1~50 밖; `sort`·`scope`·`role`·`watched` 허용값 외; ID가 1 미만이거나 숫자가 아님 | 422 `VALIDATION_ERROR` |
| `genre_ids`가 숫자 형식이 아님, 중복, 20개 이상 | 422 `VALIDATION_ERROR` |
| 카탈로그에 없는 장르 ID | 400 `INVALID_QUERY` |
| `scope=all`에 `provider_codes` 지정, 구독하지 않은 코드, 알 수 없는 코드 | 400 `INVALID_QUERY` |

- user_id는 세션에서만 얻는다. 쿼리로 받는 사용자 식별자는 없다.
- 개인화 값은 목록 하나당 쿼리 한 번(`IN`)으로 읽는다. N+1이 없음을 테스트로 확인했다.
- 모든 응답은 `Cache-Control: no-store`다 (FGL-04 공통 미들웨어).

## 6. TMDB 엔드포인트 매핑표

| Foglio | TMDB | 비고 |
|---|---|---|
| `/api/movies` (q 없음) | `/discover/movie` | `sort_by` popularity.desc / vote_average.desc(+`vote_count.gte=20`) / primary_release_date.desc·asc. `with_genres=a\|b`(OR) |
| `/api/movies?scope=my_ott` (q 없음) | `/discover/movie` | `with_watch_providers=a\|b`(OR), `watch_region=KR`, `with_watch_monetization_types=flatrate` |
| `/api/movies?q=` | `/search/movie` 최대 5페이지 | 장르·OTT 필터와 정렬은 서버 후처리. OTT는 후보마다 `/movie/{id}/watch/providers` KR flatrate를 확인 |
| `/api/movies/{id}` | `/movie/{id}?append_to_response=credits`, `/release_dates`, `/watch/providers`, `/videos?include_video_language=ko,en` | 기본+크레딧 실패는 전체 실패, 나머지 3개는 병렬·독립 실패 |
| `/api/movies/{id}/similar` | `/movie/{id}/similar` | |
| `/api/people/{id}` | `/person/{id}`, `/person/{id}/movie_credits` | 역할 계산에 credits를 함께 쓴다 |
| `/api/people/{id}/movies` | `/person/{id}/movie_credits` | |
| 이미지 | `/configuration` | 7장 |
| OTT 매핑 도구 | `/watch/providers/movie?watch_region=KR` | 7장 |

페이지네이션:

- Foglio `page`/`page_size`를 TMDB의 고정 20개 페이지에 맞춘다. 예를 들어 `page_size=50`, `page=2`이면 TMDB 3~5페이지를 읽는다 (1·20·50 모두 테스트).
- TMDB는 500페이지(10,000건) 넘게 조회할 수 없다. `total_results`가 그보다 크면 `truncated=true`, `total`과 `total_pages`는 null로 둬 전체 수를 과장하지 않는다.
- 제목 검색 후처리:
  - upstream을 최대 5페이지(100건)까지만 탐색한다.
  - 페이지가 더 남아 있거나 OTT 확인에 실패한 후보가 있으면 `truncated=true`, `total`과 `total_pages`는 null이다.
  - 후보 목록은 조건별로 300초 캐시한다. 그래서 페이지를 옮겨도 다시 호출하지 않고, 중복도 생기지 않는다 (테스트로 확인).
- 서버 정렬 규칙:
  - 동률은 movie ID 오름차순으로 정한다.
  - 개봉일이 없는 영화는 맨 끝에 둔다.
  - 평점순에서는 투표 20건 미만인 영화를 맨 끝에 둔다.

## 7. KR OTT 실제 검증 결과

**실행하지 못했다.** 개발 환경과 컨테이너 모두 `TMDB_API_TOKEN`이 비어 있다 (`.env` 파일 없음, 컨테이너 변수 길이 0). 그래서:

- `/watch/providers/movie` 실응답 확인, provider_id 확정, 이름과 flatrate 의미 확인을 하지 못했다.
- 확인되지 않은 ID는 활성화하지 않았다. 8개 코드 모두 `tmdb_provider_ids=[]`, `available_for_filter=false`로 유지된다 (Docker DB 확인: `providers_enabled 0`).
- 그 결과 `scope=my_ott`는 지금 항상 `200 items=[]`이다. 03 §4.1 "유효 매핑 없음"과 같은 동작이며, TMDB를 호출하지 않는다.

매핑 갱신 방식 (멱등, 구현·테스트 완료):

1. 토큰이 있는 환경에서 `python -m app.services.providers report`를 실행해 KR 목록(id와 이름)을 출력한다.
2. 사람이 이름과 상품을 확인한다. 같은 사업자의 광고형 요금제나 채널 애드온은 TMDB에서 별도 provider다. 근거 없이 합치지 않는다.
3. `app/services/providers.py`의 `VERIFIED`에 `{code: [id, ...]}`를 PR로 추가한다. 근거는 증적에 남긴다.
4. `python -m app.services.providers sync`를 실행한다:
   - 실시간 KR 목록에 모든 ID가 있을 때만 `tmdb_provider_ids_json`, `logo_path`, `available_for_filter=1`을 갱신한다.
   - 다시 실행해도 바뀌는 것이 없다.
   - TMDB 장애 시에는 쓰기 전에 실패하므로 기존 매핑이 지워지지 않는다.
   - `VERIFIED`에 없는 코드는 건드리지 않는다.
   - `user_providers`(구독)는 건드리지 않는다.
   - revision 0001은 수정하지 않는다.

- 상세 API의 제공처는 매핑과 무관하게 KR의 free, ads, flatrate, rent, buy를 모두 provider_id 기준으로 합쳐 반환한다.
  - `code`는 검증된 매핑이 있을 때만 채워지고, 없으면 null이다.
  - `subscribed`는 flatrate가 있고, 검증된 코드이며, 사용자가 구독 중일 때만 true다.
- 출처 표시(TMDB·JustWatch)는 Frontend 표시 계약이며 API 응답 형식은 바꾸지 않았다.

## 8. 영화 이미지 및 예고편 처리

- 이미지:
  - `/configuration`(24시간 캐시)의 `secure_base_url` + 크기 + 경로로 만든다.
  - `secure_base_url`이 `https://image.tmdb.org/t/p/`가 아니면 쓰지 않는다.
  - 크기는 포스터 w342, 배경 w780, 프로필 w185, 로고 w92다. 해당 크기가 목록에 없으면 `original`을 쓴다.
  - configuration 호출이 실패하면 TMDB 문서 기본값(`https://image.tmdb.org/t/p/` + 같은 크기)을 쓴다. 이 대체값은 캐시하지 않는다.
  - 경로는 `^/[A-Za-z0-9_-]{1,100}\.(jpg|jpeg|png|svg|webp)$`만 허용한다. null, 누락, 외부 URL, `../` 같은 값은 null이다.
  - 서버가 사용자 입력 URL로 요청하는 경로는 없다. TMDB 호출 경로는 코드에서 정수 ID로만 만들고 정규식으로 한 번 더 검사한다.
- 예고편:
  - `/movie/{id}/videos`(ko·en)에서 `site=YouTube`, `type=Trailer`, 언어가 ko나 en인 것만 고른다. key는 `^[A-Za-z0-9_-]{11}$`이어야 한다.
  - 우선순위는 공식 영상, 한국어, 영어 순이다.
  - 응답은 `{site, key, language, official}`이다. 다운로드나 저장은 하지 않는다.
- 국내 개봉일과 등급:
  - KR `type=3`(극장)의 가장 이른 날짜를 쓴다 (`release_date` 앞 10자).
  - 등급은 다음 순서로 고르고, 서로 다른 값이 섞이면 null이다 (임의 생성하지 않음): type 3의 등급 → 없으면 type 2(제한 개봉)의 등급 → 그래도 없으면 KR 전체 등급 중 값이 하나뿐일 때 그 값.
  - type 2 날짜는 `kr_release_date`에 넣지 않는다 (15장 계약 확인 필요).

## 9. DB 스냅샷 정책

- `fetch_movie_snapshot`은 DB 트랜잭션 밖에서 TMDB를 호출한다. 기본, 크레딧, KR 개봉 세 가지가 모두 성공해야 스냅샷이 만들어지고, 하나라도 실패하면 예외를 낸다.
- `store_movie_snapshot`은 `begin_immediate` 안에서 한 번에 처리한다:
  - `people`를 merge한다.
  - `movies`를 merge한다. `primary_genre_id`는 첫 번째로 알려진 장르다.
  - 해당 영화의 `movie_genres`와 `movie_credits`를 삭제한 뒤 다시 넣는다. 크레딧은 감독과 출연 순서 상위 10명이다.
  - 그다음 commit한다.
- 같은 데이터로 다시 실행해도 결과가 같다 (멱등). 불완전한 응답이면 저장 단계까지 가지 않으므로 기존 스냅샷이 남는다 (테스트로 확인).
- TMDB를 호출하는 동안 SQLite 쓰기 잠금이 없다. 가짜 TMDB 응답 안에서 다른 연결이 timeout 0으로 `BEGIN IMMEDIATE`에 성공하는 것으로 확인했다.
- 읽기 API는 스냅샷을 저장하지 않는다. 검색과 상세를 호출한 뒤에도 `movies`와 `user_movie_records`에 행이 생기지 않음을 확인했다.
  - 이 공통 로직은 FGL-07의 관람 등록에서 호출할 예정이다.
- 스키마와 revision 0001은 변경하지 않았다.

## 10. 오류 및 부분 실패 처리

| 단계 | 실패 시 |
|---|---|
| `/movie/{id}`(+credits) | 요청 전체가 실패한다: 404, 502, 503 |
| `release_dates` | `release_status=unavailable`, 날짜와 등급은 null, 상세는 200 |
| `watch/providers` | `providers_status=unavailable`, `providers=[]`, 상세는 200 |
| `videos` | `trailer_status=unavailable`, `trailer=null`, 상세는 200 |
| 정상 조회지만 데이터 없음 | 각 status가 `empty` |
| 검색 중 후보 OTT 조회 실패 | 해당 후보를 빼고 `truncated=true` |

- 성인 영화 상세는 404다. 목록과 필모그래피에서는 성인 영화를 제외한다.

## 11. 실제 테스트 명령과 결과

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
57 files already formatted
$ .venv/Scripts/python -m pytest -q        # 1회차
279 passed in 40.63s
$ .venv/Scripts/python -m pytest -q        # 2회차
279 passed in 40.17s
```

- 기존 164개(FGL-03 69 + FGL-04 73 + R1 22)는 모두 통과해 회귀가 없다. 신규는 115개다.
- `test_tmdb_client.py` (25개):
  - Bearer 헤더와 파라미터.
  - 타임아웃 3회 후 503과 백오프 범위.
  - 429, 500, 502, 503, 504 재시도 후 성공.
  - Retry-After 준수, 120초면 재시도하지 않음.
  - 5xx 지속 시 503.
  - 404, 400, 422, 401 구분.
  - 비정상 본문 4종이 502.
  - 토큰이 없으면 호출 없이 503.
  - 캐시 HIT, MISS, 언어별 키, TTL.
  - 오류(503, 404)는 캐시하지 않음.
  - LRU 상한과 만료 정리.
  - 캐시 스레드 안전성.
  - 동시 호출 상한(최대 2).
  - 토큰과 upstream 본문이 로그와 응답에 없음.
  - TMDB 미설정 상태에서도 live·ready 200.
- `test_movies.py` (73개):
  - 접근 제어: 5개 엔드포인트 × 401/409이고 이때 TMDB 호출 없음, 카탈로그는 온보딩 전에도 허용.
  - discover: 기본값, 정렬 4종, 장르 OR, page_size 1/20/50, 빈 결과, 과장 방지.
  - 잘못된 필터 12종과 잘못된 ID 3종.
  - 내 OTT: 매핑이 없거나 구독이 없으면 빈 목록이고 호출 없음, flatrate·KR·OR 파라미터.
  - 제목 검색: 5페이지 상한, truncated, 후보 캐시, 페이지 간 중복 없음.
  - 후처리: 장르 필터와 정렬, 후보별 OTT 확인, 실패 시 truncated.
  - 성인 영화와 비정상 항목.
  - 상세: DTO, 평점 변환 6종, KR 개봉과 등급 6종, 이미지 누락.
  - 제공처: 유형 병합과 중복 제거, 미검증 매핑, KR 미제공은 empty.
  - 부가 API 실패 시에도 상세 유지.
  - 예고편 우선순위 5종, 기본 조회 실패 4종, 성인 영화 404, 비슷한 영화.
  - 사용자 간 개인화 격리, N+1 없음, 읽기 API가 DB에 쓰지 않음, OpenAPI, providers 불변.
- `test_people_snapshots.py` (17개):
  - 인물 상세, 사용자별 favorite.
  - 필모그래피: 같은 영화와 역할의 병합·중복 제거, 역할 필터, 정렬, 관람 필터를 페이지네이션 전에 적용.
  - 404, 422, 502.
  - 스냅샷: 원자성과 멱등성, 관계 교체, 부분 실패 시 보존, 조회 중 쓰기 잠금 없음.
  - OTT 동기화: 기본값이면 아무것도 활성화하지 않음, 멱등, 구독 보존, 장애 시 기존 매핑 보존, CLI 오류 처리.
- 모든 자동화 테스트는 가짜 전송 계층(`FakeTmdbHttp`)을 써서 외부 통신이 없다.

## 12. Docker 통합 검증

```
$ docker compose config -q && echo config-ok
config-ok
$ docker compose build web                    # Image foglio-web Built
$ MSYS_NO_PATHCONV=1 MOCK_MAIL_DIR=/tmp/foglio-mail docker compose up -d web
$ docker compose ps web                       # Up (healthy)
$ docker compose exec -T web id
uid=10001(app) gid=999(app) groups=999(app)
```

회원가입·온보딩 후 영화 API 흐름 (TMDB 토큰 미설정 상태, 실제 출력):

```
1 live 200
2 ready {"status":"ok","database":"ok","migration":"ok"} 200
3 openapi movie/people paths 18 ['/api/movies', '/api/movies/{movie_id}', '/api/movies/{movie_id}/similar', '/api/people/{person_id}', '/api/people/{person_id}/movies']
4 movies before login {"error":{"code":"AUTH_REQUIRED",...}} 401
5 register 201
6 movies before onboarding {"error":{"code":"ONBOARDING_REQUIRED",...}} 409
7 catalog providers before onboarding 8 [] ['[]']
8 onboarding 200
9 login 200
10 GET /api/movies (no token) {"error":{"code":"UPSTREAM_UNAVAILABLE","message":"영화 정보를 잠시 불러올 수 없습니다. 다시 시도해 주세요.",...}} 503
11 GET /api/movies/157336 {"error":{"code":"UPSTREAM_UNAVAILABLE",...}} 503
12 GET /api/movies/157336/similar 503
13 GET /api/people/525 503
14 GET /api/people/525/movies 503
15 my_ott (no verified mapping) {"items":[],"page":1,"page_size":20,"total":0,"total_pages":0,"has_next":false,"truncated":false} 200
16 invalid query {"error":{"code":"INVALID_QUERY",...,"fields":{"provider_codes":"scope=my_ott에서만 사용할 수 있습니다."...}} 400
17 bad page_size 422
18 headers cache-control: no-store retry-after: 5
19 ready after TMDB failures 200
```

- TMDB를 쓸 수 없어도 Web은 살아 있다. live와 ready는 200이고, 영화 API만 503과 `Retry-After`를 낸다.
- 컨테이너 로그 38줄을 검사했다:
  - 이번 흐름의 비밀번호, OTP, proof는 0건이다.
  - `traceback`, `authorization`, `bearer`, `foglio_session=`, `email_proof`도 0건이다.
  - TMDB 관련 로그는 `tmdb not configured: TMDB_API_TOKEN is empty` 6건뿐이다.
- 데이터 유지: 재빌드 전 `users=4, sessions=7, movies=0, providers_enabled=0`에서 흐름 후 `users=5, sessions=9, movies=0, providers_enabled=0`이 됐다. 읽기 API는 movies에 쓰지 않았다. `foglio_web-data` 볼륨은 유지됐고 삭제나 초기화 명령은 실행하지 않았다.
- CLI 수정 후 다시 빌드했다. live와 ready는 200이었다. `python -m app.services.providers report` 결과는 `TMDB error: UPSTREAM_UNAVAILABLE (no changes made)`이고 exit=1이며 traceback이 없다.
- 실제 TMDB 응답을 거치는 컨테이너 흐름(검색 결과, 상세 값)은 토큰이 없어 실행하지 않았다. 해당 로직은 11장의 Mock 테스트로만 검증했다.

## 13. 실제 TMDB API 호출 여부

**호출하지 않았다.** `TMDB_API_TOKEN`이 개발 환경과 컨테이너 어디에도 없다. 15장 체크리스트의 12개 항목은 모두 **미실행**이다:

- configuration, KR OTT 목록, 제목 검색, 장르 Discover, 상세, 감독·배우, KR 개봉일·등급, OTT 제공처, 예고편, 비슷한 영화, 인물, 필모그래피.

토큰이 준비되면 확인할 순서:

1. `report`로 KR OTT 목록을 출력한다.
2. 인터스텔라(157336), 놀란(525)으로 5개 API를 호출해 응답을 기록한다.
3. 매핑을 검증한 뒤 `VERIFIED`에 반영하는 PR을 만든다.
4. `sync`를 실행한다.

## 14. A 담당자 전달 사항

- `frontend/lib/types/archive.ts`의 `Page<T>`에서 `total`과 `total_pages`가 `number`다. 계약(03 §1.1)과 실제 응답은 `number | null`이고 `truncated: boolean`도 있다.
  - 제목 검색은 결과가 많으면 `truncated=true, total=null`을 낸다.
  - 이 경우 UI는 전체 수 대신 "상위 결과만 표시" 같은 안내를 해야 한다.
- `scope=my_ott`는 OTT 매핑이 검증될 때까지 항상 빈 목록이다 (`total=0`). "구독 OTT 정보 확인 중" 같은 안내가 필요하다.
  - 상세의 `providers[].code`도 지금은 모두 null이고 `subscribed=false`다.
- 상세의 부가 정보는 status로 분기한다: `providers_status`, `trailer_status`, `release_status`가 각각 `available`, `empty`, `unavailable`.
  - `unavailable`이면 "불러오지 못함", `empty`면 "정보 없음"을 표시한다.
- 503 `UPSTREAM_UNAVAILABLE`에는 `Retry-After: 5`가 붙는다. 502 `UPSTREAM_ERROR`는 재시도해도 같을 수 있다.
- 쿼리 형식: `genre_ids=18,878`, `provider_codes=netflix,wavve`(쉼표 구분)이고, `provider_codes`는 `scope=my_ott`일 때만 쓸 수 있다.
- 예고편: `trailer.key`를 `https://www.youtube-nocookie.com/embed/{key}` 같은 iframe에 그대로 넣는다. key 형식은 서버가 검증한다.
- 인물 `original_name`은 `/person`에 해당 필드가 없어 상세에서는 null이다. `roles`는 대표 역할 하나(`known_for_department` 기준), `available_roles`는 필모그래피에 실제로 있는 역할이다.

## 15. Notion 계약 변경 필요 사항

1. 03 §4.2 "제한 개봉 type=2는 별도 후보로 표기": MovieDetail에 이를 담을 필드가 없다. 지금은 `kr_release_date`를 type 3으로만 채우고, type 2는 등급 후보로만 쓴다. 필요하면 `kr_limited_release_date`(nullable) 추가를 결정해야 한다.
2. 03 §3 PersonSummary `roles`: 인물 상세에서의 의미를 "대표 역할(known_for_department)"로 명시할 것을 제안한다.
3. 03 §4.1: 검색 입력 오류의 상태 코드를 명시할 것을 제안한다. 지금은 형식 오류가 422 `VALIDATION_ERROR`, 존재하지 않는 장르와 잘못된 조합이 400 `INVALID_QUERY`다.
4. 03 §11 외부 HTTP: `Retry-After`가 5초를 넘으면 재시도하지 않는다는 상한을 명시할 것을 제안한다.
5. 03 §3 Provider: KR OTT 실매핑이 확정되면 provider_id와 근거를 추가해야 한다 (현재 미확정).
6. 10. 개발 업데이트: FGL-05-B 항목(UPD-002 후보)을 추가해야 한다. Notion은 이번 작업에서 수정하지 않았다.

## 16. 미구현 및 미검증 항목

- 실제 TMDB 호출 12개 항목과 KR OTT 매핑 확정: 토큰이 없어 미실행 (13장).
- 실제 TMDB 응답을 쓰는 Docker 통합 흐름: 미실행. 토큰 미설정 상태의 생존과 오류 흐름만 실행했다.
- `/movie/{id}/similar`에 없는 영화 ID를 넣었을 때 TMDB가 404를 주는지는 실응답으로 확인하지 않았다. Mock에서만 404로 가정했다.
- 홈 섹션(FGL-06-B), 관람·관심·즐겨찾기 변경, 스냅샷 호출부(FGL-07): 범위 밖이다.
- Frontend 연동 E2E: 미실행.
- 인메모리 캐시와 limiter는 Web 단일 프로세스 전제다. 재시작하면 캐시가 비워진다.

## 17. 브랜치·커밋·Push 결과

- 브랜치: `feat/FGL-05-tmdb` (기준 `origin/feat/FGL-04-auth` `8f41944`).
- 커밋 전 확인: `git status`(의도한 17개 파일만 스테이징), `git diff --cached --check`(통과), DB·.env·캐시·로그 파일 없음, 토큰 형태 문자열 없음.

```
$ git log --oneline -1
d9df9f1 feat(tmdb): implement movie and people APIs (FGL-05)
$ git push -u origin feat/FGL-05-tmdb
 * [new branch]      feat/FGL-05-tmdb -> feat/FGL-05-tmdb
```

- 일반 push다. main 병합, PR 생성, 강제 push는 하지 않았다. 이 기록은 다음 문서 커밋으로 추가했다.
