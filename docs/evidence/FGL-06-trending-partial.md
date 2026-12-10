# FGL-06 Trending 부분 결과 안내

## 1. 변경 이유

UPD-014(#24)에서 Trending TOP 10은 외부 조회가 일부 실패하면 확보한 작품만 200으로 주고 `truncated=true`를 붙인다. 프론트는 이때 부분 결과라는 안내를 보여 줘야 한다. 홈 행은 상위 몇 편만 보여 주므로 조회 범위 안내를 빼 두었는데(FGL-05-06-A 4-1), Trending은 10편보다 적게 올 수 있어 이 섹션에만 안내를 다시 넣었다.

## 2. 변경 파일

- `frontend/components/home/HomeSections.tsx`: Trending 응답의 `truncated`가 true면 받은 편수와 함께 안내 문구 표시
- `frontend/components/home/Home.module.css`: 안내 문구 스타일

## 3. 검증

| 명령 또는 확인 | 결과 |
| --- | --- |
| `npm run lint` | ESLint: No issues found |
| `npm run typecheck` | Types generated successfully |
| `npm run build` | Compiled successfully |
| 실제 Web API에 붙인 프론트에서 Trending 응답을 6편, `truncated=true`로 바꿔 확인(Playwright로 실행, 1920x1080) | "외부 데이터 일부만 불러와 6편만 보여요. 잠시 뒤 다시 보면 더 나올 수 있어요." 표시, 6편 레이아웃 정상 |
| 같은 화면의 정상 응답 | 안내 없음 |

## 4. 인기 카드 제목 겹침 수정

#24 화면 확인 중 1920x1080 홈 첫 화면에서 세 번째 카드 제목("스파이더맨: 브랜드 뉴 데이", 글자 폭 276px)이 카드 폭 248px를 넘어 네 번째 제목과 겹쳤다. `frontend/components/home/Home.module.css`의 `.carouselTitle`에 `max-width:100%`, `overflow:hidden`, `text-overflow:ellipsis`를 넣어 카드 폭 안에서 말줄임으로 자르고, 전체 제목은 `title` 속성으로 남겼다.

| 확인(Playwright로 측정, 1920x1080) | 결과 |
| --- | --- |
| 세 번째 제목 영역 | 1139~1387px, 글자 폭 276px를 248px 안에서 말줄임 |
| 네 번째 제목 시작 위치 | 1403px, 겹침 없음 |
