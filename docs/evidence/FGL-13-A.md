# FGL-13-A VPC 네트워크 Terraform 코드 증적

- 작업일: 2026-12-10
- 브랜치: `infra/FGL-13-vpc` (기준: `main` `4af0326`)
- 담당: A (VPC 네트워크 코드 작성과 plan 검토). EKS, IAM, ECR, S3 state bootstrap과 apply는 B 담당
- 범위: 코드 작성과 로컬 정적 검증까지. AWS 계정 대상 `plan`, `apply`는 하지 않았다

## 1. 만든 파일

`infrastructure/terraform/demo/` 아래에 만들었다.

| 파일 | 내용 |
| --- | --- |
| `network.tf` | VPC, 기본 보안그룹 잠금, IGW, public/private subnet 각 2개, EIP, NAT 1개, 라우팅 테이블 2개와 연결 |
| `network_variables.tf` | `vpc_cidr`, `availability_zones`, public/private 서브넷 CIDR |
| `network_outputs.tf` | `vpc_id`, `vpc_cidr`, `availability_zones`, `public_subnet_ids`, `private_subnet_ids`, `nat_gateway_id`, `nat_public_ip` |
| `terraform.tfvars.example` | 네트워크 입력 예시 |
| `README-network.md` | 구성, 실행 순서, 비용 추정 |

`.gitignore`에는 `backend.hcl`, `tfplan`, `*.tfplan`을 추가했다. 실제 버킷 이름과 plan 파일이 커밋되지 않게 하려는 것이다.

2026-12-10 팀 합의(UPD-022 2장)에 따라 공통 파일은 B 소유로 넘겼다. 처음 만든 `versions.tf`(provider, `backend "s3" {}`, `default_tags`), `variables.tf`의 공통 변수(`aws_region`, `project`, `environment`, `owner`, `cluster_name`), `backend.hcl.example`, `.terraform.lock.hcl`은 이 브랜치에서 뺐다. 네트워크 변수와 출력은 `network_variables.tf`, `network_outputs.tf`로 이름을 바꿔 B의 `variables.tf`, `outputs.tf`와 겹치지 않게 했다.

## 2. 설계 결정과 근거

| 항목 | 결정 | 근거 |
| --- | --- | --- |
| 리전 | `ap-northeast-2` | 노션 05 인프라 설계 3장 네트워크 표, ADR 리전 항목(확정) |
| CIDR | VPC `10.20.0.0/16`, public `10.20.0.0/24`, `10.20.1.0/24`, private `10.20.10.0/24`, `10.20.11.0/24` | 노션 05 3장 표의 설계값을 그대로 썼다 |
| AZ | 2개, 계정에서 사용 가능한 AZ 중 앞의 2개를 자동 선택. 변수로 고정 가능 | 노션 05 3장 "계정에서 실제 사용 가능한 2개 AZ 확인", 검증 계획 B Terraform 행 "VPC 2AZ와 단일 NAT" |
| NAT | 1개, 첫 번째 AZ public subnet | 노션 05 3장 "Private Route 0.0.0.0/0 -> NAT Gateway (AZ A)", 팀 결정 T26 "단일 NAT와 ALB를 유지" |
| 서브넷 태그 | public `kubernetes.io/role/elb=1`, private `kubernetes.io/role/internal-elb=1`, 둘 다 클러스터 태그 `shared` | 노션 05 3장 서브넷 태그 행. 클러스터 이름 기본값 `foglio-eks`는 노션 05 4장 클러스터 행 |
| VPC DNS | resolution, hostnames 모두 활성 | 노션 05 3장 VPC DNS 행 |
| state | S3 backend 부분 설정, `use_lockfile = true`, key `foglio/demo/terraform.tfstate` | 노션 05 Terraform 구성 절의 backend 예시. DynamoDB 잠금 미사용 |
| 파일 구조 | 단일 demo 루트 모듈을 서비스별 파일로 나눔 | 노션 05 "2인 프로젝트 기준 단일 demo root module을 AWS 서비스별 파일로 구분" |

### 2-1. CIDR

`/16` 안에서 public은 `10.20.0.x`, `10.20.1.x`, private은 `10.20.10.x`, `10.20.11.x`로 띄워 두었다. 대역만 보고도 public과 private을 구분할 수 있고 나중에 AZ나 계층을 늘릴 자리도 남는다. `/24`는 서브넷당 사용 가능한 IP가 251개다. Auto Mode는 Pod에 VPC IP를 직접 주므로 노드 2~4대와 Pod 수십 개 규모에서는 충분하다고 판단했다. 실제 IP 사용량은 구축 후 확인해야 한다.

