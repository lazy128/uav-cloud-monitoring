"""MQTT transport adapter for UAV simulator."""
import json
import logging
import os
import ssl
import time
from typing import Any, Callable, Dict, Optional
import paho.mqtt.client as mqtt

logger = logging.getLogger("uav_sim")


class MQTTTransport:
    """Quản lý kết nối MQTT an toàn, hỗ trợ cả TCP bản rõ (1883) và TLS (8883)."""

    def __init__(
        self,
        host: str,
        port: int,
        username: Optional[str] = None,
        password: Optional[str] = None,
        client_id: Optional[str] = None,
        use_tls: bool = False,
        insecure_tls: bool = True,
        uav_id: Optional[str] = None,
        on_command: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.uav_id = uav_id
        self.on_command = on_command
        self.client_id = client_id or f"sim-{os.getpid()}-{int(time.time() * 1000) % 10000}"
        self.use_tls = use_tls
        self.insecure_tls = insecure_tls

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id
        )
        self.is_connected = False
        self._loop_started = False
        self._setup_client()

    def _setup_client(self):
        # 1. Xác thực Username / Password (nếu có cấu hình)
        if self.username:
            self.client.username_pw_set(self.username, self.password or "")

        # 2. Cấu hình TLS (One-way SSL)
        if self.use_tls:
            ca_cert = os.getenv("MQTT_CA_CERT_PATH")
            if ca_cert:
                self.client.tls_set(ca_certs=ca_cert, cert_reqs=ssl.CERT_REQUIRED)
            elif self.insecure_tls:
                self.client.tls_set(cert_reqs=ssl.CERT_NONE)
                self.client.tls_insecure_set(True)
            else:
                self.client.tls_set()

        # 3. Callbacks
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self.is_connected = True
            logger.info(f"[{self.client_id}] Đã kết nối thành công tới Broker {self.host}:{self.port} (TLS={self.use_tls})")
            client.subscribe("swarm/all/commands", qos=1)
            target_id = self.uav_id or self.username
            if target_id and target_id != "uav-simulator":
                client.subscribe(f"uav/{target_id}/commands", qos=1)
            else:
                client.subscribe("uav/+/commands", qos=1)
        else:
            self.is_connected = False
            logger.error(f"[{self.client_id}] Lỗi kết nối MQTT, mã lỗi: {rc}")

    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        self.is_connected = False
        if rc != 0:
            logger.warning(f"[{self.client_id}] Mất kết nối tới Broker (rc={rc}). Đang tự kết nối lại...")

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            logger.info(f"[{self.client_id}] NHẬN LỆNH từ topic {msg.topic}: {payload}")
            if self.on_command is not None and isinstance(payload, dict):
                self.on_command(msg.topic, payload)
        except Exception as e:
            logger.error(f"[{self.client_id}] Lỗi giải mã lệnh: {e}")

    def connect(self, retry_interval: float = 3.0):
        """Kết nối tới MQTT broker với cơ chế thử lại tự động."""
        while not self.is_connected:
            try:
                self.client.connect(self.host, self.port, keepalive=60)
                if not self._loop_started:
                    self.client.loop_start()
                    self._loop_started = True
                for _ in range(20):
                    if self.is_connected:
                        break
                    time.sleep(0.1)
                if not self.is_connected:
                    raise ConnectionError("Kết nối timeout hoặc xác thực không thành công")
            except Exception as e:
                logger.warning(f"[{self.client_id}] Chưa kết nối được {self.host}:{self.port} ({e}). Đang thử lại sau {retry_interval}s...")
                time.sleep(retry_interval)

    def publish_telemetry(self, uav_id: str, telemetry_dict: Dict[str, Any], qos: int = 0) -> bool:
        """Gửi bản tin telemetry vào topic uav/{uav_id}/telemetry."""
        if not self.is_connected:
            return False
        topic = f"uav/{uav_id}/telemetry"
        payload_str = json.dumps(telemetry_dict)
        result = self.client.publish(topic, payload_str, qos=qos)
        return result.rc == mqtt.MQTT_ERR_SUCCESS

    def publish_status(self, uav_id: str, status_dict: Dict[str, Any], qos: int = 1) -> bool:
        """Gửi bản tin ACK trạng thái thực thi lên topic uav/{uav_id}/status (QoS 1)."""
        if not self.is_connected:
            return False
        topic = f"uav/{uav_id}/status"
        payload_str = json.dumps(status_dict)
        result = self.client.publish(topic, payload_str, qos=qos)
        return result.rc == mqtt.MQTT_ERR_SUCCESS

    def disconnect(self):
        """Ngắt kết nối an toàn."""
        if self._loop_started:
            self.client.loop_stop()
            self._loop_started = False
        self.client.disconnect()


# ==============================================================================
# 2. UAV AGENT (Điều phối: Ghép FlightModel + Transport)
# ==============================================================================
