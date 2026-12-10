# FGL-08-A 취향 리포트와 좋아하는 아티스트 검증

## 1. 구현 범위

2026-12-10 기준, WF-13 `/mypage/report`, WF-14 `/mypage/artists`, 인물 상세의 역할과 즐겨찾기를 실제 Web API에 연결했다. WF-15 `/mypage/watchlist`는 Figma에 맞춰 본문 위치, 보기 전환, 구독 OTT 표시와 포스터 카드를 조정했다.

기록 변경 알림은 기존 `invalidateRecords`와 `useRecordsVersion`을 재사용한다. 즐겨찾기를 바꾼 뒤 인물 상세, 필모그래피, 아티스트 목록과 홈 섹션을 다시 조회한다. 관람이나 별점을 바꾼 뒤에도 같은 구독을 통해 리포트, 아티스트 목록과 필모그래피를 갱신한다.

### 1-1. 변경 파일

| 파일 | 변경 내용 |
| --- | --- |
| `frontend/app/(main)/mypage/{report,artists}/page.tsx` | 자리표시자를 실제 화면으로 교체 |
| `frontend/lib/types/taste.ts`, `frontend/lib/api/taste.ts` | 아티스트와 리포트 DTO, GET, PUT, DELETE, 오류 문구 |
| `frontend/lib/api/people.ts` | 역할, 관람 여부 필터와 요청 취소 연결 |
| `frontend/lib/design/report.ts` | 장르 발생 횟수 기반 정렬, 비율과 기타 집계 |
| `frontend/components/taste/{ReportView,ArtistsView,ArtistIdentity,TasteSelect}.tsx` | 리포트, 아티스트 카드, 이미지 대체, 역할 배지, 즐겨찾기, 선택 상자 |
| `frontend/components/taste/useTaste.ts`, `Taste.module.css` | 재조회와 요청 취소, Figma 크기와 반응형 배치 |
| `frontend/components/movie/PersonView.tsx` | 모든 역할 표시, 필모그래피 필터, 즐겨찾기, 소개 접기 |
| `frontend/components/archive/WatchlistView.tsx` | WF-15 배치, 공통 OTT 로고, 개봉 연도와 평점, 북마크 해제 |
| `frontend/components/archive/Archive.module.css`, `frontend/components/layout/MypageSidebar.tsx` | 활성 메뉴에 맞는 아이콘 색상 |
| `frontend/app/globals.css` | 리포트 장르 색상 토큰 |
| `frontend/tests/fgl08.e2e.mjs` | 실제 API 흐름과 오류 응답, 빈 값, 로딩, 모바일 검증 |
| `docs/evidence/FGL-08-A/` | 실제 화면 18장, Figma 원본 3장, 좌우 비교 7장 |

### 1-2. 구현 커밋

| 커밋 | 내용 |
| --- | --- |
| `0158dea` | `feat(frontend): FGL-08 취향 리포트와 좋아하는 아티스트를 실제 API에 연결` |
| `ecbd3ac` | `fix(frontend): FGL-08 보고 싶은 목록을 Figma에 맞추고 공통 표현을 정리` |

검증 코드와 이 문서는 별도 커밋으로 저장한다. 원격 push와 PR 생성은 이번 작업 범위에서 제외했다.

## 2. 실행 명령과 결과

### 2-1. Frontend

`frontend`에서 다음 명령을 실행했다.

```bash
npm ci --cache /private/tmp/foglio08-npm-cache
npm run lint
npm run typecheck
npm run build
```

| 명령 | 실제 결과 |
| --- | --- |
| `npm ci` | 종료 코드 0, `info ok` |
| `npm run lint` | `ESLint: No issues found`, 경고 0개 |
| `npm run typecheck` | `Types generated successfully`, 타입 오류 없음 |
| `npm run build` | Next.js 16.5.1, `Compiled successfully`, 정적 페이지 `52/52` 생성 |
| `git diff --check` | 종료 코드 0 |

Next.js에 포함된 Server/Client Components, Link, Image, 동적 경로 문서를 확인했다. Python 서비스 코드는 바꾸지 않아 Ruff와 pytest는 이번 작업에서 실행하지 않았다.

### 2-2. 전체 스택

`FOGLIO_ENV_FILE`은 기존 팀 환경 파일을 가리킨다. 환경 파일과 인증정보는 저장소에 넣지 않는다. 루트에서 다음 명령을 실행했다.

