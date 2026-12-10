# FGL-13-B-02 인프라 구축 사전 점검

- 담당: B(상준)
- 점검 시각: 2026-12-11 02시대 (KST)
- 기준: Notion UPD-022 10-4장, 05. AWS 인프라 및 배포 설계
- 브랜치: `infra/FGL-13-b02-preflight` (main `d4d1311` 기준)
- 범위: 조회, 정책 시뮬레이션, Bedrock 최소 호출 1회. AWS 자원 생성·삭제, Terraform Apply, 이미지 업로드는 하지 않았다.

## 1. 결과 요약

| 구분 | 항목 |
|---|---|
| **완료** | PR #40 승인·CI·병합 확인, 로컬 main 최신화, `.env.example`과 stash 보존, `-force-copy` 후속 기록, 계정·리전 확인, Budgets 조회, 실습 NAT/EIP 사용 여부와 비용, SES 상태 확인, Bedrock 최소 호출, foglio-hyeji 권한 시뮬레이션 |
| **미확인** | AWS 지원금 잔액과 적용 범위(API로 조회 불가), 12월 예상 사용료(Cost Explorer 예측 데이터 부족), Cost Explorer에 반영되지 않은 최근 사용료 |
| **추가 승인 필요** | 팀 예산 상한과 Budgets 50/80/100% 알림(금액, 수신 이메일), 실습 NAT/EIP 스택 삭제, A 비용 조회 정책 생성·연결, SES 발신·수신 주소 인증, A/B 관리자 공인 IP 확정 |

## 2. PR #40과 Git

| 항목 | 결과 |
|---|---|
| A 승인 | `Shin-E2` APPROVED, 대상 커밋 `a5f5d1b` (COMMENTED 1건 포함) |
| CI | 8/8 pass (docker 4, frontend, python ai/game/web) |
| 병합 | 2026-12-10T17:18:15Z (KST 12-11 02:18) MERGED, 병합 커밋 `d4d1311`. 이미 병합되어 있어 다시 병합하지 않음 |
| 로컬 main | `git merge --ff-only origin/main`으로 `d4d1311`까지 최신화 |
| `.env.example` | 사용자 미커밋 변경 유지. 원래 stash(`user .env.example (preserved before FGL-13 main merge)`)도 그대로 둠. main으로 전환할 때 쓴 임시 stash는 충돌 없이 되돌린 뒤 정리 |

`git switch main`이 `.env.example` 때문에 중단된 상태에서 `merge --ff-only`가 실행되어 로컬 `infra/FGL-13-bootstrap-b`가 `d4d1311`로 fast-forward됐다. 원격은 바뀌지 않았고, `git reset --keep a5f5d1b`로 로컬 브랜치를 원래 위치로 되돌렸다.

## 3. 후속 보완 기록: 최초 State 이전 명령의 `-force-copy`

- 출처: UPD-022 10-4장 A 검토 참고 1건.
- 내용: `infrastructure/terraform/bootstrap/README.md`의 "최초 1회" 이전 명령 `terraform init -migrate-state -force-copy ...`에서 `-force-copy`를 빼야 한다. 그래야 대상 key에 이미 State가 있을 때 확인 질문 없이 덮어쓰는 실수를 막을 수 있다.
- 처리: 다음 Terraform PR(IAM/ECR/EKS)에서 README만 수정한다. 기존 Bootstrap State는 이미 `foglio/bootstrap/terraform.tfstate`에 있으므로 다시 이전하지 않는다.

## 4. AWS 계정과 비용

