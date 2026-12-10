# FGL-13-B-01 Terraform S3 State Bootstrap 및 공통 Terraform 기반

- 담당: B(상준)
- 브랜치: `infra/FGL-13-bootstrap-b`
- 코드 커밋: `8a02d3a` (Plan을 만들고 승인받은 커밋)
- 실행일: 2026-12-11 01시대 (KST)
- 실행 신원: 계정 `871528008257`, `user/admin`, 리전 `ap-northeast-2`
- State 파일, Plan 원본, 자격 증명은 이 문서와 Git에 포함하지 않는다.

## 1. 버전

| 항목 | 고정 범위 | 실제 |
|---|---|---|
| Terraform | `>= 1.11.0, < 2.0.0` (S3 `use_lockfile` 정식 지원은 1.11부터) | 1.17.3 |
| hashicorp/aws | `~> 6.75` | 6.75.0 |
| `.terraform.lock.hcl` | windows_amd64, linux_amd64, darwin_amd64, darwin_arm64 해시 포함 | bootstrap, demo 동일 |

## 2. 변경 파일

| 파일 | 내용 |
|---|---|
| `infrastructure/terraform/bootstrap/versions.tf`, `providers.tf`, `variables.tf` | 버전 고정. provider는 `ap-northeast-2`, `allowed_account_ids = ["871528008257"]`, `default_tags` 4개 |
| `bootstrap/main.tf` | State 버킷, Versioning, SSE-S3, Public Access Block, BucketOwnerEnforced, HTTPS-only 정책 |
| `bootstrap/outputs.tf` | `state_bucket_name`, `state_bucket_arn` |
| `bootstrap/backend.tf` | 자신의 State: `foglio/bootstrap/terraform.tfstate`, `use_lockfile = true` |
| `bootstrap/README.md` | 최초 로컬 apply, S3 이전, demo init 절차 |
| `demo/versions.tf`, `providers.tf`, `variables.tf`, `outputs.tf` | 공통 provider와 변수(`aws_region`, `project`, `environment`, `owner`, `cluster_name`), 공통 출력 |
| `demo/backend.tf` | `foglio/demo/terraform.tfstate`, `use_lockfile = true`. bucket은 `-backend-config`로 넘김 |
| `bootstrap/.terraform.lock.hcl`, `demo/.terraform.lock.hcl` | provider 잠금 파일 |
| `.gitignore` | `backend_override.tf`, `backend.hcl`, `tfplan`, `*.tfplan` 추가 |
| `bootstrap/.gitkeep`, `demo/.gitkeep` | 삭제 |
| `docs/evidence/FGL-13-B-bootstrap.md` | 이 문서 |

`demo/terraform.tfvars.example`은 PR #35에 같은 경로 파일이 있어서 만들지 않았다. 만들면 병합할 때 add/add 충돌이 난다.

## 3. Bootstrap 구성

| 설정 | 값 |
|---|---|
| 버킷 | `foglio-tfstate-871528008257-ap-northeast-2` |
| 보호 | `force_destroy = false`, `lifecycle.prevent_destroy = true` |
| 버전 관리 | Enabled |
| 암호화 | SSE-S3 (AES256) |
| Public Access Block | 4개 항목 모두 true |
| 객체 소유권 | BucketOwnerEnforced (ACL 비활성) |
| 버킷 정책 | `DenyInsecureTransport`: `aws:SecureTransport = false`인 요청의 `s3:*`를 Deny |
| 태그 | Project=foglio, Environment=demo, Owner=foglio-team, ManagedBy=terraform |
| DynamoDB 잠금 테이블 | 만들지 않음 |

## 4. State와 Lockfile 구조

```text
s3://foglio-tfstate-871528008257-ap-northeast-2/
└── foglio/
    ├── bootstrap/terraform.tfstate        (+ .tflock, 작업 중에만 존재)
    └── demo/terraform.tfstate             (첫 demo apply 때 생성, + .tflock)
```

- 두 State는 key가 다르다. 같은 key를 쓰지 않는다.
- 잠금은 State 옆의 `<key>.tflock` 객체로 한다(S3 조건부 쓰기). 작업이 끝나면 삭제된다.

## 5. 실행 명령과 결과

### 5.1 승인 전 (커밋 `8a02d3a`)

```text
terraform fmt -check -recursive                        → 통과
bootstrap: backend_override.tf(local) 작성 후 terraform init → 성공
terraform providers lock -platform=windows_amd64 -platform=linux_amd64 -platform=darwin_arm64 -platform=darwin_amd64 → 성공
terraform validate                                      → Success
terraform plan -out=tfplan                              → Plan: 6 to add, 0 to change, 0 to destroy
demo: terraform init -backend=false; terraform validate → Success
demo 공통 파일 + PR #35 네트워크 파일(임시 폴더): init -backend=false, validate, fmt -check → 통과, 변수·출력 중복 없음
git merge-tree (이 브랜치 + origin/infra/FGL-13-vpc)    → 충돌 없음
```

