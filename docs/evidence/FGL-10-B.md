# FGL-10-B — AI 취향 분석 및 영화 퀴즈 생성 API

- 작업일: 2026-12-10 KST
- 담당: B (상준) · 구현·테스트: Claude Code · 최종 검수: Codex (예정)
- 브랜치: `feat/FGL-10-taste-quiz` (최신 main `c35c0a5`에서 생성)
- 계약: [FGL-10-taste.md](../contracts/FGL-10-taste.md) (신규), [FGL-09-internal.md](../contracts/FGL-09-internal.md) 4.4~4.5·6절 (갱신)

## 1. 최신 main 및 브랜치 SHA

| 항목 | 값 |
|---|---|
| 기준 main | `c35c0a5` Merge pull request #28 (fix/FGL-09-kino-retry) |
| FGL-09-B PR #29 | 병합 확인 (`ea03b19`, squash) |
| A 관련 PR | #28 병합 확인 (AI 연결 실패 502 등). #23 Game API, #25 퀴즈 UI는 이전에 병합됨 |
| 작업 브랜치 | `feat/FGL-10-taste-quiz` |
| FGL-11-B | worktree `C:/dev/foglio/foglio-fgl11`, 브랜치 `feat/FGL-11-notifications`, compose 프로젝트 `foglio-fgl11` — 읽기(목록 확인) 외 접근 없음 |
| 그 밖의 다른 작업 | compose 프로젝트 `foglio-fgl09-r2`(다른 세션, 포트 3090/8090~8092)가 실행 중이었다. 접근하지 않았다 |

기준선 (main `c35c0a5`, 실제 실행): Web 693 passed, AI 141 passed, Game 77 passed, 각 서비스 ruff 통과.

## 2. 확인한 설계 문서

