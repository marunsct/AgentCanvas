# Azure Database for PostgreSQL flexible server in a delegated subnet (no public address), TLS required (the server's
# default), zone-redundant standby, geo-redundant backups with point-in-time recovery. pgvector is allow-listed
# (azure.extensions); the owner (agentcanvas) runs the migrations, creates it and the ordinary role the API connects as.

resource "random_password" "database_owner" {
  length  = 40
  special = false
}

resource "azurerm_postgresql_flexible_server" "this" {
  name                          = "${local.prefix}-${random_string.suffix.result}"
  resource_group_name           = data.azurerm_resource_group.this.name
  location                      = local.location
  version                       = var.postgres_major_version
  sku_name                      = var.database_sku
  storage_mb                    = var.database_storage_mb
  auto_grow_enabled             = true
  zone                          = var.database_zone
  delegated_subnet_id           = var.database_subnet_id
  private_dns_zone_id           = var.database_private_dns_zone_id
  public_network_access_enabled = false
  administrator_login           = "agentcanvas"
  administrator_password        = random_password.database_owner.result
  backup_retention_days         = var.database_backup_retention_days
  geo_redundant_backup_enabled  = var.database_geo_redundant_backup
  tags                          = local.tags

  dynamic "high_availability" {
    for_each = var.database_high_availability ? [1] : []
    content {
      mode                      = "ZoneRedundant"
      standby_availability_zone = var.database_standby_zone
    }
  }

  maintenance_window {
    day_of_week  = 0
    start_hour   = 4
    start_minute = 0
  }

  lifecycle {
    # after a failover Azure swaps the zones of the primary and the standby: not a change to undo
    ignore_changes = [zone, high_availability[0].standby_availability_zone]
  }
}

# Azure has no deletion protection on the server itself: a lock refuses its deletion (and the database's with it)
resource "azurerm_management_lock" "database" {
  count = var.deletion_protection ? 1 : 0

  name       = "${local.prefix}-database"
  scope      = azurerm_postgresql_flexible_server.this.id
  lock_level = "CanNotDelete"
  notes      = "AgentCanvas ${var.name}: the database. Remove the lock only to delete the installation on purpose."
}

resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  name      = "azure.extensions"
  server_id = azurerm_postgresql_flexible_server.this.id
  value     = "VECTOR"
}

# statements slower than a second in the server's log
resource "azurerm_postgresql_flexible_server_configuration" "slow_statements" {
  name      = "log_min_duration_statement"
  server_id = azurerm_postgresql_flexible_server.this.id
  value     = "1000"
}

resource "azurerm_postgresql_flexible_server_database" "this" {
  name      = "agentcanvas"
  server_id = azurerm_postgresql_flexible_server.this.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}
