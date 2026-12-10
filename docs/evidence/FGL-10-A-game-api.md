# FGL-10-A Game API 구현 증적

## 1. 구현 범위

2026-12-10 기준으로 Game 서비스에 퀴즈 생성, 답안 제출, 결과 조회, 삭제를 구현했다. 노션 03의 9, 11.1, 14장과 노션 06의 퀴즈 설계를 읽고 공개 계약을 적용했다. Web과 AI의 코드는 변경하지 않았다.

| Method | 경로 | 성공 응답 |
| --- | --- | --- |
| POST | `/api/game/quiz/sessions` | 201 QuizSession, 문제 5개와 보기 각 4개 |
| POST | `/api/game/quiz/sessions/{session_id}/answers` | 200 AnswerFeedback |
| GET | `/api/game/quiz/sessions/{session_id}/result` | 200 QuizResult, 점수와 칭호 및 해설 5개 |
| DELETE | `/api/game/quiz/sessions/{session_id}` | 204, 본문 없음 |

## 2. 설계 결정

세션과 답안은 메모리 dict에 보관한다. TTL은 생성 완료부터 30분이며 답안을 제출해도 연장되지 않는다. 새 게임 생성에 성공하면 같은 사용자의 이전 세션을 폐기하고, 생성 실패 시 기존 게임은 유지한다. 만료된 세션에 접근하면 문제와 답안을 비우고 410 QUIZ_EXPIRED를 반환한다. 해당 사용자가 새 게임을 만들기 전까지 소유권과 만료 식별용 메타정보는 남는다. 단일 replica, 단일 worker가 전제이며 재시작 후 복구나 영구 기록은 제공하지 않는다.

인증은 매 요청마다 Web에 foglio_session 쿠키를 전달해 확인한다. 온보딩 미완료는 409, 타인 소유 세션은 만료 여부와 관계없이 404다. Web 장애는 503이며 인증을 건너뛰지 않는다. 사실 조회와 AI 생성에는 사용자 쿠키를 전달하지 않는다. AI가 중단돼도 인증 가능한 기존 게임의 채점과 결과 조회는 계속할 수 있다.

Web의 사실 후보와 AI 생성 결과를 비교한다. 정확히 5문항, 각 4개 보기, 서로 다른 후보, 정답 ID, 영화와 분류, 해설 일치 여부를 확인하고 질문과 사실의 중복을 거부한다. 제목 문제에는 Web이 검증한 고유 특징 title_clue가 필요하다. 질문 문장은 사실 분류에 맞는 서버 템플릿으로 만들고 선지 텍스트가 질문에 포함되면 거부한다. 정답 판정은 Web이 검증한 후보를 따른다. 원본 사실의 진위와 복수 정답 배제는 Web 구현에서도 보장해야 한다.

선지는 서버에서 섞으며 문제와 보기 ID는 새 UUID로 발급한다. 생성 응답은 별도 공개 모델로 직렬화하므로 정답, 해설, 내부 근거 ID가 노출되지 않는다. 답안의 멱등 검사와 저장은 같은 잠금 안에서 처리한다. 답 변경은 409 ALREADY_ANSWERED, 순서 위반은 409 QUIZ_OUT_OF_ORDER, 완료 전 결과 조회는 409 QUIZ_NOT_COMPLETE다.

사용자별 이동 구간 60초에 생성 시도 3회만 허용한다. 생성 실패도 횟수에 포함하며 네 번째 요청에는 429 RATE_LIMITED와 Retry-After를 반환한다. 일반 내부 호출은 5초, AI 생성과 최대 2회 재생성의 합산 상한은 90초다. 모든 업무 응답은 no-store이며 오류는 Web과 동일한 error/code/message/fields/request_id 구조다. 예외 원문이나 입력 비밀값은 응답에 포함하지 않는다.

## 3. 테스트 범위

모든 자동 테스트는 가짜 클라이언트 또는 메모리 HTTP 전송 계층을 사용하며 네트워크 요청이 없다.

