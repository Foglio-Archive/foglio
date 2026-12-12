# FGL-12/14/15/16 B — CHECKPOINT B 증적 (실제 서비스 배포·통합 검증)

- 작업자: B(상준). 일시: 2026-12-11 (KST). 기준 main `89a3e44` (#48 병합 후).
- 실제 공인 IP, 이메일 주소, OTP, 토큰, 비밀번호, Secret 값은 기록하지 않는다.
- 선행 증적: `FGL-12-B.md`(이미지 v1/v2 비교, PR #49), `FGL-16-B-checkpoint-a.md`(PR #50).
- 장애 대응·롤백 훈련과 GitOps v2→v3 전환은 다음 단계로 미룬다.

## 0. 요약

| STEP | 내용 | 결과 |
|---|---|---|
| 08-0 | 증적 PR #49, #50 생성 | 완료 (리뷰 대기) |
| 08-1 | #48 (Web/AI digest 고정) 병합 확인 | 완료. main `89a3e44`, **A 리뷰 기록 없이 병합** (보고 항목) |
| 09 | Web 배포, SQLite PVC, SES OTP | 완료 |
| 10 | AI 배포, Bedrock 호출 | 완료 |
| 11 | Game, Frontend, ALB | 완료. Frontend Sync는 **B가 `hyeji` 계정으로 수행** (상준 지시) |
| 12 | 브라우저 통합 기능 검증 | 9/9 통과 (Kino는 조치 후) |
| 13 | 모니터링·비용 | 완료. Grafana UI 화면 증적: B 완료(12-12), A는 A가 따로 |

## 1. 사전 조치: B 공인 IP 변경 (EKS API, ALB 허용 CIDR)

- 증상: EKS API 접속 시간 초과. 원인은 B 공인 IP 변경.
- 로컬 `terraform.tfvars`(저장소 밖)의 B 항목만 새 /32로 교체 → `terraform plan -out=fgl16-b-cidr.tfplan` (SHA256 `d5a3430d…55f2`).
- 상준 "Apply 승인" 후 적용:

```
terraform apply fgl16-b-cidr.tfplan
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.   # aws_eks_cluster.main in-place, 24s
terraform plan -detailed-exitcode                               # exit 0 (No changes)
```

- 로컬 `ingressclassparams.yaml`(저장소 밖)의 B 항목만 교체 후 재적용. A 항목은 변경하지 않음.

## 2. 이미지와 Digest (STEP 08)

| 이미지 | 태그 | Index digest |
|---|---|---|
| web | eks-v2 (src `e9d6c7b`) | `sha256:055f53d3eb097f3a713b1c41871842807d8633fe894815f5adb316cca32002cb` |
| ai | eks-v2 (src `e9d6c7b`) | `sha256:f3356d7a7c790572bcc6f2eb1d8f55dc36cf1a380bc43f2251183e55ca248121` |
| web | eks-v3 (src `eb06fc0`) | `sha256:0579249386fb35209ad0ba617f784c84c352cb5de85ca728e87cdafa6dd707ea` |
| ai | eks-v3 (src `eb06fc0`) | `sha256:9aff2c7834dae35e600c7b89de0509f80ec2335fc9a224f486f68d643b04abd3` |

- ECR: IMMUTABLE, scan on push, 기존 이미지 삭제 없음.
- 배포는 eks-v2 (#48). eks-v3는 다음 단계의 GitOps 전환·롤백 훈련용.

## 3. Web 배포와 SES OTP (STEP 09)

- Sync 20:25:56. Pod Ready, imageID = eks-v2 digest.
- PVC `foglio-db` Bound (gp3 10GiB, 암호화). 마이그레이션 `0001` + seed (장르 19, OTT 8), WAL 모드, 테이블 16개.
- `/health/live`, `/health/ready` 200.
- Pod 환경변수에 정적 AWS 키 없음 (Pod Identity 변수만 있음).
- 20:27:50 OTP 발송 (SES Sandbox 인증 주소 대상): HTTP 200. SES 발송 시도 집계 증가 확인.
- IAM: `foglio-web-pod-role` 인라인 `ses-send-otp` (`ses:SendEmail`, identity 1개, `ses:FromAddress` 조건). 수신자 ARN이나 와일드카드는 추가하지 않음.

## 4. AI 배포와 Bedrock (STEP 10)

- Sync 20:28:50. Pod Ready, imageID = eks-v2 digest.
- Pod 안에서 호출: 자격 증명 `container-role` → `assumed-role/foglio-ai-pod-role`, 모델 `global.amazon.nova-2-lite-v1:0`, HTTP 200, `end_turn`, 0.62s.
- AI→Web 내부 토큰: 올바른 토큰은 401 AUTH_REQUIRED (사용자 쿠키 없음), 잘못된 토큰이나 토큰 없음은 403 INTERNAL_FORBIDDEN.

## 5. Game, Frontend, ALB (STEP 11)

- Game Sync 20:31:08 (B). A의 eks-v2 digest, replicas 1, Recreate, worker 1.
  - Game→Web: 올바른 토큰 401, 잘못된 토큰 403. Game→AI: 올바른 토큰 422, 잘못된 토큰 403.
- Frontend Sync 20:37:53. 상준 지시로 **B가 `hyeji` 계정으로 실행** (`initiatedBy=hyeji`). A 본인 수행이 아님.
- ALB (IngressClass `foglio-alb`): active, internet-facing, HTTP 80, idle timeout 120. 대상 그룹 4개 모두 healthy.
- 보안 그룹: 80 포트만, A/B 합의 /32 두 개, `0.0.0.0/0` 없음.
- 경로 확인: 라우팅 정상. `/internal`, `/api/internal`, `/api/ai/internal`, `/metrics` 계열 모두 404. Origin 없는 POST는 `CSRF_REJECTED`. 허용 목록에 없는 출발지(NAT egress)는 시간 초과.
- HTTP ALB에서는 로그인이나 개인정보를 보내지 않았다. 기능 검증은 `kubectl port-forward`(localhost:3000)로만 했다.

## 6. 통합 기능 검증 (STEP 12)

경로: 내장 브라우저 → `127.0.0.1:3000` (kubectl port-forward) → Frontend Pod → Web/AI/Game Pod.

| # | 항목 | 결과 | 근거 |
|---|---|---|---|
| 1 | 회원가입 (이메일 OTP) | ✅ | otp/send 200 → otp/verify 200 → register 201. 실제 메일 수신 (Gmail 스팸함) |
| 2 | 로그인, 세션 유지 | ✅ | 21:11 login 200, `/api/me` 200. Web Pod 재시작 뒤에도 기존 세션 유효 |
| 3 | 초기 설정 | ✅ | 설정 전에는 홈 API 409. OTT 1개·장르 1개 선택 후 `onboarding_completed=true`, 홈 목록 200 |
| 4 | 검색, 상세 | ✅ | "인터스텔라" 4건, 상세 157336 (출연진·OTT 표시) |
| 5 | 티켓 저장 | ✅ | "봤어요" → 티켓 No.000001, 아카이브에 표시 |
| 6 | Kino AI (SSE) | ✅ (조치 후) | 21:01:31 `outcome=ok`, model_calls 6, tool_calls 5, cards 3, 10.63s |
| 7 | 퀴즈, 결과 | ✅ | sessions 201 → answers 200 ×5 → result 200 (2/5) |
| 8 | 로그아웃 | ✅ | logout 204 → `/api/me` 401. 세션 행에 `revoked_at` 기록 |
| 9 | Web Pod 재시작 후 데이터 유지 | ✅ | 아래 6.3 |

### 6.1 OTP 메일 미수신 원인 (해결)

- 처음 시도한 요청은 EKS가 아니라 로컬 docker compose `foglio-frontend-1`로 갔다.
  - compose는 `0.0.0.0:3000`과 `[::1]:3000`을 쓰고, port-forward는 `127.0.0.1:3000`만 쓴다. 로컬 compose는 `MAIL_PROVIDER`가 비어 있어 mock으로 처리됐다.
- 근거: EKS Web 로그에 해당 요청이 없었고, SES 발송 집계도 늘지 않았다.
- 조치: 상준 승인 후 `docker compose -p foglio stop` (볼륨 유지). 이후 요청은 EKS Web 로그에 `POST /api/auth/otp/send 200`으로 남았다.
- 임시 관리자 계정을 DB에 직접 만들자는 요청은 운영 인증 우회라서 하지 않았다.

### 6.2 Kino 실패 원인과 조치 (운영 DB 변경)

- 20:56:49와 20:58:30 두 번 `outcome=UPSTREAM_UNAVAILABLE lookup_failures=1`.
- 같은 시각 Web 로그: `POST /internal/movies/query 400`.
  - 새 DB에서 OTT 8개가 모두 `available_for_filter=0`이었다.
  - AI는 provider 필터 discover 요청을 보냈고, Web은 `INVALID_QUERY`("필터할 수 없는 OTT")로 거부했다.
- 원인: 검증된 OTT 매핑을 적용하는 `python -m app.services.providers sync`가 배포 절차(prestart: migration + seed)에 없다.
- 조치 21:00:42, Web Pod 안에서 실행:

```
kubectl -n foglio exec <web-pod> -- python -m app.services.providers sync
updated: apple_tv, disney_plus, netflix, prime_video, tving, watcha, wavve
```

- 결과: 7개가 `available_for_filter=1`, `coupang_play`는 설계대로 0. 이후 Kino 정상 (6항), 홈 OTT 필터에도 표시.
- 후속 (별도 이슈): sync를 prestart나 Job에 포함해 새 환경에서도 자동 적용되게 한다.

### 6.3 Web Pod 재시작 후 데이터 유지

```
21:05:19 BEFORE users 1, sessions 1, user_movie_records 1, user_genres 1, user_providers 1, filter OTT 7
kubectl -n foglio rollout restart deploy/foglio-web     # strategy Recreate, replicas 1
deployment "foglio-web" successfully rolled out          # 11.3s
21:05:43 AFTER  (new pod) 같은 값
PVC foglio-db Bound, 같은 PV 유지
```

- PVC와 PV는 삭제하지 않았다. 재시작 뒤 브라우저 세션 유지, 아카이브 티켓 유지.
- 퀴즈 결과는 계약(`docs/contracts/FGL-10-game.md`)상 Game 메모리에 30분만 보관된다. DB 저장 대상이 아니며, Game이 재시작되면 사라진다.

## 7. 모니터링과 비용 (STEP 13)

- Prometheus targets 9/9 up. Pod 재시작 0, NotReady 노드 0, unavailable deployment 0 (검증 전 기준).
- 노드 1대 (c5a.large, on-demand): CPU 7%, 메모리 68%. 요청량 1.12 vCPU / 2304Mi.
- Pod 메모리: web 93Mi, ai 53Mi, game 42Mi, frontend 47Mi.
- NodePool `foglio-workload` 사용량: cpu 2, 노드 1. 상한(cpu 4 / memory 16Gi)은 변경하지 않음.
- 예산: 월 30 USD 중 13.663 USD. ALB 1개, EBS 볼륨 1개.
- Grafana UI 조회 (B): 2026-12-12 14:21 KST(05:21:22Z), B가 Grafana 관리자 계정으로 직접 로그인해 `Foglio 필수 지표` 대시보드(데이터 소스 Prometheus, 네임스페이스 `foglio`, 최근 30분)를 조회했다. 접속은 `kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3002:80`.
  - 화면: 노드 CPU 7.43%, 노드 메모리 71.3%, Pod 메모리 web 185 MiB·frontend 84.4 MiB·ai 59.5 MiB·game 43.1 MiB, Pod 재시작 0, Deployment 4개 desired 1 / ready 1. "No data" 패널 0개.
  - 캡처: `docs/evidence/FGL-16-B/grafana-b-20261212.jpg`
  - A 계정 조회 증적은 A가 따로 남긴다.

![Grafana Foglio 필수 지표 (B 조회)](FGL-16-B/grafana-b-20261212.jpg)

## 8. 최종 상태 (21:12)

```
foglio-platform / monitoring / web / ai / game / frontend   Synced  Healthy  (main 89a3e44)
foglio-web / ai / game / frontend Pod                         Ready, restarts 0
node                                                          1대 Ready, c5a.large on-demand
```

- Web Deployment의 `restartedAt` annotation은 6.3의 재시작 때문이다. Application은 자동 Sync가 아니며(`syncPolicy`에 automated 없음) Synced로 표시된다.

## 9. 보고 항목

1. #48이 GitHub에 A 리뷰 기록 없이 병합됨.
2. Frontend Sync를 B가 `hyeji` 계정으로 수행함 (A 본인 아님).
3. `providers sync`가 배포 절차에 없음 → 새 DB에서 Kino 실패. 운영 DB에서 수동 실행함 (6.2).
4. SES 발신 주소가 Gmail이라 DKIM이 없어 메일이 스팸함으로 감. 실서비스 전에 도메인 identity 권장.
5. A 수신 주소는 SES Sandbox 미인증. 우회하거나 권한을 넓히지 않았다.
6. Frontend eks-v2: `/api/me/notifications` 404 (rewrite 허용 목록이 #42 이전일 가능성), `/signup` 404 (실제 경로는 `/register`). A 영역.
7. v2 이미지의 수정 가능한 HIGH 9건 (glibc, openssl, zstd OS 패키지). 다음 이미지 갱신 때 `python:3.12-slim` digest를 올려 해소 예정.
8. 로컬 compose는 중지 상태 (`docker compose -p foglio start`로 복구).

## 10. 하지 않은 것

- 승인 없는 Terraform Apply·Destroy, IAM 권한 확대, NodePool 상한 변경, ECR 이미지 삭제, PVC·PV 삭제, 데이터 손실 시험, 인증 우회 계정 생성, Secure 쿠키 비활성화, 정적 AWS 키 주입.
- 장애 대응·롤백 훈련, GitOps v2→v3 전환 (다음 단계).
