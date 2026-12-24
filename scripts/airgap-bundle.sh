#!/usr/bin/env bash
# The air-gap bundle of a release (docs/user-guide/releases.md): every image the Helm chart and compose prod run, the
# chart, a load.sh that loads them (and pushes them to a private registry) and SHA256SUMS, in one tar file.
#
#   scripts/airgap-bundle.sh <version> [--arch amd64|arm64] [--out DIR] [--dry-run]
#
# One bundle holds the images of one processor architecture (docker save keeps one): amd64 by default, in
# agentcanvas-<version>-airgap.tar; --arch arm64 writes agentcanvas-<version>-airgap-arm64.tar.
# Images: the released ones (ghcr.io/marunsct/agentcanvas-api:<version>, -web), or API_IMAGE / WEB_IMAGE (e.g. CI's
# local builds); Postgres as compose prod pins it, and the backup CronJob's and the pooler's images from the chart's values. Pulled when
# not already present. --dry-run checks the inputs, packages the chart and prints what the bundle would hold, without
# pulling or saving any image (CI runs it on every pull request).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
VERSION=""; OUT="$ROOT/dist"; DRY=false; ARCH=amd64
while [ $# -gt 0 ]; do
  case $1 in
    --dry-run) DRY=true ;;
    --out) OUT=$2; shift ;;
    --arch) ARCH=${2:-}; shift ;;
    -*) echo "airgap-bundle: unknown option $1" >&2; exit 2 ;;
    *) VERSION=$1 ;;
  esac
  shift
done
[ -n "$VERSION" ] || { echo "usage: scripts/airgap-bundle.sh <version> [--arch amd64|arm64] [--out DIR] [--dry-run]" >&2; exit 2; }
case $ARCH in amd64) SUFFIX="" ;; arm64) SUFFIX=-arm64 ;; *) echo "airgap-bundle: --arch is amd64 or arm64" >&2; exit 2 ;; esac
[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || { echo "airgap-bundle: $VERSION is not semver" >&2; exit 2; }

REGISTRY=ghcr.io/marunsct
API_IMAGE=${API_IMAGE:-$REGISTRY/agentcanvas-api:$VERSION}
WEB_IMAGE=${WEB_IMAGE:-$REGISTRY/agentcanvas-web:$VERSION}
# the defaults compose prod and the chart name, read from the files so the bundle cannot drift from them
POSTGRES_IMAGE=$(sed -nE 's/.*\$\{POSTGRES_IMAGE:-([^}]+)\}.*/\1/p' infra/compose.prod.yml | head -n 1)
BACKUP_IMAGE=$(sed -nE 's/^  image: ([^ ]+) .*pg_dump.*/\1/p' infra/helm/agentcanvas/values.yaml | head -n 1)
POOLER_IMAGE=$(sed -nE '/^pooler:/,/^[a-z]/s/^  image: ([^ ]+).*/\1/p' infra/helm/agentcanvas/values.yaml | head -n 1)
[ -n "$POSTGRES_IMAGE" ] && [ -n "$BACKUP_IMAGE" ] && [ -n "$POOLER_IMAGE" ] \
  || { echo "airgap-bundle: could not read the Postgres and pooler images" >&2; exit 1; }
IMAGES=("$API_IMAGE" "$WEB_IMAGE" "$POSTGRES_IMAGE" "$BACKUP_IMAGE" "$POOLER_IMAGE")

NAME=agentcanvas-$VERSION
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
DIR=$STAGE/$NAME; mkdir -p "$DIR"

helm_() {
  if command -v helm >/dev/null 2>&1; then helm "$@"
  else docker run --rm -v "$ROOT:$ROOT" -v "$STAGE:$STAGE" -w "$ROOT" alpine/helm:3.17.3 "$@"; fi
}
helm_ package infra/helm/agentcanvas --version "$VERSION" --app-version "$VERSION" -d "$DIR" >/dev/null
[ -f "$DIR/agentcanvas-$VERSION.tgz" ] || { echo "airgap-bundle: the chart did not package" >&2; exit 1; }

# a digest-pinned image is saved under its tag (docker load keeps tags, not the registry's digests): images.txt
# names what is in images.tar; the digests it was pulled by are in digests.txt
printf '%s\n' "${IMAGES[@]%@*}" > "$DIR/images.txt"
printf '%s\n' "${IMAGES[@]}" | grep '@' > "$DIR/digests.txt" || true
echo "linux/$ARCH" > "$DIR/platform.txt"
cat > "$DIR/load.sh" <<'LOAD'
#!/usr/bin/env bash
# Load the bundle's images into Docker; with a registry, retag each as <registry>/<name>:<tag> and push it there.
#   ./load.sh                                   # docker load only (compose prod on this host)
#   ./load.sh registry.internal.example.com/agentcanvas
# TAG_SUFFIX=-arm64: added to every tag pushed, for a registry that holds both architectures' images.
set -euo pipefail
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
TARGET=${1:-}
case $(uname -m) in x86_64|amd64) here=linux/amd64 ;; aarch64|arm64) here=linux/arm64 ;; *) here=$(uname -m) ;; esac
if [ -z "$TARGET" ] && [ "$here" != "$(cat platform.txt)" ]; then
  echo "these images are for $(cat platform.txt) and this machine is $here: they would not run here" >&2
  exit 1
fi
docker load -i images.tar
while read -r image; do
  [ -n "$image" ] || continue
  if [ -z "$TARGET" ]; then echo "loaded $image"; continue; fi   # compose prod: API_IMAGE, WEB_IMAGE, POSTGRES_IMAGE
  name=${image##*/}                                    # agentcanvas-api:1.2.3, pgvector:pg16
  [[ $name == *:* ]] || name="$name:latest"
  name="$name${TAG_SUFFIX:-}"
  docker tag "$image" "$TARGET/$name"
  docker push "$TARGET/$name"
  echo "$image -> $TARGET/$name"
done < images.txt
LOAD
chmod +x "$DIR/load.sh"

if $DRY; then
  echo "airgap-bundle (dry run): $OUT/$NAME-airgap$SUFFIX.tar would hold (linux/$ARCH)"
  sed 's/^/  image  /' "$DIR/images.txt"
  echo "  chart  agentcanvas-$VERSION.tgz"
  echo "  load.sh, images.txt, digests.txt, platform.txt, SHA256SUMS"
  bash -n "$DIR/load.sh"
  exit 0
fi

mkdir -p "$OUT"
arch_of() { docker image inspect --format '{{.Architecture}}' "$1" 2>/dev/null || true; }
for image in "${IMAGES[@]}"; do
  [ "$(arch_of "$image")" = "$ARCH" ] || docker pull --platform "linux/$ARCH" "$image"
  got=$(arch_of "$image")
  [ "$got" = "$ARCH" ] || { echo "airgap-bundle: $image is for '$got', not $ARCH" >&2; exit 1; }
done
for image in "${IMAGES[@]}"; do
  [ "$image" = "${image%@*}" ] || docker tag "$image" "${image%@*}"
done
docker save -o "$DIR/images.tar" "${IMAGES[@]%@*}"
(cd "$DIR" && sha256sum images.tar images.txt digests.txt platform.txt load.sh "agentcanvas-$VERSION.tgz" > SHA256SUMS)
BUNDLE=$NAME-airgap$SUFFIX.tar
tar -C "$STAGE" -cf "$OUT/$BUNDLE" "$NAME"
(cd "$OUT" && sha256sum "$BUNDLE" > "$BUNDLE.sha256")
echo "airgap-bundle: $OUT/$BUNDLE"
