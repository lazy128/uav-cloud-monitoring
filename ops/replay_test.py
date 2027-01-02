"""Run from repo root. Only operates on a new, isolated Compose project."""
import datetime
import subprocess
import time
import uuid

project = "uav-replay-" + uuid.uuid4().hex[:8]
cmd = ["docker", "compose", "-p", project]
stream = "uav:telemetry:outbox:v1"


def dc(*args):
    return subprocess.check_output([*cmd, *args], text=True).strip()


def show(*args):
    print(datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%S"), *args, flush=True)


def redis(*args):
    return dc("exec", "-T", "redis", "redis-cli", "--raw", *args)


def sql(query):
    return dc("exec", "-T", "timescaledb", "psql", "-U", "uav", "-d", "telemetry",
              "-At", "-v", "ON_ERROR_STOP=1", "-c", query)


def wait(check, seconds=80):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(1)
    raise TimeoutError("Condition failed: " + str(check))


def send(n, start):
    code = f"""
import paho.mqtt.client as mqtt
import json
c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
c.connect("mqtt-broker",1883)
c.loop_start()
for i in range({n}):
    record = dict(uav_id="REPLAY-01", lat=10.77, lon=106.66, alt=i,
                  timestamp=({start}+i)/1000)
    c.publish("uav/REPLAY-01/telemetry",json.dumps(record),qos=1).wait_for_publish()
c.disconnect()
c.loop_stop()
"""
    dc("exec", "-T", "backend", "python", "-c", code)
    show("MQTT sent", n, "samples | sequence in alt | base epoch ms", start)


def depth():
    return int(redis("XLEN", stream))


def audit(n):
    check = f"""
    WITH expected AS (SELECT generate_series(0,{n-1}) AS id),
    actual AS (SELECT alt::int AS id FROM uav_telemetry WHERE uav_id='REPLAY-01')
    SELECT count(*), count(distinct id),
      (SELECT count(*) FROM (SELECT * FROM expected EXCEPT SELECT * FROM actual) m),
      count(*) - count(distinct id) FROM actual"""
    result = sql(check)
    show("SQL rows | unique | missing | duplicate =", result)
    assert result == f"{n}|{n}|0|0", result


def main():
    show("UTC | Docker Compose lab", project)
    dc("up", "-d", "--build", "--quiet-build", "backend")
    wait(lambda: "Connected to EMQX" in dc("logs", "backend"))
    time.sleep(3)
    n = 600
    base = int(time.time()*1000)
    dc("stop", "timescaledb")
    show("TimescaleDB stopped | backend + EMQX + Redis running")
    send(n, base)
    wait(lambda: depth() == n)
    wait(lambda: "Outbox retained" in dc("logs", "backend"))
    show(next(x[x.index("Outbox"):] for x in
              dc("logs", "backend").splitlines() if "Outbox retained" in x))
    pending = int(redis("XPENDING", stream, "postgres").splitlines()[0])
    show("XLEN =", depth(), "| XPENDING =", pending)
    assert pending > 0
    dc("kill", "-s", "SIGKILL", "backend")
    dc("up", "-d", "--no-deps", "--force-recreate", "redis")
    wait(lambda: "healthy" in dc("ps", "--format", "{{.Health}}", "redis"))
    show("Backend SIGKILL | Redis recreated from AOF | XLEN =", depth())
    assert depth() == n
    dc("start", "timescaledb")
    wait(lambda: "healthy" in dc("ps", "--format", "{{.Health}}", "timescaledb"))
    show("TimescaleDB healthy | starting replacement backend")
    dc("up", "-d", "--no-deps", "--force-recreate", "backend")
    wait(lambda: depth() == 0)
    show("Replay complete | XLEN =", depth(), "| XPENDING =",
         redis("XPENDING", stream, "postgres").splitlines()[0])
    audit(n)
    send(n, base)
    wait(lambda: int(redis("XINFO", "STREAM", stream).split("entries-added\n")[1].splitlines()[0]) >= 2*n)
    wait(lambda: depth() == 0)
    audit(n)
    show("PASS | PostgreSQL recovery and duplicate replay")


if __name__ == "__main__":
    try:
        main()
    finally:
        dc("down", "-v")
        show("Removed isolated lab", project)
