# An installation on an existing GKE cluster (Workload Identity on, private services access set up in its network
# for Cloud SQL, an ingress controller and, for TLS, cert-manager). Copy this folder, fill in terraform.tfvars
# (terraform.tfvars.example says what), keep the state in an encrypted backend few people can read (it holds the
# keys), then terraform init / plan / apply.

terraform {
  required_version = ">= 1.7.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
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

  # backend "gcs" {
  #   bucket = "acme-terraform-state"
  #   prefix = "agentcanvas/prod"
  # }
}

variable "project_id" {
  description = "Google Cloud project of the cluster."
  type        = string
}

variable "region" {
  description = "Region of the cluster."
  type        = string
}

variable "cluster_name" {
  description = "The GKE cluster."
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
  description = "Sign-in: the OpenID Connect issuer."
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

provider "google" {
  project = var.project_id
  region  = var.region
}

data "google_client_config" "this" {}

data "google_container_cluster" "this" {
  name     = var.cluster_name
  location = var.region
}

provider "kubernetes" {
  host                   = "https://${data.google_container_cluster.this.endpoint}"
  token                  = data.google_client_config.this.access_token
  cluster_ca_certificate = base64decode(data.google_container_cluster.this.master_auth[0].cluster_ca_certificate)
}

provider "helm" {
  kubernetes = {
    host                   = "https://${data.google_container_cluster.this.endpoint}"
    token                  = data.google_client_config.this.access_token
    cluster_ca_certificate = base64decode(data.google_container_cluster.this.master_auth[0].cluster_ca_certificate)
  }
}

module "agentcanvas" {
  source = "../../gcp"

  name       = "prod"
  project_id = var.project_id
  region     = var.region
  network_id = data.google_container_cluster.this.network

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
