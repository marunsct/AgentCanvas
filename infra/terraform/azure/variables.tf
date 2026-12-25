# AgentCanvas on an existing AKS cluster with Workload Identity: Azure Database for PostgreSQL flexible server in a
# delegated subnet, Azure Key Vault with the master key that wraps each organisation's data key, a user-assigned
# managed identity for the API's Kubernetes service account, Azure Files (NFS) for the shared workspaces volume, and
# the Helm release from the OCI chart. Attached files stay in the database: Azure Blob Storage does not speak the S3
# protocol (bring an S3-compatible store through extra_values if you have one). docs/user-guide/reference-architectures.md
# explains each choice.

variable "name" {
  description = "Prefix of every resource name (lowercase letters, digits, hyphens), e.g. prod."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,10}$", var.name))
    error_message = "name: 2 to 11 lowercase letters, digits or hyphens, starting with a letter (Key Vault names are short)."
  }
}

variable "tags" {
  description = "Tags for every Azure resource."
  type        = map(string)
  default     = {}
}

variable "resource_group_name" {
  description = "Resource group for everything this creates (it exists already)."
  type        = string
}

variable "location" {
  description = "Azure region; null: the resource group's."
  type        = string
  default     = null
}

# --- the cluster (it exists already)

variable "aks_oidc_issuer_url" {
  description = "The cluster's OIDC issuer URL (azurerm_kubernetes_cluster oidc_issuer_url; needs oidc_issuer_enabled and workload_identity_enabled)."
  type        = string
}

variable "database_subnet_id" {
  description = "A subnet delegated to Microsoft.DBforPostgreSQL/flexibleServers, in the cluster's virtual network or one peered to it."
  type        = string
}

variable "database_private_dns_zone_id" {
  description = "A private DNS zone ending in .postgres.database.azure.com, linked to the cluster's virtual network."
  type        = string
}

# --- the database

variable "postgres_major_version" {
  description = "PostgreSQL major version."
  type        = string
  default     = "16"
}

variable "database_sku" {
  description = "Flexible server SKU (docs/user-guide/reference-architectures.md has sizes)."
  type        = string
  default     = "GP_Standard_D2ds_v5"
}

variable "database_storage_mb" {
  description = "Storage; it grows by itself."
  type        = number
  default     = 131072
}

variable "database_zone" {
  description = "Availability zone of the primary."
  type        = string
  default     = "1"
}

variable "database_high_availability" {
  description = "A zone-redundant standby, failed over to automatically."
  type        = bool
  default     = true
}

variable "database_standby_zone" {
  description = "Availability zone of the standby."
  type        = string
  default     = "2"
}

variable "database_backup_retention_days" {
  description = "Backups and point-in-time recovery window (7-35)."
  type        = number
  default     = 14

  validation {
    condition     = var.database_backup_retention_days >= 7 && var.database_backup_retention_days <= 35
    error_message = "database_backup_retention_days: 7 to 35."
  }
}

variable "deletion_protection" {
  description = "A CanNotDelete lock on the database server (remove it only to tear a test installation down)."
  type        = bool
  default     = true
}

variable "database_geo_redundant_backup" {
  description = "Keep the backups in the paired region too (restore there after a regional outage)."
  type        = bool
  default     = true
}

# --- keys, storage, identity

variable "key_vault_sku" {
  description = "premium: the master key is HSM-protected (RSA-HSM); standard: software-protected (RSA)."
  type        = string
  default     = "premium"

  validation {
    condition     = contains(["premium", "standard"], var.key_vault_sku)
    error_message = "key_vault_sku: premium or standard."
  }
}

variable "key_vault_allowed_ips" {
  description = "With key_vault_allowed_subnet_ids: the only addresses that reach the vault (the cluster's egress IPs, your own). Both empty: the vault takes calls from anywhere, with authentication."
  type        = list(string)
  default     = []
}

variable "key_vault_allowed_subnet_ids" {
  description = "Subnets (with the Microsoft.KeyVault service endpoint) that reach the vault, e.g. the cluster's node subnet."
  type        = list(string)
  default     = []
}

variable "workspaces_storage_class" {
  description = "StorageClass of the shared workspaces volume (ReadWriteMany); empty: create agentcanvas-files-nfs (Azure Files premium over NFS)."
  type        = string
  default     = ""
}

variable "workspaces_size" {
  description = "Size of the workspaces volume (Azure Files premium starts at 100Gi)."
  type        = string
  default     = "100Gi"
}

variable "workspaces_files_sku" {
  description = "Azure Files SKU of agentcanvas-files-nfs: Premium_ZRS (zone-redundant) where the region offers it, else Premium_LRS."
  type        = string
  default     = "Premium_ZRS"
}

variable "backup_storage_class" {
  description = "StorageClass of the backups volume."
  type        = string
  default     = "managed-csi-premium"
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
  description = "The API's Kubernetes service account (the chart creates it; only it may use the managed identity)."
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
  description = "IngressClass (e.g. nginx, or azure-application-gateway with AGIC)."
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
