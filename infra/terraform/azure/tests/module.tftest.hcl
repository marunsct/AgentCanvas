# terraform test with mocked providers: nothing reaches Azure or a cluster, no credentials are needed
# (scripts/terraform-check.sh, ci.yml `terraform`).

mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id       = "00000000-0000-0000-0000-000000000001"
      object_id       = "00000000-0000-0000-0000-000000000002"
      client_id       = "00000000-0000-0000-0000-000000000003"
      subscription_id = "00000000-0000-0000-0000-000000000004"
    }
  }
  mock_data "azurerm_resource_group" {
    defaults = {
      location = "westeurope"
    }
  }
  # resource ids as Azure writes them: the provider parses them when one resource names another
  mock_resource "azurerm_postgresql_flexible_server" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/acme-prod/providers/Microsoft.DBforPostgreSQL/flexibleServers/test-agentcanvas-a1b2c3"
    }
  }
  mock_resource "azurerm_key_vault" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/acme-prod/providers/Microsoft.KeyVault/vaults/test-ac-a1b2c3"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/acme-prod/providers/Microsoft.ManagedIdentity/userAssignedIdentities/test-agentcanvas-api"
      client_id    = "00000000-0000-0000-0000-000000000005"
      principal_id = "00000000-0000-0000-0000-000000000006"
    }
  }
}
mock_provider "kubernetes" {}
mock_provider "helm" {}
mock_provider "random" {
  mock_resource "random_string" {
    defaults = {
      result = "a1b2c3"
    }
  }
}

variables {
  name                         = "test"
  resource_group_name          = "acme-prod"
  aks_oidc_issuer_url          = "https://westeurope.oic.prod-aks.azure.com/00000000-0000-0000-0000-000000000001/00000000-0000-0000-0000-000000000007/"
  database_subnet_id           = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/acme-prod/providers/Microsoft.Network/virtualNetworks/acme/subnets/postgres"
  database_private_dns_zone_id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/acme-prod/providers/Microsoft.Network/privateDnsZones/acme.postgres.database.azure.com"
  chart_version                = "1.2.3"
  oidc_issuer                  = "https://login.microsoftonline.com/00000000-0000-0000-0000-000000000001/v2.0"
  oidc_audience                = "agentcanvas"
  oidc_client_id               = "agentcanvas"
}

run "the_database_is_private_zone_redundant_and_has_pgvector" {
  command = plan

  assert {
    condition     = !azurerm_postgresql_flexible_server.this.public_network_access_enabled
    error_message = "the database must have no public address"
  }
  assert {
    condition     = azurerm_postgresql_flexible_server.this.high_availability[0].mode == "ZoneRedundant"
    error_message = "the database must have a standby in another zone"
  }
  assert {
    condition     = azurerm_postgresql_flexible_server_configuration.extensions.value == "VECTOR"
    error_message = "pgvector must be allow-listed before the migrations create it"
  }
}

run "the_key_is_in_a_protected_vault_and_the_api_may_only_wrap_and_unwrap" {
  command = plan

  assert {
    condition     = azurerm_key_vault.this.purge_protection_enabled && azurerm_key_vault_key.master.key_type == "RSA-HSM"
    error_message = "the master key must be HSM-protected in a vault with purge protection"
  }
  assert {
    condition     = toset(azurerm_key_vault_access_policy.api.key_permissions) == toset(["Get", "WrapKey", "UnwrapKey"])
    error_message = "the API may only read the key and wrap and unwrap with it"
  }
  assert {
    condition     = azurerm_federated_identity_credential.api.subject == "system:serviceaccount:agentcanvas:agentcanvas-api"
    error_message = "only agentcanvas/agentcanvas-api may use the managed identity"
  }
}

run "the_chart_gets_the_identity_its_label_and_a_shared_volume" {
  command = apply

  assert {
    condition     = yamldecode(output.chart_values[1]).api.serviceAccount.annotations["azure.workload.identity/client-id"] == azurerm_user_assigned_identity.api.client_id
    error_message = "the service account must name the managed identity"
  }
  assert {
    condition     = yamldecode(output.chart_values[1]).api.serviceAccount.podLabels["azure.workload.identity/use"] == "true"
    error_message = "the pods must carry the Workload Identity label"
  }
  assert {
    condition     = yamldecode(output.chart_values[1]).workspaces.persistence.storageClass == "agentcanvas-files-nfs"
    error_message = "the workspaces volume must be Azure Files over NFS"
  }
}

run "a_standard_vault_keeps_a_software_key" {
  command = plan

  variables {
    key_vault_sku                = "standard"
    database_high_availability   = false
    workspaces_storage_class     = "my-rwx"
    key_vault_allowed_subnet_ids = ["/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/acme-prod/providers/Microsoft.Network/virtualNetworks/acme/subnets/nodes"]
  }

  assert {
    condition     = azurerm_key_vault_key.master.key_type == "RSA" && length(azurerm_postgresql_flexible_server.this.high_availability) == 0
    error_message = "standard: a software key; no standby when it is off"
  }
  assert {
    condition     = length(kubernetes_storage_class_v1.workspaces) == 0
    error_message = "a StorageClass of your own: none created"
  }
  assert {
    condition     = azurerm_key_vault.this.network_acls[0].default_action == "Deny"
    error_message = "listed subnets: the vault refuses everyone else"
  }
}
