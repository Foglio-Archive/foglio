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
| `deploy/argocd/project-foglio.yaml` | PR #41 파일에 `storage.k8s.io/StorageClass` 허용 1개와 주석 추가 |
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
| StorageClass `foglio-gp3` | `foglio-web` Application | B만(A는 이 Application에 권한 없음) |
| IngressClass, IngressClassParams `foglio-alb` | `foglio-frontend`(A Application) | A도 Sync 가능. 변경은 PR 리뷰로 통제 |
| CRD, ClusterRole, Webhook(kube-prometheus-stack) | `foglio-monitoring` | 최초 Sync는 B가 diff 검토 후. 이후 A 가능 |

- AppProject `clusterResourceWhitelist`에는 위 종류만 있다. `StorageClass`만 새로 추가했다.
- 주의: Argo CD 프로젝트 권한은 종류 단위다. 그래서 A의 Application에도 StorageClass를 넣으면 Sync가 가능해진다. 이 경로는 `main` PR 리뷰로 막는다. 리뷰 규칙(CODEOWNERS 등)은 협의 필요.

### 2.3 Application (FGL-15-B-03)

- `foglio-web`, `foglio-ai`
  - `project: foglio`, `destination` namespace `foglio`, `repoURL`은 A Application과 같은 HTTPS URL, `targetRevision: main`
  - `syncPolicy.automated` 없음(수동 Sync). `CreateNamespace=true`(A와 같음)
- 공통 ConfigMap `foglio-config`와 StorageClass는 `foglio-web` Application 하나만 소유한다. 같은 자원을 두 Application이 관리하는 충돌을 막는다.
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
- Web Sync 뒤 `foglio-config`, StorageClass 생성
