# FGL-16 B 로컬 수정 묶음 (키노·퀴즈·화면)

브랜치 `fix/FGL-16-local-fixes-b` (기준 `origin/main` cb4a1eb). 로컬 통합 환경에서 먼저 고치고 확인한 변경을 한 PR로 옮겼다. 시각은 KST(2026-12-13).

## 변경

| # | 영역 | 내용 |
|---|---|---|
| 1 | 키노 | 인물 검색으로 찾은 작품이 국내 구독 OTT에 하나도 없으면 카드 0장 대신 새 묶음 `elsewhere`("OTT 밖에서 만나는 영화", 최대 5편)로 보여 주고, 이유 끝에 대여·구매처나 "국내 OTT에서는 아직 볼 수 없는 작품"을 붙인다. 일반 추천·OTT 지정 질문은 그대로 구독 작품만 |
| 2 | 키노 | "메시 나온 영화"처럼 인물 이름이 영화 제목과 같을 때 영화 한 편 정보(`movie_info`)로 답하던 문제: 프롬프트 규칙 + 인물 검색 후 출연작 질문이면 한 번 다시 고르게 하는 서버 보정 |
| 3 | 키노 | "좋아하는 감독의 영화 추천해줘"가 빈 답이던 문제: Web 컨텍스트에 `favorite_artists`(이름·역할) 추가, AI 사용자 정보에 좋아하는 아티스트·자주 본 아티스트(리포트 `top_artists` 상위 5) 표시, 프롬프트 규칙. `PROMPT_VERSION` kino-v4 → kino-v6 |
| 4 | 퀴즈 | "내가 본 영화 퀴즈"(`mode=watched`): 관람 기록 영화로만 출제. Game은 이 모드에서만 세션 쿠키를 Web 사실 조회에 넘기고, 관람 기록 ID는 Web 밖으로 나가지 않는다. 5편 미만이면 409 `NOT_ENOUGH_WATCHED` |
| 5 | 홈 | 인기 캐러셀 펼친 카드의 제목·원제·장르 줄을 칸에 맞게 줄임(최소 60%, 넘치면 말줄임, `useFitText` 재사용) |
| 6 | 영화 상세 | 티켓 제목·원제·장르 줄을 같은 규칙으로 한 줄 맞춤(장르 배경 상자 유지) |
| 7 | 티켓 컬렉션 | 티켓형 10장, 포스터형 12장 단위 번호 페이지(`?page=`), 보기·정렬 바꾸면 1페이지 |
| 8 | 영화 상세 | 내 기록에서 안 본 영화도 "봤어요"가 선택된 것처럼 보이던 문제(`c679375` cherry-pick) |

계약 문서: `FGL-09-internal.md`(context `favorite_artists`, quiz/facts `watched`), `FGL-09-kino.md`(`elsewhere`), `FGL-10-game.md`, `FGL-10-A-quiz.md`(`watched`).

## 원인 확인 (로컬)

- 호날두: Web `person` 결과 70편 중 추천 가능 5편이 모두 국내 구독 OTT 없음(4편 정보 없음, 1편 웨이브 대여·구매) → `recommend`가 전부 제외. 로그 `candidates=5 cards=0`.
- 메시: 모델이 `search_person_movies`("리오넬 메시") 뒤 `movie_info`로 다큐 「메시」(2014) 한 편을 설명 → 카드 0.
- 좋아하는 감독: 키노 컨텍스트에 아티스트 정보가 없어 도구 호출 0, 빈 추천(`tool_calls=0 repairs=1 cards=0`).

## 검증 (이 브랜치에서 실행)

```text
services/web$  ruff check .           → All checks passed!
services/web$  ruff format --check .  → 91 files already formatted
services/web$  pytest -q              → 897 passed
services/ai$   ruff check . / ruff format --check . → 통과 / 46 files already formatted
services/ai$   pytest -q              → 349 passed
services/game$ ruff check . / ruff format --check . → 통과 / 17 files already formatted
services/game$ pytest -q              → 96 passed
frontend$      npm ci                 → added 351 packages
frontend$      npm run lint           → 경고·오류 없음
frontend$      npm run typecheck      → Types generated successfully
frontend$      npm run build          → Compiled successfully
```

추가 테스트: AI `test_candidates.py` 5개(OTT 밖 인물 작품 카드, 일반 목록은 빈 결과 유지, 같은 이름 영화 보정, 제목 질문은 그대로, 컨텍스트 아티스트 표시), Web `test_quiz_facts.py` 1개(watched: 쿠키 없음 401, 4편 409, 5편부터 내 영화만, discover 미호출), Game `test_clients.py` 2개(watched에서만 쿠키 전송, 409 전달).

## 로컬 통합 확인

같은 코드를 로컬 통합 작업트리에서 `docker compose -p foglio --env-file ../foglio/.env up --build -d`로 띄워 확인했다(Frontend 3000, Web 8000, AI 8001, Game 8002의 `/api/health/ready` 200). 실제 모델(OpenAI gpt-6-luna) 확인은 로컬 DB의 테스트 계정에 임시 세션을 만들어 호출하고 바로 지웠다.

| 확인 | 결과 |
|---|---|
| "호날두 나온 영화 알려줘" | `elsewhere` 카드 「호날두」(2015), 「골! 3」, "국내 OTT에서는 아직 볼 수 없는 작품이야." |
| "메시 나온 영화 알려줘", "메시" | 도구 `search_person_movies`, `elsewhere` 카드 「메시」 |
| "좋아하는 감독의 영화 추천해줘" | 크리스토퍼 놀란 인물 검색 → 「다크 나이트 라이즈」, 「배트맨 비긴즈」, 「테넷」 |
| "좋아하는 배우 영화 보여줘" | 티모시 샬라메 → 4편 |
| "오늘 볼 영화 추천해줘" | 기존처럼 카드 3장 |
| 내가 본 영화 퀴즈 생성 | 201, 5문제 모두 관람 기록 영화(아멜리에, 포레스트 검프, 프레스티지, 레버넌트, 어벤져스). 세션 삭제 204 |

## 확인하지 못한 것

- 화면 배치(홈 카드·상세 글자 줄임, 컬렉션 페이지 번호, 퀴즈 버튼, `elsewhere` 묶음)는 이 세션에 브라우저 도구가 없어 눈으로 보지 못했다. 빌드·타입 검사만 통과.
- EKS는 삭제된 상태라 운영 반영 확인은 없다.
