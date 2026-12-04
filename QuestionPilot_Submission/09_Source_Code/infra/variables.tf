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
  default     = "us.anthropic.claude-haiku-5-5"
}

variable "aurora_engine_version" {
  description = "Aurora PostgreSQL version (pgvector and scale-to-zero need 16.3 or newer)."
  type        = string
  default     = "16.6"
}

variable "aurora_min_capacity" {
  description = "Minimum Aurora capacity units. 0 enables auto-pause (cheapest, first request after idle is slow); 0.5 keeps it always on."
  type        = number
  default     = 0.5

  validation {
    condition     = var.aurora_min_capacity == 0 || var.aurora_min_capacity >= 0.5
    error_message = "aurora_min_capacity must be 0 or at least 0.5."
  }
}

variable "aurora_max_capacity" {
  description = "Maximum Aurora capacity units."
  type        = number
  default     = 4
}

variable "aurora_auto_pause_seconds" {
  description = "Idle time before pausing when aurora_min_capacity is 0."
  type        = number
  default     = 900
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

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "lambda_package_dir" {
  description = "Directory produced by backend/build.sh that holds the Lambda code and its dependencies."
  type        = string
  default     = ""
}
