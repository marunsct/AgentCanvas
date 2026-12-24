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

  database_host           = google_sql_database_instance.this.private_ip_address
  database_port           = 5432
  database_name           = google_sql_database.this.name
  database_owner_user     = google_sql_user.owner.name
  database_owner_password = random_password.database_owner.result
  database_sslmode        = "require"
  app_db_user             = "agentcanvas_app"

  kms_key                 = "gcp:${google_kms_crypto_key.master.id}"
  create_secrets          = var.create_secrets
  existing_secret         = var.existing_secret
  migrate_existing_secret = var.migrate_existing_secret
  extra_secret_env = merge(
    {
      AGENTCANVAS_BLOB_S3_ACCESS_KEY_ID     = google_storage_hmac_key.api.access_id
      AGENTCANVAS_BLOB_S3_SECRET_ACCESS_KEY = google_storage_hmac_key.api.secret
    },
    var.extra_secret_env,
  )

  cloud_values = templatefile("${path.module}/cloud-values.yaml.tftpl", {
    service_account_name = var.service_account_name
    google_account       = google_service_account.api.email
    bucket               = google_storage_bucket.blob.name
  })
  extra_values = var.extra_values

  # the Kubernetes service account may act as the Google one, and it may use the key and the bucket, before the
  # first pod asks
  depends_on = [
    google_service_account_iam_member.workload_identity,
    google_kms_crypto_key_iam_member.api,
    google_storage_bucket_iam_member.api,
  ]
}
