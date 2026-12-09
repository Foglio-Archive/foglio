# FGL-07 관람 기록, 별점 모달, 티켓 컬렉션 증적

- 작업일: 2026-12-10
- 브랜치: `feat/FGL-07-archive-ticket` (기준: `fix/FGL-02-header-mobile` 위에 쌓음)
- 범위: WF-06 내 기록(봤어요, 나의 별점), WF-12 나의 아카이브, WF-17 티켓 컬렉션(티켓형, 포스터형, 도장 별점). Web API 5장이 아직 없어 브라우저 저장소 기반 가짜 응답(mock)으로 구현했다.
- 끝 기준: 상세, 아카이브, 컬렉션 두 보기의 별점이 같다.

## 1. 변경 내용

| 경로 | 내용 |
| --- | --- |
| `frontend/lib/types/archive.ts` | API 명세 5장의 `MovieRecord`, `WatchedItem`, `Page<T>`, `WatchedPage`, 정렬 값 |
| `frontend/lib/api/mock/archive.ts` | 관람, 관심, 별점의 단일 mock 저장소. `localStorage`에 저장하고 변경 시 구독 화면에 알린다. 정렬 규칙, 409 응답, 0.5 단위 검증 포함 |
| `frontend/lib/api/mock/movie.ts` | 아카이브가 같은 감독 표와 영화 조회를 쓰도록 `DIRECTORS`, `findMovie`를 내보냈다 |
| `frontend/components/movie/MovieDetailView.tsx` | 내 기록 영역: 봤어요 등록과 해제 확인, 나의 별점 버튼(미관람 시 비활성과 안내), 북마크를 저장소와 연결하고 관람작은 비활성 |
| `frontend/app/(main)/movies/[id]/page.tsx` | `?mock_rating=error` 전달 |
| `frontend/components/rating/Stars.tsx` | 반 별까지 그리는 별 모양과 별 5개 표시 |
| `frontend/components/rating/RatingStamp.tsx` | 이중 원형 잉크 도장(CINEMA RATING, VT323 숫자, 별 5개, 10도 기울임, 78% 불투명도) |
| `frontend/components/rating/StarRatingModal.tsx` | 상세와 포스터형이 함께 쓰는 별 선택 모달. 반 별 클릭, 방향키 0.5점 이동, 별점 지우기, 저장과 취소 |
| `frontend/components/rating/StampRatingModal.tsx` | 티켓형 숫자 입력 모달. 범위와 단위 검증, 도장 미리보기, 별점 지우기 |
| `frontend/components/rating/useRatingDraft.ts` | 두 모달의 저장 흐름. 저장 중 중복 제출과 닫기를 막고 실패 시 팝업과 임시 값을 유지 |
| `frontend/components/archive/Ticket.tsx` | WF-12 티켓(장르 8색 종이, 번호, 제목과 원제, DATE, RUNTIME, GENRE, DIRECTOR, 절취선, 장식 바코드, 도장). 컬렉션은 축소판을 쓴다 |
| `frontend/components/archive/useWatched.ts` | 저장소 버전 구독과 `GET /api/me/watched` 조회. 재조회 중에는 직전 목록을 유지 |
| `frontend/components/archive/ArchiveView.tsx`, `app/(main)/mypage/archive/page.tsx` | WF-12 최근순 티켓 한 장과 겹친 배경 티켓, 이전과 다음, TICKET COLLECTION 버튼, 빈 상태, 로딩, 오류 |
| `frontend/components/archive/CollectionView.tsx`, `app/(main)/mypage/archive/collection/page.tsx` | WF-17 보기 전환, 정렬 4종, 우측 도장 도구(집기, 커서 추적, ESC 취소, 호버 강조), 포스터형 별점 버튼, 빈 상태, 보기별 스켈레톤, 오류 |
| `frontend/components/ui/Modal.tsx` | 저장 중 닫기 막기(`busy`)와 버건디 1.5px 테두리(`framed`) 옵션 |
| `frontend/app/globals.css` | 도장 압착 애니메이션. 모션 감소 설정에서는 표시하지 않는다 |

mock 데이터 기준:

- 처음 방문하면 예시 관람 기록 4편(인터스텔라 4.5점, 패스트 라이브즈 미평가, 듄: 파트 2 4.0점, 컨택트 미평가)이 들어 있다. 저장소 키는 `foglio.mock.archive.v1`이고, 지우면 예시 상태로 돌아간다.
- `?mock_state=loading|error|empty`로 아카이브와 컬렉션의 로딩, 오류, 빈 상태를 볼 수 있다. `?mock_rating=error`는 별점 저장 실패를 흉내 낸다(상세, 컬렉션).
- 감독 이름은 영문만 있어 포스터형 하단에도 영문 이름이 나온다.

## 2. 명세 해석 (모호한 부분은 가장 단순한 쪽을 택했다)

