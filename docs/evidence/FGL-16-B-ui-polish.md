# FGL-16-B 화면 개선 묶음 (프론트엔드)

브랜치 `fix/FGL-16-ui-polish-b` (기준 `origin/main` a22dbbf). 백엔드 짝 브랜치: `fix/FGL-16-kino-person-b`.

## 변경

| # | 화면 | 내용 |
|---|---|---|
| 1 | 온보딩 | 완료·이미 완료 시 `window.location.replace("/")` 전체 이동. 클라이언트 이동은 캐시된 `/ → /onboarding` 리다이렉트를 재사용해 화면이 넘어가지 않았다 |
| 2 | 로그인·회원가입·온보딩 | 로고 홈 링크 제거(이미지만). 헤더 로고 링크는 유지 |
| 3 | 영화 상세 | 등급 ALL/12/15/18·19 → 전체 관람가/12세 관람가/15세 관람가/청소년 관람불가 |
| 4 | 영화 상세 | 비슷한 영화 이전 버튼 추가, 양 끝에서 해당 버튼 비활성(순환 없음) |
| 5 | 영화 상세 | 구독 OTT 칩 강조 배경·테두리, "(내 구독)"은 화면 읽기용으로 유지 |
| 6 | 개인 설정 | OTT·장르를 같은 7열 유동 격자로(OTT는 1~4열), 입력칸 유동 폭, 긴 장르명 잘림 해소 |
| 7 | 탐색·더보기 | 전체 페이지 수를 모를 때도 번호 페이지네이션, 더보기 스타일을 검색과 통일 |
| 8 | 탐색 필터 | 장르·OTT·정렬 선택지를 3열 칸으로, 체크박스·라디오는 숨김(접근성 유지), 선택 시 칸 채움, 모바일에서 화면 안 |
| 9 | 탐색 필터 | "전체" 범위에서 OTT 버튼 활성(필터 가능한 7개), "내 OTT"는 구독 OTT만, 범위 전환 시 무효 선택 정리 |
| 10 | 탐색 | 목록 제목: 검색어 있으면 "검색 결과", 없으면 정렬별 인기 영화/평점 높은 영화/최신 영화/오래된 영화, 강조 제목 + 편수 |
| 11 | 퀴즈 결과 | 문제별 카드, 보기 4개 전체 표시, 정답/내 선택 태그, 오답 보기 표시, 해설 상자 |
| 13 | 아티스트 필모그래피 | 뒤로가기를 브라우저 기록 기준으로(기록 없으면 홈) |
| 14 | OTT 로고 | 7종 교체, 경로를 `/ott/v2/`로 옮기고 `ottLogoSrc()`로 통일(최적화 이미지 4시간 브라우저 캐시 때문) |
| 15 | 보고 싶은 목록 | 데스크톱 3열, `★ 3.7` 평점, "내 OTT" 탭 대신 구독 OTT 아이콘 버튼으로 필터(`scope=my_ott&provider_codes=`) |
| 16 | 마이페이지 정렬 | 정렬 버튼을 툴바 같은 줄에 맞춤, 기본 select 대신 사이트 스타일 드롭다운(보고 싶은 목록·좋아하는 아티스트·취향 리포트 공통), 고르면 닫힘 |

### OTT 로고 출처

| 파일 | 출처 |
|---|---|
| netflix.png | Wikimedia Commons `Netflix_2016_N_logo.svg` (Public domain) → 투명 PNG |
| disney_plus.png | Wikimedia Commons `Disney+_logo.svg` (Public domain) → 투명 PNG |
| tving.png, watcha.png, wavve.png | 팀 제공 앱 아이콘 이미지(240×240) |
| coupang_play.png | 팀 제공 아이콘에서 흰 배경 제거 |
| prime_video.png | 기존 파일의 흰 배경만 투명화 |
| apple_tv.png | 기존 파일 유지 |

## 검증

```text
frontend$ npm ci                → added 351 packages
frontend$ npm run lint          → 경고·오류 없음
frontend$ npm run typecheck     → Types generated successfully, tsc 통과
frontend$ npm run build         → Compiled successfully
```

로컬 통합(백엔드 브랜치와 합친 임시 작업트리, push 안 함):

```text
docker compose -p foglio --env-file ../foglio/.env up --build -d
frontend /api/health/live, /ready → 200; web/ai/game /api/health/live, /ready → 200
```

브라우저 확인(1440×900, 모바일 375×812):

