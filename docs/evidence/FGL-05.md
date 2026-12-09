# FGL-05 홈 화면 증적

- 작업일: 2026-12-10
- 브랜치: `feat/FGL-05-home` (기준: `feat/FGL-04-auth-ui`, PR #4 위에 쌓음)
- 작업 환경: macOS, Apple 칩(arm64), Docker 29.8.1. frontend 검증은 `node:24-alpine` 컨테이너에서 실행했다.
- 범위: WF-04 홈. 영화 상세와 예고편 모달은 다음 PR로 나눈다. Web 홈 API가 아직 없어 가짜 응답(mock)으로 확인했다.

## 1. 변경 내용

| 경로 | 내용 |
|---|---|
| `frontend/app/(main)/page.tsx` | 임시 본문을 홈 섹션 묶음으로 바꿨다 |
| `frontend/components/home/HomeSections.tsx` | 홈 섹션 10개와 푸터. 내 OTT 필터, TOP 10 오늘/이번 주 전환, 장르 19개 카드, 큐레이션 3개 테마 |
| `frontend/components/home/PopularCarousel.tsx` | 인기 캐러셀 A안. 한 작품만 펼치고, 화살표는 한 작품씩 옮기며 끝에서 비활성 |
| `frontend/components/home/SectionShell.tsx` | 섹션 공통 틀과 섹션별 로딩, 빈 상태, 오류 표시 |
| `frontend/components/home/PosterRow.tsx` | 포스터 카드 가로 목록 |
| `frontend/components/home/useHomeSection.ts` | 섹션을 따로 불러오고, 조건이 바뀐 뒤 늦게 온 이전 응답은 버린다 |
| `frontend/components/movie/Poster.tsx` | 포스터가 없을 때 대표 장르 색으로 대체 표지를 그린다 |
| `frontend/lib/types/movie.ts` | 노션 03 API 설계 3장, 4장의 `MovieSummary`, `SectionPage` |
| `frontend/lib/api/mock/home.ts` | 홈 섹션과 캐러셀 상세의 가짜 응답. 실제 API가 붙으면 지운다 |

mock의 영화 ID, 제목, 개봉 연도, 장르, 러닝타임은 실제 값이다. 평점, 평가 수, 줄거리, OTT, 순위, 개봉 예정일은 화면 확인용 예시 값이다. 포스터는 API가 TMDB 이미지 주소를 줄 때 붙이므로 지금은 모두 대체 표지로 보인다.

주소 끝에 `?mock_state=loading`, `empty`, `error`를 붙이면 모든 섹션의 상태 화면을 볼 수 있다. mock 전용이고 실제 API를 붙일 때 함께 지운다.

## 2. 실행한 검증

```bash
cd frontend
docker run --rm -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine \
  sh -c 'npm ci && npm run lint && npm run typecheck && npm run build'
cd ..
docker compose up --build -d
```

| 확인 | 결과 |
|---|---|
| `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build` | 종료 코드 모두 0. `/`는 정적(○) |
| `docker compose up --build -d` | 종료 코드 0. `/`, `/?mock_state=error`, `/health/ready` 모두 HTTP 200 |

브라우저(1920x1080)에서 확인한 동작:

| 섹션 | 확인한 동작 | 결과 |
|---|---|---|
| 인기 캐러셀 | 처음 상태 | 첫 작품(인터스텔라)이 펼쳐지고 이전 화살표 비활성 |
| 인기 캐러셀 | 다음 화살표 | 한 작품씩 이동(인터스텔라, 패스트 라이브즈, 듄: 파트 2 순). 이전 화살표로 한 칸 되돌아감 |
| 인기 캐러셀 | 마지막 카드(마션) 클릭 | 마션이 펼쳐지고 다음 화살표 비활성 |
| 내 OTT | Apple TV 필터 | "선택한 OTT에서 볼 수 있는 영화가 없어요." |
| 내 OTT | 디즈니+ 필터 | 패스트 라이브즈, 그랜드 부다페스트 호텔, 마션 |
| TOP 10 | 이번 주 전환 | 목록이 바뀌고 설명이 "이번 주의 영화"로 바뀜 |
| 개봉 예정 | 날짜 표시 | `2026.12.12 · D-3`처럼 KST 날짜와 D-DAY |
| 상태 화면 | `?mock_state=error`, `loading`, `empty` | API를 부르는 섹션 7개가 각각 오류와 다시 시도 버튼, 회색 자리, 빈 상태 문구를 보여 줌 |

첫 측정에서 다음 화살표를 한 번 눌렀는데 두 칸(듄: 파트 2) 이동한 결과가 한 번 나왔다. 같은 순서로 새로 열어 다섯 번 다시 확인했을 때는 모두 한 칸씩 이동했다. 두 칸 이동이 다시 나오지 않아 원인은 찾지 못했다. 리뷰 중에 다시 나오면 이 항목부터 본다.

화면 캡처는 `docs/evidence/FGL-05/`에 넣었다.

## 3. 아직 하지 않은 것

| 항목 | 이유 |
|---|---|
| 좋아하는 아티스트 섹션 | 인물 데이터(`/api/me/artists`)가 필요해 아티스트 작업 때 붙인다 |
| 내 OTT 구독 관리 팝업(+) | 저장 API(`PUT /api/me/settings/providers`)와 함께 다음 작업에서 붙인다 |
| TOP 10의 1~5위, 6~10위 이동 화살표 | 지금은 가로 스크롤로 대신한다. mock 영화가 8편이라 8위까지만 나온다 |
| 캐러셀 OTT 로고 | 로고 이미지는 API의 `logo_url`로 받으므로 지금은 이름으로 보여 준다 |
| 로그인, 구독, 선호 장르에 따른 상태(`no_subscriptions`, `no_preferences`) | 실제 사용자 설정과 API가 붙은 뒤 확인한다 |
| 영화 상세와 예고편 모달 | 다음 PR(FGL-05 2단계) |
