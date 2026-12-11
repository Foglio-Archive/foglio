# FGL-14~16 B 실제 구성 — CHECKPOINT A 증적

- 작업자: B(상준), 실행 신원 `arn:aws:iam::871528008257:user/admin`
- 일시: 2026-12-11 (KST), 기준 main `eb06fc0` (#34, #36, #37, #43, #44, #45, #46, #47 병합 후)
- 실제 IP, 이메일, 토큰, 비밀번호는 기록하지 않는다. 로컬 원본은 저장소 밖 `~/.foglio-secrets/`(권한 600)에만 둔다.
- 이미지 빌드, ECR Push, 앱(Web/AI/Game/Frontend) Application 등록·Sync는 하지 않았다.

## 1. 기존 인프라 확인 (STEP 01)

| 항목 | 결과 |
|---|---|
| EKS `foglio-eks` | ACTIVE, 1.37 |
| `computeConfig.nodePools` (확인 시점) | `general-purpose`, `system` → PR #46 병합만 되고 Apply 안 된 상태였음 |
| 원인 조사 | 읽기 전용 `terraform plan` = `0 add / 1 change / 0 destroy`, `aws_eks_cluster.main` in-place, `node_pools`에서 `general-purpose`만 제거, CIDR 변경 없음 |
| Access Entry | admin, foglio-hyeji, 노드 Role, EKS 서비스 Role |
| Pod Identity | `foglio/foglio-web`, `foglio/foglio-ai` |
| ECR | frontend: `eks-v2`, `eks-v3` / game: `eks-v2` / web, ai: 이미지 없음 |
| 예산 | 월 30 USD 중 실제 12.565 USD |

### general-purpose 비활성화 Apply (상준 승인)

```
terraform plan -out=fgl13-gp-disable.tfplan   # SHA256 61e7a43d…e79c
terraform apply fgl13-gp-disable.tfplan
aws_eks_cluster.main: Modifications complete after 1m16s
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.
terraform plan -detailed-exitcode   # exit 0 (No changes)
```

적용 후 `computeConfig.nodePools = ["system"]`. `system`, `foglio-workload` NodePool, `default` NodeClass 모두 Ready.

## 2. PR 통합 확인 (STEP 02)

- 병합 완료: #34, #36, #43, #44, #45, #46, #47, #37(작업 중 병합, `eb06fc0`).
- main(+#37) 통합 검사 `check_r7b.py` 96/96 PASS: IngressClassParams AppProject 제외, 공통 자원 `foglio-platform` 단독 소유, Monitoring Sync B 한정, revision Sync override 요구, IP·Secret 없음, A/B 중복 소유 0.
- Web/AI 이미지는 아직 `sha256:REPLACE`, Frontend/Game은 digest 고정.

## 3. Namespace·RBAC·NodePool (STEP 03)

- `foglio`, `monitoring`, `argocd` 존재, `kubectl diff -f deploy/k8s/cluster/a-operator-rbac.yaml` 차이 없음 → 재생성 안 함.
- `nodepool-foglio-workload.yaml` 서버 dry-run 후 적용: `weight=50`, limits cpu 4 / memory 16Gi.
- **A 본인 AWS 프로필 검증은 미완료**(관리자 impersonation으로는 EKS Access Policy를 평가할 수 없음).

## 4. Argo CD v3.6.6 (STEP 04)

```
kubectl kustomize deploy/argocd/install           # 60 objects
kubectl apply -n argocd --server-side --force-conflicts --dry-run=server -k deploy/argocd/install   # 60 ok
kubectl apply -n argocd --server-side --force-conflicts -k deploy/argocd/install                   # 60 serverside-applied
```

- Pod 7개 Ready. 노드 1대 `foglio-workload` / c5a.large / on-demand에 배치.
- Service 9개 모두 ClusterIP. Ingress 0, LoadBalancer 0. CRD 3개 Established.
- argocd-cm: `requireOverridePrivilegeForRevisionSync=true`, `exec.enabled=false`, `users.anonymous.enabled=false`, `accounts.hyeji=login`. rbac `policy.default` 비어 있음.
- `port-forward svc/argocd-server 8080:443` → `/healthz` 200, `/api/version` v3.6.6.
- admin 비밀번호 변경 후 `argocd-initial-admin-secret` 삭제. 비밀번호는 로컬 파일에만 저장.

## 5. 저장소 연결 (STEP 05)

- fine-grained token, `Foglio-Archive/foglio` 한정, Contents Read-only.
- 앞의 토큰 2개는 쓰기 권한이 있어 등록하지 않음(실패하는 API 쓰기 요청이 403이 아닌 422).
- 최종 토큰 검증: contents 읽기 200, `POST git/refs` 403, `POST issues` 403, `git push --dry-run` → `Write access to repository not granted` 403.
- `argocd repo add`에 stdin 입력 옵션이 없어, 파일에서 읽어 선언형 repository Secret `argocd/repo-foglio`로 등록. `argocd repo list` STATUS Successful.

## 6. AppProject·hyeji (STEP 06)

- `foglio`, `foglio-platform` AppProject 서버 dry-run 후 적용.
- hyeji 실제 로그인(`Username: hyeji`, `Issuer: argocd`) 후 확인:

| 요청 | 결과 |
|---|---|
| can-i get/sync foglio-frontend, foglio-game | yes |
| can-i get foglio-monitoring, logs foglio-monitoring, get project foglio | yes |
| 실제 `app list` | foglio-monitoring만 보임 |
| 실제 `app logs foglio-monitoring` | 로그 출력 |
| can-i get/sync foglio-platform, 실제 `app get foglio-platform` | no / PermissionDenied |
| can-i sync foglio-web, foglio-ai | no |
| 실제 `app sync foglio-monitoring`, `--revisions 94.6.0 --source-positions 1` | PermissionDenied |
| 실제 `app set foglio-monitoring --revision`, `app delete` | PermissionDenied |
| can-i update/delete/create/override applications, create exec | no |
| can-i repositories/clusters 생성·변경, 실제 `repo add` | no / PermissionDenied |

- Frontend/Game의 실제 Sync는 해당 Application 등록 후 확인 필요.

## 7. Platform (STEP 07)

- `foglio-platform` 등록 → diff는 생성 2건(ConfigMap, StorageClass)뿐 → B(admin) 수동 Sync.
- `Synced to main (eb06fc0)`, `Healthy`, Phase Succeeded.
- `foglio-config`: `APP_ENV=production`, `PUBLIC_BASE_URL=http://localhost:3000`.
- `foglio-gp3`: `ebs.csi.eks.amazonaws.com`, gp3, encrypted true, WaitForFirstConsumer, Retain.

## 8. Monitoring (STEP 08)

- 사전 확인(helm template 94.6.0 + A values): CRD 10, ClusterRole/Binding 5쌍, Mutating/Validating webhook 각 1, Service 6개 모두 ClusterIP, Ingress·LB·PVC 없음, Prometheus emptyDir 5Gi, retention 2d, 컴포넌트별 requests/limits 지정. 모두 `foglio` AppProject 허용 범위.
- `grafana-admin` Secret은 B가 로컬 파일로 생성(키 `admin-user`, `admin-password`).
- `foglio-monitoring` 등록 후 B 최초 Sync:
  - 1차: Phase Failed — `Prometheus ... statefulset ... not found`(StatefulSet 생성 전 health 평가).
  - 2차(변경 없음): Succeeded, Synced, Healthy.
- Pod 5개 Ready(grafana, kube-state-metrics, operator, node-exporter, prometheus). Pending 0. Alertmanager는 values에서 비활성.
- Prometheus Target(API 서버 service proxy로 조회): grafana 1, operator 1, prometheus 2, kube-state-metrics 1, kubelet 3, node-exporter 1 — 모두 up.
- Grafana: `port-forward svc/kube-prometheus-stack-grafana 3001:80` → `/api/health` 200, admin 로그인 성공, 틀린 비밀번호 401, 대시보드 23개(“Foglio 필수 지표” 포함).
- 사용량(Prometheus): 노드 1대, CPU 사용률 0.541, 메모리 사용률 0.577. argocd CPU 0.153코어/메모리 546Mi, monitoring 0.067코어/673Mi. CPU requests 합계 0.27코어.
- Auto Mode에서는 Metrics API(`kubectl top`)를 쓸 수 없다.

## 9. SES (STEP 09)

- SES 서울: sandbox(`ProductionAccessEnabled=false`), 일일 200통, 초당 1통. 인증 identity 1개(B 발신 주소, SUCCESS).
- 로컬 tfvars(`*.tfvars` Git 제외)에 `ses_from_address`, `ses_identity_arns` 입력. 기존 validation 통과.
- Plan `fgl09-ses-web.tfplan`(SHA256 `1b7584e6…a2cc`): `1 to add, 0 to change, 0 to destroy`. 교체·삭제·EKS·CIDR 변경 없음.
  - `aws_iam_role_policy.web_ses[0]` → `foglio-web-pod-role`/`ses-send-otp`, `ses:SendEmail` 1개 identity, `StringEquals ses:FromAddress`.
- A 검토, 상준 승인 후 Apply: `Creation complete after 2s`, `1 added`. 재계획 No changes. `web_ses_permission_configured = true`.
- **미완료**:
  - A/B 시연 수신 주소 SES 인증
  - Web Pod 신원으로 실제 발송 확인(STEP 14)
  - sandbox에서 수신 identity 권한도 필요한지 실제 확인

## 10. Kubernetes Secret (STEP 10)

| Secret | 키 |
|---|---|
| `foglio/foglio-web-secrets` | TMDB_API_TOKEN, OTP_HMAC_SECRET(64자), AI_WEB_INTERNAL_TOKEN, GAME_WEB_INTERNAL_TOKEN, SES_FROM_EMAIL |
| `foglio/foglio-ai-secrets` | AI_WEB_INTERNAL_TOKEN, GAME_AI_INTERNAL_TOKEN |
| `foglio/foglio-game-internal` | GAME_WEB_INTERNAL_TOKEN, GAME_AI_INTERNAL_TOKEN |
| `monitoring/grafana-admin` | admin-user, admin-password |

- 공유 토큰 일치(SHA256 앞 12자 비교): AI_WEB web=ai, GAME_WEB web=game, GAME_AI ai=game.
- AI Provider 기본값 `bedrock` → OpenAI 키 미포함. AWS Access Key는 어떤 Pod에도 넣지 않음(Bedrock/SES는 Pod Identity).

## 11. IngressClassParams (STEP 11)

- 로컬 `~/.foglio-secrets/ingressclassparams.yaml` 검사 11/11(이름, internet-facing, ipv4, targetType ip, idle 120초, 자리표시자 없음, 0.0.0.0/0 없음, 서로 다른 공인 /32 두 개, 현재 B IP 포함).
- 서버 dry-run 후 적용. Argo CD Application에 포함하지 않음. Ingress가 아직 없어 ALB는 없음.

## 12. 비용·노드

- 노드 1대(c5a.large on-demand). Seoul 단가 EC2 0.086 USD/h, Auto Mode 관리 0.01032 USD/h.
- 월 예산 30 USD 중 실제 12.565 USD.

## 13. 앱 배포 전 차단 사항

1. Web/AI 이미지 빌드·ECR 등록(사용자 승인 필요), GitOps 매니페스트 digest 반영.
2. A의 AWS 프로필 STEP 03 권한 검증.
3. SES 수신 주소 인증, Web Pod 실제 발송 검증.
4. Frontend/Game Application 등록 후 hyeji 실제 Sync 검증.
