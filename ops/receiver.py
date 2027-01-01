"""Local webhook inbox. Store just status, time and alert name."""
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import time
from urllib.request import urlopen

events = deque(maxlen=100)
drill = 0


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path == "/metrics":
            age = -1
            try:
                with urlopen("http://backend:8000/api/uavs", timeout=2) as response:
                    fleet = json.load(response)["uavs"]
                age = max([time.time() - float(u["timestamp"]) for u in fleet] or [1e6])
            except (OSError, KeyError, ValueError, TypeError):
                pass
            self.reply(f"lab_drill {int(time.time() < drill)}\nfleet_oldest_age {age}\n",
                       "text/plain; version=0.0.4")
        elif self.path == "/":
            self.reply(json.dumps(list(events)))
        else:
            self.send_error(404)

    def do_POST(self):
        global drill
        if self.path == "/drill":
            drill = time.time() + 25
        elif self.path == "/alerts":
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size < 1000000:
                return self.send_error(400)
            payload = json.loads(self.rfile.read(size))
            for alert in payload["alerts"]:
                record = dict(ts=int(time.time()), name=alert["labels"]["alertname"],
                              status=alert["status"])
                events.append(record)
                print(json.dumps(record))
        else:
            return self.send_error(404)
        self.reply("{}")


HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
