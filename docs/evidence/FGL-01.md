# FGL-01 — 저장소 및 개발 환경 초기 구성 증적

- 작업일: 2026-12-09
- 브랜치: `infra/FGL-01-repo-setup` (기준: `origin/main` `bede79e Initial commit`)
- 작업 환경: Windows 11 Pro, Docker Desktop

## 1. 생성 및 수정한 파일

수정: `README.md` (기존 2줄 → 프로젝트 소개·구조·실행 방법)

생성 (루트):
`AGENTS.md`, `CLAUDE.md`, `.gitignore`, `.gitattributes`, `.editorconfig`, `.env.example`, `compose.yaml`, `ruff.toml`,
`.github/pull_request_template.md`, `.github/workflows/pr-check.yml`, `docs/evidence/FGL-01.md`

생성 (frontend, `create-next-app@latest`로 생성 후 수정):
- 도구 생성: `package.json`, `package-lock.json`, `tsconfig.json`, `eslint.config.mjs`, `next.config.ts`, `app/globals.css`, `app/favicon.ico`, `.gitignore`, `AGENTS.md`
- 작성/수정: `app/layout.tsx`, `app/page.tsx`, `app/health/live/route.ts`, `app/health/ready/route.ts`, `lib/api/config.ts`, `Dockerfile`, `.dockerignore`
- 삭제(템플릿 기본 파일): `README.md`, `public/*.svg`
- `.gitkeep`: `components/{ui,layout,movie,ticket,kino}`, `lib/{types,auth}`, `public`, `tests`

생성 (services/web, ai, game 공통): `app/main.py`, `app/api/health.py`, `app/core/config.py`, `tests/test_health.py`, `requirements.txt`, `requirements-dev.txt`, `Dockerfile`, `.dockerignore`, `__init__.py`
- web 추가: `app/core/db.py`, `app/{models,schemas,repositories,services,clients}/__init__.py`, `tests/conftest.py`, `alembic.ini`, `migrations/` (`alembic init` 생성 후 `env.py`를 설정과 연결)

생성 (`.gitkeep`만): `infrastructure/terraform/{bootstrap,demo}`, `deploy/k8s/{base,overlays/demo,storage}`, `deploy/{argocd,monitoring}`, `docs/{contracts,decisions,runbooks}`

## 2. 개발 도구와 패키지 버전

| 도구 | 버전 |
|---|---|
| Git | 2.55.0.windows.3 |
| Node.js | v24.19.0 |
| npm | 11.17.0 |
| Python | 3.12.10 (`python`), 3.14.7 (`py`) — 프로젝트는 3.12 사용 |
| Docker | 29.8.1 |
| Docker Compose | v5.5.1 |
| GitHub CLI | 2.102.0 |
| Terraform | **미설치** (`terraform: command not found`) |

Frontend: next 16.5.1, react / react-dom 19.3.1, tailwindcss 4.3.3, eslint ^10, eslint-config-next 16.5.1, typescript ^5, server-only (exact, lock 파일에 고정)

Python 런타임 (`requirements.txt`): fastapi 0.166.0, uvicorn[standard] 0.56.0, pydantic 2.14.4, pydantic-settings 2.16.4
- web: + sqlalchemy 2.1.10, alembic 1.20.1
- ai: + boto3 1.44.21

Python 개발 (`requirements-dev.txt`): pytest 9.2.0, httpx2 2.18.1, ruff 0.17.6

Docker 베이스 이미지: `python:3.12-slim`, `node:24-alpine`

GitHub Actions: checkout@v7, setup-node@v7, setup-python@v7, setup-buildx-action@v4, build-push-action@v7 (각 저장소 latest release 기준)

## 3. 실제 실행한 명령

```bash
# 사전 점검
git status; git remote -v                      # 로컬 경로 비어 있음, Git 미초기화
gh auth status; gh repo list Foglio-Archive    # Foglio-Archive/foglio 확인
git clone https://github.com/Foglio-Archive/foglio.git foglio
git checkout -b infra/FGL-01-repo-setup

# Frontend
npx create-next-app@latest frontend --ts --tailwind --eslint --app --no-src-dir --use-npm --import-alias "@/*" --yes --disable-git
npm install --save-exact server-only
rm -rf .next next-env.d.ts tsconfig.tsbuildinfo && npm ci
npm run lint; npm run typecheck; npm run build

# Python (web, ai, game 각각)
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/alembic init migrations          # web
DATABASE_URL=sqlite:///./tmp_check.db alembic upgrade head   # web, 마이그레이션 환경 동작 확인
ruff check .; ruff format --check .; python -m pytest -q

# Docker
docker compose config --quiet
docker compose up --build -d
docker compose down -v && docker compose up --build -d   # 볼륨 초기화 후 재검증
docker compose ps
docker compose logs --tail=100
Invoke-WebRequest http://localhost:{3000,8000,8001,8002}/... (아래 표)
docker compose exec web sh -c 'id; ls -la /data'
docker compose exec frontend id
docker compose exec ai sh -c 'id; ls /data; env | grep -c DATABASE_URL'
docker compose exec frontend sh -c 'grep -rl "web:8000\|INTERNAL_URL" .next/static public | wc -l'
```

## 4. 서비스별 빌드 및 Health Check 결과

`docker compose config --quiet`: 오류 없음

`docker compose up --build -d`: 4개 이미지 빌드 성공, 4개 컨테이너 모두 `healthy`

