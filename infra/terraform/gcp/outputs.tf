output "database_address" {
  description = "Postgres private address."
  value       = google_sql_database_instance.this.private_ip_address
}

output "bucket" {
  description = "The Cloud Storage bucket of attached files, workspaces and backups."
  value       = google_storage_bucket.blob.name
}

output "kms_master_key_id" {
  description = "The master key (AGENTCANVAS_KMS_KEY without its gcp: prefix)."
  value       = google_kms_crypto_key.master.id
}

output "api_service_account_email" {
  description = "The Google service account of the API; grant it an organisation's own key (BYOK) or more models."
  value       = google_service_account.api.email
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
