#!/bin/sh
# Operator controls for the isolated local customer cluster.
set -eu
no_proxy="127.0.0.1,localhost,${NO_PROXY:-}"
export NO_PROXY="$no_proxy" no_proxy
site_dir="${AIDC_CUSTOMER_LAB_DIR:-$HOME/.local/share/aidc-swarm-customer-lab}"
namespace=aidc-inference
kc() {
  kubectl --kubeconfig "$site_dir/admin-kubeconfig.json" -n "$namespace" "$@"
}
cluster=$(kc config view --minify -o jsonpath='{.clusters[0].cluster.server}')
[ "$cluster" = "https://127.0.0.1:16443" ]
[ "$(kc get node lima-aidc-customer-k8s -o jsonpath='{.metadata.name}')" = lima-aidc-customer-k8s ]
case "${1:-}" in
  status)
    kc get pods
    kc get --raw "/api/v1/namespaces/$namespace/services/inference-probe/proxy/verify"
    ;;
  fault)
    kc scale deployment/inference --current-replicas=1 --replicas=0
    ;;
  *)
    printf '%s\n' 'Usage: sh lab.sh status|fault' >&2
    exit 2
    ;;
esac
