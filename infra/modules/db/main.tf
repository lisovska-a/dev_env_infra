resource "aws_db_subnet_group" "database" {
  name       = "db-subnets-dev"
  subnet_ids = var.private_subnet_ids
  tags       = { Name = "db-subnets-dev" }
}

resource "aws_security_group" "database" {
  name        = var.identifier
  description = "Private PostgreSQL database; backend instances only"
  vpc_id      = var.vpc_id
  tags        = { Name = var.identifier }
}

resource "aws_vpc_security_group_ingress_rule" "postgres_from_app" {
  security_group_id            = aws_security_group.database.id
  referenced_security_group_id = var.app_security_group_id
  description                  = "PostgreSQL only from the backend security group"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_db_instance" "postgres" {
  identifier     = var.identifier
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class
  db_name        = var.db_name
  username       = var.username
  port           = 5432

  # RDS generates, stores, and rotates the password in Secrets Manager.
  # Do not read the secret value into Terraform or put it in user data.
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.database.name
  vpc_security_group_ids = [aws_security_group.database.id]
  publicly_accessible    = false
  multi_az               = var.multi_az

  storage_type      = "gp3"
  allocated_storage = var.allocated_storage
  storage_encrypted = true

  backup_retention_period = var.backup_retention_days
  backup_window           = "03:00-04:00"
  maintenance_window      = "sun:05:00-sun:06:00"
  copy_tags_to_snapshot   = true

  auto_minor_version_upgrade  = true
  allow_major_version_upgrade = false
  deletion_protection         = false
  skip_final_snapshot         = var.skip_final_snapshot
  final_snapshot_identifier   = var.final_snapshot_identifier
  delete_automated_backups    = true

  tags = { Name = var.identifier }
}
