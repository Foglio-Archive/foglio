# FGL-13-B-03~05 통합 인프라 최종 보안 보완 (SEC-01~08)

- 담당: B(상준). 작업일: 2026-12-11 (KST)
- 브랜치, PR: `infra/FGL-13-iam-b`, PR #41
- 기준 자료:
  - Notion UPD-022 10-5장
  - PR #41 A 리뷰(Shin-E2)와 IP 전달 코멘트
  - 통합 보안 검수 지시
- 범위: 코드 보완과 로컬 Plan 생성만 했다. **Apply, Destroy, Kubernetes 리소스 적용, 이미지 빌드·Push는 하지 않았다.**
- 공개 금지 값: 실제 공인 IP와 SES 값은 Git 제외 파일 `demo/terraform.tfvars`(`.gitignore`의 `*.tfvars`)에만 있다. 이 문서, 커밋, PR에는 적지 않는다.

## 1. SEC-01 EKS API 접근

| 항목 | 결과 |
|---|---|
| A IP | UPD-022 10-5장의 값을 `/32`로 `terraform.tfvars`에만 입력 |
| B IP | 실행 PC에서 `checkip.amazonaws.com`으로 측정해 `/32`로 입력(값은 출력하지 않음). A와 다른 IP |
| 변수 | `eks_public_access_cidrs`는 기본값 없는 필수값이다. 빈 목록이면 거부하고, 각 값은 `/32` 정규식, `can(cidrhost(c, 0))`, `!= 0.0.0.0/32`를 모두 통과해야 한다 |
| Endpoint | private `true`, public `true`. public은 tfvars의 `/32` 2개만 허용한다(최종 Plan에서 2개 모두 `/32` 확인) |
| 빈 IP | 값이 없으면 Plan이 실패한다(`No value for required variable`, exit 1). 따라서 Apply할 Plan을 만들 수 없다 |
| 장소 변경 | 발표 장소 등 IP가 바뀌면 `terraform.tfvars`를 고치고 Plan → A 검토 → 승인 → Apply로 갱신한다. 콘솔에서 직접 바꾸지 않는다 |

## 2. SEC-02 A/B 권한표

### 2.1 EKS Access Entry (Terraform)

| 신원 | AWS 관리형 Access Policy | 범위 | Kubernetes Group |
|---|---|---|---|
| B `user/admin` | AmazonEKSClusterAdminPolicy | cluster | 없음 |
| A `user/foglio-hyeji` | **AmazonEKSViewPolicy** (AdminView에서 변경) | cluster | **`foglio-a-operators`** |

- AmazonEKSEditPolicy 연결은 삭제했다.
- AWS IAM 사용자와 그룹 정책은 바꾸지 않았다. A의 IAM 권한은 기존 그룹 정책 3개와 IAMUserChangePassword 그대로다.

### 2.2 A Kubernetes 권한 계획

`foglio-a-operators` Group용 후속 RBAC manifest로, B가 작성하고 Argo CD로 적용한다. **이번 단계에는 적용하지 않는다.**

