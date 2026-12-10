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
  description = "Web OTP 메일 발신 주소(SES_FROM_EMAIL과 같은 값). 미확정이면 비워 두고 SES 권한을 만들지 않는다"
  type        = string
  default     = ""
}

variable "ses_identity_arns" {
  description = "Web Pod가 SendEmail할 수 있는 SES identity ARN 목록(발신 주소 또는 도메인). 비우면 SES 권한을 만들지 않는다"
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for a in var.ses_identity_arns : can(regex("^arn:aws:ses:ap-northeast-2:871528008257:identity/.+$", a))])
    error_message = "ses_identity_arns는 이 계정 서울 리전의 SES identity ARN이어야 한다."
  }

  validation {
    condition     = (length(var.ses_identity_arns) == 0) == (var.ses_from_address == "")
    error_message = "ses_identity_arns와 ses_from_address는 함께 지정하거나 함께 비워야 한다."
  }
}
