data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023*-x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_instance" "emqx" {
  ami                         = data.aws_ami.al2023.id
  instance_type               = var.emqx_instance_type
  subnet_id                   = module.network.app[0]
  vpc_security_group_ids      = [module.network.sg["broker"]]
  iam_instance_profile        = aws_iam_instance_profile.ec2_emqx.name
  associate_public_ip_address = false
  depends_on                  = [aws_iam_role_policy.broker, aws_iam_role_policy_attachment.ec2_emqx_ssm, aws_iam_role_policy_attachment.ec2_emqx_ecr]
  metadata_options { http_tokens = "required" }
  root_block_device { encrypted = true }
  user_data_replace_on_change = true

  user_data = <<-EOF
    #!/bin/bash
    set -euo pipefail

    dnf install -y docker openssl amazon-ssm-agent
    umask 077
    systemctl enable --now docker
    systemctl enable --now amazon-ssm-agent

    mkdir -p /opt/emqx/certs

    # Self-signed TLS certificate for internal loopback MQTT port 8883
    openssl req -x509 -newkey rsa:2048 -nodes \
      -keyout /opt/emqx/certs/key.pem \
      -out /opt/emqx/certs/cert.pem \
      -days 365 -addext "subjectAltName=IP:127.0.0.1" \
      -subj "/CN=emqx-uav-broker"

    export AWS_DEFAULT_REGION=${var.aws_region}
    sim=$(aws secretsmanager get-secret-value --secret-id '${aws_secretsmanager_secret_version.runtime["SIM_PASSWORD"].arn}' --query SecretString --output text)
    backend=$(aws secretsmanager get-secret-value --secret-id '${aws_secretsmanager_secret_version.runtime["MQTT_PASSWORD"].arn}' --query SecretString --output text)
    cat <<USERS > /opt/emqx/init-users.csv
    user_id,password,is_superuser
    UAV-01,$sim,false
    UAV-02,$sim,false
    UAV-03,$sim,false
    UAV-04,$sim,false
    UAV-05,$sim,false
    UAV-06,$sim,false
    UAV-07,$sim,false
    UAV-08,$sim,false
    UAV-09,$sim,false
    UAV-10,$sim,false
    uav-simulator,$sim,false
    uav-backend,$backend,false
    USERS

    cat <<'ACL' > /opt/emqx/acl.conf
    {allow, {user, "uav-backend"}, subscribe, ["$share/workers/uav/+/telemetry", "$share/workers/uav/+/status", "uav/+/telemetry", "uav/+/status"]}.
    {allow, {user, "uav-backend"}, publish, ["uav/+/commands", "swarm/+/commands"]}.
    {allow, {user, "uav-simulator"}, publish, ["uav/+/telemetry", "uav/+/status"]}.
    {allow, {user, "uav-simulator"}, subscribe, ["uav/+/commands", "swarm/+/commands"]}.
    {allow, all, publish, ["uav/$${username}/telemetry", "uav/$${username}/status"]}.
    {allow, all, subscribe, ["uav/$${username}/commands", "swarm/+/commands"]}.
    {deny, all}.
    ACL

    cat <<CONF > /opt/emqx/emqx.conf
    node {
      name = "emqx@127.0.0.1"
      cookie = "$(openssl rand -hex 32)"
      data_dir = "data"
    }

    listeners.tcp.default {
      bind = "0.0.0.0:1883"
      enable_authn = true
    }

    listeners.ssl.default {
      bind = "0.0.0.0:8883"
      enable_authn = true
      ssl_options {
        certfile = "/opt/emqx/etc/certs/uav-cert.pem"
        keyfile = "/opt/emqx/etc/certs/uav-key.pem"
        verify = verify_none
      }
    }

    authentication = [
      {
        mechanism = password_based
        backend = built_in_database
        user_id_type = username
        bootstrap_file = "/opt/emqx/etc/init-users.csv"
        bootstrap_type = plain
      }
    ]

    authorization {
      no_match = deny
      sources = [
        {
          type = file
          enable = true
          path = "/opt/emqx/etc/uav-acl.conf"
        }
      ]
    }
    CONF

    cat <<SIMENV > /opt/emqx/simulator.env
    AWS_REGION=${var.aws_region}
    MQTT_BROKER_PORT=8883
    MQTT_TLS_ENABLED=true
    MQTT_CA_CERT_PATH=/run/uav-broker.pem
    SIM_IMAGE_URI=${aws_ecr_repository.simulator.repository_url}:${var.image_tag}
    MQTT_PASSWORD=$sim
    SIMENV

    chown 1000:1000 /opt/emqx/certs/*.pem /opt/emqx/*.csv /opt/emqx/*.conf
    chmod 644 /opt/emqx/certs/cert.pem
    chmod 600 /opt/emqx/simulator.env

    docker rm -f uav-emqx || true
    docker run -d \
      --name uav-emqx \
      --restart unless-stopped \
      -p 1883:1883 \
      -p 127.0.0.1:8883:8883 \
      -v /opt/emqx/emqx.conf:/opt/emqx/etc/emqx.conf:ro \
      -v /opt/emqx/acl.conf:/opt/emqx/etc/uav-acl.conf:ro \
      -v /opt/emqx/init-users.csv:/opt/emqx/etc/init-users.csv:ro \
      -v /opt/emqx/certs/cert.pem:/opt/emqx/etc/certs/uav-cert.pem:ro \
      -v /opt/emqx/certs/key.pem:/opt/emqx/etc/certs/uav-key.pem:ro \
      emqx/emqx:5.8.0
    aws ecr get-login-password | docker login --username AWS --password-stdin ${split("/", aws_ecr_repository.simulator.repository_url)[0]}
    docker run -d --restart unless-stopped --name simulator --network host \
      -v /opt/emqx/certs/cert.pem:/run/uav-broker.pem:ro \
      --env-file /opt/emqx/simulator.env -e MQTT_BROKER_HOST=127.0.0.1 \
      ${aws_ecr_repository.simulator.repository_url}:${var.image_tag}
    docker logout ${split("/", aws_ecr_repository.simulator.repository_url)[0]}
  EOF

  tags = {
    Name = "${var.project_name}-emqx"
  }
}
