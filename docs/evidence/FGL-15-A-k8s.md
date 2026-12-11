# FGL-15-A Kubernetes 기본 매니페스트 증적

## 1. 범위와 설계 출처

2026-12-10 기준 A 담당인 Namespace, Frontend와 Game의 Deployment 및 Service, ALB Ingress 리소스를 작성했다. 이미지와 접근 허용 CIDR은 자리표시자다. 이 상태는 배포 준비용이며 실행 가능한 배포 완료 상태를 뜻하지 않는다. 실제 클러스터 및 AWS 명령은 실행하지 않았다.

| 출처 | 적용 항목 |
| --- | --- |
| [05. AWS 인프라 및 배포 설계 v1.3](https://www.notion.so/431830794ccf819ca021ce6da5ef1b5d), 4장, 5장, 7장 | 서비스 포트, 단일 replica, 리소스, 프로브, 종료 유예, ALB 경로와 idle timeout |
| UPD-022 A/B 합의, 이번 작업의 확정 지시 | A는 Namespace, Frontend, Game, Ingress 담당. Web, AI, 저장소, 설정값, ServiceAccount, overlay, Argo CD는 B 담당 |
| [FGL-10-game.md](../contracts/FGL-10-game.md), 2장, 3장 | Game 단일 replica 및 worker, 메모리 세션 소실, 내부 인증 헤더와 토큰 이름 |
| [FGL-09-internal.md](../contracts/FGL-09-internal.md), 2장, 3장 | 내부 API 외부 노출 제외와 서비스 토큰 분리 |
| `services/game/app/core/config.py`, `.env.example`, `compose.yaml` | 실제 Game 설정 이름 및 Frontend 실행 환경변수 |
| `frontend/Dockerfile`, `services/game/Dockerfile` | 포트 3000/8000, 실행 사용자, standalone 빌드 |
| [AWS Auto Mode IngressClassParams](https://docs.aws.amazon.com/eks/latest/userguide/auto-configure-alb.html) | API 그룹, 컨트롤러, scheme, targetType, inboundCIDRs, ALB 속성 |
| [Next.js standalone 문서](https://nextjs.org/docs/app/api-reference/config/next-config-js/output) | 빌드 시 설정을 읽고 server.js에 직렬화하는 동작 |

UPD-022 원문 행의 별도 대조는 미확인이다. A/B 범위는 이번 작업에서 제공한 확정 지시를 적용했다. 참고 계약의 내부 연동 일부에는 B 확정 전 제안 표기가 남아 있으므로 토큰 및 헤더의 양측 일치는 통합 전 확인해야 한다.

## 2. 파일별 역할

아래 경로는 `deploy/k8s/base/`를 기준으로 한다.

| 파일 | 역할 |
| --- | --- |
| `namespace.yaml` | `foglio` Namespace |
| `frontend/deployment.yaml` | `foglio-frontend`, 3000, RollingUpdate, 실행 UID 1000 |
| `frontend/service.yaml` | ClusterIP 3000, Frontend target group readiness 경로 |
| `frontend/kustomization.yaml` | Frontend Deployment와 Service 조합 |
| `game/deployment.yaml` | `foglio-game`, 8000, Recreate, 실행 UID 10001, worker 1 |
| `game/service.yaml` | ClusterIP 8000, Game target group readiness 경로 |
| `game/kustomization.yaml` | Game Deployment와 Service 조합 |
| (저장소 밖) IngressClassParams `foglio-alb` | internet-facing, ipv4, IP target, 허용 CIDR, idle timeout 120초. 11장 참고 |
| `ingress/ingressclass.yaml` | `foglio-alb` 클래스와 `eks.amazonaws.com/alb` 컨트롤러 연결 |
| `ingress/ingress.yaml` | HTTP 80, 클래스 지정, 4개 Prefix 경로 |
| `ingress/kustomization.yaml` | Ingress 관련 3개 리소스 조합 |
| `kustomization.yaml` | namespace와 frontend, game, ingress만 포함. B의 Web/AI 추가 위치를 주석으로 표시 |

루트 `base/.gitkeep`만 제거했다. 다른 빈 디렉터리의 `.gitkeep`은 유지했다. Namespace, IngressClass, IngressClassParams는 클러스터 범위로 두고 Deployment, Service, Ingress에만 `namespace: foglio`를 지정했다. 전역 namespace 변환이 사용자 정의 클러스터 범위 리소스에 namespace를 붙이지 않도록 루트 Kustomization에는 namespace 변환을 설정하지 않았다.

## 3. 실행과 보안 설정

두 Deployment 모두 replica 1, requests CPU 200m와 메모리 256Mi, limits CPU 1000m와 메모리 768Mi를 사용한다. Pod 종료 유예는 60초다. `kubernetes.io/os: linux`, `kubernetes.io/arch: amd64`로 노드를 선택한다.

Pod 보안 설정은 `runAsNonRoot: true`, 이미지 실행 사용자와 같은 UID, `seccompProfile: RuntimeDefault`다. Frontend의 `node:24-alpine` 사용자 UID 1000은 [공식 Node 이미지 정의](https://github.com/nodejs/docker-node/blob/main/24/alpine3.24/Dockerfile)에서 확인했고 Game UID 10001은 Dockerfile에 명시되어 있다. 권한 상승 금지와 capabilities ALL 제거는 컨테이너 보안 설정에 둔다.

Frontend는 Next.js 이미지 최적화 등의 캐시 쓰기를 보존하기 위해 `readOnlyRootFilesystem`을 설정하지 않았다. 읽기 전용 루트 파일시스템에서 실행하는 실험은 수행하지 않았다. Game도 이번 범위에서 읽기 전용 설정은 추가하지 않았다.

Game은 퀴즈 세션을 메모리에 보관한다. replica와 worker를 각각 1로 고정하고 Recreate로 이전 Pod와 새 Pod의 동시 실행을 피한다. 교체 중 서비스 중단과 기존 세션 소실은 허용하는 설계다. Dockerfile을 수정하지 않고 컨테이너 명령에 `--workers 1`을 명시했다.

| 대상 | startup | readiness | liveness |
| --- | --- | --- | --- |
| Frontend | `/health/live`, 5초 x 30회 | `/health/ready`, 5초 x 3회 | `/health/live`, 10초 x 3회 |
| Game | `/api/health/live`, 5초 x 30회 | `/api/health/ready`, 5초 x 3회 | `/api/health/live`, 10초 x 3회 |

각 프로브 timeout은 3초다. 프로브는 이름이 `http`인 컨테이너 포트를 사용한다.

## 4. Frontend 빌드 시점 URL

Next 16.5.1의 `next/dist/docs/app/api-reference/config/next-config-js/output.md`는 `next.config.js`를 `next build`에서 읽고 `server.js`에 직렬화한다고 명시한다. 같은 버전의 `dist/lib/load-custom-routes.js`는 `config.rewrites()`를 호출하고 `dist/build/index.js`는 routes manifest를 작성한다. `dist/server/next-server.js`는 실행 시 그 manifest를 읽는다.

현재 `frontend/next.config.ts`는 rewrites 목적지를 `WEB_INTERNAL_URL`, `AI_INTERNAL_URL`, `GAME_INTERNAL_URL`로 구성한다. 따라서 이 목적지는 빌드 시 고정되며 Pod 실행 환경변수만 바꿔도 다시 계산되지 않는다. 기존 standalone 출력에서는 설정 직렬화 구문을 확인했지만 rewrites가 빈 과거 산출물이므로 이번 설정의 실제 목적지 증거로 사용하지 않았다. 이번 작업에서 새 이미지는 빌드하지 않았다.

EKS 이미지 빌드에는 저장소 루트에서 다음 명령을 사용해야 한다. 아래 명령은 인계용이며 실행하지 않았다.

```bash
docker build --platform linux/amd64 \
  --build-arg WEB_INTERNAL_URL=http://foglio-web.foglio.svc.cluster.local:8000 \
  --build-arg AI_INTERNAL_URL=http://foglio-ai.foglio.svc.cluster.local:8000 \
  --build-arg GAME_INTERNAL_URL=http://foglio-game.foglio.svc.cluster.local:8000 \
  -t REPLACE_ECR/foglio-frontend:eks-v3 -f frontend/Dockerfile frontend
```

빌드 및 게시 후 확인한 digest로 Deployment의 이미지 자리표시자를 교체해야 한다. 실행 시 서버 코드용으로도 같은 이름의 URL 환경변수를 지정했다. `APP_ENV`, `PUBLIC_BASE_URL`은 ConfigMap 참조다. 내부 URL을 `NEXT_PUBLIC_` 변수로 만들지 않았다. ALB는 `/api`를 먼저 백엔드로 보내므로 정상 EKS 요청은 Frontend rewrites까지 오지 않는다.

## 5. Ingress와 지원 여부

| Prefix 경로 순서 | 대상 Service | 포트 |
| --- | --- | --- |
| `/api/ai` | `foglio-ai` | 8000 |
| `/api/game` | `foglio-game` | 8000 |
| `/api` | `foglio-web` | 8000 |
| `/` | `foglio-frontend` | 3000 |

경로 변경은 없으며 `/internal` 및 `/metrics` 전용 규칙을 만들지 않았다. 도메인과 인증서가 없어 HTTP 80만 지정하고 `certificateARNs`, TLS 및 HTTPS 리스너는 설정하지 않았다.

AWS 공식 IngressClassParams 참조에서 `targetType: ip`, `inboundCIDRs`를 지원함을 확인했다. `inboundCIDRs`는 Ingress의 `alb.ingress.kubernetes.io/inbound-cidrs`보다 우선한다. 이 구현은 클래스 필드를 사용하며 Ingress annotation 방식의 Auto Mode 지원 여부는 미확인으로 남긴다. 허용 CIDR 값은 저장소 밖 파일로 관리한다(11장).

서비스별 `alb.ingress.kubernetes.io/healthcheck-path`에 Frontend `/health/ready`, Game `/api/health/ready`를 지정했다. [AWS ALB 안내](https://docs.aws.amazon.com/eks/latest/userguide/auto-configure-alb.html)와 관련 예제를 확인했지만 Auto Mode의 Service별 해당 annotation 적용은 공식 문서에서 확정하지 못했으므로 미확인이다. 실제 target group에 경로가 반영되는지 배포 담당자가 확인해야 한다. 단일 Ingress 전체에 동일 healthcheck 경로를 설정하면 Frontend와 FastAPI 경로 차이를 표현할 수 없으므로 추가하지 않았다.

## 6. B 인계 목록

아래 리소스는 참조만 하며 이번 변경에서 생성하거나 값을 저장하지 않았다.

| B가 만들 리소스 | 이름 | 필요한 키 또는 설정 |
| --- | --- | --- |
| ConfigMap, namespace foglio | `foglio-config` | `APP_ENV`, `PUBLIC_BASE_URL`. Frontend와 Game 모두 두 키 사용 |
| Secret, namespace foglio | `foglio-game-internal` | `GAME_WEB_INTERNAL_TOKEN`, `GAME_AI_INTERNAL_TOKEN` |
| Web Service | `foglio-web` | ClusterIP 8000, target group healthcheck `/api/health/ready` |
| AI Service | `foglio-ai` | ClusterIP 8000, target group healthcheck `/api/health/ready` |

Game에는 `APP_ENV`, `PUBLIC_BASE_URL`, `WEB_INTERNAL_URL`, `AI_INTERNAL_URL`, `GAME_INTERNAL_AUTH_HEADER`, 두 토큰을 전달한다. `PUBLIC_BASE_URL`은 Game 공개 요청의 Origin 검사(PR #31) 기준이다. 값은 팀 합의대로 `http://localhost:3000`이다. URL은 `http://foglio-web.foglio.svc.cluster.local:8000`, `http://foglio-ai.foglio.svc.cluster.local:8000`이다. 헤더 이름은 `X-Foglio-Game-Token`을 사용한다.

B는 Web 및 AI의 대응 토큰과 헤더를 같은 값으로 맞추고 두 Service를 루트 Kustomization에 추가해야 한다. ConfigMap과 Secret은 필수 참조여서 없거나 키가 빠지면 해당 컨테이너를 시작할 수 없다. B 소유인 StorageClass, PVC, ServiceAccount와 overlay는 포함하지 않았다. 2026-12-11 기준 Frontend와 Game의 Argo CD Application 선언은 A가 추가하며 설치와 권한 설정은 B가 담당한다.

## 7. 오프라인 검증 명령과 실제 출력

처음 검증일은 2026-12-10이고, 2026-12-11 11장 변경 뒤 같은 스크립트를 다시 실행했다(이미지 단언은 실제 ECR digest 형식으로 갱신). `kubectl kustomize deploy/k8s/base`는 종료 코드 0으로 7개 리소스를 렌더했다. 별도 스키마 검증이나 클러스터 요청은 수행하지 않았다. PyYAML 6.0.3으로 렌더 결과 전체를 파싱하고 다음 단언문을 실행했다.

```bash
kubectl kustomize deploy/k8s/base | python3 -c '
import json
import re
import sys
import yaml

# 렌더 결과 전체의 소유 범위와 배포 계약을 함께 확인한다.
docs = list(yaml.safe_load_all(sys.stdin))
objects = {(d["kind"], d["metadata"]["name"]): d for d in docs}
expected = {("Namespace", "foglio"), ("IngressClass", "foglio-alb"), ("Ingress", "foglio")}
expected |= {(kind, "foglio-" + name) for kind in ("Deployment", "Service") for name in ("frontend", "game")}
assert len(docs) == len(objects) == 7 and set(objects) == expected
for (kind, name), obj in objects.items():
    meta = obj["metadata"]
    assert meta["labels"]["app.kubernetes.io/part-of"] == "foglio"
    assert meta["labels"]["app.kubernetes.io/name"]
    assert meta.get("namespace") == ("foglio" if kind in ("Deployment", "Service", "Ingress") else None)
for name, port, uid, prefix, strategy in [("frontend", 3000, 1000, "", "RollingUpdate"), ("game", 8000, 10001, "/api", "Recreate")]:
    full = "foglio-" + name
    deploy = objects["Deployment", full]["spec"]
    pod = deploy["template"]["spec"]
    container, = pod["containers"]
    assert deploy["replicas"] == 1 and deploy["strategy"]["type"] == strategy
    assert deploy["selector"]["matchLabels"].items() <= deploy["template"]["metadata"]["labels"].items()
    assert pod["terminationGracePeriodSeconds"] == 60
    assert pod["nodeSelector"] == {"kubernetes.io/os": "linux", "kubernetes.io/arch": "amd64"}
    assert pod["securityContext"] == {"runAsNonRoot": True, "runAsUser": uid, "seccompProfile": {"type": "RuntimeDefault"}}
    assert container["securityContext"] == {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}
    assert re.fullmatch(r"[0-9]{12}\.dkr\.ecr\.ap-northeast-2\.amazonaws\.com/" + full + r"@sha256:[0-9a-f]{64}", container["image"])
    assert container["ports"] == [{"name": "http", "containerPort": port, "protocol": "TCP"}]
    assert container["resources"] == {"requests": {"cpu": "200m", "memory": "256Mi"}, "limits": {"cpu": "1000m", "memory": "768Mi"}}
    for key, path, period, failures in [("startupProbe", "live", 5, 30), ("readinessProbe", "ready", 5, 3), ("livenessProbe", "live", 10, 3)]:
        assert container[key] == {"httpGet": {"path": prefix + "/health/" + path, "port": "http"}, "periodSeconds": period, "failureThreshold": failures, "timeoutSeconds": 3}
    env = {e["name"]: e for e in container["env"]}
    names = {"APP_ENV", "PUBLIC_BASE_URL", "WEB_INTERNAL_URL", "AI_INTERNAL_URL"} | ({"GAME_INTERNAL_URL"} if name == "frontend" else {"GAME_INTERNAL_AUTH_HEADER", "GAME_WEB_INTERNAL_TOKEN", "GAME_AI_INTERNAL_TOKEN"})
    assert set(env) == names
    assert env["APP_ENV"]["valueFrom"]["configMapKeyRef"] == {"name": "foglio-config", "key": "APP_ENV"}
    for svc in (("web", "ai", "game") if name == "frontend" else ("web", "ai")):
        assert env[svc.upper() + "_INTERNAL_URL"]["value"] == "http://foglio-" + svc + ".foglio.svc.cluster.local:8000"
    assert env["PUBLIC_BASE_URL"]["valueFrom"]["configMapKeyRef"] == {"name": "foglio-config", "key": "PUBLIC_BASE_URL"}
    if name != "frontend":
        assert container["command"] == ["uvicorn"]
        assert container["args"] == ["app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
        assert env["GAME_INTERNAL_AUTH_HEADER"]["value"] == "X-Foglio-Game-Token"
        for key in ("GAME_WEB_INTERNAL_TOKEN", "GAME_AI_INTERNAL_TOKEN"):
            assert env[key]["valueFrom"]["secretKeyRef"] == {"name": "foglio-game-internal", "key": key}
    service = objects["Service", full]
    assert service["metadata"]["annotations"]["alb.ingress.kubernetes.io/healthcheck-path"] == prefix + "/health/ready"
    assert service["spec"] == {"type": "ClusterIP", "selector": deploy["selector"]["matchLabels"], "ports": [{"name": "http", "port": port, "targetPort": "http", "protocol": "TCP"}]}
assert ("IngressClassParams", "foglio-alb") not in objects
assert objects["IngressClass", "foglio-alb"]["spec"] == {"controller": "eks.amazonaws.com/alb", "parameters": {"apiGroup": "eks.amazonaws.com", "kind": "IngressClassParams", "name": "foglio-alb", "scope": "Cluster"}}
ingress = objects["Ingress", "foglio"]
assert ingress["spec"]["ingressClassName"] == "foglio-alb"
assert json.loads(ingress["metadata"]["annotations"]["alb.ingress.kubernetes.io/listen-ports"]) == [{"HTTP": 80}]
assert set(ingress["metadata"]["annotations"]) == {"alb.ingress.kubernetes.io/listen-ports"}
assert set(ingress["spec"]) == {"ingressClassName", "rules"}
rule, = ingress["spec"]["rules"]
assert rule["http"]["paths"] == [{"path": path, "pathType": "Prefix", "backend": {"service": {"name": "foglio-" + name, "port": {"number": port}}}} for path, name, port in [("/api/ai", "ai", 8000), ("/api/game", "game", 8000), ("/api", "web", 8000), ("/", "frontend", 3000)]]
print("PASS: 7 YAML documents; A-owned kinds/names and namespace scopes")
print("PASS: 2 Deployments and 2 Services; ports, probes, resources, strategies, security and env")
print("PASS: Auto Mode class (params kept out of Git), HTTP listener and 4 ordered Prefix routes")
print("PASS: ECR digest images; no B-owned resources generated")
print("LIMIT: offline assertions only; no CRD schema or cluster/AWS validation")
'
```

실제 출력과 종료 코드는 다음과 같다.

```text
PASS: 7 YAML documents; A-owned kinds/names and namespace scopes
PASS: 2 Deployments and 2 Services; ports, probes, resources, strategies, security and env
PASS: Auto Mode class (params kept out of Git), HTTP listener and 4 ordered Prefix routes
PASS: ECR digest images; no B-owned resources generated
LIMIT: offline assertions only; no CRD schema or cluster/AWS validation
exit code: 0
```

위 단언은 키와 값의 일치를 확인한다. `IngressClassParams`를 포함한 CRD의 스키마 유효성, annotation의 컨트롤러 동작, 실제 이미지 기동은 오프라인 결과로 증명할 수 없다. 애플리케이션 코드나 Dockerfile은 변경하지 않아 Frontend 및 Python 서비스의 코드 테스트와 전체 통합 기동은 이번 검증 범위에 포함하지 않았다.

## 8. 배포 전 확인할 사항

- 실제 ECR 저장소와 linux/amd64 이미지 digest를 확정해야 한다. 2026-12-11에 두 Deployment의 자리표시자를 실제 digest로 교체했다(10장). 7장의 이미지 단언은 교체 전 결과다.
  - 기반 인프라의 ECR 저장소는 태그 변경이 불가능한(`IMMUTABLE`) 설정이다. 같은 태그로 다른 이미지를 다시 올리면 push가 실패하므로 `eks-v2`, `eks-v3`처럼 빌드마다 고유 태그를 쓴다.
  - Deployment에는 태그가 아니라 ECR이 돌려준 digest를 적는다. `aws ecr describe-images --repository-name foglio-frontend --image-ids imageTag=eks-v3 --query 'imageDetails[0].imageDigest'`로 확인한 값을 사용한다.
- 2026-12-11 기준 배포 계약은 PR #41의 AppProject `foglio`와 RBAC를 따른다. A의 EKS 접근 정책은 `AmazonEKSViewPolicy`이며 A에게 리소스 apply나 Secret 조회 및 변경 권한은 없다. 모든 배포는 AppProject `foglio` 소속 Application을 통해 진행한다.
- A는 Frontend와 Game의 Application을 저장소에 선언한다. B가 Application을 등록하고 diff를 검토한 뒤 최초 Sync를 수행한다. 이때 `CreateNamespace=true`로 준비하는 `Namespace`와 Frontend Application이 소유하는 `IngressClass`도 함께 확인한다. `deploy/k8s/base/namespace.yaml`과 루트 Kustomization의 참조는 유지한다.
- A의 Argo CD 권한은 `foglio/foglio-frontend`, `foglio/foglio-game`, `foglio/foglio-monitoring` Application의 조회, 수동 Sync, 로그 조회와 프로젝트 `foglio` 조회로 제한된다. 이후 이미지 변경은 `eks-v2 -> eks-v3`처럼 새 태그에 대응하는 digest를 Deployment에 반영하고 PR 병합 후 `main`에서 수동 Sync한다. 자동 Sync는 설정하지 않으며 수동 Sync 결과를 강사 미션 증적으로 남긴다.
- ALB 허용 IP는 Git에 두지 않는다(2026-12-11 PR #45 README 7장 안에 A 동의). IngressClassParams는 어떤 Application도 관리하지 않고 B가 저장소 밖 파일로 적용한다. 자세한 내용은 11장에 있다.
- Service별 ALB healthcheck annotation의 Auto Mode 적용과 CRD 스키마는 미확인이다. 공식 참조와 배포 대상의 지원 버전을 대조해야 한다.
- ConfigMap과 Secret의 이름, 키, Game/Web/AI 토큰 및 헤더 일치를 B가 확인해야 한다.
- HTTP로 발급된 ALB 주소에서 로그인 쿠키가 동작하는지 별도 확인이 필요하다. 이번 작업에서는 Web의 쿠키 정책이나 공개 URL 값을 변경하지 않았다.
- Game 교체 시 세션 소실과 Recreate 중단을 팀이 수용해야 한다. startup 최대 150초, 종료 유예 60초, Game 생성 요청 최대 90초의 관계에 따른 종료 중 요청 실패 가능성도 실제 배포 검증에 포함해야 한다.

## 9. Argo CD Application 선언과 로컬 검증

2026-12-11 기준 다음 두 파일을 추가했다. 두 Application 모두 프로젝트는 `foglio`, 목적지는 `https://kubernetes.default.svc`의 `foglio` namespace다. 소스 저장소는 `https://github.com/Foglio-Archive/foglio.git`, 대상 리비전은 `main`이며 `CreateNamespace=true`만 설정하고 자동 Sync는 설정하지 않았다.

| 파일 | 소스 경로와 소유 리소스 |
| --- | --- |
| `deploy/argocd/foglio-frontend.yaml` | `spec.sources`로 `deploy/k8s/base/frontend`와 `deploy/k8s/base/ingress`를 함께 관리한다. Deployment, Service, Ingress, IngressClass를 소유한다 |
| `deploy/argocd/foglio-game.yaml` | `spec.source.path`는 `deploy/k8s/base/game`이다. Game Deployment와 Service를 소유한다 |

`deploy/argocd/.gitkeep`은 유지했다. `deploy/k8s/base/namespace.yaml` 파일과 루트 Kustomization의 참조도 유지 여부를 단언문으로 확인했다.

다음 명령으로 두 YAML을 `yaml.safe_load`로 파싱하고 Application 식별 정보, 프로젝트, 목적지, 소스, 수동 Sync 설정을 검증했다.

```bash
python3 - <<'PY'
from pathlib import Path
import yaml

# 배포 전에 Application 선언과 합의한 계약을 대조한다.
repo = "https://github.com/Foglio-Archive/foglio.git"
for name, paths in {
    "frontend": ["deploy/k8s/base/frontend", "deploy/k8s/base/ingress"],
    "game": ["deploy/k8s/base/game"],
}.items():
    path = Path(f"deploy/argocd/foglio-{name}.yaml")
    app = yaml.safe_load(path.read_text())
    assert app["apiVersion"] == "argoproj.io/v1alpha1" and app["kind"] == "Application"
    assert app["metadata"] == {"name": f"foglio-{name}", "namespace": "argocd"}
    spec = app["spec"]
    assert spec["project"] == "foglio"
    assert spec["destination"] == {"server": "https://kubernetes.default.svc", "namespace": "foglio"}
    sources = spec["sources"] if name == "frontend" else [spec["source"]]
    assert sources == [{"repoURL": repo, "targetRevision": "main", "path": p} for p in paths]
    assert ("source" not in spec) if name == "frontend" else ("sources" not in spec)
    assert spec["syncPolicy"] == {"syncOptions": ["CreateNamespace=true"]}
    print(f"PASS: {path}; project, destination, sources, manual Sync, CreateNamespace=true")
assert Path("deploy/k8s/base/namespace.yaml").is_file()
assert "namespace.yaml" in yaml.safe_load(Path("deploy/k8s/base/kustomization.yaml").read_text())["resources"]
print("PASS: namespace.yaml and root Kustomization reference retained")
PY
```

실제 출력과 종료 코드는 다음과 같다.

```text
PASS: deploy/argocd/foglio-frontend.yaml; project, destination, sources, manual Sync, CreateNamespace=true
PASS: deploy/argocd/foglio-game.yaml; project, destination, sources, manual Sync, CreateNamespace=true
PASS: namespace.yaml and root Kustomization reference retained
exit code: 0
```

다음 렌더 명령도 각각 실행했다.

```bash
kubectl kustomize deploy/k8s/base/frontend
kubectl kustomize deploy/k8s/base/game
kubectl kustomize deploy/k8s/base/ingress
```

렌더된 YAML을 파싱한 결과와 각 명령의 실제 종료 코드는 다음과 같다.

| 명령 | 렌더 결과 | 종료 코드 |
| --- | --- | --- |
| `kubectl kustomize deploy/k8s/base/frontend` | `Service/foglio-frontend`, `Deployment/foglio-frontend` | 0 |
| `kubectl kustomize deploy/k8s/base/game` | `Service/foglio-game`, `Deployment/foglio-game` | 0 |
| `kubectl kustomize deploy/k8s/base/ingress` | `Ingress/foglio`, `IngressClass/foglio-alb` | 0 |

이번 검증은 로컬 YAML 파싱과 렌더만 수행했다. 클러스터 연결, 리소스 적용, Argo CD Sync, CRD 스키마 검증과 실제 RBAC 검증은 수행하지 않았다. 이미지와 CIDR 자리표시자 교체, ConfigMap과 Secret 준비, B의 최초 diff 검토 및 Sync는 배포 전 남은 작업이다. CIDR 관리 방식은 11장으로 확정했다. Application 선언만으로 배포 완료를 뜻하지 않는다.

## 10. ECR push와 이미지 digest (2026-12-11)

B의 Terraform Apply로 ECR 저장소가 생긴 뒤 A 이미지 3개를 push했다. 저장소는 `IMMUTABLE`이고 push할 때 기본 스캔이 돈다. 이미지는 모두 `linux/amd64`이며 태그는 인덱스 digest를 가리킨다.

| 저장소:태그 | 기준 커밋 | 인덱스 digest | 기본 스캔 |
| --- | --- | --- | --- |
| `foglio-frontend:eks-v2` | `9dd0124` | `sha256:cae17f7838fd9fcc0aa39bca9a8679dade640dd2085c1e5549ece4a0f8c9308d` | 완료, 발견 0건 |
| `foglio-frontend:eks-v3` | `833d53d`(취향 분석 화면 포함) | `sha256:4588a11845528df7a0ae2ed803d81c855e06fae8cef33d9d5d5fc5f02b45c1ff` | 완료, 발견 0건 |
| `foglio-game:eks-v2` | `207c196` | `sha256:45c58a4b0ebd1217bc90ca1ec27a08425e8403771bf59ab6702bb8c208d1dd54` | 완료, HIGH 16, MEDIUM 11, LOW 3 |

- `833d53d`와 `207c196` 사이에 `frontend`, `services/game` 변경은 없다(`git diff --stat` 결과 없음).
- Deployment 최초 값은 두 서비스 모두 `eks-v2`다. Argo CD 수동 Sync 미션에서는 Frontend digest를 `eks-v3`로 바꾸는 PR을 병합하고 나서 Sync한다. 이전 버전 재실행은 다시 `eks-v2` digest로 돌려 확인한다.
- Game HIGH 16건은 모두 베이스 이미지 `python:3.12-slim`(Debian 13)의 OS 패키지다(openssl 9, util-linux 4, glibc 2, perl 1). 애플리케이션 의존성에서 나온 항목은 없고 CRITICAL은 없다. 시연 기간에는 이대로 쓴다. Debian 수정판이 나오면 베이스 이미지 digest를 올려 다시 빌드한다.
- Deployment 이미지 주소는 B의 Web, AI Deployment(PR #44)와 같은 형식으로 계정 레지스트리를 그대로 적었다. Argo CD가 `main`을 읽어 배포하므로 자리표시자를 남길 수 없다.

확인 명령:

```bash
aws ecr describe-images --repository-name foglio-frontend --query 'imageDetails[].[imageTags[0],imageDigest]' --output text
aws ecr describe-image-scan-findings --repository-name foglio-game --image-id imageDigest=<플랫폼 매니페스트 digest> --query 'imageScanFindings.findingSeverityCounts'
```

## 11. ALB 허용 CIDR 관리 방식 (2026-12-11)

PR #45 `deploy/argocd/README.md` 7장의 제안에 A가 동의해 바꿨다. 개인 IP를 Git에 남기지 않고, IP가 바뀌어도 커밋과 Sync 없이 반영하기 위해서다.

- `deploy/k8s/base/ingress/ingressclassparams.yaml`을 지우고 Kustomization에서 뺐다. IngressClass `foglio-alb`의 `spec.parameters` 이름 참조는 그대로 둔다.
- B는 AppProject `foglio`의 `clusterResourceWhitelist`에서 `IngressClassParams`를 빼고, 저장소 밖 파일을 `foglio-frontend` 첫 Sync보다 먼저 `kubectl apply`로 적용한다.
- params가 없는 상태에서 Frontend를 Sync하면 IngressClass가 없는 params를 가리켜 ALB가 만들어지지 않는다.
- A의 IP가 바뀌면 B에게 알리고, B가 파일을 고쳐 다시 적용한다.

저장소 밖 파일은 아래 형식을 따른다. `<A_CIDR>`, `<B_CIDR>`는 각자의 `/32` 주소다.

```yaml
apiVersion: eks.amazonaws.com/v1
kind: IngressClassParams
metadata:
  name: foglio-alb
  labels:
    app.kubernetes.io/name: foglio-alb
    app.kubernetes.io/part-of: foglio
spec:
  scheme: internet-facing
  ipAddressType: ipv4
  targetType: ip
  inboundCIDRs:
  - <A_CIDR>
  - <B_CIDR>
  loadBalancerAttributes:
  - key: idle_timeout.timeout_seconds
    value: '120'
```
