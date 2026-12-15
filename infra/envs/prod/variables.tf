variable "region" {
  type    = string
  default = "us-east-1"
}

variable "admin_cidrs" {
  type    = list(string)
  default = []
}
