# FGL-10 취향 분석 계약 (`POST /api/ai/taste`)

## 1. 기준

- [노션 03 API 상세 설계 7절](https://www.notion.so/431830794ccf8152b4a7fd60993451bb), [노션 06 8절](https://www.notion.so/431830794ccf81bf8467c386fd12c296), 2026-12-10 조회.
- 구현: `services/ai/app/api/taste.py`, `services/ai/app/services/taste.py`. 통계와 revision은 Web `GET /api/me/report`와 같은 `taste_context()` 값이다.

## 2. 요청

`POST /api/ai/taste`, 같은 출처 쿠키, `Content-Type: application/json`, `Origin` 필수 (키노 채팅과 같은 규칙).

```json
{"year": null, "report_revision": "<GET /api/me/report 응답의 revision>"}
```

- `year`: `null`(전체) 또는 1900~2100. 리포트를 조회한 기간과 같은 값을 보낸다.
- `report_revision`: 같은 기간 `GET /api/me/report`의 `revision` 그대로. 1~128자.
- 다른 필드는 422 (`user_id` 등).

## 3. 응답 (200, JSON, `Cache-Control: no-store`)

```json
{
  "report_revision": "<요청 값>",
  "summary": "지금까지 6편을 기록했고, 가장 많이 본 장르는 드라마(3회), 코미디(2회)예요. ...",
  "recommendations": [
    {"id": 1538497, "title": "...", "original_title": "...", "release_date": "...",
     "release_year": 2025, "poster_url": "...", "backdrop_url": null, "genre_ids": [35],
     "rating": 3.8, "vote_count": 412, "popularity": 12.3, "watched": false,
     "bookmarked": false, "personal_rating": null,
     "reason": "많이 본 코미디 장르와 이어지는 작품이에요."}
  ]
}
```

- `recommendations`: `MovieSummary` 필드 + `reason`, 0~3편. 후보가 없으면 빈 배열이며 정상 응답이다.
- 추천 작품은 품질 기준(제목·포스터·한국어 줄거리·투표 100건 이상)을 통과하고, 전체 관람 기록 기준 미관람작이다 (연도별 분석이어도 전체 기록 기준).
- `summary`: 모든 문장을 서버가 쓴다 (FGL-10-B-R1). 리포트 값으로 쓴 사실 문장(관람 편수, 많이 본 장르와 횟수, 가장 자주 만난 영화인 — 동률이면 함께 표기, 1~4편이면 "기록이 적다"는 안내) 뒤에, 통계가 뒷받침하는 해석 한 문장이 붙을 수 있다. 어조는 해요체.
- 해석은 서버가 통계로 허용한 유형 중 모델이 고른 하나를 서버 템플릿으로 쓴다. 모델의 자유 문장은 응답에 들어가지 않는다. 근거가 없으면 해석 없이 사실 문장만 반환한다.

| 유형 | 허용 조건 (관람 5편 이상일 때만) | 문장 |
|---|---|---|
| genre_concentration | 1위 장르가 단독 1위이고, 관람 영화의 50% 이상·3편 이상에 포함 | 특히 {장르} 장르 작품을 자주 보는 편이에요. |
| genre_diversity | 관람 장르 5개 이상이고, 어떤 장르도 관람 영화의 40%를 넘지 않음 | 한 장르에 치우치지 않고 여러 장르를 고르게 보는 편이에요. |
| preference_overlap | 설정한 선호 장르가 관람 3위 이내 횟수이고 2편 이상 | 설정한 선호 장르인 {장르} 작품을 실제로도 자주 보는 편이에요. |
| preference_difference | 선호 장르가 자주 본 장르가 아니고, 다른 장르가 단독 1위 | 설정한 선호 장르는 {장르}이지만, 실제 기록에서는 {1위 장르} 장르를 더 많이 봤어요. |

- 장르 비율은 "그 장르가 포함된 관람 영화 수 / 관람 편수"로 판단한다. 리포트의 `percentage`(장르 발생 횟수 기준)와 분모가 다르므로 섞지 않는다.

## 4. 오류

| HTTP | code | 의미 | 화면 처리 제안 |
| --- | --- | --- | --- |
| 401 | AUTH_REQUIRED | 로그인 필요 | 로그인 이동 |
| 403 | CSRF_REJECTED | Origin 불일치 | — |
| 409 | ONBOARDING_REQUIRED | 초기 설정 미완료 | 설정 이동 |
| 409 | REPORT_CHANGED | 보낸 revision이 현재와 다름, 또는 분석 중 기록이 바뀜 | 리포트 재조회 후 분석 다시 시작 |
| 409 | NO_WATCH_HISTORY | 해당 기간 관람 기록 0편 | 분석 버튼 비활성 또는 안내 |
| 422 | VALIDATION_ERROR | 형식 오류 | — |
| 429 | RATE_LIMITED | 키노 채팅과 합산 분당 10회, 동시 1회 (`Retry-After`) | 대기 후 재시도 |
| 502 | UPSTREAM_ERROR | 모델 응답을 쓸 수 없음 | 재시도 |
| 503 | UPSTREAM_UNAVAILABLE | 추천 후보·리포트 조회 장애 | 재시도 |
| 503 | AI_UNAVAILABLE | Bedrock 장애 또는 90초 초과 | 재시도 |

- 통계 화면(`GET /api/me/report`)과 AI 분석 상태는 독립이다. 분석 실패 시 통계는 그대로 둔다.
- 기간 변경이나 관람·별점 변경 뒤 늦게 도착한 분석은 버린다 (응답의 `report_revision`으로 확인 가능).
