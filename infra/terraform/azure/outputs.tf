output "database_fqdn" {
  description = "Postgres host name (private DNS)."
  value       = azurerm_postgresql_flexible_server.this.fqdn
}

output "key_vault_key_id" {
  description = "The master key (AGENTCANVAS_KMS_KEY without its azure: prefix)."
  value       = azurerm_key_vault_key.master.versionless_id
}

output "api_identity_client_id" {
  description = "Client id of the API's managed identity."
  value       = azurerm_user_assigned_identity.api.client_id
}

output "api_identity_principal_id" {
  description = "Principal id of the API's managed identity; grant it an organisation's own key (BYOK) or Azure OpenAI."
  value       = azurerm_user_assigned_identity.api.principal_id
}

output "namespace" {
  description = "Kubernetes namespace."
  value       = module.release.namespace
}

output "release_name" {
  description = "Helm release name (helm test <release_name> -n <namespace> runs the preflight)."
  value       = module.release.release_name
}

output "secret_name" {
  description = "The Secret the API pods read."
  value       = module.release.secret_name
}

output "chart_values" {
  description = "The chart values given to helm, in order (no secrets)."
  value       = module.release.values
}
