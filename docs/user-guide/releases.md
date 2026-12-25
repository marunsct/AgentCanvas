# Releases and verifying them

A release is a git tag `v<major>.<minor>.<patch>` on `main`. Pushing the tag runs the release workflow
(`.github/workflows/release.yml`), which publishes, from that commit and nothing else:

| What | Where |
|---|---|
| API image (also the sandbox and the egress proxy) | `ghcr.io/marunsct/agentcanvas-api:<version>`, linux/amd64 and linux/arm64 |
| Web image | `ghcr.io/marunsct/agentcanvas-web:<version>`, linux/amd64 and linux/arm64 |
| Helm chart | `oci://ghcr.io/marunsct/charts/agentcanvas`, chart version = the release |
| Air-gap bundle | `agentcanvas-<version>-airgap.tar` (linux/amd64) and `agentcanvas-<version>-airgap-arm64.tar` (linux/arm64) on the GitHub release: every image the chart and compose prod run, the chart, `load.sh`, `SHA256SUMS` |
| Bills of materials | CycloneDX JSON per image, on the GitHub release and attached to each image as a signed attestation |
| Python client, command line, TypeScript client | on the GitHub release: `agentcanvas_client-<version>…` and `agentcanvas_cli-<version>…` (a wheel and a source archive each), `agentcanvas-client-<version>.tgz`; not on PyPI or npm ([Client libraries](clients.md#from-a-release)) |
| Release notes | the GitHub release: the version's CHANGELOG section and its [upgrade notes](upgrade-notes/index.md) |

Every image and the chart are signed with [Sigstore](https://www.sigstore.dev/) keyless signing: the signature names
the workflow and the tag that built it, so no long-lived key can leak. Each image also has SLSA build provenance
(GitHub artifact attestations): which commit, which workflow, which runner; so has each client and command line file.
`SHA256SUMS` on the GitHub release covers every file there. The workflow refuses to publish when the
tag is not the version every file names (`scripts/release.py check --tag`), and builds both images from the same
Dockerfiles CI tests on every pull request. Versions follow [semver](https://semver.org): a minor release may add
settings and migrations; a major one may remove or rename them, and its upgrade notes say how to move.

## Verify a release before you install it

With [cosign](https://docs.sigstore.dev/cosign/system_config/installation/) 2.x and the GitHub CLI:

```bash
V=1.2.3
for image in agentcanvas-api agentcanvas-web; do
  cosign verify ghcr.io/marunsct/$image:$V \
    --certificate-identity-regexp '^https://github.com/marunsct/AgentCanvas/.github/workflows/release.yml@refs/tags/v' \
    --certificate-oidc-issuer https://token.actions.githubusercontent.com
  gh attestation verify oci://ghcr.io/marunsct/$image:$V --repo marunsct/AgentCanvas     # SLSA provenance
  cosign verify-attestation --type cyclonedx ghcr.io/marunsct/$image:$V \
    --certificate-identity-regexp '^https://github.com/marunsct/AgentCanvas/' \
    --certificate-oidc-issuer https://token.actions.githubusercontent.com > /dev/null      # the bill of materials
done
cosign verify ghcr.io/marunsct/charts/agentcanvas:$V \
  --certificate-identity-regexp '^https://github.com/marunsct/AgentCanvas/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

A client or command line file you downloaded:

```bash
sha256sum -c SHA256SUMS --ignore-missing
gh attestation verify agentcanvas_client-1.2.3-py3-none-any.whl --repo marunsct/AgentCanvas
```

A Kubernetes admission policy (Sigstore policy-controller, Kyverno `verifyImages`) can require the same signature on
every pod. Pin what you verified by digest: `image.api.tag: "1.2.3@sha256:…"` in the chart's values, `API_IMAGE=…@sha256:…`
for compose.

## Install without internet access (air-gapped)

On a machine with internet access, download `agentcanvas-<version>-airgap.tar` (for arm64 servers
`agentcanvas-<version>-airgap-arm64.tar`, used in the same way) and `SHA256SUMS` from the GitHub release, verify the images as above, then carry the tar file across.

```bash
sha256sum -c SHA256SUMS --ignore-missing
tar -xf agentcanvas-1.2.3-airgap.tar && cd agentcanvas-1.2.3
sha256sum -c SHA256SUMS                           # every file in the bundle
./load.sh registry.internal.example.com/agentcanvas   # docker load, retag and push each image to your registry
helm install agentcanvas ./agentcanvas-1.2.3.tgz -f my-values.yaml \
  --set image.api.repository=registry.internal.example.com/agentcanvas/agentcanvas-api \
  --set image.web.repository=registry.internal.example.com/agentcanvas/agentcanvas-web \
  --set backup.image=registry.internal.example.com/agentcanvas/postgres:17-alpine
```

`load.sh` without a registry only loads the images into the local Docker, for compose prod on that host
(`API_IMAGE`, `WEB_IMAGE` and `POSTGRES_IMAGE` as it prints them), and refuses when the bundle is for the other
architecture. A cluster with nodes of both takes both bundles: load the arm64 one with `TAG_SUFFIX=-arm64
./load.sh <registry>`, so its tags do not replace the others, and join each pair under one tag with `docker buildx
imagetools create -t <image>:<version> <image>:<version> <image>:<version>-arm64`. The bundle holds the API and web images (the API
image is also the sandbox's and the egress proxy's), the Postgres image compose prod runs the one the backup
CronJob runs, and the optional pooler's (`pooler.image`). Model providers are not in it: an air-gapped server uses a model server inside your network (Ollama,
vLLM, an OpenAI-compatible gateway; see [Models](models.md)).

## Upgrade

Read the [upgrade notes](upgrade-notes/index.md) of every release between yours and the new one, take a backup
([Operations](operations.md#retention-restore-and-disaster-recovery)), then upgrade as
[Deploy and operate](deploy.md) describes. Which releases get fixes, and for how long, is the
[support policy](support-policy.md).

## Cutting a release (maintainers)

```bash
scripts/release.py cut 1.2.3 --title "What it is about"   # every version, CHANGELOG, a stub of the upgrade notes
# write the upgrade notes, then:
make schema && (cd apps/web && pnpm gen)
git commit -am "Release v1.2.3" && git tag -s v1.2.3 -m v1.2.3 && git push origin main v1.2.3
```

`scripts/release.py check` runs in CI on every pull request (every file names one version) and the release
workflow's dry run builds the images, the chart and the clients (`scripts/build-packages.sh`) without publishing (Actions › release › Run workflow, `dry_run`).
The workflow needs the repository's Actions to have `packages: write` and `id-token: write` (it asks for them itself)
and the GHCR packages to be public once the first release is out.
