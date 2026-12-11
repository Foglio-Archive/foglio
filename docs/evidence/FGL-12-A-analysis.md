# MISSION 01, 02 A 담당 분석: Frontend, Game

- 작성일: 2026-12-10
- 담당: A (Frontend, Game 패키징)
- 범위: 강사 MISSION 01(서비스 분석, AS-IS와 TO-BE 비교, 이관 전 정상 동작)과 MISSION 02(Dockerfile 이해)의 A 몫
- 기준: `main`과 열린 PR #31(Game 요청 출처 검사), #34(A 매니페스트). 열린 PR 내용은 병합 전이라 그렇게 표시한다.

## 1. 서비스 분석표

AS-IS는 신규 Foglio 로컬 Compose다. 이 프로젝트는 처음부터 새로 만든 서비스라 이전 EC2 운영 이력이 없다. 이 점을 강사 MISSION 01의 대체 인정 여부와 함께 확인받기로 했다(노션 08 13.2).

### 1-1. Frontend

| 항목 | 내용 | 근거 |
| --- | --- | --- |
| 시작 명령 | `node server.js` (Next.js standalone 출력) | `frontend/Dockerfile` |
| 포트 | 컨테이너 3000. Compose 호스트 3000, EKS Service 3000 | `compose.yaml`, `deploy/k8s/base/frontend/service.yaml` |
| 환경변수 이름 | `WEB_INTERNAL_URL`, `AI_INTERNAL_URL`, `GAME_INTERNAL_URL`(빌드 때 rewrites 목적지, 실행 때 서버 컴포넌트와 Route Handler의 백엔드 주소), `APP_ENV`, `PUBLIC_BASE_URL`, `NODE_ENV`, `HOSTNAME`, `PORT`, `NEXT_TELEMETRY_DISABLED` | `frontend/Dockerfile`, `frontend/next.config.ts`, `frontend/lib/api/config.ts` |
| 데이터 | 저장하는 데이터 없음. 로그인 상태는 Web이 발급한 쿠키를 브라우저가 들고 다닌다 | `compose.yaml`(볼륨 없음) |
| 외부 의존성 | Web, AI, Game 내부 API. 브라우저가 TMDB 이미지(`image.tmdb.org`)와 YouTube 예고편을 직접 받는다 | `frontend/next.config.ts` |
| AWS 의존성 | 직접 호출 없음. EKS에서는 ECR 이미지와 ALB를 쓴다 | 매니페스트 |
| 상태 확인 | `/health/live`, `/health/ready` | `frontend/app/health/` |

이관 위험:

- rewrites 목적지가 빌드 결과(`.next/routes-manifest.json`)에 굳는다. Compose용 이미지(`http://web:8000`)를 EKS에 그대로 올리면 `/api` 요청이 갈 곳이 없다. EKS용 이미지는 `foglio-*.foglio.svc.cluster.local:8000` 주소를 build arg로 넣어 따로 빌드한다(노션 UPD-022 8-1, 9장).
- `/health/ready`는 백엔드 연결을 보지 않는다. Pod가 Ready여도 로그인이나 키노가 실패할 수 있어서 배포 확인은 실제 기능 요청으로 한다.
- Web 쿠키는 개발 환경이 아니면 `Secure`다. HTTP ALB에서는 로그인이 안 되므로 로그인 시연은 Chrome에서 `kubectl port-forward`로 연 `http://localhost:3000`에서 한다.
- 개발 장비는 arm64 Mac이고 EKS 노드는 amd64다. 이미지는 `--platform linux/amd64`로 빌드해야 한다.

### 1-2. Game

