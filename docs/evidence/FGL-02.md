# FGL-02 공통 UI와 라우팅 1단계 증적

- 작업일: 2026-12-09
- 브랜치: `feat/FGL-02-tokens-layout` (기준: `origin/main` `1337bec`)
- 작업 환경: macOS, Apple 칩(`uname -m` = `arm64`), Docker 29.8.1, 로컬 Node v22.23.3. 팀 기준 Node 24에 맞추려고 frontend 검증은 `node:24-alpine` 컨테이너에서 실행했다.

## 1. FGL-01을 macOS에서 다시 실행한 결과

Windows에서 만든 FGL-01을 새로 clone해 코드를 바꾸지 않고 실행했다. 노션 09 11장의 "새 clone에서 두 번째 개발자 재현" 항목에 해당한다.

```bash
gh repo clone Foglio-Archive/foglio foglio
docker compose up --build -d
docker compose ps
```

| 확인 | 결과 |
|---|---|
| 빌드와 기동 | 37초, 컨테이너 4개 모두 `healthy` |
| live, ready 8개 | 모두 HTTP 200 (`:3000/health/*`, `:8000`, `:8001`, `:8002`의 `/api/health/*`) |
| 이미지 크기 (arm64) | frontend 289MB, web 322MB, ai 337MB, game 279MB |
| 실행 사용자 | frontend `node`, web, ai, game `app` |

Windows에서 잰 크기(293, 296, 311, 253MB)와 다른 것은 CPU 아키텍처 차이로 보인다. Mac은 arm64이고, Windows 쪽 아키텍처는 FGL-01 증적에 적혀 있지 않아 확인이 필요하다. 이미지 비교표는 팀 기준 `linux/amd64`로 다시 잰다.

## 2. 변경 내용

| 경로 | 내용 |
|---|---|
| `frontend/app/globals.css` | Figma 명세 2.1, 2.1.4의 색상 토큰과 글꼴 순서. 기본 템플릿의 다크 모드 제거 |
| `frontend/lib/design/genres.ts` | TMDB 장르 19개의 한글 이름, 도넛 색, 티켓 종이색. 대표 장르로 티켓 색을 고르는 함수 |
| `frontend/app/(auth)/` | 로그인, 회원가입, 초기 설정. 헤더와 KI 버튼 없음 |
| `frontend/app/(main)/` | 홈, 탐색, 상세, 퀴즈, 인물, 홈 더보기 7개, 마이페이지. 공통 헤더와 KI 버튼 |
| `frontend/app/(main)/mypage/` | 사이드바 레이아웃, `/mypage`는 `/mypage/archive`로 이동 |
| `frontend/components/layout/` | `Header`, `MypageSidebar`, `KiLauncher` |
| `frontend/components/ui/PagePlaceholder.tsx` | 화면 구현 전 임시 본문 |
| `frontend/app/page.tsx` | 삭제. `(main)/page.tsx`가 `/`를 맡는다 |
| `frontend/app/fonts/`, `frontend/app/fonts.ts` | Pretendard Variable 1.3.9(woff2), VT323 Regular(ttf)와 각 OFL 라이선스. `next/font/local`로 불러온다 |
| `frontend/public/brand/` | Figma에서 내보낸 공식 로고. 검정 1232x562(헤더용), 흰색 1190x543(로그인, 회원가입용), 투명 배경 PNG |

## 3. 실행한 검증

```bash
cd frontend
docker run --rm -v "$PWD":/app -w /app node:24-alpine sh -c "npm ci && npm run lint && npm run typecheck && npm run build"
cd ..
docker compose up --build -d frontend
```

| 검증 | 결과 |
|---|---|
| `npm run lint` | 통과 |
| `npm run typecheck` | 통과 |
| `npm run build` | 통과, 경로 29개 생성. 동적 경로 4개(`/movies/[id]`, `/people/[id]`, `/discover/genres/[genreId]`, `/discover/curation/[themeId]`)는 부분 사전 렌더링 |
| 화면 경로 12개 | 모두 HTTP 200 |
| `/mypage` | 307, `/mypage/archive`로 이동 |
| 백엔드 live, ready 6개 | 모두 HTTP 200 |
| 로고 이미지 최적화 | `/_next/image?url=/brand/foglio-logo.png&w=384` HTTP 200 (`image/png`), 컨테이너 안에서도 동작 |

