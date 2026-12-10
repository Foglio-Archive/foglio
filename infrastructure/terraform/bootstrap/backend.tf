# Bootstrap 자신의 State. 버킷이 생기기 전 첫 apply는 backend_override.tf(local)로 하고,
# 버킷 생성 뒤 override를 지우고 terraform init -migrate-state로 이 key에 옮긴다 (README.md 참고).
# demo는 foglio/demo/terraform.tfstate를 쓰므로 key가 겹치지 않는다.
terraform {
  backend "s3" {
    key          = "foglio/bootstrap/terraform.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true

    allowed_account_ids = ["871528008257"]
  }
}
