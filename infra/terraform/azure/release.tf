module "release" {
  source = "../modules/release"

  name             = var.release_name
  namespace        = var.namespace
  create_namespace = var.create_namespace
  labels           = { "app.kubernetes.io/part-of" = "agentcanvas" }

  chart_repository = var.chart_repository
  chart            = var.chart
  chart_version    = var.chart_version
  timeout_seconds  = var.helm_timeout_seconds

  hostname               = var.hostname
  ingress_class_name     = var.ingress_class_name
  tls_secret_name        = var.tls_secret_name
  oidc_issuer            = var.oidc_issuer
  oidc_audience          = var.oidc_audience
  oidc_client_id         = var.oidc_client_id
  bootstrap_admin_emails = var.bootstrap_admin_emails
  edition                = var.edition
  api_replicas           = var.api_replicas
  worker_enabled         = var.worker_enabled

  database_host           = azurerm_postgresql_flexible_server.this.fqdn
  database_port           = 5432
  database_name           = azurerm_postgresql_flexible_server_database.this.name
  database_owner_user     = azurerm_postgresql_flexible_server.this.administrator_login
  database_owner_password = random_password.database_owner.result
  database_sslmode        = "require"
  app_db_user             = "agentcanvas_app"

  # versionless: wraps with the key's current version (docs/user-guide/deploy.md "Rotating the secrets master key")
  kms_key                 = "azure:${azurerm_key_vault_key.master.versionless_id}"
  create_secrets          = var.create_secrets
  existing_secret         = var.existing_secret
  migrate_existing_secret = var.migrate_existing_secret
  # none: the vault is reached with the managed identity
  extra_secret_env = var.extra_secret_env

  cloud_values = templatefile("${path.module}/cloud-values.yaml.tftpl", {
    service_account_name     = var.service_account_name
    client_id                = azurerm_user_assigned_identity.api.client_id
    workspaces_storage_class = var.workspaces_storage_class != "" ? var.workspaces_storage_class : kubernetes_storage_class_v1.workspaces[0].metadata[0].name
    workspaces_size          = var.workspaces_size
    backup_storage_class     = var.backup_storage_class
  })
  extra_values = var.extra_values

  # pgvector allow-listed before the migration creates it; the identity may unwrap before the first pod asks
  depends_on = [
    azurerm_postgresql_flexible_server_configuration.extensions,
    azurerm_federated_identity_credential.api,
    azurerm_key_vault_access_policy.api,
  ]
}
