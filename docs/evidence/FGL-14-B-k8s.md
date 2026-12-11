# FGL-14-B Web/AI Kubernetes 매니페스트와 스토리지

- 담당: B(상준). 작업일: 2026-12-11 (KST)
- 브랜치: `infra/FGL-14-k8s-b`(origin/main `833d53d`에서 분기)
- 범위: 매니페스트 작성과 오프라인 정적 검증만 했다.
  - **kubectl apply, 이미지 빌드·Push, Argo CD 설치·Sync, AWS 변경은 하지 않았다.**
  - 실제 Secret 값과 IP는 이 PR에 없다.
- 기준 자료: Notion 05 설계(4·6·7장), UPD-022 9·10장, A PR #34(`67f8a9c`), PR #37(`a413040`), B PR #41(`207c196`)

## 1. 신규 파일

| 경로 | 리소스 |
|---|---|
| `deploy/k8s/base/common/` | ConfigMap `foglio-config` (`APP_ENV=production`, `PUBLIC_BASE_URL=http://localhost:3000`). A Frontend/Game이 참조하는 공통 설정 |
| `deploy/k8s/base/web/` | ServiceAccount `foglio-web`, ConfigMap `foglio-web-config`, PVC `foglio-db`, Deployment, Service |
| `deploy/k8s/base/ai/` | ServiceAccount `foglio-ai`, ConfigMap `foglio-ai-config`, Deployment, Service |
| `deploy/k8s/storage/` | StorageClass `foglio-gp3` |
| `deploy/k8s/SECRETS.md` | Secret 이름, 키 목록, 생성 절차(값 없음) |

