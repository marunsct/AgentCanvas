# terraform test with mocked providers: nothing reaches AWS or a cluster, no credentials are needed
# (scripts/terraform-check.sh, ci.yml `terraform`).

# ARNs as AWS writes them: the provider checks their form when one resource names another
mock_provider "aws" {
  mock_resource "aws_kms_key" {
    defaults = {
      arn    = "arn:aws:kms:eu-west-1:123456789012:key/00000000-0000-0000-0000-000000000001"
      key_id = "00000000-0000-0000-0000-000000000001"
    }
  }
  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::test-agentcanvas-mock"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/test-agentcanvas-api"
    }
  }
}
mock_provider "kubernetes" {}
mock_provider "helm" {}
mock_provider "random" {}

variables {
  name                               = "test"
  vpc_id                             = "vpc-0123456789abcdef0"
  oidc_provider_arn                  = "arn:aws:iam::123456789012:oidc-provider/oidc.eks.eu-west-1.amazonaws.com/id/EXAMPLE"
  oidc_issuer_url                    = "https://oidc.eks.eu-west-1.amazonaws.com/id/EXAMPLE"
  database_subnet_ids                = ["subnet-0aaaaaaaaaaaaaaaa", "subnet-0bbbbbbbbbbbbbbbb"]
  database_client_security_group_ids = ["sg-0123456789abcdef0"]
  chart_version                      = "1.2.3"
  hostname                           = "agentcanvas.example.com"
  tls_secret_name                    = "agentcanvas-tls"
  oidc_issuer                        = "https://login.example.com/realms/acme"
  oidc_audience                      = "agentcanvas"
  oidc_client_id                     = "agentcanvas"
}

run "the_database_is_private_encrypted_and_kept" {
  command = plan

  assert {
    condition     = aws_db_instance.this.storage_encrypted && !aws_db_instance.this.publicly_accessible
    error_message = "the database must be encrypted at rest and have no public address"
  }
  assert {
    condition     = aws_db_instance.this.multi_az && aws_db_instance.this.deletion_protection && !aws_db_instance.this.skip_final_snapshot
    error_message = "the database must have a standby, refuse deletion and leave a final snapshot"
  }
  assert {
    condition     = aws_db_instance.this.backup_retention_period == 14
    error_message = "point-in-time recovery must cover two weeks by default"
  }
  assert {
    condition     = one([for p in aws_db_parameter_group.this.parameter : p.value if p.name == "rds.force_ssl"]) == "1"
    error_message = "the database must refuse connections without TLS"
  }
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.database) == 1 && aws_vpc_security_group_ingress_rule.database[0].from_port == 5432
    error_message = "only the cluster reaches Postgres"
  }
}

run "the_bucket_is_private_versioned_and_tls_only" {
  command = plan

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.blob.block_public_acls,
      aws_s3_bucket_public_access_block.blob.block_public_policy,
      aws_s3_bucket_public_access_block.blob.ignore_public_acls,
      aws_s3_bucket_public_access_block.blob.restrict_public_buckets,
    ])
    error_message = "the bucket must block every kind of public access"
  }
  assert {
    condition     = aws_s3_bucket_versioning.blob.versioning_configuration[0].status == "Enabled"
    error_message = "the bucket must keep versions"
  }
  assert {
    condition     = !aws_s3_bucket.blob.force_destroy
    error_message = "destroying the module must not empty the bucket"
  }
  assert {
    condition     = aws_kms_key.master.enable_key_rotation && aws_kms_key.master.deletion_window_in_days == 30
    error_message = "the master key rotates and waits 30 days before deletion"
  }
}

run "only_the_release_service_account_takes_the_role" {
  command = apply # the policy names the bucket and the keys, whose ARNs a plan does not know yet

  assert {
    condition = jsondecode(aws_iam_role.api.assume_role_policy).Statement[0].Condition.StringEquals == {
      "oidc.eks.eu-west-1.amazonaws.com/id/EXAMPLE:sub" = "system:serviceaccount:agentcanvas:agentcanvas-api"
      "oidc.eks.eu-west-1.amazonaws.com/id/EXAMPLE:aud" = "sts.amazonaws.com"
    }
    error_message = "the role must trust only agentcanvas/agentcanvas-api"
  }
  assert {
    condition     = !strcontains(aws_iam_role_policy.api.policy, "bedrock")
    error_message = "no model access unless allow_bedrock"
  }
}

run "the_chart_gets_the_role_the_bucket_and_the_secrets" {
  command = apply

  assert {
    condition     = yamldecode(output.chart_values[1]).api.serviceAccount.annotations["eks.amazonaws.com/role-arn"] == aws_iam_role.api.arn
    error_message = "the service account must name the role"
  }
  assert {
    condition     = yamldecode(output.chart_values[1]).blobStore.s3.bucket == aws_s3_bucket.blob.id
    error_message = "the blob store must be the bucket"
  }
  assert {
    condition     = yamldecode(output.chart_values[1]).workspaces.storage == "object"
    error_message = "no ReadWriteMany volume on AWS: the workspaces go to the bucket"
  }
  assert {
    condition     = yamldecode(output.chart_values[0]).secrets.existingSecret == "agentcanvas-secrets"
    error_message = "the chart must read the module's Secret"
  }
  assert {
    condition     = yamldecode(output.chart_values[0]).ingress.tls[0].hosts == ["agentcanvas.example.com"]
    error_message = "the certificate covers the host name"
  }
}

run "bring_your_own_secrets" {
  command = plan

  variables {
    create_secrets          = false
    existing_secret         = "mine"
    migrate_existing_secret = "mine-migrate"
    allow_bedrock           = true
  }

  assert {
    condition     = output.secret_name == "mine"
    error_message = "the chart must read the given Secret"
  }
  assert {
    condition     = strcontains(aws_iam_role_policy.api.policy, "bedrock:InvokeModel")
    error_message = "allow_bedrock lets the role call Bedrock"
  }
}

run "a_bad_name_is_refused" {
  command = plan

  variables {
    name = "Prod_1"
  }

  expect_failures = [var.name]
}
