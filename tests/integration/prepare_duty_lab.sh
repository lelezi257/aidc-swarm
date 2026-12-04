#!/bin/sh
# Provision only the duty test namespace and a disposable Slurm container.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
namespace=${AIDC_E2E_NAMESPACE:-aidc-duty-acceptance}
slurm=${AIDC_E2E_SLURM:-aidc-duty-slurm-run}
label_key=org.openjiuwen.aidc.lab
label_value=${AIDC_E2E_OWNER:-duty-workbench}
case "$namespace:$slurm:$label_value" in
    *[!a-z0-9:-]*) printf '%s\n' 'Invalid lab resource identifiers' >&2; exit 2 ;;
esac

remote() { limactl shell "${AIDC_E2E_KUBE_VM:-aidc-customer-k8s}" -- "$@"; }
kube() { remote sudo k3s kubectl --request-timeout=30s -n "$namespace" "$@"; }

case "${1:-}" in
    down)
        result=0
        if test "$(docker inspect -f '{{index .Config.Labels "org.openjiuwen.aidc.lab"}}' "$slurm" 2>/dev/null || true)" = "$label_value"; then
            docker rm -f "$slurm" >&2 || result=1
        fi
        owner=$(kube get namespace "$namespace" -o jsonpath='{.metadata.labels.org\.openjiuwen\.aidc\.lab}' --ignore-not-found) || exit 1
        if test "$owner" = "$label_value"; then
            kube delete namespace "$namespace" --wait=false >&2 || exit 1
            kube wait --request-timeout=0 --for=delete "namespace/$namespace" --timeout=150s >&2 || {
                [ -z "$(kube get namespace "$namespace" -o name --ignore-not-found)" ] || result=1
            }
        fi
        remaining=$(kube get namespace "$namespace" -o name --ignore-not-found) || exit 1
        [ -z "$remaining" ] && ! docker container inspect "$slurm" >/dev/null 2>&1 || result=1
        exit "$result" ;;
    up) ;;
    *) printf '%s\n' 'usage: prepare_duty_lab.sh up|down' >&2; exit 2 ;;
esac

existing=$(kube get namespace "$namespace" --ignore-not-found -o name)
if docker container inspect "$slurm" >/dev/null 2>&1 || [ -n "$existing" ]; then
    printf '%s\n' '实验资源已存在。请使用空白环境，或清理本脚本创建的上一轮资源。' >&2
    exit 1
fi
remote sudo test -s /opt/aidc-customer-model/smollm2.gguf
docker build -t aidc-duty-slurm-lab:bookworm -f "$root/tests/integration/labs/duty-slurm.Dockerfile" \
    "$root/tests/integration/labs" >&2
# cgroup/v2 needs a writable hierarchy. This is a fresh Docker Desktop container without host mounts.
docker run -d --name "$slurm" --hostname "$slurm" --label "$label_key=$label_value" \
    --privileged --cgroupns=private aidc-duty-slurm-lab:bookworm >&2
printf 'apiVersion: v1\nkind: Namespace\nmetadata:\n  name: %s\n  labels: {%s: %s}\n' "$namespace" "$label_key" "$label_value" |
    kube create -f - >&2
example="$root/examples/k8s-inference-site"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed "s/aidc-inference/$namespace/g; s/for: 20s/for: 5s/" "$example/inference.rules.yml" >"$tmp/inference.rules.yml"
sed '/^alerting:/,/^scrape_configs:/{ /^scrape_configs:/!d; }' "$example/prometheus.yml" >"$tmp/prometheus.yml"
kube create configmap inference-probe --from-file=probe.py=/dev/stdin <"$example/probe.py" >&2
python3 - "$tmp" <<'PY' | kube apply -f - >&2
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
print(json.dumps({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "prometheus"},
                  "data": {file.name: file.read_text() for file in root.iterdir()}}))
PY
# Alertmanager runs on loopback in the Python acceptance driver. These resources are provisioned in a dedicated namespace.
awk 'BEGIN{RS="---";ORS=""} !/metadata: \{name: alertmanager\}/ {print $0 "\n---\n"}' "$example/site.yaml" |
    kube apply -f - >&2
kube rollout status deployment/inference --timeout=90s >&2
kube rollout status deployment/inference-probe --timeout=90s >&2
tries=0
until docker exec "$slurm" sinfo -h -o '%a %t' 2>/dev/null | grep -q '^up idle$'; do
    tries=$((tries + 1))
    test "$tries" -lt 25
    sleep 1
done
docker exec "$slurm" sbatch --job-name=aidc-train --parsable --output=/lab/job.log /lab/run.sh