| 항목 | 결과 |
|---|---|
| 상세(인터스텔라) | "12세 관람가", 비슷한 영화 처음엔 이전 비활성 → 다음 후 둘 다 활성, Netflix 칩 강조, 광고형 없음 |
| 탐색 | "평점 높은 영화" 강조 제목, 전체 범위 OTT 드롭다운 7개, 넷플릭스 선택 → `provider_codes=netflix` 결과·번호 페이지(‹ 1 2 ›) |
| 탐색 모바일 | 장르·OTT·정렬 패널 모두 화면 안(16~359px), 잘린 칸 0, 가로 스크롤 없음 |
| 개인 설정 | OTT 1~4열과 장르 1~4열 경계 일치(375/520/665/810), 이메일 칸 오른쪽 1377(섹션 끝과 일치, 이전 1419), 가로 넘침 없음 |
| 보고 싶은 목록 | 3열, `★ 3.7`, 디즈니+ 버튼 → 1편만, 정렬 드롭다운 사이트 스타일. 모바일 OTT 버튼 한 줄·정렬 아래 줄 |
| 퀴즈 결과(`?quiz_mock=1`) | 정답/오답 배지, 보기 4개와 정답·내 선택 태그, 해설 상자 |
| 필모그래피 | 좋아하는 아티스트 → 인물 → 뒤로가기 → `/mypage/artists` |
| OTT 로고 | 보고 싶은 목록 카드가 `/ott/v2/` 새 로고로 표시(이전 경로는 브라우저 캐시로 옛 로고가 남았음) |

확인하지 못한 것: 온보딩 완료 이동(1)은 새 계정이 필요해 브라우저로 다시 해 보지 않았다. 원인(캐시된 리다이렉트)과 수정(전체 이동)만 코드로 확인했다.

## 배포 순서

탐색 "전체" OTT 필터(9)는 Web `scope=all` 허용(백엔드 PR)이 먼저 배포돼야 한다. 프론트엔드만 먼저 나가면 그 조합에서 400이 난다. EKS 반영은 Frontend/Web/AI 새 이미지 빌드·ECR push, digest PR, Argo CD 수동 Sync가 필요하다(별도 승인).

---

# 17~27번 추가 개선 (B)

브랜치 `fix/FGL-16-ui-polish-b`. 백엔드 짝은 `fix/FGL-16-kino-person-b`(`docs/evidence/FGL-16-B-kino-person.md`).

## 변경

