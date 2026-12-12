# FGL-15 A 모니터링 설치 준비 증적 (MISSION 07)

- 작업일: 2026-12-10
- 브랜치: `infra/FGL-15-monitoring` (기준: `main`)
- 범위: Prometheus, Grafana 설치 파일과 필수 지표 대시보드 준비. EKS 클러스터가 아직 없어 실제 설치와 캡처는 하지 않았다.
- 갱신(2026-12-12): 1~5장은 클러스터 생성 전(2026-12-10) 기록이다. EKS 설치 뒤 A가 직접 조회한 결과와 전후 비교 캡처는 6장에 있다.

## 1. 결정과 이유

| 항목 | 선택 | 이유 |
|---|---|---|
| 설치 방식 | `kube-prometheus-stack` Helm 차트 `94.6.0` 고정 | Prometheus, Grafana, kube-state-metrics, node-exporter를 한 번에 설치하고 필수 지표에 필요한 수집 설정이 기본으로 들어 있다. 2026-12-08 공개된 최신 버전이며 버전을 고정해 두 사람이 같은 결과를 얻게 했다 |
| 접근 | Grafana, Prometheus Service `ClusterIP`, Ingress 끔, `kubectl port-forward`만 사용 | 강사 조건(관리 UI 외부 공개 금지) |
| 관리자 계정 | `grafana-admin` Secret을 설치 스크립트가 환경변수에서 만들고 차트는 `admin.existingSecret`으로 읽음 | 비밀번호를 저장소에 남기지 않는다 |
| Alertmanager | 끔 | 경보 발송 요구가 없고 자원을 아낀다 |
| 컨트롤 플레인 수집 | etcd, scheduler, controller-manager, kube-proxy, CoreDNS, API 서버 수집 끔 | EKS는 컨트롤 플레인을 노출하지 않고 Auto Mode는 kube-proxy, CoreDNS를 파드로 두지 않는다. 켜 두면 down 대상이 남아 미수집과 이상을 구분하기 어렵다. API 서버 지표는 시계열이 많아 메모리를 많이 쓴다 |
| 보관 | 2일, 최대 4GB, 수집 간격 30초 | 시연과 전후 비교에 필요한 기간만 둔다 (팀 문서의 관측 보존 24시간보다 여유) |
| 저장소 | Prometheus `emptyDir` (sizeLimit 5Gi), gp3 PVC는 README 6-1의 선택 사항 | 예산 우선. Auto Mode는 기본 StorageClass가 없고 PVC는 EBS 비용이 생긴다 |
| 노드 통합 대비 | Prometheus, Grafana 파드에 `karpenter.sh/do-not-disrupt: "true"` | Auto Mode가 노드를 통합하면서 Prometheus를 옮기면 emptyDir 이력이 사라진다. 대신 그 노드는 통합 대상에서 빠지므로 시연 뒤에는 제거한다 |
| 자원 | requests 합계 CPU 약 0.25 core, 메모리 약 1Gi (+ 노드마다 node-exporter 20m, 32Mi) | 작은 노드에서도 앱 파드 자리를 남긴다 |
| 대시보드 배포 | `kustomization.yaml`의 configMapGenerator로 `grafana_dashboard=1` ConfigMap 생성, Grafana sidecar가 자동 로드 | JSON 파일 하나가 기준이 되고, 나중에 Argo CD Monitoring Application에서도 같은 경로를 쓸 수 있다 |
| 노드 이름 | node-exporter ServiceMonitor에 `__meta_kubernetes_pod_node_name`을 `node` 라벨로 붙임 | Node CPU, Memory 패널을 IP 대신 노드 이름으로 묶는다 |

## 2. 만든 파일

| 경로 | 내용 |
|---|---|
| `deploy/monitoring/values.yaml` | 차트 설정 |
| `deploy/monitoring/dashboards/foglio-required.json` | `Foglio 필수 지표` 대시보드 (uid `foglio-required`, 변수 `datasource`, `namespace` 기본 `foglio`) |
| `deploy/monitoring/kustomization.yaml` | 대시보드 ConfigMap 생성 |
| `deploy/monitoring/install.sh` | 설치 (`GRAFANA_ADMIN_PASSWORD` 필요), 접속 명령 출력 |
| `deploy/monitoring/uninstall.sh` | 제거 (`DELETE_CRDS=1`이면 CRD도 제거) |
| `deploy/monitoring/README.md` | 설치, port-forward 접속, 패널별 정상과 이상 기준, 전후 비교 절차 |

### 2-1. 패널과 PromQL

