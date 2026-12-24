#!/usr/bin/env bash
# The release train's dry run (ci.yml `release-dry-run`, scripts/ci-local.sh release): every file names one version,
# that version has a CHANGELOG section and release notes, the chart packages and the air-gap bundle can be planned
# (scripts/airgap-bundle.sh --dry-run: no image is pulled), the clients and the command line build and install
# (scripts/build-packages.sh, into a folder that is thrown away), and every workflow passes actionlint (with shellcheck).
set -euo pipefail
cd "$(dirname "$0")/.."
ACTIONLINT_IMAGE=rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667
python3 scripts/release.py check
version=$(python3 scripts/release.py version)
python3 scripts/release.py notes "$version" > /dev/null
scripts/airgap-bundle.sh "$version" --dry-run
scripts/airgap-bundle.sh "$version" --arch arm64 --dry-run
packages=$(mktemp -d); trap 'rm -rf "$packages"' EXIT
scripts/build-packages.sh --out "$packages"
if command -v actionlint >/dev/null 2>&1; then actionlint
elif command -v docker >/dev/null 2>&1; then docker run --rm -v "$PWD:/repo" -w /repo "$ACTIONLINT_IMAGE" -color
else echo "ci-release: neither actionlint nor docker is here: the workflows are not linted" >&2; exit 1; fi
echo "ci-release: release $version can be cut, packaged and bundled; the workflows lint"
