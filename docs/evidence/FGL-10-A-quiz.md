---
audience: external
---
# FGL-10-A 퀴즈 화면 구현과 검증

## 1. 구현 범위와 계약

2026-12-10 기준, 헤더의 "게임" 메뉴가 연결된 `/quiz`에 시작 화면, 한 문제씩 진행하는 퀴즈, 제출 피드백, 최종 결과를 구현했다. 노션은 읽기 전용으로 확인했고 Figma 원본은 변경하지 않았다.

기준은 [03. API 상세 설계 9절](https://www.notion.so/431830794ccf8152b4a7fd60993451bb)이다. 공통 오류와 생성 제한은 같은 문서의 1절과 11절을 따랐다. [화면 계약](../contracts/FGL-10-A-quiz.md)에 요청 경로와 DTO를 정리했다.

| DTO | 사용 필드 |
| --- | --- |
| QuizSession | session_id, expires_at, questions |
| PublicQuestion | id, number, category, text, options[{id,text}] |
| 답안 요청 | question_id, selected_option_id |
| AnswerFeedback | question_id, selected_option_id, correct_option_id, is_correct, explanation, next_question_number, completed |
| QuizResult | score, total, title, review |
| review 항목 | question(PublicQuestion), selected_option_id, correct_option_id, explanation, related_movie_id |
| Genre | id, name |

생성 응답에는 정답과 해설을 넣지 않는다. 제출은 현재 문항만 허용하고, 다음 문항은 `next_question_number`로 결정한다. 점수와 칭호는 서버 결과를 그대로 표시한다. 결과의 다섯 행을 펼치면 문제, 내 선택, 정답과 해설을 볼 수 있다. `related_movie_id`는 타입에 보존하며 현재 화면에서는 사용하지 않는다.

409 ALREADY_ANSWERED와 QUIZ_OUT_OF_ORDER는 새 게임을 안내한다. QUIZ_NOT_COMPLETE는 결과 오류를 표시하고 새 게임으로 복구한다. 410과 로컬 만료 시각은 만료 안내를 표시한다. 429는 `Retry-After` 동안 생성을 막고, 헤더가 없으면 60초를 기다린다. 503은 입력과 피드백을 보존한 채 실패한 단계만 재시도한다.

## 2. 변경 파일

| 파일 | 역할 |
| --- | --- |
| frontend/app/(main)/quiz/page.tsx | 기존 자리표시자를 퀴즈 화면으로 교체 |
| frontend/components/quiz/QuizView.tsx | 시작, 선택, 피드백, 결과와 접근성 |
| frontend/components/quiz/Quiz.module.css | Figma 치수와 모바일 배치 |
| frontend/components/quiz/useQuiz.ts | 세션, 순차 제출, 재시도, 만료 관리 |
| frontend/components/quiz/useQuizNavigation.ts | 이동 확인과 세션 폐기 |
| frontend/lib/types/quiz.ts | 공개 DTO |
| frontend/lib/api/quiz.ts | 기존 apiRequest를 사용하는 요청 함수 |
| frontend/lib/api/client.ts | 페이지 종료 시 DELETE를 위한 keepalive 옵션 |
| frontend/lib/api/mock/quiz.ts | 서버 메모리에 정답을 보관하는 모의 응답 |
| frontend/app/api/quiz-mock/[...path]/route.ts | 명시적 스위치로 제한한 모의 HTTP 경로 |
| docs/evidence/FGL-10-A-quiz/verify.cjs | Playwright 검증 시나리오 |

링크 이동은 확인 후 DELETE 204를 받은 다음 진행한다. 취소하면 현재 게임을 유지한다. DELETE 실패 시에도 게임을 유지하고 다시 이동할 수 있다. 뒤로 가기는 Navigation API와 해당 API가 없는 환경의 보호 항목으로 처리한다. 새로고침과 탭 종료는 기본 확인창을 사용하고, 실제 페이지 종료 시 keepalive DELETE를 보낸다. 브라우저 강제 종료나 연결 단절 시 전송 보장은 없으므로 서버 TTL도 필요하다.

KINO 버튼에는 종료 처리를 연결하지 않았다. 현재 브랜치의 KINO는 패널이 없는 기존 실행 버튼이므로 두 번 클릭한 뒤 문항과 세션 유지 여부를 검증했다. 실제 채팅 패널의 열기와 닫기는 패널 구현이 합쳐진 뒤 통합 검증이 필요하다.

## 3. 실행 명령과 결과

모든 화면 검증은 프로덕션 빌드에서 Playwright로 실행했다. 화면 크기는 1920x1080과 390x844이다.

```bash
npm --prefix frontend ci --cache /tmp/foglio-quiz-npm-cache
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
cp -R frontend/public frontend/.next/standalone/public
cp -R frontend/.next/static frontend/.next/standalone/.next/static
PORT=3113 HOSTNAME=127.0.0.1 node frontend/.next/standalone/server.js
```

| 실행 | 실제 결과 |
| --- | --- |
| 잠금 파일 기준 의존성 설치 | 355개 설치, 취약점 0건, 기존 ESLint peer dependency 경고 |
| lint | 종료 코드 0 |
| typecheck | 라우트 타입 생성 및 타입 검사, 종료 코드 0 |
| build | 컴파일과 정적 페이지 52개 생성 완료, 종료 코드 0 |
| standalone 서버 | 포트 3113에서 준비 완료 |
| Playwright 기본 시나리오 | 29개 통과, 모의 API 요청 110건, 페이지 예외 0건 |
| 추가 검증 | 장시간 생성, DELETE 실패 후 재시도, 실제 확인창 취소와 확정, Navigation API 없는 뒤로 가기, 생성 중 이동 뒤 늦은 세션 폐기, 로컬 시각 만료 모두 통과 |
| git diff --check | 종료 코드 0 |

[`verify.cjs`](FGL-10-A-quiz/verify.cjs)의 시나리오를 Playwright로 실행했다. 단독 실행 환경에는 `playwright` 패키지와 Chrome이 필요하다. 브라우저를 직접 시작하는 명령은 실행 제한으로 끝나지 않아, 이미 연결된 Playwright에서 같은 시나리오를 실행했다. 반복 실행에서는 확인 응답을 제어했고 실제 기본 확인창도 별도로 취소와 확정을 검증했다.

```bash
QUIZ_BASE_URL=http://localhost:3113 node docs/evidence/FGL-10-A-quiz/verify.cjs
```

기본 시나리오는 두 해상도에서 전체와 SF 장르를 각각 완주했다. 각 게임에서 답안 다섯 개를 순서대로 전송했고, 4/5 점수와 "시네마 마니아" 칭호, 해설 다섯 개를 확인했다. 키보드 Tab과 방향키 선택, 포커스 표시, 제출 전후 비활성 상태, 긴 문제와 보기의 가로 넘침도 검증했다. [기본 검증 결과](FGL-10-A-quiz/verification.json)에 시나리오별 결과를 기록했다.

409 세 코드, 410, 429, 생성과 제출 및 결과 단계의 503을 검증했다. 이동 취소 시 DELETE가 없고, 확정 시 DELETE 204가 발생했다. 새로고침 후에는 새 게임 안내를 표시하고 기존 세션 조회가 410인 것으로 폐기를 확인했다.

## 4. Figma 비교와 화면 증적

파일 키는 `aCdW6BTstsfCW85hW64BpY`이다. 페이지 "02 Wireframes"의 "04 영화 퀴즈"에서 다음 프레임을 확인했다. WF-10과 WF-11 대신 실제 퀴즈 프레임인 WF-08 계열을 사용했다.

| 화면 | 프레임 | 비교 이미지 |
| --- | --- | --- |
| 시작 | 5:797, WF-08 | [원본과 구현](FGL-10-A-quiz/compare-start.jpg) |
| 문제 | 5:826, WF-08B | [원본과 구현](FGL-10-A-quiz/compare-question.jpg) |
| 결과 | 5:862, WF-08C | [원본과 구현](FGL-10-A-quiz/compare-result.jpg) |

비교 이미지 왼쪽은 Figma, 오른쪽은 구현 화면이다. 원본은 각각 1920x1080이고 비교 이미지는 3840x1080이다. 본문 카드의 위치와 크기는 x=517, y=310, width=886, height=626이며, 주요 버튼은 x=1091, y=838, width=264, height=58이다. 종이색 배경, 버건디 선택지, 제목 크기, 진행 막대와 결과 행 간격을 맞췄다.

원본의 가운데점 나열은 슬래시로 바꿨다. 결과에는 해설을 펼칠 수 있다는 안내를 추가했다. 예시 오답 위치는 실제 제출값에 따라 달라진다. 피드백, 긴 문장과 펼친 해설은 고정 높이를 넘으면 카드가 늘어난다. 모바일에서는 KINO 버튼을 48px로 줄이고 오른쪽 아래 16px에 배치해 제출 영역과 겹치지 않게 했다.

| 증적 | 파일 |
| --- | --- |
| 모바일 시작, 문제, 피드백, 결과 | [시작](FGL-10-A-quiz/mobile-start.jpg), [문제](FGL-10-A-quiz/mobile-question.jpg), [피드백](FGL-10-A-quiz/mobile-feedback.jpg), [결과](FGL-10-A-quiz/mobile-result.jpg) |
| 장르 모드 결과 | [데스크톱](FGL-10-A-quiz/desktop-result-genre.jpg), [모바일](FGL-10-A-quiz/mobile-result-genre.jpg) |
| 생성 대기와 종료 실패 | [생성 중](FGL-10-A-quiz/desktop-generating.jpg), [종료 실패](FGL-10-A-quiz/desktop-delete-retry.jpg) |
| 오류 예시 | [409](FGL-10-A-quiz/desktop-error-ALREADY_ANSWERED.jpg), [410](FGL-10-A-quiz/mobile-error-410.jpg), [429](FGL-10-A-quiz/mobile-error-429.jpg), [503](FGL-10-A-quiz/mobile-error-503.jpg) |
| 긴 문장과 로컬 만료 | [모바일 긴 문장](FGL-10-A-quiz/mobile-long-text.jpg), [로컬 만료](FGL-10-A-quiz/desktop-local-expiry.jpg) |

## 5. 모의 검증과 실제 연동의 차이

`/quiz?quiz_mock=1`에서만 `/api/quiz-mock/`를 사용한다. 모의 HTTP 경로에도 스위치가 없으면 404를 반환한다. 일반 `/quiz`에서는 `/api/catalog/genres`와 `/api/game/quiz/sessions`를 사용하며, 요청 가로채기로 실제 경로 선택을 확인했다.

모의 응답은 고정된 문제와 해설을 사용한다. 장르 ID 전달은 검증하지만 장르별 문제 생성 품질, 외부 서비스 장애 감지, 실제 사용자 인증과 서버의 분당 생성 횟수 제한은 검증하지 않는다. 429는 오류 응답과 Retry-After를 주입해 화면 동작을 검증했다. 모의 세션은 임시 메모리에 보관하고 30분 TTL과 최대 100개 제한을 둔다.

`quiz_mock_state`는 스위치가 켜진 경우에만 적용된다. 지원값은 `slow`, `long`, `503`, `429`, `410`, `ALREADY_ANSWERED`, `QUIZ_OUT_OF_ORDER`, `QUIZ_NOT_COMPLETE`, `answer503`, `result503`이다.

실제 Game 서버의 `/api/health/ready`는 200을 반환했다. 당시 `/openapi.json`에는 live와 ready 경로만 있어 실제 퀴즈 요청은 실행하지 않았다. 서버 구현 반영 후 쿠키 인증, 실제 DTO, 세션 TTL, 장르별 생성과 장애 복구를 통합 검증해야 한다. Docker 통합 재빌드는 이번 프론트엔드 작업에서 실행하지 않았다.

## 6. 전달 상태

`feat/FGL-10-quiz-ui`에서 작업했다. 원격 push와 PR 생성은 하지 않았다. 공개 Game API와 모의 경로를 분리했고 내부 서비스 주소나 비밀값을 클라이언트에 추가하지 않았다.
