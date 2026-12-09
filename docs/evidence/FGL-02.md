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