| 번호 | 내용 | 파일 |
|---|---|---|
| 17 | 탐색 결과가 3편 이하(첫 페이지)일 때만 `POST /api/ai/search/suggest` 호출. "혹시 **인터스텔라**를 찾으셨나요?"를 누르면 그 검색어로 다시 검색. 실패나 null이면 숨김. 받침에 따라 을/를 | `components/search/SearchView.tsx`, `lib/api/movies.ts`, `Search.module.css` |
| 18 | 응답의 `matched_person`이 있으면 목록 제목을 "톰 크루즈 출연·연출 영화"로 바꾸고 이름은 `/people/{id}` 링크. 검색칸 안내 문구는 "영화 제목이나 배우·감독 이름으로 검색" | 같은 파일 |
| 19 | 티켓 제목·원제·DATE/RUNTIME/GENRE/DIRECTOR 값이 칸을 넘으면 넘친 비율만큼 `--fit` 값을 줄임(최소 0.6, 그래도 넘치면 말줄임). 공통 훅 `useFitText`가 ResizeObserver와 `document.fonts.ready`에 반응. DIRECTOR와 컬렉션 포스터형 "연도, 감독" 줄은 대표 감독 한 명만 보여 주고, `title`에는 전체 목록 | `components/archive/useFitText.ts`, `Ticket.tsx`, `CollectionView.tsx`, `Archive.module.css` |
| 20 | 아카이브 제목·소제목을 1024px 이상에서 48.515625px/58px, 22.1484375px, 위 간격 7.390625px로 맞춤. 1024~1599px에서 36px/18px로 줄이던 규칙 제거. 모바일 소제목 16px/26px, 위 간격 8px | `Archive.module.css` |
| 21 | 개인 설정 1024px 이상 `.ottGrid` margin-top 1.12px → 14.06px | `Settings.module.css` |
| 22 | 아티스트 카드의 하트를 "내가 본 작품" 줄 오른쪽 끝에 맞춤. 36px 테두리·둥근 모서리·크림 배경 박스로 감쌈. 접근성 이름 유지 | `Taste.module.css` |
| 23 | 필모그래피를 시안대로 개편. 머리: 사진 / 이름·원어명·역할·출생·소개 첫 문장 / "좋아하는 아티스트" 테두리 버튼(기존 FavoriteArtistButton의 `labeled` 변형). 이어서 "아티스트 소개 더 보기", 구분선, "필모그래피" 제목. 필터: 역할 탭(있는 역할만), 본 영화·정렬은 공통 Dropdown(`closeOnSelect`). 정렬은 기존 API의 `sort` 사용(최신·오래된·인기·평점순). 카드: "2014 · ★ 4.7" 아래 강조색 "감독 · 봤어요". 모바일: 세로 배치, 버튼 전체 폭 | `components/movie/PersonView.tsx`, `ArtistIdentity.tsx`, `MovieCard.tsx`(`note`), `lib/api/people.ts`, `Taste.module.css` |
| 24 | 파비콘 `app/favicon.ico`(16·32·48 PNG 엔트리), `app/icon.png`(512, 투명), `app/apple-icon.png`(180, #F5F0E8) | 팀 제공 이미지 |
| 25 | 키노 버튼과 패널 머리·답변 옆 아바타를 `public/kino/kino-avatar.png`(256, 원 바깥 투명)로 바꿈. 버튼 크기·위치·퀴즈 규칙과 "키노 AI 열기" 유지, alt="" | `KiLauncher.tsx`, `KinoPanel.tsx/.module.css` |
| 26 | 첫 화면을 `kino-wave.webp`(320×320, 30프레임, 100ms, loop 0)로 바꿈. `<picture>` + `prefers-reduced-motion: reduce`이면 `kino-wave-still.png` | `KinoPanel.tsx` |
| 27 | "응답 생성 중..." 자리를 `kino-think.webp`(320×302, 원과 말풍선 유지, 반짝이 제거)로 바꿈. 장식 이미지, sr-only "응답 생성 중" 유지. 답변 글자가 나오면 120px → 56px. reduced-motion이면 정지 PNG | `KinoPanel.tsx/.module.css` |

이미지 출처: 팀 제공 이미지. 변환은 저장소 밖 임시 venv의 Pillow·numpy·scipy로 했다. 저장소 의존성은 추가하지 않았다.

- 파비콘: 테두리에서 flood-fill로 크림 배경을 지우고, 가장 큰 덩어리(티켓)만 남겨 반짝이를 제거
- 아바타: 알파 경계에 원을 맞추고, 원을 3px 안쪽으로 줄인 1px 그라데이션 마스크 적용
- wave: 원 중심 (320,180), 반지름 180, 출력 마스크 반지름 159.5px
- think: 원은 프레임별로 맞춘 값의 중앙값(차이 0.12px 이하). 말풍선은 모든 프레임 합집합 영역 (387,31)–(486,119)에서 밝은 픽셀과 외곽선을 남김
- 모든 WebP: quality 80, 1MB 이하

## 검증

```text
frontend$ npx tsc --noEmit -p .   → 오류 없음
frontend$ npm run lint            → 경고·오류 없음
frontend$ npm run build           → 성공. 라우트 목록에 /icon.png, /apple-icon.png, /favicon.ico (.next/server/app에 생성 확인)
```

통합(`C:\dev\foglio\foglio-verify`, 두 브랜치 merge, push 안 함):

```text
git -c user.name=sangjun merge --no-edit fix/FGL-16-ui-polish-b fix/FGL-16-kino-person-b
MSYS_NO_PATHCONV=1 MOCK_MAIL_DIR=/data/mock-mail docker compose -p foglio --env-file ../foglio/.env up --build -d
3000/8000/8001/8002 /api/health/live, /api/health/ready → 모두 200
GET /favicon.ico → 200 image/x-icon; /icon.png, /apple-icon.png, /kino/kino-avatar.png → 200 image/png
GET /kino/kino-wave.webp, /kino/kino-think.webp → 200 image/webp
GET /api/movies?q=톰크루즈 (쿠키 없음) → 401 AUTH_REQUIRED
POST /api/ai/search/suggest {"q":"interstelar"} (쿠키 없음, 같은 출처) → 401 AUTH_REQUIRED
```

확인하지 못한 것:

- 로그인 쿠키가 필요해서 실제 검색 결과(`matched_person`, 추천어)를 확인하지 못했다. 비밀번호는 입력하지 않았다.
- 브라우저 확장이 연결되지 않아 화면 확인(티켓 글자 맞춤, 필모그래피 배치, 움직이는 이미지)을 하지 못했다.

## FGL-16 B 남은 작업 (28·30·31번)

A(“톰크루즈” 띄어쓰기 보정, 백엔드)는 작업 중 사용자 요청으로 취소했다. 백엔드 변경은 커밋 전에 모두 되돌렸다.

| 항목 | 변경 | 파일 |
|---|---|---|
| B (28) 프로필 이미지 8종 | 시트 이미지에서 원 8개를 잘라 `public/avatars/1~8.png`(256px, 원 바깥 투명)로 만들었다. `avatarSrc(id)`는 범위 밖이면 1번을 쓴다. 개인 설정의 "프로필 이미지 변경" 버튼을 켰고, 누르면 기존 `Modal`(네이티브 `<dialog>`)이 열린다. 창 안에는 4×2 라디오 그룹(모바일도 4열)이 있고, 현재 선택은 강조색 테두리와 체크로 표시한다. 고르면 미리보기에 반영하고 창을 닫는다. 저장은 기존 "변경사항 저장"으로 한다. Esc·바깥 클릭으로 닫히고, 닫히면 포커스가 버튼으로 돌아간다. 방향키로 포커스를 옮기고 Enter·Space로 고른다. 헤더와 마이페이지 사이드바는 공통 훅 `useCurrentUser`(/api/me와 기존 `foglio:user-updated` 이벤트)로 avatar_id 이미지를 보여 준다. 이 이벤트는 이제 저장된 User 전체를 넘기므로 새로고침 없이 바뀐다. 쓰지 않게 된 `brand/default-avatar.jpg`, `archive/profile.png`는 지웠다. | `lib/design/avatars.ts`, `components/layout/useCurrentUser.ts`, `Header.tsx`, `MypageSidebar.tsx`, `SettingsView.tsx`, `Settings.module.css` |
| C (30) 홈 추천 줄 화살표 | 공통 훅 `useScrollRow`를 만들었다. 양 끝에서는 그쪽 버튼이 꺼지고(순환 없음), scroll·resize·항목 수가 바뀌면 상태를 다시 잰다. 버튼을 누르면 한 화면에 온전히 보이는 항목 수만큼 `scrollBy`한다. 홈 `ScrollRow`는 기존 `ArrowButton`을 재사용한다. 적용한 줄은 TOP 10(기존 5개 단위 고정 이동을 대체), 취향, 상영 중, 개봉 예정, 아티스트, 장르, 명작이다. 큐레이션과 내 OTT는 제외했고 인기 캐러셀은 그대로다. 접근성 이름은 "이전 영화"/"다음 영화"이고, 장르 줄만 "이전 장르"/"다음 장르"다. 스크롤할 것이 없으면 화살표를 숨기고, 639px 이하에서도 숨긴다. 영화 상세 "비슷한 영화"도 같은 훅을 쓰도록 바꿨다. | `components/ui/useScrollRow.ts`, `home/PosterRow.tsx`, `HomeSections.tsx`, `PopularCarousel.tsx`, `Home.module.css`, `movie/MovieDetailView.tsx` |
| D (31) 홈 맨 아래 간격 | 로고와 문구가 세로로 놓여 있어 세로 간격을 줬다. 문구의 `margin-top:-6px`를 데스크톱 14px, 1023px 이하 12px로 바꿨다. 로고는 `display:block`으로 바꿔 인라인 이미지 아래 여백을 없앴다. | `Home.module.css` |

이미지 출처는 팀 제공 이미지다. 변환은 frontend에 이미 있는 `sharp`로 저장소 밖 스크립트에서 했다.
- 원 찾기: 배경색(251,239,227)과 다른 픽셀이 8개 이상인 가로·세로 줄 중 가장 길게 이어진 구간을 원으로 봤다. 이웃 칸 원의 가장자리는 이렇게 걸러진다.
- 원 크기: 원이 세로로 4~8px 길어서 짧은 쪽 지름을 썼다. 크림색 번짐을 없애려고 4px 안쪽을 잘랐다.
- 마스크: 256px로 줄인 뒤 1px 알파 경계를 줬다.
- 결과 확인: 어두운 배경 합성본과 가장자리 확대본을 눈으로 확인했다.

### 검증

```text
frontend$ npm run lint       → 경고·오류 없음
frontend$ npm run typecheck  → next typegen 성공, tsc 오류 없음
frontend$ npm run build      → 성공
foglio-verify$ git -c user.name=sangjun merge --no-edit fix/FGL-16-ui-polish-b fix/FGL-16-kino-person-b
foglio-verify$ MSYS_NO_PATHCONV=1 MOCK_MAIL_DIR=/data/mock-mail docker compose -p foglio --env-file ../foglio/.env up --build -d
3000/8000/8001/8002 /api/health/live, /api/health/ready → 8개 모두 200
GET /avatars/1.png, /avatars/8.png → 200 image/png
```

확인하지 못한 것: 브라우저 확장이 연결되지 않아 화면 확인(선택 창, 화살표 위치, 푸터 간격, 모바일)을 하지 못했다. 로그인한 화면은 비밀번호 입력이 필요해 확인하지 않았다.