A 파일(PR #34의 `namespace.yaml`, `base/kustomization.yaml`, frontend, game, ingress)은 이 브랜치에 없고 수정하지 않았다. Namespace는 A의 `namespace.yaml`과 Application의 `CreateNamespace=true`를 재사용하고, 중복 선언하지 않았다.

## 2. 구현 내용

### 2.1 ServiceAccount (FGL-14-B-01)

- `foglio/foglio-web`, `foglio/foglio-ai`를 만든다. PR #41 `pod_identity.tf`의 association 2개와 이름·namespace가 같다(검사 PASS).
- Frontend/Game용 ServiceAccount나 AWS 권한은 추가하지 않았다(기본 SA 사용).
- 정적 AWS 키는 없다. AI 설정 주석대로 boto3 기본 체인이 Pod Identity Agent에서 자격 증명을 받는다.

### 2.2 스토리지 (FGL-14-B-02)

- StorageClass `foglio-gp3`: 05 설계 6장 YAML과 같다.
  - `ebs.csi.eks.amazonaws.com`, gp3, `encrypted: "true"`
  - `WaitForFirstConsumer`, Retain, 확장 허용
  - `eks.amazonaws.com/compute-type=auto` 토폴로지
- PVC `foglio-db`: 10Gi, RWO, `foglio-gp3`
  - Argo CD `Prune=false,Delete=false`로 prune과 Application 삭제에서 보호한다.
- SQLite
  - `DATABASE_URL=sqlite:////data/foglio.db`이고 PVC를 `/data`에 마운트한다. DB, WAL, SHM이 같은 볼륨에 생긴다.
  - Web은 replica 1, `Recreate`로 SQLite 동시 쓰기를 막는다.
  - 볼륨 권한은 `fsGroup: 10001`(이미지 사용자 uid 10001), `fsGroupChangePolicy: OnRootMismatch`로 맞춘다.

### 2.3 Web (FGL-14-B-03)

코드와 맞춘 값:

| 항목 | 값 | 근거 |
|---|---|---|
| 포트 | 8000 (`http`) | Dockerfile `EXPOSE 8000`, uvicorn `--port 8000` |
| 시작 | 이미지 CMD 그대로(`prestart` → `uvicorn`, 1 worker) | `app/prestart.py` |
| Probe | startup `/api/health/live` 5초×30, readiness `/api/health/ready` 5초×3, liveness `/api/health/live` 10초×3 | `main.py` `prefix="/api"`, `health.py` |
| readiness 내용 | DB 연결과 alembic head 확인. TMDB 호출 없음 | `health.py` |
| 자원 | 요청 250m / 512Mi, 제한 1000m / 1Gi | 05 설계 4장 |
| 환경 변수 | `foglio-config` + `foglio-web-config` + Secret `foglio-web-secrets` | 모든 키가 Web `Settings` 필드다(검사 PASS) |

- 보안: runAsNonRoot(10001/10001), `allowPrivilegeEscalation: false`, `capabilities drop ALL`, seccomp RuntimeDefault, `readOnlyRootFilesystem: true`
  - 쓰기 경로는 `/data`(PVC)와 `/tmp`(emptyDir 64Mi)뿐이다.
- Service는 ClusterIP 8000이고 `alb.ingress.kubernetes.io/healthcheck-path: /api/health/ready`를 붙였다(A 10-2 요청).
- `TRUST_FORWARDED_FOR=false`: ALB와 프록시 신뢰 경계를 검증한 뒤에 바꾼다.

### 2.4 AI (FGL-14-B-04)

- 포트 8000. Probe는 Web과 같은 경로다(AI `health.py`는 설정만 확인하고 Bedrock을 호출하지 않는다).
- 자원: 요청 200m / 256Mi, 제한 1000m / 768Mi. `RollingUpdate`, replica 1, 종료 유예 120초(Kino SSE `kino_deadline_seconds` 90초 + Web 세션 확인 최대 5초 + 여유).
- 현재 main의 AI Provider는 Bedrock뿐이다(`bedrock_region`, `bedrock_model_id`, OpenAI 설정 없음).
  - ConfigMap: `BEDROCK_MODEL_ID=global.amazon.nova-2-lite-v1:0`, `BEDROCK_REGION=ap-northeast-2`. PR #41 IAM 정책과 같은 모델이다(MISSION 05 경로 유지).
  - 미병합 OpenAI 전환 브랜치는 반영하지 않았다.
- `WEB_INTERNAL_URL=http://foglio-web.foglio.svc.cluster.local:8000`
- 보안 설정은 Web과 같다(PVC 없음).

### 2.5 Secret (FGL-14-B-05, `deploy/k8s/SECRETS.md`)

소스 조사 결과(`services/*/app/core/config.py`, `compose.yaml`, main `.env.example`):

| Secret | 키 |
|---|---|
| `foglio-web-secrets` | `TMDB_API_TOKEN`, `OTP_HMAC_SECRET`(32자 이상), `AI_WEB_INTERNAL_TOKEN`, `GAME_WEB_INTERNAL_TOKEN`, `SES_FROM_EMAIL` |
| `foglio-ai-secrets` | `AI_WEB_INTERNAL_TOKEN`, `GAME_AI_INTERNAL_TOKEN` |
| `foglio-game-internal`(A 계약) | `GAME_WEB_INTERNAL_TOKEN`, `GAME_AI_INTERNAL_TOKEN` |
| `monitoring/grafana-admin`(A 계약) | `admin-user`, `admin-password` |

- **JWT 서명 키와 OpenAI 키는 현재 코드에 없다.** 세션은 DB를 쓰고, AI는 Bedrock만 쓴다.
- `SES_FROM_EMAIL`은 개인 주소라 ConfigMap이 아니라 Secret에 둔다.
- 생성 절차: 저장소 밖 env 파일로 `kubectl create secret --from-env-file`. 값은 출력하지 않고 키 이름과 공유 토큰 해시만 확인한다.

## 3. 정적 검증 (FGL-14-B-06)

| 명령 | 결과 |
|---|---|
| `kubectl kustomize deploy/k8s/base/common` | exit 0, 1개 |
| `kubectl kustomize deploy/k8s/base/web` | exit 0, 5개 |
| `kubectl kustomize deploy/k8s/base/ai` | exit 0, 4개 |
| `kubectl kustomize deploy/k8s/storage` | exit 0, 1개 |
| A PR #34(`67f8a9c`) 임시 worktree 병합 | 충돌 0. `frontend`, `game`, `ingress` 렌더 exit 0 |

kubectl은 v1.36.1, Kustomize는 v5.8.1이다. 임시 worktree는 검사 뒤 삭제했고 커밋하지 않았다.

렌더 결과 전체(B + A frontend/game/ingress)에 PyYAML 계약 검사를 돌렸다. **75/75 PASS.** 주요 항목:
- Deployment selector ⊆ Pod label, Service selector 일치, Service targetPort 이름 존재
- Probe port 이름 존재. Web/AI Probe 경로가 코드 라우트(`/api` + `/health/live|ready`)에 있음
- non-root, privilege escalation 없음, drop ALL, seccomp, amd64 nodeSelector(4개 앱)
- 이미지 저장소 이름이 PR #41 `ecr.tf`의 4개 중 하나이고 `@sha256:` digest 형식
- Web/AI ServiceAccount = Pod Identity association
- envFrom ConfigMap이 렌더됨. Secret이 SECRETS.md에 있음. 모든 env 키가 각 서비스 `Settings` 필드임
- A Frontend/Game의 `foglio-config.APP_ENV`, `PUBLIC_BASE_URL` 참조를 B ConfigMap이 제공함. Game의 `foglio-game-internal` 키 2개가 SECRETS.md에 있음
- PVC → StorageClass 렌더, `DATABASE_URL` 디렉터리 = 마운트 경로 `/data`, Web replica 1 + Recreate
- A Ingress 4개 경로의 backend Service와 port가 실제 Service와 일치
- 모든 Service가 ClusterIP. Secret 객체는 렌더되지 않음

**미수행:** Kubernetes OpenAPI 스키마 검증(kubeconform 등)은 하지 않았다. 도구와 스키마를 내려받아야 하는데 승인받지 않았다. 클러스터가 생기면 `kubectl apply --dry-run=server`로 확인한다.

### 3.1 이미지 URI 계약

- B는 `871528008257.dkr.ecr.ap-northeast-2.amazonaws.com/foglio-{web,ai}@sha256:REPLACE`로 저장소 경로를 확정했다.
- A는 `REPLACE_ECR/foglio-{frontend,game}@sha256:REPLACE`를 쓴다.
- 둘 다 ECR 고유 태그(IMMUTABLE) push 뒤 `describe-images`로 얻은 digest로 바꾼다. 자리표시자가 남으면 Pod가 시작하지 않는다.

## 4. Resource Request 분석 (NodePool `foglio-workload` 4 vCPU / 16 GiB)

| 묶음 | CPU 요청 | 메모리 요청 | 근거 |
|---|---|---|---|
| 앱 4개 | 850m | 1280Mi | 렌더 합계(검사 출력) |
| 모니터링(PR #37 values) | 260m + 노드당 20m | 960Mi + 노드당 32Mi | operator 50/64, reloader 10/32, prometheus 100/512, grafana 50/192, sidecar 10/64, ksm 20/64, node-exporter 20/32(DaemonSet) |
| Argo CD(공식 install.yaml) | 0 | 0 | 공식 매니페스트에는 requests가 없다. 실제 사용량은 실측 필요 |
| **합계(노드 1대)** | **약 1.13 vCPU** | **약 2.2 GiB** | |

- NodePool `limits`는 요청 합계가 아니라 **노드 용량 합계**를 제한한다. 4 vCPU면 예를 들어 4 vCPU 노드 1대나 2 vCPU 노드 2대까지다.
- 노드 allocatable은 kubelet 예약분을 뺀 값이므로 요청 약 1.13 vCPU / 2.2 GiB는 상한 안에 들어갈 것으로 본다.
- 제한(limits) 합계는 앱만 4 vCPU / 약 3.3 GiB로 오버커밋이다. 동시 부하 때 CPU throttling이 생길 수 있다.
- Argo CD는 requests가 없어 스케줄링에는 잡히지 않지만 실제 메모리를 쓴다.
- **부족 여부는 추정이다.** 클러스터에서 `kubectl describe nodes`(Allocated resources)와 Pending Pod로 확인한다.

## 5. A 작업과의 호환

| 항목 | 결과 |
|---|---|
| PR #34 병합 충돌 | 없음 |
| `foglio-config`(APP_ENV, PUBLIC_BASE_URL) | B가 제공. 키 일치 |
| `foglio-game-internal` | SECRETS.md에 키 2개. 값은 Web/AI 토큰과 같게 |
| Ingress backend `foglio-web:8000`, `foglio-ai:8000` | 일치 |
| Service 이름·포트(UPD-022 9장) | 일치 |
| A `base/kustomization.yaml`(주석 "Web과 AI 리소스는 B가 추가한다") | A 파일이라 수정하지 않았다. Argo CD Application은 디렉터리별 path를 쓰므로 배포에 필요하지 않다. 로컬 전체 렌더용으로 `common`, `web`, `ai`를 추가할지는 A와 협의 |
| PR #37 | 클러스터 범위 차트는 B Sync. `grafana-admin`은 B가 생성(SECRETS.md) |

## 6. 보안 점검

- Secret 객체, 실제 값, 개인 이메일, 공인 IP 없음. B CIDR은 A IngressClassParams의 `REPLACE_B_CIDR` 그대로다(FGL-15 문서 참고).
- 4개 Service 모두 ClusterIP. LoadBalancer, NodePort, hostPath, privileged 없음.
- Web/AI는 읽기 전용 루트 파일시스템이고, 쓰기 경로는 PVC와 `/tmp`뿐이다.

## 7. 협의 필요

1. **SES 미설정이면 Web이 시작하지 않는다.**
   - Web `Settings`는 비개발 환경(`APP_ENV=production`)에서 `MAIL_PROVIDER=ses`, `SES_FROM_EMAIL`, 32자 이상 `OTP_HMAC_SECRET`을 요구한다.
   - 하나라도 없으면 ValueError로 기동이 실패한다.
   - SES identity를 정하거나, 시연용 대안을 팀이 정해야 한다. 05 설계는 운영 mock을 금지한다.
2. A `base/kustomization.yaml`에 `common`, `web`, `ai`를 추가할지(A 소유 파일)
3. B ALB CIDR 전달 방식(FGL-15 문서)

## 8. 클러스터에서 검증할 항목

- `kubectl apply --dry-run=server`(스키마)
- PVC Bound(첫 Pod 배치 뒤)
- `/data` 쓰기와 WAL 생성, Web Pod 재생성 뒤 데이터 유지
- readOnlyRootFilesystem에서 Web/AI 기동(prestart, alembic, boto3)
- AI Pod에서 Pod Identity로 Bedrock 실제 호출
- Web/AI readiness와 ALB 대상 그룹 정상 상태
- 노드 allocatable 대비 요청 합계, Pending 여부, NodePool 상한 동작