```bash
docker compose -p fogliorec down
BUILDX_CONFIG=/private/tmp/foglio08-buildx MAIL_PROVIDER=mock MOCK_MAIL_DIR=/tmp/foglio-mail docker compose --env-file "$FOGLIO_ENV_FILE" -p foglio08 up --build -d
docker compose -p foglio08 exec -T web python -m app.services.providers sync
docker compose -p foglio08 ps
```

빌드와 기동 명령은 종료 코드 0이었다. `frontend`, `web`, `ai`, `game` 모두 `healthy`였다. OTT 동기화 결과는 `updated: apple_tv, disney_plus, netflix, prime_video, tving, watcha, wavve`였다.

| 서비스 | live | ready |
| --- | --- | --- |
| Frontend `:3000/health` | 200 | 200 |
| Web `:8000/api/health` | 200 | 200 |
| AI `:8001/api/health` | 200 | 200 |
| Game `:8002/api/health` | 200 | 200 |

각 서비스의 `live`, `ready` 경로를 HTTP로 요청해 확인했다. 검증 화면은 `http://localhost:3000`에서 열었다.

### 2-3. 계정과 실제 데이터

모든 인증과 데이터 준비 요청은 `:3000`의 같은 출처 `/api/...`로 보냈다. 변경 요청에는 `Origin: http://localhost:3000`을 붙였다. OTP는 mock 메일에서 읽었으며 이메일, 코드, 비밀번호와 세션 값은 증적에 저장하지 않았다.

| 요청 | 결과 |
| --- | --- |
| `POST /api/auth/otp/send` | 200 |
| `POST /api/auth/otp/verify` | 200 |
| `POST /api/auth/register` | 201 |
| `POST /api/me/onboarding/complete` | 200, 구독 `netflix`, `disney_plus`, 장르 `878`, `18` |
| `PUT /api/me/watched/{id}`와 `/rating` | `496243`, `157336`, `27205` 모두 200, 별점 각각 4.5, 5.0, 4.0 |
| `PUT /api/me/artists/{id}` | `21684`, `525` 모두 200 |
| `PUT /api/me/watchlist/{id}` | `693134`, `906126`, `120467` 모두 200 |

리포트는 관람 3편, 알려진 러닝타임 448분, 장르 7개, 장르 발생 횟수 9회였다. 전체 기간의 월별 기록은 `2026-12` 한 항목에 3편, 2026년 보기는 12개월 중 나머지 11개월이 0편이었다.

아티스트 인원수는 전체 2명, 감독 2명, 배우 2명이었다. 두 인물 모두 실제 필모그래피에 감독과 배우 역할이 있어 두 역할 탭에 함께 포함된다. 개인 관람작 수는 크리스토퍼 놀란 2편, 봉준호 1편이었다.

## 3. Figma 비교

### 3-1. 기준과 캡처

파일 `aCdW6BTstsfCW85hW64BpY`의 WF-13 `5:1034`, WF-14 `5:1101`, WF-15 `5:1168`을 읽기 전용으로 확인했다. Figma 파일은 수정하지 않았다.

실제 화면은 Playwright로 1920x1080 CSS 픽셀, 배율 100%를 확인한 전용 프로세스에서 캡처했다. 아래 비교 이미지는 왼쪽 Figma, 오른쪽 구현 화면이며 각각의 원본 크기를 유지했다. 인물, 사진, 작품과 통계 수치는 실제 API 응답에 따라 Figma 예시와 달라진다.

| 화면 | Figma와 좌우 비교 | 실제 화면 |
| --- | --- | --- |
| 리포트 전체 기간 | [비교](FGL-08-A/compare-report-all.jpg) | [전체 기간](FGL-08-A/01-report-all.jpg) |
| 리포트 2026년 | [비교](FGL-08-A/compare-report-year.jpg) | [12개월](FGL-08-A/02-report-year.jpg) |
| 아티스트 전체 | [비교](FGL-08-A/compare-artists-all.jpg) | [전체](FGL-08-A/03-artists-all.jpg) |
| 아티스트 감독 | [비교](FGL-08-A/compare-artists-directors.jpg) | [감독](FGL-08-A/04-artists-directors.jpg) |
| 아티스트 배우 | [비교](FGL-08-A/compare-artists-actors.jpg) | [배우](FGL-08-A/05-artists-actors.jpg) |
| 보고 싶은 목록 전체 | [비교](FGL-08-A/compare-watchlist-all.jpg) | [전체](FGL-08-A/08-watchlist-all.jpg) |
| 보고 싶은 목록 내 OTT | [비교](FGL-08-A/compare-watchlist-my-ott.jpg) | [내 OTT](FGL-08-A/09-watchlist-my-ott.jpg) |

