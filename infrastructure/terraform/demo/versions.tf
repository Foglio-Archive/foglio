# demo 루트 모듈의 Terraform, provider 버전과 공통 태그를 고정한다.
# S3 backend 실제 값은 backend.hcl(Git 제외)로 주입한다. 예시는 backend.hcl.example 참고.
terraform {
  # backend "s3"의 use_lockfile(S3 네이티브 잠금)이 1.10부터 지원되므로 하한을 1.10으로 둔다.
  required_version = ">= 1.10, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # 부분 설정(partial configuration). bucket, key 등은 init 시 -backend-config로 넣는다.
  backend "s3" {}
}

provider "aws" {
  region = var.aws_region

  # 모든 리소스에 공통 태그를 붙여 비용 조회와 정리 대상 확인에 쓴다.
  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      Owner       = var.owner
      ManagedBy   = "terraform"
    }
  }
}
