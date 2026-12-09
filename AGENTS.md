# Foglio 개발 규칙

사람과 AI 에이전트 모두에게 적용되는 공통 규칙입니다.

## 작업 단위와 Git

- 모든 작업은 `FGL-번호` 이슈 단위로 진행한다.
- 브랜치: `feat/FGL-번호-기능`, `fix/FGL-번호-오류`, `infra/FGL-번호-작업`, `docs/FGL-번호-문서`. `develop` 브랜치는 사용하지 않는다.
- `main`에 직접 push하지 않는다. PR과 리뷰를 거쳐 병합한다.
- 다른 팀원의 브랜치를 수정·rebase·force-push하지 않는다.
- PR은 `.github/pull_request_template.md` 양식을 채운다.

## 서비스 경계

- `frontend`: 화면(`/`)을 내려 주는 서비스. API 경로는 노션 02, 03의 라우팅 계약을 따른다.
  - 브라우저는 같은 출처의 상대 경로 `/api/...`로 API를 부른다. EKS에서는 ALB가 `/api/ai/*`를 AI, `/api/game/*`를 Game, 나머지 `/api/*`를 Web으로 보낸다.
  - 로컬에는 ALB가 없으므로 `next.config.ts` rewrites로 같은 경로를 잇는다. 공개 API 경로만 허용 목록으로 연결하고 `/internal`, `/metrics`는 연결하지 않는다.
  - 서버 컴포넌트와 Route Handler는 `WEB_INTERNAL_URL`, `AI_INTERNAL_URL`, `GAME_INTERNAL_URL`로 백엔드를 부른다 (`frontend/lib/api/config.ts`).
  - 내부 URL·비밀값을 `NEXT_PUBLIC_` 변수로 만들거나 클라이언트 컴포넌트에서 import하지 않는다.
- `services/web`: 데이터베이스(SQLite)에 접근하는 **유일한** 서비스. 스키마 변경은 Alembic 마이그레이션으로만 한다.
- `services/ai`: DB에 직접 접근하지 않는다. 필요한 데이터는 Web API를 통해 받는다. Bedrock 호출은 이 서비스에만 둔다.
- `services/game`: DB에 직접 접근하지 않는다.
- 서비스 간 API 계약은 `docs/contracts/`에 먼저 문서화한 뒤 구현한다. 내부 서비스 인증 변수는 계약 확정 후 추가한다.

## 비밀정보

- 실제 API 키, AWS 인증정보, OTP 비밀값을 저장소에 커밋하지 않는다. 새 변수는 `.env.example`에 빈 값으로 추가한다.
- Health Check와 테스트는 외부 API 인증 없이 통과해야 한다.
- 실제 AWS 리소스를 만드는 명령(`terraform apply` 등)은 별도 승인 없이 실행하지 않는다.

## 검증 기준 (PR 전 필수)

| 대상 | 명령 |
|---|---|
| Frontend | `npm run lint`, `npm run typecheck`, `npm run build` |
| Python 서비스 | `ruff check .`, `ruff format --check .`, `pytest -q` |
| 통합 | `docker compose up --build -d` 후 모든 live/ready 엔드포인트 HTTP 200 |

- 실행하지 않았거나 실패한 검증을 통과로 보고하지 않는다.
- 작업 증적은 `docs/evidence/FGL-번호.md`에 실제 실행 명령과 결과로 남긴다.

## 코드 규칙

- Python 3.12, 의존성은 `requirements.txt`에 `==`로 고정 (개발 도구는 `requirements-dev.txt`).
- Ruff 설정은 루트 `ruff.toml` 하나를 공유한다.
- 컨테이너는 non-root 사용자로 실행한다.
- 설정은 환경변수로 받는다 (Python: `app/core/config.py`의 pydantic-settings).
