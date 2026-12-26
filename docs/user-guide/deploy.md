# Deploy and operate

This page is for whoever runs AgentCanvas for a team. To try it on one computer, use the one-command Docker setup
in [Run AgentCanvas on your computer](run-locally.md#run-everything-in-docker). The detail behind this page (what
the images and the chart contain, metrics, retention, restore, and a runbook for each alert) is in the
[Operations reference](operations.md).

## What runs

| Component | Notes |
|---|---|
| **web** | nginx serving the web app and forwarding `/api/` to the API. Sends a strict Content-Security-Policy and rate-limits public calls. |
| **api** | The FastAPI control plane and run engine. Stateless: run two or more replicas. Runs survive restarts and are handed to another replica on shutdown. |
| **Postgres 16 + pgvector** | Everything: workflows, runs, checkpoints, memory, audit log. |
| **workspaces volume** | One git repository per project, shared by the API replicas. |
| Identity provider | Any OpenID Connect provider, for sign-in. |

## Option 1: Docker Compose on one host

```bash
TAG=$(git rev-parse --short HEAD)               # or the release version: a tag per build, so a rollback has one to go back to
docker build -f infra/Dockerfile.api --build-arg FRAMEWORKS=all --build-arg WITH_MASTRA=true \
  --build-arg GIT_SHA=$(git rev-parse HEAD) -t agentcanvas-api:$TAG apps/api
docker build -f infra/Dockerfile.web --build-arg GIT_SHA=$(git rev-parse HEAD) -t agentcanvas-web:$TAG .
cp infra/.env.prod.example infra/.env.prod      # fill it in (never commit it); set API_IMAGE=agentcanvas-api:$TAG
                                                # and WEB_IMAGE=agentcanvas-web:$TAG in it
docker compose -f infra/compose.prod.yml --env-file infra/.env.prod up -d --wait
```

