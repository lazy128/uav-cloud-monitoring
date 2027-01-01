"""Ship recent Compose stdout to local Loki. No Docker socket inside containers."""
import argparse
import json
import re
import subprocess
import time
from urllib.request import Request, urlopen

parser = argparse.ArgumentParser()
parser.add_argument("--follow", action="store_true")
args = parser.parse_args()
base = "http://127.0.0.1:13100/loki/api/v1/push"
services = ["backend", "frontend", "simulator", "mqtt-broker", "timescaledb"]


def push(batch):
    streams = [{"stream": {"app": "uav", "service": service}, "values": values}
               for service, values in batch.items()]
    request = Request(base, json.dumps({"streams": streams}).encode(),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
        print(f"loki={response.status} services={sorted(batch)}", flush=True)


since = str(int(time.time()) - 120)
while True:
    end = str(int(time.time()))
    if int(end) > int(since):
        result = subprocess.run(["docker", "compose", "logs", "--timestamps", "--no-color",
                                 "--since", since, "--until", end, *services],
                                check=True, capture_output=True, text=True)
        batch = {}
        for line in result.stdout.splitlines():
            match = re.match(r"^(.+?)-[0-9]+\s+\| (.*)", line)
            if not match or match[1] not in services:
                continue
            body = match[2]
            if re.search(r"(?i)password|secret|token|authorization|bearer|://[^/ ]+@", body):
                continue
            batch.setdefault(match[1], []).append([str(time.time_ns()), body[:4000]])
        if batch:
            push(batch)
        since = end
    if not args.follow:
        break
    time.sleep(5)
