# FGL-13-B-03~05 IAM, ECR, EKS Auto Mode, Pod Identity 통합 구현

> 2026-12-11 보안 보완(SEC-01~08)으로 아래 내용 중 일부가 바뀌었다. 바뀐 항목은 EKS public endpoint, A Access Entry, 비용 표기, Plan 수량(44 → 43)이다. 최신 기준은 `FGL-13-B-03-05-security.md`다.

- 담당: B(상준). 작업일: 2026-12-11 (KST)
- 브랜치: `infra/FGL-13-iam-b`. IAM 커밋 `63c8732`과 사전 점검 증적 `2338973`을 보존하고 이어서 작업했다.
- 최신 main: `833d53d`, 브랜치에 이미 반영됨(`HEAD..origin/main` 0개).
- 설계 기준: Notion "05. AWS 인프라 및 배포 설계" v1.3, UPD-022(A/B 합의, A 10장 요청 사항)
- 범위: 코드 작성과 검증만 했다. **Terraform Apply/Destroy, 이미지 빌드·Push, Kubernetes 배포는 하지 않았다.**

## 1. 변경 파일

| 파일 | 내용 |
|---|---|
| `demo/iam.tf` | Pod Identity Trust에 클러스터 ARN 조건 추가 |
| `demo/variables.tf` | SES 검증 강화. `kubernetes_version`, `eks_public_access_cidrs`, A/B Access Entry 신원 변수 추가 |
| `demo/ecr.tf` (신규) | 저장소 4개, 수명 주기 정책 |
| `demo/eks.tf` (신규) | 로그 그룹, EKS Auto Mode 클러스터, Access Entry 2개, 정책 연결 3개 |
| `demo/pod_identity.tf` (신규) | Association 2개 |
| `demo/outputs.tf` | ECR URL·ARN, EKS ARN·endpoint·버전·public endpoint 여부, Association ID 출력 |

- A의 `network*.tf`, `terraform.tfvars.example`, `README-network.md`는 수정하지 않았다.
- `.env.example` 사용자 변경과 `stash@{0}`는 그대로 두었다.

## 2. IAM 보완

지시서 2장 항목을 아래와 같이 반영했다. 별도의 IAM-R1~R3 문서는 저장소와 Notion에서 찾지 못해 지시서 2장 항목을 기준으로 삼았다.

| 항목 | 반영 |
|---|---|
| Pod Identity Trust에 클러스터 ARN 조건 | AI/Web Trust에 `aws:RequestTag/eks-cluster-arn = arn:aws:eks:ap-northeast-2:871528008257:cluster/foglio-eks` 추가. 기존 namespace, ServiceAccount 조건과 AND로 묶인다. ARN은 변수로 조립해 Role과 클러스터 사이 순환 의존이 생기지 않는다 |
| SES identity 와일드카드 차단 | identity ARN 정규식을 `identity/[^*?]+$`로 바꿨다. 발신 주소도 `*`, `?`, 공백이 없는 이메일 하나만 허용한다 |
| SES 발신 주소 일치 | identity는 발신 주소 자체 또는 그 도메인만 허용한다. 두 변수는 함께 지정하거나 함께 비워야 한다 |
| SES 실제 값 전달 | 기본값은 비워 둔다. 확정되면 로컬 tfvars(Git 제외)로 넘긴다 |
| Session Tag | 두 Association 모두 `disable_session_tags = false`(Plan 확인). Trust 조건이 세션 태그를 쓴다 |
| 유지 항목 | `AmazonEKSBlockStoragePolicyV2`, Bedrock 3개 문 최소 권한(정책 변경 없음) |

## 3. ECR (`ecr.tf`)

- 저장소 4개: `foglio-frontend`, `foglio-web`, `foglio-ai`, `foglio-game`
- 공통 설정: `IMMUTABLE`, `scan_on_push = true`, `AES256`, `force_delete = false`, 공통 태그(default_tags)
- 롤백 보호: 수명 주기 규칙은 **태그 없는 이미지만** 14일 뒤 만료한다. 태그가 있는 이미지(SHA, v2/v3)는 만료하지 않는다.
- A Push 권한: 기존 그룹 정책 `FoglioECRPushPolicy`를 재사용하고 새로 만들지 않았다(`simulate-principal-policy`, 대상 `user/foglio-hyeji`).

| 대상 | PutImage | InitiateLayerUpload | BatchGetImage |
|---|---|---|---|
| foglio-frontend | allowed | allowed | allowed |
| foglio-game | allowed | allowed | allowed |
| foglio-web | implicitDeny | implicitDeny | allowed |
| foglio-ai | implicitDeny | implicitDeny | allowed |

