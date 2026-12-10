#!/bin/sh
# Prometheus, Grafana 제거 스크립트
# 사용: ./deploy/monitoring/uninstall.sh
# CRD(prometheus-operator)는 다른 설치에 영향이 없도록 기본으로 남긴다. 함께 지우려면 DELETE_CRDS=1을 준다.
set -eu

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
NAMESPACE=monitoring
RELEASE=kube-prometheus-stack

echo "현재 kubectl 컨텍스트: $(kubectl config current-context)"

kubectl delete -k "$SCRIPT_DIR" --ignore-not-found
helm uninstall "$RELEASE" --namespace "$NAMESPACE" --wait || true
kubectl -n "$NAMESPACE" delete secret grafana-admin --ignore-not-found

if [ "${DELETE_CRDS:-0}" = "1" ]; then
  CRDS=$(kubectl get crd -o name | grep 'monitoring.coreos.com' || true)
  if [ -n "$CRDS" ]; then
    # shellcheck disable=SC2086
    kubectl delete $CRDS
  fi
fi

kubectl delete namespace "$NAMESPACE" --ignore-not-found
echo "제거 완료. 남은 PVC가 있으면 다음 명령으로 확인: kubectl get pvc -A"
