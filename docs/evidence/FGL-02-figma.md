# FGL-02 공통 헤더 Figma 맞춤 증적

- 작업일: 2026-12-10
- 기준: Figma 파일 `aCdW6BTstsfCW85hW64BpY`, 노드 `2:33` (Header / desktop), 홈 프레임 `3:3`의 활성 밑줄 `3:14`
- 처음 구현은 텍스트 명세만 보고 만들어 Figma와 달랐다. 원본 프레임의 값을 받아 1920x1080 기준으로 다시 맞췄다.

## 1. 바꾼 값

| 항목 | Figma | 바꾸기 전 | 바꾼 뒤 |
| --- | --- | --- | --- |
| 아래 테두리 | 없음 | 1px `line` | 없음 |
| 로고 위치 | x 54, 154x70 | x 64 | x 54, 154x70 |
| 구분선 | x 300, 1x30, `#d8ccc3` | 없음 | x 300, 1x30 |
| 메뉴 | Pretendard Bold 23px, x 375, 465, 566 | 16px, 활성만 굵게 | 23px 굵게, x 375, 465, 566 |
| 활성 표시 | 54x5 밑줄, x 373, y 76 | 2px 밑줄과 글자색 | 54x5 밑줄, x 373, y 76 |
| 검색, 알림 아이콘 | 34px, x 1671, 1744 | 24px | Figma 아이콘 그대로 34px, x 1671, 1744 |
| 프로필 | 48px 사진 원형, x 1820 | 40px 아이콘 원 | 48px 기본 사진, x 1820 |

새 자산: `frontend/public/icons/search.svg`, `frontend/public/icons/bell.svg`, `frontend/public/brand/default-avatar.jpg` (Figma에서 받은 원본). 프로필 사진은 `/api/me` 연동 전까지 기본 사진을 쓴다.

마이페이지에서 프로필이 활성일 때의 테두리는 Figma에 따로 그린 상태가 없어 명세 4.1에 따라 남겨 두었다.

## 2. 실행한 검증

| 확인 | 결과 |
| --- | --- |
| `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build` (`node:24-alpine`) | 종료 코드 모두 0, lint 경고 0건 |
| 1920px 요소 위치 측정 (Playwright) | 헤더 96px, 로고 (54, 13, 154x70), 메뉴 x 375, 465, 566, 검색 x 1671, 알림 x 1744, 프로필 x 1820 48px |

![Figma 헤더](FGL-02-figma/header-figma.png)

Figma 노드 `2:33` 캡처

![구현 헤더](FGL-02-figma/header-impl.png)

구현 화면 1920px 캡처
