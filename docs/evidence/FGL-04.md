# FGL-04 로그인, 회원가입, 초기 설정 화면 증적

- 작업일: 2026-12-09
- 브랜치: `feat/FGL-04-auth-ui` (기준: `feat/FGL-02-common-ui` `a54c2fb`, PR #2 위에 쌓음)
- 작업 환경: macOS, Apple 칩(arm64), Docker 29.8.1. frontend 검증은 `node:24-alpine` 컨테이너에서 실행했다.
- 범위: 화면과 입력 검증만 만든다. 인증 API(Web 서비스)가 아직 없어 가짜 응답(mock)으로 흐름을 확인했다.

## 1. 변경 내용

| 경로 | 내용 |
|---|---|
| `frontend/app/(auth)/login`, `register`, `onboarding` | WF-01, WF-02, WF-03 화면. 임시 본문을 실제 화면으로 바꿨다 |
| `frontend/app/(auth)/layout.tsx` | 화면마다 배치가 달라 가운데 정렬을 빼고 각 화면에 맡겼다 |
| `frontend/components/auth/AuthSplitLayout.tsx` | 로그인, 회원가입 공통 좌우 분할 틀. 1024px 미만에서는 키 비주얼을 숨긴다 |
| `frontend/components/auth/LoginForm.tsx` | 입력 검증, 실패 문구, 비밀번호 표시와 숨김, 로그인 중 버튼 잠금 |
| `frontend/components/auth/RegisterForm.tsx` | 이메일 인증(6자리, 5분, 재전송 60초), 닉네임, 비밀번호 검증, 중복 이메일 처리 |
| `frontend/components/auth/OnboardingFlow.tsx` | OTT 8종, 장르 19종 선택. 두 단계 선택을 들고 있다가 완료할 때 한 번에 저장 |
| `frontend/components/ui/TextField.tsx` | 라벨, 입력칸, 오류 문구 묶음. 오류는 `aria-invalid`, `aria-describedby`로 연결 |
| `frontend/lib/auth/validation.ts` | 노션 03 API 설계 2-1의 입력 규칙 |
| `frontend/lib/types/auth.ts` | 노션 03 API 설계 2장의 DTO |
| `frontend/lib/design/providers.ts` | OTT 8종 코드와 표시 이름 |
| `frontend/lib/api/errors.ts` | 상태 코드와 오류 코드를 담는 `ApiError` |
| `frontend/lib/api/mock/auth.ts` | 브라우저 메모리에서 도는 가짜 인증 API. 실제 API가 붙으면 지운다 |
| `frontend/public/images/auth-hero.jpg` | WF-01 키 비주얼. Figma `Cinema hero / high resolution` 레이어를 2배(1774x2160)로 내보내 JPEG(품질 82, 496KB)로 바꿨다 |

mock 확인용 값은 `lib/api/mock/auth.ts` 맨 위 주석에 있다. 로그인 `demo@foglio.test` / `foglio1234`, 이미 가입된 이메일 `taken@foglio.test`, 인증번호 `123456`이다. 실제 계정이 아닌 가짜 값이다.

## 2. 실행한 검증

```bash
cd frontend
docker run --rm -v "$PWD":/app -v /app/node_modules -v /app/.next -w /app node:24-alpine \
  sh -c 'npm ci && npm run lint && npm run typecheck && npm run build'
cd ..
docker compose up --build -d
```

| 확인 | 결과 |
|---|---|
| `npm ci` | 종료 코드 0 |
| `npm run lint` | 종료 코드 0 |
| `npm run typecheck` | 종료 코드 0 |
| `npm run build` | 종료 코드 0, 30개 경로. `/login`, `/register`, `/onboarding`은 정적(○) |
| `docker compose up --build -d` | 종료 코드 0. `/login`, `/register`, `/onboarding`, `/images/auth-hero.jpg`, `/health/ready` 모두 HTTP 200 |

브라우저(1920x1080, 390x844)에서 확인한 흐름:

| 화면 | 확인한 동작 | 결과 |
|---|---|---|
| WF-01 | 빈 값 제출 | 이메일, 비밀번호 아래에 각각 안내 문구 |
| WF-01 | 틀린 비밀번호 | "이메일 또는 비밀번호를 확인해 주세요." (계정 유무와 같은 문구) |
| WF-01 | `demo@foglio.test` 로그인 | 초기 설정을 마친 계정이라 `/`로 이동 |
| WF-02 | 인증 요청 | 재전송 버튼이 60초 동안 잠기고, 인증번호 칸에 5분 타이머가 줄어든다 |
| WF-02 | 틀린 인증번호 `000000` | "인증번호가 맞지 않아요." |
| WF-02 | 인증번호 `123456` | "이메일 인증을 완료했어요.", 인증 버튼이 "인증 완료"로 바뀜 |
| WF-02 | 닉네임 " 김 ", 비밀번호 확인 불일치 | 닉네임 2~20자 안내, 불일치 안내 |
| WF-02 | 정상 가입 | `/onboarding`으로 이동 |
| WF-02 | `taken@foglio.test` 가입 | "이미 가입된 이메일이에요." |
| WF-03 | OTT 2개 선택, 다음, 장르 선택, 이전 | 1단계 선택(넷플릭스, 티빙)이 그대로 남음. 다시 다음을 누르면 장르 선택(드라마)도 남음 |
| WF-03 | 완료 | `/`로 이동 |
| WF-03 | 넷플릭스 선택 후 건너뛰기, 이전, 다음, 아무것도 고르지 않고 완료 | 장르 단계로 넘어가고, 이전으로 돌아가면 OTT 선택이 비어 있음. 완료하면 `/`로 이동 |
| WF-03 | 장르 878, 10770 표시명 | "공상과학", "텔레비전 영화"로 보이고 "SF", "TV 영화"는 화면에 없음 |
| WF-01 | 390px 폭 | 키 비주얼이 숨고 검정 로고와 폼만 보임 |

화면 캡처는 `docs/evidence/FGL-04/`에 넣었다.

## 3. 명세와 다르게 하거나 아직 정하지 못한 것

| 항목 | 지금 구현 | 이유, 확인할 것 |
|---|---|---|
| 장르 878, 10770 표시명 | 화면은 `공상과학`, `텔레비전 영화`. API는 `SF`, `TV 영화` | 팀 결정(2026-12-09): Figma와 화면은 Figma 표시명, API 문서와 응답은 기존 이름을 그대로 둔다. 화면은 API의 이름 대신 장르 ID로 `lib/design/genres.ts`의 표시명을 찾는다 |
| OTT 로고 | 이름만 표시 | 로고 이미지는 `GET /api/catalog/providers`의 `logo_url`로 받기로 했으므로 API 연결 때 붙인다 |
| 1단계 건너뛰기 | OTT를 빈 배열로 두고 장르 단계로 이동 | Figma 프로토타입에서 1단계 건너뛰기가 장르 단계로 연결돼 있다. 팀 문서는 "건너뛴 항목은 빈 배열"(API 설계 2-2), "빈 설정으로 홈 진입 가능"(AC-02, 검증 계획 UI-01)이라 이 흐름과 맞는다. 아무것도 설정하지 않으려면 건너뛰기 후 완료를 누른다 |
| 로그인 상태에서 인증 화면 접근 | 아직 막지 않음 | 세션 쿠키(`foglio_session`)를 읽어 `proxy.ts`에서 돌려보내야 하는데, Web 인증 API가 생긴 뒤 넣는다 |
| 온보딩 미완료 사용자 재진입 | 아직 막지 않음 | `/api/me`를 연결할 때 같이 넣는다 |
| API 호출 위치 | 지금은 클라이언트 컴포넌트가 mock 함수를 부름. 실제 연결 때는 브라우저가 같은 출처의 상대 경로 `/api/auth/*`를 직접 부른다 | 노션 02 기술 스택과 03 API 설계는 "브라우저는 동일 출처 `/api` 사용, ALB가 `/api/*`를 Web으로 전달"로 정했고, 99_의견 O-7도 "검토 완료(기존 유지)"다. 로컬에는 ALB가 없어 `next.config.ts` rewrites로 공개 API 경로만 연결한다(노션 03, `/internal` 제외). 서버 컴포넌트만 `WEB_INTERNAL_URL`로 부른다. 저장소 `AGENTS.md`의 "백엔드는 서버 측 코드에서만 호출" 문구는 이 구조와 맞지 않아 고쳐야 한다 |

## 4. 남은 일

- Web 인증 API가 생기면 mock을 실제 호출로 바꾸고, `proxy.ts`에 로그인 상태 확인 규칙을 더한다.
- OTT 로고를 API 응답으로 붙인다.
- 저장소 `AGENTS.md`의 서비스 경계 문구는 별도 브랜치 `docs/FGL-01-api-routing`에서 노션 라우팅 계약에 맞게 고쳤다. 표현은 상준 리뷰에서 다듬는다.
