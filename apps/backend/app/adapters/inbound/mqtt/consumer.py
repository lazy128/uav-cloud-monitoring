"""Inbound MQTT consumer adapter delegating to TelemetryService."""
from __future__ import annotations

import json
import logging
import os
import time
import uuid

import paho.mqtt.client as mqtt

from ....application.telemetry_service import TelemetryService
from ....config.settings import settings
from ...outbound.mqtt_publisher import configure_mqtt_client

logger = logging.getLogger("uav.mqtt_consumer")


class MQTTConsumer:
    """Subscribes to UAV telemetry and ACK status topics via EMQX."""

    def __init__(self, telemetry_service: TelemetryService) -> None:
        self._service = telemetry_service
        pod_id = os.getenv("HOSTNAME", uuid.uuid4().hex[:6])
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"uav-backend-worker-{pod_id}",
        )
        configure_mqtt_client(self._client)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message
        self._client.on_disconnect = self._on_disconnect

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            logger.info("Connected to EMQX at %s:%s", settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT)
            client.subscribe(settings.MQTT_TOPIC_TELEMETRY, qos=settings.MQTT_QOS_TELEMETRY)
            client.subscribe(settings.MQTT_TOPIC_STATUS, qos=settings.MQTT_QOS_STATUS)
        else:
            logger.error("EMQX connection failed: %s", reason_code)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        logger.warning("Disconnected from EMQX (rc=%s)", reason_code)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except Exception as exc:
            logger.error("Invalid JSON on %s: %s", msg.topic, exc)
            return

        if msg.topic.endswith("/status"):
            parts = msg.topic.split("/")
            topic_uav_id = parts[1] if len(parts) >= 3 else None
            try:
                self._service.handle_status_ack(data, topic_uav_id=topic_uav_id)
            except Exception as exc:
                logger.error("Error handling ACK on %s: %s", msg.topic, exc)
            return

        try:
            self._service.handle_telemetry(data)
        except Exception as exc:
            logger.error("Error handling telemetry on %s: %s", msg.topic, exc)

    def start(self) -> None:
        while True:
            try:
                self._client.connect(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=60)
                self._client.loop_start()
                break
            except Exception as exc:
                logger.warning("Waiting for EMQX (%s)... retrying in 3s", exc)
                time.sleep(3)

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()
