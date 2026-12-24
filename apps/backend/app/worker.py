"""Standalone MQTT worker entrypoint (BACKEND_MODE=worker)."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import logging
import os
import signal
import threading

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .bootstrap import build_worker_container
from .config.settings import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("uav.worker")


class WorkerHealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/metrics":
            payload = generate_latest()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if self.path in ("/healthz", "/health/live", "/health/ready"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"alive"}')
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


def main() -> None:
    logger.info("Starting UAV MQTT Worker (mode=%s)", settings.BACKEND_MODE)
    container = build_worker_container(settings)
    container.start()

    health_port = int(os.getenv("WORKER_HEALTH_PORT", str(settings.BACKEND_PORT)))
    server = HTTPServer(("0.0.0.0", health_port), WorkerHealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logger.info("Worker health/metrics endpoint listening on :%d", health_port)

    stop_event = threading.Event()

    def _handle_signal(signum, frame):
        logger.info("Received signal %s, shutting down worker...", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    stop_event.wait()
    container.stop()
    server.shutdown()


if __name__ == "__main__":
    main()
