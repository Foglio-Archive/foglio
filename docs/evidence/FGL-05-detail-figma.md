# FGL-05 WF-06 영화 상세 화면 비교

## 1. 기준과 변경 범위

Figma 파일 `aCdW6BTstsfCW85hW64BpY`의 `3:88`을 기준으로 1920x1080 화면을 맞췄다. `53:1249`, `53:1334`, `53:1419`의 다른 영화와 `108:5818`의 별점 저장 상태도 확인했다. 별점 저장은 FGL-07에서 연결하므로 이번 화면은 기존 안내 버튼을 유지한다.

`MovieDetailView.tsx`와 새 CSS Module에 포스터 절취선, 티켓 종이, 58px 뒤로가기, 제목과 평점, 북마크, 장르 밴드, 줄거리와 예고편, 제작진, OTT와 내 기록, 가로 영화 목록을 배치했다. `globals.css`에는 종이와 테두리 토큰 2개만 추가했다. 상세 mock에는 인터스텔라의 표시용 줄거리, 장르명, 감독명, 출연진, 관람 등급을 보완했다. 인물 ID는 실제 인물 조회용 ID가 아닌 예시 값이다.

정적 자산은 `frontend/public/movie-detail/`에 저장했다. 포스터는 기존 `Poster`와 데이터를 그대로 사용한다. 공통 헤더와 공통 타입은 수정하지 않았다.

## 2. 화면과 측정

캡처 경로는 `/movies/157336`이며 북마크와 내 기록을 누르지 않은 기본 상태다. 개발 서버의 헤더 메뉴 시작점은 x=375, 465, 566px로 확인했다. 390px에서는 상세 본문 폭이 358px로 바뀌어 반응형 스타일 적용도 확인했다.

| Figma `3:88` | 구현 1920x1080 |
| --- | --- |
| ![Figma 영화 상세](FGL-05-detail-figma/figma-3-88.png) | ![구현 영화 상세](FGL-05-detail-figma/implemented-1920.png) |

DOM 위치와 크기는 Playwright에서 `getBoundingClientRect`로 측정했다. 출력은 정수 픽셀로 반올림된다. 원본은 [desktop-boxes.txt](FGL-05-detail-figma/desktop-boxes.txt)에 보관했다. 표의 값 순서는 `(x, y, width, height)`이다.

| 요소 | Figma 노드 | Figma px | 구현 px |
| --- | --- | --- | --- |
| 뒤로가기 | `27:1184` | 292, 109, 58.01, 58.01 | 292, 109, 58, 58 |
| 포스터 영역 | `3:100` | 291.59, 181.41, 401.44, 825.82 | 292, 181, 401, 826 |
| 티켓 본문 | `14:884` | 716.76, 181.41, 921.80, 825.82 | 717, 181, 922, 826 |
| 영화 제목 | `3:105` | 759.28, 293.20, 237, 65 | 759, 293, 237, 65 |
| 북마크 | `14:877` | 1562.16, 314.30, 35.86, 48.52 | 1562, 314, 36, 49 |
| 장르 텍스트 | `3:110` | 759.28, 418.71, 351, 24 | 759, 419, 345, 24 |
| 줄거리 | `3:111` | 759.28, 473.55, 543.82, 86 | 759, 474, 544, 86 |
| 예고편 | `3:112` | 1323.87, 464.06, 282.79, 170.86 | 1324, 464, 283, 171 |
| 봤어요 | `3:128` | 1235.27, 719.30, 153.98, 46.41 | 1236, 719, 154, 46 |
| 나의 별점 | `3:131` | 1401.91, 719.30, 184.57, 46.41 | 1402, 719, 185, 46 |
| 첫 비슷한 영화 | `3:136` | 759.28, 861.68, 188.85, 104.41 | 759, 861, 189, 104 |
| 다음 화살표 | `14:882` | 1569.08, 890.16, 42.19, 44.30 | 1570, 891, 42, 44 |

장르 텍스트는 가운뎃점 대신 쉼표를 써서 폭이 6px 짧다. 나머지 표의 좌표와 크기는 정수 반올림 기준 1px 이내다. 평점 구분선 전체 박스는 `(1391, 308, 138, 68)`이며 Figma 구분선 x=1391.10, 1528.54와 대응한다.

## 3. 검증 명령과 결과

아래 명령의 종료 코드는 0이다. `npm ci`, lint, typecheck, build가 모두 통과했으며 lint 경고는 0개다. 의존성 설치에서 기존 ESLint peer dependency 경고가 나오지만 lint 단계에는 경고가 없다. 전체 출력은 [build.log](FGL-05-detail-figma/build.log)에 보관했다.