A의 `GetAuthorizationToken(*)`도 allowed다. A는 Frontend/Game에만 push할 수 있고 Web/AI는 pull만 된다. 합의와 같다.

노드 Pull 권한(`AmazonEC2ContainerRegistryPullOnly` v2 `simulate-custom-policy`):
- `GetAuthorizationToken(*)`, `BatchGetImage`, `GetDownloadUrlForLayer`: allowed
- `PutImage`: implicitDeny

## 4. EKS Auto Mode (`eks.tf`)

| 항목 | 값 |
|---|---|
| 클러스터, 리전 | `foglio-eks`, ap-northeast-2 |
| Kubernetes | `1.37` 고정. `describe-cluster-versions` 결과 서울 기본·STANDARD_SUPPORT, 표준 지원 종료일 2027-12-01 |
| 지원 정책 | `upgrade_policy.support_type = STANDARD`(연장 지원 요금 방지) |
| 서브넷 | A의 `aws_subnet.private[*]` 2개(10.20.10.0/24, 10.20.11.0/24) |
| Auto Mode | compute(`general-purpose`, `system` 내장 NodePool, Node Role 연결), elastic_load_balancing, block_storage 활성. `bootstrap_self_managed_addons = false` |
| 의존성 | `depends_on`: Cluster/Node Role 정책 연결 7개와 로그 그룹 |
| Endpoint | private 활성. public은 `eks_public_access_cidrs`가 있을 때만 켜고 `/32`만 허용한다. **미확정인 지금은 꺼져 있다**(0.0.0.0/0 없음) |
| 제어 평면 로그 | api, audit, authenticator. `/aws/eks/foglio-eks/cluster` 보존 7일, 로그 그룹을 클러스터보다 먼저 만든다 |
| 인증 | `authentication_mode = API`, 생성자 자동 관리자 끔 |

- 중복 설치 없음: Managed Node Group, Karpenter, AWS Load Balancer Controller, EBS CSI Driver, Pod Identity Agent 애드온을 정의하지 않았다.
- 용량 계획:
  - 내장 `general-purpose` 풀은 Auto Mode 기본값(On-Demand, C/M/R 계열)이다. 설계상 초기 노드는 1~2대(2~4 vCPU / 8~16 GiB)다.
  - workload 상한 4 vCPU / 16 GiB는 NodePool `limits`로 걸어야 한다. NodePool은 Kubernetes 리소스이므로 05 설계대로 Argo CD manifest로 관리한다(B 후속).
  - Linux/amd64는 Deployment의 `kubernetes.io/arch: amd64` nodeSelector와 이미지 플랫폼으로 맞춘다.
  - 내장 풀의 실제 아키텍처 요구 조건은 Apply 뒤 `kubectl get nodepool general-purpose -o yaml`로 확인한다(미확인).

### Access Entry

| 신원 | 정책 | 범위 |
|---|---|---|
| B `user/admin` | AmazonEKSClusterAdminPolicy | cluster |
| A `user/foglio-hyeji` | AmazonEKSAdminViewPolicy | cluster |
| A `user/foglio-hyeji` | AmazonEKSEditPolicy | namespace `foglio`, `monitoring` |

A 권한 검토 결과:
- Prometheus/Grafana의 CRD와 ClusterRole은 클러스터 범위 자원이다. 05 설계상 Monitoring Application을 Argo CD가 동기화하므로 A에게 클러스터 관리자 권한을 주지 않았다.
- A는 전체 조회와 `foglio`, `monitoring` namespace 편집(port-forward 포함)으로 운영과 관측을 할 수 있다.
- 기존 그룹 정책으로 A의 `eks:DescribeCluster`, `eks:AccessKubernetesApi`, `eks:ListPodIdentityAssociations`는 allowed이고 `eks:CreateCluster`는 implicitDeny다.

## 5. Pod Identity (`pod_identity.tf`)

| Association | Role |
|---|---|
| `foglio/foglio-ai` | `foglio-ai-pod-role` |
| `foglio/foglio-web` | `foglio-web-pod-role` |

- 클러스터와 Role을 직접 참조하므로 둘 다 만들어진 뒤에 생성된다.
- Frontend/Game용 Association과 Role은 없다.

## 6. 검증

| 명령 | 결과 |
|---|---|
| `terraform fmt -check -recursive` | 통과 |
| `terraform init -reconfigure -backend-config=bucket=...` | 성공 |
| `terraform validate` | Success |
| `terraform plan -out` (요약 후 Plan 파일 삭제) | exit 0, **`Plan: 44 to add, 0 to change, 0 to destroy`** |

