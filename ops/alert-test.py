"""Test scrape -> rule -> Alertmanager -> local webhook -> resolved."""
import json
import time
from urllib.request import urlopen

base = "http://127.0.0.1:19094"
start = time.time()
with urlopen(base + "/drill", data=b"", timeout=5) as r:
    assert r.status == 200
while time.time() - start < 85:
    with urlopen(base, timeout=5) as r:
        events = [e for e in json.load(r) if e["name"] == "UavDeliveryDrill" and e["ts"] >= start]
    if [e["status"] for e in events][-2:] == ["firing", "resolved"]:
        print(json.dumps(events))
        break
    time.sleep(3)
else:
    raise SystemExit("Expected both firing and resolved at local webhook")
