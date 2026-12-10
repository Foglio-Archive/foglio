# demo 네트워크 (VPC) Terraform

FGL-13 A 담당 범위인 VPC 네트워크 코드다. EKS, IAM, ECR은 같은 demo 루트 모듈에 B가 파일을 추가한다.

## 1. 구성

| 항목 | 값 |
| --- | --- |
| 리전 | `ap-northeast-2` |
| VPC | `foglio-vpc`, `10.20.0.0/16`, DNS resolution과 hostnames 활성 |
| AZ | 2개. `availability_zones`를 비우면 계정에서 사용 가능한 AZ 중 앞의 2개 |
| Public subnet | `10.20.0.0/24`, `10.20.1.0/24` (ALB, NAT Gateway) |
| Private subnet | `10.20.10.0/24`, `10.20.11.0/24` (EKS 노드, Pod) |
| 인터넷 게이트웨이 | 1개 |
| NAT Gateway | 1개, 첫 번째 AZ의 public subnet, Elastic IP 1개 |
| Public 라우팅 | `0.0.0.0/0 -> IGW` (public subnet 2개가 1개 테이블 공유) |
| Private 라우팅 | `0.0.0.0/0 -> NAT` (private subnet 2개가 1개 테이블 공유) |
| 기본 보안그룹 | 규칙 전부 제거(잠금) |
| VPC Flow Logs | 포함하지 않음 |

서브넷 태그:

| 서브넷 | 태그 |
| --- | --- |
| public | `kubernetes.io/role/elb = 1`, `kubernetes.io/cluster/<cluster_name> = shared` |
| private | `kubernetes.io/role/internal-elb = 1`, `kubernetes.io/cluster/<cluster_name> = shared` |

모든 리소스에는 provider `default_tags`로 `Project`, `Environment`, `Owner`, `ManagedBy=terraform`이 붙는다.

## 2. 파일

| 파일 | 내용 |
| --- | --- |
| `versions.tf` | Terraform `>= 1.10, < 2.0`, AWS provider `~> 6.0`, S3 backend 부분 설정, 공통 태그 |
| `variables.tf` | 리전, 이름, CIDR, AZ, 클러스터 이름 변수 |
| `network.tf` | VPC, 서브넷, IGW, EIP, NAT, 라우팅 테이블 |
| `outputs.tf` | B가 쓸 네트워크 출력값 |
| `terraform.tfvars.example` | 입력 예시 (`terraform.tfvars`로 복사, Git 제외) |
| `backend.hcl.example` | S3 backend 값 예시 (`backend.hcl`로 복사, Git 제외) |
| `.terraform.lock.hcl` | provider 버전과 해시 고정 (darwin arm64/amd64, linux amd64, windows amd64) |

`use_lockfile`(S3 네이티브 잠금)이 Terraform 1.10부터 지원되므로 하한을 1.10으로 잡았다.

## 3. 출력값 (B의 EKS 코드용)

| 출력 | 용도 |
| --- | --- |
| `vpc_id` | EKS 클러스터, 보안그룹 |
| `vpc_cidr` | 보안그룹 규칙 |
| `availability_zones` | 서브넷과 같은 순서의 AZ |
| `private_subnet_ids` | EKS 클러스터 `subnet_ids`, Auto Mode 노드 |
| `public_subnet_ids` | 인터넷 공개 ALB |
| `nat_gateway_id`, `nat_public_ip` | 외부 API 허용 목록이 필요할 때 |

같은 루트 모듈이므로 B의 `eks.tf`에서는 출력값 대신 `aws_vpc.main.id`, `aws_subnet.private[*].id`를 바로 참조해도 된다.

## 4. 실행 순서

S3 state 버킷은 `bootstrap/`에서 먼저 만든다. 이 디렉터리는 버킷을 만들지 않는다.

```bash
cd infrastructure/terraform/demo
cp backend.hcl.example backend.hcl            # bucket 값 수정
cp terraform.tfvars.example terraform.tfvars  # owner 값 확인
terraform fmt -check -recursive
terraform init -backend-config=backend.hcl
terraform validate
terraform plan -out=tfplan
```

`apply`는 팀원이 plan을 검토하고 승인한 뒤 지정 담당자 한 명이 같은 plan 파일로 실행한다. `tfplan`, state, `backend.hcl`, `terraform.tfvars`는 커밋하지 않는다.

## 5. 비용 추정 (ap-northeast-2)

아래는 추정치다. 단가는 AWS 공개 가격 데이터(2026-12-10 조회)를 기준으로 했고, 실제 청구액과 다를 수 있다.

| 리소스 | 단가 | 48시간 | 월(730시간) |
| --- | --- | --- | --- |
| VPC, 서브넷, 라우팅 테이블 | 무료 | 0 | 0 |
| 인터넷 게이트웨이 | 무료 (데이터 전송은 별도) | 0 | 0 |
| NAT Gateway 시간 | USD 0.059/시간 | USD 2.83 | USD 43.07 |
| NAT Gateway 처리량 | USD 0.059/GB | 10GB 처리 시 USD 0.59 | 사용량 비례 |
| NAT용 공인 IPv4 (EIP) | USD 0.005/시간 | USD 0.24 | USD 3.65 |

- 네트워크 고정비는 48시간 약 USD 3.07, 월 약 USD 46.72다 (처리량 제외).
- 두 번째 AZ의 private subnet 트래픽은 첫 번째 AZ의 NAT를 거치므로 AZ 간 데이터 전송 요금이 추가된다. 이 단가는 이번에 조회하지 않았다.
- ALB가 쓰는 공인 IPv4, 인터넷 아웃바운드 전송, EKS와 노드 비용은 이 표에 없다.
- 출처: [Amazon VPC 요금](https://aws.amazon.com/vpc/pricing/), [AWS Price List: VPC(서울)](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonVPC/current/ap-northeast-2/index.json) (공인 IPv4), 요금 페이지의 NAT Gateway 가격 데이터 `https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/natgateway.json` (서울 항목).

## 6. 설계 선택과 한계

- 단일 NAT: 비용을 줄이려는 의도적 선택이다. 첫 번째 AZ나 NAT에 장애가 나면 두 AZ의 private 아웃바운드(TMDB, Bedrock, 이미지 Pull)가 모두 끊긴다. 운영 확장 시 AZ별 NAT와 AZ별 private 라우팅 테이블로 바꾼다.
- public subnet `map_public_ip_on_launch = false`: public subnet에는 ALB와 NAT만 두고 노드는 두지 않는다.
- VPC Flow Logs는 CloudWatch Logs 비용과 IAM 역할이 추가되므로 넣지 않았다. 장애 분석이 필요해지면 별도로 추가한다.
- VPC endpoint(S3, ECR 등)는 넣지 않았다. 인터넷 API 호출 때문에 NAT를 없앨 수 없어서다.
