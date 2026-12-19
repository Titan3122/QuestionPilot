# ---------- Authentication: Cognito user pool, groups, app client ----------

resource "aws_cognito_user_pool" "main" {
  name                     = "${local.prefix}-users"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  # Two-step sign-in with an authenticator app (TOTP). "OPTIONAL" can be switched on for an existing pool without
  # replacing it (users and passwords stay). The app makes it mandatory: the sign-in screen sends every user without
  # it to the set-up step, and the API refuses requests from such users (common/mfa.py, variable mfa_required).
  mfa_configuration = "OPTIONAL"

  software_token_mfa_configuration {
    enabled = true
  }

  admin_create_user_config {
    allow_admin_create_user_only = true # no self-registration; admins create users
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 7
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "admin_only"
      priority = 1
    }
  }

}

resource "aws_cognito_user_group" "g" {
  for_each     = toset(["admin", "user"])
  name         = each.key
  user_pool_id = aws_cognito_user_pool.main.id
  description  = "QuestionPilot ${each.key} role"
}

resource "aws_cognito_user_pool_client" "web" {
  name                          = "${local.prefix}-web"
  user_pool_id                  = aws_cognito_user_pool.main.id
  generate_secret               = false
  prevent_user_existence_errors = "ENABLED"
  explicit_auth_flows           = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]

  id_token_validity      = 60
  access_token_validity  = 60
  refresh_token_validity = 30

  token_validity_units {
    id_token      = "minutes"
    access_token  = "minutes"
    refresh_token = "days"
  }
}
