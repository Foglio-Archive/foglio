# FGL-13-B-07 통합 인프라 Apply

- 담당: B(상준). 작업일: 2026-12-11 (KST)
- 브랜치: `infra/FGL-13-apply-b` (기준 `origin/main` `3d2b8b7`)
- 기준: Notion UPD-022 10-5~10-8 A/B 합의, PR #41 A 최종 APPROVED(`207c196`), Terraform 기준 `693170d`
- 원본 Plan, State, 실제 공인 IP, 비밀값은 이 문서와 Git에 없다. Plan 파일은 저장소 밖에 두었다.

## 1. 사전 확인

| 항목 | 결과 |
|---|---|
| PR #41 | `MERGED`(2026-12-11T01:21:59Z), 병합 커밋 `3d2b8b7`, head `207c196`, A `APPROVED`(207c196 기준) |
| 병합 범위 | `git diff 207c196 3d2b8b7` 0개 파일, `git diff 693170d 3d2b8b7 -- infrastructure/` 0개 파일 |
| 기존 작업 보존 | FGL-14/15 브랜치와 PR #44(OPEN) 그대로 둠. 작업은 별도 worktree에서 진행. `.env.example` 사용자 변경과 `stash@{0}` 보존 |
| 계정, 리전, 신원 | `871528008257`, `ap-northeast-2`, `user/admin` |
| A IP | tfvars 값 = Notion 10-5/10-8 A 측정값(같음) |
| B IP | **tfvars 값이 현재 실행 PC IP와 달랐다**(3시대 측정 뒤 회선 변경). 현재 측정값으로 교체하고 Plan을 새로 만들었다. 두 값 모두 `/32` |
| 비용, 예산 | 12월 1~11일 실제 6.65 USD / 월 30 USD(`My Monthly Cost Budget`), 남은 약 23.35 USD. 크레딧 없음 |
| 이전 실습 NAT, EIP | 없음(10-2의 `nat-01654ddafc60d774a`는 이미 정리됨) |
| Bootstrap State | `foglio/bootstrap/terraform.tfstate` LastModified 2026-12-10T16:17:14Z, 11,732 bytes(이전 그대로) |
| 기존 리소스 | EKS 클러스터 0개, `Project=foglio` VPC 0개, demo State 없음 |

Notion 10-9(12-11 10시대): 발표가 12/14(월) 오전으로 연기됨. 사용자 결정: **지금 Apply, 오늘 테스트, 주말에는 비활성화**(7장).

## 2. 최종 Plan (Apply한 Plan)

`infrastructure/terraform/demo`:

| 명령 | 결과 |
|---|---|
| `terraform fmt -check -recursive` | rc 0 |
| `terraform init -backend-config=bucket=foglio-tfstate-871528008257-ap-northeast-2` | 성공 |
| `terraform validate` | Success |
| `terraform plan -out=<저장소 밖>/fgl13-b07.tfplan` | `Plan: 43 to add, 0 to change, 0 to destroy.` |

| 구분 | create | 내역 |
|---|---|---|
| VPC | 15 | vpc, default SG, subnet 4, IGW, EIP, NAT, route table 2, association 4 |
| IAM | 12 | role 4, inline policy 1, attachment 7 |
| ECR | 8 | repository 4, lifecycle policy 4 |
| EKS | 6 | cluster, log group, access entry 2, policy association 2 |
| Pod Identity | 2 | `foglio/foglio-ai`, `foglio/foglio-web` |
| **합계** | **43** | `resource_changes.actions` 43개 모두 `["create"]` |

- 승인안(`693170d`, 43 create)과 차이: `eks_public_access_cidrs`의 B 값 하나. 자원 수, 종류, 동작은 같다.
- SES: `web_ses_permission_configured = false`(미설정 유지).
- Plan 파일: `fgl13-b07.tfplan`, 22,692 bytes
- **SHA256: `c15b47421c2a828762dd02607ad535f5b22da6a98acb86e59ed5c65ace00c5ff`** (Apply 직전 재확인, 같음)

