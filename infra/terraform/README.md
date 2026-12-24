# Terraform for the reference architectures

AgentCanvas on a Kubernetes cluster you already have, with the cloud's managed database, bucket, key service and
workload identity. What each module builds, why, and how to install, upgrade and run a second region:
[docs/user-guide/reference-architectures.md](../../docs/user-guide/reference-architectures.md).

| Folder | What |
|---|---|
| `aws/` | EKS: RDS for PostgreSQL, S3, KMS, IRSA, the Helm release |
| `gcp/` | GKE: Cloud SQL, Cloud Storage, Cloud KMS, Workload Identity, the Helm release |
| `azure/` | AKS: PostgreSQL flexible server, Key Vault, Workload Identity, Azure Files (NFS), the Helm release |
| `modules/release/` | what the three share: the namespace, the two Secrets, the Helm release (called by the modules above) |
| `examples/<cloud>/` | a root configuration for each: providers, the cluster's details, the module; copy it |

Checks (`scripts/terraform-check.sh`, CI job `terraform`): `terraform fmt -check`, `init -backend=false` and
`validate` in every folder, `tflint`, and `terraform test` in each cloud module with every provider mocked. Nothing
is planned against or applied to a cloud there. `apps/api/tests/test_terraform.py` checks references, module calls,
the chart values against the chart's schema and the safe defaults without terraform.

The state holds the installation's keys and database passwords: keep it in an encrypted backend few people can read.
