# FGL-16-B 검색 OTT 필터 · 상세 OTT 목록 · 키노 인물 검색 · 오타 추천어 계약 변경

FGL-09 내부 계약(`FGL-09-internal.md`)과 FGL-05/06 공개 검색 규칙을 다음과 같이 바꾼다. 구현보다 먼저 이 문서를 확정한다.

## 1. 공개 OTT 필터 `provider_codes`

대상: `GET /api/movies`(탐색·검색), `GET /api/me/watchlist`.

| scope | 이전 | 변경 |
| --- | --- | --- |
| `all` | `provider_codes`가 있으면 400 `INVALID_QUERY` | 필터 가능한(`available_for_filter=1`) OTT 코드만 허용. 그 OTT의 KR flatrate 작품만 돌려준다. 필터할 수 없는 코드는 400 `INVALID_QUERY` |
| `my_ott` | 구독 중인 OTT만 허용. 비우면 구독 전체 | 그대로 |

- 홈 `my_ott` 섹션(구독 OTT만)은 바꾸지 않는다.
- 응답 형식은 바뀌지 않는다.

## 2. 상세 OTT 목록에서 넷플릭스 광고형 제외

TMDB KR 제공처 1796 "Netflix Standard with Ads"는 카탈로그에 매핑하지 않는 별도 상품이다(팀 결정). 영화 상세(`providers`), 보고 싶은 목록 항목, 내부 `providers` 응답의 `providers[]`에서 이 제공처를 뺀다. 넷플릭스 기본(8)은 그대로 보인다.

## 3. 내부 `POST /internal/movies/query` — `person` 동작 추가

| action | 입력 | 응답 |
| --- | --- | --- |
| `person` | `name` 1~100자(앞뒤 공백 제거), `role` `any`·`actor`·`director`(기본 `any`), `sort` `popular`·`release_desc`(기본 `popular`), `page` 1~5 | `{action, person, items[], page, has_next}` |

- TMDB `/search/person`(ko-KR, 성인 제외) 첫 결과(인기순)를 그 인물로 본다. 결과가 없으면 `person: null`, `items: []`, `has_next: false`로 200을 돌려준다.
- `person`은 `{id, name, known_for_department}`이다. `name`은 TMDB 표시 이름이다.
- `items[]`는 `search`·`discover`와 같은 `{movie: MovieSummary, overview, recommendable}`이다. 인물 필모그래피(공개 인물 화면과 같은 `movie_credits` 캐시)에서 `role`로 거르고(성인 작품 제외), `sort`로 정렬한 뒤 20편씩 나눈다.
- `role=director`는 연출(`job=Director`) 작품만, `actor`는 출연 작품만, `any`는 둘 다(그 밖의 스태프 참여 제외)다.
- TMDB 오류는 다른 동작과 같다(502/503). 정의되지 않은 필드는 422.

## 4. 키노 도구 `search_person_movies`

AI는 모델 도구 `search_person_movies(name, role, sort, page)`로 위 `person` 동작을 부른다. 배우·감독 이름이 나온 질문에서 이 도구를 먼저 쓴다. 돌려받은 후보는 `search_movies` 결과와 같은 후보 규칙(추천 가능 판정, 이미 본 작품 처리, OTT 확인)을 거친다.

## 5. 공개 `POST /api/ai/search/suggest` — 오타 검색어 추천

탐색 검색 결과가 없을 때 프론트엔드가 부르는 "혹시 이것을 찾으세요?" 추천어. AI 서비스 공개 경로라 ALB `/api/ai/*`(로컬은 `next.config.ts`의 `/api/ai/:path*` rewrite)로 그대로 들어온다.

요청: 같은 출처 쿠키, `Content-Type: application/json`, 키노와 같은 Origin 검사.

```json
{"q": "인터스탤라"}
```

- `q`: 앞뒤 공백을 뺀 뒤 1~100자. 그 밖의 값이나 정의되지 않은 필드는 422 `VALIDATION_ERROR`.

응답 200 (`Cache-Control: no-store`):

```json
{"suggestion": "인터스텔라", "kind": "movie"}
{"suggestion": "톰 크루즈", "kind": "person"}
{"suggestion": null, "kind": null}
```

