# AgentCanvas on an existing EKS cluster: RDS for PostgreSQL, an S3 bucket for attached files, workspaces and
# backups, two KMS keys (the master key that wraps each organisation's data key, and one for the database and the
# bucket at rest), an IAM role for the API's service account (IRSA), and the Helm release from the OCI chart.
# docs/user-guide/reference-architectures.md explains each choice.

variable "name" {
  description = "Prefix of every resource name (lowercase letters, digits, hyphens), e.g. prod."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.name))
    error_message = "name: 2 to 21 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "tags" {
  description = "Tags for every AWS resource."
  type        = map(string)
  default     = {}
}

# --- the cluster (it exists already)

variable "vpc_id" {
  description = "The cluster's VPC."
  type        = string
}

variable "oidc_provider_arn" {
  description = "ARN of the cluster's IAM OIDC provider (aws_iam_openid_connect_provider), for IRSA."
  type        = string
}

variable "oidc_issuer_url" {
  description = "The cluster's OIDC issuer URL (aws_eks_cluster identity[0].oidc[0].issuer)."
  type        = string
}

variable "database_subnet_ids" {
  description = "Private subnets for the database, in two or more availability zones."
  type        = list(string)
}

variable "database_client_security_group_ids" {
  description = "Security groups whose members may reach Postgres: the cluster security group, or your nodes' groups."
  type        = list(string)
}

# --- the database

variable "postgres_major_version" {
  description = "PostgreSQL major version (pgvector is included in RDS from 15)."
  type        = string
  default     = "16"
}

variable "database_instance_class" {
  description = "RDS instance class (docs/user-guide/reference-architectures.md has sizes)."
  type        = string
  default     = "db.r6g.large"
}

variable "database_storage_gb" {
  description = "Initial storage."
  type        = number
  default     = 100
}

variable "database_max_storage_gb" {
  description = "Storage autoscaling ceiling."
  type        = number
  default     = 1000
}

variable "database_multi_az" {
  description = "A synchronous standby in another availability zone, failed over to automatically."
  type        = bool
  default     = true
}

variable "database_backup_retention_days" {
  description = "Automated backups and point-in-time recovery window (1-35)."
  type        = number
  default     = 14

  validation {
    condition     = var.database_backup_retention_days >= 1 && var.database_backup_retention_days <= 35
    error_message = "database_backup_retention_days: 1 to 35 (0 would turn point-in-time recovery off)."
  }
}

variable "deletion_protection" {
  description = "Refuse to delete the database (turn off only to tear a test installation down)."
  type        = bool
  default     = true
}

# --- keys, bucket, identity

variable "bucket_name" {
  description = "S3 bucket for attached files, workspaces and backups; null: <name>-agentcanvas-<random>."
  type        = string
  default     = null
}

variable "kms_multi_region" {
  description = "Make both KMS keys multi-Region, so a warm standby in another Region can have replicas of them."
  type        = bool
  default     = false
}

variable "allow_bedrock" {
  description = "Let the API's role call Amazon Bedrock models (bedrock:InvokeModel*)."
  type        = bool
  default     = false
}

# --- the release

variable "namespace" {
  description = "Kubernetes namespace."
  type        = string
  default     = "agentcanvas"
}

variable "create_namespace" {
  description = "Create the namespace."
  type        = bool
  default     = true
}

variable "release_name" {
  description = "Helm release name."
  type        = string
  default     = "agentcanvas"
}

variable "service_account_name" {
  description = "The API's Kubernetes service account (the chart creates it; the IAM role trusts only it)."
  type        = string
  default     = "agentcanvas-api"
}

variable "chart_repository" {
  description = "OCI registry of the chart (a mirror for air-gapped installs), or null with chart = a local path."
  type        = string
  default     = "oci://ghcr.io/marunsct/charts"
}

variable "chart" {
  description = "Chart name, or a local path with chart_repository = null."
  type        = string
  default     = "agentcanvas"
}

variable "chart_version" {
  description = "AgentCanvas release to install, e.g. 1.2.3 (upgrade by changing it; read the upgrade notes first)."
  type        = string
}

variable "helm_timeout_seconds" {
  description = "How long helm waits (the migration Job runs first)."
  type        = number
  default     = 900
}

variable "hostname" {
  description = "Public host name, e.g. agentcanvas.example.com; empty: no Ingress."
  type        = string
  default     = ""
}

variable "ingress_class_name" {
  description = "IngressClass (e.g. nginx, or alb with the AWS Load Balancer Controller and its annotations in extra_values)."
  type        = string
  default     = "nginx"
}

variable "tls_secret_name" {
  description = "Secret with the certificate for hostname (cert-manager); empty: TLS ends before the Ingress."
  type        = string
  default     = ""
}

variable "oidc_issuer" {
  description = "Sign-in: the OpenID Connect issuer, e.g. https://login.example.com/realms/acme."
  type        = string
}

variable "oidc_audience" {
  description = "Sign-in: the access tokens' audience."
  type        = string
}

variable "oidc_client_id" {
  description = "Sign-in: the web app's client id."
  type        = string
}

variable "bootstrap_admin_emails" {
  description = "Become admins of the default organisation on first sign-in."
  type        = list(string)
  default     = []
}

variable "edition" {
  description = "dev (one company's own server) or hosted (organisations that do not trust each other)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "hosted"], var.edition)
    error_message = "edition: dev or hosted."
  }
}

variable "api_replicas" {
  description = "API pods."
  type        = number
  default     = 2
}

variable "worker_enabled" {
  description = "Run the runs in a separate worker tier (values.yaml worker)."
  type        = bool
  default     = true
}

variable "create_secrets" {
  description = "Generate the keys and create the Secrets (they are then in the state). false: bring your own (External Secrets)."
  type        = bool
  default     = true
}

variable "existing_secret" {
  description = "With create_secrets = false: your Secret for the API (values.yaml secrets.existingSecret)."
  type        = string
  default     = ""
}

variable "migrate_existing_secret" {
  description = "With create_secrets = false: your Secret for the migration Job (secrets.migrateExistingSecret)."
  type        = string
  default     = ""
}

variable "extra_secret_env" {
  description = "More keys for the API's Secret, e.g. ANTHROPIC_API_KEY."
  type        = map(string)
  default     = {}
  sensitive   = true
}

variable "extra_values" {
  description = "Your chart values (YAML documents), merged last."
  type        = list(string)
  default     = []
}