## 3. Apply

```
terraform apply -input=false <저장소 밖>/fgl13-b07.tfplan
```

- `-target`, `-auto-approve`, `destroy` 사용 안 함(저장 Plan Apply).
- 시작 2026-12-11T01:34:15Z, 종료 01:43:29Z (KST 10:34:15 ~ 10:43:29). rc 0.
- `Apply complete! Resources: 43 added, 0 changed, 0 destroyed.`
- NAT Gateway 1m44s, EKS 클러스터 9m3s.
- **인프라 운영 시작: 2026-12-11 10:43:29 KST**(과금은 NAT 생성 시점 약 10:36부터).

## 4. 생성 리소스 검증 (AWS CLI 실측)

| 항목 | 결과 |
|---|---|
| VPC | `vpc-0ed3d446706fec876`, `10.20.0.0/16` |
| Public Subnet | `10.20.0.0/24`(2a), `10.20.1.0/24`(2b), `kubernetes.io/role/elb=1`, 자동 공인 IP 끔 |
| Private Subnet | `10.20.10.0/24`(2a), `10.20.11.0/24`(2b), `kubernetes.io/role/internal-elb=1` |
| NAT, EIP | `nat-03a66db4e39326373` available(public subnet), EIP 1개 연결 |
| Route Table | public → IGW(association 2), private → NAT(association 2), main 1 |
| IAM Role | `foglio-eks-cluster-role`(관리형 5), `foglio-eks-node-role`(WorkerNodeMinimal, ECR PullOnly), `foglio-ai-pod-role`(inline `bedrock-nova-2-lite-invoke`), `foglio-web-pod-role`(정책 없음, SES 미설정) |
| ECR | `foglio-frontend`, `foglio-web`, `foglio-ai`, `foglio-game`: IMMUTABLE, scanOnPush true, 이미지 0개 |
| EKS | `foglio-eks` **ACTIVE**, 1.37, support STANDARD, 인증 모드 API |
| Auto Mode | compute enabled(`general-purpose`, `system`, node role), ELB enabled, block storage enabled |
| API 접근 | public + private endpoint, `publicAccessCidrs` = A/B `/32` 2개(값은 로컬 tfvars) |
| Access Entry | `user/admin` → AmazonEKSClusterAdminPolicy. `user/foglio-hyeji` → AmazonEKSViewPolicy + group `foglio-a-operators`. 그 외 EKS 서비스 역할, node role(자동 생성) |
| Pod Identity | `foglio/foglio-web`, `foglio/foglio-ai` 2개 |
| CloudWatch | `/aws/eks/foglio-eks/cluster` 보존 7일, 로그 유형 api, audit, authenticator |

## 5. EKS 접근

```
aws eks update-kubeconfig --name foglio-eks --region ap-northeast-2 --alias foglio-eks
kubectl --context foglio-eks auth whoami      # arn:aws:iam::871528008257:user/admin
kubectl --context foglio-eks auth can-i '*' '*'   # yes
kubectl --context foglio-eks get ns           # default, kube-node-lease, kube-public, kube-system
kubectl --context foglio-eks get nodepool,nodeclass
```

- NodeClass `default` Ready(role `foglio-eks-node-role`). NodePool `general-purpose`, `system` Ready, 노드 0개.
- A 신원(`foglio-hyeji`) kubectl 확인은 A가 자기 프로필로 직접 한다(B-06 1장 원칙). RBAC manifest는 아직 적용하지 않았다.

## 6. State와 재계획

| 항목 | 결과 |
|---|---|
| demo Remote State | `s3://foglio-tfstate-871528008257-ap-northeast-2/foglio/demo/terraform.tfstate`, 99,043 bytes, SSE AES256, LastModified 01:43:30Z |
| `terraform state list` | 49(관리 리소스 43 + data source) |
| demo `terraform plan -detailed-exitcode` | exit 0, **No changes** |
| Bootstrap State | LastModified 2026-12-10T16:17:14Z 그대로. bootstrap `plan -detailed-exitcode -lock=false` exit 0 |

