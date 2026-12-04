# ---------- DynamoDB: operational data ----------

resource "aws_dynamodb_table" "users" {
  name         = local.tables.users
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "email"
    type = "S"
  }

  global_secondary_index {
    name            = "email-index"
    hash_key        = "email"
    projection_type = "ALL"
  }
}

resource "aws_dynamodb_table" "questionnaires" {
  name         = local.tables.questionnaires
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "questionnaire_id"

  attribute {
    name = "questionnaire_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "questions" {
  name         = local.tables.questions
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "questionnaire_id"
  range_key    = "row"

  attribute {
    name = "questionnaire_id"
    type = "S"
  }

  attribute {
    name = "row"
    type = "N"
  }
}

resource "aws_dynamodb_table" "tasks" {
  name         = local.tables.tasks
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "task_id"

  attribute {
    name = "task_id"
    type = "S"
  }

  attribute {
    name = "assignee_id"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  attribute {
    name = "questionnaire_id"
    type = "S"
  }

  global_secondary_index {
    name            = "assignee-index"
    hash_key        = "assignee_id"
    range_key       = "status"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "questionnaire-index"
    hash_key        = "questionnaire_id"
    projection_type = "ALL"
  }
}

resource "aws_dynamodb_table" "settings" {
  name         = local.tables.settings
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "scope"

  attribute {
    name = "scope"
    type = "S"
  }
}

# ---------- Aurora PostgreSQL with pgvector, reached through the RDS Data API ----------
# The cluster is created by scripts/provision_db.py before Terraform runs, because AWS accounts on the Free plan can
# only create Aurora clusters in "express configuration", which the Terraform AWS provider does not support yet.
# Terraform looks the cluster and its application secret up by name.

data "aws_rds_cluster" "db" {
  cluster_identifier = local.prefix
}

data "aws_secretsmanager_secret" "db" {
  name = "${local.prefix}/db-app"
}

# Creates the tables once the database exists (the function is idempotent, so re-running is safe).
resource "aws_lambda_invocation" "db_init" {
  function_name = aws_lambda_function.fn["db_init"].function_name
  input         = jsonencode({ schema = filemd5("${path.module}/../backend/sql/schema.sql") })
}
