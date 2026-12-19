# ---------- Lambda functions (one code package, different handlers) and their least-privilege roles ----------

locals {
  worker_functions = {
    ingest_document = { handler = "lambdas.ingest_document.handler.handler", timeout = 900, memory = 1024 }
    flag_outdated   = { handler = "lambdas.flag_outdated.handler.handler", timeout = 900, memory = 512 }
    db_init         = { handler = "lambdas.db_init.handler.handler", timeout = 300, memory = 256 }
    wf_parse        = { handler = "lambdas.wf_parse.handler.handler", timeout = 60, memory = 512 }
    wf_answer       = { handler = "lambdas.wf_answer.handler.handler", timeout = 120, memory = 512 }
    wf_wait_token   = { handler = "lambdas.wf_wait_token.handler.handler", timeout = 30, memory = 256 }
    wf_export       = { handler = "lambdas.wf_export.handler.handler", timeout = 120, memory = 512 }
    wf_fail         = { handler = "lambdas.wf_fail.handler.handler", timeout = 30, memory = 256 }
    maintenance     = { handler = "lambdas.maintenance.handler.handler", timeout = 900, memory = 1024 }
  }

  functions = merge(
    { for k, f in local.api_functions : k => { handler = f.handler, timeout = 29, memory = 512 } },
    local.worker_functions,
  )

  access_defaults = {
    tables      = []
    cognito     = false
    rds         = false
    bedrock     = false
    s3_docs     = ""
    s3_q        = ""
    sfn_start   = false
    sfn_success = false
    invoke_flag = false
  }

  access_raw = {
    me              = { tables = ["users"] }
    users           = { tables = ["users"], cognito = true }
    documents       = { rds = true, s3_docs = "rw", invoke_flag = true }
    questionnaires  = { tables = ["questionnaires", "questions", "tasks", "settings"], s3_q = "rw", sfn_start = true }
    tasks           = { tables = ["users", "questionnaires", "questions", "tasks", "settings"], rds = true, bedrock = true, sfn_success = true }
    library         = { rds = true, bedrock = true }
    dashboard       = { tables = ["questionnaires", "tasks", "settings"], rds = true }
    settings        = { tables = ["settings"] }
    ingest_document = { rds = true, bedrock = true, s3_docs = "r", invoke_flag = true }
    flag_outdated   = { tables = ["users", "tasks", "settings"], rds = true, bedrock = true }
    db_init         = { rds = true }
    wf_parse        = { tables = ["questionnaires", "questions"], s3_q = "r" }
    wf_answer       = { tables = ["users", "questionnaires", "questions", "tasks", "settings"], rds = true, bedrock = true }
    wf_wait_token   = { tables = ["questionnaires", "tasks"], sfn_success = true }
    wf_export       = { tables = ["questionnaires", "questions"], s3_q = "rw" }
    wf_fail         = { tables = ["questionnaires"] }
    maintenance     = { tables = ["users", "tasks", "settings"], rds = true, bedrock = true, s3_docs = "r" }
  }
  access = { for k, v in local.access_raw : k => merge(local.access_defaults, v) }

  table_arns = {
    users          = aws_dynamodb_table.users.arn
    questionnaires = aws_dynamodb_table.questionnaires.arn
    questions      = aws_dynamodb_table.questions.arn
    tasks          = aws_dynamodb_table.tasks.arn
    settings       = aws_dynamodb_table.settings.arn
  }

  db_secret_arn = data.aws_secretsmanager_secret.db.arn

  environment = {
    USERS_TABLE           = local.tables.users
    QUESTIONNAIRES_TABLE  = local.tables.questionnaires
    QUESTIONS_TABLE       = local.tables.questions
    TASKS_TABLE           = local.tables.tasks
    SETTINGS_TABLE        = local.tables.settings
    DOCS_BUCKET           = local.buckets.docs
    QUESTIONNAIRES_BUCKET = local.buckets.questionnaires
    DB_CLUSTER_ARN        = data.aws_rds_cluster.db.arn
    DB_SECRET_ARN         = local.db_secret_arn
    DB_NAME               = "questionpilot"
    EMBED_MODEL_ID        = var.embed_model_id
    LLM_MODEL_ID          = var.llm_model_id
    USER_POOL_ID          = aws_cognito_user_pool.main.id
    MFA_REQUIRED          = var.mfa_required ? "true" : "false"
    STATE_MACHINE_ARN     = local.state_machine_arn
    FLAG_FUNCTION         = local.flag_function_name
  }

  statements = {
    for k, a in local.access : k => concat(
      [{
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.fn[k].arn}:*"
      }],
      length(a.tables) > 0 ? [{
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query", "dynamodb:Scan", "dynamodb:BatchWriteItem"]
        Resource = flatten([for t in a.tables : [local.table_arns[t], "${local.table_arns[t]}/index/*"]])
      }] : [],
      a.rds ? [
        {
          Effect   = "Allow"
          Action   = ["rds-data:ExecuteStatement", "rds-data:BeginTransaction", "rds-data:CommitTransaction", "rds-data:RollbackTransaction"]
          Resource = data.aws_rds_cluster.db.arn
        },
        {
          Effect   = "Allow"
          Action   = ["secretsmanager:GetSecretValue"]
          Resource = local.db_secret_arn
        },
      ] : [],
      a.bedrock ? [{
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel"]
        Resource = ["arn:${data.aws_partition.current.partition}:bedrock:*::foundation-model/*", "arn:${data.aws_partition.current.partition}:bedrock:*:${local.account_id}:inference-profile/*"]
      }] : [],
      a.cognito ? [{
        Effect = "Allow"
        Action = ["cognito-idp:AdminCreateUser", "cognito-idp:AdminAddUserToGroup", "cognito-idp:AdminRemoveUserFromGroup", "cognito-idp:AdminUpdateUserAttributes",
        "cognito-idp:AdminEnableUser", "cognito-idp:AdminDisableUser", "cognito-idp:AdminUserGlobalSignOut", "cognito-idp:AdminSetUserPassword", "cognito-idp:AdminGetUser",
        "cognito-idp:AdminDeleteSoftwareToken"]
        Resource = aws_cognito_user_pool.main.arn
      }] : [],
      # Every API function checks that the caller has set up two-step sign-in (common/mfa.py).
      contains(keys(local.api_functions), k) ? [{
        Effect   = "Allow"
        Action   = ["cognito-idp:AdminGetUser"]
        Resource = aws_cognito_user_pool.main.arn
      }] : [],
      a.s3_docs != "" ? [{
        Effect   = "Allow"
        Action   = a.s3_docs == "rw" ? ["s3:GetObject", "s3:PutObject", "s3:ListBucket"] : ["s3:GetObject"]
        Resource = a.s3_docs == "rw" ? [aws_s3_bucket.b["docs"].arn, "${aws_s3_bucket.b["docs"].arn}/*"] : ["${aws_s3_bucket.b["docs"].arn}/*"]
      }] : [],
      a.s3_q != "" ? [{
        Effect   = "Allow"
        Action   = a.s3_q == "rw" ? ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"] : ["s3:GetObject"]
        Resource = a.s3_q == "rw" ? [aws_s3_bucket.b["questionnaires"].arn, "${aws_s3_bucket.b["questionnaires"].arn}/*"] : ["${aws_s3_bucket.b["questionnaires"].arn}/*"]
      }] : [],
      a.sfn_start ? [{
        Effect   = "Allow"
        Action   = ["states:StartExecution", "states:StopExecution"]
        Resource = [local.state_machine_arn, "arn:${data.aws_partition.current.partition}:states:${var.region}:${local.account_id}:execution:${local.state_machine_name}:*"]
      }] : [],
      a.sfn_success ? [{
        Effect   = "Allow"
        Action   = ["states:SendTaskSuccess"]
        Resource = "*" # task tokens are the credential; this action does not support resource-level permissions
      }] : [],
      a.invoke_flag ? [{
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = "arn:${data.aws_partition.current.partition}:lambda:${var.region}:${local.account_id}:function:${local.flag_function_name}"
      }] : [],
    )
  }
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.fn_prefix}${each.key}"
  retention_in_days = var.log_retention_days
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "fn" {
  for_each           = local.functions
  name               = "${local.fn_prefix}${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "fn" {
  for_each = local.functions
  name     = "access"
  role     = aws_iam_role.fn[each.key].id
  policy   = jsonencode({ Version = "2012-10-17", Statement = local.statements[each.key] })
}

resource "aws_lambda_function" "fn" {
  for_each         = local.functions
  function_name    = "${local.fn_prefix}${each.key}"
  role             = aws_iam_role.fn[each.key].arn
  handler          = each.value.handler
  runtime          = "python3.12"
  timeout          = each.value.timeout
  memory_size      = each.value.memory
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256

  environment {
    variables = local.environment
  }

  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy.fn]
}
