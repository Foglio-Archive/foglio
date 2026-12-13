# FGL-09/10 내부 서비스 API 계약 (Web ↔ AI/Game, Game → AI)

## 1. 기준

- [노션 03 API 상세 설계 11.1절](https://www.notion.so/431830794ccf8152b4a7fd60993451bb)의 내부 API 원칙.
- 공개 채팅 계약은 [FGL-09-kino.md](FGL-09-kino.md)를 따른다. 이 문서는 서비스 사이의 `/internal/*`만 다룬다.
- 구현: `services/web/app/api/internal.py`, `services/ai/app/clients/web.py`, `services/ai/app/api/internal.py` (FGL-10-B).
- 노션 03 11.1절의 내부 경로 5개가 모두 구현되어 있다 (FGL-10-B에서 quiz 2개 추가).

## 2. 노출 범위

- `/internal/*`은 Web 앱 루트에 있다. `/api` 아래가 아니므로 ALB 규칙(`/api/*`)과 Next.js rewrites 허용 목록에 걸리지 않는다.
- OpenAPI 문서에 나타나지 않는다. CSRF Origin 검사 대상(`/api/*` 변경 요청)도 아니다. 대신 서비스 토큰을 반드시 확인한다.

## 3. 서비스 인증

| 호출자 | 헤더 | 비밀값 변수 (Web과 호출자 양쪽에 같은 값) | 허용 경로 |
| --- | --- | --- | --- |
| AI → Web | `X-Foglio-AI-Token` | `AI_WEB_INTERNAL_TOKEN` | auth/validate, movies/query, report/context |
| Game → Web | `X-Foglio-Game-Token` | `GAME_WEB_INTERNAL_TOKEN` | auth/validate, quiz/facts |
| Game → AI | `X-Foglio-Game-Token` | `GAME_AI_INTERNAL_TOKEN` (AI와 Game에 같은 값) | quiz/generate |

- 세 비밀값은 서로 다른 값이어야 한다. Game→Web 토큰으로 AI를, Game→AI 토큰으로 Web을 부를 수 없다 (403).
- Game의 `GAME_INTERNAL_AUTH_HEADER`는 기본값 `X-Foglio-Game-Token`을 유지한다. Web과 AI는 이 헤더 이름을 고정으로 확인한다.

- 비교는 `hmac.compare_digest`로 한다. 비밀값이 비어 있으면 해당 호출자는 항상 거부된다.
- 서비스 확인이 사용자 확인보다 먼저다. 토큰 누락·불일치·다른 서비스 토큰·허용 경로 밖은 모두 `403 INTERNAL_FORBIDDEN`이다. 401은 항상 사용자 세션 문제다.
- 사용자는 전달된 `foglio_session` 쿠키로만 정한다. 본문이나 쿼리의 `user_id`는 받지 않는다 (본문 extra 필드는 422).
- 호출자는 쿠키 외의 사용자 헤더를 전달하지 않는다. AI는 `X-Request-ID`를 함께 보낸다.

## 4. 엔드포인트

공통 오류 본문은 공개 API와 같다: `{"error":{code,message,fields,request_id}}`, `Cache-Control: no-store`.

### 4.1 `POST /internal/auth/validate`

- 본문 없음. 200 `{"user_id":"...","onboarding_completed":true}`.
- 세션 없음·만료·폐기: 401 `AUTH_REQUIRED`. 온보딩 미완료는 200에 `false`로 알리고, 호출자가 409로 바꾼다.

### 4.2 `POST /internal/movies/query` (AI 전용, 온보딩 완료 사용자)

`action`으로 구분하는 단일 JSON. 정의되지 않은 필드는 422.

| action | 입력 | 응답 |
| --- | --- | --- |
| `search` | `q` 1~100자(앞뒤 공백 제거), `page` 1~5 | `{action, items[], page, has_next}` |
| `discover` | `genre_ids` ≤19(카탈로그 장르), `provider_codes` ≤8(필터 가능 코드), `sort` popular·rating·release_desc·release_asc, `page` 1~5 | 위와 같음 |
| `detail` | `movie_id` 1~2^31-1 | `{action, movie: MovieDetail, recommendable}` |
| `providers` | `movie_id` | `{action, movie_id, providers: ProviderAvailability[], providers_status}` |
| `upcoming` | 없음 | `{action, items: [{movie: MovieSummary, kr_release_date}], truncated}` |
| `person` | `name` 1~100자, `role` any·actor·director, `sort` popular·release_desc, `page` 1~5 | `{action, person, items[], page, has_next}` (FGL-16-B, `FGL-16-B-search-person.md`) |

- `items[]`는 `{movie: MovieSummary, overview, recommendable}`, 최대 20편이며 한 TMDB 페이지에서 성인·중복 작품을 제외한 것이다.
- `recommendable`은 Web의 `quality.recommendable()` 결과(R5, 투표 100건)다. AI는 이 판정을 다시 구현하지 않는다.
- `discover`는 공개 `/api/movies`와 같은 TMDB 조건을 쓴다. 다만 사용자의 구독으로 제한하지 않는다(다른 OTT 후보용). `provider_codes`가 있으면 KR·flatrate 조건이 붙는다.
- `providers`는 KR 제공 정보다. TMDB 실패 시 실패 응답 대신 `providers_status: "unavailable"`을 돌려준다(`empty`와 구분).
- `providers`의 `name`은 카탈로그에 매핑된 제공처(`code`가 있는 항목)면 `providers` 테이블의 표시 이름(넷플릭스, 디즈니+, 웨이브 …)이다. 매핑되지 않은 제공처는 TMDB `provider_name` 그대로다 (FGL-09-B-R2). 공개 `/api/movies/{id}`의 `providers[].name`은 바꾸지 않았다. 필드와 형식은 같다.
- `upcoming`은 홈 upcoming 섹션 1페이지(10편)와 같은 규칙이다. 모델 도구가 아니라 AI 서버가 `upcoming` 의도에서 직접 부른다.
- TMDB 오류는 공개 API와 같다: 404 `NOT_FOUND`, 502 `UPSTREAM_ERROR`, 503 `UPSTREAM_UNAVAILABLE`. 잘못된 장르·OTT 코드는 400 `INVALID_QUERY`.

### 4.3 `GET /internal/report/context?year=` (AI 전용, 온보딩 완료 사용자)

```json
{"revision":"...","preferences":{"genre_ids":[878],"provider_codes":["netflix"]},
 "watched_movie_ids":[157336],"high_rated_movie_ids":[157336],"report":{},
 "favorite_artists":[{"name":"크리스토퍼 놀란","roles":["director"]}]}
```

- `report`는 FGL-08 `taste_context()` 값이다. `revision`은 공개 `/api/me/report`와 같다.
- `high_rated_movie_ids`는 개인 별점 4.0 이상인 작품이다. 이메일·닉네임·세션 정보는 포함하지 않는다.
- `favorite_artists`(FGL-16-B)는 사용자가 직접 등록한 좋아하는 아티스트의 이름과 역할(최근 등록순, 최대 20명)이다. 키노의 "좋아하는 감독/배우" 질문에 쓴다. TMDB 장애면 빈 목록이며 컨텍스트 자체는 실패하지 않는다.

### 4.4 `GET /internal/quiz/facts?mode=all|genre|watched&genre_id=&count=` (Game 전용)

- `all`·`genre`는 쿠키나 사용자 ID를 받지 않고 개인 기록을 읽지 않는다. `mode=genre`일 때만 `genre_id`(카탈로그 장르) 필수, `count` 1~10(기본 5).
- `watched`(FGL-16-B, 내가 본 영화 퀴즈)만 Game이 사용자 세션 쿠키를 함께 보낸다. Web은 그 사용자의 관람 기록 영화로만 사실을 만든다(discover 미사용). 관람 기록 ID는 응답에 따로 싣지 않는다. 쿠키가 없거나 만료면 401 `AUTH_REQUIRED`, 관람 기록이 5편 미만이면 409 `NOT_ENOUGH_WATCHED`.
- 응답은 Game의 `Facts` 계약 그대로다: `{"facts": [Fact]}`. 사실 수는 `count` 이상 최대 10개(유형별 최대 2개)다.
- `Fact`: `fact_id`, `movie_id`, `movie_title`, `release_year`(TMDB `release_date` 연도, 필수), `title_clue`(title만, 나머지 null), `credit_clue`(release_year만, 나머지 null), `genre_ids`, `category`(director·actor·release_year·genre·title), `correct_candidate_id`, `candidates`(4개, `cand-01`~`cand-04`), `explanation`. Web·AI·Game 세 서비스가 같은 필드 집합을 쓴다 (FGL-10-B-R1에서 `release_year`, `credit_clue` 추가).
- 영화 후보: TMDB discover(인기순, 투표 100 이상, 성인 제외, 장르 모드는 해당 장르), Web `recommendable()`(R5) 통과작. 1페이지와 무작위 1페이지(최대 5페이지) 중 최대 14편만 상세·크레딧 조회(30분 캐시). 상세 조회 결과에 `recommendable()`·성인·장르를 다시 적용한다 (목록과 상세의 캐시 시점이 다를 수 있음).
- 정답 근거와 제외 조건:

| category | 정답 | 오답과 제외 조건 |
| --- | --- | --- |
| director | 크레딧 Director ID가 하나뿐이고 이름을 읽을 수 있을 때 그 사람 | 이름 없는·읽을 수 없는 감독도 감독 수에 포함(공동 감독이면 제외), 같은 ID의 중복 크레딧은 한 명. 오답은 다른 영화의 감독으로, 대상 영화 감독의 ID·이름·원어 이름과 다름 |
| actor | 앞 3순위 출연자 중 같은 영화 안에서 이름·원어 이름이 겹치는 다른 출연자가 없는 사람 | 오답은 대상 영화의 전체 출연진(이름 없는 출연자 포함, 10순위 밖 포함)의 ID·이름·원어 이름에 없음 |
| release_year | TMDB `release_date`의 연도 (`2014년`) | 다른 연도 3개(±4년). 국내 개봉일은 쓰지 않음. `credit_clue`("{감독} 감독 연출" 또는 "{배우} 출연")로 작품을 특정하며, 단서를 만들 수 없으면 출제하지 않음 |
| genre | 영화 장르 중 하나 (장르 모드면 요청 장르 외 장르 우선) | 영화의 어떤 장르도 아닌 카탈로그 장르 3개 |
| title | `title_clue` = "{감독} 감독이 연출한 {연도}년 개봉 영화"에 맞는 제목 | 오답 영화 3편은 그 감독이 연출하지 않음 → 단서에 맞는 보기는 하나 |

- 보기 문자열은 NFC·단일 공백으로 정리하고, 한글·라틴 문자·숫자·기본 구두점으로만 된 이름·제목만 쓴다. 다른 문자 체계의 인물도 공동 감독·출연 판정에는 포함한다.
- 보기 문자열은 영화 제목·`title_clue`·`credit_clue`에 들어가지 않는다 (Game의 질문 템플릿 검사와 같음).
- 크레딧 목록 자체를 읽을 수 없으면(배열 아님, ID 없는 행) 그 목록에 기대는 유형(감독·제목 또는 배우·연도 단서)만 출제하지 않는다.
- 작품 식별 (FGL-10-B-R1): Game 질문은 director·actor·genre에서 `"{제목}"({release_year})`, release_year에서 `{credit_clue} 영화 "{제목}"`, title에서 `title_clue`로 작품을 가리킨다. Web은 사실마다 TMDB 제목 검색(1페이지, 목록 캐시)으로 같은 제목의 다른 영화를 찾는다.
  - 같은 제목·같은 연도 영화가 있거나 검색 결과를 확인할 수 없으면 director·actor·genre를 출제하지 않는다.
  - release_year 단서의 인물이 같은 제목의 다른 영화(최대 3편, 요청당 추가 상세 조회 최대 6회)에 같은 역할로 있으면 그 단서를 쓰지 않는다.
  - 같은 공개 질문이 될 사실(같은 유형·제목·연도 또는 같은 단서)은 하나만 만든다.
  - 이 보장은 이 요청이 조회·확인한 TMDB 데이터 범위 안에서의 보장이다.
- 오류: 잘못된 조합·장르 400 `INVALID_QUERY`, 형식 422. TMDB 장애(상세·제목 검색 포함)로 확인하지 못하면 502/503. 정상 데이터로 검증 가능한 사실이 `count`개 미만이면 409 `QUIZ_FACTS_INSUFFICIENT` (사실을 채워 넣지 않음).

### 4.5 AI `POST /internal/quiz/generate` (Game 전용, 사용자 없음)

- 본문 `{"facts": [Fact 5~100개], "count": 5}` (Game이 Web 응답을 그대로 전달). 추가 필드·중복 fact_id·후보에 없는 정답 ID는 422.
- 요청 Fact의 `release_year`·`credit_clue`는 모델 입력에 포함한다 (모델 질문 문장도 작품을 밝히도록). Game은 이 문장을 쓰지 않고 서버 템플릿으로 바꾼다.
- 응답 `{"questions": [GeneratedQuestion 5개]}`: `fact_id`, `movie_id`, `category`, `text`, `options`(4개 `{candidate_id, text}`), `correct_candidate_id`, `explanation`.
- 요청당 Bedrock Converse 1회 (temperature 0.2, 최대 2048 토큰, 도구 없음). 모델은 fact 선택, 질문 문장, 보기 순서(candidate_id), 정답 ID만 쓴다. 보기 문자열·movie_id·category·해설은 서버가 해당 fact에서 그대로 채운다.
- 모델 결과 검증 실패(문항 수, 없는 fact, 중복 fact·영화+유형·질문, 보기 ID 4개 불일치, 정답 불일치, 질문 안 보기 노출, 제시한 movie_id/category 불일치) → 502 `UPSTREAM_ERROR` (재시도·보정 없음, Game이 재생성). Bedrock 장애·기한(60초) → 503 `AI_UNAVAILABLE`.
- 서비스 전체 동시 실행 4개(채팅·취향과 공유, 가짜 사용자 없이 서비스 슬롯만 사용). 초과 503 + `Retry-After`.

## 5. 읽기 전용

모든 내부 API는 DB를 쓰지 않는다. 메타데이터 캐시는 공개 API와 같은 캐시를 쓴다.

## 6. Game 연동 확인 (FGL-10-B)

- Game → Web 인증은 FGL-09-B-R1, quiz/facts와 Game → AI quiz/generate는 FGL-10-B에서 Docker로 실측했다 (`docs/evidence/FGL-10-B.md`).
- Game `InternalHttp`는 AI의 502만 `UPSTREAM_ERROR`로 넘겨 재생성하고(FGL-10-B 수정), 그 밖의 5xx는 503으로 처리한다.
