"""Run inside an API pod. Verify the live path across ClusterIP Services."""
import json
import time
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import paho.mqtt.publish as mqtt
from app.adapters.outbound.s3_storage import S3Storage

base = "http://frontend:8501"
uid = "CD-" + uuid.uuid4().hex[:10]


def get(path):
    with urlopen(base + path, timeout=5) as res:
        assert res.status == 200, res.status
        return res.read()


assert b"UAV Command Center" in get("/")
status = json.loads(get("/health/ready"))
assert status["status"] == "ready" and all(status["checks"].values()), status
msg = dict(uav_id=uid, lat=10.7725, lon=106.6578, alt=55, timestamp=time.time())
mqtt.single(f"uav/{uid}/telemetry", json.dumps(msg), qos=1, hostname="dependencies")
for _ in range(30):
    fleet = json.loads(get("/api/uavs"))
    if any(row["uav_id"] == uid and float(row["alt"]) == 55 for row in fleet["uavs"]):
        break
    time.sleep(0.5)
else:
    raise RuntimeError("Published telemetry missing from /api/uavs")
print(f"HTTP 200   MQTT -> Redis -> FastAPI -> Nginx   {uid}")
store = S3Storage()
key = store.save_flight_log(uid, [msg])
assert any(item["filename"] == key for item in store.list_flight_logs())
print("MinIO      flight log written and listed")
try:
    urlopen(Request(base + f"/api/uavs/{uid}/command", data=b'{}',
                    headers={"Content-Type": "application/json"}), timeout=5)
except HTTPError as exc:
    if exc.code != 401:
        raise
    print("HTTP 401   command without operator token rejected")
else:
    raise RuntimeError("Unauthenticated command accepted")
