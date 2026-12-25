# The part every cloud shares: the namespace, the two Secrets the chart reads and the Helm release itself. The cloud
# modules (../../aws, ../../gcp, ../../azure) call it with their database, key and identity; it is not meant to be
# called on its own.

variable "name" {
  description = "Helm release name; also the prefix of the Secrets this module creates."
  type        = string
}

variable "namespace" {
  description = "Kubernetes namespace of the release."
  type        = string
}

variable "create_namespace" {
  description = "Create the namespace (false: it exists already)."
  type        = bool
}

variable "labels" {
  description = "Labels for the namespace and the Secrets."
  type        = map(string)
}

variable "chart_repository" {
  description = "Where the chart comes from: the OCI registry of the releases, a mirror, or null with chart set to a local path."
  type        = string
  nullable    = true
}

variable "chart" {
  description = "Chart name in chart_repository, or a path to the chart (infra/helm/agentcanvas) with chart_repository = null."
  type        = string
}

variable "chart_version" {
  description = "Chart version (= the AgentCanvas release, e.g. 1.2.3). Ignored for a local path."
  type        = string
  nullable    = true
}

variable "timeout_seconds" {
  description = "How long helm waits for the release (the migration Job runs first)."
  type        = number
}

variable "hostname" {
  description = "Public host name of AgentCanvas; empty: no Ingress."
  type        = string
}

variable "ingress_class_name" {
  description = "IngressClass of the cluster's ingress controller."
  type        = string
}

variable "tls_secret_name" {
  description = "Secret holding the certificate for hostname (e.g. from cert-manager); empty: no TLS section."
  type        = string
}

variable "oidc_issuer" {
  description = "OpenID Connect issuer for sign-in."
  type        = string
}

variable "oidc_audience" {
  description = "Audience of the access tokens."
  type        = string
}

variable "oidc_client_id" {
  description = "Client id of the web app at the identity provider."
  type        = string
}

variable "bootstrap_admin_emails" {
  description = "Become admins of the default organisation on first sign-in."
  type        = list(string)
}

variable "edition" {
  description = "AGENTCANVAS_EDITION: dev (one company's own server) or hosted (organisations that do not trust each other)."
  type        = string
}

variable "api_replicas" {
  description = "API pods."
  type        = number
}

variable "worker_enabled" {
  description = "Run the runs in a separate worker tier."
  type        = bool
}

variable "database_host" {
  description = "Postgres host."
  type        = string
}

variable "database_port" {
  description = "Postgres port."
  type        = number
}

variable "database_name" {
  description = "Database name."
  type        = string
}

variable "database_owner_user" {
  description = "The owner: runs the migrations and creates app_db_user."
  type        = string
}

variable "database_owner_password" {
  description = "The owner's password."
  type        = string
  sensitive   = true
}

variable "database_sslmode" {
  description = "libpq sslmode of every connection."
  type        = string
}

variable "app_db_user" {
  description = "The ordinary role the API connects as (no superuser, no BYPASSRLS); the migration Job creates it."
  type        = string
}

variable "kms_key" {
  description = "AGENTCANVAS_KMS_KEY: the master key that wraps each organisation's data key."
  type        = string
}

variable "create_secrets" {
  description = "Generate the keys and create both Secrets. false: name your own in existing_secret and migrate_existing_secret."
  type        = bool
}

variable "existing_secret" {
  description = "With create_secrets = false: the Secret with DATABASE_URL, AGENTCANVAS_SECRET_KEY, LANGGRAPH_AES_KEY, ..."
  type        = string
}

variable "migrate_existing_secret" {
  description = "With create_secrets = false: the Secret with MIGRATE_DATABASE_URL, APP_DB_USER and APP_DB_PASSWORD."
  type        = string
}

variable "extra_secret_env" {
  description = "More keys for the API's Secret (bucket credentials, model provider keys)."
  type        = map(string)
  sensitive   = true
}

variable "cloud_values" {
  description = "The cloud module's chart values (YAML), after the common ones."
  type        = string
}

variable "extra_values" {
  description = "Your chart values (YAML documents), last: they win."
  type        = list(string)
}
