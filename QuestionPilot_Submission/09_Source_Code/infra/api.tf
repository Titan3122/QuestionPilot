# ---------- HTTP API: JWT authorizer (Cognito) and one Lambda function per resource ----------
# Every route listed here must exist in backend/src/lambdas/<name>/handler.py and in
# 11_Developer_Documentation/openapi.yaml (checked by backend/tests/test_contract.py).

locals {
  api_functions = {
    me = {
      handler = "lambdas.me.handler.handler"
      routes  = ["GET /api/me"]
    }
    users = {
      handler = "lambdas.users.handler.handler"
      routes = [
        "GET /api/users",
        "POST /api/users",
        "PATCH /api/users/{user_id}",
        "POST /api/users/{user_id}/reset-password",
        "POST /api/users/{user_id}/reset-mfa",
      ]
    }
    documents = {
      handler = "lambdas.documents.handler.handler"
      routes = [
        "GET /api/documents",
        "POST /api/documents/upload-url",
        "GET /api/documents/{doc_id}",
        "PATCH /api/documents/{doc_id}",
        "DELETE /api/documents/{doc_id}",
      ]
    }
    questionnaires = {
      handler = "lambdas.questionnaires.handler.handler"
      routes = [
        "GET /api/questionnaires",
        "POST /api/questionnaires/upload-url",
        "POST /api/questionnaires/{questionnaire_id}/preview",
        "POST /api/questionnaires/{questionnaire_id}/start",
        "GET /api/questionnaires/{questionnaire_id}",
        "DELETE /api/questionnaires/{questionnaire_id}",
        "GET /api/questionnaires/{questionnaire_id}/questions",
        "GET /api/questionnaires/{questionnaire_id}/export-url",
      ]
    }
    tasks = {
      handler = "lambdas.tasks.handler.handler"
      routes = [
        "GET /api/tasks",
        "GET /api/tasks/{task_id}",
        "POST /api/tasks/{task_id}/resolve",
      ]
    }
    library = {
      handler = "lambdas.library.handler.handler"
      routes = [
        "GET /api/library",
        "POST /api/library/search",
        "GET /api/library/{answer_id}",
        "PUT /api/library/{answer_id}",
        "DELETE /api/library/{answer_id}",
        "GET /api/library/{answer_id}/versions",
        "POST /api/library/{answer_id}/revert",
      ]
    }
    dashboard = {
      handler = "lambdas.dashboard.handler.handler"
      routes  = ["GET /api/dashboard"]
    }
    settings = {
      handler = "lambdas.settings.handler.handler"
      routes = [
        "GET /api/settings",
        "PUT /api/settings",
      ]
    }
  }

  api_routes = {
    for r in flatten([for fn, f in local.api_functions : [for route in f.routes : { key = route, fn = fn }]]) : r.key => r.fn
  }
}

resource "aws_apigatewayv2_api" "api" {
  name          = "${local.prefix}-api"
  protocol_type = "HTTP"
  # No CORS block: the browser calls the API through CloudFront on the same origin as the web app.
}

resource "aws_apigatewayv2_authorizer" "jwt" {
  api_id           = aws_apigatewayv2_api.api.id
  name             = "cognito-jwt"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.main.id}"
    audience = [aws_cognito_user_pool_client.web.id]
  }
}

resource "aws_apigatewayv2_integration" "fn" {
  for_each               = local.api_functions
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.fn[each.key].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "r" {
  for_each           = local.api_routes
  api_id             = aws_apigatewayv2_api.api.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.fn[each.value].id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.jwt.id
}

resource "aws_cloudwatch_log_group" "api_access" {
  name              = "/aws/apigateway/${local.prefix}"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 100
    throttling_rate_limit  = 50
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_access.arn
    format = jsonencode({
      requestId = "$context.requestId", ip = "$context.identity.sourceIp", route = "$context.routeKey",
      status    = "$context.status", latency = "$context.responseLatency", user = "$context.authorizer.claims.sub"
    })
  }
}

resource "aws_lambda_permission" "api" {
  for_each      = local.api_functions
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}