| A 필요 작업 | 주는 권한 | 출처 |
|---|---|---|
| Node, Namespace, Pod, Deployment, Service, PVC 상태 조회 | get/list/watch | AmazonEKSViewPolicy. Node 조회가 안 되면 ClusterRole `foglio-a-node-view`(nodes get/list/watch) 추가 |
| Pod 로그, Event 조회 | pods/log get, events get/list/watch | AmazonEKSViewPolicy(Kubernetes `view` 기준). Apply 뒤 `kubectl auth can-i`로 확인 |
| port-forward | Role `foglio-a-portforward`: `pods/portforward` create만. Service가 가리키는 Pod를 찾는 pods get/list는 AmazonEKSViewPolicy에서 받는다 | namespace `monitoring`, `argocd`(최초), `foglio`(#51에서 사용자 승인 후 추가)에만 RoleBinding(그룹 `foglio-a-operators`) |
| Frontend/Game 장애 조사 | 위 조회, 로그, Event | 수정·exec 권한 없이 조사한다. 롤백은 Git 변경과 Argo CD Sync로 한다 |
| Grafana 확인 | `monitoring`의 Grafana Service port-forward | Grafana 계정은 Grafana 안에서 따로 발급 |

| A에게 주지 않는 권한 | 막는 방법 |
|---|---|
| Secret 조회·변경 | View 정책에 Secret이 없고, Group Role에도 넣지 않는다 |
| PVC 삭제 | 쓰기 verb 없음 |
| ServiceAccount 생성·변경, impersonate | 쓰기 verb 없음, `impersonate` 없음 |
| Web/AI Pod 수정, exec | `pods/exec`, `pods/attach`, `patch/update/delete` 없음 |
| ClusterRole, ClusterRoleBinding, CRD, NodePool | 클러스터 범위 쓰기 없음. AdminView와 Edit를 제거했다 |

- 한계: `pods/portforward`는 Kubernetes RBAC로 Pod 이름(라벨)별 제한이 사실상 어렵다. 그래서 `foglio`의 Web/AI Pod로도 HTTP 터널을 열 수 있다.
- 이 터널은 Frontend를 거치는 것과 같은 공개 API 경계이며, exec나 Secret 접근은 없다. 내부 API는 서비스 인증으로 보호한다.

## 3. SEC-03 Argo CD와 모니터링 소유권

| 작업 | A | B |
|---|---|---|
| 모니터링 Helm values, 대시보드(#37) | 유지·수정 | 검토 |
| Monitoring Application 선언 | 작성 | 검토, 최초 Sync |
| Frontend/Game, Ingress 선언(#34) | 유지 | 검토 |
| IngressClass, IngressClassParams(클러스터 범위) | 선언 작성 | Argo CD로 설치 |
| CRD, ClusterRole, webhook | - | Argo CD로 관리 |
| Argo CD 설치, Private repo 연결 | - | 수행 |
| Grafana 조회와 운영 검증 | 수행 | 수행 |

Argo CD RBAC 계획(후속, `argocd-rbac-cm`):
- 로컬 계정 `hyeji`(login, apiKey 없음)와 역할 `role:a-operator`를 만든다.
- 허용
  - `applications, get, foglio/*`
  - `applications, sync, foglio/frontend`, `foglio/game`, `foglio/monitoring`
  - `logs, get, foglio/*`
- 금지(기본 거부 유지)
  - `applications, update|delete|create`
  - `repositories, *`, `clusters, *`, `accounts, *`, `projects, *`
  - `exec, create`
- Argo CD Secret과 repo 자격 증명은 Kubernetes Secret이라 A의 View 권한으로 볼 수 없다.
- 관리 UI(Argo CD, Grafana, Prometheus)는 모두 port-forward로만 접근한다. 공개 Ingress는 만들지 않는다.
- A에게 클러스터 관리자 권한을 주지 않는다.

## 4. SEC-04 NodePool과 비용 통제

현재 Terraform 설정: `compute_config.node_pools = ["general-purpose", "system"]`. 내장 풀은 수정할 수 없고 자원 상한이 없다.

- `general-purpose`: On-Demand, amd64. 앱 이미지와 호환된다.
- `system`: `CriticalAddonsOnly` taint가 있어, 이를 tolerate하지 않는 앱·모니터링·Argo CD Pod는 배치되지 않는다. 노드는 tolerate하는 Pod가 있을 때만 생기므로, 실제 노드 생성 여부와 비용은 Apply 뒤 `kubectl get nodes -L karpenter.sh/nodepool`로 확인한다(미확인).

커스텀 NodePool 초안(후속 manifest, B 소유, **미적용**):

```yaml
apiVersion: karpenter.sh/v1
kind: NodePool
metadata:
  name: foglio-workload
spec:
  weight: 100
  template:
    spec:
      nodeClassRef:
        group: eks.amazonaws.com
        kind: NodeClass
        name: default            # Auto Mode 기본 NodeClass(기존 VPC private subnet, Node Role)
      requirements:
        - { key: kubernetes.io/os, operator: In, values: [linux] }
        - { key: kubernetes.io/arch, operator: In, values: [amd64] }
        - { key: karpenter.sh/capacity-type, operator: In, values: [on-demand] }
        - { key: eks.amazonaws.com/instance-category, operator: In, values: [c, m, r] }
        - { key: eks.amazonaws.com/instance-generation, operator: Gt, values: ["4"] }
  limits:
    cpu: "4"
    memory: 16Gi
  disruption:
    consolidationPolicy: WhenEmptyOrUnderutilized
    consolidateAfter: 1m
```

적용 절차:
1. Apply 후 B가 `foglio-workload`를 먼저 적용한다. 앱과 모니터링 Sync는 그 뒤에 한다.
2. 다음 Terraform 변경에서 `node_pools = ["system"]`으로 `general-purpose`를 끈다(별도 Plan, A 검토, 승인).
   - `weight`만으로는 `foglio-workload` 상한에 닿았을 때 `general-purpose`로 넘쳐 생성되므로, 내장 풀을 끄는 것이 필수다.
   - `system`을 유지하면 `default` NodeClass가 유지되는지 확인한 뒤 진행한다.
3. 확인 항목
   - 모든 앱과 모니터링 Pod의 노드가 `karpenter.sh/nodepool=foglio-workload`인지
   - 상한 초과 시 Pod가 Pending으로 남는지(다른 풀로 넘치지 않는지)
4. 4 vCPU / 16 GiB는 **노드 용량 상한**일 뿐 AWS 전체 비용 상한이 아니다. 비용 통제는 Budgets 알림(금액 미정), 시연 후 삭제, 로그 보존 7일로 한다.

## 5. SEC-05 Pod Identity와 Bedrock

- Trust 조건 3개를 유지한다: `aws:RequestTag/eks-cluster-arn`, `aws:RequestTag/kubernetes-namespace`, `aws:RequestTag/kubernetes-service-account`.
- Association 2개 모두 `disable_session_tags = false`(최종 Plan 확인):
  - `foglio/foglio-ai` → `foglio-ai-pod-role`
  - `foglio/foglio-web` → `foglio-web-pod-role`
- Bedrock 정책 3개 문(global 프로필, 서울 모델, region 없는 global 모델)은 변경하지 않았다.
- **미검증:** AI Pod에서 Pod Identity로 Bedrock을 실제 호출하는 것은 배포 뒤 확인한다. 관리자 계정의 호출 성공은 이를 대체하지 않는다. global 프로필이 다른 리전으로 라우팅될 때 통과하는지도 이때 확인한다.
- OpenAI 전환 브랜치(`fix/FGL-09-kino-recommendation-quality`, 미병합)는 이 PR에 넣지 않았다.

## 6. SEC-06 SES와 Secret

- 조건부 정책은 유지한다: `ses:SendEmail`, 인증된 발신 identity ARN, `ses:FromAddress` 조건.
- identity 검증
  - 이 계정 서울 리전
  - 와일드카드 없음
  - 발신 주소 자체 또는 그 도메인만 허용
- 수신자 ARN은 IAM Resource에 넣지 않는다. 넣으면 검증에서 거부한다(7.2). Sandbox 테스트 수신자는 SES에서 identity로 따로 인증한다.
- 실제 발신 주소와 ARN은 `terraform.tfvars`에만 넣는다. 현재 미입력이므로 **SES 미설정(미완료)** 상태다.
- AWS 키, `OTP_HMAC_SECRET`, TMDB 토큰, OpenAI 키, 내부 서비스 토큰은 Terraform 변수와 Git에 없다. 앱 Secret은 후속 Kubernetes 단계에서 B가 kubectl로 주입한다.

## 7. SEC-08 검증

### 7.1 기본

- 최신 main(`833d53d`) 반영: `HEAD..origin/main` 0개, 충돌 없음.
- `terraform fmt -check -recursive`: 통과
- `terraform validate`: Success

### 7.2 거부 테스트 (`terraform plan`, 예시 값 CLI 입력)

| 입력 | 결과 |
|---|---|
| CIDR `0.0.0.0/0` | exit 1 |
| CIDR `0.0.0.0/32` | exit 1 |
| CIDR `999.1.1.1/32` | exit 1 |
| CIDR `203.0.113.0/24` | exit 1 |
| CIDR `[]` | exit 1 |
| tfvars 없음 | `No value for required variable`, exit 1 |
| SES `identity/*` | exit 1 |
| SES 다른 도메인 | exit 1 |
| SES 수신자 ARN 추가 | exit 1 |
| SES 다른 리전 | exit 1 |
| SES 발신 주소만 입력 | exit 1 |
| SES 도메인 identity(정상 예시) | exit 0, `web_ses` 1개 추가 |

### 7.3 최종 Plan

- Plan 실행 커밋: `693170d`
- 파일: 저장소 밖 `%USERPROFILE%\.foglio-tfplan\tfplan-693170d`에 로컬 보관한다. Git과 PR에는 넣지 않는다.

| 구분 | create | 비고 |
|---|---|---|
| VPC | 15 | 기존과 같다 |
| IAM | 12 | Role 4, 관리형 정책 연결 7, Bedrock 인라인 1. SES 미설정이라 `web_ses` 없음 |
| ECR | 8 | 저장소 정확히 4 + 수명 주기 정책 4 |
| EKS | 6 | 로그 그룹 1, 클러스터 1, Access Entry 2, Policy Association 2(B ClusterAdmin, A View) |
| Pod Identity | 2 | 세션 태그 활성 |
| **합계** | **43 to add, 0 to change, 0 to destroy** | 44 → 43: A Edit 연결 1개 제거 |

- EKS endpoint: private true, public true, 허용 CIDR 2개, 모두 `/32`.
- Bootstrap State: 원격 객체는 `foglio/bootstrap/terraform.tfstate` 하나이고, LastModified는 이전 시각(2026-12-10T16:17:14Z) 그대로다. demo State는 아직 없다.

### 7.4 권한 변경 내역 (이전 Plan 대비)

- A: AdminView(cluster) + Edit(foglio, monitoring) → View(cluster) + Group `foglio-a-operators`
- B: 변경 없음
- EKS API: public 꺼짐 → 승인된 `/32` 2개만 허용

## 8. 비용 추정 (서울, 2026-12-11 Price List API 조회 단가, 세금·크레딧 제외)

**추정치이며 최대값이 아니다.** 노드는 Auto Mode가 수요에 따라 만든다. 커스텀 NodePool 적용 전에는 내장 풀에 상한이 없다.

| 항목 | 단가 | 24시간 | 48시간 |
|---|---|---|---|
| EKS 클러스터(STANDARD) | 0.10 USD/h | 2.40 | 4.80 |
| NAT Gateway 시간 | 0.059 USD/h | 1.42 | 2.83 |
| NAT 공인 IPv4 | 0.005 USD/h | 0.12 | 0.24 |
| **고정비 소계** | | **3.94** | **7.87** |
| 노드: c5.large 2대 시나리오 | (0.096 + Auto 0.01152) × 2 | 5.16 | 10.32 |
| 노드: m5.large + m5.xlarge 시나리오 | 0.132 + 0.264 | 9.52 | 19.03 |
| **고정비 + 노드 추정** | | **약 4~13.5** | **약 8~27** |

아래 항목은 별도이며 위 합계에 넣지 않았다.

| 항목 | 기준 | 비고 |
|---|---|---|
| NAT 데이터 처리 | 0.059 USD/GB | 이미지 Pull, TMDB/GitHub 트래픽 실측 필요 |
| ALB | 시간 + LCU | Ingress 적용 뒤 생성. 서울 단가 미조회 |
| EBS | gp3 0.0912 USD/GB-월 | DB 10Gi ≈ 0.03 USD/일, 노드 루트 볼륨 별도 |
| Bedrock | 입력·출력 토큰 × 모델 단가 | 실제 호출량 기준 |
| SES | 발송 건수 | Sandbox 테스트 소량 |
| CloudWatch Logs | 수집 GB + 보관(7일) | api, audit, authenticator 3종 |
| 데이터 전송, ECR 저장, S3 State | 사용량 기준 | 소량 예상 |

ALB, CloudWatch 등 미조회 단가는 AWS Pricing Calculator로 확인한다. 실제 비용은 Cost Explorer로 Apply 뒤 확인한다.

## 9. SEC-07 ECR (변경 없음)

- 설정 유지: 저장소 4개, IMMUTABLE, scan on push, AES256, `force_delete=false`, 태그 없는 이미지만 14일 뒤 만료.
- 사용 중이거나 롤백 대상인 digest는 고유 태그(SHA, v2/v3)를 유지한다.
- 이미지 등록 뒤 `aws ecr start-lifecycle-policy-preview`로 만료 대상을 검토한다(미수행. 이미지가 아직 없다).

## 10. 미완료와 Apply 가능 여부

| 항목 | 상태 |
|---|---|
| A/B 공인 IP | tfvars 입력 완료(Git 제외). A 집 회선 IP는 바뀔 수 있다 |
| SES 발신 주소·identity | **미완료.** Web SES 권한 없음 |
| A RBAC, Argo CD RBAC, 커스텀 NodePool manifest | 계획만 있음. Apply 뒤 후속 단계 |
| `general-purpose` 비활성화 | 커스텀 NodePool 적용 뒤 별도 Terraform 변경 |
| Pod Identity로 Bedrock 실제 호출 | 배포 뒤 검증 |
| Budgets 금액·알림 | 사용자 결정 대기 |

**Apply 가능 여부:** 코드와 입력값 기준으로는 `693170d` Plan(43 create, 변경·삭제 0)을 Apply할 수 있는 상태다. 남은 조건은 A의 같은 커밋 Plan·비용 재검토와 B의 명시적 승인이다. SES를 지금 활성화하거나 IP가 바뀌면 Plan을 다시 만들고 다시 승인받는다.
