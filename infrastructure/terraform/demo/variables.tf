variable "aws_region" {
  description = "배포 리전"
  type        = string
  default     = "ap-northeast-2"
}

variable "project" {
  description = "리소스 이름 접두사와 Project 태그 값"
  type        = string
  default     = "foglio"
}

variable "environment" {
  description = "Environment 태그 값"
  type        = string
  default     = "demo"
}

variable "owner" {
  description = "Owner 태그 값 (팀 또는 담당 역할 이름, 개인정보 금지)"
  type        = string

  validation {
    condition     = length(trimspace(var.owner)) > 0
    error_message = "owner는 비워 둘 수 없다."
  }
}

variable "cluster_name" {
  description = "EKS 클러스터 이름. 서브넷의 kubernetes.io/cluster/<이름> 태그에 쓴다 (B의 EKS 코드와 같은 값이어야 함)"
  type        = string
  default     = "foglio-eks"
}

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