| 패널 | PromQL |
|---|---|
| 1. Node CPU 사용률 | `100 * (1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval])))` |
| 2. Node Memory 사용률 | `100 * (1 - sum by (node) (node_memory_MemAvailable_bytes) / sum by (node) (node_memory_MemTotal_bytes))` |
| 3. Pod CPU 사용량 | `sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="$namespace", container!="", image!=""}[$__rate_interval]))` |
| 4. Pod Memory 사용량 | `sum by (pod) (container_memory_working_set_bytes{namespace="$namespace", container!="", image!=""})` |
| 5. Pod Restart Count | `sum by (pod) (kube_pod_container_status_restarts_total{namespace="$namespace"})` |
| 6. Deployment Replica | `max by (deployment) (kube_deployment_spec_replicas{namespace="$namespace"})`, `max by (deployment) (kube_deployment_status_replicas_ready{namespace="$namespace"})` |
| 7-1. CPU / Request, Limit | 3번 식 `/ sum by (pod) (kube_pod_container_resource_requests{namespace="$namespace", resource="cpu"})` 와 `resource_limits` 버전, 각각 `100 *` |
| 7-2. Memory / Request, Limit | 4번 식 `/ sum by (pod) (kube_pod_container_resource_requests{namespace="$namespace", resource="memory"})` 와 `resource_limits` 버전, 각각 `100 *` |

## 3. 실행한 확인과 결과

### 3-1. 차트 버전과 무결성

```bash
curl -sSL -o index.yaml https://prometheus-community.github.io/helm-charts/index.yaml
```

`kube-prometheus-stack` 항목 상위 3개를 읽은 결과:

```text
94.6.0 v0.95.2 2026-12-08T15:51:45Z kubeVersion >=1.25.0-0  (grafana 14.8.0, kube-state-metrics 9.1.1, node-exporter 6.0.0)
94.5.0 v0.95.2 2026-12-04T15:04:20Z
94.4.2 v0.95.2 2026-12-04T00:42:33Z
```

```bash
curl -sSL -o kps.tgz https://github.com/prometheus-community/helm-charts/releases/download/kube-prometheus-stack-94.6.0/kube-prometheus-stack-94.6.0.tgz
shasum -a 256 kps.tgz
```

```text
a75364a0800438ea9e6b83a6007340ac4dd0c050a3d873201fc97e10830fb24a  kps.tgz
```

index.yaml의 `digest`와 같다. 하위 차트: Grafana 13.4.0, kube-state-metrics 2.20.0, node-exporter 1.13.1.

### 3-2. values.yaml 키 확인

helm이 로컬에 없어 `helm template`을 실행하지 못했다. 대신 내려받은 차트의 `values.yaml`과 하위 차트 `values.yaml`에 우리 키가 모두 있는지 Python(PyYAML)으로 대조했다. 자유 형식 값(resources, storageSpec, podMetadata, grafana.ini, relabelings)은 하위 키를 대조하지 않았다.

```text
unknown keys: ['grafana.podAnnotations']
```

`podAnnotations`는 Grafana 하위 차트 values.yaml에 주석으로만 있고 `templates/deployment.yaml`의 `{{- with .Values.podAnnotations }}`에서 쓰는 키임을 확인했다. 그 밖의 키는 모두 차트 기본값에 있다.

Grafana 하위 차트는 `values.schema.json`이 있어 기본값 위에 우리 값을 합친 결과를 jsonschema로 검사했다.

```text
grafana schema OK
```

템플릿 확인: `prometheusSpec.storageSpec`, `prometheusSpec.podMetadata`가 `templates/prometheus/prometheus.yaml`에서 그대로 `storage`, `podMetadata`로 들어가고 `admin.existingSecret`은 Grafana `_pod.tpl`에서 Secret 이름으로 쓰인다. Service 이름은 helper 규칙상 `kube-prometheus-stack-grafana`, `kube-prometheus-stack-prometheus`다.

### 3-3. 대시보드와 ConfigMap

```bash
python3 -m json.tool deploy/monitoring/dashboards/foglio-required.json > /dev/null && echo JSON_OK
kubectl kustomize deploy/monitoring
```

```text
JSON_OK
CM_OK {'labels': {'app.kubernetes.io/part-of': 'foglio-monitoring', 'grafana_dashboard': '1'}, 'name': 'foglio-required-dashboard', 'namespace': 'monitoring'}
```

(`CM_OK`는 kustomize 출력의 ConfigMap 안 JSON을 다시 파싱해 성공한 뒤 출력한 메타데이터다. kubectl v1.36.1, kustomize v5.8.1)

### 3-4. 스크립트 문법

```bash
sh -n deploy/monitoring/install.sh && sh -n deploy/monitoring/uninstall.sh && zsh -n deploy/monitoring/install.sh && zsh -n deploy/monitoring/uninstall.sh && echo SYNTAX_OK
```

```text
SYNTAX_OK
```

shellcheck는 설치되어 있지 않아 실행하지 않았다.