### 2-2. 2 AZ

EKS 클러스터는 서로 다른 AZ의 서브넷을 최소 2개 요구하고 인터넷 공개 ALB도 AZ 2개 이상의 서브넷이 필요하다. 그래서 AZ 수는 2개가 하한이자 이번 범위의 최소 비용 구성이다. AZ 이름을 코드에 고정하지 않은 이유는 계정마다 AZ 이름과 실제 위치의 대응이 다를 수 있어서다.

### 2-3. 단일 NAT와 HA 비교

| 구분 | 단일 NAT (선택) | AZ별 NAT |
| --- | --- | --- |
| 고정비 (48시간, NAT와 EIP) | 약 USD 3.07 | 약 USD 6.14 |
| AZ A 장애 시 | 두 AZ 모두 private 아웃바운드 중단 | 남은 AZ는 계속 동작 |
| AZ 간 전송 | AZ B 트래픽이 AZ A NAT를 지나며 요금 발생 | 없음 |

수업 예산이 빠듯하고 시연 기간이 짧으므로 단일 NAT를 택했다. 운영으로 넘어가면 AZ별 NAT와 AZ별 private 라우팅 테이블로 바꾼다. TMDB, Bedrock, GitHub 같은 인터넷 호출이 있어서 VPC endpoint만으로 NAT를 없앨 수는 없다.

### 2-4. ALB용 서브넷 태그

EKS Auto Mode의 로드밸런서 기능(그리고 AWS Load Balancer Controller)은 서브넷을 자동으로 고를 때 태그를 본다. 인터넷 공개 ALB는 `kubernetes.io/role/elb=1`이 붙은 서브넷에, 내부 LB는 `kubernetes.io/role/internal-elb=1`이 붙은 서브넷에 만든다. 태그가 없으면 Ingress를 만들어도 ALB가 생성되지 않을 수 있다. 클러스터 태그는 같은 VPC에 클러스터가 여러 개일 때 어느 클러스터가 쓰는 서브넷인지 구분하는 용도다. 값 `shared`는 서브넷이 클러스터 전용 자원(`owned`)이 아니라 Terraform이 관리하는 공용 자원이라는 표시다.

### 2-5. 그 밖의 선택

- public subnet은 `map_public_ip_on_launch = false`로 두었다. 노드는 private subnet에만 둔다.
- 기본 보안그룹은 규칙을 모두 비워 잠갔다. 실수로 기본 보안그룹에 리소스가 붙어도 통신이 열리지 않게 하려는 것이다.
- VPC Flow Logs는 넣지 않았다. CloudWatch Logs 비용과 IAM 역할이 더 필요하다.

## 3. 실행한 명령과 결과

Terraform v1.17.2 (darwin_arm64)에서 실행했다. tflint와 checkov는 설치되어 있지 않아 실행하지 않았다.

```bash
cd infrastructure/terraform/demo
terraform fmt -check -recursive ..
echo $?
```

```text
0
```

```bash
terraform init -backend=false -input=false
```

```text
Initializing provider plugins...
- Reusing version 6.75.0 of hashicorp/aws from the dependency lock file
- Using previously-installed hashicorp/aws v6.75.0

Terraform has been successfully initialized!
```

첫 실행에서 `hashicorp/aws` 6.75.0을 내려받고 lock 파일을 만들었다. 위 출력은 lock 파일 생성 후 다시 실행한 결과다.

팀원이 Windows와 Linux(CI)에서도 같은 해시로 검증할 수 있게 플랫폼 해시를 추가했다.

```bash
terraform providers lock -platform=darwin_arm64 -platform=darwin_amd64 -platform=linux_amd64 -platform=windows_amd64
```

```text
- Obtained hashicorp/aws checksums for linux_amd64; Additional checksums for this platform are now tracked in the lock file
- Obtained hashicorp/aws checksums for windows_amd64; Additional checksums for this platform are now tracked in the lock file

Success! Terraform has updated the lock file.
```

```bash
terraform validate
```

```text
Success! The configuration is valid.
```

파일 분리 뒤에는 네트워크 파일 3개를 임시 디렉터리에 복사했다. 공통 변수 5개와 AWS provider만 담은 임시 파일을 같이 두고 다시 확인했다(임시 파일은 커밋하지 않음).

```bash
terraform fmt -check network.tf network_variables.tf network_outputs.tf
terraform init -backend=false -input=false
terraform validate
```

```text
Success! The configuration is valid.
```

