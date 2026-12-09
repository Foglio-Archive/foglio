# FGL-04-B — 인증·세션·계정 설정 API 구현 증적

- 작업일: 2026-12-10 05:38 KST 무렵 (2026-12-09 20:38 UTC, Docker 검증 시각 기준)
- 담당: B (상준) · 구현: Claude Code · 검증 예정: Codex
- 작업 브랜치: `feat/FGL-04-auth`
  - 기준: `feat/FGL-03-database` `9a21433` (PR #9 미병합 상태여서 DB 브랜치에서 분기)
  - `git merge-base --is-ancestor 9a21433 HEAD` 통과 확인 후 분기
- 기준 문서 (Notion): 03. API 상세 설계 v1.2 (인증·사용자 설정), 04. SQLite DB 및 ERD 설계 v1.1, 07. 개발 규칙 v1.2, 08. 테스트·배포 v1.2 (API-01, API-02, API-04, API-10)

## 1. 변경 파일

신규:

| 파일 | 내용 |
|---|---|
| `services/web/app/api/auth.py` | OTP 발송·검증, 가입, 로그인, 로그아웃 라우터 |
| `services/web/app/api/me.py` | `/me`, `/me/settings`, `/me/settings/providers`, `/me/onboarding/complete` |
| `services/web/app/api/catalog.py` | 장르·OTT 카탈로그 |
| `services/web/app/core/clock.py` | 단일 시간 원천 (테스트에서 시계 이동), DB/API 시각 형식 |
| `services/web/app/core/csrf.py` | Origin/Referer 검사, JSON Content-Type 검사 |
| `services/web/app/core/errors.py` | 공통 오류 형식, request_id, `Cache-Control: no-store` |
| `services/web/app/core/security.py` | Argon2id, 토큰, OTP 코드·HMAC, 클라이언트 IP, 요청 제한기 |
| `services/web/app/schemas/{auth,user,catalog}.py` | 요청·응답 DTO (strict 타입, 추가 필드 거부) |
| `services/web/app/services/auth.py` | 세션, 현재 사용자·온보딩 의존성, 가입, 로그인, 로그아웃 |
| `services/web/app/services/otp.py` | OTP 발송·검증 |
| `services/web/app/services/mail.py` | SES 발송기, 개발·테스트용 Mock 발송기 |
| `services/web/app/services/settings.py` | 프로필·선호 설정·온보딩 저장 |
| `services/web/tests/test_auth.py`, `test_account.py`, `test_security.py` | FGL-04 테스트 73개 |
| `docs/evidence/FGL-04-B.md` | 본 문서 |

수정:

| 파일 | 변경 |
|---|---|
| `services/web/app/core/db.py` | 기존 `begin` 이벤트가 실행 옵션에 따라 `BEGIN` 또는 `BEGIN IMMEDIATE`를 한 번만 발행. `begin_immediate()` (busy 재시도), `is_busy()` 추가. PRAGMA(foreign_keys, busy_timeout, WAL)는 그대로 |
| `services/web/app/core/config.py` | 인증 설정, 요청 제한 수치, 운영 환경 가드 |
| `services/web/app/main.py` | 라우터 등록, 오류 처리 설치, `debug` 제거 (개발 환경에서도 스택트레이스 비노출) |
| `services/web/requirements.txt` | `argon2-cffi==25.1.0`, `boto3==1.44.21` (AI 서비스와 같은 boto3 버전) |
| `services/web/tests/conftest.py` | 시계 고정, Mock 메일 주입, 가입 헬퍼 |
| `services/web/tests/test_db_engine.py` | `users` 전체 행 수가 0이라는 단정 제거. 공유 테스트 DB에 FGL-04 테스트가 사용자를 만들기 때문이다. 롤백 검증(해당 행 부재)은 유지 |
| `compose.yaml` | web 환경변수 추가 (아래 15장) |
| `.env.example` | 새 변수 빈 값/기본값 추가 (아래 15장) |

변경하지 않은 것:

- Revision 0001은 수정하지 않았다.
- Frontend, AI, Game 코드는 바꾸지 않았다.
- DB 볼륨은 삭제하지 않았다.

## 2. API 목록 (구현 13개)

| Method | Path | 성공 | 인증 | 온보딩 필요 | CSRF |
|---|---|---|---|---|---|
| POST | `/api/auth/otp/send` | 200 | - | - | O |
| POST | `/api/auth/otp/verify` | 200 | - | - | O |
| POST | `/api/auth/register` | 201 + 쿠키 | - | - | O |
| POST | `/api/auth/login` | 200 + 쿠키 | - | - | O |
| POST | `/api/auth/logout` | 204 (본문 없음) | 선택 | - | O |
| GET | `/api/me` | 200 | O | - | - |
| PATCH | `/api/me` | 200 | O | O | O |
| GET | `/api/me/settings` | 200 | O | - | - |
| PUT | `/api/me/settings` | 200 | O | O | O |
| PUT | `/api/me/settings/providers` | 200 | O | O | O |
| POST | `/api/me/onboarding/complete` | 200 | O | - | O |
| GET | `/api/catalog/genres` | 200 | O | - | - |
| GET | `/api/catalog/providers` | 200 | O | - | - |

- 온보딩 전 사용자에게 허용되는 것: `GET /me`, `GET /me/settings`, `POST /me/onboarding/complete`, 카탈로그, 로그아웃.
- 온보딩 전 사용자가 그 밖의 엔드포인트를 호출하면 409 `ONBOARDING_REQUIRED`.
- 재사용 의존성: `CurrentUser` (401), `OnboardedUser` (409). `app/services/auth.py`에 있으며 FGL-05 이후 라우터에서 그대로 쓴다.

## 3. DTO

```jsonc
// User
{"id": "uuid 문자열", "email": "a@b.com", "nickname": "키노", "avatar_id": 1,
 "created_at": "2026-12-09T20:38:04Z", "onboarding_completed": false}
// Settings
{"provider_codes": ["netflix", "tving"], "genre_ids": [28, 35], "onboarding_completed": true}
// AccountSettings
{"user": User, "settings": Settings}
// OtpChallenge
{"challenge_id": "uuid", "expires_in": 300, "resend_after": 60}
// EmailProof (proof 원문은 이 응답에서만 노출)
{"email_proof": "256-bit urlsafe", "expires_in": 600}
// GET /api/catalog/genres: 19개, name은 name_ko
[{"id": 28, "name": "액션"}, ...]
// GET /api/catalog/providers: 8개, seed 순서 (넷플릭스 → … → 프라임 비디오)
[{"code": "netflix", "name": "넷플릭스", "tmdb_provider_ids": [], "logo_url": null, "available_for_filter": false}, ...]
```

- 응답 본문에 비밀번호 해시, `next_ticket_no`, 세션 토큰을 넣지 않는다.
- 요청 본문의 알 수 없는 필드(`user_id` 등)는 422로 거부한다 (`extra="forbid"`).
- 정렬: `genre_ids`는 오름차순이다. `provider_codes`는 카탈로그(seed) 순서이고 요청 순서와 무관하다.
- 시각 형식:
  - API는 초 단위 UTC `YYYY-MM-DDTHH:MM:SSZ`.
  - DB TEXT는 고정 폭 UTC `YYYY-MM-DDTHH:MM:SS.ffffffZ`이며, 문자열 비교가 곧 시간 비교가 된다.
  - 이후 작업도 시각을 DB에 쓸 때 `app.core.clock.to_db()`를 쓴다.

## 4. 오류 형식과 코드

모든 오류(FastAPI 422, 404, 405 포함)는 같은 형식으로 나간다:

```json
{"error": {"code": "OTP_INVALID", "message": "인증번호가 올바르지 않습니다.", "fields": {}, "request_id": "4b6df1c6..."}}
```

| 상태 | 코드 | 상황 |
|---|---|---|
| 401 | `AUTH_REQUIRED` | 쿠키 없음, 만료, 폐기, 위조 |
| 401 | `INVALID_CREDENTIALS` | 미가입 이메일과 틀린 비밀번호를 같은 응답으로 |
| 403 | `CSRF_REJECTED` | Origin/Referer 없음 또는 불일치 |
| 409 | `EMAIL_IN_USE` | 가입 이메일 중복 |
| 409 | `ONBOARDING_REQUIRED` | 온보딩 전 사용자가 보호 API 호출 |
| 409 | `ONBOARDING_ALREADY_COMPLETED` | 완료 후 다른 내용으로 재요청 (같은 내용이면 200 현재 상태) |
| 410 | `OTP_EXPIRED` | 코드 만료, 새 코드로 무효화, 5회 실패 후, 이미 검증됨, proof 만료·사용됨·무효화 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | 본문이 있는 상태 변경 요청이 `application/json`이 아님 |
| 422 | `OTP_INVALID` | 코드 불일치, challenge와 이메일 불일치, proof가 없거나 다른 이메일 |
| 422 | `VALIDATION_ERROR` | 형식 오류. `fields`에 필드명과 사유만 담고 입력값은 담지 않음 |
| 429 | `OTP_RESEND_LIMIT` | 60초 재발송 제한 (`Retry-After`) |
| 429 | `RATE_LIMITED` | 이메일·IP 요청 제한 (`Retry-After`) |
| 500 | `INTERNAL_ERROR` | 처리되지 않은 예외. 스택트레이스와 내부 메시지 비노출 |
| 503 | `UPSTREAM_UNAVAILABLE` | 메일 발송 실패. challenge 무효화, SES 원문 오류 비노출 |
| 503 | `DB_BUSY` | SQLite 쓰기 잠금 대기 초과 (`Retry-After: 1`) |

- 모든 응답에 `Cache-Control: no-store`와 `X-Request-ID`가 붙는다. 개인화 응답과 오류 응답을 빠짐없이 덮으려고 일괄 적용했다.
- 요청의 `X-Request-ID`가 영숫자와 `-`로 된 8–64자이면 그 값을 쓰고, 아니면 새로 발급한다.

## 5. 쿠키 정책

| 속성 | 값 |
|---|---|
| 이름 | `foglio_session` |
| HttpOnly | 항상 |
| SameSite | Lax |
| Path | `/` |
| Max-Age | 86400 |
| Secure | `APP_ENV`가 development/test이고 `PUBLIC_BASE_URL`이 `http://`일 때만 false, 그 밖에는 항상 true |

- 토큰은 256-bit (`secrets.token_urlsafe(32)`)이다. DB에는 SHA-256만 저장한다.
- 토큰은 JSON 응답과 로그에 나오지 않는다 (테스트로 확인).
- 로그인할 때마다 새 세션을 만들고, 기존 세션은 유지한다.
- 만료는 생성 후 24시간 절대 만료이며 연장하지 않는다.
- 로그아웃은 `revoked_at`을 기록하고 쿠키를 지운다.

## 6. CSRF 정책과 로컬 Origin 설정

- 대상: `/api/` 아래의 POST, PUT, PATCH, DELETE 전체. OTP 발송·검증, 가입, 로그인, 로그아웃을 포함한다.
- 비교 방식:
  - 허용 Origin은 `PUBLIC_BASE_URL` 하나다.
  - scheme, host, port를 정확히 비교한다 (기본 포트를 보정하고 대소문자는 무시).
  - Origin이 없으면 Referer의 origin을 쓰고, 둘 다 없으면 403.
  - `Origin: null`은 거부한다.
- `Host`, `X-Forwarded-Host`, `Forwarded` 헤더는 허용 Origin 판단에 쓰지 않는다 (테스트로 확인).
- 로컬 개발:
  - `PUBLIC_BASE_URL=http://localhost:3000`이 기본값이다.
  - 브라우저를 `http://127.0.0.1:3000`으로 열면 Origin이 달라 403이 난다. `localhost:3000`을 쓰거나 PUBLIC_BASE_URL을 맞춘다.

## 7. 비밀번호

- Argon2id (`argon2-cffi==25.1.0` 기본값 RFC 9106 low-memory: m=64 MiB, t=3, p=4).
- 길이 8–64자. `password_confirm`은 서버에서 비교한다.
- 해시만 저장하고, 해시는 비밀번호 검증과 별개로 쓰기 잠금 밖에서 계산한다.
- 미가입 이메일로 로그인할 때도 더미 해시를 1회 검증해 응답 시간 차이를 줄인다 (테스트로 확인).

## 8. OTP

- 코드:
  - `secrets.randbelow`로 만든 6자리 숫자 문자열이다 (앞자리 0 유지).
  - 유효 5분, 60초 후 재발송 가능.
- 저장:
  - `HMAC-SHA256(OTP_HMAC_SECRET, challenge_id \n email \n code)`만 저장하고 평문 코드는 저장하지 않는다.
  - 로컬에서 비밀값이 비어 있으면 프로세스마다 임의 키를 만든다.
  - 운영 환경은 32자 이상 비밀값이 없으면 기동하지 않는다.
- 새 코드를 발급하면 같은 이메일의 소비되지 않은 이전 challenge와 proof를 모두 무효화한다.
- 검증:
  - `hmac.compare_digest`로 비교한다.
  - 실패 횟수는 응답과 별개로 먼저 커밋한다. 최대 5회이며 DB CHECK(0–5)가 보조로 막는다.
  - 성공하면 256-bit proof를 발급하고(10분 유효) SHA-256만 저장한다.
  - 같은 challenge는 재검증할 수 없다.
- `code`는 JSON 문자열 6자리만 받는다. 숫자 타입, 5자리, 7자리, 숫자가 아닌 문자는 422 `VALIDATION_ERROR`이고 실패 횟수에 들어가지 않는다.
- 가입 여부 노출 최소화: 가입된 이메일에도 똑같이 발송하고 같은 200 응답을 준다. 중복은 가입 단계에서 409로 알린다.
- 발송 실패:
  - challenge를 무효화하고 503 `UPSTREAM_UNAVAILABLE`.
  - 메일 발송 중에는 DB 쓰기 잠금을 잡지 않는다 (커밋 후 발송).

## 9. 요청 제한 수치와 근거 (모두 환경변수로 조정 가능)

| 설정 | 기본값 | 근거 |
|---|---|---|
| `LOGIN_LIMIT` / `LOGIN_WINDOW` | 이메일당 실패 5회 / 60초 | 오타 몇 번은 허용하고, 계정 대입은 분당 5회로 묶는다 |
| `LOGIN_IP_LIMIT` | IP당 실패 20회 / 60초 | 학교·NAT 공유 IP를 고려해 이메일 제한보다 크게 둔다 |
| `OTP_SEND_EMAIL_LIMIT` / `OTP_SEND_WINDOW` | 이메일당 5회 / 3600초 | 60초 재발송 제한만으로는 시간당 60통까지 가능해, 메일 비용과 SES 평판(스팸 신고)을 막으려고 둔다 |
| `OTP_SEND_IP_LIMIT` | IP당 20회 / 3600초 | 한 IP가 여러 이메일로 메일 폭탄을 보내는 것을 막는다 |
| `OTP_VERIFY_IP_LIMIT` / `OTP_VERIFY_WINDOW` | IP당 30회 / 600초 | challenge당 5회 × 여러 challenge 추측을 IP 단위로도 묶는다 |
| `DB_BUSY_RETRIES` | 2 | `busy_timeout` 5초 × (1+2) = 최대 약 15초 대기 후 503. ALB 기본 60초 idle timeout 안에 응답한다 |

- 이메일당 OTP 발송 제한은 `email_otps` 테이블로 센다. BEGIN IMMEDIATE 안에서 세므로 영속적이고 동시 요청에도 안전하다.
- IP·로그인 제한은 프로세스 메모리 슬라이딩 윈도우다.
  - Web은 SQLite 때문에 1 replica (Recreate)라 정확하다.
  - Web을 여러 프로세스로 늘리면 공유 저장소로 옮겨야 한다 (코드에 `ponytail:` 주석).
- 클라이언트 IP:
  - 기본은 TCP 상대 주소다.
  - Frontend 프록시 뒤에서는 모든 요청이 Frontend IP로 보여 IP 제한이 사실상 전역 제한이 된다.
  - `TRUST_FORWARDED_FOR=true`이면 `X-Forwarded-For`의 맨 오른쪽 값을 쓴다 (아래 20장 협업 사항).

## 10. 동시성 전략

- 엔진 설정은 FGL-03 그대로다 (foreign_keys, busy_timeout=5000, WAL, `isolation_level=None` + 직접 BEGIN).
- `begin` 이벤트가 연결 실행 옵션 `foglio_begin_immediate`를 보고 `BEGIN IMMEDIATE`를 한 번만 발행한다. 중복 BEGIN은 없고, 실제 발행 SQL로 확인했다.
- 쓰기 경로는 모두 `begin_immediate(session)`으로 시작한다: OTP 발송·검증, 가입, 로그인 세션 생성, 로그아웃, 설정 저장, 온보딩.
  - 첫 조회 전에 쓰기 잠금을 잡으므로, 조회 후 판단하는 로직(재발송 제한, 실패 횟수, proof 소비, 온보딩 여부)이 직렬화된다.
- 추가 방어선:
  - 조건부 UPDATE: `attempts < 5`, `consumed_at IS NULL`, `verified_at IS NULL`.
  - UNIQUE: `users.email`, `email_otps.proof_hash`, `sessions.token_hash`.
- 잠금 밖에서 하는 일: Argon2 해시와 검증, 메일 발송.

## 11. 중복 항목 정책

- `provider_codes`나 `genre_ids`에 같은 값이 두 번 이상 있으면 요청 전체를 422 `VALIDATION_ERROR`로 거부하고, `fields`에 `"중복 항목"`을 담는다. 조용히 합치지 않는다.
- 존재하지 않는 코드나 ID가 하나라도 있으면 요청 전체를 422로 거부하고 아무것도 저장하지 않는다 (`"알 수 없는 항목"`).
- 빈 배열은 허용한다.
- 타입은 strict다. `"28"`, `28.0`, `true`는 거부한다.
- 온보딩 재요청의 "같은 내용" 비교는 집합 비교라 순서는 무관하다.

## 12. 메일 공급자

- `MAIL_PROVIDER=ses`:
  - SES v2 `SendEmail`로 보낸다. 인증은 boto3 기본 체인(EKS에서는 Pod Identity)을 쓴다.
  - `BotoCoreError`나 `ClientError`가 나면 `MailError`로 바꾸고, 로그에는 예외 종류와 SES 오류 코드만 남긴다.
  - 그 경우 API는 503을 반환하며, 성공으로 응답하지 않는다 (테스트로 확인).
- `MAIL_PROVIDER=mock`:
  - `APP_ENV`가 development/test일 때만 쓸 수 있다. 빈 값도 로컬에서는 mock이 된다.
  - 코드를 로그에 남기지 않는다.
  - `MOCK_MAIL_DIR`을 지정하면 메시지마다 파일을 하나 쓴다 (로컬 메일함 역할).
- 운영 가드:
  - development/test가 아닌 환경에서는 다음 조건을 만족해야 기동한다: `MAIL_PROVIDER=ses`, `SES_FROM_EMAIL` 있음, `OTP_HMAC_SECRET` 32자 이상.
  - 하나라도 어기면 pydantic-settings 검증 실패로 prestart가 기동하지 않는다.
  - 고정 OTP 코드 경로는 어느 환경에도 없다.
- 테스트는 FastAPI dependency override로 발송기를 주입한다.
- **SES 실연동은 하지 않았다.** 이유:
  - 이번 작업 범위에서 실제 AWS 리소스 생성이 금지되어 있다 (SES 자격 증명, 발신 주소 검증, 샌드박스 해제).
  - 발송 가능한 AWS 자격 증명이 개발 환경에 없다.
  - SES 연동은 `ClientError`를 일으키는 스텁 클라이언트로 실패 경로만 검증했다.
  - 실발송은 B 담당 AWS 단계에서 SES 자격 증명, 발신 주소 검증, Pod Identity 권한(`ses:SendEmail`)을 갖춘 뒤 소량으로 시험한다.

## 13. 스키마 변경 필요 여부

없음. 기존 15개 테이블을 그대로 썼고 revision 0001은 수정하지 않았다.

- `email_otps.id`를 challenge_id로 쓴다.
- `proof_hash` UNIQUE와 `consumed_at`으로 proof를 한 번만 쓰게 한다.
- 이메일당 발송 횟수는 `idx_email_otps_email_created`로 센다.

참고: IP별 제한은 스키마 없이 메모리로 처리했다 (9장).

## 14. API 계약 확인 사항 (Frontend 타입과의 차이, 변경 적용 전 보고)

| 항목 | 백엔드 (이번 구현) | `frontend/lib/types/auth.ts` (main) | 비고 |
|---|---|---|---|
| `User.id` | UUID 문자열 | `number` | DB `users.id`가 TEXT UUID라서 생긴 차이. A 측 타입을 `string`으로 바꿔야 한다. Frontend 코드는 손대지 않았다 |
| `ONBOARDING_ALREADY_COMPLETED` | 409 코드 이름 | - | 03번 문서에 이름이 없으면 이 이름으로 확정 요청 |
| 카탈로그 인증 | 로그인 필요 (온보딩 전 허용) | - | 온보딩 화면은 가입 직후 로그인 상태다 |

## 15. 환경변수·Compose 변경 (보고)

`compose.yaml` web `environment`에 추가:

```yaml
PUBLIC_BASE_URL: ${PUBLIC_BASE_URL:-http://localhost:3000}
SES_REGION: ${SES_REGION:-ap-northeast-2}
SES_FROM_EMAIL: ${SES_FROM_EMAIL:-}
MOCK_MAIL_DIR: ${MOCK_MAIL_DIR:-}
TRUST_FORWARDED_FOR: ${TRUST_FORWARDED_FOR:-false}
```

`.env.example`에 추가: `SES_REGION=ap-northeast-2`, `SES_FROM_EMAIL=`, `MOCK_MAIL_DIR=`, `TRUST_FORWARDED_FOR=false`.

- 기존 변수명(`APP_ENV`, `PUBLIC_BASE_URL`, `OTP_HMAC_SECRET`, `MAIL_PROVIDER`)은 그대로 썼다.
- 요청 제한 변수(9장)는 기본값이 있어 compose에 넣지 않았다.
- 실제 비밀값은 커밋하지 않았다.

## 16. 정적 검사 (실행)

```
$ cd services/web
$ .venv/Scripts/ruff check .
All checks passed!
$ .venv/Scripts/ruff format --check .
44 files already formatted
```

## 17. 테스트

### 17.1 추가한 테스트 (73개, 모두 실행됨)

`tests/test_auth.py`:

- OTP 발송 (10개):
  - 응답 형식, HMAC만 저장, 앞자리 0, 이메일 정규화.
  - 60초 재발송 제한과 해제, 이전 challenge 무효화, 새 코드가 미사용 proof를 무효화.
  - 이메일 시간당 제한, IP 제한.
  - **동시 발송 8건 중 1건만 성공**.
  - 발송 실패 시 503과 challenge 무효화, 가입 여부와 무관하게 같은 응답.
- OTP 검증 (9개):
  - 성공 시 proof와 SHA-256 저장.
  - 숫자 타입과 형식 오류 거부(실패 횟수 미증가).
  - 5회 실패 후 정답도 410, **동시 오답 12건 → 422 정확히 5건, 410 7건, attempts=5**.
  - 만료 410, 재검증 410, **동시 정답 6건 중 proof 1개만 발급**.
  - challenge와 이메일 결합, IP 제한.
- 가입 (8개):
  - 201, 쿠키 속성, 응답 DTO 키, argon2id 해시, 토큰 SHA-256 저장, proof 소비.
  - 검증 오류 필드와 비밀번호 비노출, 오류 후 proof 유지.
  - proof 재사용 410, 10분 만료, 이메일 결합, 중복 409.
  - **동시 가입 6건 중 1건만 성공**, **proof 2개로 같은 이메일 동시 가입 → 201과 409**.
- 로그인·세션 (9개):
  - 로그인마다 새 세션, 실패 응답 동일, 미가입 이메일 더미 해시 검증.
  - 이메일과 IP 제한.
  - 24시간 만료(23:59 유효, 24:01 401).
  - 로그아웃 시 폐기·쿠키 삭제·재사용 401, 쿠키 없음이나 만료여도 204, 위조 쿠키 401.

`tests/test_account.py` (13개):

- 비로그인 401, DTO 키, 온보딩 전 접근 범위(허용과 409).
- 온보딩 완료, 같은 내용 재요청 200, 다른 내용 409, 빈 배열 허용.
- 잘못된·중복·비정수 항목 거부와 미저장, **다른 내용 온보딩 동시 2건 → 200과 409**.
- PATCH 부분 수정과 잘못된 값 11종 거부(`user_id`, `email` 필드 포함).
- PUT settings 원자성(실패 시 닉네임 유지), providers만 변경, 사용자 간 격리, 카탈로그 19개와 8개.

`tests/test_security.py` (24개):

- CSRF 거부 11가지 경우 × 상태 변경 엔드포인트 9개:
  - 헤더 없음, 다른 origin, `null`, 포트·스킴 불일치, 접미사 위장.
  - Origin이 틀리면 Referer가 맞아도 거부.
  - `Host`, `X-Forwarded-Host`, `Forwarded` 위조.
- CSRF 허용: Origin 대소문자, Referer 대체.
- 비 JSON 415, 오류 형식과 헤더(404, 405, 깨진 JSON 422), 개인화 응답 no-store.
- 검증 오류에 비밀값 비노출, 500 일반화.
- **실제 쓰기 잠금을 다른 연결이 쥔 상태의 로그인 → 503 DB_BUSY, 해제 후 200**.
- 운영 설정 가드, Secure 쿠키 조건, 운영에서 Mock 발송기 거부, SES 실패 시 MailError와 503.
- 로그에 비밀번호·코드·proof·토큰 부재.

테스트 방식:

- 임시 SQLite 파일 DB를 쓴다 (`conftest.py`의 temp 디렉터리).
- 시계는 `FakeClock`으로 이동하며 실제로 기다리지 않는다. DB_BUSY 테스트만 busy_timeout 5초를 실제로 기다린다.
- 동시성 테스트는 `ThreadPoolExecutor`와 요청마다 별도의 `TestClient`를 쓴다. sync 엔드포인트가 스레드풀에서 서로 다른 커넥션으로 동시에 실행된다.

### 17.2 실행 결과

```
$ cd services/web && .venv/Scripts/python -m pytest -q
142 passed in 21.66s
```

- 기존 69개와 신규 73개를 더한 142개가 모두 통과했다.
- 플래키 여부를 보려고 연속 2회 실행했고 2회 모두 `142 passed`.

### 17.3 실행하지 않은 검증

- SES 실발송 (12장).
- Frontend 연동 E2E (A의 FGL-04 화면은 아직 mock API를 쓴다).

## 18. Docker 검증 (실행)

```
$ docker compose config -q            # 출력 없음, 종료 코드 0
$ docker compose build web            # Image foglio-web Built
$ MSYS_NO_PATHCONV=1 MOCK_MAIL_DIR=/tmp/foglio-mail docker compose up -d web
$ docker compose ps web
foglio-web-1   foglio-web   "sh -c 'python -m ap…"   web   ...   Up 9 seconds (healthy)   127.0.0.1:8000->8000/tcp
$ docker compose logs web --tail=20
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [prestart] catalog seed ok: genres=19 providers=8
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
INFO:     127.0.0.1:51362 - "GET /api/health/ready HTTP/1.1" 200 OK
$ docker compose exec -T web id
uid=10001(app) gid=999(app) groups=999(app)
```

- 환경변수 전달: 컨테이너 안에 `APP_ENV`, `DATABASE_URL`, `MAIL_PROVIDER`, `MOCK_MAIL_DIR`, `OTP_HMAC_SECRET`, `PUBLIC_BASE_URL`, `SES_FROM_EMAIL`, `SES_REGION`, `TRUST_FORWARDED_FOR`가 있음을 확인했다. 값은 출력하지 않았다.
  - 확인한 값은 `PUBLIC_BASE_URL=http://localhost:3000`, `APP_ENV=development`뿐이다.
  - 첫 기동 때 Git Bash가 `/tmp/foglio-mail`을 Windows 경로로 바꿔 넘겼다. `MSYS_NO_PATHCONV=1`로 다시 기동했다.
- 라우트 등록: `/openapi.json` 기준으로 15개가 등록됐다 (health 2개 + FGL-04 13개).
- 볼륨: 기존 `foglio_web-data`를 그대로 썼고 삭제하지 않았다.

인증 통합 흐름 (호스트에서 `curl`, 실제 출력):

```
1 GET /api/health/live                       200
2 GET /api/health/ready                      200 {"status":"ok","database":"ok","migration":"ok"}
3 POST /api/auth/otp/send (no Origin)        403 {"error":{"code":"CSRF_REJECTED",...
4 POST /api/auth/otp/send                    200 {"challenge_id":"c1fd3eb7-...","expires_in":300,"resend_after":60}
5 mock mailbox code read                     len=6
6 POST /api/auth/otp/verify                  200 keys="email_proof" "expires_in"
7 POST /api/auth/register                    201 {"id":"652e6ce0-...","email":"flow-1796848681@example.com","nickname":"flow","avatar_id":1,"created_at":"2026-12-09T20:38:04Z","onboarding_completed":false}
  Set-Cookie attrs                           set-cookie: foglio_session=<redacted>; HttpOnly; Max-Age=86400; Path=/; SameSite=lax
8 GET /api/me                                200
9 GET /api/catalog/genres (count)            200 19
10 GET /api/catalog/providers (count)        200 8
11 PATCH /api/me before onboarding           409 ONBOARDING_REQUIRED
12 POST /api/me/onboarding/complete          200 {"user":{...,"onboarding_completed":true},"settings":{"provider_codes":["netflix","tving"],"genre_ids":[28,35],"onboarding_completed":true}}
13 PUT /api/me/settings/providers            200 {"provider_codes":["wavve"],"genre_ids":[28,35],"onboarding_completed":true}
14 POST /api/auth/logout                     204
15 GET /api/me after logout                  401 AUTH_REQUIRED
16 POST /api/auth/login                      200
17 GET /api/me/settings after login          200 {"provider_codes":["wavve"],"genre_ids":[28,35],"onboarding_completed":true}
18 login wrong password                      401 INVALID_CREDENTIALS
```

- 로컬 HTTP 개발 설정이라 `Secure`가 빠진 것이 의도된 동작이다.
- 컨테이너 로그 28줄에서 비밀번호, `foglio_session=`, `email_proof`, `password`, `Traceback`을 검색했고 0건이었다.

## 19. 남은 과제

- SES 실발송 시험 (B, AWS 단계).
- A가 Frontend를 연동하면 쿠키 전달 E2E를 확인한다.
- FGL-03 PR #9가 병합되면 이 브랜치를 main 기준으로 정리한다. 강제 push는 팀 합의 후에만 한다.

## 20. A 협업 정보 (Frontend 연동)

- 호출 경로:
  - 브라우저는 Frontend만 호출한다.
  - Frontend 서버 코드(Route Handler 또는 Server Action)가 `WEB_INTERNAL_URL` + `/api/...`로 프록시한다.
- 프록시할 때 지킬 것:
  1. 브라우저 요청의 `Origin`(없으면 `Referer`)을 Web으로 그대로 전달한다. 빠지면 403 `CSRF_REJECTED`.
  2. 브라우저의 `Cookie: foglio_session=...`을 전달하고, Web 응답의 `Set-Cookie`를 브라우저 응답에 그대로 복사한다. 쿠키 값을 JS나 localStorage에 두지 않는다.
  3. 본문이 있는 요청은 `Content-Type: application/json`으로 보낸다.
  4. 클라이언트 IP: `X-Forwarded-For`에 브라우저 IP를 붙여 전달한다. Web에 `TRUST_FORWARDED_FOR=true`를 켜는 것은 이 전달이 구현된 뒤에 한다.
  5. `X-Request-ID`를 넘기면 Web 로그와 오류 응답의 `request_id`가 그 값을 쓴다.
- 오류 처리: 화면 문구는 `error.code`로 고른다 (4장 표). 429 응답은 `Retry-After`(초)를 써서 재시도 버튼 대기 시간을 정한다.
- 타입 차이: `User.id`는 `string`(UUID)이다 (14장).
- 로컬 개발:
  - 브라우저 주소는 `http://localhost:3000`을 쓴다 (`PUBLIC_BASE_URL`과 일치해야 한다).
  - OTP 코드는 `MOCK_MAIL_DIR`을 지정해 기동한 뒤 아래 명령으로 확인한다:

    ```powershell
    docker compose exec web sh -c 'cat /tmp/foglio-mail/*'
    ```
