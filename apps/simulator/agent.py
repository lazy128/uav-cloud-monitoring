"""UAVAgent combining UAVFlightModel and MQTTTransport."""
import logging
import time
from typing import Any, Dict, Optional

from adapters.mqtt_transport import MQTTTransport
from domain.flight_model import UAVFlightModel

logger = logging.getLogger("uav_sim")


class UAVAgent:
    """Đại diện cho 1 thiết bị UAV hoàn chỉnh."""

    def __init__(self, flight_model: UAVFlightModel, transport: MQTTTransport):
        self.flight_model = flight_model
        self.transport = transport
        self.transport.on_command = self.handle_command

    def handle_command(self, topic: str, payload: Dict[str, Any]) -> None:
        if topic.startswith("uav/"):
            parts = topic.split("/")
            if len(parts) < 3 or parts[1] != self.flight_model.uav_id:
                return
        ack = self.flight_model.apply_command(payload)
        if ack is not None:
            self.transport.publish_status(self.flight_model.uav_id, ack, qos=1)

    def start(self):
        self.transport.connect()

    def tick(self, dt: float = 1.0) -> Dict[str, Any]:
        data = self.flight_model.step(dt=dt)
        self.transport.publish_telemetry(self.flight_model.uav_id, data)
        for ack in self.flight_model.pop_completed_acks():
            self.transport.publish_status(self.flight_model.uav_id, ack, qos=1)
        return data

    def stop(self):
        self.transport.disconnect()


# ==============================================================================
# 3. CÁC KỊCH BẢN MÔ PHỎNG (Fleet / Single / Stress)
# ==============================================================================