| 항목 | 내용 | 근거 |
| --- | --- | --- |
| 시작 명령 | `uvicorn app.main:app --host 0.0.0.0 --port 8000`. EKS에서는 `--workers 1`을 명시한다 | `services/game/Dockerfile`, `deploy/k8s/base/game/deployment.yaml` |
| 포트 | 컨테이너 8000. Compose 호스트 루프백 8002, EKS Service 8000 | `compose.yaml`, `deploy/k8s/base/game/service.yaml` |
| 환경변수 이름 | `APP_ENV`, `WEB_INTERNAL_URL`, `AI_INTERNAL_URL`, `GAME_INTERNAL_AUTH_HEADER`, `GAME_WEB_INTERNAL_TOKEN`, `GAME_AI_INTERNAL_TOKEN`, `PUBLIC_BASE_URL`(요청 출처 검사, PR #31) | `services/game/app/core/config.py`, PR #31 |
| 데이터 | 퀴즈 세션과 생성 횟수를 프로세스 메모리에 둔다. 세션은 30분 뒤 만료된다. 볼륨 없음 | `services/game/app/quiz.py` |
| 외부 의존성 | Web 내부 API(인증 확인, 퀴즈 사실 조회), AI 내부 API(문제 생성) | `services/game/app/clients.py`, `docs/contracts/FGL-10-game.md` |
| AWS 의존성 | 직접 호출 없음. 문제 생성은 AI를 거쳐 Bedrock을 쓴다 | `services/game/requirements.txt` |
| 상태 확인 | `/api/health/live`, `/api/health/ready` | `services/game/app/api/health.py` |

이관 위험:

- 세션이 메모리에 있어서 replica나 worker가 2개 이상이면 다른 Pod로 간 요청이 세션을 못 찾는다. 그래서 replica 1, worker 1, `Recreate`로 둔다. Pod를 교체하면 진행 중인 퀴즈는 사라진다.
- 내부 토큰이 비어 있어도 ready는 200이다. Secret 주입 뒤에는 실제 퀴즈 생성으로 확인해야 한다.
- 서비스 루트(`/`)는 404다. ALB 대상 그룹의 상태 확인 경로를 기본값으로 두면 Pod가 비정상으로 표시되므로 Service에 `/api/health/ready`를 지정했다(PR #34).

## 2. AS-IS와 TO-BE 비교

TO-BE는 저장소 매니페스트 기준이고 EKS 배포 전이다.

| 항목 | AS-IS (로컬 Compose) | TO-BE (EKS) |
| --- | --- | --- |
| 실행과 이미지 | 로컬에서 빌드한 이미지 | ECR 이미지를 digest로 지정 |
| 서비스 찾기 | Compose 서비스 이름(`web`, `ai`, `game`) | ClusterIP Service DNS(`foglio-web.foglio.svc.cluster.local` 등) |
| 외부 노출 | Frontend만 호스트 3000. 백엔드는 `127.0.0.1`에만 연다 | ALB가 `/api/ai`, `/api/game`, `/api`, `/` 순서로 나눈다. 팀원 IP만 허용 |
| 설정 주입 | `.env`와 Compose 기본값 | ConfigMap `foglio-config`, Secret, Deployment env |
| 인증과 권한 | 내부 토큰은 `.env`. AWS 호출은 개인 개발 신원 | 내부 토큰은 Secret. AI의 Bedrock 호출은 Pod Identity |
| 데이터 | Web만 Docker 볼륨 `web-data` | Web만 EBS PVC. Frontend, Game은 저장 없음 |
| 아키텍처 | 개발 장비 그대로(arm64) | linux/amd64 노드 |
| 운영 확인 | `docker compose ps`, `logs` | `kubectl`, Grafana |
| 배포 | 수동 `docker compose up` | Git 변경 뒤 Argo CD 수동 Sync |

## 3. 이관 전 정상 동작 (2026-12-10 23:15 KST)

main에 PR #32, #33을 합친 로컬 Compose에서 측정했다. 4개 컨테이너 모두 `healthy`였다.

```text
SERVICE    STATUS                 PORTS
ai         Up 3 hours (healthy)   127.0.0.1:8001->8000/tcp
frontend   Up 2 hours (healthy)   0.0.0.0:3000->3000/tcp
game       Up 3 hours (healthy)   127.0.0.1:8002->8000/tcp
web        Up 3 hours (healthy)   127.0.0.1:8000->8000/tcp
```

| 요청 | 응답 |
| --- | --- |
| Frontend `/health/live`, `/health/ready` | 200, 200 |
| Web `:8000/api/health/live`, `/api/health/ready` | 200, 200 |
| AI `:8001/api/health/live`, `/api/health/ready` | 200, 200 |
| Game `:8002/api/health/live`, `/api/health/ready` | 200, 200 |
| Frontend를 거친 `/api/health/ready` (Web으로 감) | 200 |
| Frontend를 거친 `/internal/x`, `/metrics` | 404, 404 (공개 경로가 아님) |
| 각 백엔드 루트 `/` | 404 |

같은 Compose에서 로그인, 키노, 취향 분석, 퀴즈 5문항의 실제 동작은 `docs/evidence/FGL-10-A-taste.md`(PR #33)에 기록했다.

## 4. Dockerfile 설명 (MISSION 02)

두 Dockerfile은 B가 저장소를 구성할 때(FGL-01) 처음 작성했다. A는 Frontend에 rewrites용 build arg를 추가했다. 두 이미지의 v1과 v2 비교는 `docs/evidence/FGL-12-A.md`에 있다.

### 4-1. Frontend

```dockerfile
FROM node:24-alpine AS deps          # 작은 Alpine 기반. 의존성 설치만 하는 단계
WORKDIR /app
COPY package.json package-lock.json ./   # 소스보다 먼저 복사해 lockfile이 같으면 설치 레이어를 캐시로 재사용
RUN npm ci                           # lockfile 그대로 설치

FROM node:24-alpine AS builder       # 빌드 단계를 분리해 빌드 도구가 실행 이미지에 남지 않게 함
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
ARG WEB_INTERNAL_URL=http://web:8000      # rewrites 목적지는 빌드 때 굳으므로 build arg로 받는다
ARG AI_INTERNAL_URL=http://ai:8000        # 기본값은 Compose 서비스 이름. EKS용은 클러스터 주소로 바꿔 빌드
ARG GAME_INTERNAL_URL=http://game:8000
ENV WEB_INTERNAL_URL=$WEB_INTERNAL_URL \
    AI_INTERNAL_URL=$AI_INTERNAL_URL \
    GAME_INTERNAL_URL=$GAME_INTERNAL_URL
COPY --from=deps /app/node_modules ./node_modules
COPY . .                             # .dockerignore가 node_modules, .next, .env*, tests를 뺀다
RUN npm run build                    # output: standalone으로 실행에 필요한 파일만 모은다

FROM node:24-alpine                  # 실행 단계. 소스와 개발 의존성이 없다
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static   # standalone에 빠지는 정적 파일
COPY --from=builder --chown=node:node /app/public ./public
USER node                            # root가 아닌 기본 node 사용자로 실행
EXPOSE 3000
CMD ["node", "server.js"]
```

### 4-2. Game

```dockerfile
FROM python:3.12-slim AS builder     # slim으로 크기를 줄이고 빌드 단계를 분리
RUN python -m venv /opt/venv         # 가상환경째로 실행 단계에 넘기기 위해
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt .              # 코드보다 먼저 복사해 의존성이 같으면 캐시 재사용
RUN pip install --no-cache-dir -r requirements.txt   # pip 다운로드 캐시를 이미지에 남기지 않음

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH   # .pyc 미생성, 로그 즉시 출력
RUN useradd --system --uid 10001 --no-create-home app   # 고정 UID의 전용 사용자. 매니페스트 runAsUser와 맞춘다
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY app ./app                       # 실행에 필요한 코드만. tests, .env*는 .dockerignore로 제외
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

위 블록에는 설명용으로 줄 끝 주석을 달았다. Docker는 줄 끝 `#` 주석을 지원하지 않으니 그대로 빌드하면 안 된다. 실제 파일은 저장소의 Dockerfile을 본다.

## 5. 확인이 남은 것

- 이전 EC2 운영 이력이 없는 상태에서 로컬 Compose를 AS-IS로 인정하는지(강사 확인).
- Game `PUBLIC_BASE_URL` 출처 검사는 PR #31 병합 뒤 main에 들어간다.
- EKS 실제 동작(Service DNS, ALB 상태 확인 경로 반영, Secret 주입 뒤 퀴즈 생성)은 클러스터 생성 뒤 확인한다.