| 항목 | 결과 |
|---|---|
| 계정, 신원 | `871528008257`, `user/admin` |
| 리전 | `ap-northeast-2` |
| 12월 사용료 (Cost Explorer, 12-01~12-11) | Usage $2.55 + Tax $0.26. EC2-Other(NAT/EIP) $1.94, EC2 Compute $0.34, VPC(IPv4) $0.15, EKS $0.11 |
| 지원금(Credit) 적용 내역 | 최근 14개월 모두 $0. 지원금이 적용된 기록이 없음 |
| 지원금 잔액, 적용 범위 | **미확인.** `freetier get-account-plan-state`는 `ResourceNotFoundException`. 잔액과 적용 서비스 범위는 Billing 콘솔의 Credits 화면에서 사용자가 확인해야 함 |
| 12월 예상 사용료 | **미확인.** `ce get-cost-forecast`는 `DataUnavailableException`(이력 부족) |
| Budgets | `My Monthly Cost Budget` 월 $30, 현재 실제 지출 $2.81. 알림은 ACTUAL 85%, ACTUAL 100%, FORECASTED 100%. UPD-022의 50/80/100% 알림과 A 수신 설정은 아직 없음 |

Cost Explorer 값은 12-10 이후 갱신되지 않아 최근 사용료가 덜 반영되어 있을 수 있다.

## 5. 기존 실습 NAT Gateway와 EIP (삭제하지 않음)

| 항목 | 결과 |
|---|---|
| NAT `nat-01654ddafc60d774a` | available, 2026-12-09T01:27Z 생성, VPC `eksctl-factory-lab-cluster` |
| EIP | 1개, NAT에 연결됨 (`eksctl-factory-lab-cluster/NATIP`) |
| 사용 여부 | CloudWatch `BytesOutToDestination`과 `ActiveConnectionCount`가 0보다 큰 시간대는 12-09 10~11시(KST)뿐이다. 그 뒤 약 38시간 트래픽 0. VPC의 ENI는 NAT 자신의 것 1개뿐 |
| 비용 | Cost Explorer 일별(NAT 시간·바이트, 공인 IPv4) 12-09 $1.47, 12-10 $0.19(반영 지연). 단가 기준 시간당 $0.064(NAT $0.059 + IPv4 $0.005), 생성 후 약 40시간 누적 약 $2.6, 하루 약 $1.54 |
| 소속 | CloudFormation `eksctl-factory-lab-cluster` CREATE_COMPLETE (클러스터 자체는 이미 없음) |

정리는 별도 승인 후 `aws cloudformation delete-stack --stack-name eksctl-factory-lab-cluster`로 스택째 삭제하는 것을 권장한다.

## 6. SES (ap-northeast-2)

| 항목 | 결과 |
|---|---|
| Production access | false (**Sandbox**) |
| Sending | enabled, HEALTHY, 24시간 200건, 초당 1건, 최근 24시간 0건 |
| 인증된 신원 | **0개** (발신, 테스트 수신 모두 미인증) |

Sandbox에서는 발신 주소와 A/B 테스트 수신 주소를 모두 인증해야 한다. 주소를 정해 주면 `sesv2 create-email-identity`로 인증 메일을 보낸다(추가 승인 필요).

## 7. Bedrock

```text
aws bedrock get-inference-profile --inference-profile-identifier global.amazon.nova-2-lite-v1:0 → ACTIVE
aws bedrock-runtime converse --region ap-northeast-2 --model-id global.amazon.nova-2-lite-v1:0 \
  --messages '[{"role":"user","content":[{"text":"Reply with exactly: OK"}]}]' --inference-config maxTokens=8,temperature=0
→ "OK", end_turn, input 51 / output 4 tokens, 710 ms
```

B 계정 admin 신원으로 서울 리전 글로벌 추론 호출에 성공했다. Pod Identity 경유 호출은 EKS 구축 후 따로 검증한다.

## 8. foglio-hyeji 권한

- 그룹 `foglio-developers` 정책: `FoglioInfrastructureReadPolicy`, `FoglioECRPushPolicy`, `FoglioOperationsReadPolicy`, `IAMUserChangePassword`.
- 사용자에 직접 연결된 정책은 없다. 액세스 키 1개 Active, MFA 0개.
- 할당되지 않은 가상 MFA 장치 `mfa/foglio-hyeji`가 남아 있다(A가 쓰지 않으면 삭제 대상, 별도 승인).
- `FoglioSelfManageCredentials`는 연결 0이다.

