# FGL-13-B-06 최종 보안 보완과 Apply 전 검증

- 담당: B(상준). 작업일: 2026-12-11 (KST)
- 브랜치, PR: `infra/FGL-13-iam-b`, PR #41
- Terraform 코드 기준 커밋: `693170d`. 이후 커밋은 manifest와 증적뿐이며 `infrastructure/` 변경은 0개다.
- 범위: Kubernetes manifest 준비와 Apply 전 검증만 했다.
  - **Terraform Apply, Kubernetes 적용, 이미지 빌드·Push는 하지 않았다.**
  - 원본 Plan, 실제 IP, 비밀값은 이 문서와 Git에 없다.

## 1. FINAL-01 A Kubernetes 권한 (`deploy/k8s/cluster/a-operator-rbac.yaml`, 미적용)

| 권한 | 출처 |
|---|---|
| Namespace, Pod, Deployment, Service, PVC 조회, Pod 로그, Event | AmazonEKSViewPolicy(유지). 중복 Role을 만들지 않았다 |
| Node get/list/watch | ClusterRole `foglio-a-node-view` + ClusterRoleBinding(Group `foglio-a-operators`) |
| port-forward | Role/RoleBinding `foglio-a-portforward`. `monitoring`, `argocd` namespace에만 `pods/portforward` create |
| `foglio` namespace port-forward | **주지 않는다.** Frontend `localhost:3000` 시연 터널은 B가 열거나, 필요할 때 별도 승인 후 임시 RoleBinding을 만든다 |
| Secret, exec, attach, PVC 삭제, impersonate, Pod 변경 | 규칙 없음 |

검증 계획:
- EKS 생성과 manifest 적용 뒤 **A가 자기 AWS 프로필로** 직접 확인한다. 결과를 A/B가 함께 기록한다.
- `can-i --list`나 B의 impersonation 결과만으로는 완료 처리하지 않는다.

| 기대 | 명령 |
|---|---|
| 허용 | `kubectl get nodes` |
| 허용 | `kubectl -n monitoring port-forward svc/<grafana> 3000:80` |
| 허용 | `kubectl -n argocd port-forward svc/argocd-server 8080:443` |
| 허용 | `kubectl -n foglio logs <frontend pod>` |
| 허용 | `kubectl get events -A` |
| 거부 | `kubectl -n foglio get secret` |
| 거부 | `kubectl -n foglio exec <pod> -- sh` |
| 거부 | `kubectl -n foglio delete pvc foglio-db --dry-run=server` |
| 거부 | `kubectl -n foglio port-forward svc/foglio-web 8000` |
| 거부 | `kubectl --as=x get pods` |
| 거부 | `kubectl -n foglio delete pod <pod> --dry-run=server` |
| 거부 | `kubectl create clusterrole x --verb=get --resource=pods --dry-run=server` |

## 2. FINAL-02 NodePool (`deploy/k8s/cluster/nodepool-foglio-workload.yaml`, 미적용)

- `kubernetes.io/os` 요구 조건은 제거했다.
- 유지한 조건: amd64, on-demand, instance-category c/m/r, instance-generation > 4(5세대 이상)
- 상한: `limits` cpu 4, memory 16Gi. **이 NodePool의 노드 용량 상한일 뿐 AWS 전체 비용의 절대 상한이 아니다**(EKS, NAT, ALB, EBS, 로그 등은 별도).
- NodeClass: Auto Mode `default`(Terraform이 지정한 private subnet, Node Role 사용)

적용 순서:
1. EKS 생성, `ACTIVE` 확인
2. `kubectl get nodeclass default`, `kubectl get nodepool`(general-purpose, system) 확인
3. `foglio-workload` 적용
4. NodePool Ready 확인
5. 별도 Terraform 변경: `compute_config.node_pools = ["system"]`
6. 새 Plan → A 검토 → 사용자 승인 → Apply
7. system 풀과 `default` NodeClass 유지 확인
8. 워크로드 배포

**general-purpose를 끄기 전에는 Argo CD, Monitoring, 앱을 배포하지 않는다.**

## 3. FINAL-03 Argo CD RBAC

