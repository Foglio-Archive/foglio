# Foglio 모니터링 (Prometheus + Grafana)

MISSION 07 설치 파일이다. `kube-prometheus-stack` Helm 차트로 Prometheus와 Grafana를 `monitoring` namespace에 설치하고 Grafana는 `kubectl port-forward`로만 연다. 외부에 공개하는 Ingress나 LoadBalancer Service는 만들지 않는다.

## 1. 구성 파일

| 파일 | 내용 |
|---|---|
| `values.yaml` | 차트 설정. Grafana, Prometheus Service는 ClusterIP, Ingress 끔, Alertmanager 끔, 보관 2일, 작은 requests/limits |
| `dashboards/foglio-required.json` | 필수 지표 7개 대시보드 (패널 8개, 7번 지표는 CPU와 Memory 두 패널) |
| `kustomization.yaml` | 위 JSON을 `grafana_dashboard=1` 라벨이 붙은 ConfigMap으로 만든다. Grafana sidecar가 자동으로 읽는다 |
| `install.sh` | 저장소 추가, namespace와 관리자 Secret 생성, 차트 설치(버전 고정), 대시보드 적용, 접속 명령 출력 |
| `uninstall.sh` | 대시보드, 차트, Secret, namespace 제거 |

고정 버전: 차트 `kube-prometheus-stack 94.6.0` (Prometheus Operator v0.95.2, Grafana 13.4.0, kube-state-metrics 2.20.0, node-exporter 1.13.1).

## 2. 설치

