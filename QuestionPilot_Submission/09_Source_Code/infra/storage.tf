# ---------- S3 buckets: web app, knowledge documents, questionnaires ----------

resource "aws_s3_bucket" "b" {
  for_each      = local.buckets
  bucket        = each.value
  force_destroy = true # lets "terraform destroy" remove a bucket that still holds files
}

resource "aws_s3_bucket_public_access_block" "b" {
  for_each                = aws_s3_bucket.b
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "b" {
  for_each = aws_s3_bucket.b
  bucket   = each.value.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "docs" {
  bucket = aws_s3_bucket.b["docs"].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "docs" {
  bucket     = aws_s3_bucket.b["docs"].id
  depends_on = [aws_s3_bucket_versioning.docs]

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "questionnaires" {
  bucket = aws_s3_bucket.b["questionnaires"].id

  rule {
    id     = "expire-exports"
    status = "Enabled"

    filter {
      prefix = "exports/"
    }

    expiration {
      days = 30
    }
  }

  rule {
    id     = "expire-uploads"
    status = "Enabled"

    filter {
      prefix = "uploads/"
    }

    expiration {
      days = 365
    }
  }
}

# Browsers upload and download directly with pre-signed URLs, so the data buckets need CORS for the site origin.
resource "aws_s3_bucket_cors_configuration" "data" {
  for_each = { docs = aws_s3_bucket.b["docs"].id, questionnaires = aws_s3_bucket.b["questionnaires"].id }
  bucket   = each.value

  cors_rule {
    allowed_methods = ["PUT", "GET"]
    allowed_origins = ["https://${aws_cloudfront_distribution.site.domain_name}"]
    allowed_headers = ["*"]
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_notification" "docs" {
  bucket      = aws_s3_bucket.b["docs"].id
  eventbridge = true
}

data "aws_iam_policy_document" "tls_only" {
  for_each = aws_s3_bucket.b

  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value.arn, "${each.value.arn}/*"]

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
  for_each = { for k, v in aws_s3_bucket.b : k => v if k != "web" } # the web bucket policy is defined in cdn.tf
  bucket   = each.value.id
  policy   = data.aws_iam_policy_document.tls_only[each.key].json
}
