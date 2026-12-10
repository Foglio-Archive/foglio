# FGL-04-A-R1 인증 화면 실제 API 연결 증적

- 작업일: 2026-12-10
- 브랜치: `feat/FGL-04-auth-api` (기준: `main` `9a4a884`, FGL-03~06-B 병합 이후)
- 작업 환경: macOS, Apple 칩(arm64), Docker로 frontend, web, ai, game 4개 컨테이너를 함께 띄워 확인했다.
- 범위: 노션 10 UPD-001의 A 담당 체크리스트. 화면 구성은 [FGL-04](FGL-04.md) 그대로 두고, mock 대신 Web 인증 API를 부르도록 바꿨다.

## 1. 변경 내용

| 경로 | 내용 |
|---|---|
| `frontend/lib/types/auth.ts` | `User.id`를 number에서 UUID string으로 바꿨다 |
| `frontend/lib/api/client.ts` | 같은 출처 `/api/...` 호출 공통 함수. 204는 본문을 읽지 않고, 오류 본문의 `code`, `fields`, `request_id`와 `Retry-After`, `X-Request-ID` 헤더를 `ApiError`에 담는다. 응답은 `no-store`로 받는다 |
| `frontend/lib/api/errors.ts` | `ApiError`에 `fields`, `requestId`, `retryAfter`를 더했다. 서버에 닿지 못하면 `NETWORK_ERROR`(상태 0) |
| `frontend/lib/api/auth.ts` | OTP 발송, 확인, 가입, 로그인, 로그아웃, `/api/me`, 초기 설정 완료 7개 함수 |
| `frontend/lib/api/mock/auth.ts` | 삭제. 인증 화면은 더 이상 mock을 쓰지 않는다. 홈, 상세 등 다른 화면의 mock은 그대로다 |
| `frontend/lib/auth/useCooldown.ts` | 429 `Retry-After` 동안 버튼을 잠그는 타이머. 값이 없으면 60초 |
| `frontend/components/auth/LoginForm.tsx` | 401은 계정 존재 여부가 드러나지 않게 한 문구로 보여 준다. 429는 남은 초를 버튼에 표시하고 잠근다. 503과 연결 실패는 재시도 안내, 403은 새로고침 안내. 입력값은 지우지 않는다 |
| `frontend/components/auth/RegisterForm.tsx` | 발송 429는 재전송 버튼을 `Retry-After`만큼 잠근다. 발송 실패는 인증 대기 상태로 넘기지 않는다. 410과 proof 오류는 코드와 proof를 지우고 다시 받게 한다. `EMAIL_IN_USE`는 이메일 칸, `VALIDATION_ERROR`의 `fields`는 해당 칸에 보여 준다 |
| `frontend/components/auth/OnboardingFlow.tsx` | 들어올 때 `/api/me`로 확인해 로그인 전이면 `/login`, 이미 마쳤으면 `/`로 보낸다. 저장 중 401은 로그인으로, `ONBOARDING_ALREADY_COMPLETED`는 서버 상태를 다시 읽고 홈으로 보낸다 |
| `frontend/next.config.ts` | 로컬 rewrites. `/api/ai`, `/api/game`, `/api/health`와 Web 공개 경로(`auth`, `me`, `catalog`, `movies`, `home`, `people`)만 연결한다. `/internal`, `/metrics`는 연결하지 않는다 |
| `frontend/Dockerfile` | `output: "standalone"`은 rewrites 목적지를 빌드할 때 굳히므로, builder 단계에서 `WEB_INTERNAL_URL` 등을 build arg(기본값 compose 서비스 이름)로 받는다. 서버 내부 주소라 `NEXT_PUBLIC_`로 만들지 않았다 |

