output "raw_bucket" { value = aws_s3_bucket.raw.bucket }
output "raw_bucket_arn" { value = aws_s3_bucket.raw.arn }
output "db_endpoint" { value = aws_db_instance.pg.address }
output "db_master_secret_arn" { value = aws_db_instance.pg.master_user_secret[0].secret_arn }
output "api_secret_arn" { value = aws_secretsmanager_secret.api.arn }
output "glue_database" { value = aws_glue_catalog_database.ais.name }
