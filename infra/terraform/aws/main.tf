locals {
  prefix = "${var.name}-agentcanvas"
  tags   = merge({ "app.kubernetes.io/part-of" = "agentcanvas", "agentcanvas/installation" = var.name }, var.tags)
  # the issuer without its scheme, as IAM names the condition keys of a web identity
  oidc_issuer = trimprefix(var.oidc_issuer_url, "https://")
}

# --- keys

# The master key (AGENTCANVAS_KMS_KEY): it wraps each organisation's data key and never leaves KMS. Automatic yearly
# rotation is transparent (KMS keeps every version for decryption). Losing it makes every stored secret unreadable,
# so it waits 30 days after a deletion is scheduled.
resource "aws_kms_key" "master" {
  description             = "AgentCanvas ${var.name}: wraps each organisation's data key"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  multi_region            = var.kms_multi_region
  tags                    = local.tags
}

resource "aws_kms_alias" "master" {
  name          = "alias/${local.prefix}-master"
  target_key_id = aws_kms_key.master.key_id
}

# The database, its snapshots and Performance Insights, and the bucket's objects at rest.
resource "aws_kms_key" "storage" {
  description             = "AgentCanvas ${var.name}: the database and the bucket at rest"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  multi_region            = var.kms_multi_region
  tags                    = local.tags
}

resource "aws_kms_alias" "storage" {
  name          = "alias/${local.prefix}-storage"
  target_key_id = aws_kms_key.storage.key_id
}

# --- the bucket: attached files and organisation exports (blobStore s3), every workspace's git bundles
# (workspaces.storage object, so no ReadWriteMany volume), and the nightly backups under backups/

resource "aws_s3_bucket" "blob" {
  bucket        = var.bucket_name
  bucket_prefix = var.bucket_name == null ? "${local.prefix}-" : null
  force_destroy = false
  tags          = local.tags
}

resource "aws_s3_bucket_public_access_block" "blob" {
  bucket                  = aws_s3_bucket.blob.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "blob" {
  bucket = aws_s3_bucket.blob.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "blob" {
  bucket = aws_s3_bucket.blob.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.storage.arn
    }
    bucket_key_enabled = true
  }
}

# versions: an object deleted or overwritten by mistake (or by someone with the role) can be brought back for 30 days
resource "aws_s3_bucket_versioning" "blob" {
  bucket = aws_s3_bucket.blob.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "blob" {
  bucket = aws_s3_bucket.blob.id

  rule {
    id     = "old-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.blob]
}

resource "aws_s3_bucket_policy" "blob" {
  bucket = aws_s3_bucket.blob.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "TlsOnly"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.blob.arn, "${aws_s3_bucket.blob.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.blob]
}

# --- the API's identity (IRSA): only the release's service account in its namespace may take the role. The API,
# worker, backup, restore and helm test pods run as it (values.yaml api.serviceAccount).

resource "aws_iam_role" "api" {
  name = "${local.prefix}-api"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${local.oidc_issuer}:sub" = "system:serviceaccount:${var.namespace}:${var.service_account_name}"
          "${local.oidc_issuer}:aud" = "sts.amazonaws.com"
        }
      }
    }]
  })
  tags = local.tags
}

resource "aws_iam_role_policy" "api" {
  name = "agentcanvas"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid      = "Bucket"
          Effect   = "Allow"
          Action   = ["s3:ListBucket", "s3:ListBucketMultipartUploads"]
          Resource = [aws_s3_bucket.blob.arn]
        },
        {
          Sid      = "Objects"
          Effect   = "Allow"
          Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
          Resource = ["${aws_s3_bucket.blob.arn}/*"]
        },
        {
          Sid      = "MasterKey"
          Effect   = "Allow"
          Action   = ["kms:Encrypt", "kms:Decrypt", "kms:DescribeKey"]
          Resource = [aws_kms_key.master.arn]
        },
        {
          Sid      = "BucketEncryption"
          Effect   = "Allow"
          Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
          Resource = [aws_kms_key.storage.arn]
        },
      ],
      var.allow_bedrock ? [{
        Sid      = "Bedrock"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = ["*"]
      }] : [],
    )
  })
}