## 2. 실행한 검증

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm run build
cd ..
MOCK_MAIL_DIR=/data/mail docker compose -p fgl04a up --build -d --wait
```

| 확인 | 결과 |
|---|---|
| `npm run lint` | ESLint 문제 없음 |
| `npm run typecheck` | 통과 |
| `npm run build` | 통과 |
| `docker compose up --build -d --wait` | 4개 컨테이너 모두 healthy |
| health | `:3000/health/live`, `:3000/health/ready`, `:8000/api/health/live`, `:8000/api/health/ready`, `:8001/api/health/ready`, `:8002/api/health/ready`, `:3000/api/health/ready`(rewrites 경유) 모두 200 |
| 차단 경로 | `:3000/internal/auth/validate`, `:3000/metrics`, `:3000/api/internal/x` 모두 404 |

### 2-1. API 흐름 (curl, `:3000` rewrites 경유)

| 확인 | 결과 |
|---|---|
| Origin 없이 OTP 발송 | 403 `CSRF_REJECTED` |
| OTP 발송 | 200, `expires_in` 300, `resend_after` 60 |
| 60초 안에 재발송 | 429 `OTP_RESEND_LIMIT`, `Retry-After: 60`, `X-Request-ID` 전달됨 |
| 틀린 코드 | 422 `OTP_INVALID` |
| 맞는 코드(mock 메일 파일에서 읽음) | 200, `email_proof` 발급 |
| 가입 | 201, `Set-Cookie: foglio_session`(HttpOnly, Max-Age=86400, Path=/, SameSite=lax), 응답 `id`는 UUID 문자열 |
| `/api/me` | 200, `Cache-Control: no-store` |
| 초기 설정 완료, 같은 값으로 다시 | 둘 다 200 |
| 다른 값으로 다시 | 409 `ONBOARDING_ALREADY_COMPLETED` |
| 로그아웃 | 204, 이후 `/api/me` 401 |
| 틀린 비밀번호 | 401 `INVALID_CREDENTIALS` |
| 맞는 비밀번호 | 200 |

### 2-2. 화면 흐름 (Playwright로 실행)

| 확인 | 결과 |
|---|---|
| 가입 화면에서 인증 요청 | 재전송 버튼이 `재전송 59초`로 잠기고 남은 시간 04:59 표시 |
| 틀린 인증번호 | "인증번호가 맞지 않아요." |
| 맞는 인증번호 후 가입 | `/onboarding`으로 이동(자동 로그인) |
| OTT, 장르 고르고 완료 | `/`로 이동, `/api/me`의 `onboarding_completed` true |
| 완료한 계정으로 `/onboarding` 다시 열기 | `/`로 돌아감 |
| 로그아웃 후 `/onboarding` 열기 | `/login`으로 돌아감 |
| 쿠키를 JS에서 읽기 | `document.cookie`에 `foglio_session` 없음(HttpOnly) |
| 틀린 비밀번호 5회 | 매번 "이메일 또는 비밀번호를 확인해 주세요." |
| 6번째 시도 | 429, "로그인 시도가 너무 많아요..."와 버튼 `46초 뒤 다시 시도` 잠금. 이메일 입력값 유지 |
| 잠금이 끝난 뒤 맞는 비밀번호 | `/`로 이동, `/api/me` 200 |
| 인증 요청 뒤 이메일 바꾸기 | 인증번호 칸이 다시 잠기고 버튼이 `인증 요청`으로 돌아감 |
| Web 컨테이너를 멈추고 인증 요청 | "인증번호를 보내지 못했어요..."를 보여 주고 인증 대기 상태로 넘어가지 않음. 이메일 입력값 유지 |
| 같은 인증에 오답 6회 | 5회까지 "맞지 않아요", 6번째는 410으로 "만료됐어요..."를 보여 주고 입력한 코드를 지움 |
| 브라우저 콘솔 | 위 시나리오에서 일부러 만든 401, 422, 429 응답 기록과 CSS preload 경고 말고는 없음 |

## 3. 확인하지 못한 것

- Amazon SES 실제 발송과 그 실패(503 `UPSTREAM_UNAVAILABLE`). 로컬은 mock 메일이라 Web 컨테이너를 멈춰 연결 실패로 대신 확인했다.
- 선행 0이 있는 실제 인증번호. 코드는 숫자가 아니라 6자리 문자열로 다루지만, 발급 번호를 고를 수 없어 실측하지 못했다.
- 로그아웃 버튼 화면. 노션 01 기준 로그아웃은 개인 설정(WF-09) 아래에 있고 그 화면은 아직 임시 본문이다. API 호출(`logout()`)과 쿠키 삭제만 확인했다.
- 로그아웃할 때 키노 대화 초기화. 키노 화면이 아직 없다.
- SSR에서 Web을 직접 부르는 경로. 이번 화면은 모두 브라우저에서 같은 출처 `/api`를 부른다.
