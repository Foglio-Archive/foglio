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

### 2-3. 추가 확인

| 확인 | 방법 | 결과 |
|---|---|---|
| SES 발송 실패 | `MAIL_PROVIDER=ses`, `SES_FROM_EMAIL=noreply@foglio.invalid`로 Web을 띄우고 AWS 자격 증명은 주지 않음 | API 503 `UPSTREAM_UNAVAILABLE`, Web 로그 `ses send failed: NoCredentialsError`. 가입 화면은 "인증번호를 보내지 못했어요..."를 보여 주고 인증 대기 상태로 넘어가지 않음. 실제 메일은 나가지 않음 |
| 선행 0 인증번호 | mock 메일로 0으로 시작하는 번호가 나올 때까지 발송(11번째) | 문자열로 보내면 200, 같은 값을 숫자로 보내면 422. 가입 화면에서 `012345`를 입력하면 요청 본문의 `code`가 문자열 `"012345"` 그대로 나감 |
| 세션 만료 | 로그인 후 로컬 테스트 DB의 해당 사용자 `sessions.expires_at`을 과거로 바꿈 | `/api/me` 401 `AUTH_REQUIRED`, `/onboarding`에 들어가면 `/login`으로 이동 |

## 3. WF-09 개인 설정 화면

로그아웃 버튼이 개인 설정 아래에 있어 이 화면을 Figma `5:890` 기준으로 만들었다.

| 경로 | 내용 |
|---|---|
| `frontend/app/(main)/mypage/settings/page.tsx` | 임시 본문을 실제 화면으로 바꿨다 |
| `frontend/components/settings/SettingsView.tsx` | `/api/me`, `/api/me/settings`로 불러오고 닉네임, 내 OTT 8종, 선호 장르 19종을 초안으로 고친 뒤 `PUT /api/me/settings` 한 번으로 저장한다. 변경이 없거나 저장 중이면 저장 버튼을 잠근다. 저장 성공은 토스트, 실패는 초안을 그대로 둔다. 저장하지 않은 변경이 있으면 링크 이동, 새로고침, 로그아웃 전에 확인 창을 띄운다. 로그아웃은 확인 창을 거쳐 `/login`으로 보낸다 |
| `frontend/components/settings/Settings.module.css` | 1024px 이상은 Figma 1920 기준 치수, 그 아래는 한 열 배치 |
| `frontend/lib/api/settings.ts` | `GET`, `PUT /api/me/settings` |
| `frontend/components/layout/MypageSidebar.tsx` | 고정 문구 "영화기록자" 대신 `/api/me`의 닉네임을 보여 주고, 설정을 저장하면 바로 바뀐다 |

1920x1080 화면에서 Figma와 위치를 쟀다(왼쪽 x, 위쪽 y, px).

| 요소 | Figma | 구현 |
|---|---|---|
| 제목 "개인 설정" | 569.77, 152.93 | 569.76, 152.93 |
| 프로필 이미지 | 569.77, 326.95 | 569.76, 326.94 |
| 프로필 이미지 변경 버튼 | 696.33, 342.77 | 696.31, 342.75 |
| 닉네임 입력 | 569.77, 492.54 | 569.76, 492.52 |
| 이메일 입력 | 1086.56, 492.54 | 1086.55, 492.52 |
| OTT 첫 줄, 둘째 줄 | 570, 646 / 701 | 569.76, 645.97 / 700.96 |
| 장르 첫 칩 | 570, 831 | 569.76, 830.95 |
| 로그아웃, 변경사항 저장 | 569.77, 997 / 1371.33, 997 | 569.76, 996.92 / 1371.31, 996.92 |

| 화면 확인 (Playwright로 실행) | 결과 |
|---|---|
| 첫 진입 | 저장된 닉네임, 이메일(읽기 전용), 가입일(KST), OTT, 장르가 채워지고 저장 버튼은 잠김 |
| 닉네임, OTT, 장르 변경 후 저장 | 토스트 "변경사항을 저장했어요.", 저장 버튼 다시 잠김, `/api/me`와 `/api/me/settings`에 반영, 사이드바 닉네임 즉시 변경 |
| 변경 후 사이드바 "나의 아카이브" 클릭 | 이동하지 않고 "변경사항이 저장되지 않았습니다. 이동하시겠어요?" 확인 창. 취소하면 그대로 남음 |
| 변경 후 로그아웃 | "...로그아웃하시겠어요?" 확인 창, 로그아웃하면 `/login`, `/api/me` 401 |
| 변경 없이 로그아웃 | "로그아웃하시겠어요?" 확인 창, 로그아웃하면 `/login`, `/api/me` 401 |
| 로그아웃 상태로 `/mypage/settings` | `/login`으로 이동 |

Figma에 정해지지 않은 부분은 다음처럼 맞췄다.

- 버튼 글자: Figma는 왼쪽 정렬이지만 다른 화면 버튼처럼 가운데에 뒀다.
- "내 OTT" 제목: Figma에서 칩과 3.88px 겹쳐 줄 높이만 30px로 줄였다. 제목과 칩의 위치는 그대로다.
- 아마존 프라임 비디오: Figma는 이 화면에만 글자로 적혀 있어, 초기 설정 칩과 같은 `prime_video.png` 로고를 썼다.
- "텔레비전 영화": 136px 칩에서 잘려 오른쪽 안쪽 여백만 8px로 줄였다.
- 호버, 포커스 테두리와 저장 중 잠금을 더했다.

## 4. 확인하지 못한 것

- 실제 SES 발송. 검증된 발신 주소와 AWS 자격 증명이 있어야 하는데, SES 설정은 B 담당이고 AWS 리소스를 만드는 일이라 따로 승인이 필요하다. 실패 경로는 위 2-3처럼 실제 SES 클라이언트로 확인했다.
- 프로필 이미지 8종 선택. 명세는 기본 이미지 8종 중 하나를 고르게 하지만 Figma와 저장소에 이미지가 아직 없어, 버튼을 잠가 두고 안내 문구만 달았다.
- 로그아웃할 때 키노 대화 초기화. 키노 화면이 아직 없어 지울 대화 상태가 없다.
- SSR에서 Web을 직접 부르는 경로. 이번 화면은 모두 브라우저에서 같은 출처 `/api`를 부른다.
- 상준과 함께 하는 E2E. 위 결과는 병합된 B의 실제 API로 혼자 확인한 것이다.