### 6.1 리소스별 Plan 요약

| 구분 | 수 | 리소스 |
|---|---|---|
| A VPC(기존 15개 유지) | 15 | vpc 1, subnet 4, igw 1, eip 1, nat 1, route_table 2, association 4, default_security_group 1 |
| B IAM | 12 | iam_role 4, role_policy_attachment 7, role_policy 1 |
| B ECR | 8 | ecr_repository **4**, ecr_lifecycle_policy 4 |
| B EKS | 7 | cloudwatch_log_group 1, eks_cluster 1, eks_access_entry 2, eks_access_policy_association 3 |
| B Pod Identity | 2 | eks_pod_identity_association 2 |
| 합계 | 44 | 모두 create. update, delete, replace 없음 |

### 6.2 입력 검증 테스트

모두 CLI 예시 값으로만 실행했고 커밋하지 않았다.

| 입력 | 결과 |
|---|---|
| SES identity `identity/*` | Invalid value, exit 1 |
| 발신 `no@foglio.test` + identity `other.test` | Invalid value(주소·도메인 불일치) |
| 발신 `no@foglio.test` + identity `foglio.test`(도메인) | 45 to add(`web_ses` 추가) |
| `eks_public_access_cidrs = ["0.0.0.0/0"]` | Invalid value, exit 1 |
| `eks_public_access_cidrs = ["203.0.113.10/32"]`(문서용 예시 IP) | public endpoint true, 해당 /32만 허용 |

## 7. 예상 비용 (서울, AWS Price List API 2026-12-11 조회, 세금·크레딧 제외)

| 항목 | 단가 |
|---|---|
| EKS 클러스터(표준 지원) | 0.10 USD/h |
| NAT Gateway | 0.059 USD/h + 0.059 USD/GB 처리 |
| NAT 공인 IPv4 | 0.005 USD/h |
| c5.large | EC2 0.096 + Auto Mode 0.01152 USD/h |
| m5.large | 0.118 + 0.01416 USD/h |
| m5.xlarge | 0.236 + 0.02832 USD/h |
| gp3 | 0.0912 USD/GB-월 |

| 시나리오 | 시간당 | 24시간 | 48시간 |
|---|---|---|---|
| 고정비(EKS + NAT + IPv4), 노드 0대(앱 배포 전) | 0.164 | 3.94 | 7.87 |
| + 노드 c5.large 2대(하한) | 0.379 | 9.10 | 18.20 |
| + 노드 m5.large + m5.xlarge(참고 시나리오. 현재 코드에는 노드 용량 제한이 없어 상한이 아니다) | 0.561 | 13.46 | 26.93 |
| 변동비 추정: NAT 처리 5 GB/일, 제어 평면 로그, 노드 루트 EBS | | 약 +0.5~1 | 약 +1~2 |

- **추정치:** 24시간 약 4~15 USD, 48시간 약 8~29 USD. 최대값이 아니다.
- 노드 수와 종류는 Auto Mode가 스케줄 수요로 정하므로 실측이 필요하다.
- IAM, Pod Identity, 빈 ECR은 비용이 사실상 0이다.
- 제외 항목:
  - ALB: Ingress 적용 후 생성. 시간 비용 + LCU
  - DB용 EBS 10Gi: 약 0.03 USD/일
  - Bedrock 토큰, 이미지 저장
- Budgets 금액과 알림은 아직 정하지 않았다(사용자 결정 대기).

## 8. 미확정·차단 사항

| 항목 | 상태와 영향 |
|---|---|
| A/B 관리자 공인 IP | 미확정. public endpoint가 꺼진 채 Plan했다. **이 상태로 Apply하면 VPC 밖(개인 PC)에서 kubectl을 쓸 수 없다.** 같은 Plan으로 진행하려면 Apply 전에 IP를 받아 tfvars로 넘기고 Plan을 다시 만들어야 한다 |
| SES 발신 주소·identity | 미확정. Web Role에 SES 권한 없음(`web_ses_permission_configured = false`). Sandbox 수신자 IAM 필요 여부는 실발송으로 확인 |
| NodePool 상한, amd64 | Argo CD manifest(B 후속). 내장 풀 구성은 Apply 뒤 확인 |
| Pod Identity 실제 호출 | 배포 후 검증 |
| Apply | A의 Plan·비용 검토와 B의 명시 승인 전 미실행 |