## 7. 비용

시간당 고정비(서울, 노드 없음): EKS 0.10 + NAT 0.059 + NAT 공인 IPv4 0.005 ≈ **0.164 USD**.

| 운영 | 고정비 추정 |
|---|---|
| 오늘 테스트 10시간 | 약 1.6 USD |
| 24시간 | 약 3.9 USD |
| 월요일 발표까지 계속(약 70시간) | 약 11.5 USD |

- 별도: 노드(Auto Mode 관리비 포함), ALB(시간당 0.0225 + LCU), EBS, CloudWatch Logs, NAT 데이터 처리(0.059 USD/GB), Bedrock, ECR 저장.
- 사용자 결정: 주말에는 비활성화. EKS 제어 평면과 NAT는 정지 기능이 없어 **비용을 멈추려면 삭제해야 한다.** 방법은 9장 후속 작업에서 결정한다.

## 8. 다음 단계 준비: 커스텀 NodePool, general-purpose 비활성화

B-06 2장 순서대로 진행했다.

1. EKS ACTIVE 확인(완료)
2. `nodeclass default`, `nodepool general-purpose/system` 확인(완료)
3. `deploy/k8s/cluster/nodepool-foglio-workload.yaml` 적용: `--dry-run=server` 통과 뒤 적용, `condition=Ready` 충족. 노드 0개(Pod 없음, 비용 없음)
4. Terraform 변경(이 브랜치): `eks.tf` `compute_config.node_pools = ["system"]`

| 명령 | 결과 |
|---|---|
| `terraform fmt -check -recursive` | rc 0 |
| `terraform validate` | Success |
| `terraform plan -out=<저장소 밖>/fgl13-b07-nodepool.tfplan` | `Plan: 0 to add, 1 to change, 0 to destroy.` |

- 변경: `aws_eks_cluster.main` **update in-place**, `compute_config.node_pools`에서 `"general-purpose"` 제거. replace, destroy 없음.
- Plan 파일 47,939 bytes, **SHA256 `be9e9d1836ad36046a879a8674c5fc3cdb77fcc97b4e902abd448a79cde2f711`**
- **Apply하지 않았다.** A 검토와 사용자 승인 뒤 저장 Plan으로 Apply한다. Apply 뒤 `system` 풀과 `default` NodeClass, `foglio-workload` 유지를 확인한다.

## 9. 작업 제한 준수

- 이미지 빌드, ECR Push, 앱 Deployment, Argo CD 설치·Sync: 하지 않음
- SES 권한 추가, A 네트워크 코드 수정, PR #44 병합, FGL-15 PR 생성, Bootstrap 버킷 변경: 하지 않음
- 실제 IP, 이메일, Secret, Plan 원본: Git에 없음

## 10. 후속 작업

| 항목 | 담당 | 상태 |
|---|---|---|
| general-purpose 비활성화 Plan(8장) A 검토, 승인, Apply | A 검토 / B Apply | 대기 |
| A 신원 kubectl 확인, `a-operator-rbac.yaml` 적용 | B 적용 / A 확인 | 대기 |
| ECR push(Frontend v2/v3, Game, Web, AI) | A / B | general-purpose 비활성화 뒤 |
| Argo CD 설치, Application Sync, 모니터링 | B | general-purpose 비활성화 뒤 |
| `ingressclassparams.yaml` B CIDR 교체(현재 IP 기준) | B | 대기 |
| SES identity 확정과 Web Role 권한 | B | Web 배포 전 별도 Plan |
| 주말 비활성화 방식 결정(전체 destroy 후 재Apply 등). ECR `force_delete = false`라 이미지가 있으면 destroy가 실패함. 삭제는 A/B 양쪽 승인 | A/B | 결정 필요 |
| 발표 장소 IP 추가 | A/B | 재Apply 전 재측정 |
