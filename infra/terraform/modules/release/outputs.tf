output "namespace" {
  description = "Namespace of the release."
  value       = local.namespace
}

output "release_name" {
  description = "Helm release name."
  value       = helm_release.this.name
}

output "secret_name" {
  description = "The Secret the API, worker and backup pods read."
  value       = local.secret_name
}

output "migrate_secret_name" {
  description = "The Secret only the migration Job and the backups read."
  value       = local.migrate_secret_name
}

output "values" {
  description = "The chart values given to helm, in order (no secrets: they are in the Secrets)."
  value       = local.values
}