### 3-2. 주요 위치와 크기

Playwright로 `getBoundingClientRect()`를 측정했다. 아래 값은 CSS px이며 소수 둘째 자리로 반올림했다. 제목은 시작점, 카드는 시작점과 외곽 크기를 비교했다.

| 대상 | Figma x, y | 구현 x, y | Figma 너비 x 높이 | 구현 너비 x 높이 |
| --- | --- | --- | --- | --- |
| 리포트 제목 | 569.77, 152.93 | 569.75, 152.92 | 글자 크기 48.52, 줄 높이 58 | 글자 크기 48.52, 줄 높이 58 |
| 리포트 첫 통계 카드 | 569.77, 274.22 | 569.75, 274.20 | 326.95 x 122.34 | 326.94 x 122.34 |
| 장르 분포 패널 | 569.77, 431.37 | 569.75, 431.34 | 506.25 x 316.41 | 506.25 x 316.39 |
| 월별 관람 패널 | 1097.11, 431.37 | 1097.09, 431.34 | 537.89 x 316.41 | 537.88 x 316.39 |
| 첫 TOP3 카드 | 569.77, 809.00 | 569.75, 808.95 | 343.00 x 190.00 | 343.06 x 190.00 |
| 아티스트 제목 | 569.77, 152.93 | 569.75, 152.92 | 글자 크기 48.52, 줄 높이 58 | 글자 크기 48.52, 줄 높이 58 |
| 아티스트 첫 카드 | 569.77, 362.81 | 569.75, 362.80 | 244.69 x 432.42 | 244.69 x 432.42 |
| 아티스트 첫 사진 | 582.42, 375.47 | 582.41, 375.45 | 219.38 x 251.02 | 219.38 x 251.02 |
| 아티스트 이름 시작점 | 584.53, 648.63 | 584.52, 648.61 | 줄 높이 29 | 줄 높이 29 |
| 보고 싶은 목록 제목 | 569.77, 152.93 | 569.75, 152.92 | 글자 크기 48.52, 줄 높이 58 | 글자 크기 48.52, 줄 높이 58 |
| 보고 싶은 목록 세 번째 포스터 | 1103.44, 362.81 | 1103.41, 362.80 | 241.52 x 338.13 | 241.52 x 338.11 |

위 항목의 시작점 차이는 최대 0.05px, 외곽 크기 차이는 최대 0.06px였다. 배경 `#f7f1e8`, 카드 `#fffaf2`, 강조 `#801d38`은 기존 토큰을 재사용했다. 장르 색상 `#426d75`, `#b87d42`, `#817b8e`는 Figma 원본과 대조해 리포트 토큰에 넣었다.

## 4. UPD-007 A 체크리스트

| 번호 | 결과 | 구현과 검증 근거 |
| --- | --- | --- |
| 1 | 완료 | `PersonDetail.roles` 전부 배지로 표시. 실제 놀란의 감독, 배우를 모두 확인. 빈 역할은 참여 작품 없음, 빈 `available_roles`는 전체 선택지만 표시. [인물 상세](FGL-08-A/06-person-roles-favorite.jpg), [빈 역할](FGL-08-A/15-person-empty-roles.jpg) |
| 2 | 완료 | 탭 인원수는 `counts`, 카드 관람작 수는 `watched_count`. null 이름과 사진 대체 확인. PUT 200, DELETE 204와 빈 본문 확인. [카드](FGL-08-A/03-artists-all.jpg), [null 프로필](FGL-08-A/12-artists-null-profile.jpg) |
| 3 | 완료 | 즐겨찾기 변경 후 상세와 필모그래피 GET 발생, 목록 인원 2명에서 1명으로 변경, 홈에서 해당 인물 제외 확인. 관람 추가 후 리포트 4편, 놀란 관람작 3편과 필모그래피 반영, 해제 후 3편 복구. 별점 변경 후 리포트 revision 변경 확인. [필모그래피](FGL-08-A/07-person-watched-director.jpg) |
| 4 | 완료 | `available_years` 선택지 사용. 전체 실제 연월 수와 2026년 12개월 확인. [전체](FGL-08-A/01-report-all.jpg), [연도](FGL-08-A/02-report-year.jpg) |
| 5 | 완료 | `count`로 정렬과 비율 계산. 7개 장르는 상위3과 기타, 5개는 모두 표시. 러닝타임 누락은 `watched_count - runtime_known_count`. [누락 안내](FGL-08-A/14-report-runtime-revision.jpg) |
| 6 | 완료 | TOP3 사진과 응답의 인물 `id`로 `/people/{id}` 연결. 관람 0건에서 분석 버튼 비활성 확인. [0건 리포트](FGL-08-A/13-report-empty.jpg) |
| 7 | 완료 | 502와 503을 정상 빈 목록과 구분하고 재시도로 실제 API 복구. `revision`은 문자열 key로 동일 여부만 비교하고 변경 시 분석 안내 상태 초기화. 즐겨찾기 변경 실패 시 이전 상태 유지. [503](FGL-08-A/10-artists-503.jpg), [빈 목록](FGL-08-A/11-artists-empty.jpg) |
| 8 | 완료 | Playwright로 `verifyFgl08(page)` 실행, 55개 검증 통과. 390x844 모바일 4개 경로 가로 넘침 없음, 화면 자바스크립트 오류 0개, AI 분석 API 호출 0개 |

