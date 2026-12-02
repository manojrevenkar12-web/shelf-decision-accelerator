# Per-client isolation on AWS: one encrypted bucket for the retailer's exports and artifacts,
# a KMS key only that client's workloads can use, and an IAM role bound to its Kubernetes
# service account. Nothing is shared between clients.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  type    = string
  default = "eu-west-2"
}

variable "clients" {
  description = "Retailers onboarded; one bucket, key and role each"
  type        = set(string)
  default     = ["northfield-grocer", "harbour-home", "verde-beauty"]
}

variable "eks_oidc_provider_arn" {
  type        = string
  description = "OIDC provider of the EKS cluster that runs the accelerator"
}

variable "eks_oidc_provider_url" {
  type        = string
  description = "Issuer URL of that provider, without https://"
}

variable "retention_days" {
  type    = number
  default = 400
}

resource "aws_kms_key" "client" {
  for_each                = var.clients
  description             = "sda ${each.key} data"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = { client = each.key, app = "shelf-decision-accelerator" }
}

resource "aws_s3_bucket" "client" {
  for_each = var.clients
  bucket   = "sda-${each.key}-${data.aws_caller_identity.me.account_id}"
  tags     = { client = each.key, app = "shelf-decision-accelerator" }
}

resource "aws_s3_bucket_public_access_block" "client" {
  for_each                = var.clients
  bucket                  = aws_s3_bucket.client[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "client" {
  for_each = var.clients
  bucket   = aws_s3_bucket.client[each.key].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.client[each.key].arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_versioning" "client" {
  for_each = var.clients
  bucket   = aws_s3_bucket.client[each.key].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "client" {
  for_each = var.clients
  bucket   = aws_s3_bucket.client[each.key].id
  rule {
    id     = "expire-raw-exports"
    status = "Enabled"
    filter {
      prefix = "raw/"
    }
    expiration {
      days = var.retention_days
    }
  }
}

data "aws_caller_identity" "me" {}

data "aws_iam_policy_document" "assume" {
  for_each = var.clients
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [var.eks_oidc_provider_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${var.eks_oidc_provider_url}:sub"
      values   = ["system:serviceaccount:sda-${each.key}:sda"]
    }
  }
}

resource "aws_iam_role" "client" {
  for_each           = var.clients
  name               = "sda-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.assume[each.key].json
}

data "aws_iam_policy_document" "access" {
  for_each = var.clients
  statement {
    actions   = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"]
    resources = [aws_s3_bucket.client[each.key].arn, "${aws_s3_bucket.client[each.key].arn}/*"]
  }
  statement {
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.client[each.key].arn]
  }
}

resource "aws_iam_role_policy" "client" {
  for_each = var.clients
  name     = "sda-${each.key}-data"
  role     = aws_iam_role.client[each.key].id
  policy   = data.aws_iam_policy_document.access[each.key].json
}

output "role_arns" {
  value = { for k, r in aws_iam_role.client : k => r.arn }
}

output "buckets" {
  value = { for k, b in aws_s3_bucket.client : k => b.bucket }
}