`validate`는 AWS 자격증명 없이 문법과 타입만 검사한다. AZ 조회(`aws_availability_zones`)와 변수 검증 규칙은 `plan` 때 실제로 평가되므로 이번에는 확인되지 않았다.

### 3-1. 팀 계정 대상 네트워크 plan (2026-12-10)

A에게 발급된 팀 계정의 조회 전용 IAM 사용자로 네트워크 파일만 `plan`했다. S3 state가 아직 없어서 로컬 state와 `-lock=false`로 돌렸다. 공통 변수와 provider는 위와 같은 임시 파일을 썼다. `plan`은 자원을 만들지 않는다.

```bash
terraform plan -input=false -lock=false -var owner=foglio-team -out=net.tfplan
terraform show net.tfplan
```

```text
data.aws_availability_zones.available: Read complete after 0s [id=ap-northeast-2]
aws_subnet.public[0]   availability_zone = "ap-northeast-2a"  cidr_block = "10.20.0.0/24"
aws_subnet.public[1]   availability_zone = "ap-northeast-2b"  cidr_block = "10.20.1.0/24"
aws_subnet.private[0]  availability_zone = "ap-northeast-2a"  cidr_block = "10.20.10.0/24"
aws_subnet.private[1]  availability_zone = "ap-northeast-2b"  cidr_block = "10.20.11.0/24"
Plan: 15 to add, 0 to change, 0 to destroy.
```

- 만들어질 자원 15개: VPC 1, 서브넷 4, IGW 1, EIP 1, NAT 1, 라우팅 테이블 2, 연결 4, 기본 보안그룹 잠금 1.
- AZ 조회와 변수 검증 규칙이 실제 계정에서 통과했다. AZ는 `ap-northeast-2a`, `ap-northeast-2b`가 골라졌다.
- 같은 계정의 기존 VPC 대역(`172.31.0.0/16` 기본 VPC, `192.168.0.0/16` 이전 실습 VPC)과 `10.20.0.0/16`은 겹치지 않는다.
- 같은 조회에서 이전 실습 VPC에 NAT Gateway 1개와 연결된 공인 IP가 켜져 있는 것을 확인했다. 이번 Foglio 자원은 아니지만 시간당 과금되므로 계정 담당(B)에게 정리 여부를 확인 요청했다.
- 이 plan은 네트워크만 본 것이다. B의 EKS, IAM, ECR 코드와 합친 통합 plan은 S3 state를 쓰는 B 환경에서 돌리고 A가 결과를 검토한다.

## 4. 비용 추정

AWS 공개 가격 데이터(2026-12-10 조회, 서울)를 기준으로 한 추정치다. 자세한 표와 출처는 `infrastructure/terraform/demo/README-network.md` 5장에 있다.

| 리소스 | 단가 | 48시간 |
| --- | --- | --- |
| VPC, 서브넷, 라우팅, IGW | 무료 | 0 |
| NAT Gateway | USD 0.059/시간, 처리 USD 0.059/GB | USD 2.83 + 처리량 |
| NAT용 공인 IPv4 | USD 0.005/시간 | USD 0.24 |

AZ 간 데이터 전송 단가는 이번에 조회하지 않았다.

## 5. B에게 넘길 것

- 출력값: `vpc_id`, `private_subnet_ids`, `public_subnet_ids`, `vpc_cidr`, `availability_zones`
- 같은 demo 루트 모듈이므로 `eks.tf`에서 `aws_vpc.main.id`, `aws_subnet.private[*].id`를 바로 참조해도 된다.
- `cluster_name` 변수(기본 `foglio-eks`)를 EKS 클러스터 이름에도 같이 써야 서브넷 클러스터 태그와 맞는다.
- provider 블록, `default_tags`, backend, provider 잠금 파일과 공통 변수(`aws_region`, `project`, `environment`, `owner`, `cluster_name`)는 B 공통 파일에서 선언한다. `network.tf`는 `project`, `environment`, `cluster_name`을 참조한다. `default_tags` 값은 처음 초안과 같은 `Project`, `Environment`, `Owner`, `ManagedBy=terraform`을 권장한다.

## 6. 하지 않은 것

- `terraform apply`: 실행하지 않았다. 네트워크만 본 `plan`은 3-1에 있다. 통합 plan은 S3 state 버킷이 생긴 뒤 B 환경에서 돌리고 A가 검토한다.
- S3 state 버킷 생성: `bootstrap/` 범위라 만들지 않았다. backend 설정은 B 공통 파일 범위다.
- tflint, checkov 정적 분석 (도구 미설치).
- 보안그룹(ALB, 노드)과 VPC Flow Logs: Auto Mode가 만드는 규칙을 확인한 뒤 정한다.
