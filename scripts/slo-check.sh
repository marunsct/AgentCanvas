#!/usr/bin/env bash
# The alert and SLO rules' gate (ci.yml `images`, scripts/ci-local.sh slo): `promtool check rules` on
# infra/observability/alerts.yaml and slo-rules.yaml (PromQL that parses, unique names) and `promtool test rules` on
# slo-rules.test.yaml (each SLO's share of bad events, a fast burn pages, a share within the budget stays quiet).
# promtool comes from the machine or, when missing, from the Prometheus image (Docker).
set -euo pipefail
cd "$(dirname "$0")/../infra/observability"
PROMETHEUS_IMAGE=${PROMETHEUS_IMAGE:-prom/prometheus:v3.5.0@sha256:63805ebb8d2b3920190daf1cb14a60871b16fd38bed42b857a3182bc621f4996}

promtool_() {
  if command -v promtool >/dev/null 2>&1; then promtool "$@"
  else docker run --rm -v "$PWD:/rules:ro" -w /rules --entrypoint promtool "$PROMETHEUS_IMAGE" "$@"; fi
}

promtool_ check rules alerts.yaml slo-rules.yaml
promtool_ test rules slo-rules.test.yaml
