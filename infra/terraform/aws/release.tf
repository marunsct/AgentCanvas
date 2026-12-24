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

  database_host           = aws_db_instance.this.address
  database_port           = aws_db_instance.this.port
  database_name           = aws_db_instance.this.db_name
  database_owner_user     = aws_db_instance.this.username
  database_owner_password = random_password.database_owner.result
  database_sslmode        = "require"
  app_db_user             = "agentcanvas_app"

  kms_key                 = "aws:${aws_kms_key.master.arn}"
  create_secrets          = var.create_secrets
  existing_secret         = var.existing_secret
  migrate_existing_secret = var.migrate_existing_secret
  # none: the bucket and the key are reached with the service account's role
  extra_secret_env = var.extra_secret_env

  cloud_values = templatefile("${path.module}/cloud-values.yaml.tftpl", {
    service_account_name = var.service_account_name
    role_arn             = aws_iam_role.api.arn
    s3_endpoint          = "https://s3.${aws_s3_bucket.blob.region}.amazonaws.com"
    s3_region            = aws_s3_bucket.blob.region
    bucket               = aws_s3_bucket.blob.id
  })
  extra_values = var.extra_values

  # the role may use the bucket and the key before the first pod asks
  depends_on = [aws_iam_role_policy.api, aws_s3_bucket_policy.blob, aws_s3_bucket_server_side_encryption_configuration.blob]
}
