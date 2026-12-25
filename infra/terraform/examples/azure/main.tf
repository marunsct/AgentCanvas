# An installation on an existing AKS cluster (OIDC issuer and Workload Identity on, a subnet delegated to
# Microsoft.DBforPostgreSQL/flexibleServers and a private DNS zone for it linked to the cluster's network, an
# ingress controller and, for TLS, cert-manager). Copy this folder, fill in terraform.tfvars
# (terraform.tfvars.example says what), keep the state in an encrypted backend few people can read (it holds the
# keys), then terraform init / plan / apply.

terraform {
  required_version = ">= 1.7.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.36"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # backend "azurerm" {
  #   resource_group_name  = "acme-terraform"
  #   storage_account_name = "acmeterraformstate"
  #   container_name       = "tfstate"
  #   key                  = "agentcanvas/prod.tfstate"
  #   use_azuread_auth     = true
  # }
}

variable "subscription_id" {
  description = "Azure subscription."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group of the cluster (and of everything this creates)."
  type        = string
}

variable "cluster_name" {
  description = "The AKS cluster."
  type        = string
}

variable "database_subnet_id" {
  description = "Subnet delegated to Microsoft.DBforPostgreSQL/flexibleServers."
  type        = string
}

variable "database_private_dns_zone_id" {
  description = "Private DNS zone (*.postgres.database.azure.com) linked to the cluster's network."
  type        = string
}

variable "chart_version" {
  description = "AgentCanvas release, e.g. 1.2.3."
  type        = string
}

variable "hostname" {
  description = "Public host name."
  type        = string
}

variable "oidc_issuer" {
  description = "Sign-in: the OpenID Connect issuer (Microsoft Entra ID: https://login.microsoftonline.com/<tenant>/v2.0)."
  type        = string
}

variable "oidc_client_id" {
  description = "Sign-in: the web app's client id (also the tokens' audience here)."
  type        = string
}

variable "bootstrap_admin_emails" {
  description = "The first admins."
  type        = list(string)
}

provider "azurerm" {
  subscription_id = var.subscription_id
  features {}
}

data "azurerm_kubernetes_cluster" "this" {
  name                = var.cluster_name
  resource_group_name = var.resource_group_name
}

provider "kubernetes" {
  host                   = data.azurerm_kubernetes_cluster.this.kube_config[0].host
  client_certificate     = base64decode(data.azurerm_kubernetes_cluster.this.kube_config[0].client_certificate)
  client_key             = base64decode(data.azurerm_kubernetes_cluster.this.kube_config[0].client_key)
  cluster_ca_certificate = base64decode(data.azurerm_kubernetes_cluster.this.kube_config[0].cluster_ca_certificate)
}

provider "helm" {
  kubernetes = {
    host                   = data.azurerm_kubernetes_cluster.this.kube_config[0].host
    client_certificate     = base64decode(data.azurerm_kubernetes_cluster.this.kube_config[0].client_certificate)
    client_key             = base64decode(data.azurerm_kubernetes_cluster.this.kube_config[0].client_key)
    cluster_ca_certificate = base64decode(data.azurerm_kubernetes_cluster.this.kube_config[0].cluster_ca_certificate)
  }
}

module "agentcanvas" {
  source = "../../azure"

  name                         = "prod"
  resource_group_name          = var.resource_group_name
  aks_oidc_issuer_url          = data.azurerm_kubernetes_cluster.this.oidc_issuer_url
  database_subnet_id           = var.database_subnet_id
  database_private_dns_zone_id = var.database_private_dns_zone_id

  chart_version          = var.chart_version
  hostname               = var.hostname
  tls_secret_name        = "agentcanvas-tls"
  oidc_issuer            = var.oidc_issuer
  oidc_audience          = var.oidc_client_id
  oidc_client_id         = var.oidc_client_id
  bootstrap_admin_emails = var.bootstrap_admin_emails

  extra_values = [yamlencode({
    ingress = { annotations = { "cert-manager.io/cluster-issuer" = "letsencrypt" } }
  })]
}

output "release" {
  description = "Check the installation with: helm test <release> -n <namespace> --logs"
  value       = "${module.agentcanvas.release_name} in ${module.agentcanvas.namespace}"
}