1920x1080 화면 확인:

- `FGL-02/mypage-collection-1920.png`: 티켓 컬렉션에서 프로필 아이콘과 사이드바 "나의 아카이브"가 활성, 헤더에 공식 로고와 Pretendard 적용
- `FGL-02/movie-detail-1920.png`: 영화 상세에서 헤더 "탐색"이 활성
- `FGL-02/login-1920.png`: 로그인 화면에는 헤더와 KI 버튼이 없음

## 4. 글꼴과 로고 출처

| 파일 | 출처 | SHA-256 |
|---|---|---|
| `PretendardVariable.woff2` | `orioncactus/pretendard` 태그 `v1.3.9`의 `packages/pretendard/dist/web/variable/woff2/` | `9599f12f...d900b4` |
| `VT323-Regular.ttf` | `google/fonts`의 `ofl/vt323/` | `cf4de751...58594d` |
| `foglio-logo.png` | Figma `01 Components`의 `Foglio / supplied logo`(헤더)를 8배로 내보냄 | - |
| `foglio-logo-white.png` | Figma `02 Wireframes`의 WF-01 로고를 7배로 내보냄 | - |

`next/font/google` 대신 파일을 넣은 이유: `next/font/google`은 빌드할 때 글꼴을 외부에서 내려받으므로 Docker와 CI 빌드에 네트워크 연결이 필요해진다.

## 5. 남은 일

- 알림 드롭다운, 모달, 토스트, 버튼 변형, 키노 패널은 다음 PR(공통 UI)에서 만든다.
- 사이드바의 프로필과 닉네임은 `/api/me` 연동 때 실제 값으로 바꾼다.
- 헤더 높이와 여백은 Figma 측정값과 아직 맞춰 보지 않았다.

## 6. 2단계: 공통 UI (브랜치 `feat/FGL-02-common-ui`)