`simulate-principal-policy` 결과:

| 검사 | 결과 |
|---|---|
| 인프라 조회 (`ec2:DescribeVpcs/NatGateways`, `eks:ListClusters/DescribeCluster/ListAccessEntries`, `ecr:DescribeRepositories`, `iam:ListAttachedUserPolicies`) | allowed |
| ECR push: foglio-frontend, foglio-game | allowed |
| ECR push: foglio-web, foglio-ai | implicitDeny (의도대로) |
| ECR pull: 4개 저장소 | allowed |
| `ecr:GetAuthorizationToken` | allowed |
| `eks:AccessKubernetesApi`, `eks:DescribeCluster` (`cluster/foglio-eks`) | allowed (`cluster/foglio*` 범위) |
| **비용: `budgets:ViewBudget`, `ce:GetCostAndUsage`, `ce:GetCostForecast`** | **implicitDeny** |
| State S3 `GetObject`, `ListBucket` | implicitDeny (합의대로 B Plan 출력만 검토) |
| 생성: `eks:CreateCluster`, `ec2:CreateVpc`, `iam:CreatePolicy`, `ecr:CreateRepository` | implicitDeny |

- EKS 접근: IAM 쪽은 충분하다. Kubernetes 권한은 EKS 생성 시 Terraform에 A용 access entry와 Access Policy를 넣어야 생긴다. A는 Prometheus/Grafana 설치에 클러스터 범위 권한이 필요하다고 요청했으므로 범위는 B가 정해야 한다.
- A 비용 검토에 필요한 최소 권한(생성하지 않음, 승인 필요). Budgets는 `budgets:ViewBudget`, 비용 내역은 `ce:GetCostAndUsage`다.

  ```json
  {
    "Version": "2012-10-17",
    "Statement": [
      { "Sid": "ViewBudgets", "Effect": "Allow", "Action": "budgets:ViewBudget",
        "Resource": "arn:aws:budgets::871528008257:budget/*" },
      { "Sid": "ReadCost", "Effect": "Allow",
        "Action": ["ce:GetCostAndUsage", "ce:GetCostForecast"], "Resource": "*" }
    ]
  }
  ```

## 9. A/B 관리자 공인 IP

**미확정.**
- PR #34(OPEN)의 `deploy/k8s/base/ingress/ingressclassparams.yaml`에 `inboundCIDRs: [REPLACE_TEAM_CIDRS]` 자리표시자가 남아 있다.
- A 증적(`FGL-15-A-k8s.md`)에도 "IP 값은 수집하지 않았다"고 되어 있다.
- Notion 05, 07, UPD-022에도 값이 없다. 두 사람의 `/32`를 받아야 ALB를 배포할 수 있다.

## 10. 실행 명령 (요약)

```text
gh pr view 40 --json state,reviewDecision,reviews,mergeCommit; gh pr checks 40
git fetch origin; git stash push -- .env.example; git switch main; git merge --ff-only origin/main; git stash pop
aws sts get-caller-identity; aws configure get region
aws ce get-cost-and-usage (SERVICE, RECORD_TYPE, Credit 필터, USAGE_TYPE 일별); aws ce get-cost-forecast
aws budgets describe-budgets / describe-notifications-for-budget; aws freetier get-account-plan-state
aws ec2 describe-nat-gateways / describe-addresses / describe-network-interfaces
aws cloudwatch get-metric-statistics (AWS/NATGateway BytesOutToDestination, ActiveConnectionCount)
aws cloudformation describe-stacks --stack-name eksctl-factory-lab-cluster
aws sesv2 get-account / list-email-identities
aws bedrock get-inference-profile; aws bedrock-runtime converse (1회, maxTokens=8)
aws iam list-attached-group-policies / list-policies / list-mfa-devices / list-virtual-mfa-devices / list-access-keys
aws iam simulate-principal-policy (foglio-hyeji)
```
