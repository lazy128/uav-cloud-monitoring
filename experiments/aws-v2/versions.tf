terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  allowed_account_ids = [var.lab_account_id]
  region              = var.aws_region

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
    }
  }
}
provider "aws" {
  allowed_account_ids = [var.lab_account_id]
  alias               = "global"
  region              = "us-east-1"
  default_tags { tags = { Project = var.project_name, ManagedBy = "terraform" } }
}
module "waf" {
  source    = "../../infra/v2/modules/waf"
  name      = var.project_name
  enforce   = var.waf_enforce
  providers = { aws = aws.global }
}
variable "waf_enforce" {
  type    = bool
  default = false
}

variable "aws_region" { default = "ap-southeast-2" }

variable "project_name" {
  default = "uav-v2-lab-27"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,22}[a-z0-9]$", var.project_name))
    error_message = "Use 4 to 24 lowercase letters, digits or hyphens, starting with a letter and ending with a letter or digit."
  }
}
variable "lab_account_id" {
  type        = string
  description = "Expected AWS account ID for both regional and global resources."
  validation {
    condition     = can(regex("^[0-9]{12}$", var.lab_account_id))
    error_message = "Supply a 12-digit account ID."
  }
}
