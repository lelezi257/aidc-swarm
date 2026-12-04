#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
demo_python="${AIDC_DEMO_PYTHON:-.venv/bin/python}"
bundle="${AIDC_DEMO_MODEL_BUNDLE:-.local/review-models.enc}"
key="${AIDC_DEMO_MODEL_KEY:-$HOME/.local/share/aidc-swarm-customer-lab/review-model-profile.key}"
export AIDC_DATA_DIR="${AIDC_DATA_DIR:-/tmp/aidc-station-acceptance/review-site}"
if [ -f "$bundle" ]; then
  model_hosts=$("$demo_python" -m scripts.demo_model_profiles --bundle "$bundle" --key "$key" hosts)
  export AIDC_MODEL_HOSTS="${AIDC_MODEL_HOSTS:+$AIDC_MODEL_HOSTS,}$model_hosts"
  model_http_origins=$("$demo_python" -m scripts.demo_model_profiles --bundle "$bundle" --key "$key" http-origins)
  export AIDC_MODEL_HTTP_ORIGINS="${AIDC_MODEL_HTTP_ORIGINS:+$AIDC_MODEL_HTTP_ORIGINS,}$model_http_origins"
  "$demo_python" -m scripts.demo_model_profiles --bundle "$bundle" --key "$key" restore --tenant review
fi
export AIDC_REVIEW_LOGIN_PREFILL=1
exec "$demo_python" -m aidc_swarm.cli serve "$@"
