#!/usr/bin/env bash
# Known vulnerabilities in every dependency tree that ships: the API's production dependencies (uv.lock), each agent
# framework environment the API image can include (apps/api/framework-locks), the Mastra runtime's and the sandbox connectors' npm trees and the
# web app's production dependencies. Dev tools never ship and are not audited. Run by `scripts/ci-local.sh audit`
# and the GitHub workflow's `audit` job. Every tree is checked, then the script fails if any one had a finding.
set -uo pipefail
cd "$(dirname "$0")/.."
PIP_AUDIT=pip-audit==2.10.1
# Advisories accepted, each with the reason; recheck when the package moves.
#   chromadb (in CrewAI's environment, for CrewAI's memory; no fixed release): PYSEC-2026-311, -3813, -3814 and -3815
#   are in chromadb's HTTP server and its RBAC provider. CrewAI uses chromadb embedded, in the worker process; no
#   chromadb server runs anywhere in AgentCanvas.
#   orjson (the API: langgraph-checkpoint-postgres, langgraph-sdk and langsmith require it; CrewAI's environment):
#   PYSEC-2026-4403, -4404, -4405 and -4406 have no fixed release (3.13.0 is the newest, and affected). Waiting for
#   orjson's fix; take it, and remove these four, as soon as it is out. Looked at 2026-12-21.
#   pillow (the API, for OCR; CrewAI's and LlamaIndex's environments): CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9, published
#   2026-12-22) has no fixed release (13.0.0 is the newest, and affected). It is an integer division in ImageMath
#   expressions that can crash the process; AgentCanvas opens images (Image, ImageSequence) and never evaluates an
#   ImageMath expression. Take the fix, and remove this, as soon as it is out. Looked at 2026-12-22.
IGNORE=(--ignore-vuln PYSEC-2026-311 --ignore-vuln PYSEC-2026-3813 --ignore-vuln PYSEC-2026-3814
        --ignore-vuln PYSEC-2026-3815
        --ignore-vuln PYSEC-2026-4403 --ignore-vuln PYSEC-2026-4404 --ignore-vuln PYSEC-2026-4405
        --ignore-vuln PYSEC-2026-4406
        --ignore-vuln CVE-2026-137940 --ignore-vuln GHSA-rr9w-vmjp-9cg9)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
failed=()

echo "== API (uv.lock, production dependencies, and the cloud KMS clients and model providers the image installs)"
( cd apps/api && uv export --frozen --no-dev --all-extras --no-emit-project --no-hashes -q -o "$tmp/api.txt" ) \
  && uvx "$PIP_AUDIT" -r "$tmp/api.txt" --disable-pip --no-deps "${IGNORE[@]}" || failed+=(api)
for lock in apps/api/framework-locks/*.txt; do
  case $lock in *.overrides.txt) continue ;; esac
  name=$(basename "$lock" .txt)
  echo "== $name environment ($lock)"
  uvx "$PIP_AUDIT" -r "$lock" --disable-pip --require-hashes "${IGNORE[@]}" || failed+=("$name")
done
echo "== Mastra runtime (npm, production dependencies)"
( cd apps/api/agentcanvas/adapters/mastra && npm audit --omit=dev --audit-level moderate ) || failed+=(mastra)
echo "== sandbox connectors (npm, production dependencies: the browser tool the image installs with WITH_BROWSER)"
( cd apps/api/agentcanvas/sandbox/connectors && npm audit --omit=dev --audit-level moderate ) || failed+=(connectors)
echo "== web app (pnpm, production dependencies)"
( cd apps/web && pnpm audit --prod --audit-level moderate ) || failed+=(web)

if [ ${#failed[@]} -gt 0 ]; then echo "audit: known vulnerabilities in: ${failed[*]}" >&2; exit 1; fi
echo "audit: no known vulnerabilities"
