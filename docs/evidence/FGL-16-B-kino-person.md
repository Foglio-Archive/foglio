# FGL-16-B 키노 인물 검색 · 전체 범위 OTT 필터 · 넷플릭스 광고형 제외 (백엔드)

브랜치 `fix/FGL-16-kino-person-b` (기준 `origin/main` a22dbbf). 계약은 `docs/contracts/FGL-16-B-search-person.md`에 먼저 적었다.

## 변경

| 영역 | 내용 |
|---|---|
| 계약 | `FGL-16-B-search-person.md` 신규, `FGL-09-internal.md` 4.2 표에 `person` 행 추가 |
| Web | `/internal/movies/query` `action=person`: TMDB `/search/person` 첫 결과 → 공개 인물 화면과 같은 `movie_credits` 캐시, `role`(any·actor·director)·`sort`(popular·release_desc)·`page`(20편씩) |
| Web | `flatrate_ids`: `scope=all`이면 필터 가능한(`available_for_filter=1`) OTT 코드만 허용(이전: 400). `/api/movies`, `/api/me/watchlist`에 적용. `my_ott` 규칙은 그대로 |
| Web | `merge_providers`: 제공처 1796(Netflix Standard with Ads) 제외 → 상세·보고 싶은 목록·내부 `providers`에서 보이지 않음 |
| AI | 키노 도구 `search_person_movies`(입력 검증 extra=forbid), 목록 표시는 discover와 같이 추천 가능 작품만, 인물 미발견 안내 문구 |
| AI | 프롬프트: 배우·감독 이름이면 `search_person_movies` 사용, 인물 이름을 `search_movies`에 넣지 않음. `PROMPT_VERSION` kino-v2 → kino-v3 |

원인(키노가 톰 크루즈 영화를 못 찾음): 도구가 제목 검색·장르/OTT 탐색뿐이라 인물로 찾을 방법이 없었다. 로컬 로그에서 해당 질문은 `outcome=ok cards=0`이었다.

## 검증

### 정적 검사와 단위 테스트

```text
services/web$ ruff check .            → All checks passed!
services/web$ ruff format --check .   → 91 files already formatted
services/web$ pytest -q               → 885 passed (181.13s)
services/ai$ ruff check .             → All checks passed!
services/ai$ ruff format --check .    → 43 files already formatted
services/ai$ pytest -q                → 313 passed (17.31s)
```

추가·갱신 테스트:

| 테스트 | 확인 |
|---|---|
| `test_internal_api.py::test_person_finds_movies_by_name_and_role` | 인기순 정렬, 제작(Producer)·성인 작품 제외, role actor/director, release_desc, 2페이지 빈 결과, 검색어 공백 제거 |
| `test_internal_api.py::test_person_without_a_match_is_empty` | 인물 없음 → `person: null`, 200 |
| `test_internal_api.py::test_malformed_person_queries_are_422` | 빈 이름, 101자, 잘못된 role/sort, 추가 필드 → 422 |
| `test_movies.py::test_all_scope_filters_any_filterable_ott` | 구독 없는 사용자도 `scope=all&provider_codes=netflix` 가능, 작품별 flatrate 재확인, `my_ott`는 여전히 400 |
| `test_movies.py::test_invalid_filters` | 필터 불가·알 수 없는 코드는 `scope=all`에서도 400 |
| `test_movies.py::test_netflix_ad_tier_is_hidden` | 1796 + 8 → 8만 표시 |
| `test_records.py::test_watchlist_my_ott_is_flatrate_on_the_users_subscriptions` | 보고 싶은 목록 `scope=all&provider_codes=wavve`(미구독) 허용, 잘못된 코드 400 |
| AI `test_candidates.py::test_person_tool_*` | 도구 입력 전달, 추천 가능 행만 표시, 인물 미발견 안내, 잘못된 role은 Web 호출 없이 거부 |
| AI `test_security.py`, `test_r3_openai.py` | 허용 도구 목록에 `search_person_movies` 추가 |

### 로컬 통합 (프론트엔드 브랜치와 합친 임시 작업트리, push 안 함)

```text
docker compose -p foglio --env-file ../foglio/.env up --build -d
web/ai/game  /api/health/live, /api/health/ready → 모두 200
frontend     /api/health/live, /api/health/ready → 200
```

- 키노 "톰 크루즈 영화 추천해줘"(OpenAI gpt-6-luna, 1회 호출): 카드 4장(미션 임파서블: 폴아웃, 엣지 오브 투모로우, 마이너리티 리포트, 탑건).
  로그 `prompt=kino-v3 outcome=ok model_calls=2 tool_calls=1 ... cards=4 seconds=8.54`. 수정 전 같은 질문은 `cards=0`.
- 탐색 `?provider_codes=netflix&sort=rating`(전체 범위): 목록과 번호 페이지 정상, 400 없음.
- 인터스텔라 상세 OTT: Netflix(내 구독), wavve만 표시(광고형 없음).

## 운영 반영

EKS AI·Web은 이 변경이 들어간 새 이미지를 빌드·push하고 매니페스트 digest PR, Argo CD 수동 Sync를 거쳐야 바뀐다(별도 승인). 프론트엔드 PR(`fix/FGL-16-ui-polish-b`)의 탐색 "전체" OTT 필터는 이 Web 변경이 먼저 배포돼야 400이 나지 않는다.
