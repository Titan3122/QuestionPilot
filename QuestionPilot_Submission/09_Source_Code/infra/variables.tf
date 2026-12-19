variable "region" {
  description = "AWS region. Must offer Amazon Bedrock with the chosen models."
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Name prefix for all resources (lowercase letters, digits, hyphens)."
  type        = string
  default     = "questionpilot"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.name))
    error_message = "name must be 3-25 characters: lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "embed_model_id" {
  description = "Bedrock embedding model (1024 dimensions)."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "llm_model_id" {
  description = "Bedrock model or inference profile used to write answers."
  type        = string
  default     = "us.amazon.nova-pro-v1:0"
}

variable "aurora_max_capacity" {
  description = "Maximum Aurora capacity units (the database itself is created with scripts/provision_db.py --max)."
  type        = number
  default     = 2
}

variable "alert_email" {
  description = "Email for alarms and budget alerts. Leave empty to skip the subscriptions."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly cost budget; an alert is sent at 80 percent."
  type        = number
  default     = 100
}

variable "mfa_required" {
  description = "Require two-step sign-in (authenticator app) for every API request. Set to false only to undo the feature."
  type        = bool
  default     = true
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "lambda_package_dir" {
  description = "Directory produced by backend/build.sh that holds the Lambda code and its dependencies."
  type        = string
  default     = ""
}

