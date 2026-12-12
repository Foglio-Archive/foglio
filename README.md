# Foglio

개인의 영화 취향을 기록하는 AI 기반 OTT 영화 아카이브.

## 구조

| 경로 | 설명 |
|---|---|
| `frontend/` | Next.js (App Router, TypeScript strict, Tailwind CSS, ESLint) |
| `services/web/` | Web API — FastAPI + SQLAlchemy/Alembic + SQLite (DB 접근 유일 서비스) |
| `services/ai/` | AI API — FastAPI, Amazon Bedrock 연동 예정 (boto3) |
| `services/game/` | Game API — FastAPI |
| `infrastructure/terraform/` | Terraform (`bootstrap`, `demo`) |
| `deploy/` | Kubernetes(Kustomize), Argo CD, 모니터링 매니페스트 |
| `docs/` | API 계약, 의사결정(ADR), 런북, 작업 증적 |

## 서비스 포트

| 서비스 | 로컬 포트 | 컨테이너 포트 | Health Check |
|---|---:|---:|---|
| Frontend | 3000 | 3000 | `/health/live`, `/health/ready` |
| Web API | 8000 | 8000 | `/api/health/live`, `/api/health/ready` |
| AI API | 8001 | 8000 | `/api/health/live`, `/api/health/ready` |
| Game API | 8002 | 8000 | `/api/health/live`, `/api/health/ready` |

백엔드 포트는 `127.0.0.1`에만 바인딩됩니다. 브라우저는 같은 출처의 `/api/...`로 API를 부르고, 운영에서는 ALB가 각 백엔드로 나눠 보냅니다. Frontend 서버 측 코드는 `*_INTERNAL_URL`로 백엔드에 접근합니다. 로컬 rewrites는 실제 API를 연결하는 작업에서 추가합니다.

## 요구 사항

Node.js 24, npm, Python 3.12, Docker (Compose v2)

## Docker Compose로 실행

```powershell
Copy-Item .env.example .env   # 선택: 없으면 compose.yaml의 기본값 사용
docker compose up --build -d
docker compose ps
```

Web 서비스의 SQLite는 `web-data` 볼륨의 `/data/foglio.db`에 저장됩니다.

## 서비스별 로컬 개발

Frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Python 서비스 (`web`, `ai`, `game` 동일):

```powershell
cd services/web
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

로컬 실행 시 Web의 기본 DB는 `services/web/foglio.db`입니다. Web은 `uvicorn` 전에 `alembic upgrade head`(또는 `python -m app.prestart`)를 실행해야 Readiness가 200이 됩니다. 컨테이너는 기동 시 자동으로 수행합니다.

### OTT 공급자 매핑 (Web 기동 시 자동)

`python -m app.prestart`는 마이그레이션과 시드 확인 뒤 OTT 매핑을 확인합니다(`app/services/providers.py`의 `ensure`).

- 검증된 OTT 7개(`VERIFIED`)가 모두 `available_for_filter=1`이고 TMDB ID가 맞으면 아무것도 바꾸지 않고 TMDB도 부르지 않습니다. 로그: `provider mapping ok`.
- 새 DB이거나 일부가 빠져 있으면, 빠진 코드만 TMDB KR 공급자 목록으로 확인한 뒤 갱신합니다. 로그: `provider sync done: updated ...`. 쿠팡플레이는 검증 전이라 계속 0입니다.
- OTT 코드(행)를 새로 만들거나 지우지 않습니다. 사용자 구독(`user_providers`)과 기록은 건드리지 않습니다.
- TMDB 장애, 시간 초과, 토큰 오류가 나면 기존 값을 그대로 두고 Web은 정상 기동합니다. 이때 성공 로그는 남기지 않고 `ERROR [app.providers] provider sync failed ... retry: ...`를 남깁니다. 목록에 없는 ID가 있으면 `provider sync incomplete: still unmapped ...`입니다.

복구 방법:

1. 로그에서 `provider sync failed` 또는 `incomplete`를 확인합니다.
2. TMDB 토큰(`TMDB_API_TOKEN`)과 TMDB 상태를 확인합니다.
3. 재시도: Web을 다시 시작하면 빠진 코드만 다시 동기화합니다. 재시작 없이 하려면 Web 컨테이너 안에서 `python -m app.services.providers sync`를 실행합니다. 여러 번 실행해도 결과는 같습니다(이미 맞는 행은 `updated: (none)`).
4. 매핑을 바꾸기 전에 `python -m app.services.providers report`로 현재 TMDB KR 목록을 확인할 수 있습니다.

운영(EKS)에서 수동 명령을 실행할 때는 별도 승인을 받습니다.

## 검증

```powershell
# Frontend
npm run lint; npm run typecheck; npm run build
# Python (각 서비스 디렉터리에서)
ruff check .; ruff format --check .; pytest -q
```

PR마다 `.github/workflows/pr-check.yml`이 같은 검증과 Docker 이미지 빌드를 수행합니다.

## 브랜치 전략

- `main`: 안정적인 통합 브랜치 (직접 push 금지, PR로만 병합)
- `feat/FGL-번호-기능`, `fix/FGL-번호-오류`, `infra/FGL-번호-작업`, `docs/FGL-번호-문서`
