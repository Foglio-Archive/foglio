# FGL-13-B-03 IAM Terraform 구현

- 담당: B(상준)
- 작업일: 2026-12-11 (KST)
- 브랜치: `infra/FGL-13-iam-b`
  - 사전 점검 증적 커밋 `2338973`이 들어 있는 `infra/FGL-13-b02-preflight`에서 분기했다.
  - 최신 `origin/main`(`833d53d`, #38·#39 포함)을 병합해 `f1981f0`이 되었다.
- 범위: 코드 작성과 검증만 했다. **Terraform Apply, Destroy, AWS 리소스 생성은 하지 않았다.**

## 1. 작업 준비

| 항목 | 결과 |
|---|---|
| PR #40 | MERGED (`d4d1311`) |
| 최신 main | `833d53d` (#38, #39 병합). 이 브랜치에 `--no-ff`로 병합. `infrastructure/`, `.env.example` 변경 없음 |
| `2338973` | `git merge-base --is-ancestor 2338973 HEAD` 통과 (SHA 그대로 보존) |
| `.env.example`, stash | 사용자 미커밋 변경과 `stash@{0}` 유지, 커밋하지 않음 |
| bootstrap README | 최초 이전 명령에서 `-force-copy` 제거, 확인 질문이 나오면 대상 key가 비었는지 확인하라는 주석 추가 |
| 원격 State | 재이전 없음. 원격 객체는 `foglio/bootstrap/terraform.tfstate` 하나뿐 (demo State 미생성) |

## 2. 구현 (`infrastructure/terraform/demo/iam.tf`)

### 2.1 EKS Auto Mode 클러스터 Role `foglio-eks-cluster-role`

- Trust: `eks.amazonaws.com`, `sts:AssumeRole`, `sts:TagSession`. AWS 문서 "Amazon EKS Auto Mode cluster IAM role"과 같다.
- 관리형 정책 5개: `AmazonEKSClusterPolicy`, `AmazonEKSComputePolicy`, `AmazonEKSBlockStoragePolicyV2`, `AmazonEKSLoadBalancingPolicy`, `AmazonEKSNetworkingPolicy`.
- Block Storage는 현재 문서 기준으로 **V2**를 쓴다. V1 `AmazonEKSBlockStoragePolicy`도 계정에 있지만 문서가 지정한 정책이 아니다.
- `AmazonEKSComputePolicy`의 `iam:PassRole`은 `iam:PassedToService = ec2.amazonaws.com`으로 제한돼 있다(정책 본문 v7 확인).
- 관리자 전체 권한(`AdministratorAccess` 등)은 붙이지 않았다.

### 2.2 EKS Auto Mode 노드 Role `foglio-eks-node-role`

- Trust: `ec2.amazonaws.com`, `sts:AssumeRole`.
- 관리형 정책 2개: `AmazonEKSWorkerNodeMinimalPolicy`, `AmazonEC2ContainerRegistryPullOnly`.
- Bedrock과 SES 권한은 노드에 주지 않는다. 앱 권한은 Pod Identity로만 준다.

### 2.3 Pod Identity Trust (AI, Web 공통)

- `pods.eks.amazonaws.com`, `sts:AssumeRole`, `sts:TagSession`.
- AWS Pod Identity 문서의 제한 예시대로 `aws:RequestTag/kubernetes-namespace = foglio`, `aws:RequestTag/kubernetes-service-account = foglio-ai | foglio-web` 조건을 넣었다. 각 Role은 자기 ServiceAccount 세션으로만 맡을 수 있다.
- Pod Identity association은 `eks.tf`에서 만든다(이번 범위 아님).

### 2.4 AI Pod Role `foglio-ai-pod-role`

인라인 정책 `bedrock-nova-2-lite-invoke`는 Bedrock 문서 "Global cross-Region inference"의 필수 3개 문을 따른다. 액션은 `bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream`이다.

| Sid | Resource | 조건 |
|---|---|---|
| GlobalProfile | `arn:aws:bedrock:ap-northeast-2:871528008257:inference-profile/global.amazon.nova-2-lite-v1:0` | `aws:RequestedRegion = ap-northeast-2` |
| RegionalModelViaProfile | `arn:aws:bedrock:ap-northeast-2::foundation-model/amazon.nova-2-lite-v1:0` | 리전 + `bedrock:InferenceProfileArn = 위 프로필` |
| GlobalModelViaProfile | `arn:aws:bedrock:::foundation-model/amazon.nova-2-lite-v1:0` | `aws:RequestedRegion = unspecified` + `bedrock:InferenceProfileArn` |

대상 모델 ARN 2개는 사전 점검의 `get-inference-profile` 결과(모델 목록)와 같다. B 계정 admin 신원으로 실제 호출에 성공했다는 사실(FGL-13-B-02 7절)을 바탕으로 했다. Pod Identity를 거친 실제 호출은 EKS 구축 후 검증한다.

### 2.5 Web Pod Role `foglio-web-pod-role`

- Web 코드에서 AWS를 호출하는 곳은 `services/web/app/services/mail.py`의 `boto3.client("sesv2").send_email(FromEmailAddress=...)` 하나뿐이다. 그래서 필요한 권한은 `ses:SendEmail` 하나다.
- 인라인 정책 `ses-send-otp`: `ses:SendEmail`, Resource는 `var.ses_identity_arns`, 조건은 `ses:FromAddress = var.ses_from_address`.
- **SES 발신 주소가 미확정이라 두 변수 기본값은 비어 있다.** 이 경우 Web Role은 만들어지지만 SES 정책은 만들어지지 않는다(`count = 0`). 출력 `web_ses_permission_configured = false`로 미구성 상태가 드러난다. 다른 IAM 코드는 이 값과 상관없이 plan할 수 있다.
- 변수 검증: identity ARN은 이 계정 서울 리전 형식이어야 하고, 두 변수는 함께 지정하거나 함께 비워야 한다.
- **미완료:** 실제 발신 identity가 없어서 Web SES 권한은 구성되지 않았다. Sandbox에서 수신자 identity도 IAM Resource에 넣어야 하는지는 SES 접근 제어 문서에 나와 있지 않아 확인하지 못했다. 실제 발송으로 검증해야 한다. (2026-12-11 SEC-06 갱신: 수신자 ARN은 IAM Resource에 넣지 않는다. identity는 발신 주소나 그 도메인만 허용하도록 검증을 강화했다. Sandbox 테스트 수신자는 SES에서 따로 인증한다. `FGL-13-B-03-05-security.md` 참고)

### 2.6 변수와 출력

- `variables.tf`에 추가: `ses_from_address`(기본 `""`), `ses_identity_arns`(기본 `[]`, 검증 2개).
- `outputs.tf`에 추가: `eks_cluster_role_arn`, `eks_node_role_arn`, `ai_pod_role_arn`, `web_pod_role_arn`, `web_ses_permission_configured`.
- A의 `network*.tf`는 수정하지 않았다(`git diff` 0줄).

## 3. 검증

### 3.1 관리형 정책 존재 (`aws iam get-policy`)

| 정책 | 기본 버전 | 갱신일 |
|---|---|---|
| AmazonEKSClusterPolicy | v10 | 2026-02-12 |
| AmazonEKSComputePolicy | v7 | 2026-05-18 |
| AmazonEKSBlockStoragePolicyV2 | v2 | 2026-10-26 |
| AmazonEKSLoadBalancingPolicy | v10 | 2026-08-20 |
| AmazonEKSNetworkingPolicy | v3 | 2026-08-21 |
| AmazonEKSWorkerNodeMinimalPolicy | v1 | 2024-10-02 |
| AmazonEC2ContainerRegistryPullOnly | v2 | 2026-11-17 |

Role 이름 4개(`foglio-eks-cluster-role`, `foglio-eks-node-role`, `foglio-ai-pod-role`, `foglio-web-pod-role`)는 계정에 아직 없다(`NoSuchEntity`). 이름 충돌이 없다.

### 3.2 Terraform

| 명령 | 결과 |
|---|---|
| `terraform fmt -check -recursive` | 통과 |
| demo `init -reconfigure -backend-config=bucket=...` | 성공 |
| demo `validate` | Success |
| demo `plan` (Plan 파일은 요약 후 삭제, apply 안 함) | `Plan: 27 to add, 0 to change, 0 to destroy` |

Plan 구성:

| 구분 | 수량 | 리소스 |
|---|---|---|
| A VPC (기존과 같음) | 15 | vpc 1, subnet 4, internet_gateway 1, eip 1, nat_gateway 1, route_table 2, route_table_association 4, default_security_group 1 |
| B IAM (추가) | 12 | iam_role 4, iam_role_policy_attachment 7 (클러스터 5, 노드 2), iam_role_policy 1 (`ai_bedrock`) |
| 변경, 삭제 | 0 | 기존 AWS 자원 변경·삭제 계획 없음 |

- SES 조건부 경로 확인. 명령줄에서 `example.com` 예시 값을 넘긴 plan은 커밋하지 않았다. 결과는 `aws_iam_role_policy.web_ses[0]`이 추가되어 28 to add이고, `ses:SendEmail`, `ses:FromAddress` 조건이 렌더링됐다.
- 변수 검증 확인:
  - 발신 주소만 넣으면 → "함께 지정하거나 함께 비워야 한다" 오류
  - 다른 계정·리전 ARN을 넣으면 → "이 계정 서울 리전의 SES identity ARN" 오류

### 3.3 AI Bedrock 정책 시뮬레이션 (`simulate-custom-policy`, Plan에 렌더링된 정책 JSON)

| 요청 | 결과 |
|---|---|
| 프로필 ARN, `InvokeModel`, `InvokeModelWithResponseStream`, 리전 ap-northeast-2 | allowed, allowed |
| 리전 모델, 프로필 경유 | allowed |
| 글로벌 모델(`arn:aws:bedrock:::`), `RequestedRegion=unspecified`, 프로필 경유 | allowed |
| 리전 모델 직접 호출(프로필 없음) | implicitDeny |
| 다른 모델(`amazon.nova-pro-v1:0`) | implicitDeny |
| `bedrock:CreateModelCustomizationJob`, `ses:SendEmail`, `s3:GetObject`, `iam:PassRole` | 모두 implicitDeny |

## 4. 최소 권한 검토

- 클러스터와 노드 Role은 AWS가 Auto Mode용으로 지정한 관리형 정책만 쓴다. 노드 Role에는 ECR pull과 최소 노드 권한만 있다.
- AI Role은 한 개 모델의 글로벌 프로필 호출만 허용한다. 모델 직접 호출, 다른 모델, 다른 서비스는 거부된다.
- Web Role은 SES 한 개 액션만 허용하고, identity ARN과 발신 주소 조건으로 묶는다. 값이 정해지기 전에는 권한이 0이다.
- Frontend와 Game용 AWS Role은 만들지 않았다. 기존 IAM 사용자·그룹, GitHub OIDC, Terraform CI 관련 코드도 없다.
- 비밀값, 토큰, 액세스 키는 코드에 없다.

## 5. 미확정·미완료 (별도 관리)

| 항목 | 상태 |
|---|---|
| SES 발신 주소, identity ARN | 미확정. Web SES 권한 미구성(`web_ses_permission_configured = false`) |
| SES Sandbox 수신자 IAM 필요 여부 | 문서 미기재, 실제 발송으로 검증 필요 |
| A/B 관리자 공인 IP | 미확정 (#34 `REPLACE_TEAM_CIDRS`). IAM 범위 밖, ALB 배포 전 필요 |
| Pod Identity association, EKS access entry | 다음 단계 `eks.tf` |
| A 비용 조회 정책 연결 | 별도 승인 전 미연결 |
| Apply | 승인 전 실행하지 않음 |

## 6. 참고: 실습 스택 정리 결과 (사용자 지시로 수행)

- 이 작업 전에 사용자 요청("eksctl-factory-lab-cluster/VPC 관련 삭제")으로 CloudFormation 스택 `eksctl-factory-lab-cluster`를 삭제했다.
- 진행 순서: 종료 보호 해제 → `delete-stack`. 스택 밖의 EKS 클러스터 SG를 먼저 지우려던 시도는 DependencyViolation으로 실패했다.
- 결과는 `DELETE_COMPLETE`(2026-12-10T17:29:46Z)다. NAT `nat-01654ddafc60d774a`, EIP, VPC `192.168.0.0/16`, IAM Role 2개, 클러스터 SG가 모두 사라졌다.
- 남은 VPC는 기본 VPC 하나다. 이후 추가 삭제는 하지 않았다.
