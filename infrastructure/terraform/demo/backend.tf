# bucket은 bootstrap 출력 state_bucket_name을 terraform init -backend-config로 넘긴다.
terraform {
  backend "s3" {
    key          = "foglio/demo/terraform.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true

    allowed_account_ids = ["871528008257"]
  }
}
