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

# ---------- Aurora Serverless v2 PostgreSQL with pgvector, reached through the RDS Data API ----------

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

resource "aws_db_subnet_group" "db" {
  name       = "${local.prefix}-db"
  subnet_ids = data.aws_subnets.default.ids
}

# No inbound rules: Lambda functions use the Data API over HTTPS and never connect to the database port.
resource "aws_security_group" "db" {
  name        = "${local.prefix}-db"
  description = "QuestionPilot Aurora (no inbound access)"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_rds_cluster" "db" {
  cluster_identifier          = local.prefix
  engine                      = "aurora-postgresql"
  engine_version              = var.aurora_engine_version
  database_name               = "questionpilot"
  master_username             = "qpadmin"
  manage_master_user_password = true # the password lives in Secrets Manager, never in Terraform state
  enable_http_endpoint        = true # RDS Data API
  storage_encrypted           = true
  db_subnet_group_name        = aws_db_subnet_group.db.name
  vpc_security_group_ids      = [aws_security_group.db.id]
  backup_retention_period     = 7
  skip_final_snapshot         = true
  deletion_protection         = false

  serverlessv2_scaling_configuration {
    min_capacity             = var.aurora_min_capacity
    max_capacity             = var.aurora_max_capacity
    seconds_until_auto_pause = var.aurora_min_capacity == 0 ? var.aurora_auto_pause_seconds : null
  }
}

resource "aws_rds_cluster_instance" "db" {
  identifier         = "${local.prefix}-1"
  cluster_identifier = aws_rds_cluster.db.id
  instance_class     = "db.serverless"
  engine             = aws_rds_cluster.db.engine
  engine_version     = aws_rds_cluster.db.engine_version
}

# Creates the tables once the database exists (the function is idempotent, so re-running is safe).
resource "aws_lambda_invocation" "db_init" {
  function_name = aws_lambda_function.fn["db_init"].function_name
  input         = jsonencode({ schema = filemd5("${path.module}/../backend/sql/schema.sql") })

  depends_on = [aws_rds_cluster_instance.db]
}