파일(미적용):
- `deploy/argocd/argocd-rbac-cm.yaml`
- `deploy/argocd/project-foglio.yaml`

정책:
- `policy.default: ""`: 전역 기본 권한이 없다(`role:readonly`도 주지 않음).
- `hyeji` → `role:a-operator`. 허용 규칙은 아래뿐이고, 그 밖의 모든 동작은 규칙이 없어 거부된다.
  - 프로젝트 `foglio` get
  - `foglio/foglio-frontend`, `foglio/foglio-game`, `foglio/foglio-monitoring`의 get, sync, logs
- 거부되는 동작: create, update, delete, override(임의 manifest·revision), action, exec, repositories, clusters, projects 변경, accounts
- `hyeji` 계정은 Argo CD 설치 때 B가 `argocd-cm`에 `accounts.hyeji: login`(apiKey 없음)으로 만든다. 비밀번호는 B가 설정해 별도로 전달하고 Git에 넣지 않는다.
- AppProject `foglio`
  - sourceRepos: Foglio 저장소, prometheus-community 차트 저장소
  - destinations: `foglio`, `monitoring` namespace
  - 클러스터 범위 자원은 모니터링·Ingress에 필요한 종류만 허용: Namespace, CRD, ClusterRole/Binding, webhook 설정, IngressClass, IngressClassParams
- Monitoring의 CRD, ClusterRole 최초 Sync는 B가 diff를 검토한 뒤 수행한다. 이후 A의 Sync는 Git `main`에 병합된 선언만 적용한다.
- A의 Argo CD UI 접근은 `argocd` namespace port-forward(1장)로 한다. 관리 UI 공개 Ingress는 만들지 않는다.

