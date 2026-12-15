# Environment: prod. Same modules as every other environment; only the inputs differ.
# Promotion = merge to main (dev apply) -> tag release (prod plan, manual approval, apply).
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.60" }
  }
  backend "s3" {
    # bucket/key/region supplied at init: terraform init -backend-config=backend.hcl
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project     = "maritime-awareness-platform"
      environment = "prod"
      managed_by  = "terraform"
    }
  }
}

locals {
  name = "mda-prod"
  azs  = ["${var.region}a", "${var.region}b", "${var.region}c"]
}

module "kms" {
  source = "../../modules/kms"
  name   = local.name
}

module "network" {
  source             = "../../modules/network"
  name               = local.name
  region             = var.region
  cidr               = "10.30.0.0/16"
  azs                = local.azs
  single_nat_gateway = false
  kms_key_arn        = module.kms.key_arn
}

module "data" {
  source                   = "../../modules/data-platform"
  name                     = local.name
  vpc_id                   = module.network.vpc_id
  vpc_cidr                 = module.network.vpc_cidr
  database_subnet_group    = module.network.database_subnet_group
  kms_key_arn              = module.kms.key_arn
  db_instance_class        = "db.r6g.large"
  db_multi_az              = true
  db_backup_retention_days = 35
  deletion_protection      = true
}

module "eks" {
  source             = "../../modules/eks-cluster"
  name               = local.name
  vpc_id             = module.network.vpc_id
  private_subnet_ids = module.network.private_subnet_ids
  kms_key_arn        = module.kms.key_arn
  raw_bucket_arn     = module.data.raw_bucket_arn
  api_secret_arn     = module.data.api_secret_arn
  admin_cidrs        = var.admin_cidrs
  instance_types     = ["m6i.large"]
  node_min           = 3
  node_max           = 8
}
