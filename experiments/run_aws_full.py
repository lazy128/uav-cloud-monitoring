#!/usr/bin/env python3
"""End-to-end AWS ECS Fargate experiment: deploy, measure (baseline, stress + auto-scaling,
API latency, S3 archive, swarm command, worker task failover, CloudWatch), and cleanup.

All measurements are collected from live AWS services in a dedicated test account (ap-southeast-2).
Keep raw logs, state and plans private.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time

ACCOUNT_ID = os.environ.get("UAV_AWS_ACCOUNT_ID", "")
REGION = "ap-southeast-2"
PREFIX = "uav-lab-example"
IMAGE_TAG = "cdd4fa5"
PROFILE = "uav-experiment"
CLUSTER = f"{PREFIX}-cluster"
DISTRO = "Ubuntu"

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_DIR = REPO_ROOT / "experiments" / ".run"
INFRA_DIR = RUN_DIR / "source-cdd4fa5" / "infra" / "terraform"
TF_EXE = RUN_DIR / "terraform-1.17.3" / "terraform.exe"
RESULTS_DIR = REPO_ROOT / "experiments" / "results" / "aws-sydney"

PRIVATE_TARGETS = [
    "aws_appautoscaling_policy.api_cpu",
    "aws_appautoscaling_policy.worker_cpu",
    "aws_vpc_security_group_ingress_rule.benchmark_scrape",
    "aws_vpc_security_group_egress_rule.benchmark_tasks",
    "aws_s3_bucket_public_access_block.flight_logs",
    "aws_s3_bucket_server_side_encryption_configuration.flight_logs",
    "aws_iam_role_policy_attachment.ecs_task_execution",
    "aws_iam_role_policy_attachment.ec2_emqx_ssm",
    "aws_iam_role_policy_attachment.ec2_emqx_ecr",
    "aws_iam_role_policy.backend_s3_access",
]

FORBIDDEN_TYPES = {
    "aws_cloudfront_distribution",
    "aws_lb",
    "aws_lb_listener",
    "aws_lb_listener_rule",
    "aws_nat_gateway",
    "aws_vpc",
    "aws_route_table",
}

SELECT_METRICS = r'''
/^uav_telemetry_messages_total[{ ]/ { received += $2 }
/^uav_telemetry_dropped_total[{ ]/ { dropped += $2 }
/^uav_telemetry_written_total / { print "written", $2 }
/^uav_telemetry_flush_errors_total / { print "flush_errors", $2 }
/^uav_geofence_warnings_total[{ ]/ { geofence += $2 }
/^uav_collision_avoidance_total / { print "collision", $2 }
/^uav_commands_published_total[{ ]/ { commands += $2 }
/^timescaledb_queue_size / { print "queue_size", $2 }
/^process_start_time_seconds / { print "process_started", $2 }
/^timescaledb_batch_write_seconds_bucket\{le="/ {
    bound = $1
    sub(/^timescaledb_batch_write_seconds_bucket\{le="/, "", bound)
    sub(/"\}$/, "", bound)
    print "bucket", bound, $2
}
END {
    printf "received %.0f\ndropped %.0f\ngeofence %.0f\ncommands %.0f\n", received, dropped, geofence, commands
}
'''


def iso(epoch: float | None = None) -> str:
    dt = datetime.now(timezone.utc) if epoch is None else datetime.fromtimestamp(epoch, timezone.utc)
    return dt.isoformat()


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def aws_json(*command: str, region: str = REGION, payload: dict | None = None, timeout: int = 60) -> dict | list:
    cmd = [
        "wsl.exe", "-d", DISTRO, "-e", "aws", *command,
        "--profile", PROFILE, "--region", region, "--output", "json", "--no-cli-pager",
        "--cli-connect-timeout", "5", "--cli-read-timeout", "20",
    ]
    if payload is not None:
        cmd.extend(["--cli-input-json", json.dumps(payload)])
    res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"AWS {' '.join(command[:2])} failed: {res.stderr.strip()}")
    return json.loads(res.stdout) if res.stdout.strip() else {}


def aws_text(*command: str, region: str = REGION, timeout: int = 60) -> str:
    cmd = [
        "wsl.exe", "-d", DISTRO, "-e", "aws", *command,
        "--profile", PROFILE, "--region", region, "--output", "text", "--no-cli-pager",
    ]
    res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"AWS {' '.join(command[:2])} failed: {res.stderr.strip()}")
    return res.stdout.strip()


def tf_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "AWS_CONFIG_FILE": str(RUN_DIR / "aws-terraform.cfg"),
        "AWS_PROFILE": "uav-terraform",
        "AWS_SDK_LOAD_CONFIG": "1",
        "TF_VAR_aws_region": REGION,
        "TF_VAR_project_name": PREFIX,
        "TF_VAR_image_tag": IMAGE_TAG,
        "TF_IN_AUTOMATION": "1",
    })
    return env


def run_tf(*args: str, log_path: Path | None = None, timeout: int = 1200) -> str:
    cmd = [str(TF_EXE), f"-chdir={INFRA_DIR}", *args]
    res = subprocess.run(cmd, env=tf_env(), stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, encoding="utf-8", timeout=timeout)
    combined = (res.stdout or "") + (("\n" + res.stderr) if res.stderr else "")
    if log_path is not None:
        log_path.write_text(combined, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"terraform {args[0]} failed (rc={res.returncode}): {combined[-1500:]}")
    return res.stdout


def verify_account_and_plan() -> dict:
    ident = aws_json("sts", "get-caller-identity")
    if ident["Account"] != ACCOUNT_ID:
        raise RuntimeError(f"Wrong AWS account: {ident['Account']}")
    plan = aws_json("freetier", "get-account-plan-state", region="us-east-1")
    if plan["accountId"] != ACCOUNT_ID or plan["accountPlanType"] != "FREE" or plan["accountPlanStatus"] != "ACTIVE":
        raise RuntimeError(f"Unexpected Free Tier state: {plan}")
    if plan["accountPlanRemainingCredits"]["amount"] < 5:
        raise RuntimeError("Insufficient Free Tier credits")
    log(f"Verified AWS account {ACCOUNT_ID} ({plan['accountPlanType']}, credits=${plan['accountPlanRemainingCredits']['amount']})")
    return plan


def deploy_ecr_and_push() -> None:
    log("Phase A: Creating ECR repositories...")
    run_tf(
        "plan", "-input=false", "-no-color",
        "-target=aws_ecr_repository.backend",
        "-target=aws_ecr_repository.simulator",
        "-out=experiment-ecr-v2.tfplan",
        log_path=RUN_DIR / "aws-ecr-v2-plan.txt",
    )
    run_tf("apply", "-input=false", "-no-color", "experiment-ecr-v2.tfplan", log_path=RUN_DIR / "aws-ecr-v2-apply.txt")

    registry = f"{ACCOUNT_ID}.dkr.ecr.{REGION}.amazonaws.com"
    token = aws_text("ecr", "get-login-password")
    auth = base64.b64encode(f"AWS:{token}".encode()).decode()
    docker_cfg_dir = RUN_DIR / "docker-aws-config"
    docker_cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = docker_cfg_dir / "config.json"
    cfg_file.write_text(json.dumps({"auths": {registry: {"auth": auth}}}), encoding="utf-8")

    env = os.environ.copy()
    env["DOCKER_HOST"] = "npipe:////./pipe/dockerDesktopLinuxEngine"
    try:
        for local_img, repo in [
            (f"uav-experiment-backend:{IMAGE_TAG}", f"{registry}/{PREFIX}-backend:{IMAGE_TAG}"),
            (f"uav-experiment-simulator:{IMAGE_TAG}", f"{registry}/{PREFIX}-simulator:{IMAGE_TAG}"),
        ]:
            log(f"Pushing {local_img} -> {repo}")
            subprocess.run(["docker", "--config", str(docker_cfg_dir), "tag", local_img, repo], env=env, check=True)
            subprocess.run(["docker", "--config", str(docker_cfg_dir), "push", "-q", repo], env=env, check=True)
    finally:
        cfg_file.unlink(missing_ok=True)


def deploy_private_stack() -> tuple[str, str]:
    log("Phase B: Planning isolated private AWS stack...")
    plan_args = ["plan", "-input=false", "-no-color"] + [f"-target={t}" for t in PRIVATE_TARGETS] + ["-out=experiment-private-v2.tfplan"]
    run_tf(*plan_args, log_path=RUN_DIR / "aws-private-v2-plan.txt")
    plan_json = json.loads(run_tf("show", "-json", "experiment-private-v2.tfplan"))
    changes = [c for c in plan_json.get("resource_changes", [])
               if c.get("mode") == "managed" and c["change"]["actions"] != ["no-op"]]
    for c in changes:
        if c["type"] in FORBIDDEN_TYPES or c["change"]["actions"] != ["create"]:
            raise RuntimeError(f"Unsafe plan action: {c['address']} ({c['type']} {c['change']['actions']})")
    log(f"Verified {len(changes)} create-only private resources. Applying (takes ~7 min)...")
    run_tf("apply", "-input=false", "-no-color", "experiment-private-v2.tfplan",
           log_path=RUN_DIR / "aws-private-v2-apply.txt", timeout=1200)

    state = json.loads(run_tf("show", "-json"))
    resources = state["values"]["root_module"]["resources"]
    instance_id = next(r["values"]["id"] for r in resources if r["address"] == "aws_instance.emqx")
    bucket = next(r["values"]["bucket"] for r in resources if r["address"] == "aws_s3_bucket.flight_logs")
    log(f"Apply complete! EC2={instance_id}, S3 bucket={bucket}")
    return instance_id, bucket


def wait_for_services_and_ssm(instance_id: str) -> None:
    log("Waiting for ECS services (api, worker) to become stable...")
    cmd = [
        "wsl.exe", "-d", DISTRO, "-e", "aws", "ecs", "wait", "services-stable",
        "--profile", PROFILE, "--region", REGION, "--cluster", CLUSTER,
        "--services", "uav-backend-api", "uav-backend-worker", "--no-cli-pager",
    ]
    subprocess.run(cmd, check=True, timeout=600)
    log("ECS services stable. Waiting for EC2 SSM agent Online...")
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        info = aws_json("ssm", "describe-instance-information", "--filters", f"Key=InstanceIds,Values={instance_id}")
        if any(i.get("PingStatus") == "Online" for i in info.get("InstanceInformationList", [])):
            log("EC2 SSM agent is Online.")
            return
        time.sleep(5)
    raise RuntimeError("EC2 did not come Online in SSM")


def ssm_run(instance_id: str, commands: list[str], comment: str, exec_timeout: int = 180) -> str:
    resp = aws_json("ssm", "send-command", payload={
        "DocumentName": "AWS-RunShellScript",
        "InstanceIds": [instance_id],
        "Comment": comment,
        "TimeoutSeconds": max(60, exec_timeout),
        "Parameters": {"commands": commands, "executionTimeout": [str(exec_timeout)]},
    })
    cid = resp["Command"]["CommandId"]
    deadline = time.monotonic() + exec_timeout + 60
    time.sleep(2)
    while time.monotonic() < deadline:
        try:
            inv = aws_json("ssm", "get-command-invocation", "--command-id", cid, "--instance-id", instance_id)
        except RuntimeError as e:
            if "InvocationDoesNotExist" in str(e):
                time.sleep(2)
                continue
            raise
        st = inv["Status"]
        if st == "Success" and inv["ResponseCode"] == 0:
            return inv["StandardOutputContent"]
        if st not in ("Pending", "InProgress", "Delayed"):
            raise RuntimeError(f"SSM '{comment}' {st} (rc={inv.get('ResponseCode')}): {inv.get('StandardErrorContent', '')[-1000:]}")
        time.sleep(3)
    raise RuntimeError(f"SSM '{comment}' timed out")


def set_simulator(instance_id: str, mode: str) -> str:
    log(f"Setting AWS EC2 simulator -> {mode}")
    res = subprocess.run(
        [sys.executable, "-X", "utf8", "-u", str(RUN_DIR / "run-private-simulator.py"), instance_id, mode],
        capture_output=True, text=True, encoding="utf-8", timeout=360,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Simulator {mode} failed: {res.stderr.strip()}")
    return res.stdout.strip()


def list_service_tasks(service: str) -> dict[str, dict]:
    arns = aws_json("ecs", "list-tasks", "--cluster", CLUSTER, "--service-name", service, "--desired-status", "RUNNING")["taskArns"]
    if not arns:
        return {}
    desc = aws_json("ecs", "describe-tasks", "--cluster", CLUSTER, "--tasks", *arns)
    out = {}
    prefix = f"arn:aws:ecs:{REGION}:{ACCOUNT_ID}:task/{CLUSTER}/"
    for t in desc["tasks"]:
        if t.get("lastStatus") != "RUNNING":
            continue
        tid = t["taskArn"].removeprefix(prefix)
        eni = next(a for a in t["attachments"] if a["type"] == "ElasticNetworkInterface")
        details = {d["name"]: d["value"] for d in eni["details"]}
        out[tid] = {
            "arn": t["taskArn"],
            "ip": details["privateIPv4Address"],
            "az": t.get("availabilityZone"),
            "health": t.get("healthStatus"),
            "started_at": t.get("startedAt"),
        }
    return out


def describe_services_summary() -> list[dict]:
    svcs = aws_json("ecs", "describe-services", "--cluster", CLUSTER, "--services", "uav-backend-api", "uav-backend-worker")["services"]
    return [
        {
            "service": s["serviceName"],
            "running": s["runningCount"],
            "desired": s["desiredCount"],
            "pending": s["pendingCount"],
            "launch": s.get("launchType"),
            "recent_events": [{"at": e["createdAt"], "message": e["message"]} for e in s.get("events", [])[:8]],
        }
        for s in svcs
    ]


def scrape_workers(instance_id: str, workers: dict[str, dict]) -> dict[str, dict]:
    cmds = ["set -euo pipefail"]
    for tid, info in sorted(workers.items()):
        ip = info["ip"]
        cmds.append(f"printf 'task %s %s\\n' {tid} \"$(date +%s.%N)\"")
        cmds.append(
            f"curl --fail --silent --show-error --connect-timeout 2 --max-time 4 http://{ip}:8000/metrics"
            f" | awk {shlex.quote(SELECT_METRICS)}"
        )
    text = ssm_run(instance_id, cmds, "Scrape worker Prometheus metrics")
    samples: dict[str, dict] = {}
    cur = None
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        kind, *vals = parts
        if kind == "task":
            cur = {"scrape_epoch": float(vals[1]), "buckets": {}, "received": 0, "written": 0,
                   "dropped": 0, "flush_errors": 0, "geofence": 0, "collision": 0, "commands": 0, "queue_size": 0.0}
            samples[vals[0]] = cur
        elif cur is not None:
            if kind == "bucket":
                cur["buckets"][vals[0]] = int(float(vals[1]))
            elif kind in ("process_started", "queue_size"):
                cur[kind] = float(vals[0])
            else:
                cur[kind] = int(float(vals[0]))
    return samples


def histogram_p95_ms(buckets: dict[str, int]) -> float | None:
    count = buckets.get("+Inf", 0)
    if not count:
        return None
    prev_b, prev_c = 0.0, 0
    target = 0.95 * count
    for bound, cum in sorted((float(k), v) for k, v in buckets.items()):
        if cum >= target:
            if math.isinf(bound):
                return prev_b * 1000.0
            frac = (target - prev_c) / max(1, (cum - prev_c))
            return 1000.0 * (prev_b + frac * (bound - prev_b))
        prev_b, prev_c = bound, cum
    return None


def measure_worker_window(instance_id: str, duration: int, scenario: str) -> tuple[dict, dict]:
    workers_before = list_service_tasks("uav-backend-worker")
    log(f"Measuring {scenario} across {len(workers_before)} ECS workers for {duration}s...")
    t0 = time.monotonic()
    before = scrape_workers(instance_id, workers_before)
    time.sleep(max(0, duration - (time.monotonic() - t0)))
    workers_after = list_service_tasks("uav-backend-worker")
    after = scrape_workers(instance_id, workers_after)

    common = sorted(set(before) & set(after))
    totals = {k: 0 for k in ("received", "written", "dropped", "flush_errors", "geofence", "collision", "commands")}
    rates = {k: 0.0 for k in totals}
    per_worker = {}
    durations = []
    merged_buckets = dict.fromkeys(next(iter(before.values()))["buckets"], 0)

    for tid in common:
        b, a = before[tid], after[tid]
        elapsed = a["scrape_epoch"] - b["scrape_epoch"]
        durations.append(elapsed)
        pw = {"elapsed_seconds": round(elapsed, 2), "az": workers_before[tid]["az"], "ip": workers_before[tid]["ip"]}
        for k in totals:
            delta = max(0, a[k] - b[k])
            totals[k] += delta
            rates[k] += delta / elapsed
            pw[k] = delta
            pw[f"{k}_per_s"] = round(delta / elapsed, 2)
        pw["queue_size_end"] = a["queue_size"]
        per_worker[tid] = pw
        for bound in merged_buckets:
            merged_buckets[bound] += max(0, a["buckets"][bound] - b["buckets"][bound])

    summary = {
        "scenario": scenario,
        "workers_before": len(workers_before),
        "workers_after": len(workers_after),
        "workers_stable": set(workers_before) == set(workers_after),
        "start_utc": iso(min(s["scrape_epoch"] for s in before.values())),
        "end_utc": iso(max(s["scrape_epoch"] for s in after.values())),
        "observed_duration_seconds_min": min(durations),
        "observed_duration_seconds_max": max(durations),
        "received_messages_per_second": rates["received"],
        "written_rows_per_second": rates["written"],
        "batch_write_p95_ms": histogram_p95_ms(merged_buckets),
        "batch_write_observations": merged_buckets["+Inf"],
        "window_counter_deltas": totals,
        "per_worker": per_worker,
        "batch_write_bucket_deltas": merged_buckets,
    }
    raw = {"workers_before": workers_before, "workers_after": workers_after, "before": before, "after": after}
    return summary, raw


def run_api_benchmarks(instance_id: str, api_ip: str, uav_id: str, requests_per_path: int = 200,
                       do_swarm: bool = False, do_archive: bool = False) -> dict:
    py_script = f'''
import json, statistics, time, urllib.request
base = "http://{api_ip}:8000"
out = {{}}
with urllib.request.urlopen(base + "/health/ready", timeout=10) as r:
    out["health_ready"] = json.loads(r.read())
with urllib.request.urlopen(base + "/api/uavs", timeout=10) as r:
    uavs_body = json.loads(r.read())
    uav_list = uavs_body.get("uavs", uavs_body) if isinstance(uavs_body, dict) else uavs_body
    out["active_uav_count"] = len(uav_list) if isinstance(uav_list, list) else None
    sample_id = "{uav_id}"
    if isinstance(uav_list, list) and uav_list:
        ids = [u.get("uav_id") for u in uav_list if isinstance(u, dict) and u.get("uav_id")]
        if sample_id not in ids and ids:
            sample_id = sorted(ids)[0]
    out["sample_uav_id"] = sample_id

paths = ["/health/ready", "/api/uavs", f"/api/uavs/{{sample_id}}/path", f"/api/uavs/{{sample_id}}/history"]
lat = {{}}
for path in paths:
    samples = []
    errors = 0
    for _ in range({requests_per_path}):
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(base + path, timeout=10) as r:
                r.read()
                if r.status != 200:
                    errors += 1
                    continue
        except Exception:
            errors += 1
            continue
        samples.append((time.perf_counter() - t) * 1000.0)
    samples.sort()
    q = lambda p: samples[min(len(samples) - 1, int(round(p * (len(samples) - 1))))] if samples else None
    lat[path] = {{
        "requests": {requests_per_path},
        "errors": errors,
        "p50_ms": q(0.50),
        "p95_ms": q(0.95),
        "p99_ms": q(0.99),
        "mean_ms": statistics.fmean(samples) if samples else None,
        "max_ms": samples[-1] if samples else None,
    }}
out["latency"] = lat

if {str(do_swarm)}:
    payload = json.dumps({{
        "command": "FORMATION_SYNC", "formation": "CIRCLE",
        "radius_km": 0.5, "angular_speed": 0.08, "base_alt": 60.0, "lead_time_sec": 2.0
    }}).encode()
    req = urllib.request.Request(base + "/api/swarm/commands", data=payload,
                                 headers={{"Content-Type": "application/json"}}, method="POST")
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=15) as r:
        body = json.loads(r.read())
    out["swarm_command"] = {{"elapsed_ms": (time.perf_counter() - t) * 1000.0, "response": body}}

if {str(do_archive)}:
    req = urllib.request.Request(f"{{base}}/api/logs/archive/{{sample_id}}", method="POST")
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        arch = json.loads(r.read())
    elapsed = (time.perf_counter() - t) * 1000.0
    with urllib.request.urlopen(base + "/api/logs", timeout=30) as r:
        logs_list = json.loads(r.read())
    out["archive"] = {{"elapsed_ms": elapsed, "response": arch, "logs_count": logs_list.get("count")}}

print(json.dumps(out))
'''
    encoded = base64.b64encode(py_script.encode("utf-8")).decode("ascii")
    out = ssm_run(
        instance_id,
        [f"python3 -c \"import base64; exec(base64.b64decode('{encoded}').decode())\""],
        f"API benchmark against {api_ip}",
        exec_timeout=240,
    )
    return json.loads(out.strip().splitlines()[-1])


def wait_for_autoscaling(max_seconds: int = 480) -> list[dict]:
    log(f"Watching ECS Application Auto Scaling for up to {max_seconds}s...")
    timeline = []
    t0 = time.monotonic()
    scaled_stable_since = None
    while time.monotonic() - t0 < max_seconds:
        svcs = {s["service"]: s for s in describe_services_summary()}
        w = svcs["uav-backend-worker"]
        a = svcs["uav-backend-api"]
        acts = aws_json(
            "application-autoscaling", "describe-scaling-activities",
            "--service-namespace", "ecs",
            "--resource-id", f"service/{CLUSTER}/uav-backend-worker",
            "--max-results", "10",
        ).get("ScalingActivities", [])
        alarms = aws_json("cloudwatch", "describe-alarms", "--alarm-name-prefix", "TargetTracking-service/" + CLUSTER).get("MetricAlarms", [])
        alarm_states = {al["AlarmName"].split(":")[-1]: al["StateValue"] for al in alarms}
        entry = {
            "t_seconds": round(time.monotonic() - t0, 1),
            "utc": iso(),
            "worker_running": w["running"],
            "worker_desired": w["desired"],
            "worker_pending": w["pending"],
            "api_running": a["running"],
            "api_desired": a["desired"],
            "scaling_activities_count": len(acts),
            "alarms": alarm_states,
        }
        timeline.append(entry)
        log(f"  t={entry['t_seconds']:>5}s worker={w['running']}/{w['desired']} (pend={w['pending']}) "
            f"api={a['running']}/{a['desired']} acts={len(acts)} alarms={alarm_states}")

        if w["running"] >= 3 and w["running"] == w["desired"] and w["pending"] == 0:
            if scaled_stable_since is None:
                scaled_stable_since = time.monotonic()
                log(f"ECS Worker scaled out to {w['running']} tasks! Waiting 75s to check further scaling & stabilize...")
            elif time.monotonic() - scaled_stable_since >= 75:
                break
        else:
            scaled_stable_since = None
        time.sleep(15)
    return timeline


def run_worker_failover(instance_id: str) -> dict:
    log("Running AWS ECS Worker failover test (stop 1 running task under 50 UAV stress)...")
    workers_before = list_service_tasks("uav-backend-worker")
    if len(workers_before) < 2:
        raise RuntimeError(f"Need at least 2 workers for failover test, got {len(workers_before)}")
    before_scrape = scrape_workers(instance_id, workers_before)
    victim_id = sorted(workers_before)[0]
    victim_arn = workers_before[victim_id]["arn"]
    desired_before = next(s["desired"] for s in describe_services_summary() if s["service"] == "uav-backend-worker")

    t_stop = time.time()
    aws_json("ecs", "stop-task", "--cluster", CLUSTER, "--task", victim_arn,
             "--reason", "UAV fault tolerance benchmark")
    log(f"Stopped worker task {victim_id} (desired={desired_before}). Polling for replacement...")

    replacement_id = None
    t_replacement_running = None
    deadline = t_stop + 240
    while time.time() < deadline:
        current = list_service_tasks("uav-backend-worker")
        new_ids = [tid for tid in current if tid not in workers_before]
        if new_ids and len(current) >= desired_before:
            replacement_id = new_ids[0]
            t_replacement_running = time.time()
            break
        time.sleep(2)

    time.sleep(30)
    workers_after = list_service_tasks("uav-backend-worker")
    after_scrape = scrape_workers(instance_id, workers_after)

    survivors = {}
    for tid in sorted(set(before_scrape) & set(after_scrape)):
        b, a = before_scrape[tid], after_scrape[tid]
        dt = a["scrape_epoch"] - b["scrape_epoch"]
        survivors[tid] = {
            "elapsed_seconds": round(dt, 2),
            "received_delta": a["received"] - b["received"],
            "written_delta": a["written"] - b["written"],
            "dropped_delta": a["dropped"] - b["dropped"],
            "flush_errors_delta": a["flush_errors"] - b["flush_errors"],
        }
    new_worker_stats = {}
    if replacement_id and replacement_id in after_scrape:
        a = after_scrape[replacement_id]
        new_worker_stats = {
            "task_id": replacement_id,
            "received": a["received"],
            "written": a["written"],
            "dropped": a["dropped"],
            "flush_errors": a["flush_errors"],
        }

    svcs = {s["service"]: s for s in describe_services_summary()}
    res = {
        "stopped_task_id": victim_id,
        "stop_utc": iso(t_stop),
        "desired_count": desired_before,
        "workers_before": len(workers_before),
        "workers_after": len(workers_after),
        "replacement_task_id": replacement_id,
        "replacement_running_seconds": round(t_replacement_running - t_stop, 2) if t_replacement_running else None,
        "surviving_workers": survivors,
        "replacement_worker_after_30s": new_worker_stats,
        "service_events": svcs["uav-backend-worker"]["recent_events"],
    }
    log(f"AWS failover done: replacement={replacement_id} in {res['replacement_running_seconds']}s")
    return res


def collect_cloudwatch(start_dt: datetime, end_dt: datetime) -> dict:
    s = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    e = end_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def get(ns: str, metric: str, dims: list[str], stats: list[str]) -> list[dict]:
        resp = aws_json(
            "cloudwatch", "get-metric-statistics",
            "--namespace", ns, "--metric-name", metric,
            "--dimensions", *dims,
            "--start-time", s, "--end-time", e, "--period", "60",
            "--statistics", *stats,
        )
        return sorted(resp.get("Datapoints", []), key=lambda x: x["Timestamp"])

    return {
        "window_utc": {"start": s, "end": e},
        "ecs_worker_cpu": get("AWS/ECS", "CPUUtilization", [f"Name=ClusterName,Value={CLUSTER}", "Name=ServiceName,Value=uav-backend-worker"], ["Average", "Maximum"]),
        "ecs_worker_memory": get("AWS/ECS", "MemoryUtilization", [f"Name=ClusterName,Value={CLUSTER}", "Name=ServiceName,Value=uav-backend-worker"], ["Average", "Maximum"]),
        "ecs_api_cpu": get("AWS/ECS", "CPUUtilization", [f"Name=ClusterName,Value={CLUSTER}", "Name=ServiceName,Value=uav-backend-api"], ["Average", "Maximum"]),
        "ecs_api_memory": get("AWS/ECS", "MemoryUtilization", [f"Name=ClusterName,Value={CLUSTER}", "Name=ServiceName,Value=uav-backend-api"], ["Average", "Maximum"]),
        "rds_cpu": get("AWS/RDS", "CPUUtilization", [f"Name=DBInstanceIdentifier,Value={PREFIX}-pg"], ["Average", "Maximum"]),
        "rds_write_latency": get("AWS/RDS", "WriteLatency", [f"Name=DBInstanceIdentifier,Value={PREFIX}-pg"], ["Average", "Maximum"]),
        "rds_connections": get("AWS/RDS", "DatabaseConnections", [f"Name=DBInstanceIdentifier,Value={PREFIX}-pg"], ["Average", "Maximum"]),
        "redis_cpu": get("AWS/ElastiCache", "EngineCPUUtilization", [f"Name=CacheClusterId,Value={PREFIX}-redis-001"], ["Average", "Maximum"]),
        "redis_connections": get("AWS/ElastiCache", "CurrConnections", [f"Name=CacheClusterId,Value={PREFIX}-redis-001"], ["Average", "Maximum"]),
    }


def destroy_and_verify(bucket: str | None) -> dict:
    log("Phase C: Destroying ALL temporary AWS resources...")
    state_file = INFRA_DIR / "terraform.tfstate"
    if state_file.exists():
        run_tf("plan", "-destroy", "-input=false", "-no-color", "-out=experiment-destroy-v2.tfplan",
               log_path=RUN_DIR / "aws-destroy-v2-plan.txt")
        plan_json = json.loads(run_tf("show", "-json", "experiment-destroy-v2.tfplan"))
        changes = [c for c in plan_json.get("resource_changes", [])
                   if c.get("mode") == "managed" and c["change"]["actions"] != ["no-op"]]
        for c in changes:
            if c["type"] in FORBIDDEN_TYPES or c["change"]["actions"] != ["delete"]:
                raise RuntimeError(f"Unsafe destroy action: {c['address']} ({c['type']})")
        log(f"Verified {len(changes)} resources in teardown plan. Destroying...")
        run_tf("apply", "-input=false", "-no-color", "experiment-destroy-v2.tfplan",
               log_path=RUN_DIR / "aws-destroy-v2-apply.txt", timeout=1200)

    state_list = [l for l in run_tf("state", "list").splitlines() if l.strip() and not l.startswith("data.")]
    clusters = [a for a in aws_json("ecs", "list-clusters").get("clusterArns", []) if a.endswith(f"/{PREFIX}-cluster")]
    resvs = aws_json("ec2", "describe-instances", "--filters", f"Name=tag:Project,Values={PREFIX}").get("Reservations", [])
    instances = [i for r in resvs for i in r.get("Instances", []) if i["State"]["Name"] != "terminated"]
    dbs = [d for d in aws_json("rds", "describe-db-instances").get("DBInstances", []) if d["DBInstanceIdentifier"] == f"{PREFIX}-pg"]
    caches = [c for c in aws_json("elasticache", "describe-replication-groups").get("ReplicationGroups", []) if c["ReplicationGroupId"] == f"{PREFIX}-redis"]
    repos = [r for r in aws_json("ecr", "describe-repositories").get("repositories", []) if r["repositoryName"].startswith(f"{PREFIX}-")]
    logs = aws_json("logs", "describe-log-groups", "--log-group-name-prefix", f"/ecs/{PREFIX}").get("logGroups", [])
    buckets = [b for b in aws_json("s3api", "list-buckets").get("Buckets", [])
               if (bucket and b["Name"] == bucket) or b["Name"].startswith(f"uav-flight-logs-{ACCOUNT_ID}-")]
    plan = aws_json("freetier", "get-account-plan-state", region="us-east-1")

    remaining = {
        "TerraformResources": len(state_list),
        "ECSClusters": len(clusters),
        "EC2Instances": len(instances),
        "RDSInstances": len(dbs),
        "ElastiCacheGroups": len(caches),
        "ECRRepositories": len(repos),
        "CloudWatchLogGroups": len(logs),
        "S3Buckets": len(buckets),
    }
    cleanup = {
        "verified_utc": iso(),
        "aws_plan_type": plan["accountPlanType"],
        "aws_plan_status": plan["accountPlanStatus"],
        "remaining_credits_usd": plan["accountPlanRemainingCredits"]["amount"],
        "trial_resources_remaining": remaining,
    }
    (RESULTS_DIR / "cleanup.json").write_text(json.dumps(cleanup, indent=2) + "\n", encoding="utf-8")
    log(f"Cleanup verified: {json.dumps(remaining)} | credits=${cleanup['remaining_credits_usd']}")
    if any(v != 0 for v in remaining.values()):
        raise RuntimeError(f"Resources still remaining after destroy: {remaining}")
    return cleanup


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="Skip destroy after measurement")
    parser.add_argument("--deploy-only", action="store_true", help="Deploy stack, start baseline + archive 1 log to S3, and exit without destroy")
    parser.add_argument("--destroy-only", action="store_true", help="Only destroy and verify cleanup")
    parser.add_argument("--scale-wait", type=int, default=480, help="Max seconds to wait for ECS auto-scaling")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{12}", ACCOUNT_ID):
        parser.error("Set UAV_AWS_ACCOUNT_ID to the dedicated lab account ID")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if args.destroy_only:
        destroy_and_verify(None)
        return 0

    verify_account_and_plan()
    if args.deploy_only:
        deploy_ecr_and_push()
        instance_id, bucket = deploy_private_stack()
        wait_for_services_and_ssm(instance_id)
        set_simulator(instance_id, "baseline")
        log("Waiting 40s for baseline telemetry to populate Redis & RDS, then archiving UAV-01 to S3...")
        time.sleep(40)
        api_tasks = list_service_tasks("uav-backend-api")
        api_ip = next(iter(api_tasks.values()))["ip"]
        arch = run_api_benchmarks(instance_id, api_ip, "UAV-01", requests_per_path=5, do_archive=True)
        log(f"LIVE AWS READY for Console screenshots! EC2={instance_id} | S3={bucket} | archive={arch.get('archive', {}).get('response')}")
        return 0
    start_dt = datetime.now(timezone.utc)
    extended: dict = {
        "started_utc": iso(),
        "region": REGION,
        "account_id": ACCOUNT_ID,
        "cluster": CLUSTER,
        "commit": IMAGE_TAG,
    }

    def save() -> None:
        (RESULTS_DIR / "extended.json").write_text(json.dumps(extended, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    bucket = None
    instance_id = None
    try:
        deploy_ecr_and_push()
        instance_id, bucket = deploy_private_stack()
        extended["ec2_instance_id"] = instance_id
        extended["s3_bucket"] = bucket
        save()

        wait_for_services_and_ssm(instance_id)

        # Scenario 1: Baseline 5 UAV
        extended["baseline_sim_log"] = set_simulator(instance_id, "baseline")
        log("Baseline warmup 60s...")
        time.sleep(60)
        api_tasks = list_service_tasks("uav-backend-api")
        api_ip = next(iter(api_tasks.values()))["ip"]
        extended["api_tasks"] = api_tasks
        extended["baseline_services"] = describe_services_summary()
        log("Running baseline API latency benchmark (200 reqs/endpoint)...")
        extended["baseline_api"] = run_api_benchmarks(instance_id, api_ip, "UAV-01", requests_per_path=200)
        save()

        # Scenario 2: Stress 50 UAV + Auto Scaling
        extended["stress_started_utc"] = iso()
        extended["stress_sim_log"] = set_simulator(instance_id, "stress")
        extended["autoscaling_timeline"] = wait_for_autoscaling(max_seconds=args.scale_wait)
        extended["stress_services_after_scale"] = describe_services_summary()
        extended["worker_scaling_activities"] = aws_json(
            "application-autoscaling", "describe-scaling-activities",
            "--service-namespace", "ecs",
            "--resource-id", f"service/{CLUSTER}/uav-backend-worker",
            "--max-results", "20",
        ).get("ScalingActivities", [])
        (RESULTS_DIR / "worker-scaling-activities.json").write_text(
            json.dumps(extended["worker_scaling_activities"], indent=2) + "\n", encoding="utf-8"
        )
        save()

        # Measure 120s window AFTER auto-scaling (retry if ECS scales mid-window)
        scaled_summary, scaled_raw = None, None
        for attempt in range(1, 4):
            scaled_summary, scaled_raw = measure_worker_window(instance_id, 120, "stress-50-uavs-10hz-scaled")
            if scaled_summary["workers_stable"]:
                break
            log(f"Worker set changed during stress-scaled attempt {attempt}; waiting 45s and retrying...")
            time.sleep(45)
        scaled_dir = RESULTS_DIR / "stress-scaled"
        scaled_dir.mkdir(parents=True, exist_ok=True)
        (scaled_dir / "summary.json").write_text(json.dumps(scaled_summary, indent=2) + "\n", encoding="utf-8")
        (scaled_dir / "raw.json").write_text(json.dumps(scaled_raw, indent=2) + "\n", encoding="utf-8")
        extended["stress_scaled_summary"] = scaled_summary
        save()

        # Stress API latency + Swarm Command + S3 Cold Archive
        log("Running stress API latency + Swarm Command + S3 Archive...")
        extended["stress_api_and_archive"] = run_api_benchmarks(
            instance_id, api_ip, "STRESS-001", requests_per_path=200, do_swarm=True, do_archive=True
        )
        s3_objs = aws_json("s3api", "list-objects-v2", "--bucket", bucket).get("Contents", [])
        s3_meta = []
        for obj in s3_objs:
            head = aws_json("s3api", "head-object", "--bucket", bucket, "--key", obj["Key"])
            s3_meta.append({
                "key": obj["Key"],
                "size_bytes": obj["Size"],
                "last_modified": obj["LastModified"],
                "sse": head.get("ServerSideEncryption"),
                "content_type": head.get("ContentType"),
            })
        extended["s3_verified_objects"] = s3_meta
        save()

        # Scenario 3: Worker Task Failover under 50 UAV stress
        extended["worker_failover"] = run_worker_failover(instance_id)
        save()

        # Stop simulator & wait for CloudWatch metrics to flush
        set_simulator(instance_id, "stop")
        log("Waiting 90s for CloudWatch metrics to flush...")
        time.sleep(90)
        end_dt = datetime.now(timezone.utc) + timedelta(minutes=1)
        extended["cloudwatch"] = collect_cloudwatch(start_dt, end_dt)
        (RESULTS_DIR / "cloudwatch-metrics.json").write_text(
            json.dumps(extended["cloudwatch"], indent=2) + "\n", encoding="utf-8"
        )
        # Re-fetch scaling activities one last time
        extended["worker_scaling_activities"] = aws_json(
            "application-autoscaling", "describe-scaling-activities",
            "--service-namespace", "ecs",
            "--resource-id", f"service/{CLUSTER}/uav-backend-worker",
            "--max-results", "20",
        ).get("ScalingActivities", [])
        (RESULTS_DIR / "worker-scaling-activities.json").write_text(
            json.dumps(extended["worker_scaling_activities"], indent=2) + "\n", encoding="utf-8"
        )
        extended["finished_utc"] = iso()
        save()
        log("All AWS measurements completed cleanly!")
    except Exception as exc:
        extended["error"] = repr(exc)
        save()
        log(f"ERROR during AWS run: {exc!r}")
        raise
    finally:
        if not args.keep:
            try:
                destroy_and_verify(bucket)
            except Exception as destroy_exc:
                log(f"CRITICAL: Destroy/verify error: {destroy_exc!r}")
                raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
