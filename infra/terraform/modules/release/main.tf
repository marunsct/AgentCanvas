locals {
  namespace           = var.create_namespace ? kubernetes_namespace_v1.this[0].metadata[0].name : var.namespace
  secret_name         = var.create_secrets ? "${var.name}-secrets" : var.existing_secret
  migrate_secret_name = var.create_secrets ? "${var.name}-migrate" : var.migrate_existing_secret
  database_address    = "${var.database_host}:${var.database_port}/${var.database_name}?sslmode=${var.database_sslmode}"

  # what every cloud sets alike (values.yaml.tftpl); the cloud's own values and yours come after it
  common_values = templatefile("${path.module}/values.yaml.tftpl", {
    edition                = var.edition
    oidc_issuer            = var.oidc_issuer
    oidc_audience          = var.oidc_audience
    oidc_client_id         = var.oidc_client_id
    bootstrap_admin_emails = var.bootstrap_admin_emails
    secret_name            = local.secret_name
    migrate_secret_name    = local.migrate_secret_name
    api_replicas           = var.api_replicas
    worker_enabled         = var.worker_enabled
    ingress_enabled        = var.hostname != ""
    ingress_class_name     = var.ingress_class_name
    hostname               = var.hostname != "" ? var.hostname : "agentcanvas.example.com"
    ingress_tls            = var.tls_secret_name != "" ? [{ secretName = var.tls_secret_name, hosts = [var.hostname] }] : []
  })
  values = concat([local.common_values, var.cloud_values], var.extra_values)
}

resource "kubernetes_namespace_v1" "this" {
  count = var.create_namespace ? 1 : 0

  metadata {
    name   = var.namespace
    labels = var.labels
  }
}

# The keys a restore needs (docs/user-guide/disaster-recovery.md): they live in this state and in the Secret. Keep the
# state in an encrypted remote backend that few people can read, and never let Terraform replace them: a new
# AGENTCANVAS_SECRET_KEY or LANGGRAPH_AES_KEY makes what was encrypted with the old one unreadable.
resource "random_password" "secret_key" {
  count   = var.create_secrets ? 1 : 0
  length  = 64
  special = false
}

resource "random_password" "langgraph_aes_key" {
  count   = var.create_secrets ? 1 : 0
  length  = 32
  special = false
}

resource "random_password" "sandbox_token" {
  count   = var.create_secrets ? 1 : 0
  length  = 48
  special = false
}

resource "random_password" "egress_secret" {
  count   = var.create_secrets ? 1 : 0
  length  = 48
  special = false
}

resource "random_password" "app_db" {
  count   = var.create_secrets ? 1 : 0
  length  = 40
  special = false
}

# Every key becomes an environment variable of the API, worker and backup pods (values.yaml secrets.existingSecret).
# The API connects as the ordinary role, so row-level security applies to it.
resource "kubernetes_secret_v1" "app" {
  count = var.create_secrets ? 1 : 0

  metadata {
    name      = local.secret_name
    namespace = local.namespace
    labels    = var.labels
  }

  type = "Opaque"
  data = merge(
    {
      DATABASE_URL              = "postgresql://${var.app_db_user}:${random_password.app_db[0].result}@${local.database_address}"
      AGENTCANVAS_SECRET_KEY    = random_password.secret_key[0].result
      LANGGRAPH_AES_KEY         = random_password.langgraph_aes_key[0].result
      AGENTCANVAS_SANDBOX_TOKEN = random_password.sandbox_token[0].result
      AGENTCANVAS_EGRESS_SECRET = random_password.egress_secret[0].result
      AGENTCANVAS_KMS_KEY       = var.kms_key
    },
    var.extra_secret_env,
  )
}

# Only the migration Job (and the backups, which dump as the owner) mount this one: the API pods never see the
# owner's password (values.yaml secrets.migrateExistingSecret).
resource "kubernetes_secret_v1" "migrate" {
  count = var.create_secrets ? 1 : 0

  metadata {
    name      = local.migrate_secret_name
    namespace = local.namespace
    labels    = var.labels
  }

  type = "Opaque"
  data = {
    MIGRATE_DATABASE_URL = "postgresql://${urlencode(var.database_owner_user)}:${urlencode(var.database_owner_password)}@${local.database_address}"
    APP_DB_USER          = var.app_db_user
    APP_DB_PASSWORD      = random_password.app_db[0].result
  }
}

resource "helm_release" "this" {
  name       = var.name
  namespace  = local.namespace
  repository = var.chart_repository
  chart      = var.chart
  version    = var.chart_version
  values     = local.values

  # the migration Job runs as a pre-install / pre-upgrade hook before the pods roll; a failed upgrade is left for
  # you to look at (no automatic rollback: a rollback cannot undo a migration)
  wait            = true
  timeout         = var.timeout_seconds
  atomic          = false
  cleanup_on_fail = false
  max_history     = 10

  depends_on = [kubernetes_secret_v1.app, kubernetes_secret_v1.migrate]
}
