"""Read kubectl JSON and require exactly two ready pods per application."""
import json
import sys

pods = json.load(sys.stdin)["items"]
expected_workers = int(sys.argv[1])
for app in ("backend", "frontend"):
    current = [p for p in pods if p["metadata"]["labels"]["app"] == app
               and not p["metadata"].get("deletionTimestamp")]
    ready = [p for p in current if any(c["type"] == "Ready" and c["status"] == "True"
                                      for c in p["status"].get("conditions", []))]
    nodes = sorted(p["spec"]["nodeName"] for p in ready)
    if len(nodes) != 2 or len(set(nodes)) != expected_workers:
        sys.exit(f"Unexpected {app} placement: {nodes}")
    print(f"{app:10}  2/2 Ready    {'  '.join(nodes)}")
