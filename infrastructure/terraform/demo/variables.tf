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

variable "ses_from_address" {
  description = "Web OTP 메일 발신 주소(SES_FROM_EMAIL과 같은 값). 실제 값은 Git에 넣지 않고 로컬 tfvars로 넘긴다. 미확정이면 비워 두고 SES 권한을 만들지 않는다"
  type        = string
  default     = ""

  validation {
    condition     = var.ses_from_address == "" || can(regex("^[^@*?\\s]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$", var.ses_from_address))
    error_message = "ses_from_address는 와일드카드 없는 이메일 주소 하나여야 한다."
  }
}

variable "ses_identity_arns" {
  description = "Web Pod가 SendEmail할 수 있는 SES identity ARN 목록. 발신 주소 자체 또는 그 도메인만 허용한다. 비우면 SES 권한을 만들지 않는다"
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for a in var.ses_identity_arns : can(regex("^arn:aws:ses:ap-northeast-2:871528008257:identity/[^*?]+$", a))])
    error_message = "ses_identity_arns는 이 계정 서울 리전의 SES identity ARN이어야 하고 와일드카드(*, ?)를 쓸 수 없다."
  }

  validation {
    condition     = (length(var.ses_identity_arns) == 0) == (var.ses_from_address == "")
    error_message = "ses_identity_arns와 ses_from_address는 함께 지정하거나 함께 비워야 한다."
  }

  validation {
    condition = alltrue([
      for a in var.ses_identity_arns : contains(
        [lower(var.ses_from_address), lower(element(concat(split("@", var.ses_from_address), [""]), 1))],
        lower(element(split("identity/", a), 1))
      )
    ])
    error_message = "ses_identity_arns의 identity는 ses_from_address 주소 자체 또는 그 도메인이어야 한다."
  }
}

variable "ses_sandbox_recipient_arns" {
  description = "SES sandbox에서 OTP를 받을 인증된 수신 이메일 identity ARN 목록. sandbox는 수신 identity에도 SendEmail 권한을 요구한다. 실제 값은 로컬 tfvars로만 넘기고, production access 승인 뒤에는 비운다"
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for a in var.ses_sandbox_recipient_arns : can(regex("^arn:aws:ses:ap-northeast-2:871528008257:identity/[^@*?\\s]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$", a))])
    error_message = "ses_sandbox_recipient_arns는 이 계정 서울 리전의 이메일 주소 identity ARN이어야 하고 도메인이나 와일드카드(*, ?)를 쓸 수 없다."
  }

  validation {
    condition     = length(var.ses_sandbox_recipient_arns) == 0 || var.ses_from_address != ""
    error_message = "ses_sandbox_recipient_arns는 ses_from_address와 ses_identity_arns가 지정된 경우에만 쓸 수 있다."
  }
}

variable "kubernetes_version" {
  description = "EKS Kubernetes 버전. 2026-12-11 기준 서울 리전 기본·표준 지원 버전(표준 지원 종료 2027-12-01)으로 고정한다"
  type        = string
  default     = "1.37"
}

variable "eks_public_access_cidrs" {
  description = "EKS public endpoint를 허용할 A/B 관리자 공인 IP(/32) 목록. 실제 값은 Git 제외 terraform.tfvars에만 넣는다. 기본값이 없어 값 없이 plan/apply할 수 없다"
  type        = list(string)

  validation {
    condition     = length(var.eks_public_access_cidrs) > 0
    error_message = "eks_public_access_cidrs가 비어 있다. A/B 공인 IP를 /32로 넣은 뒤 plan한다."
  }

  validation {
    condition = alltrue([
      for c in var.eks_public_access_cidrs :
      can(regex("^(\\d{1,3}\\.){3}\\d{1,3}/32$", c)) && can(cidrhost(c, 0)) && c != "0.0.0.0/32"
    ])
    error_message = "eks_public_access_cidrs는 올바른 IPv4 /32만 허용한다(0.0.0.0/0, 대역, 잘못된 주소 금지)."
  }
}

variable "b_admin_principal_arn" {
  description = "EKS 클러스터 관리자 Access Entry를 받을 B IAM 신원"
  type        = string
  default     = "arn:aws:iam::871528008257:user/admin"
}

variable "a_operator_principal_arn" {
  description = "EKS 조회와 foglio/monitoring 편집 Access Entry를 받을 A IAM 신원"
  type        = string
  default     = "arn:aws:iam::871528008257:user/foglio-hyeji"
}
