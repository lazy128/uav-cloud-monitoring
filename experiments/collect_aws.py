"""Measure telemetry ingestion and batch writes on private ECS workers via SSM."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import math
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time


COUNTERS = ("received", "written", "dropped", "flush_errors")
PRIVATE_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
SELECT_METRICS = r'''
/^uav_telemetry_messages_total[{ ]/ { received += $2 }
/^uav_telemetry_dropped_total[{ ]/ { dropped += $2 }
/^uav_telemetry_written_total / { print "written", $2 }
/^uav_telemetry_flush_errors_total / { print "flush_errors", $2 }
/^process_start_time_seconds / { print "process_started", $2 }
/^timescaledb_batch_write_seconds_bucket\{le="/ {
    bound = $1
    sub(/^timescaledb_batch_write_seconds_bucket\{le="/, "", bound)
    sub(/"\}$/, "", bound)
    print "bucket", bound, $2
}
END { printf "received %.0f\ndropped %.0f\n", received, dropped }
'''


def aws(args, *command, payload=None):
    invocation = [
        "wsl.exe", "-d", args.distribution, "-e", "aws", *command,
        "--profile", args.profile, "--region", args.region, "--output", "json", "--no-cli-pager",
        "--cli-connect-timeout", "5", "--cli-read-timeout", "10",
    ]
    if payload is not None:
        invocation.extend(("--cli-input-json", json.dumps(payload)))
    result = subprocess.run(
        invocation, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"AWS {' '.join(command[:2])} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def verify_project(args):
    identity = aws(args, "sts", "get-caller-identity")
    if identity["Account"] != args.account_id:
        raise ValueError("AWS CLI account does not match --account-id")
    instances = aws(args, "ec2", "describe-instances", "--instance-ids", args.instance_id)
    candidates = [node for reservation in instances["Reservations"] for node in reservation["Instances"]]
    if len(candidates) != 1:
        raise ValueError("Could not identify exactly one EC2 collector instance")
    node = candidates[0]
    if node["InstanceId"] != args.instance_id or node["State"]["Name"] != "running":
        raise ValueError("The requested EC2 collector instance is not running")
    return node["VpcId"]


def discover_workers(args, expected_vpc):
    cluster_arn = f"arn:aws:ecs:{args.region}:{args.account_id}:cluster/{args.cluster}"
    task_prefix = f"arn:aws:ecs:{args.region}:{args.account_id}:task/{args.cluster}/"
    listing = aws(args, "ecs", "list-tasks", "--cluster", args.cluster,
                  "--service-name", args.service, "--desired-status", "RUNNING")
    arns = listing["taskArns"]
    if not 1 <= len(arns) <= 20 or (args.expected_workers is not None and len(arns) != args.expected_workers):
        raise ValueError(f"Unexpected ECS worker task count: {len(arns)}")
    if len(set(arns)) != len(arns) or any(not arn.startswith(task_prefix) for arn in arns):
        raise ValueError("ECS task ARNs do not match the requested account, Region and cluster")
    description = aws(args, "ecs", "describe-tasks", "--cluster", args.cluster, "--tasks", *arns)
    tasks = description["tasks"]
    if description.get("failures") or {task["taskArn"] for task in tasks} != set(arns):
        raise ValueError("Could not describe every listed ECS worker task")

    workers = {}
    subnets = set()
    for task in tasks:
        if (task["lastStatus"] != "RUNNING" or task["clusterArn"] != cluster_arn
                or task["group"] != f"service:{args.service}"):
            raise ValueError("A listed task is not running in the requested ECS worker service")
        task_id = task["taskArn"].removeprefix(task_prefix)
        if re.fullmatch(r"[0-9a-f]{32}", task_id) is None:
            raise ValueError("Unexpected ECS task ID")
        networks = [item for item in task["attachments"] if item["type"] == "ElasticNetworkInterface"]
        if len(networks) != 1 or networks[0]["status"] != "ATTACHED":
            raise ValueError(f"ECS worker {task_id} does not have an attached ENI")
        details = {entry["name"]: entry["value"] for entry in networks[0]["details"]}
        ip = ipaddress.IPv4Address(details["privateIPv4Address"])
        if not any(ip in network for network in PRIVATE_NETWORKS):
            raise ValueError(f"ECS worker {task_id} has no RFC 1918 private address")
        workers[task_id] = str(ip)
        subnets.add(details["subnetId"])
    described_subnets = aws(args, "ec2", "describe-subnets", "--subnet-ids", *sorted(subnets))["Subnets"]
    if ({item["SubnetId"] for item in described_subnets} != subnets
            or {item["VpcId"] for item in described_subnets} != {expected_vpc}):
        raise ValueError("The ECS worker subnets are not in the EC2 collector VPC")
    return workers


def scrape(args, workers):
    commands = ["set -euo pipefail"]
    for task_id, ip in sorted(workers.items()):
        commands.extend((
            f"printf 'task %s %s\\n' {task_id} \"$(date +%s.%N)\"",
            f"curl --fail --silent --show-error --connect-timeout 2 --max-time 4 http://{ip}:8000/metrics"
            f" | awk {shlex.quote(SELECT_METRICS)}",
        ))
    command_id = aws(args, "ssm", "send-command", payload={
        "DocumentName": "AWS-RunShellScript",
        "InstanceIds": [args.instance_id],
        "Comment": "Read private UAV worker Prometheus counters",
        "TimeoutSeconds": 60,
        "Parameters": {"commands": commands, "executionTimeout": ["90"]},
    })["Command"]["CommandId"]
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            result = aws(args, "ssm", "get-command-invocation", "--command-id", command_id,
                         "--instance-id", args.instance_id)
        except RuntimeError as error:
            if "InvocationDoesNotExist" not in str(error):
                raise
        else:
            status = result["Status"]
            if status == "Success" and result["ResponseCode"] == 0:
                if result["InstanceId"] != args.instance_id or result["CommandId"] != command_id:
                    raise ValueError("SSM returned an unexpected invocation")
                return {"command_id": command_id, "output": result["StandardOutputContent"]}
            if status not in ("Pending", "InProgress", "Delayed"):
                raise RuntimeError(f"SSM scrape {status}: {result.get('StandardErrorContent', '').strip()}")
        time.sleep(2)
    raise RuntimeError(f"Timed out waiting for SSM scrape {command_id}")


def counter_value(text):
    value = float(text)
    if not value.is_integer() or value < 0:
        raise ValueError("Invalid Prometheus counter value")
    return int(value)


def parse_snapshot(text, workers):
    samples = {}
    current = None
    for line in text.splitlines():
        fields = line.split()
        if not fields:
            continue
        kind, *values = fields
        if kind == "task":
            task_id, timestamp = values
            if task_id not in workers or task_id in samples:
                raise ValueError("Unexpected or duplicate ECS scrape task")
            current = {"scrape_epoch": float(timestamp), "buckets": {}}
            samples[task_id] = current
        elif current is None:
            raise ValueError("SSM metrics did not include a task header")
        elif kind == "bucket":
            bound, value = values
            if bound in current["buckets"]:
                raise ValueError("Duplicate histogram bucket")
            current["buckets"][bound] = counter_value(value)
        elif kind in COUNTERS or kind == "process_started":
            if kind in current:
                raise ValueError("Duplicate metric in worker scrape")
            current[kind] = float(values[0]) if kind == "process_started" else counter_value(values[0])

    if samples.keys() != workers.keys():
        raise ValueError("SSM did not return a scrape for every worker")
    for sample in samples.values():
        if (not all(name in sample for name in (*COUNTERS, "process_started"))
                or not math.isfinite(sample["scrape_epoch"]) or not math.isfinite(sample["process_started"])
                or "+Inf" not in sample["buckets"] or len(sample["buckets"]) < 2):
            raise ValueError("Worker scrape is missing required metrics")
        bounds = sorted(map(float, sample["buckets"]))
        if any(not math.isfinite(bound) or bound <= 0 for bound in bounds[:-1]):
            raise ValueError("Invalid finite histogram bucket")
    return samples


def histogram_p95_ms(buckets):
    count = buckets["+Inf"]
    if not count:
        return None
    previous_bound = previous_count = 0
    target = 0.95 * count
    ordered = sorted((float(bound), value) for bound, value in buckets.items())
    for bound, cumulative in ordered:
        if cumulative >= target:
            if math.isinf(bound):
                return previous_bound * 1000
            fraction = (target - previous_count) / (cumulative - previous_count)
            return 1000 * (previous_bound + fraction * (bound - previous_bound))
        previous_bound, previous_count = bound, cumulative


def summarize(before, after, requested_duration):
    rates = dict.fromkeys(COUNTERS, 0.0)
    totals = dict.fromkeys(COUNTERS, 0)
    durations = []
    merged_buckets = dict.fromkeys(next(iter(before.values()))["buckets"], 0)
    for task_id, base in before.items():
        end = after[task_id]
        elapsed = end["scrape_epoch"] - base["scrape_epoch"]
        if elapsed < requested_duration * 0.9 or base["process_started"] != end["process_started"]:
            raise ValueError(f"Worker {task_id} restarted or its measurement window was too short")
        durations.append(elapsed)
        for name in COUNTERS:
            delta = end[name] - base[name]
            if delta < 0:
                raise ValueError(f"Worker {task_id} counter {name} reset")
            totals[name] += delta
            rates[name] += delta / elapsed
        if base["buckets"].keys() != merged_buckets.keys() or end["buckets"].keys() != merged_buckets.keys():
            raise ValueError("Worker histogram bucket boundaries changed")
        previous_delta = 0
        for bound in sorted(merged_buckets, key=float):
            delta = end["buckets"][bound] - base["buckets"][bound]
            if delta < previous_delta:
                raise ValueError(f"Worker {task_id} histogram reset or was inconsistent")
            merged_buckets[bound] += delta
            previous_delta = delta
    return {
        "workers": len(before),
        "observed_duration_seconds_min": min(durations),
        "observed_duration_seconds_max": max(durations),
        "received_messages_per_second": rates["received"],
        "written_rows_per_second": rates["written"],
        "batch_write_p95_ms": histogram_p95_ms(merged_buckets),
        "batch_write_observations": merged_buckets["+Inf"],
        "window_counter_deltas": totals,
        "batch_write_bucket_deltas": merged_buckets,
    }


def capture(args, raw, summary):
    vpc = verify_project(args)
    workers = discover_workers(args, vpc)
    raw["workers_before"] = workers
    print(f"Collecting {args.scenario} from {len(workers)} ECS workers for about {args.duration}s.", flush=True)
    baseline_started = time.monotonic()
    raw["before"] = scrape(args, workers)
    before = parse_snapshot(raw["before"]["output"], workers)
    time.sleep(max(0, baseline_started + args.duration - time.monotonic()))
    workers_after = discover_workers(args, vpc)
    raw["workers_after"] = workers_after
    if workers_after != workers:
        raise ValueError("ECS worker tasks changed during measurement. Retry with a stable task set.")
    raw["after"] = scrape(args, workers_after)
    after = parse_snapshot(raw["after"]["output"], workers_after)
    if discover_workers(args, vpc) != workers:
        raise ValueError("ECS worker tasks changed before the final snapshot was verified")
    raw["before"]["samples"] = before
    raw["after"]["samples"] = after
    summary["start_utc"] = datetime.fromtimestamp(min(s["scrape_epoch"] for s in before.values()), timezone.utc).isoformat()
    summary["end_utc"] = datetime.fromtimestamp(max(s["scrape_epoch"] for s in after.values()), timezone.utc).isoformat()
    summary["window_metrics"] = summarize(before, after, args.duration)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--cluster", required=True, help="ECS cluster name")
    parser.add_argument("--instance-id", required=True, help="EC2 instance ID used as the SSM collector")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--service", default="uav-backend-worker")
    parser.add_argument("--expected-workers", type=int)
    parser.add_argument("--scenario", default="steady50")
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--profile", default="uav-experiment")
    parser.add_argument("--region", default="ap-southeast-2")
    parser.add_argument("--distribution", default="Ubuntu", help="Windows Subsystem for Linux distribution")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{12}", args.account_id) or not re.fullmatch(r"i-[0-9a-f]{17}", args.instance_id):
        parser.error("Supply the 12-digit project account ID and the EC2 instance ID")
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in (args.cluster, args.service)):
        parser.error("Supply the ECS cluster and service names")
    if args.duration <= 0 or (args.expected_workers is not None and not 1 <= args.expected_workers <= 20):
        parser.error("Duration must be positive and expected workers must be between 1 and 20")
    try:
        args.output_dir.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.exit(1, f"Could not create output directory: {error}\n")

    metadata = {
        "environment": "AWS ECS Fargate",
        "region": args.region,
        "cluster": args.cluster,
        "service": args.service,
        "scenario": args.scenario,
        "requested_duration_seconds": args.duration,
        "method": "Counter deltas across two private Prometheus scrapes. Batch p95 is estimated from aggregated histogram buckets.",
    }
    raw = {"metadata": metadata}
    summary = {"metadata": metadata, "status": "complete", "errors": []}
    try:
        capture(args, raw, summary)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        summary["status"] = "incomplete"
        summary["errors"].append(str(error))
        print(str(error), file=sys.stderr)
    for filename, data in (("raw.json", raw), ("summary.json", summary)):
        with (args.output_dir / filename).open("w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
    print(f"{summary['status']}: {args.output_dir / 'summary.json'}", flush=True)
    return 0 if summary["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
