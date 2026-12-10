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

## 버킷 생성 후: Bootstrap State를 S3로 이전 (최초 1회, 2026-12-11 완료)

이미 이전을 마친 환경에서는 이 절차를 다시 실행하지 않는다. 아래 "재초기화"를 따른다.

먼저 로컬 `terraform.tfstate`를 저장소 밖(예: `~/.foglio-tfstate-backup/bootstrap-<시각>/`)에 복사해 둔다.

```powershell
Remove-Item backend_override.tf
terraform init -migrate-state -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"
# 복사 여부를 물으면 대상 key에 State가 없는지 확인한 뒤 yes. -force-copy는 기존 State를 묻지 않고 덮어쓸 수 있어 쓰지 않는다.
terraform state list            # 리소스 6개 + data 1개 확인
terraform plan -detailed-exitcode   # No changes, exit 0 확인
Remove-Item terraform.tfstate   # 이전과 plan 확인 뒤 작업 디렉터리의 로컬 사본만 삭제 (저장소 밖 백업은 유지)
```

## 재초기화 (S3 이전이 끝난 환경, 새 PC나 .terraform 삭제 후)

State는 이미 `foglio/bootstrap/terraform.tfstate`에 있다. 이전 없이 backend만 다시 연결한다.

```powershell
cd infrastructure/terraform/bootstrap
terraform init -reconfigure -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"
terraform plan -detailed-exitcode   # No changes, exit 0
```

`-migrate-state`나 `backend_override.tf`를 쓰지 않는다. 로컬 State가 원격 State를 덮어쓸 수 있다.

## 로컬 State 백업 보관 기준

저장소 밖 백업(`~/.foglio-tfstate-backup/bootstrap-20261211T011708/`)은 IAM, ECR, EKS까지 포함한 최초 전체 인프라 통합 Plan 검증이 끝날 때까지 삭제하지 않는다. 삭제할 때는 원격 State 버전 기록과 `terraform plan` No changes를 먼저 확인한다.

## demo backend 초기화

```powershell
cd ../demo
terraform init -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"
# backend 설정이 바뀐 뒤 다시 연결할 때: terraform init -reconfigure -backend-config="bucket=..."
```

두 backend 모두 `allowed_account_ids = ["871528008257"]`라 다른 계정 자격 증명으로는 init과 plan이 실패한다. `backend.hcl`(`bucket = "..."`)로 넘겨도 된다. `backend.hcl`, `tfplan`, `*.tfstate`, `backend_override.tf`는 Git에서 제외된다.

## 보호

- `force_destroy = false`, `prevent_destroy = true`: State 버킷은 `terraform destroy`로 지워지지 않는다. 발표 후 정리 때도 기본으로 보존한다.
- 버전 관리, SSE-S3, 퍼블릭 액세스 차단 4개, `BucketOwnerEnforced`, HTTPS 이외 요청 거부 정책.
