# FGL-16 B 장애 실습 M08: Git 변경이 배포에 반영되지 않음 (GitOps 상태 불일치)

- 재현 PR: #74 (`drill/FGL-16-M08-gitops`, 커밋 `66f4437`, 병합 `194c91b`)
- 복구 PR: `revert/FGL-16-M08-gitops` (`git revert 66f4437`)
- 시각은 모두 KST다.

## 시나리오

main에 병합된 매니페스트 변경은 Argo CD가 수동 Sync 정책(`syncPolicy.automated` 없음)이라 Sync 전까지 클러스터에 반영되지 않는다. 이 상태(OutOfSync)를 관찰하고, 수동 Sync로 반영한 뒤 복구 PR로 되돌린다.

- 대상: Argo CD Application `foglio-ai`, Deployment `foglio/foglio-ai`의 Pod 템플릿 annotation
- 변경: Pod 템플릿에 `foglio.dev/drill-id: "m08-manual-sync"` 추가. 이미지·설정·replicas는 같다.

## 1. 병합 직후, Sync 전 (2026-12-13 18:27~18:28)

| 항목 | 명령 | 결과 |
|---|---|---|
| main | `git log --oneline -1 origin/main` | `194c91b` (#74 병합) |
| Argo 앱 상태 | `kubectl -n argocd get applications` | `foglio-ai`만 **OutOfSync** / Healthy, 나머지 5개 Synced / Healthy. 6개 모두 자동 Sync 없음 |
| 새로고침 | `kubectl -n argocd annotate application foglio-ai argocd.argoproj.io/refresh=normal --overwrite` | 18:27:47 OutOfSync, revision `194c91b`, 마지막 Sync revision은 `fdfd353`(#73) 그대로 |
| 어긋난 리소스 | `...status.resources[?(@.status=="OutOfSync")]` | `Deployment/foglio-ai` 하나 |
| Git 원하는 상태 | `kubectl kustomize deploy/k8s/base/ai \| grep -n "drill-id\|config-rev"` | `foglio.dev/drill-id: m08-manual-sync`, `foglio/config-rev: 2026-12-13-openai` |
| 실제 Deployment | `kubectl -n foglio get deploy foglio-ai -o jsonpath='{.spec.template.metadata.annotations}'` | `{"foglio/config-rev":"2026-12-13-openai"}` (drill-id 없음) |
| 차이 | `kubectl diff -f <kustomize 결과>` (변경 없는 비교) | 실제 차이는 `+ foglio.dev/drill-id: m08-manual-sync` 한 줄. 나머지는 Argo tracking-id 표시 차이 |
| Pod | `kubectl -n foglio get pods,rs -l app.kubernetes.io/name=foglio-ai` | `foglio-ai-569d5bb587-t5n4h` Running, 재시작 0, 생성 2026-12-12T16:38:15Z 그대로. 새 ReplicaSet·Pod 없음 |
| 이미지 | Deployment image | eks-v4 digest 그대로 |
| 이벤트 | `kubectl -n foglio get events --field-selector type!=Normal` | 없음. Deployment 4개 모두 1/1 |
| AI health | `kubectl -n foglio port-forward svc/foglio-ai 18001:8000` 뒤 `curl /api/health/{live,ready}` | 200 / 200 (18:28:36) |

판단: 기능 장애는 없다. Git과 클러스터 상태가 다른 GitOps 불일치만 있고, 예상한 증상(OutOfSync, Healthy 유지, 새 Pod 없음)과 같다.

## 2. 실습 중 접속 문제 (실습 대상 아님)

- 18:40 `kubectl`이 EKS API에 연결하지 못했다(`i/o timeout`). 작업 PC가 핫스팟으로 바뀌어 공인 IP가 EKS `publicAccessCidrs`(2개)에 없었다.
- 사용자 승인 후 `aws eks update-cluster-config --resources-vpc-config publicAccessCidrs=<기존 2개>,<현재 IP>/32`로 임시 추가했다. 18:44:52 시작 → 18:45:20 `Successful`.
- IP 값은 기록하지 않는다. 실습이 끝나면 원래 2개로 되돌린다(아래 4절).

## 3. 수동 Sync (사용자 승인, 2026-12-13 18:45)

argocd CLI가 없어 Application에 sync operation을 넣었다.

```bash
kubectl -n argocd patch application foglio-ai --type merge \
  -p '{"operation":{"initiatedBy":{"username":"junk1901-cli"},"sync":{"revision":"194c91b4caac98cd1ec6bd11ac83e5c55dc67e53"}}}'
```

| 시각 | operation / sync / health |
|---|---|
| 18:45:25 | (Sync 전) OutOfSync / Healthy |
| 18:45:38 | Running / OutOfSync / Healthy |
| 18:45:46 | Succeeded / Synced / Progressing |
| 18:45:55 | Succeeded / Synced / Healthy |

| 확인 | 결과 |
|---|---|
| `kubectl -n foglio rollout status deploy/foglio-ai` | successfully rolled out. generation 5 → 6, ready 1/1 |
| 새 Pod | `foglio-ai-7fdc78c8c4-kw9x7` (2026-12-13T09:45:39Z = 18:45:39) Running / Ready, 재시작 0 |
| 새 Pod annotation | `foglio.dev/drill-id: m08-manual-sync`, `foglio/config-rev: 2026-12-13-openai` |
| 이전 Pod | `foglio-ai-569d5bb587-t5n4h` NotFound(정리됨), 이전 ReplicaSet 0 |
| 새 Pod 이벤트 | Scheduled → Pulled → Created → Started, `Unhealthy`(Startup probe connection refused) 1회 뒤 정상. 앱이 포트를 열기 직전 3초이며 반복 없음 |
| Argo 앱 6개 | 모두 Synced / Healthy. `foglio-ai` lastSyncRev `194c91b`, initiatedBy `junk1901-cli` |
| AI health | live 200, ready 200 |

## 4. 복구 (이 PR)

- `git revert 66f4437`: Pod 템플릿의 drill-id annotation과 설명 주석 2줄을 지운다.
- 병합 뒤 `foglio-ai`가 다시 OutOfSync가 되고, 수동 Sync하면 AI Pod 1개가 한 번 더 교체된다(진행 중인 Kino SSE가 끊길 수 있음).
- 복구 뒤 확인할 것: `foglio-ai` Synced / Healthy, Pod 템플릿 annotation이 `foglio/config-rev`만, Pod Ready·재시작 0, AI health 200, Argo 앱 6개 Synced / Healthy.
- EKS `publicAccessCidrs`를 원래 2개로 되돌리고, `terraform plan`에 차이가 없는지 확인한다.

### 복구 결과 (#78 병합 `4b07551`, 사용자 승인 후 수동 Sync)

| 시각 | 상태 |
|---|---|
| 18:51:25 | 새로고침 후 OutOfSync / Healthy, revision `4b07551`, 어긋난 리소스 `Deployment/foglio-ai` |
| 18:51:50 | `kubectl -n argocd patch application foglio-ai --type merge -p '{"operation":{"initiatedBy":{"username":"junk1901-cli"},"sync":{"revision":"4b0755101b492c0340ff2bd3744ed24d076d05c7"}}}'` |
| 18:51:55 | Succeeded / Synced / Progressing |
| 18:52:03 | Succeeded / Synced / Healthy |

| 확인 | 결과 |
|---|---|
| `kubectl -n foglio rollout status deploy/foglio-ai` | successfully rolled out. generation 6 → 7, ready 1/1 |
| Pod 템플릿·Pod annotation | `{"foglio/config-rev":"2026-12-13-openai"}` (drill-id 없음) |
| 새 Pod | `foglio-ai-569d5bb587-xckqg` Running, 재시작 0. ReplicaSet 해시가 실습 전과 같은 `569d5bb587`이라 Pod 템플릿이 실습 전과 같아졌다 |
| 새 Pod 이벤트 | Scheduled → Pulled → Created → Started, 경고 없음 |
| 실습 Pod | `foglio-ai-7fdc78c8c4-kw9x7` NotFound(정리됨). 종료 중 probe 실패 이벤트 2건이 남았다 |
| Argo 앱 6개 | 모두 Synced / Healthy. `foglio-ai` lastSyncRev `4b07551` |
| Deployment 4개 | 모두 1/1 |
| AI health | live 200, ready 200 |

EKS `publicAccessCidrs` 되돌리기는 이어진 실습(M02)까지 끝난 뒤 따로 한다.

## 정리

- 수동 Sync 정책에서는 main 병합이 곧 배포가 아니다. Argo CD 화면의 OutOfSync와 `status.resources`로 어긋난 리소스를 바로 찾을 수 있다.
- Health(Healthy)는 클러스터에 있는 리소스의 상태라서, Git과 달라도 Healthy로 보인다. 배포 여부는 Sync 상태와 revision으로 봐야 한다.
- Pod 템플릿이 바뀌는 변경은 Sync 때 RollingUpdate가 일어나므로, AI처럼 스트리밍 연결이 있는 서비스는 Sync 시점을 정해서 한다.
