#!/usr/bin/env python3
"""Extended K3s experiments: HPA timeline, API latency, fault tolerance, archive and business counters.

Every number written by this script comes from kubectl, Redis, TimescaleDB, Prometheus or the
backend HTTP API of the running cluster. Results are written as JSON under --output-dir.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

NS = "uav-system"
KUBECONFIG: str = ""


def kc(*args: str, check: bool = True, timeout: int = 120) -> str:
    cmd = ["kubectl", "--kubeconfig", KUBECONFIG, "-n", NS, *args]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"{' '.join(args[:3])} failed: {result.stderr.strip()}")
    return result.stdout


def now() -> float:
    return time.time()


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def psql(sql: str) -> list[list[str]]:
    out = kc("exec", "timescaledb-0", "--", "psql", "-U", "uav", "-d", "telemetry", "-At", "-F", "|", "-c", sql)
    return [line.split("|") for line in out.strip().splitlines() if line]


def prom(query: str, at: float | None = None) -> float | None:
    from urllib.parse import quote
    url = f"http://localhost:9090/api/v1/query?query={quote(query)}"
    if at is not None:
        url += f"&time={at}"
    out = kc("exec", "deploy/prometheus", "--", "wget", "-qO-", url)
    data = json.loads(out)
    result = data["data"]["result"]
    if not result:
        return None
    return float(result[0]["value"][1])


def set_simulator(mode: str, uavs: int, interval: float) -> None:
    kc("set", "env", "deploy/uav-simulator", f"SIMULATOR_MODE={mode}", f"NUM_UAVS={uavs}",
       f"PUBLISH_INTERVAL={interval}")
    kc("scale", "deploy/uav-simulator", "--replicas=1")
    kc("rollout", "status", "deploy/uav-simulator", "--timeout=180s", timeout=200)


def pods(label: str) -> list[dict]:
    data = json.loads(kc("get", "pods", "-l", label, "-o", "json"))
    items = []
    for item in data["items"]:
        if item["metadata"].get("deletionTimestamp"):
            continue
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in item["status"].get("conditions", []))
        items.append({"name": item["metadata"]["name"], "ready": ready,
                      "created": item["metadata"]["creationTimestamp"]})
    return items


def top(label: str) -> list[dict]:
    out = kc("top", "pods", "-l", label, "--no-headers", check=False)
    rows = []
    for line in out.strip().splitlines():
        name, cpu, mem = line.split()[:3]
        rows.append({"pod": name, "cpu_millicores": int(cpu.rstrip("m")), "memory_mib": int(mem.rstrip("Mi"))})
    return rows


def hpa() -> dict:
    data = json.loads(kc("get", "hpa", "-o", "json"))
    result = {}
    for item in data["items"]:
        metrics = item["status"].get("currentMetrics") or []
        cpu = None
        for metric in metrics:
            if metric.get("type") == "Resource":
                cpu = metric["resource"]["current"].get("averageUtilization")
        result[item["metadata"]["name"]] = {
            "current_replicas": item["status"].get("currentReplicas"),
            "desired_replicas": item["status"].get("desiredReplicas"),
            "cpu_utilization_percent": cpu,
        }
    return result


LATENCY_SCRIPT = r'''
import json, statistics, sys, time, urllib.request
base = "http://backend:8000"
paths = sys.argv[2].split(",")
n = int(sys.argv[1])
out = {}
for path in paths:
    samples = []
    errors = 0
    for _ in range(n):
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(base + path, timeout=5) as r:
                r.read()
                if r.status != 200:
                    errors += 1
                    continue
        except Exception:
            errors += 1
            continue
        samples.append((time.perf_counter() - t) * 1000)
    samples.sort()
    q = lambda p: samples[min(len(samples) - 1, int(round(p * (len(samples) - 1))))]
    out[path] = {"requests": n, "errors": errors, "p50_ms": q(0.50), "p95_ms": q(0.95),
                 "p99_ms": q(0.99), "mean_ms": statistics.fmean(samples), "max_ms": samples[-1]}
print(json.dumps(out))
'''


def api_latency(n: int, uav_id: str) -> dict:
    paths = ["/health/ready", "/api/uavs", f"/api/uavs/{uav_id}/path", f"/api/uavs/{uav_id}/history"]
    out = kc("exec", "deploy/backend", "--", "python", "-c", LATENCY_SCRIPT, str(n), ",".join(paths), timeout=600)
    return json.loads(out.strip().splitlines()[-1])


def redis_latency() -> dict:
    """Time 1000 HGETALL reads of one uav:latest hash from inside an API pod."""
    raw = kc("exec", "deploy/backend", "--", "python", "-c", r'''
import os, time, statistics, json, redis
r = redis.Redis.from_url(os.environ["REDIS_URL"])
keys = [k for k in r.scan_iter("uav:latest:*", count=200)][:1]
key = keys[0] if keys else "uav:fleet"
s = []
for _ in range(1000):
    t = time.perf_counter(); r.hgetall(key) if keys else r.smembers(key); s.append((time.perf_counter()-t)*1000)
s.sort()
print(json.dumps({"operations": 1000, "key": key.decode() if isinstance(key, bytes) else key,
       "p50_ms": s[500], "p95_ms": s[950], "p99_ms": s[990], "max_ms": s[-1]}))
''')
    return json.loads(raw.strip().splitlines()[-1])


def lock_watch(samples: int, interval: float) -> subprocess.Popen:
    lua = ("local t=redis.call('TIME') local v=redis.call('GET',KEYS[1]) "
           "return t[1]..' '..t[2]..' '..tostring(v)")
    cmd = ["kubectl", "--kubeconfig", KUBECONFIG, "-n", NS, "exec", "deploy/redis", "--", "redis-cli",
           "-r", str(samples), "-i", str(interval), "EVAL", lua, "1", "uav:coordinator:lock"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")


def parse_lock(output: str) -> list[tuple[float, str]]:
    rows = []
    for line in output.strip().splitlines():
        parts = line.strip().strip('"').split()
        if len(parts) == 3:
            rows.append((int(parts[0]) + int(parts[1]) / 1e6, parts[2]))
    return rows


def rows_per_second(start: float, end: float) -> list[dict]:
    sql = (f"SELECT floor(extract(epoch from time))::bigint AS s, count(*) FROM uav_telemetry "
           f"WHERE time >= to_timestamp({start}) AND time < to_timestamp({end}) GROUP BY s ORDER BY s")
    counts = {int(s): int(c) for s, c in psql(sql)}
    return [{"second": s, "rows": counts.get(s, 0)} for s in range(int(start), int(end))]


def loss_summary(series: list[dict], event: float, pre_seconds: int = 20) -> dict:
    pre = [r["rows"] for r in series if event - pre_seconds <= r["second"] < event - 1]
    base = statistics.fmean(pre)
    post = [r for r in series if r["second"] >= int(event)]
    expected = base * len(post)
    actual = sum(r["rows"] for r in post)
    deficits = [r for r in post if r["rows"] < 0.5 * base]
    return {
        "pre_event_rows_per_second": base,
        "post_window_seconds": len(post),
        "post_expected_rows": round(expected),
        "post_persisted_rows": actual,
        "estimated_missing_rows": max(0, round(expected - actual)),
        "estimated_missing_percent": max(0.0, 100 * (expected - actual) / expected),
        "seconds_below_half_rate": len(deficits),
        "min_rows_in_one_second": min(r["rows"] for r in post),
    }


def worker_failover(results: dict) -> None:
    holder = kc("exec", "deploy/redis", "--", "redis-cli", "GET", "uav:coordinator:lock").strip()
    workers_before = pods("app=backend-worker")
    names = {w["name"] for w in workers_before}
    holder_pod = next((n for n in names if holder.startswith(n)), None)
    if holder_pod is None:
        raise RuntimeError(f"lock holder {holder!r} does not match a worker pod")
    watcher = lock_watch(600, 0.05)
    time.sleep(3)
    t_kill = now()
    kc("delete", "pod", holder_pod, "--grace-period=0", "--force", "--wait=false", check=False)
    replacement_ready = None
    deadline = t_kill + 120
    target = len(workers_before)
    while now() < deadline:
        current = pods("app=backend-worker")
        new = [p for p in current if p["name"] not in {w["name"] for w in workers_before}]
        if new and sum(p["ready"] for p in current) >= target and all(p["ready"] for p in new):
            replacement_ready = now()
            break
        time.sleep(0.5)
    out, _ = watcher.communicate(timeout=120)
    lock = parse_lock(out)
    takeover = next(((t, v) for t, v in lock if t > t_kill and v not in (holder, "false")), None)
    gap = [t for t, v in lock if t > t_kill and v == "false"]
    time.sleep(25)
    series = rows_per_second(t_kill - 25, t_kill + 60)
    results["worker_failover"] = {
        "killed_pod": holder_pod,
        "killed_lock_value": holder,
        "kill_mode": "kubectl delete --grace-period=0 --force",
        "kill_utc": iso(t_kill),
        "workers_before": len(workers_before),
        "lock_new_holder": takeover[1] if takeover else None,
        "lock_takeover_seconds": (takeover[0] - t_kill) if takeover else None,
        "lock_absent_samples": len(gap),
        "lock_sample_interval_seconds": 0.05,
        "replacement_ready_seconds": (replacement_ready - t_kill) if replacement_ready else None,
        "persistence": loss_summary(series, t_kill),
        "rows_per_second": series,
    }
    print(json.dumps({k: v for k, v in results["worker_failover"].items() if k != "rows_per_second"}, indent=1),
          flush=True)


def broker_failover(results: dict, victim: str = "emqx-broker-1") -> None:
    t_kill = now()
    kc("delete", "pod", victim, "--grace-period=0", "--force", "--wait=false", check=False)
    ready_at = None
    time.sleep(2)
    while now() < t_kill + 300:
        status = json.loads(kc("get", "sts", "emqx-broker", "-o", "json"))["status"]
        if status.get("readyReplicas", 0) >= 2:
            ready_at = now()
            break
        time.sleep(1)
    cluster = kc("exec", "emqx-broker-0", "--", "emqx", "ctl", "cluster", "status", check=False)
    time.sleep(25)
    series = rows_per_second(t_kill - 25, t_kill + 90)
    results["broker_failover"] = {
        "killed_pod": victim,
        "kill_utc": iso(t_kill),
        "pod_ready_again_seconds": (ready_at - t_kill) if ready_at else None,
        "cluster_status_after": cluster.strip(),
        "persistence": loss_summary(series, t_kill),
        "rows_per_second": series,
    }
    print(json.dumps({k: v for k, v in results["broker_failover"].items() if k != "rows_per_second"}, indent=1),
          flush=True)


def hpa_timeline(seconds: int) -> list[dict]:
    timeline = []
    start = now()
    while now() - start < seconds:
        snapshot = {"t_seconds": round(now() - start, 1), "hpa": hpa(),
                    "ready_workers": sum(p["ready"] for p in pods("app=backend-worker")),
                    "ready_api": sum(p["ready"] for p in pods("app=backend"))}
        timeline.append(snapshot)
        print(f"t={snapshot['t_seconds']:>6}s workers={snapshot['ready_workers']} "
              f"hpa={snapshot['hpa'].get('backend-worker-hpa')}", flush=True)
        time.sleep(10)
    return timeline


ARCHIVE_SCRIPT = r'''
import json, sys, time, urllib.request
uav = sys.argv[1]
t = time.perf_counter()
req = urllib.request.Request(f"http://backend:8000/api/logs/archive/{uav}", method="POST")
with urllib.request.urlopen(req, timeout=120) as r:
    body = json.loads(r.read())
elapsed = (time.perf_counter() - t) * 1000
with urllib.request.urlopen("http://backend:8000/api/logs", timeout=30) as r:
    logs = json.loads(r.read())
match = [l for l in logs.get("logs", []) if body["filename"] in json.dumps(l)]
print(json.dumps({"response": body, "archive_ms": elapsed, "object": match[0] if match else None,
                  "objects_in_bucket": logs.get("count")}))
'''


def archive(uav_id: str) -> dict:
    out = kc("exec", "deploy/backend", "--", "python", "-c", ARCHIVE_SCRIPT, uav_id, timeout=200)
    return json.loads(out.strip().splitlines()[-1])


def counters(at: float) -> dict:
    names = {
        "telemetry_received_total": "sum(uav_telemetry_messages_total)",
        "telemetry_written_total": "sum(uav_telemetry_written_total)",
        "telemetry_dropped_total": "sum(uav_telemetry_dropped_total)",
        "flush_errors_total": "sum(uav_telemetry_flush_errors_total)",
        "geofence_warnings_total": "sum(uav_geofence_warnings_total)",
        "collision_avoidance_total": "sum(uav_collision_avoidance_total)",
        "commands_published_total": "sum(uav_commands_published_total)",
    }
    return {k: prom(q, at) for k, q in names.items()}


def main() -> int:
    global KUBECONFIG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kubeconfig", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--latency-requests", type=int, default=300)
    parser.add_argument("--hpa-seconds", type=int, default=240)
    args = parser.parse_args()
    KUBECONFIG = args.kubeconfig
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results: dict = {"started_utc": iso(now()), "environment": "Local k3d, K3s v1.35.5+k3s1, source cdd4fa5"}

    def save() -> None:
        (args.output_dir / "extended.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf-8")

    try:
        print("== Fleet 5 UAV: API and Redis latency", flush=True)
        set_simulator("fleet", 5, 1.0)
        time.sleep(60)
        results["fleet_api_latency"] = api_latency(args.latency_requests, "UAV-01")
        results["fleet_redis_latency"] = redis_latency()
        results["fleet_top_workers"] = top("app=backend-worker")
        save()

        print("== Stress 50 UAV: HPA timeline", flush=True)
        t_stress = now()
        set_simulator("stress", 50, 0.1)
        results["stress_started_utc"] = iso(t_stress)
        results["hpa_timeline"] = hpa_timeline(args.hpa_seconds)
        results["stress_top_workers"] = top("app=backend-worker")
        results["stress_top_api"] = top("app=backend")
        save()

        stress_id = psql("SELECT uav_id FROM uav_telemetry WHERE time > now() - interval '30 seconds' "
                         "GROUP BY uav_id ORDER BY uav_id LIMIT 1")[0][0]
        results["stress_sample_uav"] = stress_id
        print("== Stress API latency", flush=True)
        results["stress_api_latency"] = api_latency(args.latency_requests, stress_id)
        results["stress_redis_latency"] = redis_latency()
        t_counters = now()
        results["counters_window"] = {
            "start_utc": iso(t_stress), "end_utc": iso(t_counters),
            "start": counters(t_stress + 15), "end": counters(t_counters),
        }
        save()

        print("== Worker failover", flush=True)
        worker_failover(results)
        save()
        time.sleep(30)
        print("== Broker failover", flush=True)
        broker_failover(results)
        save()

        print("== Archive", flush=True)
        results["archive"] = archive(stress_id)
        results["db_rows_total"] = int(psql("SELECT count(*) FROM uav_telemetry")[0][0])
        save()
    except Exception as error:  # keep partial evidence
        results["error"] = repr(error)
        print(repr(error), file=sys.stderr)
    finally:
        try:
            set_simulator("fleet", 5, 1.0)
        except Exception as error:
            results["restore_error"] = repr(error)
        results["finished_utc"] = iso(now())
        save()
    print(f"saved {args.output_dir / 'extended.json'}")
    return 1 if "error" in results else 0


if __name__ == "__main__":
    raise SystemExit(main())
