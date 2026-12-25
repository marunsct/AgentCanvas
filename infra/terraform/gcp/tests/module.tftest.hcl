# terraform test with mocked providers: nothing reaches Google Cloud or a cluster, no credentials are needed
# (scripts/terraform-check.sh, ci.yml `terraform`).

mock_provider "google" {
  mock_data "google_storage_project_service_account" {
    defaults = {
      email_address = "service-123456789012@gs-project-accounts.iam.gserviceaccount.com"
    }
  }
  # as Google names it: the provider checks its form when the Workload Identity binding names it
  mock_resource "google_service_account" {
    defaults = {
      name  = "projects/acme-prod/serviceAccounts/test-agentcanvas-api@acme-prod.iam.gserviceaccount.com"
      email = "test-agentcanvas-api@acme-prod.iam.gserviceaccount.com"
    }
  }
}
mock_provider "kubernetes" {}
mock_provider "helm" {}
mock_provider "random" {}

variables {
  name           = "test"
  project_id     = "acme-prod"
  region         = "europe-west1"
  network_id     = "projects/acme-prod/global/networks/default"
  chart_version  = "1.2.3"
  oidc_issuer    = "https://login.example.com/realms/acme"
  oidc_audience  = "agentcanvas"
  oidc_client_id = "agentcanvas"
}

run "the_database_is_private_encrypted_in_transit_and_kept" {
  command = plan

  assert {
    condition     = !google_sql_database_instance.this.settings[0].ip_configuration[0].ipv4_enabled
    error_message = "the database must have no public address"
  }
  assert {
    condition     = google_sql_database_instance.this.settings[0].ip_configuration[0].ssl_mode == "ENCRYPTED_ONLY"
    error_message = "the database must refuse connections without TLS"
  }
  assert {
    condition     = google_sql_database_instance.this.settings[0].availability_type == "REGIONAL"
    error_message = "the database must have a standby in another zone"
  }
  assert {
    condition     = google_sql_database_instance.this.settings[0].backup_configuration[0].point_in_time_recovery_enabled
    error_message = "point-in-time recovery must be on"
  }
  assert {
    condition     = google_sql_database_instance.this.deletion_protection
    error_message = "the database must refuse deletion"
  }
}

run "the_bucket_is_private_versioned_and_kept" {
  command = plan

  assert {
    condition     = google_storage_bucket.blob.public_access_prevention == "enforced" && google_storage_bucket.blob.uniform_bucket_level_access
    error_message = "the bucket must never be public"
  }
  assert {
    condition     = google_storage_bucket.blob.versioning[0].enabled && !google_storage_bucket.blob.force_destroy
    error_message = "the bucket must keep versions and survive a destroy"
  }
  assert {
    condition     = google_kms_crypto_key.master.rotation_period == "7776000s"
    error_message = "the master key rotates every 90 days"
  }
}

run "only_the_release_service_account_acts_as_the_google_one" {
  command = plan

  assert {
    condition     = google_service_account_iam_member.workload_identity.member == "serviceAccount:acme-prod.svc.id.goog[agentcanvas/agentcanvas-api]"
    error_message = "Workload Identity must bind only agentcanvas/agentcanvas-api"
  }
  assert {
    condition     = length(google_project_iam_member.vertex) == 0
    error_message = "no model access unless allow_vertex_ai"
  }
}

run "the_chart_gets_the_account_the_bucket_and_its_key" {
  command = apply

  assert {
    condition     = yamldecode(output.chart_values[1]).api.serviceAccount.annotations["iam.gke.io/gcp-service-account"] == google_service_account.api.email
    error_message = "the service account must name the Google service account"
  }
  assert {
    condition     = yamldecode(output.chart_values[1]).blobStore.s3.endpoint == "https://storage.googleapis.com"
    error_message = "the blob store must be Cloud Storage's S3-compatible API"
  }
  assert {
    condition     = yamldecode(output.chart_values[0]).ingress.enabled == false
    error_message = "no host name, no Ingress"
  }
}

run "a_long_name_is_refused" {
  command = plan

  variables {
    name = "much-too-long-name"
  }

  expect_failures = [var.name]
}