### 5.2 Apply 직전 재확인

| 항목 | 결과 |
|---|---|
| `aws sts get-caller-identity` 계정 | 871528008257 |
| 리전 (`aws configure get region`) | ap-northeast-2 |
| `terraform show -json tfplan` 동작 | create 6, read 1 (`data.aws_iam_policy_document`), update 0, delete 0 |
| 코드 변경 | HEAD = `8a02d3a`, `git diff 8a02d3a` 결과 Terraform 파일 변경 없음. tfplan(23:56)은 모든 `.tf`(23:51) 이후 생성 |

작업 트리의 `.env.example` 변경은 이 작업과 무관한 사용자 변경이다. 건드리지 않았고 커밋하지 않았다.

### 5.3 Apply

```text
terraform apply tfplan
→ Apply complete! Resources: 6 added, 0 changed, 0 destroyed.
  state_bucket_name = "foglio-tfstate-871528008257-ap-northeast-2"
```

### 5.4 실제 AWS 설정 검증

| 명령 | 결과 |
|---|---|
| `s3api get-bucket-location` | ap-northeast-2 |
| `s3api head-bucket --expected-bucket-owner 871528008257` | 성공 (소유 계정 일치), BucketRegion ap-northeast-2 |
| `s3api get-bucket-versioning` | Enabled |
| `s3api get-bucket-encryption` | AES256 |
| `s3api get-public-access-block` | BlockPublicAcls, IgnorePublicAcls, BlockPublicPolicy, RestrictPublicBuckets 모두 true |
| `s3api get-bucket-ownership-controls` | BucketOwnerEnforced |
| `s3api get-bucket-policy` | `DenyInsecureTransport` 1개 문 (Deny, `s3:*`, 버킷과 `/*`, `aws:SecureTransport=false`) |
| `s3api get-bucket-policy-status` | IsPublic = False |
| `s3api get-bucket-tagging` | 태그 4개 일치 |
| `curl http://<bucket>.s3.ap-northeast-2.amazonaws.com/` (비TLS) | 403 |
| `s3api list-buckets` | 계정의 버킷은 이 버킷 1개. 다른 AWS 자원은 만들지 않음 |

### 5.5 Bootstrap State 이전

```text
로컬 terraform.tfstate → 저장소 밖 ~/.foglio-tfstate-backup/bootstrap-20261211T011708/ 복사 (sha256 일치)
Remove-Item backend_override.tf
terraform init -migrate-state -force-copy -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"
→ backend type changed from "local" to "s3", Successfully configured the backend "s3"
```

| 검증 | 결과 |
|---|---|
| 원격 객체 | `foglio/bootstrap/terraform.tfstate` 1개 버전 (IsLatest, 11,732 bytes, SSE AES256) |
| `terraform state list` | 7개 (`aws_*` 6개 + `data.aws_iam_policy_document.tfstate`) |
| 로컬 백업과 원격 State 비교 | resources 7개의 instance 속성 전부 같음, outputs 같음 |
| serial, lineage | 원격 serial 1, 이전 과정에서 새 lineage가 부여됨. 리소스 내용은 같으므로 유실이나 중복 없음 |
| 중복 생성 | 없음 (버킷 1개, 재계획 No changes) |

### 5.6 재계획

```text
terraform plan -detailed-exitcode
→ No changes. Your infrastructure matches the configuration.  exit=0
```

### 5.7 demo Backend 초기화

```text
cd demo
terraform init -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"
→ Successfully configured the backend "s3"
.terraform/terraform.tfstate backend config:
  bucket=foglio-tfstate-871528008257-ap-northeast-2, key=foglio/demo/terraform.tfstate,
  region=ap-northeast-2, encrypt=true, use_lockfile=true, dynamodb_table=None
terraform validate → Success
terraform plan -detailed-exitcode → exit 2, 리소스 변경 없음. 공통 출력값 2개(aws_region, cluster_name)만 추가 예정
```

demo는 apply하지 않았다(이번 승인 범위가 아님). 그래서 원격에 `foglio/demo/terraform.tfstate` 객체는 아직 없고, 통합 Plan을 apply할 때 생긴다.

### 5.8 State key 분리

| State | key |
|---|---|
| bootstrap | `foglio/bootstrap/terraform.tfstate` (원격 객체 확인) |
| demo | `foglio/demo/terraform.tfstate` (backend 설정 확인) |

### 5.9 S3 Locking 검증

