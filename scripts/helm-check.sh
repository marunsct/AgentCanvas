#!/usr/bin/env bash
# The Helm chart's gate (ci.yml `images`, scripts/ci-local.sh helm): `helm lint --strict` and the rendered manifests
# against the Kubernetes API schemas (kubeconform; lint does not know a field is wrong), once for the default install
# (ci/test-values.yaml) and once for each ci/<feature>-values.yaml on top of it, so every option the chart has is
# rendered. values.schema.json refuses a misspelt key in any of them. helm and kubeconform come from the machine or,
# when missing, from their images (Docker).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
CHART=infra/helm/agentcanvas
K8S_VERSION=${K8S_VERSION:-1.31.0}
# the Prometheus Operator's CRDs (ServiceMonitor, PrometheusRule) from the community catalogue, at a fixed commit
CRDS="https://raw.githubusercontent.com/datreeio/CRDs-catalog/949aa8790a8382b195262b7b0655f7c91989fb62/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"

need() { command -v "$1" >/dev/null 2>&1; }
helm_() {
  if need helm; then helm "$@"; else docker run --rm -v "$ROOT:$ROOT" -w "$ROOT" alpine/helm:3.17.3 "$@"; fi
}
mkdir -p .ci-tmp
SCHEMAS=$(mktemp -d "$ROOT/.ci-tmp/helm-XXXXXX")  # downloaded once for all the charts below
chmod 777 "$SCHEMAS"
trap 'rm -rf "$SCHEMAS" 2>/dev/null || true' EXIT
kubeconform_() {   # $1: the rendered manifests. A schema that could not be downloaded is tried again; a wrong field is not
  local try out args=(-strict -summary -kubernetes-version "$K8S_VERSION" -schema-location default -schema-location "$CRDS" -)
  for try in 1 2 3 4; do
    if need kubeconform; then out=$(kubeconform -cache "$SCHEMAS" "${args[@]}" < "$1" 2>&1) && break
    else
      out=$(docker run --rm -i -v "$SCHEMAS:/schemas" ghcr.io/yannh/kubeconform:v0.6.7-alpine -cache /schemas "${args[@]}" \
        < "$1" 2>&1) && break
    fi
    if [ "$try" = 4 ] || ! grep -q "failed downloading schema" <<< "$out"; then echo "$out"; return 1; fi
    sleep $((try * 5))
  done
  echo "$out"
}

failed=0
for values in "$CHART"/ci/*-values.yaml; do
  # test-values.yaml on top of itself is the default install
  files=(-f "$CHART/ci/test-values.yaml" -f "$values")
  echo "== ${values#"$CHART"/}"
  if ! helm_ lint "$CHART" "${files[@]}" --strict >/dev/null; then
    helm_ lint "$CHART" "${files[@]}" --strict || true; echo "helm lint failed: $values"; failed=1; continue
  fi
  helm_ template agentcanvas "$CHART" "${files[@]}" > "$SCHEMAS/rendered.yaml"
  kubeconform_ "$SCHEMAS/rendered.yaml" || { echo "kubeconform failed: $values"; failed=1; }
done
exit $failed
