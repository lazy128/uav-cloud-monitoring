import json
import logging
import ssl
import threading

import paho.mqtt.client as mqtt

from ...config.settings import settings

logger = logging.getLogger(__name__)


def configure_mqtt_client(client: mqtt.Client) -> mqtt.Client:
    """Apply shared connection, auth, and TLS settings to a paho-mqtt client."""
    client.connect_timeout = 5
    client.reconnect_delay_set(min_delay=1, max_delay=5)

    username = settings.effective_mqtt_username
    password = settings.effective_mqtt_password
    if username:
        client.username_pw_set(username, password or "")

    if settings.MQTT_TLS_ENABLED:
        ca_certs = settings.effective_mqtt_ca_cert_path
        cert_reqs = ssl.CERT_NONE if settings.MQTT_TLS_INSECURE else ssl.CERT_REQUIRED
        client.tls_set(ca_certs=ca_certs, cert_reqs=cert_reqs)
        if settings.MQTT_TLS_INSECURE:
            client.tls_insecure_set(True)

    return client


class MQTTPublisher:
    """Persistent MQTTv5 publisher shared across FastAPI command requests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._connected_event = threading.Event()
        self._client: mqtt.Client | None = None
        self._started = False
        self.is_connected = False

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        if reason_code == 0:
            self.is_connected = True
            self._connected_event.set()
            logger.info("MQTT Publisher connected to %s:%s", settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT)
        else:
            self.is_connected = False
            self._connected_event.clear()
            logger.error("MQTT Publisher connection failed: %s", reason_code)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None) -> None:
        self.is_connected = False
        self._connected_event.clear()
        if self._started:
            logger.warning("MQTT Publisher disconnected (%s); reconnecting", reason_code)

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
            configure_mqtt_client(client)
            client.on_connect = self._on_connect
            client.on_disconnect = self._on_disconnect
            client.connect_async(
                settings.MQTT_BROKER_HOST,
                settings.MQTT_BROKER_PORT,
                keepalive=60,
                clean_start=True,
            )
            client.loop_start()
            self._client = client
            self._started = True

    def publish(self, topic: str, payload: str, qos: int = 1, timeout: float = 5.0) -> None:
        if not self._started:
            self.start()
        if not self._connected_event.wait(timeout=timeout):
            raise RuntimeError("MQTT publisher is not connected to broker")
        client = self._client
        if client is None:
            raise RuntimeError("MQTT publisher client is uninitialized")
        info = client.publish(topic, payload, qos=qos)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"MQTT publish failed with code {info.rc}")
        info.wait_for_publish(timeout=timeout)
        if not info.is_published():
            raise TimeoutError("MQTT publish timed out")

    def publish_command(self, topic: str, payload: dict, qos: int = 1) -> None:
        self.publish(topic, json.dumps(payload), qos=qos)

    def close(self) -> None:
        self.stop()

    def stop(self) -> None:
        with self._lock:
            self._started = False
            self.is_connected = False
            self._connected_event.clear()
            if self._client is not None:
                try:
                    self._client.disconnect()
                except Exception:
                    logger.warning("Error disconnecting MQTT Publisher", exc_info=True)
                try:
                    self._client.loop_stop()
                except Exception:
                    logger.warning("Error stopping MQTT Publisher loop", exc_info=True)
                self._client = None


mqtt_publisher = MQTTPublisher()
