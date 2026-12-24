#!/usr/bin/env bash
# The Python client, the command line and the TypeScript client as files to install (release.yml attaches them to the
# GitHub release; docs/user-guide/clients.md#from-a-release). Publishes nothing: no registry is written to.
#
#   scripts/build-packages.sh [--out DIR]      # default: dist/packages
#
# A wheel and a source archive per Python package, and the npm package, all of the version scripts/release.py names.
# Each is then installed outside the checkout and asked for its version. Needs uv, npm, and the web app's packages
# (`cd apps/web && pnpm install`): its TypeScript, from its lock file, builds the TypeScript client.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
OUT="$ROOT/dist/packages"
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=$2; shift ;;
    *) echo "usage: scripts/build-packages.sh [--out DIR]" >&2; exit 2 ;;
  esac
  shift
done
VERSION=$(python3 scripts/release.py version)
BIN="$ROOT/apps/web/node_modules/.bin"
[ -x "$BIN/tsc" ] || { echo "build-packages: no TypeScript: run pnpm install in apps/web first" >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$OUT" "$work/out"
OUT=$(cd "$OUT" && pwd)
# the same commit gives the same files: archives take their times from it
SOURCE_DATE_EPOCH=$(git log -1 --format=%ct)
export SOURCE_DATE_EPOCH npm_config_cache="$work/npm" npm_config_update_notifier=false

# copies of what git has: nothing left lying in a folder is packed, and the build writes nothing into the checkout
git ls-files -z packages/client-python packages/cli packages/client-ts | tar --null -T - -cf - | tar -xf - -C "$work"
for package in client-python cli client-ts; do cp LICENSE "$work/packages/$package/"; done  # each file says its terms
for package in client-python cli; do
  uv build --quiet --no-sources --require-hashes --build-constraints "$ROOT/scripts/package-build-requirements.txt" \
    --out-dir "$work/out" "$work/packages/$package"
done
(cd "$work/packages/client-ts" && PATH="$BIN:$PATH" npm pack --silent --pack-destination "$work/out" >/dev/null)

files=(
  "agentcanvas_client-$VERSION-py3-none-any.whl" "agentcanvas_client-$VERSION.tar.gz"
  "agentcanvas_cli-$VERSION-py3-none-any.whl" "agentcanvas_cli-$VERSION.tar.gz"
  "agentcanvas-client-$VERSION.tgz"
)
for file in "${files[@]}"; do
  [ -s "$work/out/$file" ] || { echo "build-packages: $file was not built" >&2; ls "$work/out" >&2; exit 1; }
done

# as a reader installs them (the guide's commands), from the files alone
uv venv --quiet --no-project "$work/venv"
uv pip install --quiet --python "$work/venv/bin/python" "$work/out/${files[0]}" "$work/out/${files[2]}"
said=$("$work/venv/bin/agentcanvas" --version)
[[ $said == *"$VERSION"* ]] || { echo "build-packages: the installed command line says $said, not $VERSION" >&2; exit 1; }
mkdir "$work/project"
(cd "$work/project" && echo '{"private": true, "type": "module"}' > package.json &&
  npm install --offline --silent --no-audit --no-fund "$work/out/${files[4]}" &&
  node -e 'import("@agentcanvas/client").then((m) => { if (m.VERSION !== process.argv[1]) throw new Error(m.VERSION) })' "$VERSION")

for file in "${files[@]}"; do install -m 644 "$work/out/$file" "$OUT/$file"; done
echo "build-packages: ${#files[@]} files of $VERSION in $OUT"
