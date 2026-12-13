# FGL-10 Game API 계약

## 1. 기준과 범위

노션 [03. API 상세 설계](https://www.notion.so/431830794ccf8152b4a7fd60993451bb)의 9, 11.1, 14장과 [06. 키노 AI 프롬프트 및 도구 호출 설계](https://www.notion.so/431830794ccf81bf8467c386fd12c296)의 9장을 기준으로 삼는다. Game은 DB와 외부 모델에 직접 접근하지 않는다.

## 2. 공개 API

| Method | 경로 | 응답 |
| --- | --- | --- |
| POST | `/api/game/quiz/sessions` | 201, session_id, expires_at, questions |
| POST | `/api/game/quiz/sessions/{session_id}/answers` | 200, AnswerFeedback |
| GET | `/api/game/quiz/sessions/{session_id}/result` | 200, QuizResult |
| DELETE | `/api/game/quiz/sessions/{session_id}` | 204, 본문 없음 |

생성 입력은 `mode=all|genre|watched`, `genre_id?`이다. genre 모드는 양의 정수 genre_id가 필요하고 all·watched 모드에서는 생략한다. watched(FGL-16-B)는 사용자가 본 영화로만 문제를 내며, 이 모드에서만 Game이 사용자 세션 쿠키를 Web 사실 조회에 함께 보낸다. Web의 409 `NOT_ENOUGH_WATCHED`(관람 기록 5편 미만)는 같은 코드와 문구로 전달한다. 답안 입력은 question_id와 selected_option_id다. 문제는 5개, 보기는 4개이며 공개 ID는 무작위 UUID다. 생성 응답에는 정답, 해설, fact_id, candidate_id, movie_id가 없다.

답안은 순서대로 제출한다. 동일 답안 재전송은 저장된 피드백을 반환하고 변경 제출은 409 ALREADY_ANSWERED, 순서 위반은 409 QUIZ_OUT_OF_ORDER다. 완료 전 결과는 409 QUIZ_NOT_COMPLETE, 만료는 410 QUIZ_EXPIRED, 다른 사용자 소유는 404 NOT_FOUND다. DELETE 반복은 204이며 만료 상태 제약은 적용한다.

세션은 메모리에 30분 보관한다. 새 게임 생성 성공 시 이전 세션을 폐기한다. 사용자별 생성 시도는 이동 구간 60초에 3회이며 실패한 생성도 포함한다. 네 번째 요청은 429 RATE_LIMITED와 Retry-After를 반환한다. 모든 업무 요청에서 Web 인증과 온보딩을 확인한다. 오류는 `{"error":{"code":"...","message":"...","fields":{},"request_id":"..."}}` 형식이며 응답은 no-store다.

## 3. 내부 연동: B 확정 전 제안

아래 헤더, 환경변수, 내부 DTO는 **B 확정 전 제안**이다. 공개 경로와 상태 코드는 노션 계약을 따른다. B 구현과 연결하기 전에 아래 제안의 수락 또는 변경이 필요하다.

| 환경변수 | 제안 기본값 또는 용도 |
| --- | --- |
| WEB_INTERNAL_URL | http://web:8000 |
| AI_INTERNAL_URL | http://ai:8000 |
| GAME_INTERNAL_AUTH_HEADER | X-Foglio-Game-Token |
| GAME_WEB_INTERNAL_TOKEN | Game에서 Web으로 전달할 비밀값 |
| GAME_AI_INTERNAL_TOKEN | Game에서 AI로 전달할 별도 비밀값 |

새 변수는 `.env.example`에 빈 값으로 기록한다. 헤더 이름은 설정으로 교체할 수 있다. 비밀값이 비어 있으면 해당 호출은 503으로 실패하며 인증을 생략하지 않는다. Web은 Game 비밀값으로 auth/validate와 quiz/facts만, AI는 별도 비밀값으로 quiz/generate만 허용해야 한다. 내부 경로는 외부에 공개하지 않는다.

### 3-1. 인증과 사실 조회

`POST /internal/auth/validate`: 원본 `foglio_session` 쿠키만 전달하며 body는 없다. 응답은 `{"user_id":"UUID","onboarding_completed":true}`다. 만료나 잘못된 세션은 401, 온보딩 미완료는 Game에서 409 ONBOARDING_REQUIRED다. 연결 실패나 시간 초과는 503 UPSTREAM_UNAVAILABLE이며 인증 우회는 없다. 사용자 쿠키는 사실 조회나 AI 요청에 전달하지 않는다.

`GET /internal/quiz/facts?mode=all&count=5` 또는 `mode=genre&genre_id=28&count=5`: 응답은 아래 구조다. 각 fact는 검증된 단일 정답 하나와 오답 후보 3개를 포함한다. Web은 공동 감독, 동명이인, 복수 출연자와 장르를 확인해 모호한 후보를 제외해야 한다.

```json
{
  "facts": [{
    "fact_id": "fact-001", "movie_id": 157336, "movie_title": "인터스텔라",
    "genre_ids": [12, 18, 878], "category": "director", "title_clue": null,
    "correct_candidate_id": "cand-01",
    "candidates": [
      {"candidate_id": "cand-01", "text": "크리스토퍼 놀란"},
      {"candidate_id": "cand-02", "text": "드니 빌뇌브"},
      {"candidate_id": "cand-03", "text": "스티븐 스필버그"},
      {"candidate_id": "cand-04", "text": "리들리 스콧"}
    ],
    "explanation": "인터스텔라의 감독은 크리스토퍼 놀란입니다."
  }]
}
```

### 3-2. 문제 생성과 검증

title 분류는 Web이 다른 세 후보와 구별 가능한 고유 특징을 검증한 title_clue를 제공해야 한다. 다른 분류에서는 null을 허용한다. 제목 문제는 이 근거로 서버 질문을 만들고, 보기 텍스트가 질문에 포함되면 거부한다. 원본 사실의 진위와 단일 정답 후보 선정은 Web의 책임이며 Game은 해당 근거와 생성 결과의 일치를 검증한다.

`POST /internal/quiz/generate`: 요청은 `{"facts":[위 fact 객체],"count":5}`다. 사용자 ID, 쿠키, 개인 기록은 없다. 응답은 노션 06의 예시와 같이 questions 배열의 각 항목에 fact_id, movie_id, category, text, options(candidate_id, text), correct_candidate_id, explanation을 담는다. 정확히 5문항과 각 4개 보기가 필요하다.

Game은 fact_id, movie_id, category, 후보 ID와 텍스트, 정답 ID, 근거 해설을 Web 응답과 대조한다. 중복 사실, 질문, 보기와 장르 불일치는 거부한다. 질문은 분류별 서버 템플릿으로 정규화해 사실과 다른 질문을 차단한다. 정답은 Web의 correct_candidate_id로 결정한다. 선지는 섞고 공개 UUID를 새로 발급한다. 유효하지 않은 생성 응답은 최대 2회 재생성하며 3회 모두 실패하면 502 UPSTREAM_ERROR다. AI 장애는 503 AI_UNAVAILABLE다.

일반 내부 호출은 5초, 생성 호출은 전체 재생성을 합쳐 90초 상한이다. 자동 전송 재시도는 없고 검증 실패에만 재생성을 요청한다. 기존 세션 채점과 결과는 AI 호출 없이 처리한다. Game은 단일 replica, 단일 worker로 운영하며 재시작 시 상태가 사라진다.
