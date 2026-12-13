---
audience: external
---
# FGL-10-A 퀴즈 화면 계약

## 1. 기준

[노션 03 API 상세 설계](https://www.notion.so/431830794ccf8152b4a7fd60993451bb) 9절, 2026-12-10 확인.

| 요청 | 본문 | 응답 |
| --- | --- | --- |
| POST /api/game/quiz/sessions | mode: all, genre, watched, genre_id?(genre만) | QuizSession, 201 |
| POST /api/game/quiz/sessions/{session_id}/answers | question_id, selected_option_id | AnswerFeedback |
| GET /api/game/quiz/sessions/{session_id}/result | 없음 | QuizResult |
| DELETE /api/game/quiz/sessions/{session_id} | 없음 | 204 |
| GET /api/catalog/genres | 없음 | {id, name}[] |

### 1.1 내가 본 영화 퀴즈 (mode=watched, 로컬 추가)

- 사용자가 관람 기록으로 남긴 영화에서만 문제를 낸다. genre_id는 받지 않는다.
- Game은 이 모드에서만 Web `GET /internal/quiz/facts?mode=watched`에 사용자 세션 쿠키를 함께 보낸다. 관람 기록(영화 ID 목록)은 Web 밖으로 나가지 않고, Game이 받는 것은 다른 모드와 같은 검증된 사실뿐이다.
- 관람 기록이 5편 미만이면 Web이 `409 NOT_ENOUGH_WATCHED`를 돌려주고, Game은 같은 코드와 문구를 그대로 전달한다.
- 세션 쿠키가 없거나 만료되면 401 AUTH_REQUIRED.

## 2. 공개 필드

```text
QuizSession: session_id, expires_at, questions[5]
PublicQuestion: id, number, category, text, options[{id,text}][4]
AnswerFeedback: question_id, selected_option_id, correct_option_id, is_correct,
                explanation, next_question_number, completed
QuizResult: score, total, title, review[5]
review item: question(PublicQuestion), selected_option_id, correct_option_id,
             explanation, related_movie_id(nullable)
```

## 3. 오류와 모의 경로

409: ALREADY_ANSWERED, QUIZ_OUT_OF_ORDER, QUIZ_NOT_COMPLETE. 410: QUIZ_EXPIRED. 429: RATE_LIMITED와 Retry-After. 503: UPSTREAM_UNAVAILABLE.

`/quiz?quiz_mock=1`만 `/api/quiz-mock/` 경로를 사용한다. 스위치가 없으면 공개 Game API와 카탈로그를 호출한다. 모의 경로도 `quiz_mock=1`이 없으면 404를 반환한다. 모의 구현은 외부 서비스에 접근하지 않는다.
