# FGL-06 홈 장르 더보기 섹션 계약 적용

## 1. 변경 이유

홈의 장르별 영화에서 장르를 눌러 들어가는 더보기 화면(`/discover/genres/{id}`)이 `/api/movies?genre_ids=`를 쓰고 있었다. 홈과 더보기의 품질 필터, 작품 구성, 정렬이 달라질 수 있어서 홈과 같은 `/api/home/sections/genres?genre_id=`를 쓰도록 바꿨다(B 요청, 2026-12-10).

사용자가 장르를 직접 고르거나 검색하는 일반 탐색 화면(`/search`)은 기존 `/api/movies?genre_ids=`를 그대로 쓴다.

## 2. 변경 파일

- `frontend/lib/api/discover.ts`: 장르 더보기를 `getHomeSection("genres", { page, genreId })`로 요청
- `frontend/components/discover/DiscoverView.tsx`: 장르 더보기도 다른 홈 섹션처럼 서버가 정한 조건과 순서를 쓰므로 필터를 비활성화하고 정렬 표시를 "추천순"으로 통일

## 3. 검증

| 명령 또는 확인 | 결과 |
| --- | --- |
| `npm run lint` | ESLint: No issues found |
| `npm run typecheck` | Types generated successfully |
| `npm run build` | Compiled successfully |
| 실제 Web API에 붙인 프론트에서 `/discover/genres/878` 열기(Playwright로 실행, 1920x1080) | 요청은 `GET /api/home/sections/genres?page=1&page_size=20&genre_id=878` 200 하나. `/api/movies` 요청 없음 |
| 같은 계정으로 섹션 API 직접 호출과 화면 비교 | 앞 10편의 제목과 순서가 같음(어벤져스: 둠스데이, 클레이페이스, 스파이더맨: 브랜드 뉴 데이 ...) |
| 필터 | 전체, 내 OTT, 장르, 정렬 모두 비활성 표시 |
| 일반 탐색 `/search` | `SearchView`가 계속 `searchMovies`(`/api/movies`)를 사용 |
