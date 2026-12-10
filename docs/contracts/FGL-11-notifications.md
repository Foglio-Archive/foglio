# FGL-11 알림 프론트엔드 계약

## 1. 기준과 확인 범위

2026-12-10 기준 [노션 03. API 상세 설계](https://www.notion.so/431830794ccf8152b4a7fd60993451bb) 1장, 1.1절, 10장(WF-16)을 따른다. [노션 04. SQLite DB 및 ERD 설계](https://www.notion.so/431830794ccf814fb042cbd050169361) 4.5절의 알림 저장 규칙을 함께 확인했다. B가 실제 응답과 아래 프론트엔드 해석을 확인해야 한다.

## 2. 요청과 응답

| 요청 | 입력 | 성공 응답 |
| --- | --- | --- |
| `GET /api/me/notifications` | `page`, `page_size` | `NotificationPage` |
| `PATCH /api/me/notifications/{notification_id}` | JSON `{"read":true}` | `Notification` |
| `POST /api/me/notifications/read-all` | 본문 없음 | `{"unread_count":0,"updated_count":n}` |

알림 DTO는 `id`(UUID 문자열), `movie_id`(양의 정수), `title`, `poster_url`, `reasons`(`artist`, `watchlist` 문자열 배열), `message`, `created_at`(UTC ISO 8601), `read_at`(UTC ISO 8601 또는 null), `is_read`를 사용한다. `poster_url`이 없으면 자리 표시자를 사용한다.

목록은 공통 `items`, `page`, `page_size`, `total`, `total_pages`, `has_next`, `truncated`에 `unread_count`를 더한다. `total`, `total_pages`는 null을 허용한다. 한 번에 20개를 조회하고 `has_next`일 때 다음 페이지를 불러온다. 종의 숫자는 현재 페이지의 미읽음 개수가 아닌 서버의 `unread_count`다.

## 3. 화면과 동기화

Figma `139:5764`의 WF-16 `5:1308`, `8:866`은 드롭다운이다. 별도 전체 목록 페이지는 정의되어 있지 않다. 사유는 "좋아하는 아티스트", "보고 싶은 목록"으로 표시하고 영화 상세 `/movies/{movie_id}`로 연결한다.

화면 진입, 드롭다운 열기, 창 포커스 복귀 시 목록을 다시 조회한다. 노션 10장의 제안에 따라 화면이 보이는 동안 60초마다 갱신한다. 읽음 변경은 즉시 표시하고 실패하면 목록과 배지를 변경 전 상태로 복원한다. 변경 중에는 중복 요청과 갱신 요청을 막는다. 404와 5xx는 조회 실패로 표시하며 재시도를 제공한다. 성공한 빈 목록만 빈 상태로 표시한다.

실제 요청은 동일 출처 `/api`와 세션 쿠키를 사용하고 캐시를 사용하지 않는다. `notif_mock=1`일 때만 `frontend/lib/api/mock/notifications.ts`의 예시를 사용한다. 실패한 실제 요청을 예시 데이터로 대체하지 않는다.

## 4. B 구현 확인 사항

- 사용자 범위를 세션으로 한정하고 다른 사용자의 알림은 404로 응답한다.
- 단건 읽음은 멱등이며 최초 `read_at`을 유지한다. 모두 읽음은 현재 사용자의 전체 알림에 적용한다.
- DB의 `artist_reason`, `watchlist_reason` 플래그를 `reasons` 배열로 변환한다. 제목과 포스터는 영화 테이블 조인으로 제공한다.
- `unique(user_id,movie_id)`로 중복을 방지하고 사유를 합쳐도 기존 `created_at`, `read_at`을 유지한다.
- 현재 관심 목록과 좋아하는 감독, 배우 관계를 기준으로 KR 일반 극장 개봉을 확인한다. 등록 전 개봉작은 소급 생성하지 않는다.
- 개봉일 불확실과 외부 API 실패를 개봉 없음으로 확정하지 않는다. 배치 잠금, 재시작 멱등성, 성공 체크포인트를 구현한다.
- 외부 이메일과 푸시는 범위 밖이다. 배치 시각 09:00 KST와 60초 polling은 노션의 제안값이다.
- `PATCH`의 `read=true`를 JSON 본문으로 전송하는 해석, 목록 정렬과 `poster_url`의 null 허용 여부를 B가 확인한다.