Argo CD 관리자 권한으로 설치하는 경로와 A, B의 역할은 [설치 증적 5장](../../docs/evidence/FGL-15-A-monitoring.md#5-argo-cd를-통한-설치)을 따른다. 아래 `install.sh`는 클러스터 관리자용 대체 경로다.

사전 조건: EKS 클러스터에 접근되는 kubeconfig, `kubectl`, `helm` v3.

```bash
kubectl config current-context
kubectl get nodes
```

설치 (비밀번호는 팀 비밀 채널로만 공유하고 저장소, 노션, 캡처에 남기지 않는다):

```bash
read -s "GRAFANA_ADMIN_PASSWORD?Grafana 관리자 비밀번호: " && echo
export GRAFANA_ADMIN_PASSWORD
./deploy/monitoring/install.sh
```

설치 확인:

```bash
kubectl -n monitoring get pods
kubectl -n monitoring get svc
kubectl -n monitoring get configmap -l grafana_dashboard=1
```

정상: 모든 파드 `Running`, `kube-prometheus-stack-grafana`와 `kube-prometheus-stack-prometheus` Service의 TYPE이 `ClusterIP`, EXTERNAL-IP가 `<none>`.

## 3. 접속 (port-forward)

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
```

브라우저에서 `http://localhost:3000`을 열고 `admin`과 설치 때 넣은 비밀번호로 로그인한다. 대시보드 목록에서 **Foglio 필수 지표**를 연다. 위쪽 `네임스페이스` 선택값의 기본은 `foglio`다.

수집 대상이 정말 올라왔는지 볼 때는 Prometheus도 연다.

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090
```

`http://localhost:9090/targets`에서 `kubelet`, `node-exporter`, `kube-state-metrics`가 모두 `UP`이어야 한다. 패널이 비어 있으면 먼저 여기서 수집 상태를 확인한다. 수집되지 않은 지표를 정상으로 보지 않는다.

### 3-1. 두 사람 모두 직접 사용

- 각자 자기 kubeconfig로 port-forward를 직접 실행해 접속한다 (EKS access entry가 있어야 한다).
- 관리자가 Grafana `Administration > Users and access > Users`에서 상대방 계정(Viewer 이상)을 만들어 두면 누가 조회했는지 구분된다. 계정 비밀번호도 저장소에 남기지 않는다.
- 각자 같은 대시보드 화면을 캡처하고 캡처에 시각과 네임스페이스 선택값이 보이게 한다.

## 4. 패널 설명과 읽는 법

| 번호 | 패널 | PromQL (요약) | 정상 | 이상 신호 |
|---|---|---|---|---|
| 1 | Node CPU 사용률 | `100 * (1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval])))` | 평소 50% 아래, 부하 때 올랐다가 다시 내려옴 | 80% 이상이 계속됨 |
| 2 | Node Memory 사용률 | `100 * (1 - MemAvailable / MemTotal)` (node별) | 85% 아래에서 안정 | 85% 이상, 계속 오르기만 함 |
| 3 | Pod CPU 사용량 | `sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="$namespace", container!="", image!=""}[$__rate_interval]))` | 요청이 없을 때 낮고, 부하 때만 오름 | 요청이 없는데 높음, 부하가 끝나도 내려오지 않음 |
| 4 | Pod Memory 사용량 | `sum by (pod) (container_memory_working_set_bytes{namespace="$namespace", container!="", image!=""})` | 일정한 범위에서 오르내림 | 계속 증가(누수 의심), limit 근처 |
| 5 | Pod Restart Count | `sum by (pod) (kube_pod_container_status_restarts_total{namespace="$namespace"})` | 0 또는 변하지 않음 | 계단처럼 오름 (CrashLoopBackOff, OOMKilled 의심) |
| 6 | Deployment Replica | `kube_deployment_spec_replicas` (desired)와 `kube_deployment_status_replicas_ready` (ready) | 두 선이 겹침 | ready가 desired보다 오래 낮음 |
| 7-1 | CPU 사용량 / Request, Limit | `100 * Pod CPU / kube_pod_container_resource_requests{resource="cpu"}` 와 limits | request 대비 100% 아래 | limit 대비 100%에 붙음 (CPU throttling) |
| 7-2 | Memory 사용량 / Request, Limit | `100 * Pod Memory / kube_pod_container_resource_requests{resource="memory"}` 와 limits | limit 대비 여유 있음 | limit 대비 100%에 가까움 (OOMKilled 위험) |

- 7-1, 7-2에 선이 없으면 해당 파드에 request 또는 limit이 설정되지 않은 것이다. 이 경우 0%가 아니라 "설정 없음"으로 기록한다.
- 이상일 때 더 볼 것: `kubectl -n foglio describe pod <파드>`, `kubectl -n foglio get events --sort-by=.lastTimestamp`, `kubectl -n foglio logs <파드> --previous`.

## 5. 전후 비교 테스트

같은 시간 범위(예: `Last 30 minutes`)와 같은 네임스페이스로 "전" 캡처를 먼저 남기고 아래 중 하나 이상을 한 뒤 1~3분 기다려 "후" 캡처를 남긴다. 캡처마다 실행한 시각을 적는다.

### 5-1. 복제본 변경 (Deployment Replica 패널)

```bash
kubectl -n foglio get deploy
kubectl -n foglio scale deploy/web --replicas=2
kubectl -n foglio rollout status deploy/web
```

기대: 6번 패널에서 web desired가 먼저 2가 되고 ready가 뒤따라 2가 된다. 3, 4번 패널에 web 파드가 하나 더 생긴다. 끝나면 원래 수로 되돌린다. Web은 SQLite PVC를 쓰므로 PVC 접근 방식(ReadWriteOnce)에 따라 두 번째 파드가 `Pending`이 될 수 있다. 그때는 ready가 desired보다 낮게 남는 "이상" 예시로 해석하고 바로 되돌린다.

```bash
kubectl -n foglio scale deploy/web --replicas=1
```

### 5-2. 재시작 (Pod Restart Count 패널)

파드 삭제와 컨테이너 재시작은 패널에 다르게 보인다.

- 파드 삭제: 새 이름의 파드가 생기므로 재시작 횟수는 0부터 다시 시작한다. 6번 패널에서 ready가 잠깐 떨어졌다가 회복하는 모습으로 본다.

```bash
kubectl -n foglio get pods
kubectl -n foglio delete pod <game 파드 이름>
kubectl -n foglio get pods -w
```

- 컨테이너 재시작: 같은 파드 안에서 프로세스가 끝나게 하면 5번 패널의 값이 1 오른다.

```bash
kubectl -n foglio exec deploy/game -- sh -c 'kill 1'
kubectl -n foglio get pods
```

`RESTARTS` 열이 1 늘었는지와 패널의 계단이 같은 시각인지 맞춰 본다.

### 5-3. 부하 (Pod CPU, Request 대비 사용률 패널)

먼저 Service 이름과 포트를 확인한다.

```bash
kubectl -n foglio get svc
```

임시 파드에서 요청을 반복해 보낸다. 주소의 Service 이름과 포트는 위 결과에 맞게 바꾼다. 끝나면 `Ctrl+C`로 멈추면 임시 파드도 지워진다.

```bash
kubectl -n foglio run loadgen --rm -it --restart=Never --image=busybox:1.36 -- sh -c 'while true; do wget -q -O /dev/null http://frontend:3000/; done'
```

기대: 3번 패널의 대상 파드 CPU와 7-1 request 대비 비율이 오르고 부하를 멈추면 내려온다. limit 대비 100%에 붙으면 CPU limit이 작다는 신호다.

### 5-4. 해석 기록 양식

| 시각 | 한 일 | 바뀐 지표 | 해석 (정상, 이상, 근거) |
|---|---|---|---|
| | | | |

## 6. 저장소와 비용

- Prometheus 데이터는 기본으로 `emptyDir`(노드 임시 디스크, 최대 5Gi)에 둔다. Prometheus 파드가 다시 만들어지면 이력이 사라진다. 그래서 Prometheus와 Grafana 파드에 `karpenter.sh/do-not-disrupt: "true"`를 붙여 Auto Mode가 노드 통합 중에 옮기지 않게 했다.
- 보관 기간 2일, 보관 크기 4GB, 수집 간격 30초.
- 모든 구성요소의 requests 합계는 CPU 약 0.25 core, 메모리 약 1Gi이고 node-exporter는 노드마다 하나씩 더해진다.

### 6-1. gp3 PVC로 바꾸기 (선택)

이력을 파드 재시작 뒤에도 남겨야 할 때만 쓴다. EKS Auto Mode는 기본 StorageClass를 만들지 않으므로 `ebs.csi.eks.amazonaws.com` provisioner를 쓰는 gp3 StorageClass가 클러스터에 있어야 한다 (`kubectl get storageclass`로 이름 확인). `values.yaml`의 `prometheus.prometheusSpec.storageSpec`을 아래처럼 바꾸고 `install.sh`를 다시 실행한다. EBS 볼륨 비용이 생기고 제거할 때 PVC를 따로 지워야 한다.

```yaml
storageSpec:
  volumeClaimTemplate:
    spec:
      storageClassName: <gp3 StorageClass 이름>
      accessModes: ["ReadWriteOnce"]
      resources:
        requests:
          storage: 5Gi
```

## 7. 제거

```bash
./deploy/monitoring/uninstall.sh
```

Prometheus Operator CRD는 남긴다. 함께 지우려면 `DELETE_CRDS=1 ./deploy/monitoring/uninstall.sh`로 실행한다.

## 8. 확인할 점

- EKS Auto Mode 노드에서 node-exporter DaemonSet(hostNetwork, 9100 포트)이 정상 기동하는지는 실제 클러스터에서 확인해야 한다. 1, 2번 패널이 비면 `kubectl -n monitoring get ds`와 Prometheus targets부터 본다.
- 이후 Argo CD Monitoring Application으로 옮길 때는 이 차트 버전과 `values.yaml`, `kustomization.yaml` 경로를 그대로 소스로 쓰고 Helm 직접 설치본은 먼저 제거해 소유자가 둘이 되지 않게 한다.
