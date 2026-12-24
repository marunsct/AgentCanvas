locals {
  prefix = "${var.name}-agentcanvas"
  labels = merge({ "app-kubernetes-io-part-of" = "agentcanvas", "agentcanvas-installation" = var.name }, var.labels)
  pool   = coalesce(var.workload_identity_pool, "${var.project_id}.svc.id.goog")
}

# --- keys. A key ring and its keys can never be deleted in Cloud KMS (only their versions are destroyed), so a
# second installation under the same name needs another name.

resource "google_kms_key_ring" "this" {
  project  = var.project_id
  name     = local.prefix
  location = coalesce(var.kms_location, var.region)
}

# The master key (AGENTCANVAS_KMS_KEY): it wraps each organisation's data key and never leaves Cloud KMS. Rotation
# every 90 days is transparent (a ciphertext names the version that made it).
resource "google_kms_crypto_key" "master" {
  name            = "master"
  key_ring        = google_kms_key_ring.this.id
  purpose         = "ENCRYPT_DECRYPT"
  rotation_period = "7776000s"
  labels          = local.labels
}

# The bucket's objects at rest (customer-managed encryption key).
resource "google_kms_crypto_key" "storage" {
  name            = "storage"
  key_ring        = google_kms_key_ring.this.id
  purpose         = "ENCRYPT_DECRYPT"
  rotation_period = "7776000s"
  labels          = local.labels
}

data "google_storage_project_service_account" "this" {
  project = var.project_id
}

resource "google_kms_crypto_key_iam_member" "gcs" {
  crypto_key_id = google_kms_crypto_key.storage.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${data.google_storage_project_service_account.this.email_address}"
}

# --- the bucket: attached files and organisation exports (blobStore s3, through Cloud Storage's S3-compatible XML
# API with an HMAC key), every workspace's git bundles (workspaces.storage object: no ReadWriteMany volume), and the
# nightly backups under backups/

resource "google_storage_bucket" "blob" {
  project                     = var.project_id
  name                        = coalesce(var.bucket_name, "${var.project_id}-${local.prefix}")
  location                    = coalesce(var.bucket_location, var.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = local.labels

  versioning {
    enabled = true
  }

  encryption {
    default_kms_key_name = google_kms_crypto_key.storage.id
  }

  # an object deleted or overwritten by mistake can be brought back for 30 days
  lifecycle_rule {
    condition {
      days_since_noncurrent_time = 30
    }
    action {
      type = "Delete"
    }
  }

  lifecycle_rule {
    condition {
      age = 7
    }
    action {
      type = "AbortIncompleteMultipartUpload"
    }
  }

  depends_on = [google_kms_crypto_key_iam_member.gcs]
}

# --- the API's identity (Workload Identity): only the release's Kubernetes service account in its namespace may act
# as this Google service account. The API, worker, backup, restore and helm test pods run as it.

resource "google_service_account" "api" {
  project      = var.project_id
  account_id   = "${local.prefix}-api"
  display_name = "AgentCanvas ${var.name} API"
}

resource "google_service_account_iam_member" "workload_identity" {
  service_account_id = google_service_account.api.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${local.pool}[${var.namespace}/${var.service_account_name}]"
}

resource "google_kms_crypto_key_iam_member" "api" {
  crypto_key_id = google_kms_crypto_key.master.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_service_account.api.email}"
}

resource "google_storage_bucket_iam_member" "api" {
  bucket = google_storage_bucket.blob.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "vertex" {
  count = var.allow_vertex_ai ? 1 : 0

  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.api.email}"
}

# The blob store speaks the S3 protocol, which Cloud Storage answers with an HMAC key of the service account (Workload
# Identity has no S3 equivalent). The key's secret is in this state and in the API's Secret.
resource "google_storage_hmac_key" "api" {
  project               = var.project_id
  service_account_email = google_service_account.api.email
}
