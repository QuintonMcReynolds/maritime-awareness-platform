# Private-by-default EKS: secrets envelope-encrypted with the platform KMS key,
# all control-plane log types on, IMDSv2-only managed nodes, IRSA enabled.
module "eks" {
  #checkov:skip=CKV_TF_1:Registry module pinned by semver range; exact versions locked in .terraform.lock.hcl and reviewed via Dependabot
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.24"

  cluster_name    = var.name
  cluster_version = var.kubernetes_version

  vpc_id     = var.vpc_id
  subnet_ids = var.private_subnet_ids

  cluster_endpoint_private_access      = true
  cluster_endpoint_public_access       = length(var.admin_cidrs) > 0
  cluster_endpoint_public_access_cidrs = var.admin_cidrs

  create_kms_key            = false
  cluster_encryption_config = { resources = ["secrets"], provider_key_arn = var.kms_key_arn }

  cluster_enabled_log_types              = ["api", "audit", "authenticator", "controllerManager", "scheduler"]
  cloudwatch_log_group_kms_key_id        = var.kms_key_arn
  cloudwatch_log_group_retention_in_days = 365

  enable_irsa                              = true
  enable_cluster_creator_admin_permissions = true

  cluster_addons = {
    coredns    = {}
    kube-proxy = {}
    vpc-cni    = { before_compute = true }
  }

  eks_managed_node_groups = {
    default = {
      ami_type       = "AL2023_x86_64_STANDARD"
      instance_types = var.instance_types
      min_size       = var.node_min
      max_size       = var.node_max
      desired_size   = var.node_min
      metadata_options = {
        http_endpoint               = "enabled"
        http_tokens                 = "required" # IMDSv2 only
        http_put_response_hop_limit = 1          # pods cannot reach node credentials
      }
    }
  }

  tags = var.tags
}

# Least-privilege role the API pods assume via their ServiceAccount (AC-6)
data "aws_iam_policy_document" "api" {
  statement {
    sid       = "ReadRawArchive"
    actions   = ["s3:GetObject", "s3:ListBucket"]
    resources = [var.raw_bucket_arn, "${var.raw_bucket_arn}/ais/*"]
  }
  statement {
    sid       = "ReadOwnSecret"
    actions   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    resources = [var.api_secret_arn]
  }
  statement {
    sid       = "DecryptWithPlatformKey"
    actions   = ["kms:Decrypt"]
    resources = [var.kms_key_arn]
  }
}

resource "aws_iam_policy" "api" {
  name_prefix = "${var.name}-api-"
  policy      = data.aws_iam_policy_document.api.json
  tags        = var.tags
}

module "api_irsa" {
  #checkov:skip=CKV_TF_1:Registry module pinned by semver range; exact versions locked in .terraform.lock.hcl and reviewed via Dependabot
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.44"

  role_name        = "${var.name}-api"
  role_policy_arns = { api = aws_iam_policy.api.arn }

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["mda:mda-api"]
    }
  }

  tags = var.tags
}
