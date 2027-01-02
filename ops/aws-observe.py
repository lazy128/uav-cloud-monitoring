"""Read-only AWS observations for the isolated UAV deployment. No IDs or secrets in output."""
import concurrent.futures
import datetime
import json
import os
import subprocess
import sys

project = os.environ["PROJECT"]
cluster = project + "-cluster"
region = "ap-southeast-2"
services = ["uav-backend-api", "uav-backend-worker"]


def aws(*args):
    return json.loads(subprocess.check_output(["aws", *args, "--output", "json", "--no-cli-pager"]))


def edge():
    cdn = aws("cloudfront", "get-distribution", "--id", os.environ["DISTRIBUTION"])["Distribution"]
    config = cdn["DistributionConfig"]
    origins = config["Origins"]["Items"]
    alb, = aws("elbv2", "describe-load-balancers", "--names", project + "-alb")["LoadBalancers"]
    target, = aws("elbv2", "describe-target-groups", "--names", project + "-tg")["TargetGroups"]
    health = aws("elbv2", "describe-target-health", "--target-group-arn", target["TargetGroupArn"])
    acl = aws("wafv2", "get-web-acl", "--scope", "CLOUDFRONT", "--region", "us-east-1",
              "--name", project, "--id", config["WebACLId"].split("/")[-1])["WebACL"]
    return [
        f"CloudFront  {cdn['Status']}  {len(origins)} origins",
        f"S3 OAC      {any(o.get('OriginAccessControlId') for o in origins)}",
        f"VPC origin  {any(o.get('VpcOriginConfig', {}).get('VpcOriginId') for o in origins)}",
        f"WAF linked  {config['WebACLId'] == acl['ARN']}  count rules: " +
        str(sum("Count" in rule.get("OverrideAction", rule.get("Action", {})) for rule in acl["Rules"])),
        f"ALB         {alb['Scheme']}  {alb['State']['Code']}  {len(alb['AvailabilityZones'])} AZs",
        f"Targets     {target['HealthCheckPath']}  " +
        ", ".join(h["TargetHealth"]["State"] for h in health["TargetHealthDescriptions"])
    ]


def runtime():
    db = aws("rds", "describe-db-instances", "--db-instance-identifier", project + "-pg")["DBInstances"][0]
    redis = aws("elasticache", "describe-replication-groups", "--replication-group-id", project + "-redis")["ReplicationGroups"][0]
    broker = aws("ec2", "describe-instances", "--filters", "Name=tag:Name,Values="+project+"-emqx",
                 "Name=instance-state-name,Values=running")["Reservations"][0]["Instances"][0]
    alarms = aws("cloudwatch", "describe-alarms", "--alarm-name-prefix", project)["MetricAlarms"]
    return [
        f"RDS         {db['Engine']} {db['EngineVersion']}  {db['DBInstanceStatus']}  public={db['PubliclyAccessible']}",
        f"Redis       {redis['Status']}  TLS={redis['TransitEncryptionEnabled']}",
        f"EC2 broker  {broker['State']['Name']}  {broker['InstanceType']}  public IP={'PublicIpAddress' in broker}",
        f"CloudWatch  {len(alarms)} alarms"
    ]


def ecs():
    rows = []
    result = aws("ecs", "describe-services", "--cluster", cluster, "--services", *services)["services"]
    assert len(result) == len(services)
    for svc in sorted(result, key=lambda v: v["serviceName"]):
        task = aws("ecs", "describe-task-definition", "--task-definition", svc["taskDefinition"])["taskDefinition"]
        primary, = (d for d in svc["deployments"] if d["status"] == "PRIMARY")
        rows.append(f"{svc['serviceName']}  {svc['launchType']}  {svc['runningCount']}/{svc['desiredCount']} running")
        rows.append(f"  Revision {task['revision']}  {primary['rolloutState']}  public IP={svc['networkConfiguration']['awsvpcConfiguration']['assignPublicIp']}")
        rows.append("  Image tag  " + task["containerDefinitions"][0]["image"].split(":")[-1])
    return rows


if __name__ == "__main__":
    assert os.environ["AWS_REGION"] == region
    print(datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), region, project)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for lines in pool.map(lambda f: f(), [ecs] if "--ecs" in sys.argv else [edge, runtime, ecs]):
            print(*lines, sep="\n")
