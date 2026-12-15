data "aws_partition" "current" {}

# --- S3: access-log bucket, then the raw landing/archive bucket -------------------------
resource "aws_s3_bucket" "logs" {
  #checkov:skip=CKV_AWS_145:S3 server access log targets only support SSE-S3, not SSE-KMS (AWS limitation)
  #checkov:skip=CKV2_AWS_62:Access-log bucket is write-only sink; no consumers need object events
  #checkov:skip=CKV_AWS_144:Cross-region replication tracked as POA&M-002 (compliance/poam.md)
  bucket_prefix = "${var.name}-s3-access-logs-"
  tags          = var.tags
}

resource "aws_s3_bucket" "raw" {
  #checkov:skip=CKV_AWS_144:Cross-region replication tracked as POA&M-002 (compliance/poam.md)
  bucket_prefix = "${var.name}-raw-"
  tags          = var.tags
}

# Object-created events to EventBridge: lets Airflow trigger on arrival instead of polling
resource "aws_s3_bucket_notification" "raw" {
  bucket      = aws_s3_bucket.raw.id
  eventbridge = true
}

resource "aws_s3_bucket_logging" "raw" {
  bucket        = aws_s3_bucket.raw.id
  target_bucket = aws_s3_bucket.logs.id
  target_prefix = "raw/"
}

resource "aws_s3_bucket_public_access_block" "all" {
  for_each                = { logs = aws_s3_bucket.logs.id, raw = aws_s3_bucket.raw.id }
  bucket                  = each.value
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "all" {
  for_each = { logs = aws_s3_bucket.logs.id, raw = aws_s3_bucket.raw.id }
  bucket   = each.value
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = var.kms_key_arn
    }
    bucket_key_enabled = true
  }
}

# Server access logging targets cannot use SSE-KMS; SSE-S3 is the supported option.
resource "aws_s3_bucket_server_side_encryption_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id
  rule {
    id     = "archive-to-glacier"
    status = "Enabled"
    filter { prefix = "ais/archive/" }
    transition {
      days          = var.raw_retention_days
      storage_class = "GLACIER_IR"
    }
    noncurrent_version_expiration { noncurrent_days = 30 }
  }
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  rule {
    id     = "expire-access-logs"
    status = "Enabled"
    filter {}
    expiration { days = 400 }
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
}

# Deny any request not made over TLS (SC-8)
data "aws_iam_policy_document" "tls_only" {
  for_each = { logs = aws_s3_bucket.logs.arn, raw = aws_s3_bucket.raw.arn }
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value, "${each.value}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "tls_only" {
  for_each = { logs = aws_s3_bucket.logs.id, raw = aws_s3_bucket.raw.id }
  bucket   = each.value
  policy   = data.aws_iam_policy_document.tls_only[each.key].json
}

# --- RDS PostgreSQL -------------------------------------------------------------------
resource "aws_security_group" "db" {
  name_prefix = "${var.name}-db-"
  description = "PostgreSQL reachable only from inside the VPC"
  vpc_id      = var.vpc_id

  ingress {
    description = "Postgres from VPC (EKS nodes, Airflow workers)"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  tags = var.tags
  lifecycle { create_before_destroy = true }
}

resource "aws_db_parameter_group" "pg" {
  name_prefix = "${var.name}-pg16-"
  family      = "postgres16"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  parameter {
    name  = "log_connections"
    value = "1"
  }
  parameter {
    name  = "log_disconnections"
    value = "1"
  }
  parameter {
    name  = "log_min_duration_statement"
    value = "500"
  }
  tags = var.tags
  lifecycle { create_before_destroy = true }
}

resource "aws_db_instance" "pg" {
  #checkov:skip=CKV_AWS_157:Multi-AZ is a per-environment input; envs/prod sets db_multi_az = true
  #checkov:skip=CKV_AWS_293:Deletion protection is a per-environment input; envs/prod sets it true
  identifier_prefix = "${var.name}-pg-"
  engine            = "postgres"
  engine_version    = "16"
  instance_class    = var.db_instance_class
  db_name           = "mda"
  username          = "mda_admin"

  # Master password generated and rotated by RDS in Secrets Manager; never in state or code (IA-5)
  manage_master_user_password         = true
  master_user_secret_kms_key_id       = var.kms_key_arn
  iam_database_authentication_enabled = true

  allocated_storage     = 20
  max_allocated_storage = 200
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = var.kms_key_arn

  db_subnet_group_name   = var.database_subnet_group
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  multi_az               = var.db_multi_az
  parameter_group_name   = aws_db_parameter_group.pg.name

  backup_retention_period   = var.db_backup_retention_days
  copy_tags_to_snapshot     = true
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-pg-final"

  auto_minor_version_upgrade      = true
  performance_insights_enabled    = true
  performance_insights_kms_key_id = var.kms_key_arn
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]
  monitoring_interval             = 60
  monitoring_role_arn             = aws_iam_role.rds_monitoring.arn

  tags = var.tags
}

resource "aws_iam_role" "rds_monitoring" {
  name_prefix = "${var.name}-rds-mon-"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "monitoring.rds.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  managed_policy_arns = ["arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"]
  tags                = var.tags
}

# --- App secret container (value set out of band, never in Terraform) ------------------
resource "aws_secretsmanager_secret" "api" {
  #checkov:skip=CKV2_AWS_57:Ingest-token rotation Lambda tracked as POA&M-001; DB master password is rotated by RDS
  name_prefix = "${var.name}/api-"
  description = "ingest_token and database_url for the MDA API (JSON)"
  kms_key_id  = var.kms_key_arn
  tags        = var.tags
}

# --- Glue Data Catalog over the archive so analysts can query raw history with Athena ---
resource "aws_glue_catalog_database" "ais" {
  name = replace("${var.name}_ais", "-", "_")
}

resource "aws_iam_role" "glue" {
  name_prefix = "${var.name}-glue-"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "glue.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  managed_policy_arns = ["arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AWSGlueServiceRole"]
  tags                = var.tags
}

resource "aws_iam_role_policy" "glue_read_raw" {
  role = aws_iam_role.glue.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject", "s3:ListBucket"], Resource = [aws_s3_bucket.raw.arn, "${aws_s3_bucket.raw.arn}/ais/archive/*"] },
      { Effect = "Allow", Action = ["kms:Decrypt"], Resource = [var.kms_key_arn] }
    ]
  })
}

resource "aws_glue_security_configuration" "this" {
  name = "${var.name}-glue-sec"
  encryption_configuration {
    cloudwatch_encryption {
      cloudwatch_encryption_mode = "SSE-KMS"
      kms_key_arn                = var.kms_key_arn
    }
    job_bookmarks_encryption {
      job_bookmarks_encryption_mode = "CSE-KMS"
      kms_key_arn                   = var.kms_key_arn
    }
    s3_encryption {
      s3_encryption_mode = "SSE-KMS"
      kms_key_arn        = var.kms_key_arn
    }
  }
}

resource "aws_glue_crawler" "archive" {
  name                   = "${var.name}-ais-archive"
  database_name          = aws_glue_catalog_database.ais.name
  role                   = aws_iam_role.glue.arn
  schedule               = "cron(15 2 * * ? *)"
  security_configuration = aws_glue_security_configuration.this.name
  s3_target {
    path = "s3://${aws_s3_bucket.raw.bucket}/ais/archive/"
  }
  schema_change_policy {
    update_behavior = "LOG"
    delete_behavior = "LOG"
  }
  tags = var.tags
}