- `kind`는 `movie`·`person`·`null`. `suggestion`과 `kind`는 둘 다 값이 있거나 둘 다 `null`이다.
- 고칠 것이 없으면(이미 맞음, 무엇인지 모름, 영화와 무관) `null`. 추천어가 원래 검색어와 같아도 `null`이다. 같음 비교는 앞뒤 공백을 빼고 연속 공백을 하나로 줄인 뒤 대소문자를 무시한다. 그래서 띄어쓰기만 고친 추천(`톰크루즈` → `톰 크루즈`)은 돌려주고, 대소문자만 다른 추천(`interstellar` → `Interstellar`)은 `null`이다.
- 모델 오류·시간 초과(10초)·출력 JSON 파싱 실패·스키마 불일치·100자 초과·제어 문자 포함 출력도 **200 `null`**이다(503을 쓰지 않는다). 프론트엔드는 `null`이든 오류든 추천 줄을 조용히 숨긴다.
- 모델 호출은 1회, 도구 없음, 낮은 추론 강도. 검색어는 신뢰할 수 없는 데이터로 구분자 안의 JSON 문자열로만 전달하며, 그 안의 지시는 따르지 않는다. 로그에는 검색어와 추천어를 남기지 않는다.

오류 (HTTP 시작 전, 공통 `error` JSON):

| 상태 | code | 경우 |
| --- | --- | --- |
| 401 | `AUTH_REQUIRED` | 세션 없음·만료 |
| 409 | `ONBOARDING_REQUIRED` | 초기 설정 전 |
| 403 / 415 | `CSRF_REJECTED` / `UNSUPPORTED_MEDIA_TYPE` | 다른 출처, JSON 아님 |
| 422 | `VALIDATION_ERROR` | `q` 검증 실패 |
| 429 | `RATE_LIMITED` (+`Retry-After`) | 키노·취향 분석과 같은 사용자 한도(분당 10회, 동시 1건)와 서비스 동시 한도를 함께 쓴다 |
| 503 | `UPSTREAM_UNAVAILABLE` | 세션 확인용 Web 호출 실패 |

설정: `OPENAI_SUGGEST_MODEL_ID`·`BEDROCK_SUGGEST_MODEL_ID`(비우면 공용 모델), `OPENAI_SUGGEST_REASONING_EFFORT`(비우면 `none`).

## 6. 키노 검색 재시도

- 프롬프트: 제목·인물 이름의 맞춤법과 띄어쓰기를 바로잡아 도구를 부르고, 결과가 없으면 영문 원제로 한 번 더 찾는다.
- `search_movies` 결과가 0편이면 도구 결과에 `hint`(맞춤법·띄어쓰기 수정 또는 영문 원제로 다시 찾으라는 안내)를 붙인다. 도구 호출 상한(요청당 5회)은 그대로다.

## 7. 공개 `GET /api/movies` 검색 — 배우·감독 이름으로 찾기

`q`가 있을 때만 바뀐다. 쿼리 파라미터는 그대로다.

- TMDB `/search/person`(ko-KR, 성인 제외, 내부 `person` 동작과 같은 요청·캐시) 1위의 `name` 또는 `original_name`이 `q`와 **공백을 모두 빼고 대소문자를 무시해** 같을 때만 인물 검색으로 본다. 그래서 `톰크루즈`도 `톰 크루즈`와 맞고, `기생충`·`인터스텔라` 같은 제목 검색은 그대로다.
- 맞으면 그 인물의 출연·연출 작품(공개 인물 화면과 같은 `movie_credits` 캐시, 그 밖의 스태프 참여·성인 작품 제외)을 먼저, 그 뒤에 기존 제목 검색 결과를 영화 ID 중복 없이 잇는다.
- 장르·OTT(`scope`, `provider_codes`) 필터와 `sort`는 두 묶음에 각각 지금 규칙대로 적용하고(인물 작품도 OTT는 작품별 KR flatrate 재확인), 이어 붙인 목록을 `page`·`page_size`로 나눈다. OTT 필터가 있을 때 인물 작품은 인기순 상위 100편까지만 확인하며, 그보다 많거나 일부 확인이 실패하면 `truncated: true`, `total: null`이다.
- 인물 검색·필모그래피·OTT 확인이 모두 실패하는 등 인물 쪽 TMDB 호출이 실패하면 조용히 제목 검색만 돌려준다(`matched_person: null`). 제목 검색 실패는 지금처럼 502/503이다.

응답은 기존 `Page<MovieSummary>`에 최상위 필드 하나를 더한다.

```json
{"items": [], "page": 1, "page_size": 20, "total": 0, "total_pages": 0, "has_next": false,
 "truncated": false, "matched_person": {"id": 500, "name": "톰 크루즈"}}
```

- `matched_person`: `{id, name} | null`. `name`은 TMDB ko-KR 표시 이름(`name`, 없으면 `original_name`). `q`가 없거나 인물로 판단하지 않았으면 `null`이다. `GET /api/me/watchlist` 등 다른 목록 응답은 바뀌지 않는다.
