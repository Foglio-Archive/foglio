# Terraform State Bootstrap

Terraform State 전용 S3 버킷 `foglio-tfstate-871528008257-ap-northeast-2`를 만든다. B(관리자 신원)만 실행한다.

| State | Key | 잠금 |
|---|---|---|
| bootstrap | `foglio/bootstrap/terraform.tfstate` | `use_lockfile` (`.tflock`) |
| demo | `foglio/demo/terraform.tfstate` | `use_lockfile` (`.tflock`) |

DynamoDB 잠금 테이블은 쓰지 않는다.

## 최초 1회: 로컬 State로 버킷 생성

버킷이 생기기 전이라 `backend.tf`의 S3 backend를 쓸 수 없다. Git에서 제외된 override 파일로 잠시 로컬 State를 쓴다.

```powershell
cd infrastructure/terraform/bootstrap
'terraform { backend "local" {} }' | Out-File -Encoding ascii backend_override.tf
terraform init
terraform plan -out=tfplan
terraform apply tfplan          # Plan 검토와 승인 후
```

## 버킷 생성 후: Bootstrap State를 S3로 이전

먼저 로컬 `terraform.tfstate`를 저장소 밖(예: `~/.foglio-tfstate-backup/`)에 복사해 둔다.

```powershell
Remove-Item backend_override.tf
terraform init -migrate-state -backend-config="bucket=$(terraform output -state 'terraform.tfstate' -raw state_bucket_name)"
terraform plan                  # No changes 확인
Remove-Item terraform.tfstate, terraform.tfstate.backup   # 이전과 plan 확인 뒤 로컬 사본 삭제
```

## demo backend 초기화

```powershell
cd ../demo
terraform init -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"
```

`backend.hcl`(`bucket = "..."`)로 넘겨도 된다. `backend.hcl`, `tfplan`, `*.tfstate`, `backend_override.tf`는 Git에서 제외된다.

## 보호

- `force_destroy = false`, `prevent_destroy = true`: State 버킷은 `terraform destroy`로 지워지지 않는다. 발표 후 정리 때도 기본으로 보존한다.
- 버전 관리, SSE-S3, 퍼블릭 액세스 차단 4개, `BucketOwnerEnforced`, HTTPS 이외 요청 거부 정책.
