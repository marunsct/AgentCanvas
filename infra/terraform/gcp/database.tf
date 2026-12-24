# Cloud SQL for PostgreSQL on a private address only, encrypted connections only, regional (a standby in another
# zone), point-in-time recovery. The owner (agentcanvas) runs the migrations and creates the ordinary role the API
# connects as; it may create pgvector. Instance names cannot be reused for about a week after a deletion.

resource "random_password" "database_owner" {
  length  = 40
  special = false
}

resource "google_sql_database_instance" "this" {
  project             = var.project_id
  name                = local.prefix
  region              = var.region
  database_version    = "POSTGRES_${var.postgres_major_version}"
  deletion_protection = var.deletion_protection

  settings {
    edition                     = "ENTERPRISE"
    tier                        = var.database_tier
    availability_type           = var.database_high_availability ? "REGIONAL" : "ZONAL"
    disk_type                   = "PD_SSD"
    disk_size                   = var.database_disk_gb
    disk_autoresize             = true
    deletion_protection_enabled = var.deletion_protection
    user_labels                 = local.labels

    ip_configuration {
      ipv4_enabled    = false
      private_network = var.network_id
      ssl_mode        = "ENCRYPTED_ONLY"
    }

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      start_time                     = "02:00"
      transaction_log_retention_days = 7

      backup_retention_settings {
        retained_backups = var.database_backup_retention_count
        retention_unit   = "COUNT"
      }
    }

    maintenance_window {
      day          = 7
      hour         = 4
      update_track = "stable"
    }

    insights_config {
      query_insights_enabled = true
    }

    # statements slower than a second in the database's log
    database_flags {
      name  = "log_min_duration_statement"
      value = "1000"
    }
  }
}

resource "google_sql_database" "this" {
  project  = var.project_id
  name     = "agentcanvas"
  instance = google_sql_database_instance.this.name
}

resource "google_sql_user" "owner" {
  project  = var.project_id
  name     = "agentcanvas"
  instance = google_sql_database_instance.this.name
  password = random_password.database_owner.result
}
