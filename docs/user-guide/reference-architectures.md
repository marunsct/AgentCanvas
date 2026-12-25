# Reference architectures

Four tested shapes for running AgentCanvas, from one server to two regions, and one without internet access. Each
says what runs where, what survives which failure, and how long a recovery takes. For Kubernetes on AWS, Google Cloud
and Azure there is Terraform that builds the cloud parts and installs the chart (`infra/terraform`).

| Arrangement | For | Survives | RPO / RTO | Shared volume |
|---|---|---|---|---|
| [Compose on one server](#1-compose-on-one-server) | a team, a pilot | a process crash | 24 h / 15–60 min | no |
| [High availability in one region](#2-high-availability-in-one-region) | a company | a pod, a node, a zone | minutes / 30–60 min | no (Azure: Azure Files) |
| [Two regions with a warm standby](#3-two-regions-with-a-warm-standby) | a service others rely on | a region | seconds to a minute / 10–20 min | no |
| [Air-gapped](#4-air-gapped) | no internet access | as the shape it copies | as the shape it copies | as the shape it copies |

RPO is how much work you may lose; RTO is how long until people work again. The numbers come from
[Backups and disaster recovery](disaster-recovery.md#recovery-point-and-time): rehearse your own.

## 1. Compose on one server

```text
            people ──HTTPS──▶ your proxy or load balancer (TLS)
                                        │
   ┌──────────── one host (Docker Compose, infra/compose.prod.yml) ─────────────┐
   │   web (nginx) ──▶ api ──▶ postgres 16 + pgvector                            │
   │                    │  └─▶ sandbox ──▶ egress proxy ──▶ allowed hosts only   │
   │                    └─▶ workspaces volume (git)                              │
   └────────────────────────────────────────────────────────────────────────────┘
        nightly backup.sh ──▶ a copy off the host (and the keys, kept apart)
```

Everything on one machine: [Deploy, Option 1](deploy.md#option-1-docker-compose-on-one-host). A restart of the API
hands its runs over and resumes them. The host is the single point of failure: plan for losing it by keeping the
nightly backup and the keys (`AGENTCANVAS_SECRET_KEY`, `LANGGRAPH_AES_KEY`, the master key) somewhere else, and by
rehearsing a restore on another machine. Move on when people cannot wait an hour for a rebuild, or when one machine
no longer runs the runs you have.

## 2. High availability in one region

```text
                         people ──HTTPS──▶ load balancer ──▶ ingress controller
                                                                  │
  ┌──────────── Kubernetes, nodes in 3 zones ─────────────────────▼───────────────────────────┐
  │  web ×2 ──▶ api ×2+ (answer requests, check and save runs) ──LISTEN/NOTIFY──▶ workers ×2+   │
  │                │                                                              │             │
  │                │        sandbox pool (one call per pod) ◀─────────────────────┤             │
  │                │              └─▶ egress proxy ──▶ allowed hosts only         │             │
  │   service account ── cloud identity (no keys in pods) ────────────────────────┘             │
  └────────┬──────────────────────────────┬──────────────────────────────┬─────────────────────┘
           ▼                              ▼                              ▼
   managed Postgres, standby       bucket: files, workspace        KMS key: wraps each
   in another zone, PITR           bundles, nightly backups        organisation's data key
```

- **Pods.** The API, workers, web, sandbox and egress pods each run two or more replicas spread across zones, with a
  disruption budget, so a node drain or a zone outage leaves the others serving. The worker tier runs the runs
  ([Operations: a separate worker tier](operations.md#a-separate-worker-tier)); any API pod streams any run.
- **Database.** A managed Postgres 16 with a synchronous standby in another zone and point-in-time recovery: it
  fails over by itself in a minute or two, and a mistake can be undone to the minute. The API connects as an
  ordinary role, so row-level security applies to it; only the migration Job and the backups use the owner.
- **No shared volume.** Attached files, every workspace (as git bundles) and the nightly backups go to one bucket
  ([Operations: workspaces without a shared volume](operations.md#workspaces-without-a-shared-volume)). On Azure,
  whose Blob Storage does not speak the S3 protocol, the workspaces are an Azure Files share over NFS and files stay
  in the database.
- **Keys.** The master key lives in the cloud's key service and never leaves it; the pods reach it, and the bucket,
  through their service account's cloud identity (AWS IRSA, GKE Workload Identity, AKS Workload Identity), so no
  cloud credential sits in a Secret (except Google's bucket key, below).

Where to start sizing it (measure your own load and adjust):

| Size | Runs at once (8 per worker, the default) | API | Workers | Sandbox | Database |
|---|---|---|---|---|---|
| Small | up to 16 | 2 × 0.5 CPU, 1 GiB | 2 × 1 CPU, 2 GiB | 4 pods | 2 vCPU, 8 GiB |
| Medium | up to 80 | 3 × 1 CPU, 2 GiB | 4–10, autoscaled on the runs | 8–20, autoscaled | 4 vCPU, 16 GiB |
| Large | up to 240 | 4–6, autoscaled | 10–30, autoscaled | 20+, autoscaled | 8+ vCPU, 32+ GiB, a read replica |

Workers whose runs mostly wait for a model hold about 50 each (`worker.maxRunsPerServer: 50`), six times as many:
[Sizing](sizing.md) has the arithmetic, database connections included.

### With Terraform

`infra/terraform` has a module per cloud and an example that uses it. Each module expects a cluster you already have
(with an ingress controller, and cert-manager if the ingress should hold the certificate), creates the cloud parts,
two Kubernetes Secrets and the Helm release from the [published chart](releases.md):

| | AWS (`infra/terraform/aws`) | Google Cloud (`infra/terraform/gcp`) | Azure (`infra/terraform/azure`) |
|---|---|---|---|
| Cluster | EKS with an IAM OIDC provider | GKE with Workload Identity, private services access | AKS with OIDC issuer and Workload Identity |
| Database | RDS for PostgreSQL, Multi-AZ, TLS only, PITR 14 days | Cloud SQL, regional, private address only, TLS only, PITR 7 days | Flexible server in a delegated subnet, zone-redundant, geo-redundant backups, pgvector allow-listed |
| Files, workspaces, backups | S3 bucket: private, versioned, TLS only, encrypted with its own KMS key | Cloud Storage bucket: private, versioned, its own Cloud KMS key; reached with an HMAC key | files in the database; workspaces on Azure Files (NFS); backups on a disk |
| Master key | KMS key, yearly rotation (`aws:` key ARN) | Cloud KMS key, 90-day rotation (`gcp:` key name) | Key Vault key, HSM-protected with the premium vault (`azure:` key URL) |
| Identity | IAM role that trusts only the release's service account | Google service account bound to only that service account | Managed identity with a federated credential for only that service account |
| Kept from deletion | deletion protection, final snapshot, keys wait 30 days | deletion protection; keys can never be deleted | a delete lock on the server; vault purge protection |

To install:

1. Copy `infra/terraform/examples/aws`, `infra/terraform/examples/gcp` or `infra/terraform/examples/azure` into your
   own infrastructure repository and point its `source` at a copy of the module (or at this repository with a tag,
   `git::https://github.com/marunsct/AgentCanvas.git//infra/terraform/aws?ref=v1.2.3`).
2. Fill in `terraform.tfvars` from `terraform.tfvars.example`: the cluster, the release (`chart_version`), the host
   name, and sign-in (your identity provider's issuer and client id).
3. Choose a state backend (the example shows one, commented out): **the state holds the installation's keys and the
   database passwords**, so keep it encrypted, versioned and readable by few people.
4. `terraform init`, `terraform plan`, `terraform apply`. The migration Job runs before the pods start.
5. Check it: `helm test agentcanvas -n agentcanvas --logs` runs the preflight in the cluster.
6. Register `<https://your host>/auth/callback` with your identity provider.

To upgrade, read the [upgrade notes](upgrade-notes/index.md), change `chart_version` and apply: the pre-upgrade
backup and the migration Job run first. Any chart value goes in `extra_values` (YAML), merged last, so you can turn
on autoscaling, a ServiceMonitor or the sandbox's gVisor runtime without changing the module. More secrets (model
provider keys) go in `extra_secret_env`.

**Bring your own Secrets.** With `create_secrets = false` the module creates no keys and no Secrets: name yours in
`existing_secret` and `migrate_existing_secret` (for example from your secret manager through External Secrets),
with the keys [values.yaml](deploy.md#option-2-kubernetes-with-helm) lists. On Google Cloud, add the bucket's HMAC
key (`AGENTCANVAS_BLOB_S3_ACCESS_KEY_ID` and `_SECRET_ACCESS_KEY`) to yours.

**Never let Terraform replace the keys.** A new `AGENTCANVAS_SECRET_KEY` or `LANGGRAPH_AES_KEY` makes what was
encrypted with the old one unreadable, and a deleted master key makes every organisation's secrets unreadable. Read
every plan that wants to replace a `random_password`, a key or the database; rotate the master key as
[Deploy: rotating the secrets master key](deploy.md#rotating-the-secrets-master-key) says.

**Google Cloud's bucket key.** The blob store speaks the S3 protocol, which Cloud Storage answers only with an HMAC
key, so that key (of the API's Google service account, allowed only on the bucket) is in the Secret and the state.
Everything else uses Workload Identity.

**Azure's workspaces.** Git refuses a repository owned by another user, which is how SMB shares show their files, so
the module creates the StorageClass `agentcanvas-files-nfs` (Azure Files premium over NFS, zone-redundant). In a
region without zone-redundant premium files set `workspaces_files_sku = "Premium_LRS"`, or name a ReadWriteMany
class of your own in `workspaces_storage_class`. With an S3-compatible store of your own, set `blobStore` and
`workspaces.storage: object` in `extra_values` instead.

**What the Terraform does not do:** create the cluster, its ingress controller, cert-manager or DNS; set up your
identity provider; install Prometheus. CI checks every module with `terraform fmt`, `validate`, `tflint` and
`terraform test` against mocked providers (`scripts/terraform-check.sh`); nothing is applied to a real cloud there,
so plan carefully the first time.

## 3. Two regions with a warm standby

```text
   region A (serving)                                   region B (standby, scaled to zero)
   ┌──────────────────────────────┐                     ┌──────────────────────────────┐
   │ cluster: api, workers, web,  │                     │ cluster: release installed,  │
   │ sandbox (as architecture 2)  │                     │ api.replicas 0, worker 0     │
   └──────┬───────────────┬───────┘                     └──────┬───────────────┬───────┘
          ▼               ▼                                    ▼               ▼
   Postgres primary ──streaming replication──▶ cross-region replica (promoted on failover)
   bucket ───────────────replication──────────▶ bucket copy (files, workspaces, backups)
   master key ───────────multi-region key / replica──────────▶ same key material
                       DNS or global load balancer moves people to B
```

Architecture 2 in each region, with the data copied across. The standby's release is installed and stopped
(`api.replicas: 0`, `worker.replicas: 0`), pointing at the replica, the copied bucket and the same keys: the same
`AGENTCANVAS_SECRET_KEY` and `LANGGRAPH_AES_KEY` in its Secret, and the same master key. Fail over by promoting the
replica, scaling the release up (the migration Job runs first) and moving the DNS name; the steps are in
[Backups and disaster recovery: a warm standby in another region](disaster-recovery.md#a-warm-standby-in-another-region).

What to add to the module of each cloud for the second region (a second module instance there, with
`create_secrets = false` and the first region's Secrets copied, plus):

- **AWS:** `kms_multi_region = true`, and `aws_kms_replica_key` for both keys in region B (the master key ARN differs
  only in its region: list the replica in `AGENTCANVAS_KMS_PREVIOUS_KEYS` there, or use the replica's ARN as
  `AGENTCANVAS_KMS_KEY` after failing over); an RDS cross-region read replica (`replicate_source_db`); S3 Cross-Region
  Replication from the bucket to region B's.
- **Google Cloud:** a key ring in a multi-region (`kms_location = "europe"`) and a bucket in a matching dual- or
  multi-region (`bucket_location = "EUR4"`), so both regions read the same keys and objects; a Cloud SQL cross-region
  read replica.
- **Azure:** geo-redundant database backups (on by default) restore in the paired region, which gives an RPO of
  about an hour; for seconds, add a cross-region read replica of the flexible server. Key Vault keeps a read-only
  copy in the paired region during an outage; the workspaces share needs a copy too (or move to an S3-compatible
  store and `workspaces.storage: object`).

## 4. Air-gapped

```text
   internet side                     │ air gap │                inside your network
   download the air-gap bundle ──────┼─────────┼──▶ load.sh ──▶ your registry (images + chart)
   terraform providers mirror ───────┼─────────┼──▶ a provider mirror (.terraformrc)
                                     │         │   cluster ──▶ Postgres, an S3-compatible store (MinIO, Ceph),
                                     │         │               Vault Transit or a key file, your identity provider,
                                     │         │               model servers (Ollama, vLLM)
```

Any of the shapes above, with nothing fetched from the internet at install or run time:

- **Images and chart.** Download `agentcanvas-<version>-airgap.tar` (`-airgap-arm64.tar` for arm64 nodes) and verify it
  ([Releases: install without internet access](releases.md#install-without-internet-access-air-gapped)); `load.sh`
  pushes its images to your registry, and the chart is the `.tgz` beside them. With the Terraform, set
  `chart_repository = null` and `chart` to that file (or push the chart to your registry with `helm push` and set
  `chart_repository` to its OCI address), and in `extra_values` the image repositories and `backup.image`, as the
  release page shows.
- **Terraform itself.** `terraform providers mirror` on a connected machine, then a `provider_installation` block in
  the air-gapped machine's `.terraformrc` pointing at that folder.
- **Keys.** A cloud's key service through its private endpoint (AWS and Google Cloud keep working inside a VPC with
  endpoints), or [Vault Transit](deploy.md#azure-key-vault-and-vault-transit), or a `file:` key on a mounted Secret.
- **Models.** Model servers inside your network (`AGENTCANVAS_LOCAL_MODELS_HOST`); the sandbox's egress proxy lets
  workspace code reach only the hosts each project lists.
- **Sign-in.** An OpenID Connect provider inside the network (Keycloak, Microsoft Entra ID through a private link).
