# FGL-16-B 검색 OTT 필터 · 상세 OTT 목록 · 키노 인물 검색 계약 변경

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
