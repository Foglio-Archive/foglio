# FGL-16-B SES sandbox 수신 identity 권한 추가 증적

작성: B (상준), 2026-12-11. 이메일 주소와 그 ARN은 `<email>`로 가렸다.

## 증상

- A가 인증된 수신 주소로 OTP 요청 → 브라우저 503, Web 로그 `ses send failed: ClientError AccessDeniedException` 2건.

## 원인 확인 (변경 전, 조회만)

| 항목 | 결과 |
|---|---|
| `SES_FROM_EMAIL` Secret / tfvars `ses_from_address` / IAM 조건 `ses:FromAddress` / Resource identity | sha256 앞 12자리 모두 `fdfa4862aa50` (대소문자까지 일치) |
| `aws sesv2 get-account` | `ProductionAccessEnabled=false` (sandbox), `SendingEnabled=true` |
| `aws sesv2 list-email-identities` | EMAIL_ADDRESS 3개, 모두 `SUCCESS` |
| `aws iam simulate-principal-policy` (ses:SendEmail, FromAddress=발신 주소) | 발신 identity `allowed`, 다른 인증 identity 2개 `implicitDeny` |

결론: sandbox에서는 SendEmail 권한을 발신 identity와 **수신 identity** 모두에 대해 검사한다. Web Role은 발신 identity만 허용해서, 발신 주소가 아닌 주소로는 보낼 수 없었다. (#50 증적의 미확인 항목 "sandbox에서 수신 identity 권한도 필요한지"는 **필요함**으로 확인.)

## 변경

- `variables.tf`: `ses_sandbox_recipient_arns` 추가. 이 계정·서울 리전의 **이메일 주소 identity ARN만** 허용(도메인, `*`, `?` 불가). `ses_from_address`가 비어 있으면 쓸 수 없음.
- `iam.tf`: `resources = concat(var.ses_identity_arns, var.ses_sandbox_recipient_arns)`. `ses:FromAddress` 조건은 그대로라서 발신 주소는 고정이다.
- 로컬 tfvars(Git 제외): 인증된 수신 identity 2개(A, B 시험 주소)의 ARN만 넣었다.

## 실행

```text
terraform fmt -check                    → OK
terraform validate                      → Success
terraform plan -out=fgl16-ses-recipient.tfplan
  ~ aws_iam_role_policy.web_ses[0]  Resource: 1개 → 3개
  Plan: 0 to add, 1 to change, 0 to destroy.
terraform apply fgl16-ses-recipient.tfplan   23:32:21 → 23:32:29 KST
terraform plan -detailed-exitcode       → exit 0 (변경 없음)
```

## 검증 (simulate-principal-policy, ses:SendEmail)

| Resource | FromAddress=발신 주소 | FromAddress=other@example.com |
|---|---|---|
| 발신 identity | allowed | implicitDeny |
| 수신 identity 1 | allowed | implicitDeny |
| 수신 identity 2 | allowed | implicitDeny |
| 인증 안 된 `someone@example.com` | implicitDeny | — |

- 실제 메일 수신 확인은 A가 가입하면서 한다 (미실행).

## 롤백

- tfvars에서 `ses_sandbox_recipient_arns`를 비우고 plan/apply → Resource가 발신 identity 하나로 돌아간다.
- SES production access 승인 뒤에는 이 변수를 비운다.
