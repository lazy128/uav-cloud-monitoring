"""Read-only contract checks plus an invalid, unauthenticated command."""
import argparse
import json
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit


def verify(base, local=False):
    url = urlsplit(base)
    if url.scheme != ("http" if local else "https") or not url.hostname:
        raise ValueError("Invalid smoke target")
    if local and url.hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Local demo mode requires loopback")

    def get(path):
        with urllib.request.urlopen(base + path, timeout=12) as response:
            return json.load(response)

    with urllib.request.urlopen(base + "/", timeout=12) as response:
        assert b"UAV Command Center" in response.read(), "Wrong frontend"
    ready = get("/health/ready")
    assert ready["status"] == "ready" and all(ready["checks"].values()), ready
    assert ready["minio"] == "connected", "Object storage unavailable"

    def fleet():
        return {u["uav_id"]: float(u["timestamp"]) for u in get("/api/uavs")["uavs"]}

    before = fleet()
    assert before, "Empty fleet"
    time.sleep(4)
    after = fleet()
    ids = sorted(uid for uid in before if after.get(uid, 0) > before[uid])
    assert ids, "No advancing telemetry"
    assert abs(time.time() - after[ids[0]]) < 30, "Stale telemetry"
    history = get("/api/uavs/" + ids[0] + "/history?max_points=5")
    assert history["source"] == "timescaledb" and history["points_count"] > 0
    assert "logs" in get("/api/logs")
    req = urllib.request.Request(base + "/api/uavs/" + ids[0] + "/command",
                                 data=b"{}", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
    except urllib.error.HTTPError as exc:
        assert exc.code in ({401, 422} if local else {401}), exc.code
        print("frontend=200 ready=ok advancing=%s history=%s storage=ok invalid_write=%s"
              % (len(ids), history["points_count"], exc.code))
    else:
        raise AssertionError("Invalid command accepted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")
    verify(args.url.rstrip("/"), args.local)
