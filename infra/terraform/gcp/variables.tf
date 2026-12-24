# AgentCanvas on an existing GKE cluster with Workload Identity: Cloud SQL for PostgreSQL on a private address, a
# Cloud Storage bucket for attached files, workspaces and backups, Cloud KMS keys (the master key that wraps each
# organisation's data key, and one for the bucket at rest), a Google service account for the API's Kubernetes service
# account, and the Helm release from the OCI chart. docs/user-guide/reference-architectures.md explains each choice.

variable "name" {
  description = "Prefix of every resource name (lowercase letters, digits, hyphens), e.g. prod."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,12}$", var.name))
    error_message = "name: 2 to 13 lowercase letters, digits or hyphens, starting with a letter (service account ids are short)."
  }
}

variable "labels" {
  description = "Labels for every Google Cloud resource that takes them."
  type        = map(string)
  default     = {}
}

variable "project_id" {
  description = "Google Cloud project of the cluster and of everything this creates."
  type        = string
}

variable "region" {
  description = "Region of the database, the key ring and (by default) the bucket, e.g. europe-west1."
  type        = string
}

# --- the cluster (it exists already)

variable "network_id" {
  description = "The cluster's VPC network (projects/<p>/global/networks/<n>), with private services access set up for Cloud SQL."
  type        = string
}

variable "workload_identity_pool" {
  description = "The cluster's Workload Identity pool; null: <project_id>.svc.id.goog."
  type        = string
  default     = null
}

# --- the database

variable "postgres_major_version" {
  description = "PostgreSQL major version (Cloud SQL includes pgvector)."
  type        = string
  default     = "16"
}

variable "database_tier" {
  description = "Cloud SQL machine type (docs/user-guide/reference-architectures.md has sizes)."
  type        = string
  default     = "db-custom-2-8192"
}

variable "database_disk_gb" {
  description = "Initial disk size; it grows by itself."
  type        = number
  default     = 100
}

variable "database_high_availability" {
  description = "REGIONAL: a synchronous standby in another zone, failed over to automatically."
  type        = bool
  default     = true
}

variable "database_backup_retention_count" {
  description = "Daily backups kept; point-in-time recovery covers the last 7 days."
  type        = number
  default     = 14
}

variable "deletion_protection" {
  description = "Refuse to delete the database (turn off only to tear a test installation down)."
  type        = bool
  default     = true
}

# --- keys, bucket, identity

variable "bucket_name" {
  description = "Cloud Storage bucket for attached files, workspaces and backups; null: <project_id>-<name>-agentcanvas."
  type        = string
  default     = null
}

variable "bucket_location" {
  description = "Bucket location: the region (null), or a dual-region such as EUR4 for a warm standby elsewhere."
  type        = string
  default     = null
}

variable "kms_location" {
  description = "Location of the key ring: the region (null), or a multi-region such as europe, so a warm standby elsewhere can use the same keys."
  type        = string
  default     = null
}

variable "allow_vertex_ai" {
  description = "Let the API's Google service account call Vertex AI models (roles/aiplatform.user)."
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
  description = "The API's Kubernetes service account (the chart creates it; only it may act as the Google service account)."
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
  description = "IngressClass (e.g. nginx, or gce with its annotations in extra_values)."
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
