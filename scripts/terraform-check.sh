#!/usr/bin/env bash
# The reference architectures' gate (ci.yml `terraform`, scripts/ci-local.sh terraform), for infra/terraform:
#   terraform fmt -check, then for the shared release module, each cloud module and each example: init without a
#   backend and validate; tflint (its bundled Terraform rules); and `terraform test` in each cloud module, whose tests
#   mock every provider.
# Nothing is planned against or applied to a cloud or a cluster: no credentials reach terraform (they are taken out
# of its environment) and the tests need none. init downloads the providers from the Terraform registry.
# terraform and tflint come from the machine or, when missing, from their images (Docker).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
TF_DIR=infra/terraform
TF_IMAGE=hashicorp/terraform:1.9.8
TFLINT_IMAGE=ghcr.io/terraform-linters/tflint:v0.53.0
CACHE=${TF_PLUGIN_CACHE_DIR:-$(mktemp -d)}   # each provider downloaded once for every folder
mkdir -p "$CACHE"

need() { command -v "$1" >/dev/null 2>&1; }
# whatever the shell holds, terraform sees no cloud credentials and no cluster
NO_CREDENTIALS=(env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN -u AWS_PROFILE
  -u AWS_WEB_IDENTITY_TOKEN_FILE -u GOOGLE_APPLICATION_CREDENTIALS -u GOOGLE_CREDENTIALS -u GOOGLE_OAUTH_ACCESS_TOKEN
  -u ARM_CLIENT_ID -u ARM_CLIENT_SECRET -u ARM_TENANT_ID -u ARM_SUBSCRIPTION_ID -u ARM_USE_OIDC -u ARM_USE_MSI
  -u KUBECONFIG -u KUBE_CONFIG_PATH -u KUBE_HOST -u KUBE_TOKEN)
tf() {   # tf <folder> <terraform arguments...>
  local dir=$1; shift
  if need terraform; then
    "${NO_CREDENTIALS[@]}" TF_IN_AUTOMATION=1 TF_PLUGIN_CACHE_DIR="$CACHE" terraform -chdir="$dir" "$@"
  else
    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e TF_IN_AUTOMATION=1 -e TF_PLUGIN_CACHE_DIR="$CACHE" \
      -v "$ROOT:$ROOT" -v "$CACHE:$CACHE" -w "$ROOT" "$TF_IMAGE" -chdir="$dir" "$@"
  fi
}
tflint_() {   # tflint <folder>
  local args=(--chdir="$1" --config="$ROOT/$TF_DIR/.tflint.hcl" --format=compact)
  if need tflint; then "${NO_CREDENTIALS[@]}" tflint "${args[@]}"
  else docker run --rm --user "$(id -u):$(id -g)" -v "$ROOT:$ROOT" -w "$ROOT" "$TFLINT_IMAGE" "${args[@]}"; fi
}

failed=0
echo "== terraform fmt"
tf "$TF_DIR" fmt -check -recursive -diff || { echo "terraform fmt: run terraform fmt -recursive $TF_DIR"; failed=1; }

for dir in "$TF_DIR"/modules/release "$TF_DIR"/aws "$TF_DIR"/gcp "$TF_DIR"/azure "$TF_DIR"/examples/*/; do
  dir=${dir%/}
  echo "== $dir"
  if ! tf "$dir" init -backend=false -input=false -no-color >/dev/null; then
    tf "$dir" init -backend=false -input=false -no-color || true; echo "init failed: $dir"; failed=1; continue
  fi
  tf "$dir" validate -no-color || { echo "validate failed: $dir"; failed=1; }
  tflint_ "$dir" || { echo "tflint failed: $dir"; failed=1; }
  if [ -d "$dir/tests" ]; then
    tf "$dir" test -no-color || { echo "terraform test failed: $dir"; failed=1; }
  fi
done
exit $failed
