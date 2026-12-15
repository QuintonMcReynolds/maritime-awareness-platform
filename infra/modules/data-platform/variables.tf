variable "name" { type = string }
variable "vpc_id" { type = string }
variable "vpc_cidr" { type = string }
variable "database_subnet_group" { type = string }
variable "kms_key_arn" { type = string }

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_multi_az" {
  description = "true in prod: synchronous standby in a second AZ"
  type        = bool
  default     = false
}

variable "db_backup_retention_days" {
  type    = number
  default = 7
}

variable "raw_retention_days" {
  description = "Days before archived raw files move to Glacier"
  type        = number
  default     = 90
}

variable "deletion_protection" {
  type    = bool
  default = true
}

variable "tags" {
  type    = map(string)
  default = {}
}
