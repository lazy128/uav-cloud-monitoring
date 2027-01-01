resource "random_password" "rds_password" {
  length  = 24
  special = false
}

resource "random_password" "redis_auth" {
  length  = 32
  special = false
}

resource "random_password" "mqtt_backend_password" {
  length  = 24
  special = false
}

resource "random_password" "mqtt_uav_password" {
  length  = 24
  special = false
}

resource "random_password" "origin_verify" {
  length  = 32
  special = false
}

# --- Amazon RDS for PostgreSQL 16 (Warm Time-Series) ---

resource "aws_db_subnet_group" "default" {
  name       = "${var.project_name}-rds-subnets"
  subnet_ids = module.network.data
}

resource "aws_db_instance" "postgres" {
  identifier                 = "${var.project_name}-pg"
  engine                     = "postgres"
  engine_version             = "16"
  instance_class             = var.rds_instance_class
  backup_retention_period    = var.backup_days
  multi_az                   = var.database_ha
  auto_minor_version_upgrade = true
  copy_tags_to_snapshot      = true
  allocated_storage          = 20
  storage_encrypted          = true
  storage_type               = "gp3"
  db_name                    = "telemetry"
  username                   = "uav"
  password                   = random_password.rds_password.result
  db_subnet_group_name       = aws_db_subnet_group.default.name
  vpc_security_group_ids     = [module.network.sg["postgres"]]
  publicly_accessible        = false
  skip_final_snapshot        = !var.database_ha
  final_snapshot_identifier  = var.database_ha ? "${var.project_name}-final-${random_string.bucket_suffix.result}" : null
  deletion_protection        = var.database_ha

  tags = {
    Name = "${var.project_name}-pg"
  }
}

# --- Amazon ElastiCache for Redis (Hot State) ---

resource "aws_elasticache_subnet_group" "default" {
  name       = "${var.project_name}-redis-subnets"
  subnet_ids = module.network.data
}

resource "aws_elasticache_replication_group" "redis" {
  replication_group_id       = "${var.project_name}-redis"
  description                = "Hot cache for UAV monitoring"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = var.redis_node_type
  num_cache_clusters         = 1
  port                       = 6379
  transit_encryption_enabled = true
  at_rest_encryption_enabled = true
  auth_token                 = random_password.redis_auth.result
  subnet_group_name          = aws_elasticache_subnet_group.default.name
  security_group_ids         = [module.network.sg["redis"]]
  automatic_failover_enabled = false

  tags = {
    Name = "${var.project_name}-redis"
  }
}