### 4-1. 실제 API와 응답 주입 구분

인증, 초기 설정, 관람, 별점, 즐겨찾기, 리포트, 필모그래피, 홈과 보고 싶은 목록은 실제 Web API로 검증했다. 별점 변경은 기생충의 4.5점을 3.5점으로 바꾸고 복구했다. 관람 변경은 다크 나이트 `155`를 추가하고 해제해 원래 3편으로 돌렸다.

외부 서비스 장애, 빈 목록, null 프로필, 작품 없는 인물, 러닝타임 누락과 임의 revision, 로딩 지연은 별도 응답 주입으로 확인했다. 이 결과를 실제 서버 데이터로 기록하지 않는다. 오류 주입을 해제한 뒤 같은 화면의 다시 시도 버튼으로 실제 API 복구도 확인했다.

E2E 모듈은 이미 로그인한 전용 계정의 Playwright `page`를 인자로 받는다. 인증 쿠키를 전용 프로세스에 전달하고 마지막에 프로세스를 닫는다. 테스트 계정은 2-3절의 데이터를 준비해야 하며 다른 사용자의 계정으로 실행하지 않는다.

## 5. UI 세부 보정

- 홈과 상세에서 쓰는 로컬 OTT 로고를 보고 싶은 목록의 구독 표시와 카드에서도 우선 사용했다. 원본이 없는 제공사만 서버 로고나 이름으로 표시한다.
- 선택 상자의 화살표를 문구 옆에 배치하고 기본 `select`의 키보드 조작을 유지했다. 탭, 하트, 링크와 선택 상자에 hover와 focus 표시를 넣었다.
- 아티스트 이름과 작품 제목이 길면 줄임표를 쓰고 전체 이름은 title로 남겼다. 사진이 없거나 로딩에 실패하면 인물 대체 이미지를 표시한다.
- 역할이 여러 개면 전부 표시한다. 선택한 역할만 직업으로 단정하지 않는다.
- 긴 인물 소개는 접어서 역할, 즐겨찾기와 작품 필터가 먼저 보이도록 했다.
- 사이드바는 활성 메뉴의 아이콘만 강조색으로 표시한다. 기존 아이콘 원본과 메뉴 순서는 유지했다.
- 러닝타임 누락 안내가 있어도 통계 카드 높이와 아래 차트 위치를 유지했다. 차트는 색 외에 장르명, 비율, 월과 관람작 수도 읽을 수 있게 했다.
- 즐겨찾기 저장 중 중복 입력을 막고 실패하면 기존 상태를 유지한다. 로딩, 정상 빈 데이터와 오류를 분리했다. [리포트 로딩](FGL-08-A/16-report-loading.jpg), [아티스트 로딩](FGL-08-A/17-artists-loading.jpg)

## 6. 남은 범위

AI 분석 호출은 FGL-10 범위다. 현재 버튼은 관람 0건일 때 비활성이고, 기록이 있으면 준비 중 안내만 표시한다. 알림 기능은 이번 작업에 포함하지 않았다.

보고 싶은 목록의 개별 OTT 표시는 구독 정보다. API 계약에 있는 필터는 전체와 내 OTT 두 범위이므로 개별 제공사 필터는 추가하지 않았다.

아티스트 목록의 메타데이터 일부가 실패하면 전체 오류로 응답하는 현재 Web API 정책을 따른다. 부분 목록 제공 여부는 백엔드 후속 검토 범위다. 이번 구현과 55개 검증에서 남은 화면 오류는 없었다.