| 문서 | 확인 범위 | 결과 |
|---|---|---|
| 노션 03 API 상세 설계 | 1절 공통, 7절 취향 리포트, 9절 퀴즈, 11.1절 내부 API 5개, 14절 기본값 | 7절 `AnalyzeResult`, `REPORT_CHANGED`/`NO_WATCH_HISTORY`, 9절 칭호·TTL·순서 규칙, 11.1절 quiz 경로 그대로 구현 |
| 노션 06 키노 AI 설계 | 3절 모델 설정, 8절 취향 AI, 9절 퀴즈 출제, 10절 오류 | temperature 0.3/0.2, 출력 1024/2048, 프롬프트 원문 사용 (추가 규칙은 8절) |
| 노션 10 개발 업데이트 | 검색으로 FGL-10-A(#23, #25), FGL-09-B/R1(#29), FGL-08 항목 제목·요약 확인 | A의 Game·퀴즈 UI 완료, Game E2E는 FGL-10-B 후 확인 예정이라는 기록 |
| 노션 01 WF-08/WF-13, 07 FGL-10-B, 08, UPD-013/015/018/019 | 이번 세션에서 개별 본문을 열지 않음 | 03·06 및 저장소 계약 기준으로 구현 (확인 못 함을 기록) |
| `docs/contracts/FGL-10-game.md` | 3절 내부 연동 제안 | 헤더·환경변수·Fact/GeneratedQuiz DTO를 그대로 수락. 수정하지 않음 (A 문서) |
| `docs/contracts/FGL-10-A-quiz.md` | 공개 필드·오류 | 공개 API 변경 없음 |
| `services/game/app/{schemas,clients,quiz}.py` | DTO와 검증 | Fact 5~100개, 후보 4개 고유, title_clue, 장르 모드, 생성 5문항, fact·movie·category·보기·정답·해설 일치, 질문 템플릿에 보기 포함 금지 → Web·AI가 같은 조건을 미리 지킴 |
| 프론트 | `frontend/components/taste/*` | `/api/ai/taste` 호출과 `AnalyzeResult` 타입은 아직 없음 ("취향 분석은 준비 중이에요"). 리포트 화면 어조(해요체)를 분석 문장에 맞춤 |

## 3. FGL-09 CI 실패 원인 및 수정

### 원인 (CI #72 1차 시도 로그로 확인)

```text
test_model_call_past_the_deadline:  assert limiter.sizes()[1:] == (1, 1)  →  (0, 0)
test_other_users_are_not_affected:  assert limiter.sizes()[1] == 1         →  0
ValueError: I/O operation on closed file.   (테스트 종료 후 로그를 남긴 작업 스레드)
```

- `chat()`의 완료 콜백 `lambda _: limiter.release(user_id)`가 작업이 끝나는 시점에 모듈 전역 `limiter`를 다시 찾았다.
- 테스트 fixture는 테스트마다 `chat_api.limiter`를 새 객체로 바꾼다. 그래서 이전 테스트에서 기한을 넘겨 남은 작업 스레드가, 다음 테스트의 limiter에서 슬롯을 반환했다.
- `release()`는 슬롯이 없는 사용자도 `_running`을 줄였다.
- 운영(전역 limiter 1개)에서는 객체가 바뀌지 않아 드러나지 않지만, 같은 성질의 결함이다.

### 재현과 수정 (`c5101ef`)

| 항목 | 내용 |
|---|---|
| 결정적 재현 | `test_a_late_worker_releases_only_its_own_limiter`: 기한을 넘겨 남은 작업이 끝나기 전에 limiter를 교체하면, 수정 전 코드에서는 첫 limiter가 비워지지 않는다(timed out). `test_release_without_a_slot_changes_nothing`: 수정 전 `(1, 0)`. 두 테스트 모두 수정 전 실패 |
| 자연 재현 | 수정 전 코드로 AI 전체 10회 → 10/10 통과 (Windows에서는 재현 안 됨, CI 로그로 확인) |
| `chat()` | 슬롯을 얻은 limiter를 지역 변수 `slots`에 고정하고 그 객체로만 반환 |
| `ChatLimiter.release()` | 슬롯이 없는 사용자는 아무것도 바꾸지 않음 (중복·미획득 반환 방어) |
| 테스트 | limiter fixture 종료 시 그 테스트의 모든 작업이 슬롯을 반환할 때까지 대기. `test_deadline.py`와 C-15의 고정 sleep(0.4~1.5초)을 `threading.Event` 게이트로 교체: 작업이 게이트에 막힌 동안 응답이 돌아온 것으로 "기한에 끝남"을 증명하고, 게이트를 연 뒤 슬롯 반환을 확인 |
| 운영 정책 | 사용자 동시 1·분당 10·서비스 4, SSE 기한·취소 정책 변경 없음 |

반복 결과 (실제 실행):

```text
수정 후 관련 4개 파일(deadline·limits·sse·chat) 79개 × 20회 → 20/20 통과
수정 후 AI 전체 143개 × 12회 → 12/12 통과 (실행 시간 10초 → 약 5초)
FGL-10 완료 후 관련 6개 파일(+quiz·taste) 150개 × 10회 → 10/10 통과
```

## 4. 신규 API 3개

| API | 호출자 | 인증 | 계약 |
|---|---|---|---|
| `POST /api/ai/taste` | 브라우저 (A 화면) | 세션 쿠키 + Origin + 온보딩, 사용자 제한 | FGL-10-taste.md |
| `GET /internal/quiz/facts` (Web) | Game | `X-Foglio-Game-Token` = `GAME_WEB_INTERNAL_TOKEN` | FGL-09-internal.md 4.4 |
| `POST /internal/quiz/generate` (AI) | Game | `X-Foglio-Game-Token` = `GAME_AI_INTERNAL_TOKEN` | FGL-09-internal.md 4.5 |

공개 API 경로·DTO, DB 스키마·migration은 바뀌지 않았다.

## 5. 취향 분석 처리 및 revision 검증

1. 기존 채팅과 같은 검사를 한다: Origin, JSON, Web 세션 확인, 온보딩. 본문은 `year`, `report_revision`만 허용한다.
2. 사용자 제한(분당 10회, 동시 1회, 채팅과 합산)을 확인하고, 공유 실행기에서 실행한다. 기한은 90초다.
3. `GET /internal/report/context?year=`로 리포트를 읽는다. Web의 `taste_context()`와 같은 revision을 쓴다.
4. 요청 revision과 다르면 409 `REPORT_CHANGED`다. 모델과 추천 조회를 하지 않는다.
5. 관람 0편이면 409 `NO_WATCH_HISTORY`다.
6. 후보를 모은다: 리포트 상위 3개 장르(없으면 선호 장르)로 Web `discover`를 인기순·평점순 각 1페이지 조회한다.
7. Bedrock Converse 1회로 해석 문장과 추천 ID(최대 3)를 받는다.
8. 서버가 검증하고 조립한다 (6~7절).
9. 응답 직전 리포트를 다시 읽는다. revision이 바뀌었으면 409 `REPORT_CHANGED`로, 끝난 분석도 버린다.
10. 기한이 지났거나 취소됐으면 결과를 버린다. 라우트는 기한에 맞춰 503 `AI_UNAVAILABLE`로 응답하고, 슬롯은 작업 스레드가 끝날 때 반환한다.

revision을 AI에서 따로 계산하지 않는다. 사용자 연도와 전체 관람 기록(`watched_movie_ids`)은 Web 응답에서만 얻는다.

## 6. 추천 품질 정책

- 후보는 Web `recommendable()`(제목, 유효 포스터, 한국어 줄거리, 투표 100건 이상) 판정이 true인 작품이다. AI에서 다시 구현하지 않았다. 성인 작품은 Web에서 제외된다.
- 이미 본 작품은 제외한다. Web의 `watched` 표시와 전체 관람 ID 목록을 함께 쓰므로, 연도별 리포트에서도 다른 해에 본 작품까지 제외된다.
- 중복을 제거한다. 모델이 고른 ID는 이번 요청에서 조회한 후보에 있을 때만 쓰고 최대 3편이다.
- 추천 사유는 서버 템플릿이다: 리포트 상위 장르와 겹치면 "많이 본 X 장르와 이어지는 작품이에요.", 선호 장르와 겹치면 "선호 장르인 X 작품이에요.".
- 후보가 없으면 정상적인 빈 배열이다. 두 후보 조회가 모두 장애면 503 `UPSTREAM_UNAVAILABLE`이다. 일부만 실패하면 남은 후보로 진행한다.

## 7. 퀴즈 후보 사실 검증 방식 (Web)

- 영화 후보: TMDB `/discover/movie`(인기순, `vote_count.gte=100`, `include_adult=false`, 장르 모드는 `with_genres`)의 1페이지와 무작위 1페이지(전체 페이지 중 최대 5페이지)를 조회한다. `recommendable()`을 통과하고 장르가 맞는 작품만 남긴다.
- 그중 무작위 최대 14편만 상세·크레딧을 조회한다. 기존 `movie_base()`를 써서 30분 캐시와 성인 404를 재사용하고, 동시 조회는 기존 TMDB 풀(최대 8)로 제한한다.
- 사실은 유형마다 최대 2개, 전체 최대 10개다. 같은 영화를 덜 쓴 순서로 골라 중복 영화를 줄이고, (영화, 유형) 중복과 같은 제목 단서는 만들지 않는다.
- 보기 문자열은 NFC로 정리하고 공백을 하나로 맞춘다. 한글·라틴(악센트 포함)·숫자·기본 구두점으로만 된 이름·제목만 보기로 쓴다.
- 읽을 수 없는 이름의 인물도 공동 감독·출연진 판정에는 포함한다.
- 보기 문자열은 영화 제목(title 유형은 title_clue)에 들어가지 않는다. Game의 질문 템플릿 검사와 같은 조건이다.
- DB는 장르 이름만 읽고, 그다음 세션을 닫은 뒤 TMDB를 조회한다. 쓰기 잠금이 없고 사용자 데이터를 읽지 않는다.
- 검증 가능한 사실이 `count` 미만일 때는 두 경우를 구분한다. 상세 조회의 절반 이상이 장애였으면 해당 502/503이고, 그 밖에는 409 `QUIZ_FACTS_INSUFFICIENT`다. 사실을 만들어 채우지 않는다.

## 8. 퀴즈 유형별 검증

| 유형 | 정답 | 오답 / 제외 |
|---|---|---|
| director | 크레딧 `job=Director`가 한 명뿐인 영화의 그 감독 | 공동 감독 영화(읽을 수 없는 이름 포함) 제외. 오답은 다른 영화의 감독으로, 대상 영화 감독의 ID·이름과 다름. 이름 중복(동명이인) 제외 |
| actor | 앞 3순위 출연자 중 같은 영화 안에 동명이인이 없고 읽을 수 있는 이름 | 오답은 대상 영화 전체 출연진의 ID·이름에 없음. 두 영화에 함께 나온 배우는 오답이 되지 않음 |
| release_year | TMDB `release_date`의 연도 (`2014년`), 해설에 원본 날짜 | 서로 다른 ±4년 3개 (올해+1 이하). 국내 개봉일은 쓰지 않음. 제목에 연도가 든 영화(예: "2019년의 여름")는 이 유형 제외 |
| genre | 영화 장르 중 하나 (장르 모드면 요청 장르 외 우선), 해설에 전체 장르 | 영화의 어떤 장르도 아닌 카탈로그 장르 3개 |
| title | 단서 "{감독} 감독이 연출한 {연도}년 개봉 영화"를 만족하는 제목 | 오답 영화 3편은 그 감독(ID·이름)이 연출하지 않음 → 줄거리 비교가 아니라 감독 크레딧으로 고유성 보장. 단서에 보기 제목이 들어가면 폐기 |

자동 테스트는 이 규칙을 가짜 TMDB 데이터와 대조하고, 매 호출마다 무작위 선택을 반복해 확인한다. 데이터에는 다음 사례가 포함된다: 공동 감독, 같은 감독의 두 작품, 두 영화에 함께 나온 배우, 같은 영화 안의 동명이인, 제목 속 연도, 품질 미달·성인 작품, 다른 문자 체계의 이름, NBSP가 든 이름.

## 9. Bedrock 설정 및 프롬프트

| 기능 | 모델 | temperature | 최대 출력 | 도구 | 프롬프트 |
|---|---|---|---|---|---|
| 키노 (기존) | `global.amazon.nova-2-lite-v1:0` | 0.5 | 1024 | 4종 | `kino_system.txt` (변경 없음) |
| 취향 분석 | 같음 | 0.3 | 1024 | 없음 | `taste_system.txt` (`taste-v1`) |
| 퀴즈 생성 | 같음 | 0.2 | 2048 | 없음 | `quiz_system.txt` (`quiz-v1`) |

- 공유 Bedrock 클라이언트(1회 시도, connect 3초 / read 30초)는 그대로이고, `converse()`가 기능별 추론 설정을 호출 인자로 받는다. 키노 기본값은 바뀌지 않는다.
- `taste_system.txt`: 노션 06 8절 원문 9줄 + [작성 규칙] + [응답 형식]. 해석은 해요체 한 문장, 숫자 금지, 입력에 없는 장르·영화인 금지, 적은 표본은 조심스럽게.
- `quiz_system.txt`: 노션 06 9절 원문 9줄 + [출제 규칙] + [응답 형식]. 모델은 fact_id·질문·보기 candidate_id 순서·정답 ID만 출력.

## 10. AI 결과 검증

### 취향 분석

- 사실과 수치 문장은 서버 템플릿이다: "{기간} N편을 기록했고, 가장 많이 본 장르는 A(x회), B(y회)예요.", "가장 자주 만난 영화인은 …(n편)이에요.", 1~4편이면 "아직 기록이 적어서 취향을 단정하기는 어려워요."
- 모델 해석은 다음 조건을 모두 통과할 때만 덧붙인다.
  - 5~200자, 숫자 없음
  - 리포트·선호에 없는 카탈로그 장르 이름 없음
  - "시간", "성격", "MBTI", "감독", "배우", "니다"가 없음
  - 2문장 이하
  - 마침표가 없으면 하나 붙인다
- 실패하면 템플릿만 쓴다 (로그 `summary=template`).
- 실측에서 이 규칙을 넣게 된 사례 (첫 설계는 "입력에 있는 숫자만 허용"이었다):
  - "SF는 25%를 차지": 25%는 범죄의 비율이다
  - "총 관람 시간은 623분": 러닝타임을 시간으로 표현했다
  - "크리스트로퍼 놀란": 이름 오타
- 모델 JSON을 쓸 수 없으면 502 `UPSTREAM_ERROR`다.

### 퀴즈 생성

- 요청 검증(422): fact 5~100개, 후보 4개(ID 고유, 정답 포함), fact_id 중복 없음, `count`=5, 추가 필드 없음.
- 모델 결과 검증(실패 시 502, 사유는 로그에 유형과 함께 남김):
  - 정확히 5문항
  - 있는 fact만, fact와 (영화, 유형) 중복 없음
  - 보기 ID가 fact의 4개와 정확히 같음
  - 정답 ID 일치
  - 모델이 movie_id·category를 쓰면 fact와 일치
  - 질문 300자 이하·중복 없음·보기 문자열 미포함
- 응답의 보기 문자열·movie_id·category·해설은 서버가 검증된 fact에서 ID로 채운다. 모델이 문자열을 다시 쓰지 않는다.
  - 설계 변경 이유: 처음에는 지시서 8.5·8.6대로 모델이 문자열을 그대로 옮기고 서버가 대조했다.
  - 실측에서 모델이 TMDB 한국어 제목 '아더 마미'를 같은 사실 묶음으로 3회 모두 '아터 마미'로 바꿨다. Game은 같은 사실로만 재생성하므로 이런 게임은 항상 실패했다 (20회 중 2회 `options_mismatch:actor`, 실제 Game 1세트 3회 연속 실패).
  - 이 방식은 실패한 결과를 보정하는 것이 아니다. 모델이 문자열을 만들지 않으므로 바꿀 수 없다.
  - Game은 최종 결과를 여전히 Web 사실과 전부 대조하고, 질문은 서버 템플릿으로 바꾼다 (Game 코드의 최종 검증·정규화 유지).
- AI 내부 재시도 없음: 요청당 모델 1회. 재생성은 Game이 최대 2회(합 90초) 한다.

## 11. 서비스 인증 및 자원 제한

| 경로 | 허용 | 거부 실측 (Docker) |
|---|---|---|
| Web `/internal/quiz/facts` | Game 헤더 + `GAME_WEB_INTERNAL_TOKEN` | 토큰 없음·Game→AI 토큰·AI 헤더+AI 토큰 모두 403 `INTERNAL_FORBIDDEN` |
| AI `/internal/quiz/generate` | Game 헤더 + `GAME_AI_INTERNAL_TOKEN` | 토큰 없음·`GAME_WEB` 토큰·`AI_WEB` 토큰 모두 403 (본문 검사 전) |
| `:3000/internal/...`, `:3000/api/internal/...`, `:3000/api/ai/internal/...` | — | 404 (Next rewrites·ALB 대상 아님) |

- 세 토큰은 로컬 `.env`에 서로 다른 무작위 값으로 두었다 (git 무시, 값 출력 없음, 서로 다름 확인). 비어 있으면 해당 호출자는 항상 403이다.
- AI 동시 실행: 키노 채팅·취향 분석·퀴즈 생성이 같은 limiter와 실행기(4개)를 쓴다. 퀴즈는 사용자가 없으므로 가짜 사용자 ID 없이 서비스 슬롯(`acquire_service`)만 쓴다. 초과 시 503 `AI_UNAVAILABLE` + `Retry-After`다.
- 취향 분석은 채팅과 같은 사용자 제한(분당 10회, 동시 1회)이다. Game의 사용자별 생성 3회/분은 Game에 그대로 있다.
- 실행 중인 외부 호출이 끝날 때까지 슬롯을 유지한다 (완료 콜백, 3절과 같은 고정 limiter).

## 12. Game 연동

- 흐름: Frontend → Game `POST /api/game/quiz/sessions` → Web 인증 → Web quiz/facts → AI quiz/generate → Game 검증·섞기·UUID → 채점·결과.
- Game 수정 1건 (A 담당 코드, 별도 커밋 `0c69cab`, 3줄 + 테스트 2개):
  - 원인: `InternalHttp`가 AI의 모든 5xx를 503 `AI_UNAVAILABLE`로 바꿨다. 그래서 `AiGenerateClient`의 "502면 재생성" 분기에 도달하지 못했다. 실측에서 AI가 생성 결과를 거부(502)하자 Game이 재생성 없이 503을 반환했다 (첫 E2E 1세트 실패).
  - 수정: AI의 502만 `UPSTREAM_ERROR`로 넘긴다. Web 응답과 AI의 다른 5xx는 기존과 같다.
  - 수정 전 실패하는 테스트 `test_ai_rejected_generation_is_retriable`, 기존 동작 유지 테스트 `test_web_bad_gateway_stays_unavailable`
- Game의 세션·채점·TTL·칭호·생성 제한·최종 검증 코드는 바꾸지 않았다.
- Game 공개 API의 Origin/CSRF 검사 누락: 이번 작업에서 수정하지 않았다 (A 영역). 최소 변경안은 19절이다.

## 13. 변경 파일

| 커밋 | 파일 |
|---|---|
| `c5101ef` CI 안정화 | `services/ai/app/api/chat.py`, `services/ai/app/core/limits.py`, `services/ai/tests/{conftest,test_chat,test_deadline,test_limits}.py` |
| `31e7489` 취향 분석 | `services/ai/app/api/taste.py`, `services/ai/app/services/taste.py`, `services/ai/app/prompts/taste_system.txt`, `services/ai/app/clients/{bedrock,web}.py`, `services/ai/app/core/config.py`, `services/ai/app/main.py`, `services/ai/tests/{conftest,test_taste}.py`, `docs/contracts/FGL-10-taste.md` |
| `5c279c1` 퀴즈 | Web: `app/services/quiz_facts.py`, `app/api/internal.py`, `app/schemas/internal.py`, `tests/test_quiz_facts.py`, `tests/test_internal_api.py`(FGL-09 때 "아직 없음" 404였던 POST quiz/facts가 이제 405) · AI: `app/api/internal.py`, `app/services/quiz.py`, `app/prompts/quiz_system.txt`, `app/core/limits.py`(서비스 슬롯), `app/main.py`, `tests/test_quiz_generate.py` · `compose.yaml`, `.env.example`, `docs/contracts/FGL-09-internal.md` |
| `0c69cab` Game | `services/game/app/clients.py`, `services/game/tests/test_clients.py` |

`config.py`의 퀴즈 설정값(0.2/2048, 60초, Game→AI 토큰)은 취향 커밋에 함께 들어갔다 (같은 파일). 각 커밋을 따로 실행했을 때의 결과: `31e7489` 단독 AI 179 passed (임시 worktree).

## 14. 회귀 및 신규 테스트 (최종 코드, 실제 실행)

```text
services/web   ruff check . → All checks passed! · ruff format --check . → 80 files already formatted
               pytest -q → 710 passed in 139.01s · 710 passed in 113.91s
services/ai    ruff check . → All checks passed! · ruff format --check . → 36 files already formatted
               pytest -q -rsx → 214 passed in 13.31s · 214 passed in 13.22s
services/game  ruff check . → All checks passed! · ruff format --check . → 15 files already formatted
               pytest -q → 79 passed in 2.49s · 79 passed in 1.61s
frontend       npm run lint → exit 0 · npm run typecheck → exit 0 · npm run build → exit 0
```

| 서비스 | 기준 | 최종 | 신규 |
|---|---:|---:|---|
| Web | 693 | 710 | `test_quiz_facts.py` 17 |
| AI | 141 | 214 | CI 재현 2, `test_quiz_generate.py` 35, `test_taste.py` 36 |
| Game | 77 | 79 | AI 502 재생성 2 |

- 기존 테스트 삭제·skip·xfail 없음. 기대값을 바꾼 기존 테스트는 2개다.
  - `test_internal_api.py`의 POST quiz/facts: 404 → 405. 경로가 생겼기 때문이다.
  - CI 관련 테스트: 고정 sleep을 Event로 바꿨다. 검증 기준은 그대로다.
- 신규 기능은 "수정 전" 코드가 없어 변이 검사로 대신했다. 보호 장치를 하나씩 끈 13개 변이를 모두 테스트가 잡았다.
  - 대상: revision 재확인, 숫자 금지, 장르 검사, 금지어, 후보 밖 ID, 퀴즈 결과 검사, Game 토큰 검사, 공동 감독, 출연진 제외, 감독 고유성, 품질 필터, 보기 가독성, 오답 가독성
  - 처음 놓친 2개(품질 필터, 오답 가독성)는 테스트를 보강한 뒤 잡혔다.
- 수정 전 실패 확인: CI 재현 2개, Game 2개 중 1개, 공동 감독(읽을 수 없는 이름) 테스트 1개.
- 실행하지 않은 것: Frontend 브라우저 E2E (21절).

## 15. Docker 검증

기존 FGL-09 compose 프로젝트 `foglio`만 사용했다. 실측 동안에는 저장소 밖 override로 AWS 프로필을 읽기 전용 마운트했다. 실측 후 표준 compose로 되돌렸다 (22절).

```text
docker compose -p foglio config --quiet → 성공
build web ai game → Built (최종 코드), frontend는 main과 같음(변경 없음)
live/ready: web 200/200, ai 200/200, game 200/200, frontend /health/ready 200
id -u: web 10001, ai 10001, game 10001, frontend 1000
alembic current → 0001 (head)
```

- DB 스냅샷 (테이블별 행 수·정렬 행 SHA-256 앞 16자, 작업 전·후):
  - 변경은 `users`(행 수 16 그대로, 해시 변경), `user_providers` 19→20, `user_genres` 16→17뿐이다. FGL-09-B-R1 테스트 계정 g의 온보딩을 완료한 결과로, 관람 기록 0편 사례를 실측하기 위해서였다.
  - `user_movie_records`, `movies`, `movie_genres`, `people`, `movie_credits`, `genres`(19), `providers`(8), 국내 매핑 7, `sessions`, `favorite_artists`는 동일하다.
  - integrity ok, fk 0. 볼륨은 삭제하지 않았다.
- 로그 민감정보 검사 (web·ai·game·frontend 로그 77KB, 개수만): 세션 쿠키 3종, g 비밀번호, 내부 토큰 3종, TMDB 토큰, 채팅 문장, 이메일, 영화인 이름, fact/candidate ID, 분석 문장 모두 0건이다. 로그에는 요청 ID·모델·프롬프트 버전·결과 코드·토큰·시간·개수만 남는다.
- 기존 키노 대화: FGL-09-B-R1의 LIVE 11개 사례를 다시 실행했다. 11/11 정상, 카드 20장 대조 문제 0건, 다른 OTT 카드 2장 포함.
- FGL-11-B 컨테이너(`foglio-fgl11-web-1`)와 볼륨은 접근하지 않았다. 계속 실행 중이었다.

## 16. 실제 TMDB·Bedrock 검증

### 퀴즈 (실제 Game API, `:3000` → Game → Web → AI)

최종 코드 실행 (`quiz_e2e`, 사용자 d·e, 5세트):

| 세트 | 생성 | 점수·칭호 | 15문항 대조 |
|---|---|---|---|
| d 전체 | 201, 3.72초 | 2 시네마 입문자 | 5/5 일치 |
| d SF(878) | 201, 2.94초 | 3 영화 애호가 | 5/5 |
| e 액션(28) | 201, 2.47초 | 0 이제 시작하는 영화 여행 | 5/5 |
| e 전체 | 201, 2.42초 | 2 시네마 입문자 | 5/5 |
| d 코미디(35) | 201, 4.66초 | 2 시네마 입문자 | 5/5 |

- 25문항 모두 Web 공개 영화 상세(실제 TMDB)와 대조했다. 대조 항목: 감독 단일 일치·오답 비감독, 정답 배우 출연·오답 비출연(상위 10명), 원본 개봉 연도, 장르 포함·오답 비포함, 제목·단서 감독/연도 일치. 제목 문제의 오답 3편은 검색으로 찾은 같은 제목 작품의 감독을 확인했다 (최선 노력). 결과 문제 0건.
- 각 세트에서 확인한 것:
  - 생성 응답에 정답·해설·fact·candidate·movie ID 비노출
  - 완료 전 결과 409, 순서 위반 409, 같은 답 재전송 200(동일 피드백), 다른 답 409
  - 점수 = 정답 수, 칭호 일치, 다른 사용자 결과 404, 삭제 204, 삭제 후 404
- 4번째 생성(1분 안) → 429 `Retry-After`. 온보딩 미완료 사용자 → 409.
- 이전 실행 기록 (수정 과정):
  - 1차: 5세트 중 4세트 성공, Game 재생성 미동작으로 1세트 503 (12절)
  - 2차: 5세트 중 4세트 성공, 보기 문자열 변형으로 1세트 3회 연속 502 (10절)
  - 3차: 5세트 성공, 25문항 중 2문항 오류 ('헥스: 마녀왕국' 공동 감독 중 태국어 이름 누락) → 수정 후 4차(위 표) 0건

### 생성 실패율 (Web facts → AI generate 직접 호출)

| 설계 | 호출 | 성공 | 실패 사유 |
|---|---:|---:|---|
| 모델이 문자열을 옮김 (초기) | 20 | 18 | `options_mismatch:actor` 2 |
| 모델은 ID만, 서버가 문자열 (최종) | 30 | 28 | `answer_in_question:director` 2 (질문에 보기 이름을 넣음 → Game 재생성 대상) |

### 취향 분석 (`:3000/api/ai/taste`, 최종 코드)

| 사례 | 결과 | 확인 |
|---|---|---|
| d 전체 (4편, 선호 SF, netflix) | 200, 1.14초 | 요약 = 서버 문장(4편, 범죄 3회·액션 2회, 크리스토퍼 놀란 3편, 적은 표본 안내). 모델 해석은 검증 탈락. 추천 3편 |
| e 전체 (6편, 선호 애니메이션, disney+) | 200, 0.73초 | 서버 문장 + 해석 "드라마와 코미디를 주로 보는 편이에요." 추천 2편 |
| d 2026년 | 200, 0.86초 | "2026년에 4편…" 추천 2편 |
| e 2026년 | 200, 0.83초 | 해석 포함, 추천 2편 |
| g (기록 0편) | 409 `NO_WATCH_HISTORY` 0.03초 | 모델·조회 호출 0 |
| d 오래된 revision | 409 `REPORT_CHANGED` 0.03초 | 모델·조회 호출 0 |

- 추천 9편 모두 사용자 본인 공개 API로 다시 확인했다: 미관람, 투표 100건 이상, 포스터·줄거리 있음, 제목 일치. 문제 0건.
- 요약 속 숫자는 모두 리포트 값과 일치했다.
- d와 e의 추천과 요약은 각자의 리포트·관람 기록만 반영했다 (사용자 격리).
- 분석 도중 revision이 바뀌는 경우는 실측으로 만들지 않았다. 자동 테스트로 검증했다.

## 17. 토큰 및 응답 시간

| 항목 | 값 |
|---|---|
| 퀴즈 사실 조회 (Web) 첫 요청 (재시작 직후, 5개 모드) | 1.02~2.08초 |
| 퀴즈 사실 조회 캐시 요청 | 0.31~0.99초 (무작위 페이지·영화라 일부만 캐시) |
| 퀴즈 생성 (AI, 최종 설계 30회) | 입력 평균 2,103 / 출력 평균 408 토큰, 평균 1.7초·최대 2.3초 |
| 퀴즈 생성 (초기 설계 참고) | 출력 약 940 토큰, 약 3.4초 |
| 실제 Game 퀴즈 생성 전체 (facts + generate + 검증) | 2.42~4.66초, 모델 호출 세트당 1회 (재생성 없을 때) |
| 취향 분석 | 입력 2,643~3,466 / 출력 74~101 토큰, 0.73~1.14초, 모델 1회 + Web 호출 5회 (세션 확인 1 + 리포트 2 + 후보 2) |
| 409 조기 종료 | 0.01~0.03초, 모델·후보 조회 없음 |
| 키노 채팅 (회귀) | 1.14~7.44초 (R1과 같은 범위) |

## 18. 사용자 데이터 및 비밀값 보호

- 퀴즈: Web facts와 AI generate 모두 사용자 쿠키·ID·기록을 받지 않는다. 모델에는 영화 사실만 전달한다.
- 취향 분석: 모델 입력은 기간, 리포트 수치, 장르 이름, 영화인 이름(공개 데이터), 선호 장르 이름, 후보 영화(ID·제목·연도·장르·줄거리 120자)다.
  - 이메일·닉네임·사용자 ID·revision·세션·구독 OTT·관람 영화 ID는 넣지 않는다.
  - 자동 테스트 `test_users_are_isolated`가 모델 입력에 쿠키·사용자 ID·revision·구독 코드·`@`가 없음을 확인한다.
- 로그 검사 결과는 15절. 비밀값은 출력하지 않았다.
- 테스트 계정 g의 비밀번호는 scratchpad 파일에만 있다.
- `.env`는 git 무시 파일이다. 커밋에 비밀값이 없다 (`git diff --cached --check` 통과, 토큰은 `.env`에만 있음).

## 19. A 담당자 전달 사항

| 항목 | 내용 | 수정 필요 |
|---|---|---|
| 취향 분석 API | `POST /api/ai/taste` {year, report_revision} → AnalyzeResult. 계약 `docs/contracts/FGL-10-taste.md` | 화면 연결 필요 (현재 "준비 중") |
| report_revision | `GET /api/me/report?year=`의 `revision`을 같은 year로 그대로 보낸다. 응답에도 같은 값 | 연결 시 |
| 409 처리 | `REPORT_CHANGED`: 리포트 재조회 후 다시 분석. `NO_WATCH_HISTORY`: 분석 버튼 비활성/안내 | 연결 시 |
| 상태 분리 | 통계는 `/api/me/report`, 분석은 별도 로딩·실패 상태. 실패해도 통계 유지, 기간 변경 시 늦은 분석 폐기 | 연결 시 |
| 추천 | 0~3편, `MovieSummary` + `reason`. 빈 배열은 정상 결과 ("추천할 작품이 없어요" 등) | 연결 시 |
| 오류 | 429(채팅과 합산 제한), 502 `UPSTREAM_ERROR`, 503 `UPSTREAM_UNAVAILABLE`/`AI_UNAVAILABLE` 재시도 | 연결 시 |
| 어조 | 분석 문장은 해요체 (리포트 화면에 맞춤, 키노 채팅은 반말 유지) | 없음 |
| Game 내부 API | 제안(헤더 `X-Foglio-Game-Token`, Web/AI 별도 비밀값, Fact·GeneratedQuiz DTO)을 그대로 구현. `GAME_INTERNAL_AUTH_HEADER`는 기본값 유지 필요 | 없음 |
| 실제 퀴즈 | 전체·SF·액션·코미디 실제 생성·채점·결과 성공 (16절). 공개 API·DTO 변경 없음 | 없음 |
| 장르 사실 부족 | 검증 가능한 사실이 부족한 장르는 Web 409 → Game이 502 `UPSTREAM_ERROR`("내부 서비스 응답이 올바르지 않습니다")로 보냄. 실측한 희소 장르(다큐·TV 영화·서부)도 10개 확보 | 문구 개선은 A 판단 |
| Game 수정 | `services/game/app/clients.py` 3줄 (AI 502 재생성). 리뷰 요청 | A 확인 |
| Game Origin/CSRF | Game 공개 POST/DELETE에 Origin 검사 없음 (세션 쿠키 SameSite=Lax에 의존). 최소 변경안: Web `csrf.py`와 같은 규칙(정확한 `PUBLIC_BASE_URL` Origin, JSON 본문)을 Game에 의존성 하나로 추가하고 compose에 `PUBLIC_BASE_URL`을 넘김. 이번 작업에서 구현하지 않음 | A/B 합의 후 |
| 브라우저 E2E | 퀴즈 화면·리포트 분석 화면의 브라우저 E2E는 B가 실행하지 않음 | A 확인 |

## 20. Notion 반영 필요 사항 (직접 수정하지 않음)

| 문서 | 반영 내용 |
|---|---|
| 03 API 상세 설계 | 7절: 실제 AnalyzeResult(평평한 MovieSummary+reason), 409 두 코드, 502/503 구분, 채팅과 합산 제한. 11.1절: quiz/facts·quiz/generate 실제 계약, Game→AI 별도 토큰, `QUIZ_FACTS_INSUFFICIENT` 409 신규 코드, 내부 5개 모두 구현 완료 |
| 06 키노 AI 설계 | 8절: 수치는 서버 문장, 모델은 숫자 없는 해석 한 문장(검증 규칙), 해요체. 9절: 사실 검증 규칙(단일 감독, 출연진 제외, 감독 기반 제목 단서, 읽을 수 있는 보기), 모델은 ID만 출력(문자열 변형 실측 근거), 실측 실패율·토큰·시간 |
| 07 개발 규칙 | FGL-10-B 완료, Codex 검수 대기. FGL-09 CI 경쟁 조건 수정 |
| 08 테스트·배포 | 퀴즈 사실 조회 첫 요청 ~2초/캐시 <1초, 생성 1.7초, 생성 실패 약 7%(Game 재생성으로 회복), Bedrock 동시 4개 공유 |
| 10 개발 업데이트 | 19절 A 전달 사항, Game 3줄 수정 리뷰 요청, Game CSRF 후속 |

## 21. 미완료 및 미검증 사항

- 브라우저 E2E: 리포트 화면에는 분석 연결이 아직 없다 (A 작업). 퀴즈 화면은 브라우저로 확인하지 않았다. API·Game 경로로만 검증했다.
- 분석 도중 revision 변경, Bedrock 장애, 타임아웃은 자동 테스트로만 검증했다. 실제 장애를 유도하지 않았다.
- 퀴즈 제목 문제의 오답 고유성: Web은 크레딧으로 보장한다. 실측 대조는 같은 제목 검색 결과의 감독 확인(최선 노력)이다.
- 배우 오답 대조: 실측은 공개 상세의 상위 10명 기준이다. Web 구현은 전체 출연진 기준이다.
- 모델 해석 문장: 숫자·장르·금지어는 검증하지만 문장 뜻 전체를 검증하지는 않는다. 실측 4건 중 2건이 탈락해 템플릿만 나갔다.
- 퀴즈 생성 실패율 약 7%(30회 중 2회)는 Game 재생성으로 회복되는 것을 기대한다. 3회 연속 실패 확률은 실측하지 않았다.
- EKS Pod Identity, 운영 Ingress 검증 없음 (범위 밖).
- Game Origin/CSRF 보강 미구현 (19절).

## 22. 커밋 및 push 결과

| 커밋 | 내용 |
|---|---|
| `c5101ef` | fix(ai): stabilize deadline tests and limiter ownership (FGL-09) |
| `31e7489` | feat(ai): implement revision-aware taste analysis (FGL-10) |
| `5c279c1` | feat(quiz): implement verified facts and AI question generation (FGL-10) |
| `0c69cab` | fix(game): regenerate when AI rejects its own quiz output (FGL-10) |
| (이 문서) | docs(evidence): record FGL-10-B verification results. SHA는 최종 보고에 기록 |

- 권장 커밋 4개에 Game 수정 커밋 1개를 더했다. A 담당 코드라 분리했다.
- push: `git push -u origin feat/FGL-10-taste-quiz` (일반 push). PR 생성, main 병합, force push는 하지 않는다.
- 실측 후 `foglio` 프로젝트를 표준 compose로 다시 기동했다: 4개 서비스 healthy, ai 컨테이너 AWS 마운트 없음. FGL-11-B 컨테이너는 계속 실행 중이었다.

---

# FGL-10-B-R1 — 취향 분석 및 영화 퀴즈 안정화 (Codex 검수 반영)

- 작업일: 2026-12-10 KST · 브랜치: `feat/FGL-10-taste-quiz` (기존 브랜치 계속)
- 이전 완료 커밋: `a21a94d` · 위 1~22절은 FGL-10-B 원래 기록이며 수정하지 않았다.

## R1-1. 최신 main 통합

| 항목 | 값 |
|---|---|
| origin/main | `1676af8` Merge pull request #27 (FGL-11 알림 UI, 프론트 전용) |
| 통합 커밋 | `eee97ec` Merge remote-tracking branch 'origin/main' into feat/FGL-10-taste-quiz (일반 merge, 충돌 없음) |
| PR #30 (`fix/FGL-04-auth-guard`), #31 (`fix/FGL-10-game-origin`) | 둘 다 OPEN, main 미병합 → 이 브랜치에 넣지 않았다. #31(Game Origin/CSRF)은 병합 후 통합 검증이 필요하다 |
| 다른 작업 | worktree `foglio-fgl09-r2`, `foglio-fgl11`과 compose 프로젝트 `foglio-fgl09-r2`, `foglio-fgl11`은 목록 확인 외 접근하지 않았다 |

통합 직후 기준선 (실제 실행): Web 710, AI 214, Game 79 passed, 세 서비스 ruff 통과.

Notion: 03(7·9·11.1절), 06(8·9절)은 FGL-10-B에서 이 세션 안에 조회했다. R1에서는 다시 조회하지 않았고 저장소 계약(FGL-09-internal, FGL-10-taste, FGL-10-game)을 기준으로 했다. 07·08과 개발 업데이트 본문은 열지 않았다.

## R1-2. Codex 검수 항목별 결과

| 항목 | 결과 |
|---|---|
| R1-01 공동 감독·전체 출연진 | 반영. 퀴즈 전용 `read_credits()`로 모든 감독·출연자 ID를 보존 (`people_of()`는 변경 없음) |
| R1-02 동명 영화·리메이크 | 반영. 내부 Fact에 `release_year`, `credit_clue` 추가, Game 질문 템플릿 변경, Web 제목 검색으로 모호한 사실 제외 |
| R1-03 상세 데이터 R5 재검증 | 반영. 상세 조회 결과에 `recommendable()`·성인·장르 재적용 |
| R1-04 취향 해석 검증 | 반영. 해석은 서버가 허용한 유형 중 모델이 고른 하나를 서버 템플릿으로 작성, 자유 문장 비노출 |
| R1-05 CI 안정화 유지 | 유지 + 보강. 테스트 실패 경로에서도 막아 둔 작업 스레드를 풀어 주는 `events` fixture |
| Game Origin/CSRF | PR #31 범위. 중복 구현하지 않음 |

## R1-3. R1-01 — 공동 감독과 전체 출연진 (`services/web/app/services/quiz_facts.py`)

- `person()`: 유효한 양의 정수 ID만 있으면 이름이 없어도 인물로 남긴다. 표시 이름은 `name` → `original_name` 순, 비교 키는 두 이름을 NFC·공백·대소문자 정규화한 집합이다.
- `read_credits()`: crew의 `job=Director` 전원과 cast 전원을 ID 기준으로 합친다 (같은 ID의 중복 크레딧은 한 명, 이름 정보는 합침). 배열이 아니거나 ID가 없는 행이 있으면 그 목록을 "확인 불가"(None)로 둔다.
- 감독 문제·제목 문제: 감독 ID가 정확히 하나이고 그 이름을 읽을 수 있을 때만. 이름 없는·읽을 수 없는 공동 감독도 감독 수에 들어간다. 이름 없는 감독은 정답·오답 어디에도 쓰지 않는다.
- 배우 문제: 정답은 앞 3순위 중 이름(·원어 이름)이 같은 영화의 다른 출연자와 겹치지 않는 사람. 오답은 대상 영화 전체 출연진(이름 없는 출연자, 10순위 밖 포함)의 ID와 이름 키에 모두 없어야 한다.
- 크레딧 확인 불가: 감독 목록이 None이면 감독·제목·감독 단서를, 출연 목록이 None이면 배우·배우 단서를 만들지 않는다. 퀴즈 전체를 실패시키지 않는다.
- 가독성 필터(한글·라틴·숫자·기본 구두점)는 화면 보기와 단서에만 적용한다.

## R1-4. R1-02 — 동명 영화와 리메이크

### 공개 질문 (Game `TEMPLATES`, A 검수 대상)

| 유형 | 변경 전 | 변경 후 |
|---|---|---|
| director | `영화 "{title}"의 감독은 누구일까요?` | `영화 "{title}"({year})의 감독은 누구일까요?` |
| actor | `영화 "{title}"에 출연한 배우는 누구일까요?` | `영화 "{title}"({year})에 출연한 배우는 누구일까요?` |
| genre | `영화 "{title}"에 해당하는 장르는 무엇일까요?` | `영화 "{title}"({year})에 해당하는 장르는 무엇일까요?` |
| release_year | `영화 "{title}"의 원본 개봉일 기준 개봉 연도는 언제일까요?` | `{credit_clue} 영화 "{title}"의 원본 개봉일 기준 개봉 연도는 언제일까요?` (예: `드니 빌뇌브 감독 연출 영화 "듄"의 …`) |
| title | `"{title_clue}"에 해당하는 영화의 제목은 무엇일까요?` | 변경 없음 (단서 = "{감독} 감독이 연출한 {연도}년 개봉 영화") |

- 개봉 연도 문제는 질문에 연도를 쓰지 않는다. Game은 release_year 사실에 `credit_clue`가 없으면 거부하고, 기존처럼 공개 질문 전체(단서 포함)에 보기 문자열이 들어 있으면 거부한다 (정규화 비교 유지).
- 공개 Game API의 경로·JSON 필드는 그대로다. Frontend 수정 필요 없음.

### Web의 작품 식별 검증

- 사실 후보 영화마다 TMDB `/search/movie`(제목, 1페이지, 기존 목록 캐시 5분)로 같은 제목의 다른 영화를 찾는다. 요청당 검색은 상세 조회한 영화 수(최대 14) 이하이며 같은 TMDB 풀(동시 8)을 쓴다.
- director·actor·genre: 같은 제목·같은 원본 연도의 다른 영화가 있거나 검색을 확인할 수 없으면 출제하지 않는다.
- release_year 단서: 단독 감독, 없으면 앞 3순위 배우 중에서 고른다. 같은 제목의 다른 영화(최대 3편, 요청당 추가 상세 조회 최대 6회, 30분 캐시)에 그 인물이 같은 역할로 있으면 그 인물을 쓰지 않는다. 확인할 수 없거나 4편 이상이면 출제하지 않는다.
- 같은 공개 질문이 될 사실(같은 유형·제목·연도, 같은 단서)은 하나만 만든다.
- 실측 중 발견·수정: 제목 검색에 `region=KR`을 붙였더니 TMDB가 국내 개봉일을 돌려줘 '듄'(1984)이 2002년, '올드보이'(2013)가 2014년으로 나왔다. region을 빼고 원본 `release_date`를 받도록 고쳤다 (`test_title_search_asks_for_original_release_dates`).
- 실제 TMDB 확인 (Web 컨테이너에서 퀴즈 코드로 직접 실행):

| 영화 | 같은 제목의 다른 영화 | 제목+연도로 구분 | 개봉 연도 단서 |
|---|---|---|---|
| 듄 (2021) | 841 (1984) | 가능 | 드니 빌뇌브 감독 연출 |
| 듄 (1984) | 438631 (2021) | 가능 | 데이비드 린치 감독 연출 |
| 올드보이 (2003) | 87516 (2013), 1695914 (2026) | 가능 | 박찬욱 감독 연출 |
| 올드보이 (2013) | 670 (2003), 1695914 (2026) | 가능 | 스파이크 리 감독 연출 |
| 다크 나이트 (2008) | 3편 (1991, 1982, 2017) | 가능 | 크리스토퍼 놀란 감독 연출 |
| 배트맨 (1989) | 2661 (1966) | 가능 | 팀 버튼 감독 연출 |

- 보장 범위: 단일 정답과 작품 식별은 이 요청이 조회한 TMDB 데이터(상세·전체 크레딧·제목 검색 1페이지) 안에서의 보장이다. 검색 1페이지 밖의 동명 영화나 TMDB에 없는 영화는 확인하지 않는다.

### 내부 DTO 변경 (Web·AI·Game 동시)

| 필드 | 형식 | 설명 |
|---|---|---|
| `release_year` | 양의 정수, 필수 | TMDB `release_date` 연도 |
| `credit_clue` | 문자열 또는 null | release_year 사실에만 ("{감독} 감독 연출" / "{배우} 출연") |

- Web `QuizFact`, AI `quiz.Fact`(extra=forbid, 모델 입력에도 포함), Game `Fact`(extra=forbid, 필수) 세 곳의 필드 집합을 테스트로 고정했다 (Web `FACT_KEYS`, AI `test_fact_contract_matches_web_and_game`, Game `test_fact_contract_requires_the_release_year`).
- AI 생성 응답(`GeneratedQuestion`)은 변경 없음. AI 프롬프트(`quiz_system.txt`)에 "질문은 제목+연도 / 단서+제목으로 작품을 밝히고 연도 숫자를 쓰지 않는다"를 추가했다. Game은 모델 질문 대신 서버 템플릿을 쓴다.
- 계약 문서: `docs/contracts/FGL-09-internal.md` 4.4·4.5절.

## R1-5. R1-03 — 상세 데이터 R5 재검증

- `film_of()`가 상세 응답을 `parse_movie()`로 읽은 뒤 기존 `recommendable()`(제목·포스터 경로·한국어 줄거리·투표 100)과 성인 여부를 다시 적용한다. 장르 모드는 상세 장르로 다시 거른다. R5 함수와 일반 영화 상세 API는 바꾸지 않았다.
- 상세 검증 후 사실이 부족하면 기존 409 `QUIZ_FACTS_INSUFFICIENT`, 상세·검색 장애가 많으면 502/503 (외부 장애와 정상 부족 구분 유지).

## R1-6. R1-04 — 취향 해석 유형과 임계값 (`services/ai/app/services/taste.py`)

- 모델 응답: `{"interpretation": {"code", "genre_ids"}, "recommendations": [...]}`. 서버가 입력에 "통계가 허용하는 해석 목록"을 넣고, 모델은 그중 하나 또는 `none`을 고른다. 문장은 서버 템플릿이며 모델 문장은 쓰지 않는다 (`summary` 필드를 보내도 무시).
- 해석 검증 실패(모르는 code, 목록 밖 genre_ids, 형식 오류, 추가 필드)는 해석만 빼고 서버 요약과 유효한 추천을 정상 반환한다. JSON 전체 파싱 실패·Bedrock 장애는 기존 오류 정책(502/503) 유지.
- 판단 지표: 장르별 `count`(그 장르가 포함된 관람 영화 수) ÷ `watched_count`. 리포트 `percentage`(장르 발생 횟수 기준)는 분모가 달라 쓰지 않는다.
- 임계값 (Notion에 정의 없음, 보수적으로 정함):

| 유형 | 조건 (관람 5편 이상) | 근거 |
|---|---|---|
| genre_concentration | 1위 장르가 단독 1위, 관람 영화의 50% 이상이며 3편 이상 | "절반 이상"을 집중으로 본다. 동률이면 단정하지 않음 |
| genre_diversity | 관람 장르 5개 이상, 어떤 장르도 관람 영화의 40% 이하 | 한 장르가 절반에 못 미치는 정도로는 부족해 40%로 낮춤 |
| preference_overlap | 선호 장르가 관람 3위 이내 횟수이고 2편 이상 | 1편은 "자주"가 아님 |
| preference_difference | 선호 장르가 자주 본 장르가 아니고 다른 장르가 단독 1위 | 설정과 기록을 구분해 서술 |

- 1~4편: 해석 없음, 기존 적은 표본 안내 유지.
- 요약 사실 문장도 보완: 가장 자주 만난 영화인이 동률이면 함께 표기한다 ("A, B(각 2편)").
- 실측 중 발견·수정: 모델이 추천을 `["1400940", ...]` 형태로 보내 4편 사용자의 분석이 매번 502가 되었다. 추천 항목을 하나씩 읽어 문자열 ID도 허용하고, 잘못된 항목만 버린다 (`test_bare_or_broken_recommendation_items`).
- 프롬프트 버전 `taste-v2` (노션 06 8절 원문 9줄 유지, 작성 규칙·응답 형식만 교체). 계약 문서 `docs/contracts/FGL-10-taste.md` 갱신.

## R1-7. R1-05 — CI 안정화 보강

- `c5101ef`의 수정(슬롯을 얻은 limiter 고정, 슬롯 없는 반환 무시, fixture 종료 시 작업 완료 대기)은 그대로다.
- 신규 `events` fixture: 테스트가 만든 gate Event를 테스트 종료 때 모두 열고, 그다음 limiter fixture가 작업 종료를 기다린다. 15개 테스트의 `threading.Event()` gate를 이 fixture로 바꿨다.
- 확인: gate를 열기 전에 일부러 실패하는 임시 테스트 → 다음 테스트가 깨끗한 limiter `(0,0,0)`로 1초 안에 통과, Logging error 없음 (임시 파일은 삭제).

## R1-8. 신규 테스트와 수정 전 회귀 검출

| 서비스 | 통합 기준선 | 최종 | 신규·변경 |
|---|---:|---:|---|
| Web | 710 | 739 | `test_quiz_facts.py` 재작성: D-01~06, A-01~05, T-01~13, R5-01~09, 검색 region (17 → 46) |
| AI | 214 | 218 | taste P-01~P-16 재작성·추가, quiz 계약 1 |
| Game | 79 | 84 | 공개 질문 식별, 동명 영화, 단서 필수·노출, Fact 계약 (5) |

수정 전 코드(`eee97ec`, 임시 worktree)에서 같은 공개 HTTP 동작만 검사하는 테스트를 실행 (신규 함수 호출 없음, TypeError·필드 부재로 인한 실패 아님):

```text
Web (3회 동일): FAILED d03 이름 없는 공동 감독 → (30,"director") 출제됨
                FAILED a01 이름 없는 출연자 → 오답에 '숨은 배우'
                FAILED r5_02 / r5_03 / r5_04 → 상세에서 포스터 없음·영문 줄거리·99표인 영화 60이 출제됨
                FAILED t06 → 사실에 release_year 없음
                6 failed
Game:           FAILED 리메이크 두 편 '듄' → 같은 공개 질문 두 개라 502 (구분 불가)
AI:             FAILED P-02 범죄 5편·액션 1편 사용자에게 "액션 장르를 가장 …" 문장이 그대로 노출
수정 후:        같은 테스트 모두 통과
```

변이 검사 (보호 장치 하나를 끄고 해당 테스트 실행, 실행 후 원복 확인): 15개 모두 검출.

```text
W1 이름 없는 인물 제외 → 6 failed      W2 오답을 상위 10명 기준으로 → 1 failed
W3 출연자 ID 금지 해제 → 2 failed     W4 제목+연도 항상 고유 → 3 failed
W5 단서에서 동명 영화 무시 → 2 failed  W6 같은 공개 질문 허용 → 1 failed
W7 상세 R5 미적용 → 4 failed          W8 원어 이름 동명이인 무시 → 1 failed
A1 해석 허용 목록 미검사 → 8 failed   A2 공동 1위 단정 → 1 failed
A3 1~4편 해석 → 1 failed              A4 다양성 비율 제한 해제 → 1 failed
A5 1편 선호를 '자주'로 → 1 failed      G1 감독 질문 연도 제거 → 2 failed
G2 단서 없는 개봉 연도 허용 → 1 failed
```

(W2·W6은 처음에 놓쳐 테스트를 결정적으로 바꾼 뒤 검출됐다.)

## R1-9. 전체 테스트 결과 (최종 코드, 실제 실행)

```text
services/web   ruff check . → All checks passed! · ruff format --check . → 80 files already formatted
               pytest -q → 739 passed in 125.39s · 739 passed in 135.49s
services/ai    ruff check . → All checks passed! · ruff format --check . → 36 files already formatted
               pytest -q -rsx → 218 passed in 13.92s · 218 passed in 13.97s
services/game  ruff check . → All checks passed! · ruff format --check . → 15 files already formatted
               pytest -q → 84 passed in 2.79s · 84 passed in 1.60s
Deadline/limiter 반복 (services/ai, tests/test_deadline.py + tests/test_limits.py):
               20회 × 17 passed, 실패 0, Logging error 0, 총 118초
AI 전체 반복:   10회 × 218 passed, 실패 0, Logging error 0, 총 167초
커밋 단위 확인: f30ad1c 단독 (임시 worktree) AI 215 · Game 79 · Web quiz/internal 78 passed
```

- 새 skip·xfail 0, Logging error·"I/O operation on closed file" 0.
- Frontend (main 통합 후, 프론트 파일 변경 없음): `npm run lint` exit 0 · `npm run typecheck` exit 0 · `npm run build` exit 0.

## R1-10. 실제 퀴즈 검증 (실제 Game API `:3000` → Game → Web → AI, 실제 TMDB·Bedrock)

- 최종 코드로 6세트 (사용자 d·e: 전체, 전체, SF, 액션, 코미디, 서부(희소 장르)) 30문항. 같은 구성을 수정 전후 2회 실행해 모두 30문항·문제 0건.
- 대조 기준은 Web이 아니라 TMDB API 직접 조회(상세 + 전체 크레딧 + 제목 검색)다:
  - 감독: 감독 ID가 하나뿐이고 정답이 그 이름, 오답에 감독 없음
  - 배우: 정답이 앞 3순위, 오답이 전체 출연진(이름·원어 이름)에 없음
  - 개봉 연도: 원본 `release_date` 연도, 질문에 연도 없음, 단서 인물이 실제 크레딧에 있고 같은 제목 다른 영화에는 없음
  - 장르: 정답 포함, 오답 미포함
  - 제목: 단서의 감독이 단독 감독이고 연도 일치, 오답 제목의 영화가 그 감독 작품이 아님
  - 식별: 감독·배우·장르 질문의 "제목"(연도)가 실제와 일치하고 같은 제목·같은 연도 영화 없음
  - 질문에 보기 노출 없음
- 실제 동명 사례: 퀴즈에 `영화 "듄"(2021)에 해당하는 장르는…`가 출제되었고 대조 통과 ('듄' 1984년 작 존재).
- 생성 응답에 정답·해설·fact·candidate·movie ID 없음. 완료 전 결과 409, 순서 위반 409, 같은 답 재전송 동일 피드백, 다른 답 409, 점수=정답 수, 칭호 일치, 다른 사용자 결과 404, 삭제 204·이후 404.
- 생성 제한: 사용자 h가 연속 4회 생성 → 201, 201, 201, 429 (`Retry-After: 53`). (E2E 러너의 "4번째" 요청은 TMDB 대조 시간 때문에 60초가 지나 201이었다.)
- 생성 지표 (Web facts → AI generate 직접 20회): 20/20 성공, 사실 10개, 생성 평균 1.88초(1.67~2.27). 실제 Game 생성 6세트 2.91~3.98초, AI 로그 30회 모두 `outcome=ok`, 입력 2,304~2,394 / 출력 403~432 토큰.

## R1-11. 실제 취향 분석 검증 (`:3000/api/ai/taste`, 실제 Bedrock)

테스트 계정: 신규 h(넷플릭스·액션, 장르가 고르게 분산된 6편 기록), 기존 g(코미디 선호, 범죄 6편 기록 추가). 기록 추가는 공개 API(`PUT /api/me/watched/{id}`)로만 했다.

| 사례 | 결과 | 서버가 허용한 해석 / 모델 선택 → 문장 |
|---|---|---|
| d 2025년 (0편) | 409 `NO_WATCH_HISTORY` | 모델·조회 없음 |
| d 전체 (4편) | 200 | 없음(적은 표본) → 사실 문장 + "아직 기록이 적어서…" |
| d 2026년 (4편) | 200 | 같음 |
| e 전체 (6편, 선호 애니메이션) | 200 | concentration(드라마), difference(애니메이션) / difference → "설정한 선호 장르는 애니메이션이지만, 실제 기록에서는 드라마 장르를 더 많이 봤어요." |
| g 전체 (범죄 6/6, 선호 코미디) | 200 | concentration(범죄), difference(코미디) / concentration → "특히 범죄 장르 작품을 자주 보는 편이에요." |
| g 2026년 | 200 | 같음 |
| h 전체 (12개 장르, 최다 2/6) | 200 | diversity / 모델이 none 선택 → 사실 문장만 (정상) |
| h 오래된 revision | 409 `REPORT_CHANGED` | 모델·조회 없음 |

- 해석 허용 여부는 리포트만으로 독립 재계산해 대조했다. 모든 문장의 수치·장르·인물이 리포트와 일치했다.
- 추천 18편: 사용자 본인 공개 API 기준 미관람, 투표 100 이상, 포스터 있음 — 문제 0. 사용자별 추천·요약은 각자의 리포트만 반영.
- 지표: 모델 1회, Web 조회 4회(리포트 2·후보 2), 입력 2,394~3,424 / 출력 39~81 토큰(FGL-10-B 74~101), 0.70~1.58초.

## R1-12. 키노 회귀

LIVE 11개 사례(인사, 일반·내 OTT·다른 OTT·미관람 추천, 감독·OTT 사실 질문, 개봉 예정, 없는 영화, 사용자 e 2건): 11/11 정상 SSE, 카드 18장 공개 API 대조 문제 0, other_ott 카드 1장 포함. 응답 중지·동시 실행 제한은 자동 테스트(test_sse, test_limits)로만 확인했다.

## R1-13. 성능과 외부 호출

| 항목 | FGL-10-B | R1 |
|---|---|---|
| Web facts | 첫 1.02~2.08초 / 캐시 0.31~0.99초 | 20회 0.30~2.16초 (평균 0.82, 캐시 혼재) |
| Web facts TMDB 호출 상한 (요청당) | discover 2 + 상세 14 | discover 2 + 상세 14 + 제목 검색 ≤14(목록 캐시) + 동명 영화 상세 ≤6(상세 캐시) |
| AI generate | 평균 1.7초 | 평균 1.88초 |
| Game 생성 전체 | 2.42~4.66초 | 2.91~3.98초 (Game 5초 사실 조회 제한 안) |
| 취향 분석 출력 토큰 | 74~101 | 39~81 |

## R1-14. Docker 및 DB 보존

```text
compose 프로젝트 foglio만 사용 (실측 중 AWS 읽기 전용·메일 mock override, 저장소 밖)
build web ai game frontend → Built · live/ready 200 (8000·8001·8002) · frontend /health/ready 200
id -u: web·ai·game 10001, frontend 1000 · alembic 0001 (head) · integrity ok, fk 0
장르 19, OTT 8, 국내 매핑 7 동일 · :3000 /internal/quiz/*, /api/ai/internal/* → 404
```

- 작업 전 스냅샷은 FGL-10-B 종료 시점과 같았다. 재빌드 직후 DB-IDENTICAL.
- 최종 변경은 모두 테스트 계정 데이터다: users 16→17(h), sessions 21→22, user_providers/user_genres +1(h 온보딩), user_movie_records 11→23(g·h 각 6편), movies 11→19·movie_genres·people·movie_credits 증가(관람 등록 시 영화 스냅샷).
- 기존 사용자의 관람 기록: g·h를 뺀 11행의 해시가 작업 전 스냅샷(`db961f094c88d7b3`)과 같다.
- 로그 검사 (web·ai·game·frontend 99KB, 개수만): 세션 쿠키 4종, 테스트 비밀번호 2종, 내부 토큰 3종, TMDB 토큰, 이메일, 질문·해석 문장, fact·candidate ID 모두 0건.
- 다른 compose 프로젝트·볼륨은 건드리지 않았다. 마지막에 표준 compose로 다시 기동했다 (R1-18).

## R1-15. A 담당자 전달 사항

- **Game 변경 (리뷰 요청, 별도 커밋)**: `services/game/app/schemas.py`(Fact에 `release_year` 필수, `credit_clue`), `services/game/app/quiz.py`(질문 템플릿 4종에 연도·단서, release_year 단서 필수 검사), 테스트 5개. 공개 API·JSON 구조 변경 없음.
- 퀴즈 화면 문구가 바뀐다: `영화 "듄"(2021)의 감독은…`, `드니 빌뇌브 감독 연출 영화 "듄"의 원본 개봉일 기준 개봉 연도는…`. 화면 줄바꿈만 확인 부탁 (가장 긴 실측 질문 약 70자).
- PR #31(Game Origin/CSRF)과 이 브랜치는 같은 파일을 다르게 고친다 (`app/api/quiz.py` vs `app/quiz.py`·`schemas.py`). 둘 중 먼저 병합된 쪽 기준으로 다른 쪽을 일반 merge해야 하며, 텍스트 충돌은 확인하지 않았다.
- 취향 분석: 공개 응답 구조 그대로. summary 문장이 모두 서버 템플릿이 되었고, 해석 문장은 없을 수 있다.

## R1-16. Notion 반영 필요 사항 (직접 수정하지 않음)

| 문서 | 반영 내용 |
|---|---|
| 03 API 상세 설계 | 7절: 해석 4유형·임계값, 서버 템플릿 문장. 9절: 공개 질문에 원본 개봉 연도/인물 단서. 11.1절: Fact `release_year`·`credit_clue`, 상세 R5 재검증, 제목 검색 |
| 06 키노 AI 설계 | 8절: 모델은 해석 유형만 선택(taste-v2). 9절: 이름 없는 크레딧 포함 판정, 동명 영화 처리와 보장 범위, 실측 30문항 |
| 07 개발 규칙 | FGL-10-B-R1 완료, Codex 재검수 대기 |
| 08 테스트·운영 | 반복 테스트 결과, events fixture, 퀴즈 facts TMDB 호출 상한 |
| 개발 업데이트 | R1-15 A 전달 (Game 템플릿 변경, PR #31과 병합 순서) |

## R1-17. 미완료 및 미검증

- 브라우저 E2E (퀴즈 화면 새 문구 표시, 리포트 분석 화면) 미실행.
- PR #31 병합 후 통합 검증 미실행 (아직 main 미병합).
- 동명 영화 보장은 TMDB 제목 검색 1페이지 범위. 다른 표기의 제목(띄어쓰기·부제 차이)은 같은 제목으로 보지 않는다.
- 모델이 허용된 해석을 고르지 않는 경우가 있다 (h: diversity 허용, none 선택). 이 경우 사실 문장만 나가며 정상으로 본다.
- 응답 중지·동시 실행 제한·분석 도중 revision 변경·Bedrock 장애는 자동 테스트로만 검증했다.
- 사실 조회 시간의 순수 첫 요청(캐시 0) 값은 이번에 따로 재지 않았다 (20회 범위 0.30~2.16초).

## R1-18. 커밋 및 push

| 커밋 | 내용 |
|---|---|
| `eee97ec` | Merge remote-tracking branch 'origin/main' (main `1676af8` 통합) |
| `f30ad1c` | fix(web): harden quiz credit and quality validation (FGL-10) — Web quiz facts, AI quiz Fact 계약, AI 테스트 events fixture |
| `b6e626c` | fix(game): disambiguate quiz movie identities (FGL-10) — A 검수 대상 |
| `2150b07` | fix(ai): ground taste interpretations in verified statistics (FGL-10) |
| (이 문서) | docs(evidence): record FGL-10-B R1 verification results |

- 내부 Fact 계약이 Web·AI(`f30ad1c`)와 Game(`b6e626c`)에 걸쳐 있어 두 커밋은 함께 배포해야 한다. 각 커밋 단독으로 각 서비스 테스트는 통과한다.
- push 전 `git fetch`: origin/main `1676af8` 그대로 (추가 통합 불필요). `git diff --check` 통과, 비밀값은 커밋에 없음 (`.env`는 git 무시).
- push: `git push origin feat/FGL-10-taste-quiz` (일반 push). PR 생성, main 병합, force push 없음.
- 실측 후 `foglio` 프로젝트를 표준 compose로 다시 기동했다: 4개 서비스 healthy, ai AWS 마운트 없음, web `MOCK_MAIL_DIR` 비어 있음.
