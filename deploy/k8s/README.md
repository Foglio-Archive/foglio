# Kubernetes 배포 전 조건 (B 담당)

이 문서는 실행 기록이 아니라 조건과 절차다. Secret 키와 생성 방법은 [SECRETS.md](SECRETS.md)를 본다.

## 1. SES: Web Sync 차단 조건

`foglio-config`의 `APP_ENV=production`과 `foglio-web-config`의 `MAIL_PROVIDER=ses`는 그대로 유지한다. 개발용 mock 메일로 바꾸지 않는다.

Web `Settings`(`services/web/app/core/config.py` `_guard_non_local`)는 production에서 아래 셋 중 하나라도 어기면 `ValueError`로 시작하지 않는다.

| 조건 | 위치 |
|---|---|
| `MAIL_PROVIDER == "ses"` | ConfigMap `foglio-web-config` |
| `SES_FROM_EMAIL` 비어 있지 않음 | Secret `foglio-web-secrets` |
| `OTP_HMAC_SECRET` 32자 이상 | Secret `foglio-web-secrets` |

증상은 `prestart`가 설정을 읽는 순간 Pod가 `CrashLoopBackOff`에 빠지는 것이다. Probe 문제처럼 보이지만 원인은 설정이다.

**아래 4가지를 모두 마치기 전에는 `foglio-web` Application을 Sync하지 않는다.**

1. SES 발신 identity(주소 또는 도메인)를 정하고 SES에서 인증한다.
   - 계정이 SES sandbox이면 수신 주소도 인증해야 한다.
2. Terraform `ses_from_address`, `ses_identity_arns`를 로컬 tfvars에 넣는다.
   - Plan, A 검토, 승인을 거친 뒤 Apply한다.
   - 이렇게 해야 `foglio-web-pod-role`에 SendEmail 권한이 생긴다. 지금 Plan(`tfplan-693170d`)에는 이 권한이 없다.
3. `foglio-web-secrets`에 `SES_FROM_EMAIL`과 32자 이상 `OTP_HMAC_SECRET`을 넣는다(SECRETS.md 2장).
4. Web 이미지 digest를 `deploy/k8s/base/web/deployment.yaml`에 반영한다.

## 2. PUBLIC_BASE_URL: localhost 시연과 ALB 배포

### 2.1 코드 사용처 (origin/main `833d53d`)

| 서비스 | 사용 |
|---|---|
| Web `core/csrf.py` | 쿠키 인증 POST의 `Origin`이 이 값의 origin과 정확히 같아야 한다. Host와 Forwarded 헤더는 무시한다 |
| Web `core/config.py` `cookie_secure` | production에서는 항상 `Secure` 쿠키다. 이 값이 http여도 마찬가지다 |
| AI `api/chat.py` | Kino POST의 `Origin` 검사(Web과 같은 규칙) |
| Game `core/origin.py` | `Origin` 검사 |
| Frontend | 코드에서 읽지 않는다. A 매니페스트가 env로 넘기기만 한다 |

허용 출처는 하나뿐이다. **localhost 시연과 ALB 접속은 동시에 쓸 수 없다.** 시연은 `localhost:3000`으로 확정했다(UPD-022 9장). Frontend 터널(port-forward)은 B가 담당한다.

### 2.2 모드별 값

| 모드 | `PUBLIC_BASE_URL` | 접속 | 조건 |
|---|---|---|---|
| **localhost(확정, UPD-022 9장)** | `http://localhost:3000` | `kubectl -n foglio port-forward svc/foglio-frontend 3000:3000` | 로컬 포트가 반드시 3000이어야 한다. 브라우저는 localhost를 보안 컨텍스트로 보므로 `Secure` 쿠키가 저장된다 |
| ALB(현재 미사용) | ALB 주소의 origin(예: `http://<ALB DNS>`) | ALB 80 포트(허용 CIDR만) | 주소는 ALB가 생긴 뒤에야 알 수 있다 |

- localhost 모드에서는 브라우저의 `/api` 요청이 Frontend의 Next.js rewrite로 백엔드에 간다.
  - rewrite 목적지는 빌드 시점에 고정된다. 그래서 Frontend 이미지는 `WEB/AI/GAME_INTERNAL_URL`을 `http://foglio-*.foglio.svc.cluster.local:8000`으로 빌드해야 한다(A 확인 필요).
- **ALB 모드 차단 사항:** 도메인과 ACM을 만들지 않으므로 ALB는 HTTP다.
  - production Web은 `Secure` 쿠키만 쓰는데, 브라우저는 HTTP인 비-localhost 출처에서 `Secure` 쿠키를 저장하지 않는다.
  - 그래서 로그인이 유지되지 않을 것으로 본다. 이 판단은 브라우저 표준 동작에 근거한 추정이고 실측하지 않았다.
  - ALB로 시연하려면 HTTPS 도입이나 코드 변경이 필요하다. 팀 결정 사항이다.

### 2.3 ALB 주소가 정해진 뒤 바꾸는 절차

미확정 주소는 Git에 넣지 않는다. 지금은 localhost 값만 둔다.

1. ALB 생성 뒤 주소를 확인한다: `kubectl -n foglio get ingress foglio -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'`
2. 2.2의 Secure 쿠키 문제에 대한 팀 결정이 있어야 한다. 결정이 없으면 바꾸지 않는다.
3. `deploy/k8s/base/common/configmap.yaml`의 `PUBLIC_BASE_URL`만 `http://<hostname>`으로 바꾸는 PR을 올린다.
   - 경로와 끝 `/`는 넣지 않는다.
   - A 리뷰를 받아 main에 병합한다.
4. B가 `foglio-platform` Application(FGL-15)을 수동 Sync한다.
5. ConfigMap을 `envFrom`으로 읽으므로 Pod를 다시 띄워야 반영된다.

   ```powershell
   kubectl -n foglio rollout restart deploy/foglio-web deploy/foglio-ai deploy/foglio-game deploy/foglio-frontend
   ```

   - Web은 Recreate라 잠시 중단된다.
6. 확인: ALB 주소에서 로그인 POST가 200인지, localhost Origin 요청이 403 CSRF인지 본다.
7. ALB를 지우거나 다시 만들면 주소가 바뀌므로 이 절차를 반복한다.
