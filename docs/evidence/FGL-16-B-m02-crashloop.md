# FGL-16 B 장애 실습 M02: Pod 반복 재시작 (CrashLoopBackOff)

- 재현 PR: #75 (`drill/FGL-16-M02-crashloop`, 병합 `ef5d4fa`)
- 복구 PR: `revert/FGL-16-M02-crashloop`
- 시각은 모두 KST(2026-12-13)다.

## 시나리오

컨테이너가 필수 설정을 받지 못해 시작 직후 종료되고, Kubernetes가 재시작을 반복하는 현상을 관찰·조사·복구한다. 운영 Deployment는 건드리지 않고 격리된 테스트 Deployment `foglio/foglio-drill-m02`로 재현한다.

- 이미지: 운영 AI와 같은 `foglio-ai` eks-v4 digest (새 이미지 push 없음)
- 장애 주입: `APP_ENV=production`, `AI_PROVIDER=openai`, `OPENAI_API_KEY` 없음 → AI가 모듈 로드 때 설정 검사(`app/core/config.py`)에서 종료
- 격리: Service·PVC·Secret·운영 ConfigMap 없음, 운영 ServiceAccount 대신 기본 SA, `automountServiceAccountToken: false`, 이름·label이 운영과 겹치지 않음
- `deploy/drills/`는 Argo CD Application 경로 밖이라 병합해도 배포되지 않고, 승인 후 `kubectl apply -k`로 적용한다.

## 1. 실습 전 (18:55:32)

| 항목 | 결과 |
|---|---|
| main | `ef5d4fa` (#75 병합) |
| 운영 Deployment | ai·frontend·game·web 모두 1/1, Pod 재시작 0 |
| Argo CD | 앱 6개 Synced / Healthy |
| 노드 | 1개 (allocatable CPU 1780m, 메모리 약 3.0Gi) |
| `foglio-drill-m02` | 없음(NotFound) |
| 비정상 이벤트 | M08 복구 때 종료된 `foglio-ai-7fdc78c8c4-kw9x7`의 probe 실패 2건뿐(M02와 무관) |

`kubectl top`은 Metrics API가 없어 쓸 수 없다. 자원 지표는 Grafana(Prometheus)로 본다.

## 2. 장애 주입 (사용자 승인, 18:55:53)

```bash
kubectl apply -k deploy/drills/m02-crashloop
# deployment.apps/foglio-drill-m02 created
```

## 3. 관찰 (18:56~19:20)

`kubectl -n foglio get pods -l app.kubernetes.io/name=foglio-drill-m02` 반복 조회(Pod `foglio-drill-m02-5495f65f95-4dqnc`):

| 시각 | 대기 사유 | 직전 종료 | Exit Code | 재시작 |
|---|---|---|---|---|
| 18:56:02 | - | - | - | 0 |
| 18:56:10 | CrashLoopBackOff | Error | 1 | 1 |
| 18:56:18 | - | Error | 1 | 2 |
| 18:56:52 | - | Error | 1 | 3 |
| 18:57:50 | - | Error | 1 | 4 |
| 18:59:30 | - | Error | 1 | 5 |
| 19:20:32 | CrashLoopBackOff | Error | 1 | 10 |

- 재시작 간격이 약 10초 → 20초 → 40초 → 80초로 두 배씩 늘었다(kubelet back-off, 최대 5분).
- `kubectl -n foglio logs <pod> --previous`:
  ```text
  pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
  ai_provider
    Value error, AI_PROVIDER=openai needs OPENAI_API_KEY [type=value_error, input_value='openai', input_type=str]
  ```
- `kubectl -n foglio describe pod <pod>`: State `Waiting`(CrashLoopBackOff), Last State `Terminated` Reason `Error` Exit Code `1`(18:59:26 시작 → 18:59:31 종료, 약 5초), Ready `False`, Restart Count 5(19:00 기준)
- 이벤트(19:00 기준): Pulled·Created·Started 각 6회, `Unhealthy`(Startup probe connection refused, 컨테이너가 떠 있지 않음) 7회, `BackOff` 14회
- 운영 영향: 운영 Deployment 4개 1/1, 운영 Pod 재시작 0, `foglio-ai` Endpoints는 운영 Pod `foglio-ai-569d5bb587-xckqg`만(테스트 Pod 미포함), 노드 1개 그대로
- 19:00 이후 A가 같은 명령과 Grafana로 독립 조사했다.

판단: 애플리케이션 설정 오류로 프로세스가 기동 직후 exit 1 → kubelet이 재시작을 반복하는 CrashLoopBackOff. Probe 실패는 원인이 아니라 결과다(포트를 열기 전에 종료). 원인은 `--previous` 로그의 설정 검사 오류에서 바로 확인된다.

## 4. 복구 (이 PR)

- `deploy/drills/m02-crashloop/deployment.yaml`: `AI_PROVIDER`를 `openai` → `bedrock`. bedrock은 키가 필요 없어 설정 검사를 통과한다. 이 Pod는 Service에 연결되지 않아 모델을 실제로 부르지 않으므로 Bedrock 권한(Pod Identity)도 필요 없다. AI의 `/api/health/live`·`/ready`는 외부 연결 없이 200을 돌려준다.
- `kubectl apply --dry-run=server -k deploy/drills/m02-crashloop` → `configured (server dry run)`
- 병합 뒤 승인을 받아 `kubectl apply -k`로 적용하고, Pod Ready·재시작 증가 멈춤을 확인한 다음 `kubectl delete -k`로 테스트 리소스를 지운다. 매니페스트는 정리 PR에서 지운다.

복구·정리 결과는 적용 뒤 이 문서에 이어서 적는다.

## 정리

- CrashLoopBackOff는 "컨테이너가 계속 죽는다"는 결과다. 원인은 `kubectl logs --previous`(직전 컨테이너 로그)와 `describe`의 Last State·Exit Code로 찾는다.
- 재시작 간격이 지수적으로 늘어나므로 고친 뒤 바로 다시 뜨지 않을 수 있다. 설정을 고치면 Deployment 템플릿이 바뀌어 새 Pod가 만들어지므로 기다릴 필요가 없다.
- 시작 시점에 설정을 검사하고 바로 종료하는 설계 덕분에, 잘못된 설정이 요청 처리 중 오류가 아니라 배포 단계에서 드러났다.
