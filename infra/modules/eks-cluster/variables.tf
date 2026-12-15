variable "name" { type = string }
variable "vpc_id" { type = string }
variable "private_subnet_ids" { type = list(string) }
variable "kms_key_arn" { type = string }
variable "raw_bucket_arn" { type = string }
variable "api_secret_arn" { type = string }

variable "kubernetes_version" {
  type    = string
  default = "1.31"
}

variable "admin_cidrs" {
  description = "CIDRs allowed to the public API endpoint. Empty = private endpoint only (reach via VPN/bastion)."
  type        = list(string)
  default     = []
}

variable "instance_types" {
  type    = list(string)
  default = ["t3.medium"]
}

variable "node_min" {
  type    = number
  default = 2
}

variable "node_max" {
  type    = number
  default = 4
}

variable "tags" {
  type    = map(string)
  default = {}
}
