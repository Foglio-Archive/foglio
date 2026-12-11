# FGL-11-A 알림 UI 구현 및 검증

## 1. 구현 결과

2026-12-10 기준 헤더 알림 드롭다운을 노션 알림 API 계약에 연결했다. 종의 숫자 배지, 개봉 알림 목록, 영화 상세 이동, 단건 읽음과 모두 읽음을 지원한다. 단건 읽음은 알림 링크 클릭으로 처리한다. 사유와 읽음 상태는 링크 안의 `sr-only` 설명으로 제공한다. 읽음 변경은 즉시 표시하고 실패하면 목록과 미읽음 수를 복원한다.

`services/web/app/api/`와 `services/web/app/main.py`를 확인한 결과 알림 라우터는 아직 없었다. 실제 `GET /api/me/notifications` 응답도 404였다. 이번 변경은 프론트엔드 구현이며 실제 알림 생성과 읽음 저장은 B 구현 후 연동 확인이 필요하다.

## 2. 확인한 계약

기준은 [노션 03. API 상세 설계](https://www.notion.so/431830794ccf8152b4a7fd60993451bb) 1장, 1.1절, 10장(WF-16)과 [노션 04. SQLite DB 및 ERD 설계](https://www.notion.so/431830794ccf814fb042cbd050169361) 4.5절이다. 문서는 읽기만 했으며 변경하지 않았다. 프론트엔드 해석과 B 확인 사항은 [알림 계약](../contracts/FGL-11-notifications.md)에 정리했다.

| 항목 | 사용 필드 또는 동작 |
| --- | --- |
| 알림 | `id`, `movie_id`, `title`, `poster_url`, `reasons`, `message`, `created_at`, `read_at`, `is_read` |
| 페이지 | `items`, `page`, `page_size`, `total`, `total_pages`, `has_next`, `truncated`, `unread_count` |
| 조회 | `GET /api/me/notifications?page=1&page_size=20` |
| 단건 읽음 | `PATCH /api/me/notifications/{notification_id}`, JSON `{"read":true}` |
| 전체 읽음 | `POST /api/me/notifications/read-all`, 본문 없음, 응답 `unread_count`, `updated_count` |
| 사유 | `artist`는 좋아하는 아티스트, `watchlist`는 보고 싶은 목록 |
| 개봉 알림 | KR 일반 극장 개봉 확인, 등록 전 개봉작 소급 생성 금지 |

`read_at`은 최초 읽음 시각을 유지한다. DB 사유 플래그는 API의 `reasons` 배열로 변환하며, 중복 영화의 사유를 합쳐도 기존 `created_at`, `read_at`을 보존해야 한다. 배지는 현재 페이지의 알림 수가 아닌 응답의 전체 `unread_count`를 사용한다.

## 3. 변경 파일

| 파일 | 변경 내용 |
| --- | --- |
| `frontend/lib/types/notification.ts` | 알림 계약 타입, 전체 읽음 응답 타입, 계약 외 `poster_path` 제거 |
| `frontend/lib/api/notifications.ts` | 기존 공통 요청 함수로 GET, PATCH, POST 연결, 예시 모듈 조건부 로딩 |
| `frontend/lib/api/mock/notifications.ts` | WF-16 예시 응답과 조회, 읽음 상태, 실패 시나리오 |
| `frontend/lib/api/useNotifications.ts` | 조회 취소, 낙관적 변경과 롤백, 중복 변경 차단, 포커스와 polling 갱신 |
| `frontend/components/notification/NotificationBell.tsx` | 숫자 배지, 상태별 화면, 키보드 초점, 상세 링크, 다음 페이지 |
| `frontend/tests/notifications.e2e.mjs` | 화면별 동작과 실제 HTTP 클라이언트 계약 검증 함수 |
| `docs/contracts/FGL-11-notifications.md` | 노션 계약의 프론트엔드 해석, B 구현 확인 사항 |

기존 헤더와 API 클라이언트를 재사용했다. `Header`의 기존 Suspense 경계 안에서 `useSearchParams`를 사용한다. Next.js 16.5.1의 설치된 내장 문서에서 검색 매개변수, 클라이언트 컴포넌트, Link 규칙을 확인했다. 의존성 추가와 잠금 파일 변경은 없다.

## 4. 실제 실행과 결과

다음 명령은 `frontend/`에서 실행했다. 마지막 화면 수정 후 lint, typecheck, build를 다시 통과했고 새 프로덕션 서버로 화면을 검증했다.

| 명령 | 실제 결과 |
| --- | --- |
| `npm install --ignore-scripts --no-package-lock --no-audit --no-fund` | 기존 의존성 355개 설치, peer dependency 경고 발생, 종료 0 |
| `npm run lint` | `ESLint: No issues found`, 종료 0 |
| `npm run typecheck` | `next typegen` 및 `tsc --noEmit` 통과, 종료 0 |
| `npm run build` | Next.js 16.5.1 프로덕션 빌드 통과, 정적 페이지 52개 생성, 종료 0 |
| `npm run start -- --hostname 127.0.0.1 --port 3211` | 프로덕션 서버 시작, 이 서버를 대상으로 화면 검증 |
| `curl -s -o /tmp/fgl-11-api-response.txt -w '%{http_code}' http://127.0.0.1:8000/api/me/notifications` | 실제 Web 응답 404 |
| `git diff --check` | 공백 오류 없음 |

`frontend/tests/notifications.e2e.mjs`의 `verifyNotifications`를 Playwright로 1920x1080과 390x844에서 각각 실행했다. `verifyNotificationsContract`는 390x844에서 실제 클라이언트의 HTTP 응답을 제어하며 실행했다. 총 106개 검증을 통과했다. 단건 읽음은 링크의 기본 이동만 막고 실제 클릭 처리로 검증했다. 클릭 직후 패널 닫힘과 배지 감소를 확인한 뒤 다시 열어 미읽음 점 제거를 확인했다. 실패 시에는 미읽음 점과 배지 복원, 오류 안내를 확인했다.

| 검증 묶음 | 결과 |
| --- | --- |
| 1920x1080 화면 | 43개 통과 |
| 390x844 화면 | 43개 통과 |
| HTTP 계약과 갱신 | 20개 통과 |

두 화면 모두 배지, 목록, 사유, 상세 이동, 단건 읽음, 전체 읽음, 각 변경 실패와 복원, 빈 목록, 조회 오류와 재시도, 99+ 배지, 긴 제목, 다음 페이지를 확인했다. Escape 초점 복귀, Enter 열기, 패널 초점, Tab 이동, 외부 클릭 닫기도 통과했다. 예시 모드의 알림 API 요청은 0건이며 각 화면 실행의 런타임 예외도 0건이다.

HTTP 계약 검증에서는 503 조회 오류를 빈 목록과 구분했고, 지연 응답으로 로딩 화면을 확인했다. 전체 미읽음 수 107개, 포스터 누락, PATCH 경로와 JSON 본문, POST 무본문, JSON이 아닌 500 응답의 롤백을 확인했다. 변경 중에는 포커스 재조회와 추가 읽음 요청을 차단하며, 변경 후 포커스 재조회와 60초 polling이 실행되는 것도 확인했다. 60초 검증은 시간을 제어해 실행했다. KST 자정 직전과 직후의 생성 시각으로 어제와 오늘 표시를 확인했고, 지난 날짜의 월일 표시도 검증했다.

## 5. Figma 비교와 캡처

[Figma 알림 섹션](https://www.figma.com/design/aCdW6BTstsfCW85hW64BpY?node-id=139-5764)의 WF-16 `5:1308`, `8:866`을 읽기만 했다. 별도 전체 목록 페이지는 정의되어 있지 않아 드롭다운 안에 알림 더 보기를 구현했다.

데스크톱은 원본의 폭 420px, 화면 위치 x=1415, y=94, 52x72 포스터, 67px 헤더, 종이 배경과 버건디 색상, 항목 구분선을 맞췄다. Figma를 화면의 기준으로 삼아 개별 읽음 버튼과 눈에 보이는 사유 칩을 제거했다. 항목은 굵은 메시지와 작품명, 날짜를 담은 메타 한 줄로 구성하고 오른쪽에는 미읽음 점만 표시한다. 날짜는 KST 기준 오늘, 어제 또는 월일로 표시한다. 사유와 읽음 상태는 링크 안의 `sr-only` 설명으로 유지한다. 미읽음 항목의 링크를 누르면 낙관적으로 읽음 처리하고 패널을 닫으며, 실패하면 이전 상태로 복원한다. 모두 읽음 동작은 유지했다. 모바일은 좌우 16px 여백과 화면 높이 안의 스크롤을 적용했다.

Playwright로 측정한 패널은 1920x1080에서 x=1415, y=94, 폭 420px, 높이 398px이고, 390x844에서는 x=16, y=96, 폭 358px, 높이 398px이다. 포스터는 두 화면 모두 52x72px이다. 패널, 단건 읽음, 단건 실패 복원, 기본 목록, 긴 제목 캡처와 두 비교 이미지를 갱신했다. 단건 캡처는 링크 클릭으로 닫힌 패널을 다시 연 상태다.

비교 이미지를 다시 보니 글자가 Figma보다 작아서 크기를 맞췄다. 메시지 18px, 작품명과 날짜 16px, "모두 읽음" 17px이고, 미읽음 점은 메시지 첫 줄 높이에 둔다. 위 표의 캡처는 조정 전이고, 조정 뒤 패널은 [이 캡처](FGL-11-A/panel-font-adjusted-1920.jpg)다(Playwright로 측정한 글자 크기 18px, 16px).

- [Figma 원본](FGL-11-A/figma-wf16.jpg)
- [1920px 나란히 비교](FGL-11-A/figma-comparison-1920.jpg)
- [390px 나란히 비교](FGL-11-A/figma-comparison-390.jpg)

| 상태 | 1920x1080 | 390x844 |
| --- | --- | --- |
| 기본 목록과 배지 | [캡처](FGL-11-A/mixed-1920.jpg) | [캡처](FGL-11-A/mixed-390.jpg) |
| 단건 읽음 | [캡처](FGL-11-A/read-one-1920.jpg) | [캡처](FGL-11-A/read-one-390.jpg) |
| 모두 읽음 | [캡처](FGL-11-A/read-all-1920.jpg) | [캡처](FGL-11-A/read-all-390.jpg) |
| 단건 실패 복원 | [캡처](FGL-11-A/rollback-one-1920.jpg) | [캡처](FGL-11-A/rollback-one-390.jpg) |
| 전체 실패 복원 | [캡처](FGL-11-A/rollback-all-1920.jpg) | [캡처](FGL-11-A/rollback-all-390.jpg) |
| 빈 목록 | [캡처](FGL-11-A/empty-1920.jpg) | [캡처](FGL-11-A/empty-390.jpg) |
| 조회 오류 | [캡처](FGL-11-A/error-1920.jpg) | [캡처](FGL-11-A/error-390.jpg) |
| 재시도 성공 | [캡처](FGL-11-A/retry-1920.jpg) | [캡처](FGL-11-A/retry-390.jpg) |
| 99+와 긴 제목 | [캡처](FGL-11-A/overflow-1920.jpg) | [캡처](FGL-11-A/overflow-390.jpg) |
| 실제 API 404 | [캡처](FGL-11-A/real-missing-1920.jpg) | [캡처](FGL-11-A/real-missing-390.jpg) |

[로딩 화면](FGL-11-A/loading-390.jpg)과 [실제 클라이언트의 503 화면](FGL-11-A/real-503-390.jpg)도 저장했다. 캡처와 비교 이미지 모두 JPEG이며 총 27개다. 배경의 홈 섹션에도 기존 API 오류가 표시되지만 알림 영역 검증과 런타임 예외 검증은 별도로 통과했다.

## 6. 예시 모드와 실제 모드

| 주소 | 동작 |
| --- | --- |
| `/?notif_mock=1` | 기존 예시 소스의 알림 3개, 미읽음 2개 |
| `/?notif_mock=1&notif_scenario=empty` | 성공한 빈 목록 |
| `/?notif_mock=1&notif_scenario=error` | 첫 조회 503, 다시 시도하면 목록 표시 |
| `/?notif_mock=1&notif_scenario=read-error` | 단건과 전체 읽음 실패, 변경 전 상태 복원 |
| `/?notif_mock=1&notif_scenario=overflow` | 알림 105개, 긴 제목, 20개 페이지, 99+ 배지 |
| `/?notif_mock=1&notif_scenario=paged` | 알림 23개, 두 페이지 |
| `/` 또는 `/?notif_scenario=empty` | 실제 API 호출, 예시 소스 사용 안 함 |

예시 읽음 상태는 현재 헤더 인스턴스에만 유지되며 새로고침하면 초기화된다. 화면 진입, 드롭다운 열기, 창 포커스 복귀 시 재조회하고 보이는 창에서 60초마다 갱신한다. 실패한 실제 요청을 예시로 대체하지 않는다. 실제 API가 없는 404에서도 오류 안내와 재시도 버튼을 보여 주며 화면은 유지된다.

## 7. B 구현과 남은 연동 확인

B는 알림 조회, 단건 읽음, 전체 읽음 API와 개봉 확인 배치를 구현해야 한다. 현재 사용자 범위, 페이지 응답, 전체 `unread_count`, 최초 `read_at` 보존, 중복 영화 사유 병합이 필요하다. 개봉일 불확실과 외부 API 실패는 보류하고 배치 잠금과 체크포인트 복구를 보장해야 한다.

노션의 `read=true`를 JSON 본문으로 전송하는 해석, 목록 정렬, `poster_url`의 null 허용 여부, 제안된 배치 시각과 polling 주기는 B 확인 사항이다. 실제 인증 사용자로 목록과 변경을 검증하는 단계는 API 구현 후 필요하다. 외부 이메일, 푸시, websocket, 새 DB 변경은 이번 범위에 포함하지 않았다.

## 8. 세션 만료와 로그아웃 뒤 알림 조회 중단 (2026-12-11)

B의 알림 API 인계(PR #42 21장)는 "로그아웃하거나 401을 받으면 polling을 멈춘다"고 정했다. 기존 화면은 401을 받아도 이전 목록과 미확인 배지를 그대로 두었다. 60초 주기와 포커스 복귀 때에도 조회를 계속 다시 보냈다.

- `useNotifications`가 401을 받으면 목록과 배지를 지우고 자동 재조회(60초 주기, 포커스, 화면 표시 전환)를 멈춘다. 사용자가 알림창의 "다시 시도"를 누르는 직접 조회는 그대로 허용한다.
- 로그아웃 이벤트(`foglio:session-cleared`)를 받으면 진행 중인 조회를 취소한다. 배지를 비우고 자동 재조회도 멈춘다.
- 조회가 다시 성공하면 자동 재조회를 재개한다. 로그인 화면을 거쳐 돌아오면 헤더가 새로 마운트되므로 처음부터 조회한다.

검증은 `npm run lint`, `npm run typecheck`, `next build` 뒤 프로덕션 서버(Web에 닿지 않는 주소, 시험용 세션 쿠키)에서 `tests/notifications.e2e.mjs`의 `verifyNotificationsAuth`와 같은 절차를 Playwright로 실행했다. 시계를 고정한 채 알림 API 응답을 200에서 401로 바꿔 확인했다.

| 확인 | 결과 |
| --- | --- |
| 로그인 상태 배지 3개 | 통과 |
| 401 뒤 배지 초기화 | 통과 |
| 401 뒤 3분 경과와 포커스 복귀에도 재조회 0건 | 통과 |
| 다시 진입하면 조회 재개 | 통과 |
| 로그아웃 이벤트 뒤 배지 초기화, 2분 동안 재조회 0건 | 통과 |

B의 실제 알림 API와 연결한 확인은 PR #42 병합 뒤에 한다.
