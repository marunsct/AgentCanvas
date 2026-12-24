output "database_address" {
  description = "Postgres host name (private)."
  value       = aws_db_instance.this.address
}

output "bucket" {
  description = "The S3 bucket of attached files, workspaces and backups."
  value       = aws_s3_bucket.blob.id
}

output "kms_master_key_arn" {
  description = "The master key (AGENTCANVAS_KMS_KEY without its aws: prefix)."
  value       = aws_kms_key.master.arn
}

output "api_role_arn" {
  description = "The IAM role of the API's service account; grant it an organisation's own key (BYOK) or more models."
  value       = aws_iam_role.api.arn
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
