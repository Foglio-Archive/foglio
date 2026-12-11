# FGL-15-B Argo CD 설치 구성, RBAC, Web/AI Application

- 담당: B(상준). 작업일: 2026-12-11 (KST)
- 브랜치: `infra/FGL-15-gitops-b`
  - `infra/FGL-14-k8s-b`(PR #44) 위에 만들었다.
  - PR #41 브랜치(`infra/FGL-13-iam-b`, `207c196`)를 병합해 `project-foglio.yaml`과 `argocd-rbac-cm.yaml`을 재사용했다.
  - **PR #41, #44가 먼저 병합되어야 한다.**
- 범위: 코드 작성과 오프라인 정적 검증만 했다.
  - **Argo CD 설치, kubectl apply, Application 등록·Sync, 저장소 자격 증명 등록, AWS 변경은 하지 않았다.**
- 공식 자료(2026-12-11 확인)
  - Argo CD releases: v3.6.6 Latest
  - Installation(Tested versions)
  - RBAC, User management, Private repositories, Declarative setup

## 1. 변경 파일

| 경로 | 변경 |
|---|---|
| `deploy/argocd/install/kustomization.yaml` | 신규. 공식 non-HA `install.yaml` v3.6.6 고정 + ConfigMap 2개 patch |
| `deploy/argocd/install/argocd-cm.yaml` | 신규. `accounts.hyeji: login`, revision Sync override 요구, exec 끔, 익명 끔 |
| `deploy/argocd/install/argocd-rbac-cm.yaml` | PR #41 파일을 이동(`deploy/argocd/` → `install/`)하고 주석만 보강. 정책은 그대로 |
| `deploy/argocd/project-foglio.yaml` | PR #41 파일에 `storage.k8s.io/StorageClass` 허용 1개와 주석 추가 (최종 보완 10장에서 변경) |
| `deploy/argocd/foglio-web.yaml` | 신규. sources: `base/web`, `base/common`, `storage` |
| `deploy/argocd/foglio-ai.yaml` | 신규. source: `base/ai` |
| `deploy/argocd/README.md` | 신규. 설치, port-forward, 관리자·A 비밀번호, 저장소 자격 증명, 등록 순서, RBAC 확인 절차 |

A 파일(`foglio-frontend.yaml`, `foglio-game.yaml`, `deploy/monitoring/*`, `deploy/k8s/base/ingress/*`)은 이 브랜치에 없고 수정하지 않았다.

## 2. 구현 내용

### 2.1 설치 구성 (FGL-15-B-01)

- 공식 매니페스트 `https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.6/manifests/install.yaml`을 Kustomize remote resource로 고정했다.
  - v3.6.6은 2026-12-10 공개된 Latest다. v3.6.5는 태그만 있고 공개되지 않아 쓰지 않는다.
  - 지원 minor는 최근 3개(3.6, 3.5, 3.4)다.
  - 3.6의 Tested versions에 Kubernetes v1.37이 있다.
- `argocd-server` Service는 공식 매니페스트 그대로 ClusterIP다. Ingress, LoadBalancer, NodePort는 추가하지 않았다.
- 접속은 `kubectl -n argocd port-forward svc/argocd-server 8080:443`만 쓴다.
- 초기 admin 비밀번호 절차(README 3장)
  - `argocd-initial-admin-secret`을 화면에만 표시한다.
  - 즉시 변경한 뒤 해당 Secret을 삭제한다.
  - `hyeji` 비밀번호는 B가 설정하고 별도 경로로 전달한다.
- 적용 명령(미실행): `kubectl apply -n argocd --server-side --force-conflicts -k deploy/argocd/install`
  - 공식 릴리스 안내의 `--server-side --force-conflicts`를 따른다.
- non-HA 매니페스트는 공식 문서상 운영용 비권장이고, Argo CD에 cluster-admin을 준다.
  - 시연 규모(노드 1~2대, 비용)를 보고 non-HA를 택했다.
  - 배포 범위는 AppProject로 제한한다.

### 2.2 AppProject와 RBAC (FGL-15-B-02)

**PR #41 정책 유지**
- `policy.default: ""`. 로그인만으로 `role:readonly`를 주지 않는다.
- `hyeji` → `role:a-operator`
  - `projects get foglio`
  - `foglio-frontend`, `foglio-game`, `foglio-monitoring`에만 `applications get`, `applications sync`, `logs get`
  - 와일드카드 없음

**argocd-cm에 추가**

| 키 | 값 | 효과 |
|---|---|---|
| `application.sync.requireOverridePrivilegeForRevisionSync` | `"true"` | 임의 revision Sync에 `override` 권한을 요구한다(v3.2+, 기본 false). A에게는 override 규칙이 없다 |
| `exec.enabled` | `"false"` | 웹 터미널을 끈다. A에게는 exec 규칙도 없다 |
| `users.anonymous.enabled` | `"false"` | 익명 접근을 막는다(기본값을 명시) |
| `accounts.hyeji` | `login` | UI/CLI 로그인만. apiKey 없음 |

**A가 할 수 없는 것**
- 허용 규칙이 없어 거부된다:
  - Application update/delete/create/override/action
  - repositories, clusters, projects, accounts
- Secret 조회
  - Argo CD UI는 Secret 값을 마스킹한다.
  - Kubernetes에서는 A가 AmazonEKSViewPolicy라 Secret을 읽을 수 없다(FGL-13).
- B Application(`foglio-web`, `foglio-ai`)은 조회도 할 수 없다.

**클러스터 범위 자원 분리**

| 자원 | 관리 경로 | Sync 주체 |
|---|---|---|
| NodePool `foglio-workload`, A RBAC(`deploy/k8s/cluster`) | Argo CD 밖. B가 `kubectl apply` | B |
| StorageClass `foglio-gp3` | `foglio-platform` Application(10장) | B만 |
| IngressClass, IngressClassParams `foglio-alb` | `foglio-frontend`(A Application) | A도 Sync 가능. 변경은 PR 리뷰로 통제 |
| CRD, ClusterRole, Webhook(kube-prometheus-stack) | `foglio-monitoring` | 최초 Sync는 B가 diff 검토 후. 이후 A 가능 |

- AppProject `clusterResourceWhitelist`에는 위 종류만 있다. `StorageClass`만 새로 추가했다.
- 주의: Argo CD 프로젝트 권한은 종류 단위다. 그래서 A의 Application에도 StorageClass를 넣으면 Sync가 가능해진다. 이 경로는 `main` PR 리뷰로 막는다. 리뷰 규칙(CODEOWNERS 등)은 협의 필요.

### 2.3 Application (FGL-15-B-03)

- `foglio-web`, `foglio-ai`
  - `project: foglio`, `destination` namespace `foglio`, `repoURL`은 A Application과 같은 HTTPS URL, `targetRevision: main`
  - `syncPolicy.automated` 없음(수동 Sync). `CreateNamespace=true`(A와 같음)
- (1차) 공통 ConfigMap `foglio-config`와 StorageClass는 `foglio-web` Application 하나만 소유했다. 최종 보완에서 `foglio-platform`으로 옮겼다(10장). 같은 자원을 두 Application이 관리하는 충돌을 막는다.
  - 그래서 등록 순서는 Web → AI → Game, Frontend다(README 5장).
- 이미지 digest와 Secret이 준비되기 전에는 등록하지 않는다. 파일 상단 주석과 README에 명시했다.

### 2.4 Private 저장소 (FGL-15-B-04)

README 4장에 정리했다.
- 기본: HTTPS + GitHub fine-grained token
  - 저장소 1개, Contents 읽기 전용, 만료일 설정
  - 5개 Application이 모두 HTTPS URL이라 바꿀 필요가 없다.
- 대안: GitHub App(Contents read-only), SSH Deploy Key(쓰기 끔, `repoURL` 전면 변경 필요)
- 토큰과 키는 저장소 밖 파일에만 둔다. 셸 이력에서 지운다. 시연 뒤 폐기한다.
- 미확인: Argo CD 공식 문서는 GitHub fine-grained token의 최소 권한을 명시하지 않는다(GitHub App에만 Contents read-only 명시). "Contents read-only"는 GitHub 측 권한 모델에 따른 판단이고, 실제 등록 때 Clone으로 확인한다.

## 3. 정적 검증 (FGL-15-B-05)

| 명령 | 결과 |
|---|---|
| 임시 worktree에 이 브랜치 + A PR #34(`67f8a9c`) + PR #37(`a413040`) 병합 | 충돌 0. 검사 뒤 worktree 삭제, 커밋 없음 |
| PyYAML + `kubectl kustomize`(v1.36.1, Kustomize v5.8.1) 계약 검사 | **75/75 PASS** |

검사 항목:
- Application 5개가 모두 있음. `project: foglio`. destination namespace가 AppProject `destinations`에 있음. `automated` 없음
- 모든 source `repoURL`이 `sourceRepos`에 있음. 모든 `path`가 존재하고 `kubectl kustomize`로 렌더됨
- 렌더 결과의 클러스터 범위 자원(StorageClass, IngressClass, IngressClassParams)이 whitelist에 있음
  - 이 검사가 처음에 `StorageClass` 누락을 잡아 whitelist에 추가했다.
- 렌더된 Service가 모두 ClusterIP. Secret 객체 없음. 모니터링 values의 Grafana와 Prometheus Service가 ClusterIP이고 ingress가 꺼져 있음
- `policy.default` 비어 있음. `g`는 `hyeji → role:a-operator` 하나
- A 액션은 `projects get`, `applications get/sync`, `logs get`뿐이고 와일드카드가 없음. 대상 3개가 실제 Application 이름과 일치함
- revision override 요구, exec 끔, 익명 끔, `hyeji` login만
- install이 v3.6.6로 고정됨
- A port-forward Role이 `monitoring`, `argocd`에만 있음
- `type: LoadBalancer|NodePort`가 없고 Argo CD Ingress가 없음

**미수행**
- `deploy/argocd/install`의 원격 `install.yaml` 렌더: 외부 파일을 내려받는 작업이라 하지 않았다. 설치 때 `kubectl kustomize deploy/argocd/install`로 patch 적용을 확인한다.
- Argo CD 정책 시뮬레이션(`argocd admin settings rbac can`): Argo CD CLI가 없다.

## 4. A 작업과의 호환

| 항목 | 결과 |
|---|---|
| PR #34 `foglio-frontend`, `foglio-game` | 수정 없음. project, repo, path, namespace 모두 AppProject에 맞음 |
| PR #37 `foglio-monitoring` | 수정 없음. Helm repo가 `sourceRepos`에 있음. 차트의 클러스터 범위 자원 종류가 whitelist에 있음 |
| Grafana Secret | `monitoring/grafana-admin`은 B가 생성(`deploy/k8s/SECRETS.md`). Argo CD 관리 대상 아님 |
| Monitoring project | A 선언대로 `foglio` 프로젝트를 공유한다. 별도 프로젝트는 만들지 않았다 |
| IngressClass/IngressClassParams 소유 | A(`deploy/k8s/base/ingress`, `foglio-frontend` Application). B는 whitelist만 제공 |

## 5. ALB 허용 CIDR 전달 방식 (협의 필요)

- A PR #34의 `ingressclassparams.yaml`은 팀 합의(2026-12-11)라며 A의 /32를 Git에 직접 두고, B 자리는 `REPLACE_B_CIDR`로 남겨 두었다.
- 이번 지시서는 "실제 개인 IP를 임의로 Git에 추가하지 않는다"이다. **B IP는 추가하지 않았고, A 파일도 고치지 않았다.**
- 두 기준이 충돌한다. 아래 중 하나로 정해야 한다.
  1. 합의대로 B가 별도 승인을 받은 뒤 A PR에 자기 /32를 넣는다. 저장소는 private이지만 Git 이력에 남는다.
  2. Git에는 자리표시자만 두고, Sync 직전에 B가 Argo CD Application parameter override로 주입한다. 이 경우 A에게 override 권한이 없으므로 B만 할 수 있다.
  3. IngressClassParams를 Argo CD 밖에서 B가 직접 `kubectl apply`한다. 값은 저장소 밖 로컬 파일에 둔다.
- 권장은 3번이다. Git과 Argo CD 어디에도 IP가 남지 않고, IP가 바뀌어도 커밋이 필요 없다. 대신 A 파일과 `foglio-frontend` source에서 `ingressclassparams.yaml`을 빼야 하므로 A와 합의해야 한다.
- `REPLACE_B_CIDR`가 남은 채로 Sync하면 IngressClassParams 검증이 실패해 ALB가 생성되지 않는다.

## 6. 보안 점검

- 토큰, 비밀번호, 개인키, IP, 이메일 없음. 커밋 전 B 공인 IP와 A IP 패턴을 `grep`으로 확인해 없음.
- Argo CD 외부 노출 없음(ClusterIP + port-forward).
- A에게 Secret 조회, Application 변경, override, repo 변경, exec 권한 없음.
- 자동 Sync 없음.

## 7. Resource

- 공식 `install.yaml`에는 Argo CD 컴포넌트 requests가 없다.
- 요청 합계(앱과 모니터링 약 1.13 vCPU / 2.2 GiB, FGL-14 증적 4장)에는 Argo CD가 더해지지 않는다. 다만 실제 사용량은 늘어난다.
- 클러스터에서 `kubectl top pods -n argocd`로 실측한 뒤 requests를 줄지 정한다.

## 8. 협의 필요

1. ALB B CIDR 전달 방식(5장)
2. 클러스터 범위 자원 변경 PR의 B 리뷰 필수 여부(CODEOWNERS)
3. PR 병합 순서: #41 → #44 → 이 PR. A #34, #37과는 파일 충돌이 없다.

## 9. 클러스터에서 검증할 항목

- `kubectl kustomize deploy/argocd/install` 렌더, 설치, Pod Ready, `argocd-server` ClusterIP
- port-forward 로그인. admin 비밀번호 변경. 초기 Secret 삭제
- `hyeji` 로그인 뒤 README 6장 표의 허용과 거부 동작
  - 특히 `--revision` Sync 거부, `foglio-web` 조회 거부
- 저장소 연결(read-only token)로 Clone 성공. Push 불가
- Application 등록 뒤 diff 확인(Sync 전)
- `foglio-platform` Sync 뒤 `foglio-config`, StorageClass 생성

## 10. 최종 검수 보완 (2026-12-11)

이 장이 위 2~9장보다 우선한다.

| 커밋 | 내용 |
|---|---|
| `a56ea3c` | FGL-14 `ea32e11` 병합 |
| `3caca52` | platform, install 수정, README |
| `a1f2226` | FGL-14 증적 `d4cd7bb` 병합 |
| 이 증적 커밋 | — |

### 10.1 R2 ALB CIDR

- 개인 IP는 Git에 추가하지 않았다. A PR #34도 수정하지 않았다.
- `deploy/argocd/README.md` 7장에 B 로컬 관리안을 적었다. A에게 제안할 내용이다.
  1. A가 `base/ingress` kustomization에서 `ingressclassparams.yaml`을 뺀다.
  2. B가 AppProject `foglio`의 whitelist에서 `IngressClassParams`를 뺀다.
  3. B가 저장소 밖 파일로 직접 `kubectl apply`한다.
- 충돌과 OutOfSync가 생기지 않는 근거:
  - 어떤 Application의 source에도 그 자원이 없다.
  - whitelist에서 빠지므로 어떤 서비스 Application도 그 자원을 만들 수 없다.
  - `kubectl`로 만든 자원에는 Argo CD tracking annotation이 없어 diff나 prune 대상이 아니다.
  - orphaned resource 감시는 켜지 않았다.
- 합의 전에는 A 파일에 `REPLACE_B_CIDR`가 남는다. 이 상태로는 `foglio-frontend`를 Sync하지 않는다(README 5장 6번).

### 10.2 R4 공통 자원 소유권

- 신규 `deploy/argocd/foglio-platform.yaml`
  - sources: `deploy/k8s/base/common`(ConfigMap `foglio-config`), `deploy/k8s/storage`(StorageClass `foglio-gp3`)
  - 수동 Sync
- `foglio-web.yaml`은 `deploy/k8s/base/web` 하나만 source로 쓴다. 중복 소유 대상만 뺐다.
  - Deployment, PVC `foglio-db`, ServiceAccount, `foglio-web-config`, Service는 그대로 `foglio-web`이 관리한다.
- B만 Sync할 수 있다.
  - `foglio-platform`은 B 전용 프로젝트에 있다.
  - `argocd-rbac-cm`에 이 프로젝트 규칙이 없다. `policy.default`가 비어 있어 A는 조회와 Sync가 모두 거부된다(10.4 RBAC 검사).
- Sync 순서는 README 5장이다: 프로젝트 → `foglio-platform` → Secret → Web(SES 조건 뒤) → AI → Game/Frontend → Monitoring.

### 10.3 R5 Argo CD 보안과 프로젝트 분리

**결정**

| 프로젝트 | 대상 | 클러스터 범위 허용 | 비고 |
|---|---|---|---|
| `foglio` | 서비스 Application 5개(A 3개, B 2개) | Namespace, CRD, ClusterRole(Binding), Mutating/ValidatingWebhook, IngressClass, IngressClassParams | StorageClass 제거 |
| `foglio-platform` (신규) | `foglio-platform` | StorageClass만. namespace 자원은 ConfigMap만 | B 전용 |

**모니터링 자원을 별도 프로젝트로 옮기지 않은 이유**
- 그러려면 A 파일 `deploy/monitoring/argocd-application.yaml`의 `project`를 바꿔야 한다. A 파일을 임의로 바꾸지 않는다.
- 대신 아래 3가지로 통제한다.
  1. A Application이 차트 버전을 `94.6.0`으로 고정한다. A에게 override 권한이 없고 `requireOverridePrivilegeForRevisionSync=true`라서, A는 Git에 있는 버전 외에는 Sync할 수 없다.
  2. 최초 Sync와 버전 변경 뒤 첫 Sync는 B가 CRD, ClusterRole, webhook diff를 검토한 뒤 한다(README 5장 7번).
  3. 버전과 values 변경 PR에 B 리뷰를 요구한다(아래 CODEOWNERS 도입안).
- 남는 위험: 위 2번은 RBAC로 강제되지 않는 운영 규칙이다. A도 같은 프로젝트에서 Sync 권한이 있기 때문이다. 강제하려면 모니터링 전용 프로젝트를 만들고 A Sync를 막아야 하는데, A와 합의가 필요하다.

**CODEOWNERS 도입안 (미적용)**
- 기존 팀 규칙을 바꾸지 않으려고 `.github/CODEOWNERS` 파일은 만들지 않았다.
- 도입하려면 팀 합의, 브랜치 보호의 "Require review from Code Owners" 설정(저장소 관리자)이 필요하다.

```text
# 클러스터 범위 자원과 Argo CD 권한: B 리뷰 필수
/deploy/argocd/                    @<B GitHub ID>
/deploy/k8s/cluster/               @<B GitHub ID>
/deploy/k8s/storage/               @<B GitHub ID>
/deploy/k8s/base/common/           @<B GitHub ID>
/deploy/monitoring/                @Shin-E2 @<B GitHub ID>
/deploy/k8s/base/ingress/          @Shin-E2 @<B GitHub ID>
# 서비스별
/deploy/k8s/base/web/              @<B GitHub ID>
/deploy/k8s/base/ai/               @<B GitHub ID>
/deploy/k8s/base/frontend/         @Shin-E2
/deploy/k8s/base/game/             @Shin-E2
/infrastructure/terraform/         @<B GitHub ID> @Shin-E2
```

- 여러 소유자를 쓰면 GitHub는 그중 한 명의 승인만 요구한다. 그래서 monitoring과 ingress에 "B 필수"를 강제하려면 B만 적거나 팀 규칙으로 정해야 한다.
- `<B GitHub ID>`는 확정되지 않아 자리표시자로 두었다.

`requireOverridePrivilegeForRevisionSync`, exec 끔, 익명 끔, override 미부여는 그대로 유지한다.

### 10.4 R7 정적 검증

검증 대상은 통합 트리다.
- 임시 worktree에 이 브랜치를 놓았다. 이 브랜치에는 B #41, #44(FGL-14 최신)가 포함되어 있다.
- 그 위에 A #34(`67f8a9c`)와 #37(`a413040`)을 병합했다.
- worktree는 검사 뒤 삭제했고 커밋하지 않았다.

| 항목 | 명령 | 결과 |
|---|---|---|
| 병합 충돌 | `git merge --no-commit origin/infra/FGL-15-k8s-a origin/infra/FGL-15-monitoring` | 충돌 0 |
| 최신 main 충돌 | `git merge-tree --write-tree origin/main HEAD` (`833d53d`) | clean |
| Kustomize 렌더 | `kubectl kustomize`: base/common, web, ai, frontend, game, ingress, storage, monitoring | 8개 모두 exit 0 |
| Argo CD 원격 설치 렌더 | `kubectl kustomize deploy/argocd/install` (v3.6.6 `install.yaml`) | 1차 구성은 **실패**(아래). 수정 뒤 exit 0, 60개 리소스 |
| 모니터링 차트 렌더 | `helm template kube-prometheus-stack ... --version 94.6.0 -f values.yaml --kube-version 1.37.0 --include-crds` | exit 0, 99개(CRD 10) |
| 스키마 | `kubeconform v0.8.0 -kubernetes-version 1.37.0 -strict -ignore-missing-schemas` (기본 + datreeio CRDs-catalog) | 193개 중 Valid 179, **Invalid 1**, Skipped 13 |
| 계약(FGL-14) | 1차 스크립트 | 75/75 PASS |
| 프로젝트, 소유권, RBAC | 통합 스크립트 + `argocd admin settings rbac can --policy-file`(CLI v3.6.6) | **85/85 PASS** |

**발견 1. Argo CD install patch 버그 (B, 수정함)**
- 원격 렌더가 `no matches for Id ConfigMap.v1.[noGrp]/argocd-cm.argocd`로 실패했다.
- 원인: 원본 ConfigMap에는 namespace가 없는데, patch 파일에는 `namespace: argocd`가 있었다.
- 수정: patch마다 `target`(kind, name)을 지정했다.
- 수정 뒤 확인:
  - 렌더된 `argocd-cm`에 upstream 키(`resource.exclusions` 등)와 B 설정 4개가 함께 있다.
  - `argocd-rbac-cm`에 정책이 있다.
  - Service 9개는 모두 ClusterIP이고 Ingress는 없다.

**발견 2. IngressClassParams 스키마 불일치 (A 파일, 수정하지 않음)**
- kubeconform 결과: `spec.targetType`이 datreeio 카탈로그의 `eks.amazonaws.com/v1 IngressClassParams` 스키마에 없다.
- 카탈로그 스키마 필드: certificateARNs, group, inboundCIDRs, ipAddressType, listeners, loadBalancerAttributes, namespaceSelector, scheme, sslPolicy, subnets, tags.
- 카탈로그가 오래됐을 수 있어 확정이 아니다.
- A에게 공유하고, 클러스터에서 `kubectl apply --dry-run=server`로 확인한다.

**Skipped 13**
- Argo CD CRD 3개와 Prometheus Operator CRD 10개(CustomResourceDefinition 객체 자체)다. kubeconform이 해당 스키마를 찾지 못해 건너뛰었다.
- CRD 인스턴스(Application, AppProject, NodePool, Prometheus, ServiceMonitor 등)는 카탈로그 스키마로 검증되어 Valid다.

**프로젝트와 소유권 검사 (85개 중 주요 항목)**
- Application 6개: 모두 프로젝트가 정의되어 있고 수동 Sync다. destination과 repo가 허용 범위 안이다. path가 존재한다.
- Application별 렌더 객체가 프로젝트 허용 범위 안이다.
  - platform 2, web 5, ai 4, frontend 5, game 2, monitoring 100(차트 99 + 대시보드 1)
  - monitoring 차트의 CRD, ClusterRole, webhook 종류가 모두 `foglio` whitelist에 있다.
- **중복 소유 없음:** 185개 객체를 검사했다.
  - 대상: Argo CD Application 6개 + B `kubectl` 관리분(NodePool, A RBAC, Argo CD 설치)
  - `foglio-config`, `foglio-gp3`는 `foglio-platform`만 소유한다.
  - PVC와 Web Deployment는 `foglio-web`만 소유한다.
- `foglio-platform` 프로젝트는 StorageClass와 ConfigMap만 허용한다. `foglio` 프로젝트에서는 StorageClass가 빠졌다.

**RBAC (`argocd admin settings rbac can`, 실제 v3.6.6 판정)**
- 허용 Yes 10건:
  - `hyeji`의 get, sync, logs get × frontend, game, monitoring (9건)
  - projects get foglio (1건)
- 거부 No 22건, 모두 기대대로:
  - `hyeji`의 get, sync × foglio-web, foglio-ai, foglio-platform
  - frontend에 대한 override, update, delete, create, action
  - logs foglio-web, exec create
  - projects get foglio-platform, projects update foglio
  - repositories get/create, clusters get, accounts update, certificates, gpgkeys
  - 권한 없는 사용자의 applications get, projects get
- 참고: `get accounts`는 v3.6.6에서 유효한 action이 아니다(CLI 오류). 그래서 검사에서 뺐다.
- `requireOverridePrivilegeForRevisionSync`는 RBAC가 아니라 서버 동작이다. CLI로는 A에게 override가 없다는 점만 확인했다. 실제 `--revision` Sync 거부는 클러스터에서 확인한다.

**미수행과 원인**
- `kubectl apply --dry-run=server`: 클러스터가 없다(Apply 금지).
- Argo CD 실제 Sync diff와 SharedResourceWarning: Argo CD를 설치하지 않았다(금지).
- kubeconform의 CRD 객체 13개: 공개 스키마가 없다.

### 10.5 리소스 계획 (NodePool `foglio-workload` 4 vCPU / 16 GiB)

렌더 결과에서 계산했다.

| 묶음 | 요청 CPU | 요청 메모리 | 제한 CPU | 제한 메모리 |
|---|---|---|---|---|
| Web, AI, Frontend, Game | 850m | 1280Mi | 4000m | 3328Mi |
| 모니터링 | 270m | 1024Mi | 2.3 vCPU 이상 | 2.8Gi 이상(reloader 제한 미포함) |
| Argo CD v3.6.6(7개 워크로드) | **0** | **0** | 없음 | 없음 |
| **요청 합계** | **1120m** | **약 2.25Gi** | | |

- 모니터링 세부:
  - 차트 렌더 260m / 992Mi
  - Operator가 주입하는 prometheus config-reloader 10m / 32Mi
  - node-exporter는 노드마다 20m / 32Mi가 늘어난다.
- Argo CD 공식 매니페스트에는 requests와 limits가 없다(BestEffort). 메모리가 부족하면 가장 먼저 축출된다.
- **계획:**
  - Argo CD 예약치를 0.5 vCPU / 1Gi로 가정한다. 실측 전 계획값이다.
  - 그러면 전체 약 1.6 vCPU / 3.3Gi로 상한 4 vCPU / 16Gi 안에 든다.
  - 설치 직후 `kubectl top pods -n argocd`로 실측한다. 그 값으로 install에 requests patch를 넣을지 정한다.
  - SSO를 쓰지 않으므로 dex를 0으로 줄일지도 함께 정한다. 이번에는 변경하지 않았다.
- NodePool `limits`는 요청이 아니라 노드 용량 합계를 제한한다.
  - 노드 1대(4 vCPU 이하)나 2 vCPU 노드 2대 구성이 가능하다.
  - 실제 노드 크기는 Auto Mode가 고른다. allocatable과 Pending 여부는 클러스터에서 확인한다.
- 제한 합계는 오버커밋(CPU 6 vCPU 이상)이다. 동시 부하 때 throttling이 생길 수 있다.

### 10.6 A/B 협의 사항

1. ALB CIDR 로컬 관리안(10.1). A의 kustomization 변경이 필요하다.
2. IngressClassParams `targetType` 스키마 불일치 확인(A).
3. PUBLIC_BASE_URL
   - localhost와 ALB 중 시연 모드를 정해야 한다.
   - ALB HTTP에서는 `Secure` 쿠키 때문에 로그인이 안 될 가능성이 있다(FGL-14 9.2).
   - Frontend 이미지의 내부 URL 빌드 인자를 확인해야 한다(A).
4. SES identity 결정(B), Terraform SES 변수 Plan과 A 검토.
5. CODEOWNERS 도입 여부와 B GitHub ID, 브랜치 보호 설정(저장소 관리자).
6. 모니터링 CRD 변경 Sync를 운영 규칙으로 둘지, 전용 프로젝트로 강제할지.
7. Argo CD requests 실측 뒤 patch 여부, dex 축소 여부.

### 10.7 실제 배포 전 차단 사항

| 차단 | 해제 조건 |
|---|---|
| EKS 없음 | `tfplan-693170d` A 검토 + 승인 + Apply |
| PR 미병합 | #41 → #44 → FGL-15 PR(아직 생성 안 함) 순서로 병합 |
| 이미지 | 4개 서비스 digest가 `@sha256:REPLACE` 자리표시자 그대로다 |
| Secret | 4종 생성 전(SECRETS.md) |
| Web | SES 조건 미충족이면 기동 불가(`deploy/k8s/README.md` 1장) |
| Frontend/ALB | `REPLACE_B_CIDR` 자리표시자, CIDR 방식 미합의 |
| 시연 접속 | PUBLIC_BASE_URL 모드 미결정, ALB HTTP의 Secure 쿠키 문제 |
| 저장소 연결 | 읽기 전용 토큰 미발급 |

## 11. 실제 클러스터 반영 (2026-12-11)

### 11.1 상태 정정

이전 장보다 이 장이 우선한다.

| 항목 | 이전 기록 | 현재(실측) |
|---|---|---|
| EKS | 미생성 | `foglio-eks` **ACTIVE**(1.37), FGL-13 Apply 43/0/0, 운영 시작 2026-12-11 10:43:29 KST |
| PR #41 | 미병합 | **병합 완료** `3d2b8b7`. 이 브랜치에 최신 main `86dbf8f` 병합(`1ea3531`), 충돌 없음 |
| ECR | 미생성 | 저장소 4개 생성 |
| 시연 모드 | 미확정 | **localhost:3000 확정**(UPD-022 9장). Frontend 터널은 B 담당 |
| general-purpose | 비활성화 예정 | **비활성화하지 않음**(사용자 결정). 관련 Terraform 변경(`infra/FGL-13-apply-b`의 `fc367be`)은 push하지 않았고 Apply하지 않았다 |

### 11.2 general-purpose 유지에 따른 조치

- NodePool `general-purpose`, `foglio-workload` 모두 `weight`가 없었다. 이 상태에서는 Karpenter가 어느 풀을 고를지 보장되지 않는다.
- `deploy/k8s/cluster/nodepool-foglio-workload.yaml`에 `weight: 50`을 추가했다. 같은 조건이면 이 풀이 먼저 선택된다.
  - `kubectl apply --dry-run=server` 결과 `configured (server dry run)`
  - `kubectl diff` 결과 `+ weight: 50`
  - **아직 적용하지 않았다.** 이 PR 병합 뒤, Argo CD 설치 전에 적용한다.
- 한계: `foglio-workload`의 4 vCPU / 16Gi 상한을 넘는 요청은 general-purpose로 넘칠 수 있다. 상한은 더 이상 강제 비용 상한이 아니다.

### 11.3 Namespace와 A RBAC (적용함)

| 단계 | 결과 |
|---|---|
| namespace `foglio`, `monitoring`, `argocd` | `--dry-run=server` 통과 뒤 `kubectl create namespace`로 생성 |
| `foglio` 라벨 | A `namespace.yaml`(PR #34)과 같은 라벨(`app.kubernetes.io/name`, `part-of`=foglio)을 붙였다. 이 namespace를 관리하는 Application은 없다(A 파일은 `base/kustomization.yaml`에만 있고, Application source가 아니다). Application의 `CreateNamespace=true`는 이미 있으면 아무것도 하지 않는다 |
| `deploy/k8s/cluster/a-operator-rbac.yaml`(main) | `--dry-run=server` 6개 통과 뒤 적용. ClusterRole/Binding `foglio-a-node-view`, Role/RoleBinding `foglio-a-portforward`(monitoring, argocd) |

**A 권한 사전 점검**
- 방법: `kubectl auth can-i --as=arn:aws:iam::871528008257:user/foglio-hyeji --as-group=foglio-a-operators`
- 이 방식은 RBAC 그룹 권한만 판정한다. EKS Access Policy(`AmazonEKSViewPolicy`)는 반영되지 않는다. 그래서 `get pods`는 여기서 no로 나오고, 실제 허용 여부는 A 신원으로만 확인할 수 있다.

| 기대 | 결과 |
|---|---|
| 허용 | `get nodes` yes / `create pods --subresource=portforward -n monitoring` yes / 같은 권한 `-n argocd` yes |
| 거부 | Secret get(foglio, monitoring, argocd), `list secrets -A`, exec(foglio, monitoring), `delete pvc`, `delete pods`, `patch/create deployments`, `delete namespaces`, `update configmaps`, port-forward `-n foglio`: 모두 no |

**A가 자기 프로필로 직접 확인할 항목(미수행)**
- 허용: `kubectl auth whoami`, `get pods -A`, `get nodes`, `logs`, port-forward(monitoring, argocd)
- 거부: `get secret`, `exec`, `delete pvc`, `apply`

### 11.4 IngressClassParams (실제 EKS)

- `kubectl explain ingressclassparams.spec --api-version=eks.amazonaws.com/v1`의 필드에 **`targetType <string>`(enum instance, ip)이 있다.**
  - 실제 EKS Auto Mode CRD는 이 필드를 지원한다. 10.4 발견 2는 공개 스키마가 오래된 탓이므로, A 파일에서 필드를 빼지 않는다.
  - 그 밖의 필드: certificateARNs, group, inboundCIDRs, ipAddressType, ipamConfiguration, listeners, loadBalancerAttributes, loadBalancerName, minimumLoadBalancerCapacity, namespaceSelector, prefixListsIDs, scheme, sslPolicy, subnets, tags
- `kubectl apply --dry-run=server`
  - A 원본(`REPLACE_B_CIDR` 포함): **created (server dry run)**. API 서버는 CIDR 형식을 검증하지 않는다. 그래서 자리표시자로 Sync해도 Kubernetes 단계에서는 막히지 않고, ALB 생성 단계에서야 실패하거나 잘못 반영된다. "자리표시자가 남으면 Sync 금지" 규칙을 사람이 지켜야 한다.
  - 저장소 밖 로컬 파일(`$HOME/.foglio-secrets/ingressclassparams.yaml`, A/B `/32` 2개): created (server dry run)
- 실제 적용과 Argo CD 외부 관리 전환은 A 합의 뒤에 한다(README 7장). 적용하지 않았다.

### 11.5 서버 측 dry-run 요약

| 대상 | 결과 |
|---|---|
| B `common`, `storage`, `web`, `ai`, A `frontend`, `game`, `ingress`, monitoring 대시보드 | 모두 created (server dry run) |
| Argo CD 설치(`kubectl apply -n argocd --server-side --force-conflicts --dry-run=server -k deploy/argocd/install`) | exit 0, 60개 `serverside-applied (server dry run)` |
| NodePool weight | configured (server dry run) |
| AppProject, Application | 미수행. Argo CD CRD가 설치 전이라 서버가 종류를 모른다 |

### 11.6 RBAC 조정: 모니터링 최초 Sync

- `argocd-rbac-cm`에서 `role:a-operator`의 `applications, sync, foglio/foglio-monitoring`을 주석으로 막았다. B 최초 Sync 전에 A가 CRD, ClusterRole, webhook을 먼저 적용할 수 없게 하기 위해서다. 조회와 로그 권한은 유지한다.
- B 최초 Sync 뒤 그 줄을 되살리는 PR을 올린다(README 5장 7번).
- `argocd admin settings rbac can`(v3.6.6) 결과:
  - `hyeji`의 sync `foglio/foglio-monitoring`: **No**
  - get, logs get `foglio-monitoring`: Yes
  - sync frontend, game: Yes
  - override frontend: No
  - get `foglio-platform`: No

### 11.7 아직 하지 않은 것과 이유

| 항목 | 이유 |
|---|---|
| Argo CD 실제 설치, 저장소 연결, AppProject, hyeji 계정 | 지시서 7장 "검토 및 병합된 설치 설정 사용". 이 PR이 A 리뷰와 병합 전이다 |
| `foglio-platform` Sync | Argo CD 설치 뒤 |
| Monitoring 설치 | PR #37 미병합, A 리뷰 없음. `grafana-admin` Secret 미생성 |
| NodePool weight 적용 | 이 PR 병합 뒤, Argo CD 설치 전 |
| 앱 Application Sync | 금지. 차단 사항(SES, Secret, 이미지 digest, CIDR) 미해소 |

### 11.8 비용 (2026-12-11 실측 기준)

- 노드: 0대. 아직 Pod가 없다.
- 시간당 고정비는 FGL-13-B-07 7장 추정 약 0.164 USD다(EKS 0.10 + NAT 0.059 + NAT IPv4 0.005).
- 이번 작업(namespace, RBAC, dry-run)으로 늘어난 AWS 비용은 없다.
- Argo CD와 모니터링을 설치하면 Auto Mode 노드가 1대 이상 생긴다. 노드 요금과 Auto Mode 관리비가 이때부터 붙는다.

## 12. PR #45 최종 수정 (2026-12-11)

이 장이 앞 장보다 우선한다.

### 12.1 기준 상태(실측)

| 항목 | 상태 |
|---|---|
| main | `86dbf8f`. 이 브랜치와 충돌 없음(`git merge-tree`) |
| EKS | `foglio-eks` ACTIVE(1.37). NodePool `system`, `general-purpose`, `foglio-workload` |
| PR #41 | 병합 완료 `3d2b8b7` |
| ECR | `foglio-frontend`, `foglio-web`, `foglio-ai`, `foglio-game` 생성 완료 |
| Namespace, A RBAC | `foglio`, `monitoring`, `argocd`와 `a-operator-rbac.yaml` 적용 완료(11.3) |
| PR #34(A) | OPEN, head `21d93c9`, APPROVED(B). `de91613`에서 `ingressclassparams.yaml` 삭제, Ingress kustomization 참조 삭제, IngressClass `spec.parameters`는 유지 |
| PR #44(FGL-14) | OPEN, head `8824024`, 리뷰 결정 없음(A 코멘트만). **미병합이므로 FGL-14 의존 관계를 유지한다**(이 브랜치가 FGL-14를 포함) |
| PR #37(A) | OPEN, head `a413040`, 리뷰 결정 없음 |
| PR #46(FGL-13 general-purpose 비활성화) | OPEN, Apply 안 함 |
| Argo CD | **미설치** |
| `foglio-platform`, Monitoring | **미배포** |
| SES | **미설정**(identity, Web Role 권한 모두 없음) |

### 12.2 R1 IngressClassParams 소유권

- A의 #34 변경에 맞춰 `deploy/argocd/project-foglio.yaml`의 `clusterResourceWhitelist`에서 `eks.amazonaws.com/IngressClassParams`를 뺐다(`0cc8552`).
- 최종 관리 주체

| 자원 | 관리 |
|---|---|
| IngressClass, Ingress | Argo CD `foglio-frontend` |
| IngressClassParams | B가 `kubectl apply`로 직접(저장소 밖 파일) |
| StorageClass, 공통 ConfigMap | Argo CD `foglio-platform` |
| NodePool, Kubernetes RBAC | B가 `kubectl apply`로 직접 |

### 12.3 R2 로컬 IngressClassParams 검증 (`$HOME/.foglio-secrets/ingressclassparams.yaml`)

값은 출력하지 않고 일치 여부만 검사했다.

| 검사 | 결과 |
|---|---|
| `eks.amazonaws.com/v1`, `IngressClassParams`, `foglio-alb` | PASS |
| `scheme: internet-facing`, `ipAddressType: ipv4`, `targetType: ip` | PASS |
| `idle_timeout.timeout_seconds: 120` | PASS |
| 자리표시자(`REPLACE`, `<A_CIDR>`, `<B_CIDR>`) 없음 | PASS |
| `0.0.0.0/0` 없음, 모두 `/32` | PASS |
| 서로 다른 공인 IPv4 `/32` 정확히 2개 | PASS |
| A 값 = A가 합의한 값(#34 이전 Git 값 = Notion UPD-022 10-5) | PASS |
| B 값 = 현재 B 공인 IP(`checkip.amazonaws.com`) | PASS |
| `/32` 집합 = EKS API 허용 목록(로컬 tfvars `eks_public_access_cidrs`) | PASS |
| `kubectl explain ingressclassparams.spec --api-version=eks.amazonaws.com/v1` | `scheme`, `ipAddressType`, `targetType`, `inboundCIDRs`, `loadBalancerAttributes` 모두 있음 |
| `kubectl apply --dry-run=server -f <파일>` | `created (server dry run)` |

- 실제 `kubectl apply`는 하지 않았다. `kubectl get ingressclassparams` 결과는 `No resources found`다.
- kubeconform은 이 파일을 Invalid(`targetType` not allowed)로 본다. 이는 datreeio 공개 스키마가 오래됐기 때문이다. 실제 EKS CRD(`kubectl explain`)와 서버 측 dry-run을 기준으로 유효하다고 판단한다.

### 12.4 R3 README

- 7장을 "합의 완료"로 바꿨다.
- 7.1장: Frontend 최초 Sync 전 8단계 확인 순서(params 파일 검증 → B 적용 → IngressClass 참조 → 백엔드 Service → diff → 수동 Sync → ALB·TargetGroup Health → SG 허용 IP)
- 7.2장: HTTP ALB는 비인증 라우팅과 외부 경로 차단 검증에만 쓴다. 인증 시연은 Chrome `localhost:3000`으로 한다. `PUBLIC_BASE_URL`, Secure 쿠키, `APP_ENV`는 바꾸지 않는다.

### 12.5 R5, R6 (파일 변경 없음)

- 보안 설정은 그대로다. v3.6.6, ClusterIP, port-forward, 익명 금지, exec 금지, revision Sync에 override 필요, A에게 override·repo·cluster 권한 없음, `foglio-platform` 접근 불가, monitoring Sync 거부(B 최초 Sync 전).
- NodePool `foglio-workload` 상한 4 vCPU / 16Gi, `weight: 50`도 그대로다.
- general-purpose 비활성화는 #46에서 다룬다. 이 PR에는 Terraform 변경이 없다.
- README에 "general-purpose가 켜져 있는 동안 커스텀 NodePool 상한은 전체 노드 비용 상한이 아니다"를 명시했다.

### 12.6 R7 통합 검증

대상 트리: 이 브랜치(`0cc8552`, FGL-14 `8824024` 포함) + A #34(`21d93c9`) + #37(`a413040`). 임시 worktree에서 만들었고 커밋하지 않았다.

| # | 검증 | 결과 |
|---|---|---|
| 0 | 병합 충돌 / main(`86dbf8f`) 충돌 | 0 / clean |
| 1 | `kubectl kustomize` 8개(common, web, ai, frontend, game, ingress, storage, monitoring) | 모두 exit 0. ingress는 2개(IngressClass, Ingress) |
| 2 | Argo CD 설치(`deploy/argocd/install`, 원격 v3.6.6) | exit 0, 60개 |
| 2b | `helm template kube-prometheus-stack 94.6.0 --include-crds` | exit 0, 99개 |
| 3~4, 7 | 통합 검사(프로젝트·Application 참조, 소유권, RBAC) | **96/96 PASS**(기존 85 + 신규 11) |
| 5 | kubeconform v0.8.0(1.37, strict) | 192개: Valid 179, **Invalid 0**, Skipped 13(CRD 정의) |
| 6 | `foglio-eks` 서버 측 dry-run | 아래 표 |
| 8 | Secret, 공인 IP 커밋 검사 | 실제 A/B IP: 브랜치 트리 0, main 이후 커밋 diff 0. 키·토큰·이메일 패턴 0. tfvars, tfstate, plan, .env, .db 파일 0 |
| 9 | 이미지 digest | frontend, game: ECR digest 고정(A #34). **web, ai: `@sha256:REPLACE` 자리표시자** |

신규 검사 11개:
- IngressClassParams `foglio-alb`를 소유하는 Application이 없다(B 로컬 파일만 있음).
- 어떤 AppProject도 IngressClassParams를 허용하지 않는다.
- IngressClass `parameters`가 `eks.amazonaws.com`/`IngressClassParams`/`foglio-alb`/`Cluster`를 가리킨다.
- Git ingress kustomization에 ingressclassparams가 없다.
- 루트 `deploy/k8s/base`를 Application path로 쓰지 않는다.
- Namespace 객체를 소유하는 Application이나 B 매니페스트가 없다(`CreateNamespace`만 사용).
- Application별 리소스 종류(5건):
  - platform: ConfigMap, StorageClass
  - web: Deployment, Service, PVC, ServiceAccount, ConfigMap
  - ai: Deployment, Service, ServiceAccount, ConfigMap
  - frontend: Deployment, Service, IngressClass, Ingress
  - game: Deployment, Service
- RBAC 기대값 갱신: `hyeji`의 monitoring sync는 거부로 옮겼다.

중복 소유: 185개 객체에서 0건이다. 대상은 Application 6개, B `kubectl` 관리분(NodePool, A RBAC, Argo CD 설치), B 로컬 IngressClassParams다.

RBAC(`argocd admin settings rbac can`, v3.6.6):
- 허용 9건: frontend/game/monitoring get, frontend/game sync, frontend/game/monitoring logs, projects get foglio
- 거부 23건: monitoring sync, web/ai/platform get·sync, override, update, delete, create, action, exec, logs web, platform 프로젝트 조회, 프로젝트 수정, repositories, clusters, accounts, certificates, gpgkeys, 권한 없는 사용자

서버 측 dry-run(`foglio-eks`):

| 대상 | 결과 |
|---|---|
| common, storage, web, ai, frontend, game, ingress, monitoring 대시보드 | 모두 created (server dry run) |
| NodePool(weight 50) | configured (server dry run). 실제 적용 전 |
| A RBAC | unchanged (server dry run). 적용된 상태와 같음 |
| Argo CD 설치 | 60개 serverside-applied (server dry run), exit 0 |
| 로컬 IngressClassParams | created (server dry run) |
| AppProject, Application | 미수행. Argo CD CRD 설치 전이다 |

참고: 모니터링 차트 렌더에는 차트가 만드는 ServiceAccount token Secret(`kube-prometheus-stack-prometheus-token`) 1개가 있다. 실제 비밀값이 아니라 Kubernetes가 채우는 토큰 Secret이다. B와 A 매니페스트에는 Secret이 없다.

### 12.7 실제 설치 전 남은 조건

| 조건 | 상태 |
|---|---|
| PR 병합 순서 #44 → #45 → #34 → #37(A 제안) | #44, #45는 A 승인 전 |
| NodePool `weight: 50` 적용 | #45 병합 뒤, Argo CD 설치 전 |
| Argo CD 설치, 저장소 연결, AppProject, hyeji | #45 병합 뒤 |
| IngressClassParams 실제 적용 | Frontend 최초 Sync 직전(README 7.1) |
| `grafana-admin` Secret, Monitoring 최초 Sync | #37 병합 뒤, B 수행 |
| 앱 배포 | SES identity와 Web Role 권한, Web/AI Secret, Web/AI 이미지 digest 해소 전에는 하지 않는다 |

