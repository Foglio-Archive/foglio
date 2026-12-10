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
