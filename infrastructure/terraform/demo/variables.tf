variable "aws_region" {
  description = "AWS 리전"
  type        = string
  default     = "ap-northeast-2"
}

variable "aws_account_id" {
  description = "다른 계정에 실수로 적용하지 않도록 provider에서 허용하는 유일한 계정"
  type        = string
  default     = "871528008257"
}

variable "project" {
  description = "프로젝트 이름 (태그, 리소스 이름 접두사)"
  type        = string
  default     = "foglio"
}

variable "environment" {
  description = "환경 이름"
  type        = string
  default     = "demo"
}

variable "owner" {
  description = "Owner 태그 값 (팀 합의 값)"
  type        = string
  default     = "foglio-team"
}

variable "cluster_name" {
  description = "EKS 클러스터 이름. 서브넷 kubernetes.io/cluster 태그에도 쓰인다"
  type        = string
  default     = "foglio-eks"
}
