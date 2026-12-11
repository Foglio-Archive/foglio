#!/bin/sh
# Prometheus, Grafana(kube-prometheus-stack) 설치 스크립트
# 사용: GRAFANA_ADMIN_PASSWORD='<비밀번호>' ./deploy/monitoring/install.sh
# 비밀번호는 저장소에 두지 않고 실행할 때 환경변수로만 넘긴다.
set -eu

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
NAMESPACE=monitoring
RELEASE=kube-prometheus-stack
CHART=prometheus-community/kube-prometheus-stack
# 차트 버전 고정: 바꿀 때는 values.yaml 키가 그대로 유효한지 helm template으로 먼저 확인한다.
CHART_VERSION=94.6.0

for cmd in kubectl helm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "오류: $cmd 명령이 없습니다." >&2
    exit 1
  fi
done

if [ -z "${GRAFANA_ADMIN_PASSWORD:-}" ]; then
  echo "오류: GRAFANA_ADMIN_PASSWORD 환경변수를 지정하세요." >&2
  exit 1
fi
GRAFANA_ADMIN_USER=${GRAFANA_ADMIN_USER:-admin}

echo "현재 kubectl 컨텍스트: $(kubectl config current-context)"

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community

# namespace와 관리자 Secret은 여러 번 실행해도 같은 결과가 되도록 apply로 만든다.
kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NAMESPACE" create secret generic grafana-admin \
  --from-literal=admin-user="$GRAFANA_ADMIN_USER" \
  --from-literal=admin-password="$GRAFANA_ADMIN_PASSWORD" \
  --dry-run=client -o yaml | kubectl apply -f -

helm upgrade --install "$RELEASE" "$CHART" \
  --namespace "$NAMESPACE" \
  --version "$CHART_VERSION" \
  --values "$SCRIPT_DIR/values.yaml" \
  --wait --timeout 10m

# 필수 지표 대시보드 ConfigMap (Grafana sidecar가 자동으로 읽는다)
kubectl apply -k "$SCRIPT_DIR"

kubectl -n "$NAMESPACE" get pods
kubectl -n "$NAMESPACE" get svc

echo ""
echo "Grafana 접속 (외부 공개 없음, port-forward만 사용):"
echo "  kubectl -n $NAMESPACE port-forward svc/$RELEASE-grafana 3000:80"
echo "  브라우저: http://localhost:3000  (계정: $GRAFANA_ADMIN_USER)"
echo "Prometheus 확인이 필요할 때:"
echo "  kubectl -n $NAMESPACE port-forward svc/$RELEASE-prometheus 9090:9090"
