terraform {
  # S3 native locking(use_lockfile)은 1.11부터 정식 지원된다.
  required_version = ">= 1.11.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}
