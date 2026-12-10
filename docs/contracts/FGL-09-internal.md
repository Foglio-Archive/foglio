# FGL-09 내부 서비스 API 계약 (Web ↔ AI/Game)

## 1. 기준

- [노션 03 API 상세 설계 11.1절](https://www.notion.so/431830794ccf8152b4a7fd60993451bb)의 내부 API 원칙.
- 공개 채팅 계약은 [FGL-09-kino.md](FGL-09-kino.md)를 따른다. 이 문서는 서비스 사이의 `/internal/*`만 다룬다.
- 구현: `services/web/app/api/internal.py`, `services/ai/app/clients/web.py`.

## 2. 노출 범위

- `/internal/*`은 Web 앱 루트에 있다. `/api` 아래가 아니므로 ALB 규칙(`/api/*`)과 Next.js rewrites 허용 목록에 걸리지 않는다.
- OpenAPI 문서에 나타나지 않는다. CSRF Origin 검사 대상(`/api/*` 변경 요청)도 아니다. 대신 서비스 토큰을 반드시 확인한다.

## 3. 서비스 인증

| 호출자 | 헤더 | 비밀값 변수 (Web과 호출자 양쪽에 같은 값) | 허용 경로 |
| --- | --- | --- | --- |
| AI | `X-Foglio-AI-Token` | `AI_WEB_INTERNAL_TOKEN` | auth/validate, movies/query, report/context |
| Game | `X-Foglio-Game-Token` | `GAME_WEB_INTERNAL_TOKEN` | auth/validate |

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
 "watched_movie_ids":[157336],"high_rated_movie_ids":[157336],"report":{}}
```

- `report`는 FGL-08 `taste_context()` 값이다. `revision`은 공개 `/api/me/report`와 같다.
- `high_rated_movie_ids`는 개인 별점 4.0 이상인 작품이다. 이메일·닉네임·세션 정보는 포함하지 않는다.

## 5. 읽기 전용

모든 내부 API는 DB를 쓰지 않는다. 메타데이터 캐시는 공개 API와 같은 캐시를 쓴다.

## 6. 이번 범위 밖

- `/internal/quiz/facts`, `/internal/quiz/generate`는 FGL-10-B에서 정한다. 현재 404다.
- Game 클라이언트는 main #23(`services/game/app/clients.py`)에 있다. 이 계약과 같은 헤더·쿠키·응답을 쓴다. 두 서비스에 `GAME_WEB_INTERNAL_TOKEN`을 같은 값으로 넣는다.
- Game → Web 인증은 FGL-09-B-R1에서 Docker로 실측했다 (`docs/evidence/FGL-09-B.md` R1-10). Game 토큰은 `auth/validate`만 통과하고 나머지 내부 경로는 403이다. `quiz/facts`를 Game 토큰에 허용하는 것은 FGL-10-B에서 추가한다.