| 서비스 | 상태 | 포트 바인딩 | 이미지 크기 |
|---|---|---|---|
| frontend | Up (healthy) | 0.0.0.0:3000→3000 | 293MB |
| web | Up (healthy) | 127.0.0.1:8000→8000 | 296MB |
| ai | Up (healthy) | 127.0.0.1:8001→8000 | 311MB |
| game | Up (healthy) | 127.0.0.1:8002→8000 | 253MB |

| 엔드포인트 | HTTP | 응답 |
|---|---|---|
| http://localhost:3000/health/live | 200 | `{"status":"ok"}` |
| http://localhost:3000/health/ready | 200 | `{"status":"ok"}` |
| http://localhost:8000/api/health/live | 200 | `{"status":"ok"}` |
| http://localhost:8000/api/health/ready | 200 | `{"status":"ok","database":"ok"}` |
| http://localhost:8001/api/health/live | 200 | `{"status":"ok"}` |
| http://localhost:8001/api/health/ready | 200 | `{"status":"ok"}` |
| http://localhost:8002/api/health/live | 200 | `{"status":"ok"}` |
| http://localhost:8002/api/health/ready | 200 | `{"status":"ok"}` |
| http://localhost:3000/ | 200 | 홈페이지 (Foglio, 초기 구성 상태) |

추가 확인:
- 실행 사용자: web/ai/game `uid=10001(app)`, frontend `uid=1000(node)` — 모두 non-root
- web: `/data/foglio.db` 생성됨 (소유자 app, `web-data` 볼륨)
- ai: `/data` 없음, `DATABASE_URL` 환경변수 없음 (game도 동일 구성)
- 브라우저용 정적 파일(`.next/static`, `public`)과 홈페이지 HTML에 `web:8000` / `INTERNAL_URL` 문자열 0건
- `docker compose logs --tail=100`에서 error/exception/traceback 0건
- 외부 API 키 없이(.env 미생성) 전체 Health Check 통과

## 5. 단위 테스트 및 lint 결과

| 대상 | 명령 | 결과 |
|---|---|---|
| frontend | `npm run lint` | 통과 (출력 없음) |
| frontend | `npm run typecheck` | 통과 |
| frontend | `npm run build` | 성공 (`/health/*` 동적, `/` 정적) |
| web | `ruff check .` / `ruff format --check .` | All checks passed / 15 files already formatted |
| web | `pytest -q` | 3 passed (live, ready, DB 장애 시 503) |
| ai | ruff check / format | All checks passed / 8 files already formatted |
| ai | `pytest -q` | 2 passed |
| game | ruff check / format | All checks passed / 8 files already formatted |
| game | `pytest -q` | 2 passed |
| CI | `pr-check.yml` | YAML 파싱만 확인. **GitHub Actions에서 실제 실행은 하지 않음** (push 전) |

## 6. 발견된 오류와 해결 방법

1. **Ruff import 정렬(I001) 3건** — 루트에서 `ruff check services` 실행 시 `app`을 서드파티로 인식. `ruff.toml`에 `[lint.isort] known-first-party = ["app"]` 추가로 해결.
2. **pytest 경고** — `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2`. 개발 의존성을 `httpx==0.29.0` → `httpx2==2.18.1`로 교체, 경고 0건.
3. **clean 상태 typecheck 실패** — `.next/`가 없으면 `tsc --noEmit`이 `Cannot find name 'LayoutProps'`로 실패 (CI 환경과 동일 조건). `typecheck` 스크립트를 `next typegen && tsc --noEmit`으로 변경 후 clean 상태에서 재검증 통과.
4. 템플릿의 `next/font/google`(Geist)은 빌드 시 Google Fonts 네트워크 접근이 필요해 제거하고 시스템 폰트 사용.

## 7. 미완료 사항

- **Terraform 미설치**: 버전 확인 불가. 이번 범위에 Terraform 코드는 없음(디렉터리만 생성). 후속 작업 전 설치 필요.
- **GitHub Actions 실제 실행 미검증**: 원격 push 전이므로 `pr-check.yml`은 로컬 YAML 파싱만 확인.
- Alembic 마이그레이션 리비전 없음 (스키마는 제외 범위). 컨테이너 시작 시 `alembic upgrade head` 자동 실행은 첫 마이그레이션 추가 시 결정.
- Frontend → 백엔드 실제 호출 코드는 없음. `lib/api/config.ts`(server-only)에 내부 URL 설정만 준비.
- Docker 최적화 전후 측정, ECR 등록, EKS/Argo CD는 범위 외(후속 작업).

## 8. Git 변경사항 및 다음 작업 제안

- 브랜치 `infra/FGL-01-repo-setup`에서 작업. 기존 `main`/원격 브랜치는 변경하지 않음.
- 커밋·원격 push·PR 생성·`main` 병합은 수행하지 않음 (사용자 확인 대기).

다음 작업 제안:
1. 브랜치 push 후 PR 생성 → `pr-check.yml` 실제 실행 결과 확인
2. Terraform 설치 및 `infrastructure/terraform/bootstrap` (State 백엔드) 설계
3. `docs/contracts/`에 Frontend↔Web/AI/Game API 계약 및 내부 서비스 인증 방식 정의
4. Web 서비스 첫 DB 스키마와 Alembic 리비전
5. Docker 이미지 크기 최적화 측정 및 ECR 수동 등록