1. Bootstrap에서 `terraform plan`(A)을 시작하고 0.5초 뒤 `terraform plan -lock-timeout=0s`(B)를 실행했다.
2. B 결과:
   ```text
   Error: Error acquiring the state lock
     Path:      foglio-tfstate-871528008257-ap-northeast-2/foglio/bootstrap/terraform.tfstate
     Operation: OperationTypePlan
     Version:   1.17.3
   ```
   A는 exit 0, No changes.
3. 두 작업이 끝난 뒤 `head-object foglio/bootstrap/terraform.tfstate.tflock` → 404 (잠금 해제됨).
4. 버전 기록에도 `.tflock` 객체의 생성과 삭제 마커가 남아 있어, init과 plan마다 잠금을 잡고 놓은 것을 확인했다.
5. `force-unlock`은 사용하지 않았다.

참고: `terraform console`은 State를 읽을 때만 잠금을 잡고 바로 놓아서 충돌 재현에 쓸 수 없었다.

### 5.10 임시 로컬 State 정리

- 이전과 검증이 끝난 뒤 작업 디렉터리의 `bootstrap/terraform.tfstate`와 적용이 끝난 `tfplan`을 삭제했다.
- 백업은 `%USERPROFILE%\.foglio-tfstate-backup\bootstrap-20261211T011708\terraform.tfstate`에만 남겼다. 권한은 SYSTEM, Administrators, 본인 사용자뿐이고 저장소 밖이다. 원격 State에 버전 관리가 켜져 있지만, 이 백업은 IAM, ECR, EKS까지 포함한 최초 전체 인프라 통합 Plan 검증이 끝날 때까지 삭제하지 않는다(R6).
- `git status --ignored` 결과 State, Plan, override 파일이 추적되지 않는 것을 확인했다.

## 6. PR #35 호환성

