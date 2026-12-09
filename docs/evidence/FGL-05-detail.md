# FGL-05 2단계 영화 상세와 예고편 모달 증적

- 작업일: 2026-12-10
- 브랜치: `feat/FGL-05-movie-detail` (기준: `feat/FGL-05-home`, PR #5 위에 쌓음)
- 작업 환경: macOS, Apple 칩(arm64), Docker 29.8.1. frontend 검증은 `node:24-alpine` 컨테이너에서 실행했다.
- 범위: WF-06 영화 상세. Web 상세 API가 아직 없어 가짜 응답(mock)으로 확인했다.

## 1. 변경 내용

| 경로 | 내용 |
| --- | --- |
| `frontend/app/(main)/movies/[id]/page.tsx` | 경로와 쿼리를 `Suspense` 안에서 읽어 상세 화면에 넘긴다 |
| `frontend/components/movie/MovieDetailView.tsx` | 상세 정보, 북마크, OTT 3개와 더보기, 감독과 출연 링크, 예고편 모달, 비슷한 영화, 로딩과 오류, 없는 영화 안내 |
| `frontend/components/ui/Modal.tsx` | 예고편용 넓은 너비(860px) 옵션. 기본 너비 480px은 그대로다 |
| `frontend/lib/types/movie.ts` | 노션 03 API 설계 4-2의 `MovieDetail`, `PersonSummary`, `ProviderAvailability`, `Trailer` |
| `frontend/lib/api/mock/movie.ts` | 상세 조회와 장르가 겹치는 비슷한 영화 조회. 없는 ID는 404 |
| `frontend/lib/api/mock/home.ts` | 홈과 상세가 같은 예시 데이터를 쓰도록 영화 목록과 요약을 내보냈다 |

mock 데이터 기준:

- 감독 이름은 실제 이름이다. 인물 ID와 OTT 플랫폼 ID는 화면 연결용 예시 값이라 `/people/{id}` 링크는 실제 인물과 맞지 않는다.
- 출연진은 비워 두었고, 국내 개봉일과 관람 등급은 확인 전이라 `null`이다.
- 예고편은 모든 영화에서 `null`이라 "예고편 없음"으로 보인다. `?mock_trailer=1`을 붙이면 모달이 열리지만, 실제 영상 대신 "API가 영상 키를 주면 플레이어가 나온다"는 안내만 보여 준다. 외부 영상 주소는 넣지 않았다.
- `?mock_state=loading`, `?mock_state=error`로 로딩과 오류 화면을 볼 수 있다.

## 2. 실행한 검증

```bash
cd frontend
docker run --rm -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine \
  sh -c 'npm ci && npm run lint && npm run typecheck && npm run build'
cd ..
docker compose up --build -d
```

| 확인 | 결과 |
| --- | --- |
| `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build` | 종료 코드 모두 0. `/movies/[id]`는 부분 사전 렌더링(◐) |
| `docker compose up --build -d` | 종료 코드 0. `/movies/157336`, `/movies/999`, `/health/ready` 모두 HTTP 200 |

브라우저에서 확인한 동작(개발 서버 `npm run dev`에서 전체를 점검했고, compose로 띄운 운영 이미지에서는 `/movies/666277`과 `/movies/999`를 다시 확인했다):

| 확인 | 결과 |
| --- | --- |
| `/movies/666277` | 제목, 원제와 연도, 평점과 평가 수, 장르와 러닝타임, 줄거리, 감독, OTT 3개와 "더보기 (+1)", 관람 기록 버튼, "예고편 없음", 비슷한 영화 |
| OTT 더보기와 접기 | 4개로 펼쳐지고 다시 3개로 접힘 |
| 북마크 | 담기와 빼기, 알림 문구 |
| 관람 기록 | "다음 작업(FGL-07)에서 연결" 안내만 나옴 |
| 예고편 모달(`?mock_trailer=1`) | ESC, 닫기 버튼, 배경 클릭으로 닫히고 내용이 사라지며 포커스가 버튼으로 돌아감 |
| 감독 링크, 비슷한 영화 | 인물 경로와 다른 영화 상세로 이동. 비슷한 영화에 지금 영화는 없음 |
| `/movies/999`, 숫자가 아닌 ID | "영화를 찾을 수 없어요."와 탐색 이동 링크 |
| `?mock_state=loading`, `error` | 자리 표시와 오류, 다시 시도 |

화면 캡처는 `docs/evidence/FGL-05/detail-1920.jpg`에 넣었다.

## 3. 발견한 기존 문제

390px 폭에서 공통 헤더(FGL-02의 `Header`)가 화면보다 넓어져(약 603px) 가로로 넘친다. 상세 화면 자체는 넘치지 않는다. 헤더의 모바일 배치는 별도 작업으로 고친다.

## 4. 아직 하지 않은 것

| 항목 | 이유 |
| --- | --- |
| 관람 기록, 별점 모달 | FGL-07 범위 |
| 예고편 실제 재생 | API가 검증된 YouTube 키를 줄 때 붙인다 |
| 북마크 저장과 화면 간 동기화 | 관심 API(5장)와 함께 붙인다 |
| 출연진, 국내 개봉일, 관람 등급 | 실제 API 응답으로 채운다 |
| Figma WF-06 시안과의 세부 맞춤 | 정보 구성은 명세를 따랐고, 레이아웃 세부는 실제 데이터 연결 때 시안과 나란히 놓고 맞춘다 |
