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
  subnet_id                   = data.aws_subnets.default.ids[0]
  vpc_security_group_ids      = [aws_security_group.ec2_emqx.id]
  iam_instance_profile        = aws_iam_instance_profile.ec2_emqx.name
  associate_public_ip_address = true
  user_data_replace_on_change = true

  user_data = <<-EOF
    #!/bin/bash
    set -euo pipefail

    dnf update -y
    dnf install -y docker openssl amazon-ssm-agent
    systemctl enable --now docker
    systemctl enable --now amazon-ssm-agent

    mkdir -p /opt/emqx/certs

    # Self-signed TLS certificate for internal loopback MQTT port 8883
    openssl req -x509 -newkey rsa:2048 -nodes \
      -keyout /opt/emqx/certs/key.pem \
      -out /opt/emqx/certs/cert.pem \
      -days 365 \
      -subj "/CN=emqx-uav-broker"

    cat <<'USERS' > /opt/emqx/init-users.csv
    user_id,password,is_superuser
    UAV-01,${random_password.mqtt_uav_password.result},false
    UAV-02,${random_password.mqtt_uav_password.result},false
    UAV-03,${random_password.mqtt_uav_password.result},false
    UAV-04,${random_password.mqtt_uav_password.result},false
    UAV-05,${random_password.mqtt_uav_password.result},false
    UAV-06,${random_password.mqtt_uav_password.result},false
    UAV-07,${random_password.mqtt_uav_password.result},false
    UAV-08,${random_password.mqtt_uav_password.result},false
    UAV-09,${random_password.mqtt_uav_password.result},false
    UAV-10,${random_password.mqtt_uav_password.result},false
    uav-simulator,${random_password.mqtt_uav_password.result},false
    uav-backend,${random_password.mqtt_backend_password.result},false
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

    cat <<'CONF' > /opt/emqx/emqx.conf
    node {
      name = "emqx@127.0.0.1"
      cookie = "uavdemo-node-cookie-change-me"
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

    cat <<'SIMENV' > /opt/emqx/simulator.env
    AWS_REGION=${var.aws_region}
    SIM_IMAGE_URI=${aws_ecr_repository.simulator.repository_url}:${var.image_tag}
    MQTT_UAV_PASSWORD=${random_password.mqtt_uav_password.result}
    SIMENV

    chmod 644 /opt/emqx/certs/cert.pem /opt/emqx/certs/key.pem /opt/emqx/init-users.csv /opt/emqx/acl.conf /opt/emqx/emqx.conf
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
  EOF

  tags = {
    Name = "${var.project_name}-emqx"
  }
}