| 대상 | 확인 내용 |
| --- | --- |
| 생성 | 201, 5문항과 각 4개 보기, UUID, 정답과 근거 비노출, 장르 전달, 입력 조합 검증 |
| 채점 | 순차 제출, 같은 답안 재전송, 변경 제출 409, 알 수 없는 보기와 문제 거부 |
| 결과 | 완료 전 409, 점수 0~5의 확정 칭호, 완료 후 해설 5개와 관련 영화 |
| 수명과 권한 | 30분 경계 410, 타인의 제출과 결과 및 삭제 404, 새 게임의 이전 세션 폐기 |
| 인증 | 쿠키 부재와 만료 401, 온보딩 409, 모든 경로의 Web 장애 503 |
| 생성 검증 | 1~2회 재생성 성공, 세 번째 실패 시 오류, 개수와 사실 및 보기 변조 거부 |
| 장애와 제한 | 생성 실패 시 기존 세션 유지, AI 장애 중 기존 채점 가능, 사용자별 3회/분과 경계 시각 |
| 삭제 | 204, 빈 본문, 재삭제 204 |
| 내부 클라이언트 | Web 전용 쿠키, 별도 서비스 비밀값, AI 개인 정보 미전송, 5초와 90초 설정 |
| 시간 초과 | 인증과 사실 및 생성 대기 중 실제 취소, 503 변환, 세션 미저장 |
| 오류 | 공통 형식과 request_id, 외부 오류 원문 비노출, 비어 있는 비밀값에서 호출 차단 |
| 헬스 | 외부 인증 없이 live와 ready 200 |

## 4. 실제 검증 결과

### 4-1. Python 3.12

임시 가상환경에 기존 고정 의존성과 런타임으로 이동한 httpx2를 설치했다. Game 서비스 디렉터리에서 아래 명령을 실행했다.

```bash
source /tmp/fgl10-game-venv/bin/activate
ruff check . && ruff format --check . && pytest -q
```

```text
All checks passed!
15 files already formatted
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 0.70s
```

### 4-2. Docker

루트에서 `docker compose up --build -d game`을 실행했다. 이미지 빌드는 성공했지만 기존 컨테이너가 127.0.0.1:8002를 사용하고 있어 시작에 실패했다. 기존 컨테이너는 유지하고 임시 Compose 파일로 Game 호스트 포트만 18002로 바꿨다. 저장소의 기본 포트는 그대로다.

`/tmp/fgl10-game-ports.yaml` 내용:

```yaml
services:
  game:
    ports: !override
      - "127.0.0.1:18002:8000"
```

```bash
docker compose -f compose.yaml -f /tmp/fgl10-game-ports.yaml up --build -d game
curl -sS -w '\nHTTP %{http_code}\n' http://127.0.0.1:18002/api/health/live
curl -sS -w '\nHTTP %{http_code}\n' http://127.0.0.1:18002/api/health/ready
docker compose -f compose.yaml -f /tmp/fgl10-game-ports.yaml exec -T game id -u
```

```text
live: {"status":"ok"}, HTTP 200
ready: {"status":"ok"}, HTTP 200
uid: 10001
```

## 5. B 확정과 구현이 필요한 부분

[내부 계약 제안](../contracts/FGL-10-game.md)에 헤더, 설정, DTO와 책임 경계를 적었다. 아래 항목은 **B 확정 전 제안**이며 합의된 운영 계약으로 간주하지 않는다.

- 헤더 기본값 X-Foglio-Game-Token, 교체 설정 GAME_INTERNAL_AUTH_HEADER.
- 서비스별 비밀값 GAME_WEB_INTERNAL_TOKEN과 GAME_AI_INTERNAL_TOKEN. 예시 환경 파일에는 빈 값만 추가했다.
- Web POST /internal/auth/validate의 user_id와 onboarding_completed 응답, GET /internal/quiz/facts의 검증된 정답과 오답 후보 및 title_clue.
- AI POST /internal/quiz/generate의 사실 기반 문제 생성 DTO, 내부 인증과 허용 경로 검증.

B의 세 내부 엔드포인트와 비밀값 전달이 준비돼야 실제 서비스 간 퀴즈 생성 검증이 가능하다. 현재 증적의 범위는 Game 구현, 네트워크 없는 테스트, Game 컨테이너 헬스다. Web과 AI를 연결한 실제 사용자 인증 및 모델 생성은 아직 실행하지 않았다.