## 4. 확인하지 못한 것과 남은 일 (2026-12-10 기준, 결과는 6장)

- 클러스터가 없어 설치, `helm template` 렌더링, PromQL 실제 실행을 하지 못했다. PromQL은 kube-state-metrics, cAdvisor, node-exporter 표준 지표 이름 기준으로 눈으로만 검토했다.
- EKS Auto Mode에서 node-exporter(hostNetwork, hostPID, 9100 포트) DaemonSet 기동 여부와 `karpenter.sh/do-not-disrupt` 주석 적용 여부는 실제 클러스터에서 확인해야 한다.
- 설치 직후 할 일: Prometheus targets에서 kubelet, node-exporter, kube-state-metrics `UP` 확인, 대시보드 8개 패널에 값이 나오는지 확인, 7-1, 7-2가 비면 foglio 파드 requests, limits 설정 여부 확인.
- 강사 제출물: 필수 지표 대시보드 캡처, 전후 비교 캡처 2장 이상과 해석(README 5장), A와 B 각자 직접 조회한 캡처.
- 2026-12-11 기준 Argo CD 설치 경로는 5장에 정리했다. 기존 Helm 직접 설치본이 있다면 관리 주체 전환을 먼저 협의해 중복 관리를 피한다.

## 5. Argo CD를 통한 설치