| 항목 | 택한 해석 |
| --- | --- |
| 숫자 입력 팝업의 별점 지우기 | 입력을 비우는 동작이다. 기존 별점이 있을 때 빈 칸으로 저장하면 DELETE를 부르고, 미평가에서 빈 칸이면 저장 비활성 |
| 도장 들기 종료 시점 | 도장 찍기 저장에 성공하면 들기 모드를 끝낸다. 취소하면 들기 모드를 유지한다 |
| 티켓 목록 독립 스크롤 | 페이지 스크롤을 쓰고 도장 도구를 `sticky`로 고정했다 |
| 아카이브 티켓의 도장 | 같은 티켓 컴포넌트를 쓰므로 평가된 티켓은 아카이브에서도 도장이 보인다 |
| 버건디, 차콜 종이의 도장 | 버건디 잉크 대비가 낮아 두 종이에서는 밝은 잉크를 쓴다 |
| 보기와 정렬 복원 | 주소의 `view`, `sort`에 남겨 상세에서 뒤로 오면 같은 상태가 된다. 스크롤 위치는 브라우저 기본 동작에 맡겼다 |
| 커서 추적 도장 | 도장 들기 중 포인터를 따라가는 작은 도장을 띄운다. 팝업이 열리면 숨긴다 |

## 3. 실행한 검증

2026-12-10에 최종 수정 코드를 `node:24-alpine` 컨테이너에서 검증했다. 헤더와 마이페이지 사이드바의 모바일 수정은 `fix/FGL-02-header-mobile`(`cdf2341`)에 들어 있어서 이 브랜치를 그 위에 올려 놓고 검증했다. 설치, lint, 타입 검사, 빌드의 종료 코드는 모두 0이다. lint, 타입 검사, 빌드에는 경고가 없지만 `npm ci`에서 peer 의존성 충돌 경고 3건이 발생해 전체 경고 0건 조건은 미충족이다.

### 3-1. 수정한 결함

| 파일 | 재현한 문제와 수정 |
| --- | --- |
| `frontend/components/rating/StarRatingModal.tsx` | 사용하지 않는 `VALUES`를 제거해 lint 경고를 없앴다. |
| `frontend/components/archive/CollectionView.tsx` | 티켓과 197px 도구를 가로로 배치해 390px 화면에서 문서 폭이 949px까지 늘어났다. 작은 화면에서는 도구와 티켓을 세로로 배치했다. |
| `frontend/components/archive/ArchiveView.tsx` | 배경 티켓의 회전 때문에 모바일 문서 폭이 404px로 늘어났다. 작은 화면에서 장식의 가로 넘침을 잘라 문서 폭 390px를 유지했다. |
| `frontend/components/archive/CollectionView.tsx` | 정렬 선택 상자의 브라우저 기본 화살표가 오른쪽 테두리에 붙어 보였다. 기본 화살표를 숨기고 안쪽 12px 위치에 화살표를 직접 그렸다. |

### 3-2. 컨테이너 명령과 종료 코드

`frontend/`에서 아래 명령을 실행했다. 로그는 [build.log](FGL-07/build.log)에 저장했다.

```bash
docker run --rm -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine sh -c "npm ci && npm run lint && npm run typecheck && npm run build" > ../docs/evidence/FGL-07/build.log 2>&1
```

| 확인 | 종료 코드 | 결과 |
| --- | --- | --- |
| 위 `docker run` 전체 | 0 | 아래 네 단계 완료 |
| `npm ci` | 0 | 취약점 0건, peer 충돌 경고 3건 |
| `npm run lint` | 0 | 오류 0건, 경고 0건 |
| `npm run typecheck` | 0 | 경로 타입 생성과 TypeScript 검사 통과, 경고 0건 |
| `npm run build` | 0 | 빌드와 정적 페이지 생성 완료, 경고 0건 |
| `git diff --check` | 0 | 공백 오류 없음 |

설치 경고의 원인은 ESLint `10.16.0`과 `eslint-plugin-import@2.32.0`, `eslint-plugin-jsx-a11y@6.10.2`, `eslint-plugin-react@7.37.5`의 peer 범위 불일치다. ESLint를 `^9.39.5`로 낮추는 방법도 있지만 팀 공용 의존성이라 이 PR에서는 바꾸지 않고 별도 작업으로 남긴다.

개발 서버도 `frontend/`에서 다음 명령으로 실행했다. 설치 단계 완료 후 포트 3017의 Ready를 확인했으며 서버는 실행 중이다.

```bash
docker run --rm -p 127.0.0.1:3017:3017 -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine sh -c "npm ci && npx next dev --port 3017 --hostname 0.0.0.0"
```

