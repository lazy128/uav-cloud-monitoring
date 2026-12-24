#!/usr/bin/env python3
"""Collect one timed UAV experiment from the K3s Prometheus endpoint."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import statistics
import sys
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen


WORKER = 'job="backend-worker"'
TARGETS = 'sum by (job) (up{job=~"backend-api|backend-worker"})'


def rate_queries(seconds: int) -> dict[str, str]:
    window = f"[{seconds}s]"
    return {
        "received_messages_per_second": (
            f"sum(rate(uav_telemetry_messages_total{{{WORKER}}}{window}))"
        ),
        "written_rows_per_second": (
            f"sum(rate(uav_telemetry_written_total{{{WORKER}}}{window}))"
        ),
        "batch_write_p95_ms": (
            "1000 * histogram_quantile(0.95, sum by (le) "
            f"(rate(timescaledb_batch_write_seconds_bucket{{{WORKER}}}{window})))"
        ),
    }


def query(base_url: str, operation: str, **params: str | int) -> dict:
    url = f"{base_url.rstrip('/')}/api/v1/{operation}?{urlencode(params)}"
    with urlopen(url, timeout=10) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise ValueError(f"Prometheus {operation} failed: {payload}")
    if not isinstance(payload.get("data"), dict):
        raise ValueError(f"Prometheus {operation} returned no data object")
    return payload


def wait_for_targets(args: argparse.Namespace) -> dict:
    deadline = time.monotonic() + args.ready_timeout
    required = {"backend-api": args.min_api, "backend-worker": args.min_workers}
    reason = "no scrape targets yet"
    while True:
        try:
            response = query(args.prometheus_url, "query", query=TARGETS)
            counts = {
                entry["metric"]["job"]: float(entry["value"][1])
                for entry in response["data"]["result"]
            }
            if all(counts.get(job, 0) >= minimum for job, minimum in required.items()):
                return response
            reason = f"healthy scrape targets {counts}; required {required}"
        except (URLError, OSError, ValueError, TypeError, KeyError, IndexError) as error:
            reason = str(error)
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Prometheus readiness timed out: {reason}")
        time.sleep(min(5, max(0, deadline - time.monotonic())))


def samples(response: dict, result_type: str) -> list:
    data = response["data"]
    result = data.get("result")
    if data.get("resultType") == "matrix" and result_type == "matrix" and result == []:
        return []
    if data.get("resultType") != result_type or not isinstance(result, list) or len(result) != 1:
        raise ValueError(f"expected one aggregated {result_type} result")
    if result_type == "matrix":
        return result[0]["values"]
    return [result[0]["value"]]


def summarize_range(response: dict, start: int, end: int, step: int) -> dict:
    measured = {}
    expected = set(range(start, end + 1, step))
    for timestamp, value in samples(response, "matrix"):
        numeric = float(value)
        if timestamp in expected and math.isfinite(numeric) and numeric >= 0:
            measured[timestamp] = numeric
    values = list(measured.values())
    summary = {
        "samples": len(values),
        "expected_samples": len(expected),
        "missing_samples": len(expected) - len(values),
    }
    if values:
        summary.update(
            min=min(values),
            median=statistics.median(values),
            max=max(values),
            mean=statistics.fmean(values),
        )
    return summary


def write_json(path: Path, payload: dict) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def utc_text(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


def collect(args: argparse.Namespace, raw: dict, summary: dict) -> None:
    raw["readiness"] = wait_for_targets(args)
    print(f"Prometheus targets ready. Warming up for {args.warmup}s.", flush=True)
    time.sleep(args.warmup)

    raw["clock"] = query(args.prometheus_url, "query", query="time()")
    clock = raw["clock"]["data"]
    if clock.get("resultType") != "scalar":
        raise ValueError("Prometheus time() returned an unexpected result")
    now = float(clock["result"][1])
    start = math.ceil(now / args.step) * args.step
    end = start + args.duration
    summary.update(start_utc=utc_text(start), end_utc=utc_text(end), start_epoch=start, end_epoch=end)
    print(f"Collecting {args.scenario} from {utc_text(start)} to {utc_text(end)}.", flush=True)
    time.sleep(end - now + args.step)

    window_queries = rate_queries(args.duration)
    range_queries = rate_queries(args.rate_window) | {
        "scrapeable_api_pods": 'sum(up{job="backend-api"})',
        "scrapeable_worker_pods": f"sum(up{{{WORKER}}})",
    }
    raw["range_queries"] = {}
    raw["window_queries"] = {}
    summary["range_metrics"] = {}
    summary["window_metrics"] = {}
    for name, expression in range_queries.items():
        entry = {"expression": expression}
        raw["range_queries"][name] = entry
        try:
            result = query(args.prometheus_url, "query_range", query=expression, start=start, end=end, step=args.step)
            entry["response"] = result
            stats = summarize_range(result, start, end, args.step)
            summary["range_metrics"][name] = stats
            if stats["missing_samples"]:
                summary["errors"].append(f"{name}: {stats['missing_samples']} missing or invalid samples")
        except (URLError, OSError, ValueError, TypeError, KeyError, IndexError) as error:
            entry["error"] = str(error)
            summary["errors"].append(f"{name}: {error}")

    for name, expression in window_queries.items():
        entry = {"expression": expression}
        raw["window_queries"][name] = entry
        try:
            result = query(args.prometheus_url, "query", query=expression, time=end)
            entry["response"] = result
            timestamp, value = samples(result, "vector")[0]
            numeric = float(value)
            if timestamp != end or not math.isfinite(numeric) or numeric < 0:
                raise ValueError("missing or invalid measurement at end of window")
            summary["window_metrics"][name] = numeric
        except (URLError, OSError, ValueError, TypeError, KeyError, IndexError) as error:
            entry["error"] = str(error)
            summary["errors"].append(f"{name} (whole window): {error}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9090")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for raw.json and summary.json")
    parser.add_argument("--scenario", default="steady50")
    parser.add_argument("--environment", default="K3s", help="description of the measured cluster")
    parser.add_argument("--duration", type=int, default=120, help="measurement length in seconds")
    parser.add_argument("--warmup", type=int, default=60, help="seconds after scrape targets become ready")
    parser.add_argument("--step", type=int, default=5, help="time-series resolution in seconds")
    parser.add_argument("--rate-window", type=int, default=60, help="trailing rate window at each time-series sample")
    parser.add_argument("--ready-timeout", type=int, default=90)
    parser.add_argument("--min-api", type=int, default=2, help="minimum healthy API scrape targets before warm-up")
    parser.add_argument("--min-workers", type=int, default=2, help="minimum healthy worker scrape targets before warm-up")
    args = parser.parse_args()
    if min(args.duration, args.step, args.rate_window, args.ready_timeout, args.min_api, args.min_workers) <= 0:
        parser.error("duration, step, rate window, timeout and minimum target counts must be positive")
    if args.warmup < 0 or args.duration % args.step:
        parser.error("warm-up must be nonnegative and duration must be divisible by step")

    try:
        args.output_dir.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.exit(1, f"Could not create output directory: {error}\n")

    metadata = {
        "environment": args.environment,
        "scenario": args.scenario,
        "duration_seconds": args.duration,
        "warmup_seconds": args.warmup,
        "step_seconds": args.step,
        "rolling_rate_window_seconds": args.rate_window,
        "replica_definition": "Pods that Prometheus successfully scraped (up=1), as observed at each evaluation.",
    }
    raw = {"metadata": metadata}
    summary = {"metadata": metadata, "errors": []}
    try:
        collect(args, raw, summary)
    except (URLError, OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError) as error:
        summary["errors"].append(str(error))
    summary["status"] = "incomplete" if summary["errors"] else "complete"
    write_json(args.output_dir / "raw.json", raw)
    write_json(args.output_dir / "summary.json", summary)
    print(f"{summary['status']}: {args.output_dir / 'summary.json'}", flush=True)
    for error in summary["errors"]:
        print(error, file=sys.stderr)
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