A의 EKS 권한은 클러스터 조회(Secret 제외)와 `monitoring`, `argocd` port-forward뿐이다(PR #41 `a-operator-rbac.yaml`). 차트가 요구하는 CRD, ClusterRole, webhook은 클러스터 범위 권한이 필요하므로 B의 Argo CD가 설치한다. A는 Argo CD 계정으로 `foglio/foglio-monitoring` Application의 조회, Sync, 로그만 할 수 있다.

1. B 또는 관리자가 클러스터 관리자 권한으로 Argo CD를 설치하고, `monitoring` 네임스페이스를 준비한다. Application은 B의 AppProject `foglio`에 속하며, 이 프로젝트가 차트의 클러스터 범위 리소스 종류(CRD, ClusterRole, webhook 등)를 허용한다.
2. B가 Sync 전에 `monitoring`에 `grafana-admin` Secret을 만든다. 키는 `admin-user`, `admin-password`이며 비밀값과 Secret manifest는 Git에 넣지 않는다. A에게는 Secret 권한이 없다.
3. 변경 사항이 `main`에 병합된 뒤 B가 `deploy/monitoring/argocd-application.yaml`을 Argo CD에 등록하고 diff를 검토한 뒤 최초 수동 Sync를 한다. 이후 `main`의 변경은 A도 수동 Sync할 수 있다. `spec.sources`는 차트 `94.6.0`, `main`의 기존 values, 대시보드 경로를 함께 사용한다. 자동 Sync는 설정하지 않는다.
4. A가 `monitoring` namespace의 Grafana Service를 port-forward로 열고 필수 지표 대시보드와 전후 비교 화면을 캡처한다. 실제 수집 상태와 패널 값은 설치 후 확인한다.

`CreateNamespace=true`는 대상 네임스페이스 생성을 허용하지만, Secret을 먼저 만들려면 네임스페이스가 Sync 전에 있어야 한다. `ServerSideApply=true`는 큰 CRD가 클라이언트 적용 annotation 크기 제한에 걸리는 문제를 피하기 위한 설정이다.

기존 `kustomization.yaml`은 대시보드 JSON에서 ConfigMap 하나만 생성한다. 새 Application, values, 설치 스크립트, Secret을 적용 대상으로 포함하지 않으므로 세 번째 소스에서 그대로 사용할 수 있다. `install.sh`는 클러스터 관리자용 대체 설치 경로로 유지하며, 같은 설치본을 Argo CD와 동시에 관리하지 않는다.

### 5-1. 2026-12-11 로컬 검증

공식 문서의 [여러 소스와 외부 values 참조](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/)와 [Sync 옵션](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/)에서 `spec.sources`, `ref: values`, `$values`, `CreateNamespace=true`, `ServerSideApply=true` 필드를 대조했다.

```bash
python3 -c 'import yaml; yaml.safe_load(open("deploy/monitoring/argocd-application.yaml")); print("YAML_OK")'
kubectl kustomize deploy/monitoring
```

첫 명령은 `YAML_OK`, 두 번째 명령은 종료 코드 0이었다. 렌더링 결과를 다시 파싱해 `monitoring`의 `foglio-required-dashboard` ConfigMap 하나와 내부 대시보드 JSON을 확인했다. Application의 소스 3개, 자동 Sync 설정 부재, 두 Sync 옵션도 단언으로 확인했다. `git diff --check`는 출력 없이 종료 코드 0이었다.

이번 변경에서는 클러스터 적용과 설치를 실행하지 않았다. 실제 Argo CD 버전과 프로젝트 권한, 차트 설치, 지표 수집, Grafana 접속 및 캡처는 B와 설치 후 확인해야 한다.

## 6. EKS 설치 뒤 A 직접 조회와 전후 비교 (2026-12-11~12)

B가 2026-12-11 Argo CD `foglio-monitoring`을 최초 Sync한 뒤, A는 A 신원(`foglio-hyeji`)으로 `kubectl -n monitoring port-forward`만 써서 Prometheus와 Grafana를 열었다. Grafana는 외부 주소가 없고(클러스터의 Ingress는 `foglio/foglio` 하나), 관리자 비밀번호는 B에게 따로 받아 문서에 적지 않았다.

### 6-1. 설치 상태

- 실행 중인 차트: `kube-prometheus-stack-94.6.0`(Git에 고정한 버전과 같음), Grafana 차트 `grafana-14.8.0`.
- `monitoring` Pod 5개(Grafana, Prometheus, operator, kube-state-metrics, node-exporter) 모두 Running, 재시작 0(2026-12-12 확인).
- Prometheus 수집 대상 9개 모두 `up`(kubelet 3, node-exporter, kube-state-metrics, operator, Prometheus 2, Grafana). 4장에서 걱정한 Auto Mode 노드의 node-exporter도 정상 수집됐다.
- 대시보드 7개 지표 모두 값이 나왔다. 4장의 "7-1, 7-2가 비는 경우"는 `argocd` 네임스페이스(request, limit 없음)에서만 나타났고, `foglio` Pod 4개는 모두 값이 있다.

### 6-2. 기준 화면 (2026-12-11 21:25, `foglio`, 최근 1시간)

![A Grafana 기준 화면](FGL-15-A/grafana-a-20261211-2125-baseline.png)

- Node: 1대, CPU 7.81%(최대 13.6%), Memory 66.6%(최대 69.9%). 기준(CPU 50%, Memory 85%) 안이다.
- Pod Memory: Web 134MiB, Frontend 75MiB, AI 62MiB, Game 44MiB. 시작과 첫 요청 뒤로는 평평하다.
- Restart 4개 모두 0, Deployment 4개 모두 desired 1 = ready 1.
- Web Pod가 두 줄인 것은 21:05 Web Deployment가 같은 이미지로 다시 배포돼 이전 Pod 선이 끊긴 것이다.

### 6-3. 전후 비교 (Frontend eks-v3 Sync와 되돌리기, MISSION 06)

| 시각 | 한 일 | 바뀐 지표 | 해석 |
|---|---|---|---|
| 21:25 | 변경 전 기준(6-2) | Frontend Pod 1개, 메모리 75MiB, 재시작 0 | eks-v2 안정 상태 |
| 21:55 | A가 Argo CD `hyeji` 계정으로 Frontend eks-v3 Sync(#52) | 새 Pod 시작 직후 메모리 44MiB, 재시작 0, Replica 1/1 유지 | Rolling 교체 중에도 ready 1 유지 |
| 23:39 | A가 eks-v2로 되돌려 Sync(#53) | eks-v3 Pod는 21:55~23:39 동안 71~73MiB로 평평, 재시작 0. 새 Pod로 교체, Replica 1/1 유지 | v3 운영 1시간 44분 동안 메모리 증가 없음 |
| 12-12 02:14 | 되돌린 뒤 2시간 35분 경과(Prometheus API) | Frontend 메모리 79.8MiB, CPU 5분 평균 1.2m 코어, 재시작 0, `foglio` Deployment 4개 Replica 1/1 | 기준(75~79MiB) 범위로 돌아와 정상 |

![eks-v3 Sync 뒤](FGL-15-A/grafana-a-20261211-2157-v3-sync.png)

21:57, 최근 30분. Pod Memory 패널에서 Frontend 선이 21:41(B의 같은 이미지 설정 변경)과 21:55(eks-v3 Sync)에 다른 색으로 이어지는 것이 Pod 교체 두 번이다. Node CPU 12%, Memory 68%.

![eks-v2 되돌린 뒤](FGL-15-A/grafana-a-20261211-2340-v2-rollback.png)

23:40, 최근 3시간. eks-v3 Pod 선이 21:55부터 끝까지 73MiB 근처에서 평평하다. Node CPU 8.4%, Memory 70%.

### 6-4. 남은 것

- B의 직접 조회 증적은 `FGL-16-B-checkpoint-b.md` 7장과 `FGL-16-B/grafana-b-20261212.jpg`에 있다.
- 장애 실습(M01, M06) 중 화면은 실습 PR(#55, #56) 뒤 각 보고서에 남긴다.