This starts Postgres, a one-shot migration, two API replicas and the web server on port 8080 (`WEB_PORT`) of
`127.0.0.1`: it speaks plain HTTP, so put a TLS-terminating proxy in front on the same host (or set `WEB_BIND=0.0.0.0`
when the proxy runs elsewhere and the port is firewalled) and keep response buffering **off** for `/api/` (runs stream
Server-Sent Events). Have the proxy speak HTTP/2 to browsers (Caddy, Traefik and cloud load balancers do by default;
nginx needs `http2 on;` next to `listen 443 ssl;`): over HTTP/1.1 a browser opens at most six connections to a site
for all its tabs, and each open editor, run or Copilot answer holds one, so with several tabs open other requests
wait. The API containers run with a read-only root (writable: the workspaces volume, `/tmp` and the
app user's home, both in memory), no capabilities and a 2 GB memory limit (`API_MEM_LIMIT`); `API_READ_ONLY=false`
turns the read-only root off should a framework need to write elsewhere. The web container is read-only too (only
`/tmp` and nginx's site file are in memory), drops every capability and has a 256 MB limit (`WEB_MEM_LIMIT`); Postgres
runs with `no-new-privileges` and a 2 GB limit (`POSTGRES_MEM_LIMIT`).

**The proxy in front and `TRUSTED_PROXIES`.** A TLS-terminating proxy on the same host reaches nginx through Docker's
`front` network, so nginx sees every request as coming from that network's gateway, `10.250.251.1` (the first address
of `FRONT_SUBNET`). Only an address in `TRUSTED_PROXIES` is believed when it says who the client is
(`X-Forwarded-For`) and whether they used https (`X-Forwarded-Proto`), so the compose file sets it to
`10.250.251.1/32`. Without that, all clients would share one rate-limit bucket, the audit log and organisations'
allowed networks would see the gateway, and no HSTS header would be sent. Set `TRUSTED_PROXIES` in `infra/.env.prod`
when you change `FRONT_SUBNET` (use its first address) or when the proxy runs on another machine
(`WEB_BIND=0.0.0.0`: use that machine's address). Have the proxy send `X-Forwarded-For` and `X-Forwarded-Proto`; check
Settings › You › About or the audit log shows your own address, not `10.250.251.1`. `SECURITY_CONTACT` and
`SECURITY_POLICY` (see below) go in the same file. Also set `AGENTCANVAS_PUBLIC_URL` there: production needs it for
OAuth sign-in to deployments' endpoints.

**Which frameworks the image runs.** Like the Docker app, these commands build every framework into the API image
(about 4.5 GB instead of 1.1 GB), so workflows designed for CrewAI, Google ADK, Pydantic AI, Agno, the Microsoft Agent
Framework, Strands, LlamaIndex or Mastra run on this server too. For a smaller image, list only the ones you use,
for example `--build-arg FRAMEWORKS="crewai google_adk" --build-arg WITH_MASTRA=false`, or `FRAMEWORKS=none` (and
`WITH_MASTRA=false`) for LangGraph and the OpenAI Agents SDK only, which every image has. A workflow whose framework is
missing can still be designed and exported, but its runs stop with *… is not installed on this server*, and the
workflow's **Framework** setting marks it *not set up*. The ids are in [Choosing a framework](frameworks.md).

**Cloud KMS clients.** The API image includes the AWS KMS (`boto3`) and Google Cloud KMS (`google-cloud-kms`) clients,
so a master key in `AGENTCANVAS_KMS_KEY=aws:…` or `gcp:…` works with every image. A server that keeps its master key
in a file can leave them out (about 60 MB) with `--build-arg KMS=""`, or keep one with `--build-arg KMS=aws`. A server
whose master key needs a client it does not have stops at startup with a message naming the setting and what to
install. Installed from source, add the one you use: `uv sync --extra kms-aws` or `uv sync --extra kms-gcp`.

**Cloud model providers.** The API image also includes the integrations for models in your own cloud account: AWS
Bedrock (`langchain-aws`, about 60 MB) and Claude on Google Vertex AI (`langchain-google-vertexai`, about 105 MB);
Gemini on Vertex AI needs neither. A server that uses neither can leave them out with `--build-arg MODELS=""`, or keep
one with `--build-arg MODELS=aws`. Without its integration, a model block of that provider gets the editor warning
`W011` and its runs stop with a message naming the package. Installed from source: `uv sync --extra models-aws` or
`uv sync --extra models-gcp`. How the models find their credentials and region: [Models in your own cloud
account](models.md#models-in-your-own-cloud-account).

**Database connections.** Each API replica opens up to `AGENTCANVAS_DB_POOL_SIZE` + `AGENTCANVAS_DB_MAX_OVERFLOW` +
`AGENTCANVAS_PERSISTENCE_POOL_SIZE` connections (10 + 20 + 20 = 50 by default), and two that listen for notices. Postgres's `max_connections` must be
at least `API_REPLICAS × 52 + 10` (the 10 for migrations, `psql` and backups). The compose file starts Postgres with
`max_connections=200` (`POSTGRES_MAX_CONNECTIONS`), enough for three replicas; for more, raise it or lower the pools
in `infra/.env.prod`. A managed Postgres needs the same sum; for PgBouncer see
[Sizing](sizing.md#a-connection-pooler).

**Which file is read.** The API containers (and the migration) read every setting in `infra/.env.prod`, so any
setting on this page (retention, model prices, provider keys, `AGENTCANVAS_PUBLIC_URL`, `OTEL_*`, `LANGSMITH_*`,
`AGENTCANVAS_MATURA_*`...) goes in that file; the compose file's own values win where both set one. The name is
fixed: `--env-file` only fills in the compose file's `${...}` values, so a file of another name is not read by the
API. The sandbox and egress containers do not read it (they get only their own token or secret, and the egress proxy
`AGENTCANVAS_EGRESS_ALLOW_PRIVATE`).

## Option 2: Kubernetes with Helm

On AWS, Google Cloud or Azure, the Terraform in `infra/terraform` builds the managed database, bucket, key and
cloud identity and installs the chart for you: [Reference architectures](reference-architectures.md).

The chart is in `infra/helm/agentcanvas`, and each tagged release publishes it to
`oci://ghcr.io/marunsct/charts/agentcanvas` with its images (`ghcr.io/marunsct/agentcanvas-api` and `-web`, for
linux/amd64 and linux/arm64), all signed, with build provenance and a bill of materials
([Releases](releases.md) says how to verify them, and how to install without internet access). The chart's image
defaults are those released images:

```bash
helm install agentcanvas oci://ghcr.io/marunsct/charts/agentcanvas --version 1.2.3 -f my-values.yaml
```

To run a commit that is not released, or your own changes, build both images and push them to a registry your
cluster can pull from:

```bash
REGISTRY=registry.example.com/acme   # yours
TAG=$(git rev-parse --short HEAD)
docker build -f infra/Dockerfile.api --build-arg FRAMEWORKS=all --build-arg WITH_MASTRA=true \
  --build-arg GIT_SHA=$(git rev-parse HEAD) -t $REGISTRY/agentcanvas-api:$TAG apps/api
docker build -f infra/Dockerfile.web --build-arg GIT_SHA=$(git rev-parse HEAD) -t $REGISTRY/agentcanvas-web:$TAG .
docker push $REGISTRY/agentcanvas-api:$TAG && docker push $REGISTRY/agentcanvas-web:$TAG
```

**Network isolation needs a CNI that enforces NetworkPolicy.** The sandbox pods have no route out and none in but
from the API only because of the chart's NetworkPolicies (`networkPolicy.enabled`, on by default). Calico, Cilium,
Antrea and the managed engines (GKE Dataplane V2, the EKS VPC CNI network policy agent, AKS with Azure, Calico or Cilium
policy) enforce them; a cluster whose CNI does not (plain flannel, a default kind or minikube) accepts the objects and
ignores them, and workspace code could then reach the API, the database and the internet. After installing, check
that a sandbox pod cannot connect out; this must fail:

```bash
kubectl exec deploy/agentcanvas-agentcanvas-sandbox -- python -c "import socket; socket.create_connection(('1.1.1.1', 80), 3)"
```

(The deployment is named `<release>-agentcanvas-sandbox`; `helm install` prints this check too.) The chart does not
set `AGENTCANVAS_REFUSE_CLIENTS` (compose does, for the network the API shares with the sandbox): pod addresses are not
known in advance, so the NetworkPolicy is the one barrier; if your sandbox pods run in a known range, add it with
`config.extraEnv.AGENTCANVAS_REFUSE_CLIENTS: '["10.1.2.0/24"]'` as a second barrier.

Create the Secret the API reads its keys from. Every key becomes an environment variable of the API and the
migration Job; the sandbox and egress pods get only their own key.

| Key | Required | Value |
|---|---|---|
| `DATABASE_URL` | yes | `postgresql://<role>:<password>@<host>:5432/agentcanvas` |
| `AGENTCANVAS_SECRET_KEY` | yes | 64+ random characters (`openssl rand -hex 32`) |
| `LANGGRAPH_AES_KEY` | yes | 16, 24 or 32 characters: encrypts conversation checkpoints (`openssl rand -hex 16`) |
| `AGENTCANVAS_SANDBOX_TOKEN` | with `sandbox.enabled` (default) | 32+ random characters |
| `AGENTCANVAS_EGRESS_SECRET` | with `sandbox.egress.enabled` (default) | 32+ random characters |
| `MIGRATE_DATABASE_URL`, `APP_DB_USER`, `APP_DB_PASSWORD` | for row-level security | the owner's URL for migrations, and the ordinary role the migration Job creates for the API. Put them in a second Secret named in `secrets.migrateExistingSecret`: only the migration Job mounts it, so the API pods never hold the owner's password (as in compose prod). Left in the main Secret, the API pods get them too |
| `AGENTCANVAS_KMS_KEY`, provider keys (`ANTHROPIC_API_KEY`...), `LANGSMITH_API_KEY`, `AGENTCANVAS_MATURA_CLIENT_SECRET`, `AGENTCANVAS_MATURA_WEBHOOK_SECRET` | no | see the settings below |

```bash
kubectl create secret generic agentcanvas-secrets \
  --from-literal=DATABASE_URL=postgresql://… \
  --from-literal=AGENTCANVAS_SECRET_KEY=$(openssl rand -hex 32) \
  --from-literal=LANGGRAPH_AES_KEY=$(openssl rand -hex 16) \
  --from-literal=AGENTCANVAS_SANDBOX_TOKEN=$(openssl rand -hex 32) \
  --from-literal=AGENTCANVAS_EGRESS_SECRET=$(openssl rand -hex 32)
helm install agentcanvas infra/helm/agentcanvas -f my-values.yaml \
  --set image.api.repository=$REGISTRY/agentcanvas-api --set image.api.tag=$TAG \
  --set image.web.repository=$REGISTRY/agentcanvas-web --set image.web.tag=$TAG
```

`my-values.yaml` names the Secret (`secrets.existingSecret`) and sets `config.oidc.*`; `values.yaml` in the chart
lists everything else. The chart refuses to render without the image repositories, the Secret's name or the OIDC
issuer and audience, and `helm install` / `helm upgrade` fail when the Secret lacks a required key. Migrations run as
a Helm hook Job before the API starts; it fails after `migrations.activeDeadlineSeconds` (600) and retries
`migrations.backoffLimit` (2) times, so for a large database raise the first and give `helm upgrade` a `--timeout`
above it (the commands below use `--timeout 15m`).

The chart carries a schema (`values.schema.json`): a misspelt or misplaced key (`api.replica`, `backup.enabeld`) or a
value of the wrong kind fails `helm install`, `helm upgrade` and `helm template` with its name, instead of being
ignored. After every install and upgrade, run the preflight in the cluster:

```bash
helm test agentcanvas --logs
```

It starts a pod with the API's image, settings and Secret and runs `python -m agentcanvas.doctor`: the settings
(refused combinations, misspelt `AGENTCANVAS_*` names), the database (reachable, migrated), the workspaces volume
(writable), the sandbox service and its token, the egress proxy, the identity provider and the mail server. The test
fails when any check fails; `--logs` prints the table. It changes nothing. `tests.doctor.enabled: false` leaves the
test pod out (and the sandbox's NetworkPolicy then admits only the API pods).

**A cloud identity instead of keys.** AWS Bedrock and Google Vertex AI models (and a KMS master key) can use the API
pods' own cloud identity, so no access key is stored anywhere. Set `api.serviceAccount.create: true` and give the
service account the annotation of your cloud: `eks.amazonaws.com/role-arn: arn:aws:iam::<account>:role/<role>` for
AWS IRSA, or `iam.gke.io/gcp-service-account: <name>@<project>.iam.gserviceaccount.com` for GKE Workload Identity
(and bind the Google service account to it). For EKS Pod Identity, associate the role with the service account's
name (`<release>-agentcanvas-api`, or yours in `api.serviceAccount.name`). To use a service account you manage,
set only `api.serviceAccount.name`. The pods still mount no Kubernetes API token. Set the default region beside it
(`AWS_REGION`, `GOOGLE_CLOUD_LOCATION` and `GOOGLE_CLOUD_PROJECT` in the Secret) if model blocks do not name one.
Every project on the server can use this identity: grant it only the models you want offered. See [Models in your
own cloud account](models.md#models-in-your-own-cloud-account).

Kubernetes puts no limit on the processes a pod starts unless the kubelet's `podPidsLimit` is set (the compose files
set `pids_limit` on the sandbox containers). Each sandbox call's code may start about 256 processes or threads, so a
fork loop stops there; still set `podPidsLimit` (e.g. 1024) on the nodes the sandbox pods run on
(`sandbox.nodeSelector`), so that no pod can use up a node's process table.

## Essential settings

Every setting, with its default, is listed in [Server settings](server-settings.md); these are the ones to decide first.

| Setting | Purpose |
|---|---|
| `DATABASE_URL` | `postgresql://user:pass@host:5432/agentcanvas` |
| `AGENTCANVAS_SECRET_KEY` | 64+ random characters. Production, and any server with sign-in (OpenID Connect or Matura), refuses the development default. |
| `AGENTCANVAS_ENV` | `prod` (default in compose prod and Helm), `staging` or `dev` |
| `AGENTCANVAS_PROFILE` (Helm: `config.profile`) | `enterprise`: the server and its workers refuse to start unless their security settings are strict, and list every one that is not ([The enterprise profile](security.md#the-enterprise-profile)). Empty (the default): no profile |
| `AGENTCANVAS_EDITION` (Helm: `config.edition`) | `dev` (the default): one company's own server. Builders may let a step reach its private network (**Allow private network** on a web API tool or a remote agent, app connectors at internal addresses), from the API's own network; never a link-local or cloud metadata address. `hosted`: a server shared by organisations that do not trust each other. Every outbound connection (models, tools, remote agents, app connectors, knowledge, trace export) goes to public addresses only, whatever a step allows: the editor flags steps that run code in the server process (E041) or allow private networks (E043). Set `hosted` for any server whose organisations must be kept from your internal network; to keep only business connectors (an organisation's own among them) to public addresses, set `AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE=false`. |
| `LANGGRAPH_AES_KEY` | 16, 24 or 32 characters (32 for AES-256: `openssl rand -hex 16`): encrypts conversation checkpoints at rest |
| `AGENTCANVAS_KMS_KEY` | Master key for project secrets: `file:<path>`, `aws:<key ARN>`, `gcp:<key name>`, `azure:https://<vault>.vault.azure.net/keys/<name>` or `vault:<transit mount>/<key>`. The API needs `kms:Encrypt` and `kms:Decrypt` on an AWS key (credentials from the environment: an instance or pod role), the Cloud KMS CryptoKey Encrypter/Decrypter role on a Google key (Application Default Credentials, such as Workload Identity), the Key Vault Crypto User role (wrap key, unwrap key) on an Azure key (see **Azure Key Vault and Vault Transit** below), or `update` on `<mount>/encrypt/<key>` and `<mount>/decrypt/<key>` in Vault |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`, `MISTRAL_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `XAI_API_KEY`, `AZURE_OPENAI_API_KEY` | Model provider keys for the whole server; a project secret of the same name takes precedence ([Models and API keys](models.md)) |
| `AGENTCANVAS_LOCAL_MODELS_HOST` | Host that local model servers (Ollama, LM Studio, vLLM, llama.cpp) are reached on when their address isn't set, e.g. `host.docker.internal` or a GPU machine's name |
| `AGENTCANVAS_MODEL_PRICES` | Prices for models whose list price the catalog does not carry (it prices the Claude and OpenAI models), so costs, cost budgets and alerts count them: JSON, USD per million tokens, e.g. `{"openai:gpt-5.5": [5, 30]}`, or `[in, out, cache read, cache write]` to price prompt caching too (without them, cached input is charged as ordinary input). A model not in the catalog or a malformed value stops the server from starting |
| `AGENTCANVAS_SCRIPT_EXECUTION` | Where workspace code runs: `remote` (default in the production compose file and Helm chart: the sandbox service, below), `subprocess` (limits only, not isolation), `docker`, `langsmith`, `inprocess`. A staging or production server refuses `inprocess` and `subprocess`, which run the code as the API's own user |
| `AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS` | `true` lets a staging or production server run workspace code in `inprocess` or `subprocess` mode anyway, when only people you trust edit workspaces. With `inprocess` it also allows the **Agent from another framework** block, which runs workspace code inside the API itself; every other server refuses it (E041) |
| `AGENTCANVAS_SANDBOX_URL`, `AGENTCANVAS_SANDBOX_TOKEN` | With `remote`: where the sandbox service is, and the secret (32+ random characters) the API presents to it. The compose file and chart set the URL; you provide the token |
| `SANDBOX_REPLICAS` (compose), `sandbox.replicas` (Helm) | How many sandbox containers run (4 by default). Each runs one call at a time and, after it, stops anything the code left running and removes what it wrote (`AGENTCANVAS_SANDBOX_SWEEP=1`), so code of different projects never shares a container at the same moment; more replicas, more calls at once. In Kubernetes, `sandbox.autoscaling` scales them ([below](#scaling-the-sandbox-in-kubernetes)) |
| `AGENTCANVAS_EGRESS_PROXY`, `AGENTCANVAS_EGRESS_SECRET` | The egress proxy the sandbox reaches the hosts of a project's `sandbox.json` through (`egress:3128` in the compose files, the `-egress` Service in the chart), and the secret (32+ random characters) it checks each call's list with. You provide the secret; with `docker` and no proxy set, the API starts an `agentcanvas-egress` container itself. `AGENTCANVAS_EGRESS_PROXY_RESOLVE=true` (set by the chart) hands the sandbox the proxy's address instead of its name, so the sandbox pods need no DNS |
| `AGENTCANVAS_ALLOW_LOCAL_MCP`, `AGENTCANVAS_SANDBOX_MCP` | Local (stdio) app connectors: `ALLOW_LOCAL_MCP=true` lets builders use them, and `SANDBOX_MCP=true` runs them in the sandbox instead of on the API server ([below](#local-app-connectors-in-the-sandbox)). Both default to `false`. The hosted edition runs them only in the sandbox |
| `AGENTCANVAS_CORS_ORIGINS` | The web app's origin, as a JSON list |
| `AGENTCANVAS_AUDIT_SINK_URL`, `AGENTCANVAS_AUDIT_SINK_SECRET` | Optional: where security events are also POSTed as signed CloudEvents, and the secret that signs them ([Security events](#security-events-and-audit-forwarding)) |
| `AGENTCANVAS_AUDIT_SPLUNK_HEC_URL`, `AGENTCANVAS_AUDIT_SPLUNK_HEC_TOKEN` | Optional: Splunk's HTTP Event Collector, which also receives security events, and its token ([Security events](#security-events-and-audit-forwarding)) |
| `AGENTCANVAS_AUDIT_FORWARD_ALL` | `true` forwards every audit entry, not only security events (default `false`) |
| `AGENTCANVAS_AUDIT_SYSLOG_ADDRESS`, `AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT`, `AGENTCANVAS_AUDIT_DATADOG_API_KEY`, `AGENTCANVAS_AUDIT_S3_BUCKET` | Optional: a syslog receiver (CEF or JSON over TLS), Microsoft Sentinel, Datadog Logs or an S3 bucket, which also receive security events; each has more settings ([Security events](#security-events-and-audit-forwarding)) |
| `AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET`, `AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY` | Optional: an Object Lock bucket for signed hourly checkpoints of each organisation's audit chain, and the key that signs them ([Tamper-evident checkpoints](#tamper-evident-checkpoints)) |
| `AGENTCANVAS_PUBLIC_URL` | Where people reach the web app, e.g. `https://canvas.example.com`. Signing in to app connectors ([App connectors](agents-and-connectors.md#sign-in-per-person)) returns the browser to `<this>/oauth/callback`, and servers that support Client ID Metadata Documents fetch ours from `<this>/api/v1/oauth/client-metadata.json` (it must be https and public for that). Unset: the first CORS origin, which is right for the development server only |
| `AGENTCANVAS_RETENTION_DAYS` | Delete conversations idle this long (default 90; 0 keeps them). Files people attached to runs go when no conversation has used them for as long |
| `AGENTCANVAS_MAX_UPLOAD_MB`, `AGENTCANVAS_MAX_PROJECT_FILES_MB` | The largest file a person may attach to a run (default 10, at most 20: the web server accepts 20 MB bodies) and the most attached files a project keeps (default 1024; 0 = no limit) |
| `AGENTCANVAS_RATE_LIMIT_PER_DEPLOYMENT` / `_PER_WEBHOOK` / `_PER_PROJECT` / `_PER_SHARE_CLIENT` | Public API requests per minute (120 / 120 / 600 / 30 per share-link visitor address). An organisation's admin may set lower ones for the organisation ([Settings](settings.md#what-an-organisation-may-override)) |
| `TRUSTED_PROXIES` (web) | The address ranges (space-separated) of a load balancer or ingress in front of the web container, e.g. `10.0.0.0/8`. Only a client address it forwards is believed, for rate limits, the audit log and organisations' allowed networks. Default `127.0.0.1/32` (nothing in front). In Helm: `web.trustedProxies`, by default every RFC 1918 range (`10.0.0.0/8 172.16.0.0/12 192.168.0.0/16`); narrow it to your ingress controller's pod range. |
| `SECURITY_CONTACT`, `SECURITY_POLICY` (web) | What `/.well-known/security.txt` (RFC 9116) names as the place to report a vulnerability (an `https:`, `mailto:` or `tel:` address) and the disclosure policy (an `https:` page). Default: AgentCanvas's private advisory form and security policy on GitHub; set your own security team's. Anything but a plain address stops the web container from starting. In Helm: `web.securityContact`, `web.securityPolicy`. |

### Local app connectors in the sandbox

Local app connectors (Playwright's browser, the filesystem, git, Slack's `npx` server…) start a program and talk to
it over its input and output. On a production server, run them in the sandbox, never on the API server:

```bash
AGENTCANVAS_ALLOW_LOCAL_MCP=true
AGENTCANVAS_SANDBOX_MCP=true   # needs AGENTCANVAS_SCRIPT_EXECUTION=remote (the default here) or docker
```

- **`remote`** (compose, Helm): the API opens a WebSocket to the sandbox service (`/mcp`, with the sandbox token),
  which starts the program with the connector's own environment and relays its input and output for as long as
  the connection lasts. A connector takes a sandbox for its whole life, as a script call does for its own, so plan
  replicas for both: with the defaults, a run's connector holds one until the run ends. `AGENTCANVAS_SANDBOX_MCP_URL`
  sends connectors to a sandbox service of their own (for example one running the browser image below), and
  `AGENTCANVAS_SANDBOX_URL` keeps serving scripts.
- **`docker`**: each connector gets a container of its own (`ac-mcp-…`, label `agentcanvas.mcp=1`) from
  `AGENTCANVAS_SANDBOX_MCP_IMAGE` (default: `AGENTCANVAS_SANDBOX_IMAGE`), as nobody, read-only with a 512 MB `/tmp`,
  no capabilities, one CPU, at most 512 processes, `--init`, and no network or only the egress network. Its
  environment goes in a file readable only by the API's user, removed once the container exists.
- Either way the program reaches only the hosts of its project's `sandbox.json` egress list, through the egress
  proxy (a relay inside the sandbox adds the signed list, so browsers that send no proxy password work too), and is
  stopped when it uses more memory than `mcp.memory_mb`, after `mcp.idle_s` without a call, after `mcp.lifetime_s`
  in any case, or when its run ends ([Sandbox](workspace.md#sandbox)).
- `AGENTCANVAS_SANDBOX_MCP_SESSIONS` (default 8) caps the connector sandboxes one API server runs at once; past
  it the least recently used idle one is stopped, or the run fails with "8 app connector sandboxes are in use".
- The image needs Python 3 (which starts the program) and the program itself. Programs are not downloaded at run
  time unless the egress list allows the registry (`registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org`);
  the browser image below comes with the gallery's sandbox connectors.
- The hosted edition allows only the gallery's connectors marked to run in the sandbox (E046), and checks it again
  before every run. With `AGENTCANVAS_EDITION=hosted` and `SANDBOX_MCP` off, no local connector runs at all: the
  hosted edition never starts one on the API server.

**The browser image.** Build the API image with `--build-arg WITH_BROWSER=true` and run the sandbox from it; the API
itself keeps the plain image:

```bash
docker build -f infra/Dockerfile.api --build-arg FRAMEWORKS=all --build-arg WITH_MASTRA=true \
  --build-arg WITH_BROWSER=true -t agentcanvas-api:browser apps/api
```

- It adds Node.js, the gallery's connectors that run in the sandbox (**Browser (Playwright)**, **Sequential
  thinking**, at the gallery's versions, installed from `agentcanvas/sandbox/connectors/package-lock.json`) and
  Chromium with its system libraries: about 950 MB more on disk (about 370 MB to download): Chromium, Node.js and
  the connectors 595 MB, Chromium's libraries and fonts 350 MB.
- Compose: `SANDBOX_IMAGE=agentcanvas-api:browser`. Helm: `sandbox.image`. Docker mode:
  `AGENTCANVAS_SANDBOX_MCP_IMAGE=agentcanvas-api:browser`.
- In it, `npx @playwright/mcp@0.0.83 …` starts the installed copy, offline; Playwright MCP uses that Chromium and
  writes its snapshots under `/tmp`. Chromium runs without its own sandbox (the container is the sandbox) and with
  the connector's memory limit: give a browser `"mcp": {"memory_mb": 1024}` or more in `sandbox.json`, and the
  sandbox pods or containers that much on top of what scripts need (the compose file gives them 2 GB).
- To offer another connector in the hosted edition, add it to that `package.json` (and its lockfile) at the
  gallery's exact version and mark the gallery entry `sandboxable`; a test checks the two agree.

## Sign-in

1. In your identity provider, create a **public** client (authorization code + PKCE) with redirect URI
   `https://<your app>/auth/callback`, and enable refresh tokens (`offline_access`).
2. Make the access token's audience the API's (e.g. `agentcanvas-api`).
3. Set `AGENTCANVAS_AUTH_MODE=oidc`, `AGENTCANVAS_OIDC_ISSUER`, `AGENTCANVAS_OIDC_AUDIENCE`,
   `AGENTCANVAS_OIDC_CLIENT_ID`, and `AGENTCANVAS_BOOTSTRAP_ADMIN_EMAILS` for the first admins.

The API checks every token against the provider's keys. `AGENTCANVAS_AUTH_MODE=dev` (no sign-in) is refused in
`staging` and `prod`.

The first admins, and everyone you invite, are matched by a **verified** email in the access token (the
`AGENTCANVAS_OIDC_EMAIL_CLAIM` claim, `email` by default, with `email_verified: true`). A provider that never sends
`email_verified` (Entra ID) needs `AGENTCANVAS_OIDC_TRUST_EMAIL=true`. Without it the sign-in is refused with a
message that says so, and the server logs `oidc.email_unverified`; set it, and the next sign-in of a bootstrap
email still makes that person admin.

The web app sends the provider's **access token**, and the API reads it as a signed JWT whose `iss` is the issuer
and whose `aud` is the audience you set. What that takes, provider by provider:

| Provider | Setup |
|---|---|
| Keycloak | A public client with PKCE; an "audience" mapper that adds `AGENTCANVAS_OIDC_AUDIENCE` to the access token. Issuer `https://<host>/realms/<realm>`. Keycloak sends `email_verified`. |
| Okta | A custom authorization server (the org server's access tokens are not for your API): its audience is `AGENTCANVAS_OIDC_AUDIENCE`, its issuer `https://<org>.okta.com/oauth2/<server id>`. Add `email` (and `groups`) as access-token claims. |
| Auth0 | An API whose identifier is `AGENTCANVAS_OIDC_AUDIENCE` (the web app asks for it as `audience`), and a single-page application. Auth0 puts no email in access tokens: add `email` and `email_verified` with a post-login Action, and set `AGENTCANVAS_OIDC_EMAIL_CLAIM` to the claim name it uses. Issuer `https://<tenant>.auth0.com/`. |
| Entra ID | An app registration with a single-page-application redirect URI. **Expose an API**: its Application ID URI (e.g. `api://agentcanvas`) is `AGENTCANVAS_OIDC_AUDIENCE`; add a scope (e.g. `access`) and ask for it in `AGENTCANVAS_OIDC_SCOPES` (`openid profile email offline_access api://agentcanvas/access`), or the access token is for Microsoft Graph, not AgentCanvas. In the manifest set `accessTokenAcceptedVersion` (`requestedAccessTokenVersion`) to `2`: otherwise access tokens carry the v1 issuer `https://sts.windows.net/<tenant>/`, which does not match the v2 issuer `https://login.microsoftonline.com/<tenant>/v2.0` and every request is refused with "Invalid issuer". Add `email` (and `groups`) as optional claims of the access token, and set `AGENTCANVAS_OIDC_TRUST_EMAIL=true`: Entra ID sends no `email_verified`. |
| Google | Not directly: Google's access tokens are opaque, not JWTs. Use a broker with Google as its upstream (Keycloak, Auth0, Dex). |

To give roles by group (see [Roles from groups](accounts.md#roles-from-groups)), add
the groups to the **access token** the SPA sends, as a claim in your provider (a "groups" mapper in Keycloak, a
groups claim in Okta or Entra ID). The API reads the claim from that token only.

For provisioning over SCIM point the provider at `https://<your app>/api/scim/v2` with the token an admin makes under
[Provisioning](accounts.md#provisioning-from-your-directory-scim). The web container's proxy forwards `/api/scim/v2` like
any other API path and tells the API its `/api` prefix (`X-Forwarded-Prefix`) so the addresses it returns are right.

### Multi-factor sign-in

AgentCanvas reads how a person signed in from the access token: `acr` (the authentication level, named by the
provider) and `amr` (the methods used, such as `pwd`, `mfa`, `otp`, `hwk`).

| Setting | Effect |
|---|---|
| `AGENTCANVAS_OIDC_REQUIRED_ACR`, `AGENTCANVAS_OIDC_REQUIRED_AMR` | Every sign-in on the server must show an `acr` from the first list or an `amr` from the second, e.g. `AGENTCANVAS_OIDC_REQUIRED_AMR='["mfa"]'`. Empty (default): no requirement |
| `AGENTCANVAS_IDENTITY_PROVIDER_MFA` | Your own statement that the provider asks for a second factor at every sign-in, for one that enforces it without saying so in the token (or in the SAML answer). AgentCanvas cannot check it: it only counts for the [enterprise profile](security.md#the-enterprise-profile) and the doctor, which shows it as your statement, and approval links and buttons then ask for a sign-in as they do with a required `acr` or `amr`. An organisation's own requirement still reads the token |
| `AGENTCANVAS_OIDC_MFA_ACR`, `AGENTCANVAS_OIDC_MFA_AMR` | What counts as multi-factor for an organisation that requires it ([Multi-factor sign-in](accounts.md#multi-factor-sign-in)). Default: `amr` contains `mfa` |

A token that does not show it gets `401` with problem type `…/errors/mfa-required` and
`WWW-Authenticate: Bearer error="insufficient_user_authentication"` (RFC 9470), naming the `acr_values` to ask for.
The web app then signs in again at the provider with `prompt=login` and those `acr_values`; if the provider still
does not ask for a second factor, the page shows the error instead of signing in again in a loop. It is the
provider that decides to ask for one:

| Provider | What to set |
|---|---|
| Keycloak | Step-up authentication: an authentication flow with conditions by level of authentication, and the mapping of `acr` values to levels in the client (for example `gold` to level 2). List that value in `AGENTCANVAS_OIDC_MFA_ACR` (or `_REQUIRED_ACR`) and leave the `amr` lists empty, unless you add Keycloak's `amr` mapper. |
| Entra ID | A Conditional Access policy that requires MFA for the app; Entra ID then puts `mfa` in `amr`. |
| Okta | An app sign-on policy (or authentication policy) that requires a second factor; Okta puts `mfa` in `amr`. |
| Auth0 | Multi-factor authentication, with an Action that asks for it for this API; Auth0 puts `mfa` in `amr`. |

Personal API tokens and deployment keys do not pass through the provider and are not affected. In token sessions
(the default) sessions renew silently at the provider: how long one may stay idle or last at most is set there (the
refresh token's idle and maximum lifetimes). In cookie sessions AgentCanvas sets them (below).

### Cookie sessions

By default the web app signs in at the provider itself and keeps the provider's tokens in the browser tab (token
sessions). With `AGENTCANVAS_SESSION_MODE=cookie` the API signs people in instead and keeps the session on the server:

- the browser holds no token of the provider, only an `HttpOnly`, `Secure`, `SameSite=Lax` cookie
  (`__Host-ac_session`) that scripts on the page cannot read;
- signing out everywhere, an admin's sign-out and the provider's back-channel logout end a session at once, on every
  server;
- a session ends after `AGENTCANVAS_SESSION_IDLE_MINUTES` without use (480) and `AGENTCANVAS_SESSION_MAX_HOURS` after
  sign-in (24). An organisation may set shorter ones (Settings > Organisation > General > Limits); 0 is no limit.

To switch it on:

1. In your identity provider, create a **confidential** client (authorization code, PKCE S256) with the redirect URI
   `https://<your app>/api/v1/auth/callback`, and optionally the back-channel logout URI
   `https://<your app>/api/v1/auth/backchannel-logout` (with the session id, `sid`, in the logout token).
2. Set `AGENTCANVAS_SESSION_MODE=cookie`, `AGENTCANVAS_OIDC_CLIENT_ID` (this client) and
   `AGENTCANVAS_OIDC_CLIENT_SECRET`, and `AGENTCANVAS_PUBLIC_URL` (`https://<your app>`).
3. Keep `AGENTCANVAS_OIDC_AUDIENCE`: scripts and the command line can still send the provider's bearer tokens.

The API reads who signed in from the ID token (signature, issuer, audience, expiry and the nonce it sent) and, when the
access token is a JWT for `AGENTCANVAS_OIDC_AUDIENCE`, from that too, so groups, `acr` and `amr` work as in token
sessions. It keeps no token of the provider: no refresh token is asked for or stored. Signing out sends the browser on
to the provider's end-session page when its discovery document names one.

Every change the web app makes carries the `X-CSRF-Token` header, whose value is in the readable `__Host-ac_csrf`
cookie (an HMAC of the session cookie, so another site cannot forge the pair). The web app and the API must share one
address, as the web image serves them (`/` and `/api`): its nginx passes cookies to the API and back unchanged, run
streams included. Over plain `http` (local development only) the cookies
lose `Secure` and the `__Host-` prefix. The mode needs `AGENTCANVAS_AUTH_MODE=oidc` or `saml` (not Matura); with
OIDC the API refuses to start without the client secret.

### Sign-in with SAML 2.0

For a directory that speaks SAML only (ADFS, Shibboleth) or where SAML is the rule, AgentCanvas is a SAML service
provider. People sign in to the web app with the provider; scripts, CI and the command line use
[API tokens](accounts.md#api-tokens) and [service accounts](accounts.md#service-accounts), as no token of the provider
reaches the API.

1. Set `AGENTCANVAS_AUTH_MODE=saml`, `AGENTCANVAS_SESSION_MODE=cookie` (SAML always keeps the session on the server,
   see [Cookie sessions](#cookie-sessions)), `AGENTCANVAS_PUBLIC_URL` (`https://<your app>`) and
   `AGENTCANVAS_BOOTSTRAP_ADMIN_EMAILS`.
2. Give the provider this service's metadata, `https://<your app>/api/v1/auth/saml/metadata`, or enter by hand:
   entity id (audience) `https://<your app>/api/v1/auth/saml/metadata`, assertion consumer service (ACS, HTTP-POST)
   `https://<your app>/api/v1/auth/saml/acs`, single logout `https://<your app>/api/v1/auth/saml/slo`.
3. Give AgentCanvas the provider's metadata: `AGENTCANVAS_SAML_IDP_METADATA_URL` (https; fetched again after an
   hour, the last good copy used while it cannot be reached) or `AGENTCANVAS_SAML_IDP_METADATA_FILE`. When the provider or
   your federation signs its metadata, set `AGENTCANVAS_SAML_IDP_METADATA_CERT` to the certificate it signs with (PEM or
   `file:<path>`, not the one that signs the answers unless they are the same): a document that is not signed with it,
   was changed, or is past its `validUntil` is then refused, wherever it came from.
4. Have the provider send a persistent (or email) NameID, an email attribute and, for
   [Roles from groups](accounts.md#roles-from-groups), a groups attribute.

`python -m agentcanvas.doctor` reads the provider's metadata and warns when its signing certificate ends within 30
days.

What a sign-in must be:

- **Signed**: the assertion, or the whole response, by a certificate in the provider's metadata, with SHA-256 or
  stronger (SHA-1 is refused). AgentCanvas reads only what the signature covers, so a signed assertion wrapped in
  forged XML gives nothing. The certificate must be within its validity dates; during a rollover the metadata may name
  two.
- **For this service**: its audience is the entity id, its recipient the ACS address.
- **In time**: within its `NotBefore` and `NotOnOrAfter`, give or take `AGENTCANVAS_SAML_LEEWAY_S` (60 seconds).
- **New**: each assertion signs in once, on any server.
- **No longer than the provider says**: when the answer names the end of the provider's session
  (`SessionNotOnOrAfter`), the session here ends then too, if that is before `AGENTCANVAS_SESSION_MAX_HOURS`.
- **Asked for here**: the answer names the request this browser sent. A sign-in started at the provider (an app tile
  in its portal) is refused unless `AGENTCANVAS_SAML_ALLOW_IDP_INITIATED=true`. Such an answer cannot be tied to the
  browser it arrives in, so someone could sign another person in to the first one's account: turn it on only when
  people need the tiles.

Not supported: encrypted assertions and encrypted NameIDs (turn encryption off at the provider: the answer travels
over https; the libraries AgentCanvas uses have no XML Encryption, and code of our own that decrypts what a stranger
posts would add more risk than it takes away), the artifact binding, and transient NameIDs (they change at every sign-in, and people are keyed by
theirs: `saml:<NameID>`, apart from OpenID Connect subjects). A server that switches from OpenID Connect to SAML
gives people new accounts: invite them again, or keep OpenID Connect through a broker (below).

| Setting | Effect |
|---|---|
| `AGENTCANVAS_SAML_EMAIL_ATTR` | the attribute that holds the email. Default: `email`, `mail`, the Entra ID / ADFS claim `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress` or `urn:oid:0.9.2342.19200300.100.1.3`, then a NameID in the email format. The provider is your directory, so its email counts as verified for invitations and the first admins |
| `AGENTCANVAS_SAML_GROUPS_ATTR` | the attribute whose values are groups (`groups`). An organisation maps them under the claim `groups`; every other attribute can be named by its own name too |
| `AGENTCANVAS_SAML_SP_KEY`, `AGENTCANVAS_SAML_SP_CERT` | an RSA key (PEM, or `file:<path>`) and its certificate: our sign-in and sign-out requests are signed, and the metadata names the certificate. Needed by providers that want signed requests (Okta's single logout) |

**Multi-factor.** `AGENTCANVAS_OIDC_REQUIRED_ACR` and `AGENTCANVAS_OIDC_MFA_ACR` hold `AuthnContextClassRef` values in
SAML mode (for example `urn:oasis:names:tc:SAML:2.0:ac:classes:MobileTwoFactorContract`, or Entra ID's
`http://schemas.microsoft.com/claims/multipleauthn`). A sign-in without the required one is asked once again with
`ForceAuthn` and those classes as `RequestedAuthnContext`. Entra ID and ADFS also say `multipleauthn` in their
`authnmethodsreferences` claim, which counts as the `amr` `mfa`.

**Signing out.** Signing out of the web app sends the browser to the provider's single logout with a LogoutRequest
(naming the person and the provider's session), when its metadata names an HTTP-Redirect endpoint. A LogoutRequest
from the provider, signed, on the HTTP-Redirect or HTTP-POST binding, ends that person's sessions from that provider
session at once, and the browser goes back with the answer.

| Provider | Setup |
|---|---|
| Okta | Applications > Create App Integration > SAML 2.0. Single sign-on URL: the ACS address; Audience URI: the entity id; Name ID format: Persistent (or EmailAddress); attribute statements `email` → `user.email`, `displayName` → `user.displayName`; a group attribute statement `groups` (filter: matches regex `.*`, or your prefix). Metadata URL: the app's "Metadata URL" (Sign On tab). For single logout, upload `AGENTCANVAS_SAML_SP_CERT` and enter the SLO address. |
| Entra ID | Enterprise applications > New application > your own, then Single sign-on > SAML. Identifier (Entity ID): the entity id; Reply URL: the ACS address; Logout URL: the SLO address. Add a group claim (Security groups, sent as group ids or names) and set `AGENTCANVAS_SAML_GROUPS_ATTR=http://schemas.microsoft.com/ws/2008/06/identity/claims/groups`. Metadata URL: the "App Federation Metadata Url". Leave token encryption off. |
| ADFS | Add Relying Party Trust > import data from `https://<your app>/api/v1/auth/saml/metadata`. Claim issuance: send LDAP attributes `E-Mail-Addresses` → E-Mail Address, `Display-Name` → Name, `Token-Groups - Unqualified Names` → Group; transform E-Mail Address to Name ID (Email) or a persistent id. Set `AGENTCANVAS_SAML_GROUPS_ATTR=http://schemas.xmlsoap.org/claims/Group`. Metadata URL: `https://<adfs>/FederationMetadata/2007-06/FederationMetadata.xml`. Make sure the relying party signs with SHA-256. |
| Keycloak | Clients > Create > SAML; client id: the entity id; valid redirect URIs: the ACS address; sign assertions on; "encrypt assertions" off; Name ID format persistent (or email); mappers for `email` and a group list `groups`. Metadata URL: `https://<host>/realms/<realm>/protocol/saml/descriptor`. |

**Through a broker instead.** If you would rather keep OpenID Connect (bearer tokens for scripts, the same accounts as
before), put Keycloak or Dex in between: the broker signs people in with your SAML provider (Keycloak: Identity
providers > SAML v2.0; Dex: the `saml` connector) and AgentCanvas signs in with the broker over OpenID Connect as
above. The groups travel as the broker's groups claim.

### Sign-in through Matura

[Matura](https://github.com/marunsct/Platform) manages sign-in, organisations, members and roles for several apps.
With it, an organisation in AgentCanvas is a Matura tenant, and people's roles come from the roles Matura assigns them.

1. Register AgentCanvas in Matura with [`matura/manifest.json`](https://github.com/marunsct/AgentCanvas/blob/main/matura/manifest.json)
   (its four permissions and starter roles `viewer`, `reviewer`, `builder`, `admin`; tenant owners and admins get
   `admin`). Matura creates the public client `agentcanvas`; add `https://<your app>/*` to its redirect URIs.
2. In Matura, create an app secret and a webhook to `https://<your app>/api/v1/matura/events`.
3. Set:

| Setting | Value |
|---|---|
| `AGENTCANVAS_AUTH_MODE` | `matura` |
| `AGENTCANVAS_OIDC_ISSUER` | Matura's realm, e.g. `https://login.example.com/realms/matura` |
| `AGENTCANVAS_OIDC_AUDIENCE`, `AGENTCANVAS_OIDC_CLIENT_ID` | `agentcanvas` |
| `AGENTCANVAS_MATURA_URL`, `AGENTCANVAS_MATURA_CLIENT_SECRET` | Matura's API and the app secret: the change feed is read at start-up and every hour (`AGENTCANVAS_MATURA_SYNC_INTERVAL_S`) |
| `AGENTCANVAS_MATURA_WEBHOOK_SECRET` | the webhook's signing secret |
| `AGENTCANVAS_MATURA_PUBLIC_URL` | where people reach Matura (its `MATURA_PUBLIC_URL`); AgentCanvas links to its customer portal at `<this>/portal/t/<tenant id>/` (`members` below it) |
| `AGENTCANVAS_MATURA_PORTAL_URL` | optional: the portal's address when it is not `<public URL>/portal/` |
| `AGENTCANVAS_MATURA_AUDIT_URL` | optional, for later: where security-relevant audit entries are sent (see below) |

With the Helm chart, set `config.authMode: matura` and the `config.matura.*` values (`url`, `publicUrl`, `portalUrl`,
`auditUrl`, `syncIntervalS`); the two secrets go in the Secret as `AGENTCANVAS_MATURA_CLIENT_SECRET` and
`AGENTCANVAS_MATURA_WEBHOOK_SECRET`.

What changes for people:

- Each sign-in is for one organisation. People in several switch with the organisation picker on the home page,
  which signs in again for the one they pick.
- An address can name the organisation: `https://<your app>/?matura_tenant=<address name or id>`, which is what
  Matura's launch page opens (`launch.url` in the manifest). AgentCanvas signs in for that organisation, switching
  when the tab is in another one, and takes the parameter out of the address. Any other value is ignored. If Matura
  refuses (for example, the person is not a member), the page says it could not sign in.
- What someone may do follows the strongest permission their Matura roles give: `canvas.read` (viewer),
  `inbox.review` (reviewer), `workflow.build` (builder), `org.admin` (admin). Someone whose roles give none of these
  cannot open AgentCanvas in that organisation.
- **Members** shows who has access, read-only, with a link to the portal. Inviting, changing roles and removing
  people happen in Matura; the API answers 409 to the old member and invitation endpoints.
- Changes made in Matura reach AgentCanvas by webhook within seconds; a person's next token carries them anyway.
- **Workspaces.** Matura's workspaces group projects: the home page has a workspace picker when the organisation has
  any, and opens a project of the workspace picked (making one, for builders, when it has none). The API lists them
  at `GET /v1/workspaces`, filters projects with `GET /v1/projects?workspace_id=…`, takes `workspace_id` when a
  project is created and moves a project with `PUT /v1/projects/{id}/workspace`. Workspaces only group; who may do
  what is still decided for the whole organisation.
- **Members** and **Policies** link to the organisation's page in Matura's portal, where its admins manage members,
  roles, single sign-on and security settings.

#### Try it on your computer

With Matura already running locally through its own Compose file, with real sign-in:

1. In Matura's portal, as an operator: **Apps → Register app**, paste `matura/manifest.json`, then create a **secret**
   and a **webhook** to `http://api:8000/v1/matura/events`.
2. `cp infra/.env.matura.example infra/.env.matura` and paste both values into it.
3. Create an organisation in Matura and, as its owner, enable AgentCanvas under **App access**.
4. `make docker-matura`, then open http://localhost:7777.

`make docker-matura-logs` follows its logs; `make docker-matura-down` stops it and keeps its data, which is separate
from that of `make docker-up`.

#### When access ends

An organisation that is **suspended** or being deleted in Matura, or that **switched AgentCanvas off**, is refused
here: sign-ins, API tokens, deployment keys, share links, webhooks and scheduled runs. Opening it again in Matura
restores them. A **removed member** loses their personal API tokens, and a sign-in token made before a change to their
membership or roles is refused, so the web app renews it. Deployment keys belong to the organisation, not to the
person who made them: rotate those a leaving member has seen.

AgentCanvas learns of these changes from Matura's webhook, or within `AGENTCANVAS_MATURA_SYNC_INTERVAL_S` without one.
A sign-in token revoked in Matura for another reason stays valid until it expires (5 minutes). Organisations closed
before AgentCanvas was upgraded to this version are picked up at their next change in Matura.

#### Database isolation

On Postgres, every table that holds an organisation's data has a row-level security policy (forced, so it also
applies to the tables' owner). Every request tells the database which organisation it acts for
(`matura.tenant_id`, per transaction) as soon as its caller is known, in every sign-in mode (`dev`, `oidc`,
`matura`), and for personal API tokens, the SCIM token, deployment keys, share links and signed webhooks too. So a
query that forgot to filter by organisation still returns nothing of another. Background work (runs handed over,
schedules, retention, notifications and the other jobs listed in `db/rls.py`) connects in all-tenants mode. A
connection that sets neither sees no rows.

- Connect the API as an ordinary role: Postgres superusers and roles with `BYPASSRLS` skip the policies, and the
  official Postgres image makes its `POSTGRES_USER` a superuser. The API warns at startup on such a role
  (`rls.bypassed`), and so does `python -m agentcanvas.doctor`, in every sign-in mode; in Matura mode it refuses to
  start in staging and prod. `infra/compose.prod.yml` runs migrations as the owner and then
  `python -m agentcanvas.db.app_role`, which creates `agentcanvas_app` (no superuser, no `BYPASSRLS`, password
  `POSTGRES_APP_PASSWORD`); the API connects as that role. The Helm migrate Job does the same when the secret has
  `MIGRATE_DATABASE_URL` (the owner), `APP_DB_USER` and `APP_DB_PASSWORD`. Elsewhere, run migrations as the owner
  (`make migrate` with the owner's `DATABASE_URL`) and set `AGENTCANVAS_AUTO_MIGRATE=false` on the API. With it off, the
  API refuses to start on a database the migrations have not reached and says which command to run.
- That role may read and add audit-log entries but not change or delete them: `app_role` revokes UPDATE and DELETE
  on `audit_log`, so a SQL injection or a compromised API server cannot rewrite history. Retention deletes entries
  past the audit retention through the function `audit_expire`, which runs as the owner, deletes only the oldest
  entries of an organisation's hash chain, records where the chain now starts, and refuses entries less than a day
  old. An API that connects as the owner (no `APP_DB_USER`), and SQLite, keep the hash chain but not this guarantee.
- The API asks for `agentcanvas.all_tenants=on` as a connection startup option, and `app_role` also makes it the
  role's own default when it runs as a superuser (on a managed Postgres, whose owner is not one, it prints a notice
  instead). PgBouncer refuses or drops startup options, so behind it the role needs that default (a superuser runs
  `ALTER ROLE <api role> SET agentcanvas.all_tenants = 'on'`); the API refuses to start when its connections would
  see no rows. The rest of the PgBouncer setup is in the [runbook](operations.md#runbooks) (DB connection exhaustion).
- SQLite has no row-level security; there the API's own organisation filters are the only isolation.
- AgentCanvas supports Matura's **shared** data mode only (one database for every organisation), as its manifest
  declares. A token whose placement mode (`pmode`) is `schema` or `database` is refused with 503.
- LangGraph's own tables (checkpoints, long-term memory) are not covered by the policies; their rows are reached only
  through the conversations and namespaces of the organisation's own rows.

### Security events and audit forwarding

AgentCanvas keeps every change in its own audit log (**Settings › Audit log**). Security-relevant ones also leave the
server, in every sign-in mode: publishing and unpublishing, deployment keys, callback secrets and share links,
triggers (webhooks and schedules) created or switched on, secrets, OAuth app credentials and connected accounts,
sandbox settings, approvals (and conversation state edited by hand), approvals escalated because nobody decided
them in time (`approval_escalated`), where approval notifications go, the
organisation's **Stop all runs**, members, invitations accepted, organisation settings and policies, spending caps,
release gates, trace export, project workspaces, API and SCIM tokens, deleted projects and workflows, erased
memories, git connections and pushes, app connector servers that changed tools a deployment pinned
(`mcp_tool_drift`), and every change SCIM or the sign-in token's groups make to members and roles:

- **Always**, as a JSON log line `audit.event` (logger `agentcanvas.audit`, level info) with `org_id`, `actor_id`,
  `action`, `target`, `detail`, `ip` and `at`. Ship the API's logs to your SIEM and filter on it.
- **With `AGENTCANVAS_AUDIT_SINK_URL`** (and `AGENTCANVAS_AUDIT_SINK_SECRET`, which the server refuses to start
  without), each entry is POSTed there as a CloudEvent (`agentcanvas.audit.<action>`, `tenantid` = the
  organisation, `id` = `audit-<the entry's id>`) signed in the `AgentCanvas-Signature` header:
  `t=<unix time>,v1=<hex HMAC-SHA256 of "<t>.<body>">` with the secret. Check the signature and refuse a `t` older
  than five minutes.
- **With `AGENTCANVAS_AUDIT_SPLUNK_HEC_URL`** (the collector's full URL, such as
  `https://splunk.example.com:8088/services/collector/event`) and `AGENTCANVAS_AUDIT_SPLUNK_HEC_TOKEN`, each entry
  goes to Splunk's HTTP Event Collector as one event (`sourcetype` `agentcanvas:audit`, `source` `agentcanvas`, the
  entry's time); the token's default index receives it. Staging and production refuse an `http://` URL, which would
  send the token in clear.
- **In Matura mode with `AGENTCANVAS_MATURA_AUDIT_URL`**, the same CloudEvents go to Matura, signed like its webhooks
  (`Matura-Signature`, with the webhook secret). Matura has no audit ingest API yet: this is for later.
- **With `AGENTCANVAS_AUDIT_SYSLOG_ADDRESS`** (`tls://siem.example.com:6514`, or `tcp://host:514`), each entry goes
  to a syslog receiver as an RFC 5424 message, framed with its length (octet counting, RFC 6587) on one long-lived
  connection: facility `log audit` (13, `AGENTCANVAS_AUDIT_SYSLOG_FACILITY`), app name `agentcanvas`, message id
  `audit`, severity warning for the gravest entries (deletions, erasures, the kill switch, keys, roles, refused
  sign-ins), notice for other security events, informational for reads. The message is CEF
  (`AGENTCANVAS_AUDIT_SYSLOG_FORMAT=cef`, the default):
  `CEF:0|AgentCanvas|AgentCanvas|<version>|<action>|audit <action>|<severity 1-8>|rt=… externalId=<entry id>
  act=<action> suser=<person> src=<address> dvchost=<server> cs1=<organisation> cs2=<target> cs3=<detail as JSON>
  cs4=<row_hash> cs5=<prev_hash>` (each `csN` with its `csNLabel`), or the entry as JSON (`json`). TLS checks the
  receiver's certificate against its name; give a private CA's certificate in `AGENTCANVAS_AUDIT_SYSLOG_CA_FILE`.
  Staging and production refuse `tcp://` except to the server itself (a local relay such as rsyslog). Syslog has
  no acknowledgement: an entry counts as delivered once the connection took it, so one sent as the receiver goes
  down can be lost. Keep another destination beside it when that matters.
- **With `AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT` and `AGENTCANVAS_AUDIT_SENTINEL_DCR_ID`**, entries go to Microsoft
  Sentinel through Azure Monitor's Logs Ingestion API, a batch at a time, to the data collection rule's stream
  (`AGENTCANVAS_AUDIT_SENTINEL_STREAM`, default `Custom-AgentCanvasAudit_CL`). Create a custom table in the
  Sentinel workspace (for example `AgentCanvasAudit_CL`), a data collection endpoint, and a rule whose stream
  declares these columns: `TimeGenerated` (datetime), `AuditId` (long), `OrgId`, `ActorId`, `Action`, `Target`
  (string), `Detail` (dynamic), `SourceIp` (string), `Severity` (int), `PrevHash`, `RowHash` (string). The
  endpoint is the collection endpoint's logs ingestion address (`https://<name>.<region>.ingest.monitor.azure.com`;
  the server sends its token to Azure Monitor's ingestion hosts only); the rule id is its immutable id
  (`dcr-…`). The server signs in as Azure Key Vault keys do: `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and
  `AZURE_CLIENT_SECRET`, or workload identity (`AZURE_FEDERATED_TOKEN_FILE`), or a managed identity. Give that
  identity the **Monitoring Metrics Publisher** role on the rule. In Azure US Government and Azure in China the
  endpoint ends in `.us` or `.cn` and the token is for that cloud; set `AZURE_AUTHORITY_HOST` to its sign-in address
  (`https://login.microsoftonline.us` or `https://login.chinacloudapi.cn`).
- **With `AGENTCANVAS_AUDIT_DATADOG_API_KEY`**, entries go to Datadog Logs, a batch at a time, at the intake of
  `AGENTCANVAS_AUDIT_DATADOG_SITE` (`datadoghq.com` by default; `datadoghq.eu`, `us3.datadoghq.com`,
  `us5.datadoghq.com`, `ap1.datadoghq.com`, `ddog-gov.com`): source `agentcanvas`, service `agentcanvas`, tags
  `org_id`, `action` and `env`, status `warn` for the gravest entries, the entry under the `audit` attribute.
- **With `AGENTCANVAS_AUDIT_S3_BUCKET`**, entries are written to a bucket (AWS S3 or one that speaks its protocol,
  reached with the `AGENTCANVAS_BLOB_S3_*` address and credentials, as the [blob store](operations.md#configuration-details) is), a
  JSON-lines file per organisation and batch: `<AGENTCANVAS_AUDIT_S3_PREFIX>/<organisation>/<yyyy>/<mm>/<dd>/<first
  id>-<last id>.jsonl`. With `AGENTCANVAS_AUDIT_S3_RETENTION_DAYS` above 0, each file is locked with S3 Object Lock
  in compliance mode for that many days (the bucket must have Object Lock on); a SIEM such as Splunk, Elastic or
  Athena can read the bucket.

Every destination is reached through the server's checked outbound client: it connects only to the address it
checked, and refuses a link-local or cloud metadata one (`169.254.169.254`), in every edition. Private addresses (a
SIEM on your network) stay reachable. The HTTP destinations follow no redirects.

Set `AGENTCANVAS_AUDIT_FORWARD_ALL=true` to forward every audit entry (every change anyone makes), not only the
security-relevant ones.

Delivery is reliable. Each forwarded entry is queued for every destination in the database (the audit outbox), in the
same transaction that records it, and every API server delivers the queue: a row is claimed by one server at a time,
so several replicas share the work without sending an entry twice. A failed delivery is retried after 5 s, doubling
up to an hour, `AGENTCANVAS_AUDIT_FORWARD_MAX_ATTEMPTS` times (24 by default, about 15 hours); then the entry is kept
as undelivered (dead) for an operator to send again. A server restart or a receiver outage loses nothing. A receiver
may rarely see an entry twice (a server stopped between sending it and recording that it was sent): drop copies by
the event's `id`. The metrics, alerts and commands for this are in the
[Operations reference](operations.md#runbooks).

### Tamper-evident checkpoints

The audit log's hash chain shows an entry changed or removed from the middle, but not someone who rewrote the whole
chain after a change, or cut its newest entries off. Checkpoints fix where each organisation's chain stood, outside
the database, where nobody can change them:

- Set `AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET` (a bucket created **with S3 Object Lock on**, reached with the
  `AGENTCANVAS_BLOB_S3_*` address and credentials) and `AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY` (32 characters or
  more; the server refuses to start with the bucket and without the key). Optionally set
  `AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_KEY` (a PEM private key, or its 32-byte seed in base64) so that checkpoints
  are also signed with Ed25519, and give auditors its public key: they can check checkpoints without any secret.
- Every hour (`AGENTCANVAS_AUDIT_CHECKPOINT_INTERVAL_S`), for each organisation whose chain moved, a server writes
  `<AGENTCANVAS_AUDIT_CHECKPOINT_S3_PREFIX>/<organisation>/<last entry id>.json`: the last entry's id and hash, its
  time, the number of entries up to it, where retention left the chain, and the signatures (HMAC-SHA256 and
  Ed25519 over the checkpoint's JSON with sorted keys and no spaces). Each one is locked in compliance mode for
  `AGENTCANVAS_AUDIT_CHECKPOINT_S3_RETENTION_DAYS` (400): until then nobody can change or delete it, the bucket's
  owner included. `AGENTCANVAS_AUDIT_CHECKPOINT_S3_LOCK_MODE=governance` uses governance mode instead (accounts
  allowed to bypass it can), `bucket` sends no lock and relies on the bucket's default retention. The server logs
  `audit_checkpoint.no_object_lock` (an error) when the bucket has no Object Lock.
- `python -m agentcanvas.audit verify --checkpoints` (add `--since-days 30` for the last month's only) checks each
  organisation's chain and compares it with every checkpoint: the entry a checkpoint ends at must still be there
  with the same hash (`checkpoint_changed`: the chain was rewritten; `checkpoint_missing`: entries up to it were
  deleted), the number of entries up to it must be the same while retention has deleted none since
  (`checkpoint_count`), and its signatures must be the server's (`checkpoint_forged`). It exits with 1 on any
  problem. Run it from a scheduled job, from a host with only the public key if you like
  (`AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY`, no HMAC key). Entries retention deleted on purpose are no
  problem; a deleted organisation is not compared. `python -m agentcanvas.audit checkpoint` writes the due ones at
  once (`--all`: every organisation whose chain moved).

Entries written after the last checkpoint are covered by the next one: what someone removes within the hour before
it is written does not show. Forwarding the entries to a SIEM as well covers that hour.

Refused requests are logged too: a 401 (an unknown, revoked or expired API token, SCIM token or deployment key, a
missing or invalid sign-in) as a warning `auth.refused`, a 403 (a role or organisation refusal) as `auth.forbidden`,
each with the method, path, route, client address, the organisation and person when known, the request id and the
credential's kind and first characters (`personal token act_AbCdEf`, as the app shows them); never the credential.

## Observability

- **Health:** `/healthz` (process up) and `/readyz` (database and run store reachable, workspaces volume writable; `?verbose=1` lists each check, the sandbox service's included).
- **Version:** which release and commit a server runs: `GET /v1/version` (signed in; Settings › You › About shows
  it), the `agentcanvas_build_info{version,commit}` metric, the `api.started` log line, and the images' labels
  (`docker inspect --format '{{json .Config.Labels}}' <image>`). The commit is known when the image was built with
  `--build-arg GIT_SHA=...`, as in the commands above.
- **Metrics:** Prometheus on `/metrics`. A Grafana dashboard and alert rules (including evaluation drift) are in
  `infra/observability/`.
- **Traces:** set `OTEL_EXPORTER_OTLP_ENDPOINT` for OpenTelemetry; `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` for
  LangSmith.

The metrics, the log fields and what to do when an alert fires are in the
[Operations reference](operations.md#observability).

## Backups

`infra/scripts/backup.sh` writes a `pg_dump` of the compose prod database (`agentcanvas-<time>.dump`), an archive
of the workspaces volume beside it (`agentcanvas-<time>.workspaces.tar.gz`, the projects' git repositories) and a
manifest (`agentcanvas-<time>.manifest.json`: the release and database revision it was taken at, each file's size and
sha256). `infra/scripts/restore.sh <file.dump>` first checks the files against the manifest when it lies beside the
dump (a damaged copy stops it before anything changes), then stops the API and web, recreates the database, creates
the API's database role (`agentcanvas_app`, with `POSTGRES_APP_PASSWORD`) before loading the dump, restores the
workspaces when their archive lies beside the dump (or is given as the second argument), runs the migrations (an
older backup is brought up to the running version) and starts everything again. With managed Postgres, rely on its
point-in-time recovery and run the backup nightly as a portable second copy; back the workspaces volume up with your
platform's snapshots.

Both scripts work on any of the Compose stacks: `ENV_FILE` names compose prod's settings (default `infra/.env.prod`),
and `COMPOSE` replaces the whole `docker compose ...` command for another stack. The Docker app on your computer has
its own targets: `make backup` (into `backups/`; `BACKUP=backups/<name>.dump` to choose the name) and `make restore
DUMP=backups/<name>.dump`, and `make docker-matura-backup` / `make docker-matura-restore DUMP=...` with Matura. The
Docker app also takes a dump each time it starts on an existing database, before the API migrates it (the `predump`
service; the newest three, and the newest from before the last migration, are kept in the `backups` volume, `PREMIGRATE_KEEP` changes that and
`PREMIGRATE_DUMP=false` in `infra/.env.local` turns it off): `make docker-dumps` copies them into `backups/`.

**Keep the keys with the backup, stored apart from it.** A dump without them restores, but what they encrypted
cannot be read:

| Key | Without it |
|---|---|
| `AGENTCANVAS_SECRET_KEY`, or the master key in `AGENTCANVAS_KMS_KEY` (and any in `AGENTCANVAS_KMS_PREVIOUS_KEYS`) | project secrets, webhook signing secrets and app-connector sign-ins are lost |
| `LANGGRAPH_AES_KEY` | encrypted conversation checkpoints cannot be resumed |
| `POSTGRES_APP_PASSWORD` | none lost: `restore.sh` sets the API role's password from whatever the settings say |

The sandbox token and the egress secret encrypt nothing kept: new ones work with an old backup.

On Kubernetes, and anywhere the backups should go to a bucket, use `python -m agentcanvas.ops.backup` and
`python -m agentcanvas.ops.restore` instead (the Helm chart's `backup`, `restore` and `migrations.preDump` values
run them): the same files, plus the ids of the keys in the manifest, so a restore refuses a server that lacks one
before it changes anything. [Backups and disaster recovery](disaster-recovery.md) has them, the recovery point and
time of each arrangement, a warm standby in another region and the restore drill.

## Upgrades

Build (or pull) the new images and roll the API. On shutdown each replica stops taking runs, lets running ones reach
a step boundary and hands them to another replica, which resumes them. Conversations move to a newly published
workflow version only when it is resume-compatible. Take a backup first.

- **Helm:** push the new images and `helm upgrade agentcanvas infra/helm/agentcanvas -f my-values.yaml --timeout 15m
  --set image.api.tag=<new> --set image.web.tag=<new>`. The migration Job runs first; the API rolls one pod at a time and
  never drops below its replica count, so there is no downtime.
- **Compose:** build the new images under a new tag (the commands under Option 1), set `API_IMAGE` / `WEB_IMAGE` in
  `infra/.env.prod` to it (keep the old tag's images: they are what a rollback uses), then run
  `infra/scripts/upgrade.sh`: a backup, the migration while the old servers serve, then one container at a time, each
  old one stopped only when a new one is ready
  ([Upgrading Compose without downtime](disaster-recovery.md#upgrading-compose-without-downtime)). Or
  `docker compose -f infra/compose.prod.yml --env-file infra/.env.prod up -d --wait`, which recreates
  **every API replica at once**: open streams end and requests fail for the half minute or so until the new replicas
  are ready, and runs that were going resume on them.

Afterwards, Settings › You › About (or `GET /v1/version`) shows the new release, and `agentcanvas_build_info` which
release each pod runs.

### Rolling back

When an upgrade goes wrong, run the previous images on the same database. A release's migrations are written so that
the release before it still runs on the migrated database (new tables and columns that the older code ignores), so
the schema stays where it is: the migration step of the older image sees a database a later release migrated, logs
`db.newer_than_code` and leaves it alone, and the API starts.

- **Helm:** `helm rollback agentcanvas` returns to the previous revision (`helm history agentcanvas` lists them;
  `helm rollback agentcanvas <revision>` picks one), or `helm upgrade` with the previous `image.api.tag` and
  `image.web.tag`.
- **Compose:** set `API_IMAGE` and `WEB_IMAGE` to the previous tags (`docker images agentcanvas-api` lists them; or
  build the previous commit under its own tag), then `SKIP_BACKUP=1 infra/scripts/upgrade.sh` (no downtime), or
  `docker compose -f infra/compose.prod.yml --env-file infra/.env.prod up -d --wait`. Images older than the release
  that added this section run a bare `alembic upgrade head` as their migration step, which fails on the newer
  database; start those with `up -d --wait --no-deps api web`, which skips it. (`helm rollback` runs no migration Job.)
- **Check** that Settings › You › About shows the previous release, then upgrade again once the fix is out.
- **Downgrading the schema** is rarely needed, and only when a release's notes say its migrations do not work with
  the release before. It can drop data the newer columns hold, so take a backup first, and run it with the **newer**
  image (only it has those migrations' downgrade steps), down to the revision the previous image reports with
  `alembic heads`: for example `docker compose -f infra/compose.prod.yml --env-file infra/.env.prod run --rm migrate
  alembic downgrade <revision>`, then roll back the images.
- **When data is damaged**, restore the backup taken before the upgrade ([Backups](#backups)).

## Scaling

- **API:** stateless; add replicas for more concurrent runs and requests (`API_REPLICAS` in `infra/.env.prod`, then
  `up -d`; `api.replicas` in Helm). Each replica adds up to 50 database connections: check `max_connections` (see
  Database connections above). Replicas share the workspaces volume (in Kubernetes a ReadWriteMany one).
- **Sandbox:** each sandbox container runs one call at a time; add `SANDBOX_REPLICAS` / `sandbox.replicas` when
  workspace code waits for a free sandbox ("every sandbox was busy"), or let Kubernetes do it (below). A busy
  sandbox answers a new call at once with "busy" instead of making it wait behind the running one, and the API
  tries again with a growing pause (a tenth of a second, doubling to 2 s) on a new connection, which may reach a free
  one, for up to 60 s. In Kubernetes a busy pod is also not ready (`/readyz`; `/healthz` is the liveness check), so
  the Service sends new calls only to free pods; with every pod busy there is none to connect to, and the API keeps
  trying until one is free.

### Scaling the sandbox in Kubernetes

`sandbox.autoscaling.enabled: true` makes a HorizontalPodAutoscaler that follows what the sandbox is asked for:
the slots in use (`agentcanvas_sandbox_slots_busy`, one per pod) and the calls waiting for a free one
(`agentcanvas_sandbox_waiting`, from the API and worker pods), aiming at `targetBusy` (0.7: seven pods busy out of
ten) between `minReplicas` (2) and `maxReplicas` (20). Kubernetes reads those metrics from an adapter such as
prometheus-adapter: serve `agentcanvas_sandbox_slots_busy` as a pods metric and `agentcanvas_sandbox_waiting` (summed)
as an external one. With KEDA installed, `sandbox.keda.enabled: true` and `sandbox.keda.serverAddress` (your
Prometheus) make a ScaledObject that reads Prometheus itself, with no adapter. Both need `observability.metrics.enabled`
(on by default): each sandbox pod serves its metrics on port 8091 (`AGENTCANVAS_SANDBOX_METRICS_PORT`), the only port
its NetworkPolicy opens to the scraper's namespace, through the pod annotations or a PodMonitor
(`observability.serviceMonitor.enabled`).

Good to know:

- A pod that leaves (scaled down, replaced in an upgrade) finishes the call it runs first:
  `sandbox.terminationGracePeriodSeconds` is 660, a call's longest time limit (600 s) and a minute. Kubernetes
  removes pods that are not ready first, and a busy pod is one, so scaling down is slow on purpose (one pod a minute,
  after five quiet minutes). A local app connector's session in a pod that leaves ends with it, and starts again in
  another pod at its next use.
- While every sandbox pod is busy, none is ready: the API's `/readyz` then lists the sandbox in `degraded` (it does
  not make the API unready), `helm test` reports the sandbox unreachable, and a node drain waits for one to be free
  (the PodDisruptionBudget).
- The alert `AgentCanvasSandboxSaturated` fires when calls wait more than 10 s for a sandbox (p95) or give up
  ([runbooks](operations.md#runbooks)).

### Hardening the sandbox pods

The sandbox pods run as a user without privileges, with no capabilities, a read-only root file system, the
container runtime's seccomp profile, and no host process or IPC namespace (`hostPID` and `hostIPC` false). After each
call the service ends every process the call left and empties `/tmp`, `/dev/shm` (a memory volume of
`sandbox.shmSize`, 64Mi; raise it for a browser), `/dev/mqueue` and System V shared memory, semaphores and queues.
The code it runs cannot stop it with a signal: the service acts only on signals from outside its container (the
kubelet), so it must stay its container's PID 1 (no `init` before it). Stronger isolation, when your cluster offers it:

| Value | What it does |
|---|---|
| `sandbox.runtimeClassName` | A RuntimeClass such as `gvisor` (runsc) or `kata`: a kernel of the sandbox's own between workspace code and the node's. The cluster must offer it (GKE Sandbox, a containerd runtime handler) |
| `sandbox.seccompProfile` | `type: Localhost` with `localhostProfile: agentcanvas/sandbox-seccomp.json` uses the profile the chart ships in `files/sandbox-seccomp.json`: the runtime's default, less `ptrace`, reading or writing other processes' memory, `io_uring`, `personality` and new namespaces. Copy it to `/var/lib/kubelet/seccomp/agentcanvas/` on each sandbox node first (a node image, a DaemonSet of your own, or the Security Profiles Operator); a pod whose profile is missing does not start. Default `RuntimeDefault` |
| `sandbox.hostUsers: false` | A user namespace per pod (Kubernetes 1.30 or later with user namespaces on, and a runtime that supports them): a process that escaped the container is nobody on the node |

With `AGENTCANVAS_SCRIPT_EXECUTION=docker`, each call's container gets its own IPC namespace (`--ipc private`);
`AGENTCANVAS_SANDBOX_DOCKER_RUNTIME=runsc` runs it with gVisor (registered as a runtime of the Docker daemon) and
`AGENTCANVAS_SANDBOX_DOCKER_SECCOMP=agentcanvas` with the same seccomp profile (or a profile file's path).
- **Web:** nginx only; two replicas are plenty for most teams (`web.replicas`).

### Postgres major versions

The compose files pin `pgvector/pgvector:pg16` by digest; a new digest of the same major version (security fixes) is
a plain image update. A new **major** version (pg17) cannot start on pg16's data directory. With compose: take a
backup (`infra/scripts/backup.sh`), stop the stack, move the `pgdata` volume aside (do not delete it until the new
version runs), set `POSTGRES_IMAGE` to the new major version's image, start Postgres alone, and restore the dump with
`infra/scripts/restore.sh` (it creates the API's role on the new server first and runs the migrations afterwards). The pgvector extension must exist
in the new image (the `pgvector/pgvector` images have it). With managed Postgres, use the provider's major-version
upgrade, after a snapshot.

## Azure Key Vault and Vault Transit

Neither needs an extra package. Their credentials come from the environment, with the names the vendors' own tools
use:

| Key | Credentials |
|---|---|
| `azure:https://<vault>.vault.azure.net/keys/<name>` (or a Managed HSM, `…managedhsm.azure.net`) | a client secret (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`); AKS workload identity (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_FEDERATED_TOKEN_FILE`, which the workload identity webhook sets); or, with none of these, the VM's or pod's managed identity (`AZURE_CLIENT_ID` picks a user-assigned one). The key is an RSA key; data keys are wrapped with RSA-OAEP-256. A version at the end of the address pins one; without it the newest wraps and the version that wrapped each data key unwraps it |
| `vault:<mount>/<key>`, e.g. `vault:transit/agentcanvas` | `VAULT_ADDR` (and `VAULT_NAMESPACE`, `VAULT_CACERT` when you use them), then `VAULT_TOKEN`, or Kubernetes auth: `VAULT_K8S_ROLE` (and `VAULT_K8S_AUTH_PATH`, default `kubernetes`; the service account token from `VAULT_K8S_TOKEN_FILE`, default the pod's own). A token refused early (revoked) is replaced by logging in again once. Its policy needs `update` on `<mount>/encrypt/<key>` and `<mount>/decrypt/<key>`, and not `create`: with `create`, Vault makes a key that does not exist, so a mistyped key name would be accepted (or turn that off for the mount: `vault write <mount>/config/keys disable_upsert=true`) |

The same credentials reach the keys organisation admins name as their own (`AGENTCANVAS_KMS_ORG_KEYS`, BYOK):
an Azure key must be on a Key Vault or Managed HSM address, and a Vault key is always on this server's
`VAULT_ADDR`, so a key reference cannot send the server's credentials anywhere else. Unwrapped data keys are kept in
memory for `AGENTCANVAS_KMS_CACHE_S` seconds (300): a revoked key stops working within that time.

## Rotating the secrets master key

Set the new key in `AGENTCANVAS_KMS_KEY`, keep the old one in `AGENTCANVAS_KMS_PREVIOUS_KEYS` (a JSON list, e.g.
`["file:/run/secrets/old-master.key"]`), then run `python -m agentcanvas.security.kms rewrap` in an API container.
When every organisation's key is re-wrapped (the command prints how many it changed; run it again and it prints 0),
remove the old key. Organisations that use their own key keep it; their admins re-wrap with **Wrap again**. The
same command moves share links kept in clear before this release onto their hashed and encrypted form (each link
also moves on its own when a builder next opens its settings).

## Rotating `AGENTCANVAS_SECRET_KEY`

With `AGENTCANVAS_KMS_KEY` empty, the master key of project secrets is derived from `AGENTCANVAS_SECRET_KEY` (a
staging or production server logs `kms.derived_from_secret_key` at startup to say so). Changing the secret key
alone then makes every organisation's secrets unreadable: the API still starts, but logs
`secret.org_key_unreadable` for each organisation, and runs that need a secret fail. Keep the old secret key as a
previous master key while you move to the new one:

1. With the old secret key still deployed, run `python -m agentcanvas.security.kms rewrap` once. Secrets saved
   before envelope encryption (v0.3.0) are read with the secret key itself; this moves them onto their
   organisation's data key, which the next steps keep readable.
2. Write the old secret key, exactly as it is set now and with nothing else, to a file the API containers can
   read, e.g. a mounted secret at `/run/secrets/old-secret-key`. A key file is read as one line, so the old key must
   be at least 32 characters (production refuses shorter ones).
3. Choose the master key from now on. Best: a key file (`file:/run/secrets/master.key`, 32+ random characters) or
   your cloud KMS (`aws:…`, `gcp:…`) in `AGENTCANVAS_KMS_KEY`, so the secret key and the master key are separate.
   Otherwise leave `AGENTCANVAS_KMS_KEY` empty and the new secret key becomes the master key.
4. Deploy with the new `AGENTCANVAS_SECRET_KEY`, that `AGENTCANVAS_KMS_KEY`, and
   `AGENTCANVAS_KMS_PREVIOUS_KEYS=["file:/run/secrets/old-secret-key"]`. Every replica reads secrets with either key.
5. Run `python -m agentcanvas.security.kms rewrap` in an API container, then again to see `re-wrapped 0`.
6. Remove `AGENTCANVAS_KMS_PREVIOUS_KEYS` and the old key file, and roll the API once more.
