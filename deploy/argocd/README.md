# Argo CD 운영 절차 (B 담당)

이 문서는 아직 실행하지 않은 절차다. 실제 설치와 Sync는 아래 전제를 만족한 뒤 B가 한다.

**전제**
- EKS 생성
- NodePool `foglio-workload` Ready
- general-purpose 비활성화는 이 PR이 아니라 별도 FGL-13 Terraform PR #46에서 다룬다(A 검토와 승인 전에는 Apply하지 않음). 그 전까지 `foglio-workload`에 `weight: 50`을 줘 먼저 선택되게 한다.
- **general-purpose가 켜져 있는 동안 `foglio-workload`의 4 vCPU / 16Gi 상한은 전체 노드 비용 상한이 아니다.** 상한을 넘는 Pod는 general-purpose 노드로 넘칠 수 있다.

| 파일 | 소유 | 내용 |
|---|---|---|
| `install/` | B | 공식 v3.6.6 non-HA `install.yaml` 고정 + `argocd-cm`, `argocd-rbac-cm` 덮어쓰기 |
| `project-foglio.yaml` | B | AppProject `foglio`: 서비스 Application 5개 |
| `project-foglio-platform.yaml` | B | AppProject `foglio-platform`: B 전용. StorageClass, ConfigMap만 허용 |
| `foglio-platform.yaml` | B | 공통 ConfigMap `foglio-config` + StorageClass `foglio-gp3` |
| `foglio-web.yaml`, `foglio-ai.yaml` | B | Web(PVC 포함), AI |
| `foglio-frontend.yaml`, `foglio-game.yaml` | A (PR #34) | Frontend(+Ingress), Game |
| `../monitoring/argocd-application.yaml` | A (PR #37) | `foglio-monitoring` |

## 1. 설치

```powershell
kubectl create namespace argocd
kubectl apply -n argocd --server-side --force-conflicts -k deploy/argocd/install
kubectl -n argocd rollout status deploy/argocd-server
kubectl -n argocd get svc argocd-server   # TYPE이 ClusterIP인지 확인
```

- Argo CD v3.6은 Kubernetes 1.37을 테스트 버전에 포함한다(공식 설치 문서의 Tested versions).
- non-HA `install.yaml`은 Argo CD에 cluster-admin을 바인딩한다. 그래서 무엇을 Sync할 수 있는지는 AppProject와 RBAC로 제한한다.

## 2. 접속 (port-forward만 사용)

```powershell
kubectl -n argocd port-forward svc/argocd-server 8080:443
```

- 브라우저 주소는 `https://localhost:8080`이다. 자체 서명 인증서 경고가 뜬다.
- A는 `argocd` namespace에서 port-forward Role을 받는다(`deploy/k8s/cluster/a-operator-rbac.yaml`).
- Argo CD용 Ingress나 LoadBalancer는 만들지 않는다.

## 3. 관리자 비밀번호

1. 초기 비밀번호는 Secret `argocd-initial-admin-secret`에 있다. 화면에만 표시하고 어디에도 기록하지 않는다.
2. `argocd login localhost:8080 --username admin` 후 `argocd account update-password`로 바로 바꾼다.
3. 바꾼 비밀번호는 B 개인 비밀번호 관리자에만 보관한다.
4. `kubectl -n argocd delete secret argocd-initial-admin-secret`으로 초기 Secret을 지운다.
5. A 계정 `hyeji`: `argocd account update-password --account hyeji --current-password <admin 비밀번호> --new-password <새 비밀번호>`.
   - 새 비밀번호는 별도 경로로 전달한다.
   - A가 처음 로그인한 뒤 본인이 다시 바꾼다.

## 4. Private 저장소 연결 (읽기 전용)

6개 Application(A 3개 포함)이 모두 `https://github.com/Foglio-Archive/foglio.git`을 쓴다. 그래서 URL을 바꾸지 않는 **HTTPS + GitHub fine-grained token**을 기본으로 한다.

1. GitHub에서 fine-grained token을 만든다.
   - 소유자: Foglio-Archive. 조직 정책상 승인이 필요할 수 있다.
   - 저장소: `foglio` 하나
   - 권한: Contents 읽기 전용(Metadata 읽기는 자동 포함)
   - 만료일: 시연 종료 직후
2. 토큰은 저장소 밖에만 둔다. 명령줄 인수, PR, 채팅에 쓰지 않는다. `--password`를 빼고 프롬프트에 붙여 넣는다.

   ```powershell
   argocd repo add https://github.com/Foglio-Archive/foglio.git --username git
   ```

   - Argo CD 문서상 토큰 방식에서 사용자 이름은 비어 있지 않은 아무 문자열이면 된다.
   - `--project`를 붙이지 않는다. 프로젝트 범위 자격 증명은 그 프로젝트만 쓸 수 있어서 `foglio-platform`이 Clone하지 못한다. 어느 프로젝트가 이 저장소를 쓰는지는 각 AppProject의 `sourceRepos`가 정한다.
3. 대안
   - GitHub App: Contents 읽기 전용. 조직 관리자가 설치해야 한다.
   - SSH Deploy Key: 쓰기 권한을 끈다. 이 경우 5개 Application의 `repoURL`을 모두 `git@github.com:...`으로 바꿔야 하므로 A와 협의해야 한다.
4. 공개 Helm 저장소(prometheus-community)는 자격 증명이 필요 없다.
5. 정리: 시연이 끝나면 `argocd repo rm` 후 GitHub에서 토큰을 폐기한다.

## 5. 등록과 Sync 순서

이미지 digest와 Secret을 준비하기 전에는 서비스 Application을 등록하거나 Sync하지 않는다. 모든 Application은 자동 Sync가 없다.

1. `kubectl apply -f deploy/argocd/project-foglio.yaml -f deploy/argocd/project-foglio-platform.yaml`
2. `foglio-platform` 등록 → B 수동 Sync → `foglio-config`와 `foglio-gp3` 생성 확인
   - 서비스 Application은 이 ConfigMap과 StorageClass가 있어야 기동한다.
3. Secret 생성(`deploy/k8s/SECRETS.md`)
4. `foglio-web`: SES 조건(`deploy/k8s/README.md` 1장)을 마친 뒤 등록 → B Sync
5. `foglio-ai` → B Sync
6. `foglio-game`, `foglio-frontend`(A Application)
   - `foglio-frontend`는 7.1의 순서(IngressClassParams 검증과 적용 등)를 마친 뒤에만 Sync한다.
7. `foglio-monitoring`
   - 최초 Sync와 차트 버전(`targetRevision`)이 바뀐 뒤의 첫 Sync는 B가 한다. CRD, ClusterRole, webhook diff를 검토한 뒤 Sync한다.
   - 처음에는 A에게 `foglio-monitoring` Sync 권한이 없다(`argocd-rbac-cm`에서 주석 처리). B 최초 Sync가 끝나면 그 줄을 되살리는 PR을 올리고, A 리뷰 뒤 `argocd-rbac-cm`을 다시 적용한다.
   - 그 뒤 같은 버전의 재Sync는 A도 할 수 있다. A는 override 권한이 없어 다른 버전이나 revision으로 Sync할 수 없다.

공통 자원 소유 규칙:
- `deploy/k8s/base/common`, `deploy/k8s/storage`는 `foglio-platform`만 source로 쓴다.
- 다른 Application이 같은 자원을 관리하면 Argo CD가 SharedResourceWarning을 띄운다. 이 경고가 보이면 Sync하지 않는다.

## 6. RBAC 확인 (A 신원으로 직접)

`argocd login`을 `hyeji`로 한 뒤 아래를 확인한다. admin이나 impersonation 결과로 대신하지 않는다.

| 기대 | 확인 |
|---|---|
| 허용 | `argocd app get foglio-frontend` |
| 허용 | `argocd app sync foglio-game` |
| 거부(B 최초 Sync 전) | `argocd app sync foglio-monitoring` |
| 허용 | `argocd app logs foglio-monitoring` |
| 거부 | `argocd app get foglio-web` |
| 거부 | `argocd app sync foglio-frontend --revision <다른 SHA>` (override 필요) |
| 거부 | `argocd app set ...` |
| 거부 | `argocd app delete ...` |
| 거부 | `argocd app create ...` |
| 거부 | `argocd repo add ...` |
| 거부 | `argocd cluster add ...` |
| 거부 | `argocd account list` |
| 거부 | `argocd proj create ...` |
| 거부 | `argocd app get foglio-platform` |
| 거부 | `argocd proj get foglio-platform` |

## 7. ALB 허용 CIDR: B 로컬 관리 (A/B 합의 완료)

합의: PR #34 `de91613`(A), PR #45 A 코멘트(2026-12-11). 개인 IP는 Git, PR, 증적에 두지 않는다.

| 자원 | 관리 |
|---|---|
| IngressClass `foglio-alb`, Ingress `foglio` | Argo CD `foglio-frontend`(A Application) |
| IngressClassParams `foglio-alb` | **B가 `kubectl apply`로 직접**. 어떤 Application에도 넣지 않고, AppProject 허용 목록에도 없다 |
| StorageClass `foglio-gp3` | Argo CD `foglio-platform` |
| NodePool `foglio-workload`, Kubernetes RBAC(`deploy/k8s/cluster`) | B가 `kubectl apply`로 직접 |

- 파일 위치: `$HOME/.foglio-secrets/ingressclassparams.yaml`(저장소 밖). 형식은 PR #34 증적(`docs/evidence/FGL-15-A-k8s.md`) 11장을 따른다.
  - `apiVersion: eks.amazonaws.com/v1`, `kind: IngressClassParams`, `name: foglio-alb`
  - `scheme: internet-facing`, `ipAddressType: ipv4`, `targetType: ip`
  - `inboundCIDRs`: A, B 공인 IPv4 `/32` 2개
  - `idle_timeout.timeout_seconds: 120`
- 충돌이 없는 이유: Argo CD는 자기 tracking annotation이 붙은 자원만 관리한다. `kubectl`로 만든 이 자원은 어느 Application의 diff, OutOfSync, prune에도 잡히지 않는다. orphaned resource 감시도 켜지 않았다.
- IP가 바뀌면 파일을 고쳐 다시 `kubectl apply`한다. 커밋과 Sync는 필요 없다. A의 IP가 바뀌면 A가 B에게 알린다.

### 7.1 Frontend 최초 Sync 전 확인 순서

| 순서 | 확인 | 명령과 기준 |
|---|---|---|
| 1 | IngressClassParams 로컬 파일 검증 | 자리표시자(`REPLACE`, `<A_CIDR>`, `<B_CIDR>`) 없음. `0.0.0.0/0` 없음. CIDR은 정확히 A/B 합의 `/32` 2개. `kubectl explain ingressclassparams.spec --api-version=eks.amazonaws.com/v1`로 필드 확인. `kubectl apply --dry-run=server -f <파일>` 통과 |
| 2 | B가 IngressClassParams 적용 | `kubectl apply -f $HOME/.foglio-secrets/ingressclassparams.yaml` 후 `kubectl get ingressclassparams foglio-alb` |
| 3 | IngressClass 참조 이름 확인 | Git의 `ingressclass.yaml` `spec.parameters`가 `eks.amazonaws.com` / `IngressClassParams` / `foglio-alb` / `scope: Cluster`인지 |
| 4 | 백엔드 Service 준비 | `foglio-web`, `foglio-ai`, `foglio-game` Service와 Endpoint(Ready Pod) 존재 |
| 5 | Frontend Application diff 검토 | `argocd app diff foglio-frontend`. IngressClassParams가 diff에 **없어야** 한다 |
| 6 | Frontend 수동 Sync | `argocd app sync foglio-frontend` |
| 7 | ALB 생성과 TargetGroup Health | `kubectl -n foglio get ingress foglio`(주소 할당). `aws elbv2 describe-target-health`로 4개 TargetGroup healthy |
| 8 | 실제 Security Group 허용 IP | ALB SG 인바운드 80이 A/B `/32` 2개뿐인지 `aws ec2 describe-security-groups`로 확인(값은 기록하지 않는다) |

### 7.2 HTTP ALB의 용도

- HTTP ALB는 **비인증 라우팅 검증**(`/`, `/api/*` 경로 분기, 헬스체크)과 **외부 경로 차단 검증**(`/internal`, `/metrics` 미노출, 허용 IP 외 접근 차단)에만 쓴다.
- 인증(로그인, OTP) 시연은 Chrome에서 `http://localhost:3000`(Frontend port-forward, B 담당)으로 한다.
- `PUBLIC_BASE_URL` 변경, Secure 쿠키 해제, `APP_ENV` 변경은 하지 않는다.
