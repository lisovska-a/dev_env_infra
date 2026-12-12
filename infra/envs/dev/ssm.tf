locals {
  # Parameters are literal environment variables, never interpolated shell code.
  ssm_image_parameter = {
    type              = "String"
    description       = "Image digest from the application repository."
    interpolationType = "ENV_VAR"
    allowedPattern    = "^${replace(local.repository_url, ".", "\\.")}@sha256:[a-f0-9]{64}$"
  }
}

resource "aws_ssm_document" "deploy_application" {
  name            = var.ssm_deploy_document
  document_type   = "Command"
  document_format = "JSON"
  target_type     = "/AWS::EC2::Instance"

  content = jsonencode({
    schemaVersion = "2.2"
    description   = "Deploy an approved image digest, check health, and restore the previous container on failure."
    parameters    = { ImageUri = local.ssm_image_parameter }
    mainSteps = [{
      action       = "aws:runShellScript"
      name         = "deployApplication"
      precondition = { StringEquals = ["platformType", "Linux"] }
      inputs = {
        timeoutSeconds = "900"
        runCommand = [join("\n", [
          "#!/bin/bash",
          "set -eu",
          "export APP_REPOSITORY_URL=\"${local.repository_url}\"",
          "set -- \"$SSM_ImageUri\" \"${var.aws_region}\"",
          "install -d -m 0750 /etc/app-dev",
          "cat > /etc/app-dev/runtime.env <<'APP_RUNTIME_ENV'\n${local.app_runtime_environment}\nAPP_RUNTIME_ENV",
          "chmod 0600 /etc/app-dev/runtime.env",
          file("${path.module}/../../../scripts/deploy-app.sh")
        ])]
      }
    }]
  })

  tags = { Name = var.ssm_deploy_document }
}

resource "aws_ssm_document" "migrate_database" {
  name            = var.ssm_migrate_document
  document_type   = "Command"
  document_format = "JSON"
  target_type     = "/AWS::EC2::Instance"

  content = jsonencode({
    schemaVersion = "2.2"
    description   = "Apply numbered SQL migrations using the backend instance's database secret access."
    parameters = {
      ImageUri = local.ssm_image_parameter
      Migrations = {
        type              = "String"
        description       = "Base64-encoded JSON map of migration filenames to SQL; contains no credentials."
        interpolationType = "ENV_VAR"
        allowedPattern    = "^[A-Za-z0-9+/]+={0,2}$"
        maxChars          = 32768
      }
    }
    mainSteps = [{
      action       = "aws:runShellScript"
      name         = "migrateDatabase"
      precondition = { StringEquals = ["platformType", "Linux"] }
      inputs = {
        timeoutSeconds = "900"
        runCommand = [templatefile("${path.module}/../../templates/migrate-db.sh.tftpl", {
          # Connection metadata is fixed by Terraform, not supplied by the caller.
          database_config = base64encode(jsonencode({
            region     = var.aws_region
            host       = module.db.address
            port       = module.db.port
            database   = module.db.db_name
            secret_arn = module.db.master_secret_arn
          }))
          migration_script = file("${path.module}/../../../scripts/migrate-db-remote.py")
        })]
      }
    }]
  })

  tags = { Name = var.ssm_migrate_document }
}
