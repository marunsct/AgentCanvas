# An installation on an existing EKS cluster (with its IAM OIDC provider, an ingress controller and, for TLS,
# cert-manager). Copy this folder, fill in terraform.tfvars (terraform.tfvars.example says what), keep the state in
# an encrypted backend few people can read (it holds the keys: below), then terraform init / plan / apply.

terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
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

  # backend "s3" {
  #   bucket       = "acme-terraform-state"
  #   key          = "agentcanvas/prod.tfstate"
  #   region       = "eu-west-1"
  #   encrypt      = true
  #   use_lockfile = true
  # }
}

variable "region" {
  description = "AWS Region of the cluster."
  type        = string
}

variable "cluster_name" {
  description = "The EKS cluster."
  type        = string
}

variable "database_subnet_ids" {
  description = "Private subnets for the database, in two or more availability zones."
  type        = list(string)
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

provider "aws" {
  region = var.region
}

data "aws_eks_cluster" "this" {
  name = var.cluster_name
}

data "aws_iam_openid_connect_provider" "this" {
  url = data.aws_eks_cluster.this.identity[0].oidc[0].issuer
}

provider "kubernetes" {
  host                   = data.aws_eks_cluster.this.endpoint
  cluster_ca_certificate = base64decode(data.aws_eks_cluster.this.certificate_authority[0].data)

  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    command     = "aws"
    args        = ["eks", "get-token", "--cluster-name", var.cluster_name, "--region", var.region]
  }
}

provider "helm" {
  kubernetes = {
    host                   = data.aws_eks_cluster.this.endpoint
    cluster_ca_certificate = base64decode(data.aws_eks_cluster.this.certificate_authority[0].data)
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "aws"
      args        = ["eks", "get-token", "--cluster-name", var.cluster_name, "--region", var.region]
    }
  }
}

module "agentcanvas" {
  source = "../../aws"

  name                               = "prod"
  vpc_id                             = data.aws_eks_cluster.this.vpc_config[0].vpc_id
  oidc_provider_arn                  = data.aws_iam_openid_connect_provider.this.arn
  oidc_issuer_url                    = data.aws_eks_cluster.this.identity[0].oidc[0].issuer
  database_subnet_ids                = var.database_subnet_ids
  database_client_security_group_ids = [data.aws_eks_cluster.this.vpc_config[0].cluster_security_group_id]

  chart_version          = var.chart_version
  hostname               = var.hostname
  tls_secret_name        = "agentcanvas-tls"
  oidc_issuer            = var.oidc_issuer
  oidc_audience          = var.oidc_client_id
  oidc_client_id         = var.oidc_client_id
  bootstrap_admin_emails = var.bootstrap_admin_emails

  # the ingress asks cert-manager for the certificate; anything of values.yaml goes here
  extra_values = [yamlencode({
    ingress = { annotations = { "cert-manager.io/cluster-issuer" = "letsencrypt" } }
  })]
}

output "release" {
  description = "Check the installation with: helm test <release> -n <namespace> --logs"
  value       = "${module.agentcanvas.release_name} in ${module.agentcanvas.namespace}"
}
