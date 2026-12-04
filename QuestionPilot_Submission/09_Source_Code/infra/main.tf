locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = var.name

  # Deterministic names so resources can reference each other without dependency cycles.
  buckets = {
    web            = "${local.prefix}-${local.account_id}-web"
    docs           = "${local.prefix}-${local.account_id}-docs"
    questionnaires = "${local.prefix}-${local.account_id}-questionnaires"
  }
  tables = {
    users          = "${local.prefix}-users"
    questionnaires = "${local.prefix}-questionnaires"
    questions      = "${local.prefix}-questions"
    tasks          = "${local.prefix}-tasks"
    settings       = "${local.prefix}-settings"
  }
  state_machine_name = "${local.prefix}-process-questionnaire"
  state_machine_arn  = "arn:${data.aws_partition.current.partition}:states:${var.region}:${local.account_id}:stateMachine:${local.state_machine_name}"
  fn_prefix          = "${local.prefix}-"
  flag_function_name = "${local.fn_prefix}flag_outdated"

  package_dir = var.lambda_package_dir != "" ? var.lambda_package_dir : "${path.module}/../backend/build/package"
}

data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = local.package_dir
  output_path = "${path.module}/.build/lambda.zip"
}
