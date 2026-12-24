#!/usr/bin/env python3
"""Clean K3s verification: wait for HPA scale-down to 2 workers in fleet mode,
re-measure steady 5-UAV baseline (120s), send swarm FORMATION_SYNC command,
then capture clean HPA scale-out 2 -> 5 timeline under 50-UAV stress.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import quote

NS = "uav-system"
REPO = Path(__file__).resolve().parent.parent
KUBECONFIG = str(REPO / "experiments" / ".run" / "kubeconfig.yaml")
OUT = REPO / "experiments" / "results" / "k3s-local" / "clean_baseline_and_hpa.json"


def iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def kc(*args: str, check: bool = True, timeout: int = 120) -> str:
    cmd = ["kubectl", "--kubeconfig", KUBECONFIG, "-n", NS, *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"kubectl {' '.join(args[:3])} failed: {r.stderr.strip()}")
    return r.stdout


def hpa_state() -> dict:
    data = json.loads(kc("get", "hpa", "-o", "json"))
    out = {}
    for item in data["items"]:
        cpu = None
        for m in item["status"].get("currentMetrics") or []:
            if m.get("type") == "Resource":
                cpu = m["resource"]["current"].get("averageUtilization")
        out[item["metadata"]["name"]] = {
            "current": item["status"].get("currentReplicas"),
            "desired": item["status"].get("desiredReplicas"),
            "cpu_pct": cpu,
        }
    return out


def ready_count(label: str) -> int:
    data = json.loads(kc("get", "pods", "-l", label, "-o", "json"))
    return sum(
        1 for p in data["items"]
        if not p["metadata"].get("deletionTimestamp")
        and any(c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", []))
    )


def prom(query: str) -> float | None:
    url = f"http://localhost:9090/api/v1/query?query={quote(query)}"
    data = json.loads(kc("exec", "deploy/prometheus", "--", "wget", "-qO-", url))
    res = data["data"]["result"]
    return float(res[0]["value"][1]) if res else None


def set_sim(mode: str, uavs: int, interval: float) -> None:
    kc("set", "env", "deploy/uav-simulator", f"SIMULATOR_MODE={mode}", f"NUM_UAVS={uavs}", f"PUBLISH_INTERVAL={interval}")
    kc("scale", "deploy/uav-simulator", "--replicas=1")
    kc("rollout", "status", "deploy/uav-simulator", "--timeout=120s")


def main() -> int:
    res: dict = {"started_utc": iso()}

    log("Ensuring fleet 5 UAV mode and waiting for worker HPA to scale down to 2 pods...")
    set_sim("fleet", 5, 1.0)
    t_wait = time.monotonic()
    scale_down = []
    while time.monotonic() - t_wait < 300:
        st = hpa_state()
        rw = ready_count("app=backend-worker")
        ra = ready_count("app=backend")
        scale_down.append({"t_s": round(time.monotonic() - t_wait, 1), "workers": rw, "api": ra, "hpa": st})
        log(f"  scale-down t={scale_down[-1]['t_s']:>5}s workers={rw} api={ra} hpa_w={st.get('backend-worker-hpa')}")
        if rw == 2 and st.get("backend-worker-hpa", {}).get("desired") == 2 and ra == 2:
            break
        time.sleep(15)
    res["scale_down_timeline"] = scale_down

    log("Measuring clean 120s warm baseline (5 UAV, 2 workers)...")
    time.sleep(30)
    t_b0 = time.time()
    time.sleep(120)
    t_b1 = time.time()
    res["warm_baseline_5uav"] = {
        "start_utc": datetime.fromtimestamp(t_b0, timezone.utc).isoformat(),
        "end_utc": datetime.fromtimestamp(t_b1, timezone.utc).isoformat(),
        "workers": ready_count("app=backend-worker"),
        "api": ready_count("app=backend"),
        "received_msg_per_s": prom('sum(rate(uav_telemetry_messages_total{job="backend-worker"}[120s]))'),
        "written_rows_per_s": prom('sum(rate(uav_telemetry_written_total{job="backend-worker"}[120s]))'),
        "batch_write_p50_ms": prom('1000 * histogram_quantile(0.50, sum by (le) (rate(timescaledb_batch_write_seconds_bucket{job="backend-worker"}[120s])))'),
        "batch_write_p95_ms": prom('1000 * histogram_quantile(0.95, sum by (le) (rate(timescaledb_batch_write_seconds_bucket{job="backend-worker"}[120s])))'),
        "dropped_in_120s": prom('sum(increase(uav_telemetry_dropped_total{job="backend-worker"}[120s]))') or 0.0,
        "flush_errors_in_120s": prom('sum(increase(uav_telemetry_flush_errors_total{job="backend-worker"}[120s]))') or 0.0,
    }
    log(f"Warm 5-UAV baseline: {json.dumps(res['warm_baseline_5uav'])}")

    log("Testing bidirectional swarm command (FORMATION_SYNC CIRCLE)...")
    cmd_py = (
        "import json, time, urllib.request; "
        "p=json.dumps({'command':'FORMATION_SYNC','formation':'CIRCLE','radius_km':0.5,'angular_speed':0.08,'base_alt':60.0,'lead_time_sec':2.0}).encode(); "
        "req=urllib.request.Request('http://backend:8000/api/swarm/commands', data=p, headers={'Content-Type':'application/json'}, method='POST'); "
        "t=time.perf_counter(); "
        "r=urllib.request.urlopen(req, timeout=15); "
        "b=json.loads(r.read()); "
        "print(json.dumps({'elapsed_ms': (time.perf_counter()-t)*1000, 'response': b}))"
    )
    res["swarm_command"] = json.loads(kc("exec", "deploy/backend", "--", "python", "-c", cmd_py).strip().splitlines()[-1])
    log(f"Swarm command elapsed: {res['swarm_command']['elapsed_ms']:.2f} ms")

    log("Switching to stress (50 UAV, 0.1s) and recording clean HPA 2 -> 5 scale-out timeline...")
    set_sim("stress", 50, 0.1)
    t_s0 = time.monotonic()
    scale_out = []
    reached_5_at = None
    while time.monotonic() - t_s0 < 180:
        st = hpa_state()
        rw = ready_count("app=backend-worker")
        ra = ready_count("app=backend")
        entry = {"t_s": round(time.monotonic() - t_s0, 1), "workers": rw, "api": ra, "hpa": st}
        scale_out.append(entry)
        log(f"  scale-out t={entry['t_s']:>5}s workers={rw} api={ra} hpa_w={st.get('backend-worker-hpa')} hpa_a={st.get('backend-hpa')}")
        if rw >= 5 and reached_5_at is None:
            reached_5_at = entry["t_s"]
        if reached_5_at is not None and entry["t_s"] >= reached_5_at + 30:
            break
        time.sleep(10)

    res["clean_scale_out_2_to_5"] = {
        "reached_5_workers_seconds": reached_5_at,
        "timeline": scale_out,
    }

    log("Restoring fleet 5 UAV mode and stopping stress...")
    set_sim("fleet", 5, 1.0)
    res["finished_utc"] = iso()
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"Saved {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