1단계 PR(#1) 리뷰를 기다리는 동안 그 브랜치 위에서 이어서 작업했다. #1이 먼저 병합되어야 한다.

### 6-1. 변경 내용

| 경로 | 내용 |
|---|---|
| `frontend/components/ui/Button.tsx` | 기본, 보조, 텍스트 버튼과 비활성 상태 |
| `frontend/components/ui/Modal.tsx` | 브라우저 기본 `<dialog>` 기반. 닫기 버튼, ESC, 배경 클릭으로 닫히고 닫힌 뒤 원래 위치로 포커스가 돌아간다 |
| `frontend/components/ui/Toast.tsx` | `ToastProvider`, `useToast`. 3초 뒤 사라지고 `aria-live` 영역에 표시 |
| `frontend/components/ui/States.tsx` | 로딩(`Skeleton`), 빈 상태, 오류 상태(다시 시도 버튼) |
| `frontend/components/notification/NotificationBell.tsx` | WF-16 헤더 알림 드롭다운. 읽지 않음 점, 모두 읽음, 항목을 누르면 읽음 처리 후 영화 상세로 이동 |
| `frontend/lib/types/notification.ts` | 노션 03 10장 알림 DTO |
| `frontend/lib/api/mock/notifications.ts` | 알림 API(FGL-11) 전까지 쓰는 mock 데이터 2건 |
| `frontend/app/(main)/ui-preview/` | 공통 UI를 눌러 보는 개발 전용 견본 화면 |
| `frontend/proxy.ts` | `APP_ENV`가 `development`가 아니면 `/ui-preview`를 404로 막음 |

### 6-2. 실행한 검증

| 검증 | 결과 |
|---|---|
| `npm run lint`, `npm run typecheck`, `npm run build` | 종료 코드 모두 0, 경로 30개 |
| 화면 경로, live, ready | `/`, `/mypage/archive`, `/health/ready` HTTP 200 |
| `/ui-preview` (`APP_ENV=development`) | HTTP 200 |
| `/ui-preview` (`APP_ENV=production`, 같은 이미지) | HTTP 404 |
| 알림 드롭다운 | 종 버튼으로 열림, 항목을 누르면 `/movies/157336`으로 이동하고 읽지 않음 점이 사라짐, 바깥을 누르면 닫힘 |
| 모달 | ESC로 닫힌 뒤 "모달 열기" 버튼으로 포커스 복귀. "해제"를 누르면 닫히고 토스트 표시 |
| 토스트 | 3초 뒤 사라짐 |

화면 캡처: `FGL-02/notifications-open-1920.png`, `FGL-02/ui-preview-modal-1920.png`

### 6-3. 작업 중 발견한 문제

처음에는 견본 화면을 페이지 안에서 `notFound()`로 숨겼는데, 운영 환경에서도 HTTP 200이 나왔다. 본문은 404 화면이었고 `noindex`도 붙어 있었다. Next.js 문서(`not-found.md`)에 따르면 `<Suspense>` 안에서 `notFound()`가 실행될 때는 응답이 이미 스트리밍을 시작한 뒤라 상태 코드가 200으로 남는다. 응답이 시작되기 전에 실행되는 `proxy.ts`에서 막도록 바꿨고, 운영에서 404를 확인했다.

### 6-4. 남은 일

- 알림은 mock 데이터다. FGL-11에서 `GET /api/me/notifications`, 읽음 처리 API와 연결한다.
- 알림 항목 썸네일은 자리만 있다. 포스터 연결은 API 연결 때 한다.
- 퀴즈 진행 중이거나 저장하지 않은 설정이 있을 때 알림을 눌러 이동하면 확인을 묻는 규칙(WF-16)은 해당 화면을 만들 때 넣는다.

## 7. 모바일 가로 넘침 수정 (브랜치 `fix/FGL-02-header-mobile`)

작업일은 2026-12-10이다. 390px 폭에서 `document.documentElement.scrollWidth`가 603px로 화면보다 넓었다. 원인은 두 가지였다.

- 공통 헤더(`Header.tsx`)가 데스크톱 고정 간격만 썼다. 좌우 여백 64px, 요소 사이 64px, 로고 154px 고정, 메뉴 간격 40px이라 합계가 화면 폭을 넘었다.
- 홈 섹션 제목 줄(`SectionShell.tsx`)이 줄바꿈 없이 오른쪽 필터 묶음을 고정 폭으로 두었다. 헤더를 고친 뒤에도 내 OTT 필터 버튼 때문에 홈이 515px로 남았다.

### 7-1. 변경 파일

| 경로 | 변경 내용 |
|---|---|
| `frontend/components/layout/Header.tsx` | `lg` 미만에서 로고 96~112px, 좌우 여백 16~32px, 메뉴 글자 16~18px, 아이콘 24px, 프로필 36px로 줄이고 구분선을 숨긴다. `lg`부터는 Figma 치수(`FGL-02-figma.md`) 그대로다 |
| `frontend/components/notification/NotificationBell.tsx` | 알림창 너비 400px에 화면 폭 상한(`100vw - 5rem`)을 더했다 |
| `frontend/app/(main)/layout.tsx` | 본문 좌우 여백을 16px, 32px(`sm`), 64px(`lg`)로 나눴다 |
| `frontend/app/(main)/mypage/layout.tsx`, `frontend/components/layout/MypageSidebar.tsx` | `lg` 미만에서는 사이드바를 위, 본문을 아래로 쌓는다 |
| `frontend/components/home/SectionShell.tsx` | 제목 줄과 필터 묶음이 좁은 화면에서 줄바꿈되게 했다 |

### 7-2. 실행한 검증

| 확인 | 결과 |
|---|---|
| `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build` (`node:24-alpine`) | 종료 코드 모두 0 |
| `docker compose up --build -d` | 종료 코드 0, `/` HTTP 200 |
| 390px `scrollWidth` | `/`, `/movies/157336`, `/mypage/archive`, `/login` 모두 390px |
| 1920px | `scrollWidth` 1920px, 헤더 높이 97px(테두리 1px 포함, 수정 전과 같음), 로고 너비 154px |
| 390px 알림창 | 화면 안에 들어오고, 열어도 페이지 폭이 바뀌지 않음 |

화면 캡처는 `docs/evidence/FGL-02/header-390.jpg`, `home-390.jpg`에 넣었다.

### 7-3. 남은 것

홈 인기 캐러셀은 좁은 화면에서 펼친 카드가 화면보다 넓다. 목록이 가로로 잘려 페이지 폭은 넘치지 않지만, 모바일 캐러셀 배치는 별도 작업에서 다듬는다.
