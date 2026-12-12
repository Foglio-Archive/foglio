# FGL-16-B Web/AI GitOps 업데이트 및 롤백 실습 증적

- 작성: B(상준), 2026-12-12 KST
- 대상: namespace `foglio`, EKS `foglio-eks`(Auto Mode), Argo CD Application `foglio-web`과 `foglio-ai`
- 변경 경로: GitHub PR → `main` 병합 → Argo CD 수동 Sync. `kubectl set image`는 쓰지 않았다.

## 1. 실습 목적

ECR에 이미 있는 이미지 digest로 Web과 AI를 v2 → v3로 바꾸고 다시 v2로 되돌려, GitOps 방식으로 업데이트와 복구가 되는지 확인한다. 새 기능을 개발하는 작업이 아니다. v3는 실습용 이미지라서 최신 애플리케이션 버전이 아니다(#62 OTT 자동 동기화를 포함하지 않는다).

## 2. 일정과 소요 시간

| 단계 | 시각 (KST) |
|---|---|
| STEP 1 사전 점검 시작 | 17:20경 |
| v2 기준 지표 | 17:28:27 |
| Kino v2 기준 | 17:39:12 |
| Web v3 Sync → Pod Ready | 17:45:14 → 17:45:37 |
| AI v3 Sync → Pod Ready | 17:58:55 → 17:59:14 |
| Web v2 Sync → Pod Ready | 18:12:53 → 18:13:08 |
| AI v2 Sync → Pod Ready | 18:13:16 → 18:13:26 |
| 최종 지표, Grafana 캡처 | 18:16:27, 18:17 |

전체 약 1시간이 걸렸다. PR 리뷰와 병합을 기다린 시간이 대부분이다.

## 3. 최초 인프라 상태 (STEP 1, 17:20~17:39)

| 항목 | 상태 |
|---|---|
| GitHub `main` | `63da9e3` (#62 병합) |
| Argo `foglio-web`, `foglio-ai` | Synced / Healthy, rev `63da9e3`, `targetRevision: main`, 자동 Sync 없음 |
| 열린 PR | A의 #55(Frontend 장애 실습), #56(Game 장애 실습). 이번 실습과 겹치지 않게 진행했다 |
| Deployment | web, ai, game, frontend 모두 1/1 |
| Pod | `foglio-web-dbd976d4c-9kdh9`, `foglio-ai-d96f66575-chmvl` Running, 재시작 0 |
| PVC | `foglio-db` Bound (10Gi, `foglio-gp3`, `pvc-28497c00…`) |
| 최근 이벤트 | ALB TargetGroupBinding·Ingress reconcile 정상 외에는 없음 |
| Health | Web·AI `/api/health/live`, `/api/health/ready` 200 |
| Kino | `outcome=ok`, model_calls 6, tool_calls 5, 카드 3장, 10.27초 (Bedrock `nova-2-lite`) |

사전 분석:

- v2(`e9d6c7b`)는 v3(`eb06fc0`)의 조상 커밋이다. Web에서 바뀐 것은 `app/services/internal.py`와 테스트뿐이고, Alembic 마이그레이션 차이가 없다. 그래서 v3로 올렸다가 v2로 내려도 DB 스키마 문제가 없다고 판단했다.
- AI v3에는 #43의 OpenAI 지원이 들어 있다. 하지만 `AI_PROVIDER`가 없으면 기본값이 `bedrock`이므로, 새 환경변수나 Secret 없이 기존 설정으로 동작한다고 판단했다.

## 4. 사용한 이미지 digest

ECR 저장소 `foglio-web`과 `foglio-ai`는 둘 다 `IMMUTABLE`이다. 아래 digest 4개가 모두 ECR에 있는 것을 `aws ecr describe-images`로 확인했다.

| 서비스 | 버전 | ECR 태그 | 소스 | digest | push 시각 |
|---|---|---|---|---|---|
| Web | v2 | eks-v2 | `e9d6c7b` | `sha256:055f53d3eb097f3a713b1c41871842807d8633fe894815f5adb316cca32002cb` | 12-11 14:59:53 |
| Web | v3 | eks-v3 | `eb06fc0` | `sha256:0579249386fb35209ad0ba617f784c84c352cb5de85ca728e87cdafa6dd707ea` | 12-11 14:59:58 |
| AI | v2 | eks-v2 | `e9d6c7b` | `sha256:f3356d7a7c790572bcc6f2eb1d8f55dc36cf1a380bc43f2251183e55ca248121` | 12-11 15:00:11 |
| AI | v3 | eks-v3 | `eb06fc0` | `sha256:9aff2c7834dae35e600c7b89de0509f80ec2335fc9a224f486f68d643b04abd3` | 12-11 15:00:19 |

## 5. GitHub PR

| PR | 브랜치 | 변경 | 병합 (KST) | 병합 커밋 |
|---|---|---|---|---|
| [#63](https://github.com/Foglio-Archive/foglio/pull/63) | `infra/fgl16-b-web-v3` | Web digest v2 → v3 (1줄) | 17:41:13 | `3300f66` |
| [#65](https://github.com/Foglio-Archive/foglio/pull/65) | `infra/fgl16-b-ai-v3` | AI digest v2 → v3 (1줄) | 17:54:54 | `f6a5d16` |
| [#66](https://github.com/Foglio-Archive/foglio/pull/66) | `infra/fgl16-b-rollback-v2` | Web, AI digest v3 → v2 (2줄) | 18:08:14 | `6d6ce79` |

- 각 PR은 만들기 전에 `kubectl kustomize`로 렌더링을 확인하고, `kubectl diff -k`로 클러스터와 비교했다. 차이는 Deployment image뿐이었다(Argo tracking 주석 제외).
- 실습 시트는 롤백 PR을 서비스별로 나누게 되어 있지만, 사용자 지시에 따라 Web과 AI 롤백을 #66 하나로 묶었다.
- #66 병합 뒤 `git diff 63da9e3 -- deploy/k8s/base/web deploy/k8s/base/ai`가 비어 있다. 매니페스트가 실습 전과 같다.
- 세 PR 모두 리뷰어로 A를 지정했다. 병합은 사용자(B)가 했고, GitHub에는 리뷰 승인 기록이 남지 않았다.

## 6. Argo CD 수동 Sync

Argo CD UI(`https://localhost:8080`, port-forward)는 자체 서명 인증서라 작업용 브라우저에서 열리지 않았고, `argocd` CLI도 설치되어 있지 않았다. 그래서 Argo CD CLI가 하는 것과 같은 방식으로 Application에 sync operation을 기록해 수동 Sync했다. 각 Sync는 사용자 승인 뒤에 했다.

```bash
kubectl -n argocd annotate application <app> argocd.argoproj.io/refresh=normal --overwrite   # 새 커밋 반영 확인
kubectl -n argocd patch application <app> --type merge \
  -p '{"operation":{"initiatedBy":{"username":"sangjun-b"},"sync":{"revision":"<병합 커밋>"}}}'
kubectl -n foglio rollout status deployment/<app>
```

| 단계 | App | 병합 직후 | Sync 결과 | operation (UTC) |
|---|---|---|---|---|
| Web v3 | foglio-web | OutOfSync / Healthy | Synced / Healthy / Succeeded, rev `3300f66` | 08:45:17 → 08:45:18 |
| AI v3 | foglio-ai | OutOfSync / Healthy | Synced / Healthy / Succeeded, rev `f6a5d16` | 08:59:00 → 08:59:03 |
| Web v2 | foglio-web | OutOfSync / Healthy | Synced / Healthy / Succeeded, rev `6d6ce79` | 09:12:56 → 09:12:57 |
| AI v2 | foglio-ai | OutOfSync / Healthy | Synced / Healthy / Succeeded, rev `6d6ce79` | 09:13:19 → 09:13:20 |

배포 소요 시간은 Sync 요청부터 새 Pod가 Ready가 될 때까지로 쟀다.

| 단계 | 소요 | 방식 |
|---|---|---|
| Web v3 | 23초 | Recreate. 기존 Pod 종료 뒤 새 Pod가 뜨므로 이 사이 Web이 중단된다 |
| AI v3 | 약 19초 (ReplicaSet 생성 17:59:03, Pod Ready 17:59:14) | RollingUpdate, 중단 없음 |
| Web v2 | 15초 | Recreate |
| AI v2 | 10초 | RollingUpdate |

롤백 때는 두 서비스 모두 새 ReplicaSet을 만들지 않고, 실습 전 ReplicaSet(`foglio-web-dbd976d4c`, `foglio-ai-d96f66575`)을 다시 1로 늘렸다. Pod 템플릿이 실습 전과 완전히 같다는 뜻이다.

## 7. 실제 Pod imageID

`kubectl -n foglio get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.containerStatuses[*]}{.imageID}{"\n"}{end}{end}'`

| 시점 | Web Pod / imageID | AI Pod / imageID |
|---|---|---|
| v2 기준 | `foglio-web-dbd976d4c-9kdh9` / `…@sha256:055f53d3…` | `foglio-ai-d96f66575-chmvl` / `…@sha256:f3356d7a…` |
| Web v3 | `foglio-web-6c95d9765b-kjs2f` / `…@sha256:05792493…` ✅ | 변경 없음 |
| AI v3 | 변경 없음 | `foglio-ai-6fd7b4dcfb-bvwbh` / `…@sha256:9aff2c78…` ✅ |
| v2 복구 | `foglio-web-dbd976d4c-2nmlj` / `…@sha256:055f53d3…` ✅ | `foglio-ai-d96f66575-kxs84` / `…@sha256:f3356d7a…` ✅ |

전체 digest는 4장 표와 같다. 모든 단계에서 재시작 수는 0이었다.

## 8. 기능 테스트

경로: 내장 브라우저 → `http://localhost:3000`(Frontend port-forward) → Frontend Pod → Web/AI Pod. Health 확인은 Web(`localhost:18000`)과 AI(`localhost:18001`) Service로 port-forward해서 했다. Kino는 Bedrock 비용 때문에 단계마다 1회만 호출했다(실패 재시도 1회 별도).

| 항목 | v2 기준 | Web v3 | AI v3 | v2 복구 |
|---|---|---|---|---|
| Web live / ready | 200 / 200 | 200 / 200 | 200 / 200 | 200 / 200 |
| AI live / ready | 200 / 200 | 200 / 200 | 200 / 200 | 200 / 200 |
| Web 기동 로그 | — | alembic 정상, `catalog seed ok: genres=19 providers=8`, ERROR 없음 | — | 같음 |
| 로그인 세션 | 로그인 | 유지(재로그인 없음) | 유지 | 유지 |
| 기존 데이터 (아카이브) | 1장 | 1장(인터스텔라) | — | 1장(인터스텔라) |
| 검색 "듄" | — | 8편 | — | 8편 |
| Kino | `ok`, 카드 3, 10.27초 | `ok`, 카드 3, 11.00초 (재시도 뒤) | `ok`, 카드 3, 4.99초 | `ok`, 카드 3, 4.47초 |
| Kino 로그 형식 | `prompt=kino-v1` | `prompt=kino-v1` (AI v2) | `model=bedrock:…`, `prompt=kino-v2` | `prompt=kino-v1` |
| Web `/internal` (Kino 중) | — | auth/validate, report/context, movies/query ×8 모두 200 | — | 같음(movies/query ×4) |
| 오류 로그 (직전 5분) | — | — | AI 0건 | Web 0건, AI 0건 |

- Kino 로그 형식이 바뀐 것으로 AI v3 코드가 실제로 실행됐다는 것과, 롤백 뒤 v2 코드로 돌아왔다는 것을 함께 확인했다.
- AI v3 Bedrock Pod Identity: ServiceAccount `foglio-ai`에 association(`a-ldy2q0pqyju76xcir`)이 연결되어 있다. Pod에 `eks-pod-identity-token` 볼륨과 `AWS_CONTAINER_CREDENTIALS_FULL_URI`, `AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE`이 주입됐다. 실제 Bedrock 호출(model_calls 3)도 성공했다.
- PVC `foglio-db`는 모든 단계에서 Bound였고 같은 볼륨(`pvc-28497c00…`)이었다. PVC, SQLite 파일, 사용자 정보는 지우거나 고치지 않았다.

## 9. Grafana·Prometheus 비교

수치는 Prometheus(`kube-prometheus-stack-prometheus`, port-forward 19090)에서 직접 조회했다. Grafana `Foglio 필수 지표` 대시보드와 같은 지표다.

| 항목 | v2 기준 (17:28) | Web v3 (17:48) | AI v3 (18:01) | v2 복구 (18:16) |
|---|---|---|---|---|
| Web Pod Ready/Desired | 1/1 | 1/1 | 1/1 | 1/1 |
| AI Pod Ready/Desired | 1/1 | 1/1 | 1/1 | 1/1 |
| Pod Restart (foglio 전체) | 0 | 0 | 0 | 0 |
| Node CPU (5분 평균) | 7.6% | 9.0% | 10.1% | 10.4% |
| Node Memory | 70.5% | 65.3% | 69.0% | 67.4% |
| Web Pod Memory (working set) | 185.3 MiB | 105.6 MiB | 124.8 MiB | 89.2 MiB |
| AI Pod Memory (working set) | 59.8 MiB | 60.5 MiB | 77.9 MiB | 65.2 MiB |
| 배포 소요 | — | 23초 | 약 19초 | Web 15초 / AI 10초 |
| Argo CD | Synced / Healthy | Synced / Healthy | Synced / Healthy | 6개 App 모두 Synced / Healthy |

해석:

- Web 메모리는 단계마다 새 Pod가 뜨면서 내려갔다(캐시가 아직 쌓이지 않음). 버전 차이로 보지 않는다.
- AI v3는 v2보다 약 18 MiB 컸다. v3에 OpenAI 관련 패키지 6개가 추가된 것(`FGL-12-B.md` 5장)과 맞지만, 원인을 따로 분석하지는 않았다.
- Node 지표는 모든 단계에서 기준(CPU 80%) 아래였다.

캡처 (Grafana `Foglio 필수 지표`, namespace `foglio`, KST):

| 파일 | 시점 | 범위 |
|---|---|---|
| ![Web v3](FGL-16-B/gitops-01-web-v3-1749.jpg) `FGL-16-B/gitops-01-web-v3-1749.jpg` | Web v3 Sync 뒤 17:49 | 최근 30분 |
| ![AI v3](FGL-16-B/gitops-02-ai-v3-1801.jpg) `FGL-16-B/gitops-02-ai-v3-1801.jpg` | AI v3 Sync 뒤 18:01 | 최근 30분 |
| ![v2 복구](FGL-16-B/gitops-03-v2-restored-1h-1817.jpg) `FGL-16-B/gitops-03-v2-restored-1h-1817.jpg` | v2 복구 뒤 18:17 | 최근 1시간(실습 전체) |

캡처에서 Pod CPU가 튄 지점(17:45, 17:59, 18:13)과 Pod Memory 선이 새 Pod로 바뀌는 지점이 각 Sync 시각과 맞는다.

## 10. 오류와 조치

1. **Web v3 직후 Kino 1회 실패** (17:47:06)
   - 증상: 화면에 "답변을 생성하지 못했어". AI 로그는 `bedrock error code=ConnectionClosedError`, `outcome=AI_UNAVAILABLE`, model_calls 0, 0.02초.
   - 원인: AI → Bedrock 연결 문제다. 이 시점에 AI Pod는 바뀌지 않았고, Web 호출(auth/validate, report/context)은 200이었다. 직전 Bedrock 호출(17:39:12) 뒤 약 8분 동안 쉬던 HTTPS 연결이 NAT Gateway idle timeout(350초)에 끊긴 상태에서 재사용된 것으로 본다.
   - 조치: 1분 뒤 다시 시도하니 `outcome=ok`였다. 실습 중 코드는 바꾸지 않았다.
   - 후속 검토: AI Bedrock 클라이언트의 재시도나 keepalive 설정을 따로 검토한다.
2. **AI v3 첫 `rollout status`가 실제보다 일찍 완료됨**
   - Sync 요청 직후 Deployment가 아직 갱신되지 않은 상태라 기존 ReplicaSet 기준으로 "successfully rolled out"이 나왔다(8초).
   - ReplicaSet 생성 시각과 Pod Ready 시각으로 다시 쟀다(약 19초). 롤백 Sync부터는 Deployment image가 바뀐 것을 확인한 뒤 `rollout status`를 실행했다.
3. **Pod가 바뀔 때 port-forward가 끊김**: Service port-forward도 특정 Pod에 붙기 때문에 예상된 동작이다. 매번 다시 연결해 확인했다.
4. **로그인 403**: 처음에 `127.0.0.1:3000`으로 접속해 `PUBLIC_BASE_URL`(`http://localhost:3000`)과 Origin이 달라 CSRF 검사에서 403이 났다. `localhost:3000`으로 다시 접속해 해결했다. 설정은 바꾸지 않았다.

## 11. 최종 운영 상태 (18:16)

- GitHub `main`: `6d6ce79`. Web과 AI 매니페스트가 실습 전(`63da9e3`)과 같다.
- Argo CD: `foglio-web`, `foglio-ai`, `foglio-frontend`, `foglio-game`, `foglio-monitoring`, `foglio-platform` 모두 Synced / Healthy.
- 실행 이미지: Web v2 `055f53d3…`, AI v2 `f3356d7a…`. Frontend와 Game은 실습 내내 바뀌지 않았다.
- Pod 4개 Running, 재시작 0. PVC `foglio-db` Bound(같은 볼륨).
- 사용자 세션과 데이터 유지, 검색과 Kino 정상.

## 12. 변경하지 않은 것

Terraform, IAM, Pod Identity, Kubernetes Secret과 ConfigMap, StorageClass·PVC·PV, NodePool, Frontend·Game, ALB·Ingress, Argo CD RBAC는 바꾸지 않았다. ECR 이미지 삭제나 push, 운영 DB 수정, 운영 Pod 안에서의 명령 실행(`kubectl exec`)도 하지 않았다. `kubectl`로 한 쓰기 작업은 Argo CD Application의 refresh 주석과 sync operation뿐이다.