이름 대조(실제 매니페스트):
- A의 `deploy/monitoring/argocd-application.yaml`(PR #37, 미병합): 이름 `foglio-monitoring`은 일치한다. 그러나 `spec.project: default`라서 **`foglio`로 바꿔야 한다(A 수정 요청).**
- 같은 파일 주석에 "grafana-admin Secret은 A가 monitoring에 미리 생성"이라고 되어 있다. A에게는 Secret 권한이 없으므로 **B가 생성하도록 바꿔야 한다(A 수정 요청).**
- Frontend/Game Application 선언은 아직 없다(`deploy/argocd`가 비어 있음, PR #34에도 없음). 이름은 `foglio-frontend`, `foglio-game`, 프로젝트는 `foglio`로 정한다.

## 4. SES

- 미확정 상태를 유지한다. Web Pod Role에 SES 권한은 없다(최종 Plan에 `web_ses` 없음).
- 이것은 Apply 차단 조건이 아니다. identity가 확정되면 Git 제외 tfvars에 값을 넣고, 별도 Plan과 승인으로 추가한다.
- 비밀값은 Terraform 변수, State, Plan, Git 어디에도 없다.

## 5. Apply 전 검증 (2026-12-11 실행)

| 항목 | 결과 |
|---|---|
| PR #41 head | `a051113`(이번 커밋 전). A 리뷰는 `COMMENTED` 1건(2026-12-10T18:12Z, 44개 Plan 기준). **`693170d` 43개 Plan에 대한 A 최종 검토와 승인은 아직 없다** |
| origin/main | `833d53d`, 뒤처짐 0, 충돌 없음 |
| A network 파일 | 변경 없음 |
| 계정, 리전 | `871528008257`, `user/admin`, ap-northeast-2 |
| A/B IP | tfvars에 `/32` 2개. 모두 유효한 공인 IPv4(`ipaddress` 검사). B는 현재 측정 IP와 일치. A 값은 10-5장 측정값이며 현재 값인지는 A가 확인해야 한다 |
| 이름 충돌 | EKS `foglio-eks` 없음(ResourceNotFound). ECR은 `hello-web`만 있음. `/aws/eks/foglio*` 로그 그룹 0개. Role 4개 모두 NoSuchEntity. VPC는 기본 VPC만 있음 |
| fmt, init, validate | 통과, 성공, Success |
| Bootstrap | 원격 State `foglio/bootstrap/terraform.tfstate` 하나, 버전 관리 Enabled, LastModified 2026-12-10T16:17:14Z(이전 그대로). bootstrap `plan -detailed-exitcode` exit 0(변경 없음) |
| 코드 동일성 | `git diff 693170d HEAD -- infrastructure/` 0개 파일, 작업 트리 변경 0개 |
| 재Plan 비교 | 같은 입력으로 다시 Plan해 `693170d` Plan과 비교: 주소, actions, planned values 모두 같다. 비교용 재Plan 파일은 삭제했다 |
| resource_changes.actions | 43개 모두 `["create"]`. update, delete, replace, no-op 없음 |

### 5.1 최종 Plan

| 구분 | create |
|---|---|
| VPC | 15 |
| IAM | 12 |
| ECR | 8 (저장소 4) |
| EKS | 6 |
| Pod Identity | 2 |
| **합계** | **43 to add, 0 to change, 0 to destroy** |

- 파일: 저장소 밖 `%USERPROFILE%\.foglio-tfplan\tfplan-693170d`, 22,668 bytes
- SHA256: `3d488fc787c14375ab5fec72f6a9a89ec1e41871fd1671ce2f94322e346f8e9b`
- Apply 때 이 파일의 해시를 다시 확인한 뒤 `terraform apply tfplan-693170d`로 실행한다. 코드, 입력값, State, AWS 상황이 바뀌면 새 Plan을 만들고 다시 승인받는다.

## 6. 비용과 예산

| 항목 | 상태 |
|---|---|
| Budgets | `My Monthly Cost Budget` 월 30 USD, 알림은 실제 85%·100%와 예측 100%(구독자 1). 금액과 알림은 이번 작업에서 바꾸지 않았다 |
| 12월 사용액 | 2026-12-01~12-10 Usage 6.05 USD + Tax 0.60 USD, Budgets 기준 실제 6.65 USD |
| 지원금(크레딧) | 같은 기간 Cost Explorer `RECORD_TYPE`에 Credit 항목이 없다. 적용된 크레딧이 확인되지 않는다 |
| 남은 월 예산 | 약 23.35 USD |

추정 비용(FGL-13-B-03-05-security 8장 기준, 최대값 아님):

| 범위 | 24시간 | 48시간 |
|---|---|---|
| 고정비(EKS, NAT, NAT IPv4) | 3.94 USD | 7.87 USD |
| 고정비 + 노드 추정 | 약 4~13.5 USD | 약 8~27 USD |

추정에서 제외한 항목(별도 발생):
- ALB(시간 + LCU)
- EBS(DB 10Gi, 노드 루트)
- CloudWatch Logs(api, audit, authenticator 수집·보관 7일)
- NAT 데이터 처리(0.059 USD/GB)
- Bedrock 토큰, SES, ECR 저장, 데이터 전송, S3

**48시간 운영 추정 상단(약 27 USD + 제외 항목)은 남은 월 예산 약 23 USD를 넘을 수 있다.** 노드가 적고 시연 후 바로 삭제하면 고정비 위주(48시간 약 8 USD + 제외 항목)다.

## 7. 미완료

| 항목 | 상태 |
|---|---|
| A의 `693170d` 43개 Plan·비용 최종 검토 | **대기** |
| 사용자 Apply 승인 | 대기 |
| A IP 현재값 확인 | A 확인 필요(집 회선 변동 가능) |
| A PR #37 수정 | `project: foglio`, grafana-admin Secret 생성 주체를 B로 |
| SES identity | 미확정(Apply 차단 아님) |
| RBAC, NodePool, Argo CD RBAC 적용과 A 신원 검증 | EKS 생성 뒤 |
| general-purpose 비활성화 | NodePool Ready 뒤 별도 Terraform Plan·승인 |
| Pod Identity로 Bedrock 실제 호출 | 배포 뒤 |

## 8. Apply 가능 여부

- 코드, 입력값, State 기준으로 `tfplan-693170d`(43 create, 변경·삭제 0)는 Apply할 수 있는 상태다.
- 실행 전제: A의 최종 Plan·비용 검토 확인, 사용자의 명시적 승인.
- 특히 남은 월 예산을 고려해 운영 시간을 정해야 한다.