- #35는 `network.tf`, `network_variables.tf`, `network_outputs.tf`, `terraform.tfvars.example`만 추가한다. provider, backend, 공통 변수는 B 파일에 둔다는 UPD-022 10장 합의와 맞다.
- `network.tf`가 참조하는 `var.project`, `var.environment`, `var.cluster_name`은 `demo/variables.tf`에 있다. #35 README가 기대하는 provider `default_tags`(Project, Environment, Owner, ManagedBy=terraform)도 `demo/providers.tf`에 있다.
- 합쳐서 validate와 fmt를 통과했고 변수·출력 이름이 겹치지 않는다. `git merge-tree` 결과 충돌도 없다(`.gitignore`의 `backend.hcl`, `tfplan`, `*.tfplan` 세 줄은 #35와 같은 위치, 같은 내용).
- #35는 2026-12-11 main(`7407909`)에 병합됐다. 통합 검증 결과는 6.1에 있다.

### 6.1 main 병합 후 통합 검증 (2026-12-11, #35 병합 후)

- `git fetch origin` 후 `origin/main`(`7407909`, #35 병합 포함)을 `infra/FGL-13-bootstrap-b`에 `--no-ff`로 병합했다. Terraform 파일과 `.gitignore`에서 충돌은 없었다.
- 사용자의 미커밋 `.env.example` 변경은 병합 전에 `git stash`로 보존했다.
  - main(#32)의 주석 변경과 한 줄이 충돌했다. 사용자 제목 주석과 main 설명 주석을 둘 다 남기는 방식으로 풀었다.
  - stash 원본과 비교해 사용자 변경은 모두 그대로이고, main 주석 2줄만 추가된 것을 확인했다.
  - 이 파일은 계속 미커밋 상태로 둔다.
- `.gitignore`: Terraform 규칙에 중복 줄이 없다(`sort | uniq -d` 결과 0). `backend.hcl`, `tfplan`, `*.tfplan`은 #35와 같은 줄이라 한 번만 남았다.
- `demo/`의 변수·출력 이름 중복: 0개.

| 명령 | 결과 |
|---|---|
| `terraform fmt -check -recursive` | 통과 |
| bootstrap `init -backend-config=bucket=...`, `validate` | 성공, Success |
| bootstrap `plan -detailed-exitcode` | No changes, exit 0 |
| demo `init -backend-config=bucket=...`, `validate` (공통 + 네트워크) | 성공, Success |
| demo `plan -detailed-exitcode` (조회 전용, Plan 파일 저장 안 함) | `Plan: 15 to add, 0 to change, 0 to destroy`, exit 2 |

- 통합 Plan의 15개는 #35 증적의 A Plan과 같은 구성이다. VPC 1, 서브넷 4, IGW 1, EIP 1, NAT 1, 라우트 테이블 2, 연결 4, 기본 SG 잠금 1이다.
- AZ는 `ap-northeast-2a`, `ap-northeast-2b`가 자동 선택됐고, 출력값은 공통 2개와 네트워크 7개다.
- Apply는 하지 않았다. 원격 객체는 여전히 `foglio/bootstrap/terraform.tfstate` 하나뿐이다.

### 6.2 코드 검수 보완 (R1~R6)

GitHub 코드 검수에서 제안된 항목이다. R2와 R3은 이번 보완 지시에 포함되지 않아 처리 대상이 아니다.

| 항목 | 처리 | 결과 |
|---|---|---|
| R1 S3 backend 계정 제한 | `bootstrap/backend.tf`, `demo/backend.tf`의 `backend "s3"`에 `allowed_account_ids = ["871528008257"]` 추가. provider의 `allowed_account_ids`, backend의 bucket/key/region/encrypt/use_lockfile은 유지 | `init -reconfigure -backend-config="bucket=..."` 성공. `.terraform/terraform.tfstate`에 `allowed_account_ids: ['871528008257']` 반영. State 이전이나 신규 생성 없음 |
| R2, R3 | 이번 지시에 포함되지 않음 | 처리 안 함 |
| R4 README State 이전 명령 | `terraform output -state ...`로 버킷명을 조회하던 명령을 실제로 성공한 `terraform init -migrate-state -force-copy -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"`로 교체 | 최초 1회 절차(완료)와 이전 후 재초기화 절차(`init -reconfigure`)를 분리해 문서화. 이번 작업에서 `-migrate-state`는 다시 실행하지 않음 |
| R5 통합 검증 | main 병합 `025645e`, 증적 `6e7fe34`, demo Plan 15/0/0은 승인되어 완료 처리. R1 후 회귀 검증 실행 | 아래 표 |
| R6 State 백업 보관 | 로컬 Bootstrap State 백업은 IAM/ECR/EKS를 포함한 최초 전체 인프라 통합 Plan 검증이 끝날 때까지 삭제하지 않음 | `bootstrap/README.md`의 "로컬 State 백업 보관 기준"과 이 문서 5.10에 명시 |

R1 이후 회귀 검증 (2026-12-11):

| 명령 | 결과 |
|---|---|
| `terraform fmt -check -recursive` | 통과 |
| bootstrap `init -reconfigure -backend-config=bucket=...` | 성공 |
| bootstrap `validate` | Success |
| bootstrap `plan -detailed-exitcode` | No changes, exit 0 |
| demo `init -reconfigure -backend-config=bucket=...` | 성공 |
| demo `validate` | Success |
| demo `plan -detailed-exitcode` (Plan 파일 저장 안 함) | `Plan: 15 to add, 0 to change, 0 to destroy`, exit 2 |
| 원격 State | 객체는 `foglio/bootstrap/terraform.tfstate` 1개, 버전 1개, LastModified `2026-12-10T16:17:14Z`(이전 시점 그대로). `state list` 7개 |
| 기존 리소스 | 버킷은 State 버킷 1개뿐. VPC는 기존 2개(`172.31/16`, `192.168/16`), EKS 없음, ECR은 `hello-web`뿐. 변화 없음 |

- 다른 계정 자격 증명으로 실패하는지는 다른 계정 자격 증명이 없어 실제로 시험하지 못했다.
- apply, destroy, State 재이전, key 변경은 하지 않았다. A의 네트워크 파일은 수정하지 않았다.

## 7. 비용과 보안

- **비용:** S3 State는 KB 단위라 저장과 요청 비용이 월 $0.01 미만이다. 버전이 쌓여도 영향은 무시할 수준이다.
- **보안:**
  - 버킷은 공개가 차단되어 있고 HTTPS만 허용하며 ACL이 비활성이다. 삭제 보호도 켜져 있다.
  - 액세스 키는 코드에 없다. 다른 계정에 apply되는 것은 `allowed_account_ids`로 막는다.
  - `foglio-hyeji`에는 State 권한을 주지 않았다. A는 B의 통합 Plan 결과를 검토한다(UPD-022 10-2).
  - IAM 사용자·그룹, DynamoDB, VPC, EKS, ECR은 만들지 않았다.

## 8. 미완료 항목

- PR 병합: 팀원 검토 후 진행한다.
- demo 첫 apply와 통합 Plan: #35 병합, IAM/ECR/EKS 코드 작성 후 진행한다(다음 단계).
- 로컬 State 백업 삭제: 최초 전체 인프라 통합 Plan 검증 후 진행한다(R6).

## 9. 다음 단계 인수인계

- demo 초기화 명령은 `terraform init -backend-config="bucket=foglio-tfstate-871528008257-ap-northeast-2"`이다. `backend.hcl`로 넘겨도 된다(Git 제외).
- #35 병합 후 같은 `demo/` 루트 모듈에 B의 `iam.tf`, `ecr.tf`, `eks.tf`를 추가하고 통합 Plan을 만든다. A는 그 Plan과 비용을 검토한다.
- State 버킷은 `prevent_destroy`라 `terraform destroy`로 지워지지 않는다. 발표 후 정리할 때도 기본으로 보존한다(UPD-022 6장).
