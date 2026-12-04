output "site_url" {
  description = "Open this address to use QuestionPilot."
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.site.id
}

output "web_bucket" {
  value = aws_s3_bucket.b["web"].id
}

output "docs_bucket" {
  value = aws_s3_bucket.b["docs"].id
}

output "questionnaires_bucket" {
  value = aws_s3_bucket.b["questionnaires"].id
}

output "user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "api_endpoint" {
  description = "Direct API Gateway address (the web app uses the CloudFront address instead)."
  value       = aws_apigatewayv2_api.api.api_endpoint
}

output "state_machine_arn" {
  value = aws_sfn_state_machine.process.arn
}

output "database_cluster_arn" {
  value = data.aws_rds_cluster.db.arn
}

output "region" {
  value = var.region
}

output "users_table" {
  value = aws_dynamodb_table.users.name
}
