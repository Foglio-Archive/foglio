# A(FGL-13) 네트워크 입력값. 공통 변수(aws_region, project, environment, owner, cluster_name)와
# provider, backend는 B 소유 공통 파일(UPD-022 2장)에 두고 이 파일은 네트워크 값만 정의한다.

variable "vpc_cidr" {
  description = "VPC CIDR"
  type        = string
  default     = "10.20.0.0/16"

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr))
    error_message = "vpc_cidr는 올바른 IPv4 CIDR이어야 한다."
  }
}

variable "availability_zones" {
  description = "사용할 AZ 2개. 빈 목록이면 계정에서 사용 가능한(opt-in 불필요) AZ 중 앞의 2개를 자동 선택한다"
  type        = list(string)
  default     = []

  validation {
    condition     = length(var.availability_zones) == 0 || length(var.availability_zones) == 2
    error_message = "availability_zones는 비우거나 정확히 2개를 지정한다."
  }
}

variable "public_subnet_cidrs" {
  description = "AZ 순서대로 public subnet CIDR (ALB, NAT Gateway 위치)"
  type        = list(string)
  default     = ["10.20.0.0/24", "10.20.1.0/24"]

  validation {
    condition     = length(var.public_subnet_cidrs) == 2
    error_message = "public_subnet_cidrs는 2개여야 한다."
  }
}

variable "private_subnet_cidrs" {
  description = "AZ 순서대로 private subnet CIDR (EKS 노드, Pod 위치)"
  type        = list(string)
  default     = ["10.20.10.0/24", "10.20.11.0/24"]

  validation {
    condition     = length(var.private_subnet_cidrs) == 2
    error_message = "private_subnet_cidrs는 2개여야 한다."
  }
}