검증 연결에서 `http://127.0.0.1:3017`의 HMR WebSocket 연결 실패와 로딩 지속을 확인했다. `http://localhost:3017`로 접속하자 정상 동작해 이 주소로 화면 검증을 완료했다. 브랜치를 `cdf2341` 위로 옮긴 뒤에는 재시작만으로 새 CSS 클래스가 반영되지 않았다. 1920px에서 헤더 메뉴 간격이 40px가 아니라 8px로 계산된 것을 보고 컨테이너의 `.next` 캐시를 비운 뒤 재시작했고, 간격 40px와 헤더 여백 64px를 확인한 다음 아래 검증과 캡처를 다시 실행했다. 다른 컨테이너와 `docker compose`는 사용하지 않았다.

### 3-3. Playwright 화면 검증

[브라우저 검증 스크립트](FGL-07/browser-check.js)를 저장소 루트에서 Playwright로 실행했다. 반환 결과는 `assertions: 60`이며 전부 통과했다. 각 해상도에서 관람 등록 전용 초기 상태부터 같은 흐름을 실행했다. 테스트용 브라우저의 저장소만 초기화했다.

| 검증 | 1920x1080 | 390x844 |
| --- | --- | --- |
| 상세 `/movies/157336`에서 관람 등록, 관심 자동 제거, KST 날짜, 미평가 초깃값 | 통과 | 통과 |
| 상세 별점 3.5 저장 후 아카이브, 컬렉션 티켓형, 포스터형 동일 값 | 통과 | 통과 |
| 포스터형 별점 2.5 수정 후 상세 반영 | 통과 | 통과 |
| 티켓형 도장 모달의 기존 값, 0/3.7/5.5 거절, 4.5 저장 후 상세 반영 | 통과 | 통과 |
| 두 모달 저장 실패 시 이전 4.5와 입력 초안 5.0 유지 | 통과 | 통과 |
| 별점 지우기 후 미평가, 관람 해제 후 기록과 별점 삭제 | 통과 | 통과 |
| 재등록 시 새 티켓 ID와 번호, 미평가 | 통과 | 통과 |
| 1편일 때 이전과 다음 비활성, 아카이브와 티켓형 가로 넘침 없음 | 통과 | 통과 |
| 아카이브, 티켓형, 포스터형의 empty/loading/error와 오류 재시도 | 통과 | 통과 |

`mock_state=error`의 재시도도 같은 오류를 반환하도록 설정돼 있어 오류 안내 재표시까지 확인했다. 최종 정상 포스터형 화면의 브라우저 콘솔은 오류 0건, 경고 0건이었다.

[캡처 폴더](FGL-07/)에 두 해상도의 화면을 저장했다. `desktop-*`, `mobile-*`는 해당 뷰포트 캡처이며 모두 위 재검증 때 다시 찍었다.

| 화면 | 데스크톱 | 모바일 |
| --- | --- | --- |
| 상세 별점 3.5 | [상세](FGL-07/desktop-detail-3.5.png) | [상세](FGL-07/mobile-detail-3.5.png) |
| 아카이브 3.5 | [전체 화면](FGL-07/desktop-archive-full.png) | [전체 화면](FGL-07/mobile-archive-full.png) |
| 티켓형 3.5 | [전체 화면](FGL-07/desktop-ticket-full.png) | [전체 화면](FGL-07/mobile-ticket-full.png) |
| 포스터형 3.5 | [전체 화면](FGL-07/desktop-poster-full.png) | [전체 화면](FGL-07/mobile-poster-full.png) |
| 숫자 도장 모달 | [모달](FGL-07/desktop-stamp-modal.png) | [모달](FGL-07/mobile-stamp-modal.png) |
| 도장 수정 후 상세 4.5 | [상세](FGL-07/desktop-detail-4.5.png) | [상세](FGL-07/mobile-detail-4.5.png) |
| 저장 실패와 초안 유지 | [별 모달](FGL-07/desktop-star-save-error.png), [도장 모달](FGL-07/desktop-stamp-save-error.png) | [별 모달](FGL-07/mobile-star-save-error.png), [도장 모달](FGL-07/mobile-stamp-save-error.png) |
| 상태 화면 | `desktop-{archive,ticket,poster}-{empty,loading,error}.png` | `mobile-{archive,ticket,poster}-{empty,loading,error}.png` |


## 4. 아직 하지 않은 것

| 항목 | 이유 |
| --- | --- |
| 설치 경고 0건 | 기존 ESLint와 플러그인 peer 범위 충돌 경고 3건이 남았다. 호환 버전 조정 승인 대기 중이다 |
| 연도 필터, 컬렉션 검색 | WF-17 P1 |
| 보고 싶은 목록 화면(WF-15) | 범위 밖. 봤어요 시 관심 자동 제거와 관람작 북마크 비활성만 저장소에 반영했다 |
| 실제 API 연결 | 5장 API 구현 후 mock 저장소를 교체한다 |
