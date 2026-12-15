variable "name" { type = string }
variable "region" { type = string }
variable "cidr" { type = string }
variable "azs" { type = list(string) }

variable "single_nat_gateway" {
  description = "true for dev (cost), false for prod (one NAT per AZ)"
  type        = bool
}

variable "kms_key_arn" { type = string }

variable "log_retention_days" {
  type    = number
  default = 365
}

variable "tags" {
  type    = map(string)
  default = {}
}
