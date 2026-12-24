# RDS for PostgreSQL in private subnets: TLS only, encrypted with the storage key, Multi-AZ, point-in-time recovery
# for database_backup_retention_days. The owner (agentcanvas) runs the migrations and creates the ordinary role the
# API connects as; pgvector ships with RDS and the owner may create it.

resource "random_password" "database_owner" {
  length  = 40
  special = false
}

resource "aws_db_subnet_group" "this" {
  name       = local.prefix
  subnet_ids = var.database_subnet_ids
  tags       = local.tags
}

resource "aws_security_group" "database" {
  name        = "${local.prefix}-db"
  description = "AgentCanvas ${var.name}: Postgres from the cluster only"
  vpc_id      = var.vpc_id
  tags        = local.tags
}

resource "aws_vpc_security_group_ingress_rule" "database" {
  count = length(var.database_client_security_group_ids)

  security_group_id            = aws_security_group.database.id
  referenced_security_group_id = var.database_client_security_group_ids[count.index]
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  description                  = "Postgres from the cluster"
}

resource "aws_db_parameter_group" "this" {
  name_prefix = "${local.prefix}-"
  family      = "postgres${var.postgres_major_version}"
  description = "AgentCanvas ${var.name}"

  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  # statements slower than a second in the database's log (CloudWatch, below)
  parameter {
    name  = "log_min_duration_statement"
    value = "1000"
  }

  tags = local.tags

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_instance" "this" {
  identifier     = local.prefix
  engine         = "postgres"
  engine_version = var.postgres_major_version
  instance_class = var.database_instance_class

  allocated_storage     = var.database_storage_gb
  max_allocated_storage = var.database_max_storage_gb
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.storage.arn

  db_name  = "agentcanvas"
  username = "agentcanvas"
  password = random_password.database_owner.result
  port     = 5432

  multi_az               = var.database_multi_az
  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.database.id]
  parameter_group_name   = aws_db_parameter_group.this.name
  publicly_accessible    = false

  backup_retention_period   = var.database_backup_retention_days
  backup_window             = "02:00-02:45"
  maintenance_window        = "sun:04:00-sun:05:00"
  copy_tags_to_snapshot     = true
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = false
  final_snapshot_identifier = "${local.prefix}-final"

  auto_minor_version_upgrade  = true
  allow_major_version_upgrade = false
  apply_immediately           = false

  performance_insights_enabled    = true
  performance_insights_kms_key_id = aws_kms_key.storage.arn
  enabled_cloudwatch_logs_exports = ["postgresql"]

  tags = local.tags
}
