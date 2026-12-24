data "azurerm_client_config" "current" {}

data "azurerm_resource_group" "this" {
  name = var.resource_group_name
}

locals {
  prefix   = "${var.name}-agentcanvas"
  location = coalesce(var.location, data.azurerm_resource_group.this.location)
  tags     = merge({ "app.kubernetes.io/part-of" = "agentcanvas", "agentcanvas/installation" = var.name }, var.tags)
  # the vault takes calls only from the listed addresses and subnets, when any are listed
  key_vault_restricted = length(var.key_vault_allowed_ips) + length(var.key_vault_allowed_subnet_ids) > 0
}

# Key Vault and database server names are global: a short random suffix keeps them apart
resource "random_string" "suffix" {
  length  = 6
  lower   = true
  upper   = false
  numeric = true
  special = false
}

# --- the API's identity (Workload Identity): only the release's Kubernetes service account in its namespace may
# use this managed identity. The API, worker, backup, restore and helm test pods run as it, labelled for the
# Workload Identity webhook (values.yaml api.serviceAccount.podLabels).

resource "azurerm_user_assigned_identity" "api" {
  name                = "${local.prefix}-api"
  resource_group_name = data.azurerm_resource_group.this.name
  location            = local.location
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "api" {
  name                = "kubernetes-${var.namespace}-${var.service_account_name}"
  resource_group_name = data.azurerm_resource_group.this.name
  parent_id           = azurerm_user_assigned_identity.api.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = var.aks_oidc_issuer_url
  subject             = "system:serviceaccount:${var.namespace}:${var.service_account_name}"
}

# --- the master key (AGENTCANVAS_KMS_KEY): an RSA key in Key Vault that wraps each organisation's data key and never
# leaves the vault. Purge protection: a deleted vault or key can be recovered for 90 days and purged by no one.

resource "azurerm_key_vault" "this" {
  name                       = "${var.name}-ac-${random_string.suffix.result}"
  location                   = local.location
  resource_group_name        = data.azurerm_resource_group.this.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = var.key_vault_sku
  purge_protection_enabled   = true
  soft_delete_retention_days = 90
  tags                       = local.tags

  network_acls {
    default_action             = local.key_vault_restricted ? "Deny" : "Allow"
    bypass                     = "AzureServices"
    ip_rules                   = var.key_vault_allowed_ips
    virtual_network_subnet_ids = var.key_vault_allowed_subnet_ids
  }
}

# whoever runs Terraform creates and manages the key; the API may only read it and wrap and unwrap with it
resource "azurerm_key_vault_access_policy" "deployer" {
  key_vault_id    = azurerm_key_vault.this.id
  tenant_id       = data.azurerm_client_config.current.tenant_id
  object_id       = data.azurerm_client_config.current.object_id
  key_permissions = ["Create", "Delete", "Get", "List", "Purge", "Recover", "Update", "GetRotationPolicy", "SetRotationPolicy"]
}

resource "azurerm_key_vault_access_policy" "api" {
  key_vault_id    = azurerm_key_vault.this.id
  tenant_id       = data.azurerm_client_config.current.tenant_id
  object_id       = azurerm_user_assigned_identity.api.principal_id
  key_permissions = ["Get", "WrapKey", "UnwrapKey"]
}

resource "azurerm_key_vault_key" "master" {
  name         = "${local.prefix}-master"
  key_vault_id = azurerm_key_vault.this.id
  key_type     = var.key_vault_sku == "premium" ? "RSA-HSM" : "RSA"
  key_size     = 3072
  key_opts     = ["wrapKey", "unwrapKey"]
  tags         = local.tags

  depends_on = [azurerm_key_vault_access_policy.deployer]
}

# --- the shared workspaces volume (ReadWriteMany): Azure Files over NFS, which keeps the pods' user as the files'
# owner (git refuses a repository another user owns, which SMB shares show)

resource "kubernetes_storage_class_v1" "workspaces" {
  count = var.workspaces_storage_class == "" ? 1 : 0

  metadata {
    name = "agentcanvas-files-nfs"
  }

  storage_provisioner    = "file.csi.azure.com"
  reclaim_policy         = "Retain"
  volume_binding_mode    = "Immediate"
  allow_volume_expansion = true
  parameters = {
    protocol = "nfs"
    skuName  = var.workspaces_files_sku
  }
}