```bash
cd frontend
docker run --rm -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine sh -c "npm ci && npm run lint && npm run typecheck && npm run build"
```

개발 서버는 아래 명령으로 3022 포트에서만 실행했다. `docker compose`는 실행하지 않았다.

```bash
docker run -d --rm --name foglio-pr6-detail -p 127.0.0.1:3022:3022 -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine sh -c "npm ci && npx next dev --port 3022 --hostname 0.0.0.0"
```

| 확인 항목 | 결과와 증적 |
| --- | --- |
| 예고편 모달 | 열기, 닫기 버튼, 내용 제거, 원래 버튼 포커스 복귀를 확인했다. [닫힌 상태](FGL-05-detail-figma/trailer-closed.txt) |
| 북마크 | 추가와 해제, 알림을 확인했다. [선택 상태](FGL-05-detail-figma/bookmark-added.txt) |
| 내 기록 | 두 버튼 모두 기존 FGL-07 안내를 표시한다. [봤어요](FGL-05-detail-figma/record-placeholder.txt), [나의 별점](FGL-05-detail-figma/rating-placeholder.txt) |
| OTT 더보기 | `/movies/666277`에서 3개를 4개로 펼치고 다시 접었다. [확장](FGL-05-detail-figma/ott-expanded.txt), [접기](FGL-05-detail-figma/ott-collapsed.txt) |
| 비슷한 영화 | 다음 버튼으로 목록이 이동하고 인셉션 상세로 이동했다. [목록 이동](FGL-05-detail-figma/similar-scrolled.txt), [상세 이동](FGL-05-detail-figma/similar-navigation.txt) |
| 인물과 뒤로가기 | 감독 링크로 `/people/1`에 이동하고 상세의 뒤로가기 버튼으로 이전 경로에 복귀했다. [감독 링크](FGL-05-detail-figma/director-navigation.txt), [뒤로가기](FGL-05-detail-figma/back-navigation.txt) |
| 없는 ID | `/movies/999`, `/movies/abc`에서 안내를 확인했다. [없는 영화](FGL-05-detail-figma/not-found.txt), [잘못된 ID](FGL-05-detail-figma/invalid-id.txt) |
| 로딩과 오류 | loading 상태와 error 상태의 다시 시도 버튼을 확인했다. [로딩](FGL-05-detail-figma/loading.txt), [오류 재시도](FGL-05-detail-figma/error-retry.txt) |
| 390px 상세 본문 | x=16, width=358로 배치됐다. 본문은 화면 안에 들어간다. [모바일 화면](FGL-05-detail-figma/implemented-390.png), [측정](FGL-05-detail-figma/mobile-boxes.txt) |

기존 [동작 증적](FGL-05-detail.md)에 실행 가능한 브라우저 검사 스크립트는 없어 위 항목을 브라우저에서 다시 확인했다. `git diff --check`도 종료 코드 0이다.

| 종료 확인 명령 | 종료 코드 |
| --- | --- |
| `docker stop foglio-pr6-detail` | 0 |
| `git diff --check` | 0 |

## 4. 차이와 검증 한계

포스터는 TMDB `poster_path`로 표시한다. Figma 포스터 칸(401x826)은 2:3 포스터보다 세로로 길어서, Figma처럼 칸을 꽉 채우면 긴 제목의 좌우 끝이 잘릴 수 있다. 예고편은 공식 예고편 키를 확인한 인터스텔라만 YouTube 썸네일과 플레이어를 보여 주고, 나머지 작품은 예고편 없음 상태다. OTT 목록, 평가 수, 티켓 번호, 비슷한 영화의 순서는 예시 데이터라 Figma 예시와 다르다. 별점 저장은 FGL-07에서 연결한다.

390px에서 공통 헤더의 오른쪽 끝은 x=715다. 전체 페이지 캡처에도 이 가로 넘침이 남는다. 공통 헤더의 모바일 배치는 별도 PR(`fix/FGL-02-header-mobile`)에서 다루므로 이 PR에서는 상세 본문만 반응형으로 맞췄다. 공통 키노 버튼의 크기도 Figma와 다르지만 수정하지 않았다.

예고편 모달은 재생 버튼으로 열면 YouTube 플레이어가 표시되고, ESC로 닫으면 플레이어가 제거되는 것을 확인했다. 배경 클릭 닫기는 공통 모달 동작 그대로이며 이 PR에서 다시 확인하지 않았다.
