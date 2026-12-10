# FGL-09-A 키노 채팅 UI 구현 및 검증

## 1. 구현 범위와 계약

2026-12-10 기준, 기존 고정 KI 버튼에 키노 패널을 연결했다. 소개, 응답 생성 중, 추천 영화, 오류 화면과 모바일 레이아웃을 구현했다. 대화는 메모리에만 유지하며 새 대화, 새로고침, 로그아웃으로 폐기한다. 패널을 닫으면 진행 중인 요청을 취소하고 기존 대화는 유지한다.

### 1-1. 계약 출처와 필드

- [노션 03 API 상세 설계 8절 키노 AI](https://www.notion.so/431830794ccf8152b4a7fd60993451bb): 요청, SSE, 오류, 대화 수명.
- [노션 06 키노 AI 프롬프트 및 도구 호출 설계 3절, 6절](https://www.notion.so/431830794ccf81bf8467c386fd12c296): 전체 생성 90초, 추천 그룹과 개수, 영화 검증 책임.
- 저장소 계약: [FGL-09-kino.md](../contracts/FGL-09-kino.md).

| 구분 | 사용 필드 |
| --- | --- |
| POST `/api/ai/chat` | `messages: [{role, content}]`, `locale: "ko-KR"` |
| start | `request_id` |
| delta | `text` |
| movies | `items: [{movie, providers, reason, category}]` |
| done | `finish_reason` |
| error | `code`, `message`, `retryable` |
| movie | 기존 `MovieSummary`, 링크는 `/movies/{movie.id}` |
| providers | 기존 `ProviderAvailability`, `provider_id`, `code`, `name`으로 표시 |
| category | `my_ott`, `other_ott`, `general` |

`fetch` POST와 `ReadableStream`으로 읽는다. UTF-8와 CRLF가 청크 사이에서 잘려도 이벤트를 조립하며 주석 heartbeat는 무시한다. `done` 없는 EOF는 미완성 답변으로 처리한다. 재시도는 실패한 응답만 교체한다. HTTP 401, 403, 422는 같은 요청의 재시도 버튼을 제공하지 않는다.

문맥은 완료된 문답만 포함한다. 최근 최대 20개 메시지, 메시지별 최대 2000자, 합계 12000자 제한을 적용하고 오래된 문답부터 제외한다. 11회 연속 전송 검증에서 마지막 요청은 메시지 7개, 11605자였고 개별 메시지 최대 길이는 2000자였다.

### 1-2. 변경 파일

| 파일 | 변경 목적 |
| --- | --- |
| `frontend/components/layout/KiLauncher.tsx` | 기존 고정 버튼에 패널 연결, 모바일 위치와 포커스 표시 |
| `frontend/components/kino/KinoPanel.tsx` | 소개, 대화, 추천 그룹, 오류, 재시도, 입력 UI |
| `frontend/components/kino/KinoPanel.module.css` | Figma 치수와 색상 토큰, 모바일 레이아웃 |
| `frontend/components/kino/useKinoChat.ts` | 요청 수명, 문맥 제한, 취소, 재시도, 로그아웃 폐기 |
| `frontend/lib/types/kino.ts` | 공개 요청과 이벤트 DTO |
| `frontend/lib/api/kino.ts` | POST 요청과 검증용 스트림 선택 |
| `frontend/lib/api/kino-stream.ts` | SSE 파서, 오류와 추천 카드 제한 |
| `frontend/lib/api/mock/kino.ts` | 분할 전송과 오류 재시도용 예시 스트림 |
| `frontend/lib/api/auth.ts`, `session-events.ts` | 로그아웃 요청 시작 시 대화 폐기 신호 |
| `frontend/public/images/kino-*.png` | Figma 캐릭터와 예시 영화 포스터 |
| `frontend/tests/kino-stream.test.mjs` | 파서와 취소 회귀 검사 |
| `frontend/package.json` | `test:kino` 명령 추가 |

기존 `Poster`, 장르 이름, OTT 로고 자산을 재사용했다. 내부 서비스 URL이나 비밀값을 클라이언트로 내보내는 설정은 추가하지 않았다.

## 2. 실행 명령과 실제 결과

### 2-1. 설치, 정적 검사, 운영 빌드

다음 명령은 저장소 루트에서 실행할 수 있다. 설치에는 별도 임시 캐시를 사용했다.

```bash
cd frontend
npm ci --cache /tmp/foglio-kino-npm-cache
npm run lint
npm run typecheck
npm run build
npm run test:kino
npm run start -- --hostname 127.0.0.1 --port 3110
```

| 명령 | 실제 결과 |
| --- | --- |
| `npm ci --cache /tmp/foglio-kino-npm-cache` | 종료 코드 0. 기존 ESLint 10과 일부 플러그인의 peer dependency 경고 발생 |
| `npm run lint` | 종료 코드 0, `ESLint: No issues found` |
| `npm run typecheck` | 종료 코드 0, `Types generated successfully`, TypeScript 오류 없음 |
| `npm run build` | 종료 코드 0, `Compiled successfully`, 정적 페이지 52/52 생성 |
| `npm run test:kino` | 종료 코드 0, tests 11, pass 11, fail 0 |
| `npm run start` | 운영 빌드 실행 후 Playwright로 화면 검증 |

최초 타입 검사에서 추천 분류의 인덱스 타입 오류를 발견해 수정한 뒤 전체 검사를 통과했다. 최초 단위 검사에서 실행기의 TypeScript 문법 제한을 발견해 오류 클래스의 필드 선언 방식도 수정했다. 단위 검사 실행 시 모듈 유형 자동 판별 경고는 남지만 검사는 모두 통과했다.

### 2-2. Playwright 화면 검증

운영 빌드의 `/?kino_mock=1`에서 1920x1080과 390x844를 각각 실행했다. 실제 대화 API 응답을 사용한 검증은 아니다.

| 시나리오 | 실제 결과 |
| --- | --- |
| KI 열기, 소개 화면 | 두 해상도에서 패널과 추천 질문 표시 |
| 청크 도착 | `오늘은 이런 ` 다음 `오늘은 이런 영화 어때?`와 줄바꿈까지 550ms 간격으로 본문 증가 확인 |
| 추천 카드 | 3개 렌더링, `/movies/157336`, `/movies/666277`, `/movies/693134` 링크 확인 |
| 상세 이동 | 인터스텔라 클릭 후 `/movies/157336` 이동, 다시 연 패널에서 대화 유지 |
| 응답 중지 | 중간 본문을 보존하고 850~1000ms 후에도 본문 변화 없음 |
| 패널 닫기 | 생성 중 닫은 뒤 다시 열어도 본문 변화 없음, 대화 유지 |
| 취소 전파 | fetch 경로를 제어한 응답에서 닫기와 새 대화 각각 AbortSignal과 reader.cancel 호출 관측 |
| 새 대화 | 응답과 초안 초기화, 취소 후 늦은 응답 표시 없음 |
| 오류와 재시도 | 두 해상도에서 오류 표시 후 재시도 성공, 질문 중복 없음 |
| 키보드 | Enter 전송, Shift+Enter 줄바꿈, 생성 중 전송 비활성, 빈 공백 전송 비활성 |
| 모달 동작 | Tab 포커스가 패널 안에 유지, ESC 닫기, KI 버튼으로 포커스 복귀 |
| 자동 스크롤 | 새 본문과 카드 도착 시 대화 하단으로 이동, 수동으로 과거 대화를 읽을 때 자동 이동 중단 |
| 긴 문장 | 공백 없는 긴 입력에서도 모바일 패널 scrollWidth와 clientWidth 모두 366px |
| 새로고침 | 대화 폐기 후 소개 화면 표시 |
| 로그아웃 | 설정 화면의 로그아웃 확인을 실행, 응답 대기 중 답변 0개와 빈 초안 확인, 이후 `/login` 이동 |
| 실제 요청 구조 | 제어한 응답을 통해 두 번째 요청이 user/assistant/user 3개 메시지와 locale을 보내는 것 확인 |
| 운영 자동 전환 방지 | switch 없는 실제 chat 404에서 오류 표시, mock 안내 없음 |

로그아웃 검증의 사용자 정보와 응답은 합성 데이터였다. 설정 UI가 호출하는 실제 로그아웃 함수와 화면 전환을 실행했으며 실제 사용자 계정의 세션을 변경하지 않았다. 상세 경로 이동은 확인했지만 실제 영화 데이터 연결까지 검증한 결과는 아니다. 미인증 상태에서 배경 홈 API는 401 오류를 표시했다.

파서 검사 11개는 분할 UTF-8, CRLF, heartbeat, 카드 없는 인사, 확장 이벤트, 여러 줄 data, 미완성 EOF, 잘못된 JSON, start 누락과 중복, retryable 보존, 영화 중복과 상한, 진행 중 취소, 완료 후 연결 해제를 포함한다. 일부 항목은 한 검사에서 함께 검증한다.

## 3. Figma 비교와 UI 보완

### 3-1. 비교 기준과 측정

파일 `aCdW6BTstsfCW85hW64BpY`, 섹션 `139:5764`를 읽기 전용으로 확인했다. 소개 `53:1673`, 추천 `53:1705`, 생성 중 `53:1803`, 오류 `53:1837`을 기준으로 구현했다.

| 대상 | Figma | 실제 화면 |
| --- | --- | --- |
| 데스크톱 패널 | x1294, y128, 600x840 | x1294, y128, 600x840 |
| 헤더 | 높이 88px | 88px |
| 입력 영역, 생성 완료 상태 | y878, 높이 90px | y878, 높이 90px |
| 추천 카드 | 너비 544px, 높이 152px | 544x152px |
| 모바일 패널 | 해당 섹션에 전용 프레임 없음 | x12, y12, 366x820, 가로 넘침 0px |

소개 화면은 캐릭터 220x124, 질문 버튼 높이 62px, 패널 모서리 16px를 맞췄다. 대조 이미지는 왼쪽이 Figma, 오른쪽이 실행 화면이다.

- [소개 대조](FGL-09-A/compare-intro.jpg)
- [생성 중 대조](FGL-09-A/compare-streaming.jpg)
- [추천 대조](FGL-09-A/compare-movies.jpg)
- [오류 대조](FGL-09-A/compare-error.jpg)

### 3-2. 차이와 보완

원본에는 없는 검증용 응답 안내를 대화 상단에 추가했다. 따라서 검증용 추천 화면의 카드 시작 위치는 원본보다 아래다. 생성 중에는 별도 응답 중지 행을 추가해 입력 영역이 높아진다. 오류 전 도착한 본문도 보존하므로 원본의 빈 오류 화면과 달리 미완성 답변이 함께 보일 수 있다.

카드 원본의 별도 줄거리 행은 공개 `MovieSummary`에 해당 필드가 없어 표시하지 않았다. 검증된 계약의 제목, 연도, 장르, 추천 이유, 제공 서비스만 사용한다. 장르 구분에는 슬래시를 사용했다. 원본의 임시 캐릭터와 영화 표지는 저장소 자산으로 저장했으며 응답 대기, 전송 비활성, 키보드 포커스와 모바일 줄바꿈을 보완했다. 90초가 지나도 완료되지 않으면 미완성 오류를 표시하고 요청을 취소한다.

### 3-3. 실행 화면

- 데스크톱: [소개](FGL-09-A/desktop-intro.jpg), [생성 중](FGL-09-A/desktop-streaming.jpg), [추천](FGL-09-A/desktop-movies.jpg), [취소](FGL-09-A/desktop-cancel.jpg), [오류](FGL-09-A/desktop-error.jpg).
- 모바일: [소개](FGL-09-A/mobile-intro.jpg), [생성 중](FGL-09-A/mobile-streaming.jpg), [추천](FGL-09-A/mobile-movies.jpg), [취소](FGL-09-A/mobile-cancel.jpg), [오류](FGL-09-A/mobile-error.jpg), [긴 문장](FGL-09-A/mobile-long-text.jpg).
- 실제 경로: [chat 미구현 오류](FGL-09-A/desktop-real-api-unavailable.jpg).

## 4. 검증용 응답과 실제 연동의 경계

### 4-1. 검증용 응답

`?kino_mock=1`을 명시하면 운영 빌드에서도 예시 스트림을 사용한다. `오류 테스트`가 포함된 질문은 중간 오류를 발생시키며 같은 질문의 재시도는 성공한다. 별도 전역 대화 저장소나 환경변수는 사용하지 않는다. 질문 원문은 모듈 전역에 보관하지 않는다.

switch가 없는 운영 빌드는 실제 API만 사용한다. 코드상 개발 모드에서만 404, 502, 503 또는 네트워크 실패 시 예시 스트림으로 전환한다. 개발 서버의 파일 감시 초기화가 실패해 이 자동 전환의 실행 검증은 완료하지 못했다. 운영 빌드의 명시적 switch와 자동 전환 차단은 실행해 확인했다.

### 4-2. 실제 API와 B 후속 작업

실행 시 AI 서비스 `/api/health/ready`는 200, `POST /api/ai/chat`은 404였다. 프론트의 동일 출처 `/api/ai/chat`도 404를 반환했다. `next.config.ts`의 `/api/ai/:path*` 연결은 이미 존재해 변경하지 않았다. 본문이 있는 실제 SSE를 받을 수 없어 rewrites를 통과한 청크 전달과 버퍼링 여부는 미검증이다.

B는 다음 항목을 완료한 뒤 같은 화면으로 다시 확인해야 한다.

1. 노션 03 8절의 POST와 다섯 이벤트, HTTP 오류 JSON, 세션 인증을 구현한다.
2. 실제 영화 ID와 국내 구독형 OTT 검증, 구독 추천 3개와 다른 OTT 2개, 일반 추천 5개 상한을 보장한다.
3. SSE Content-Type, no-store, heartbeat 15초, 전체 기한 90초를 적용하고 클라이언트 연결 중단을 생성 중지로 전달한다.
4. `kino_mock` 없이 첫 delta와 후속 delta가 나뉘어 도착하는지, 취소 후 서버 생성이 중지되는지 확인한다.
5. 로컬 rewrites와 실제 배포 프록시 각각에서 청크 버퍼링, 세션 만료, 429와 재시도, 장애 복구를 검증한다.

## 변경 기록

| 날짜 | 내용 |
| --- | --- |
| 2026-12-10 | FGL-09-A 구현, 운영 빌드와 두 해상도 화면 검증, Figma 대조와 실제 연동 경계 기록 |
