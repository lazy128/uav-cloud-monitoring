#!/usr/bin/env python3
"""
simulate_uav.py
===============
Trình giả lập UAV thống nhất cho cả Docker Compose (Local) và Kubernetes (K3s).

KIẾN TRÚC:
  - flight_model.py: Tính toán tọa độ và quỹ đạo bay (vật lý/toán học).
  - simulate_uav.py: Tầng mạng (MQTT/TLS), tự động nhận diện môi trường:
      + Docker Compose: Cổng 1883 (TCP bản rõ, không cần User/Pass).
      + Kubernetes:     Cổng 8883 (TLS 1 chiều, xác thực Username/Password).

BIẾN MÔI TRƯỜNG CẤU HÌNH:
  - MQTT_BROKER_HOST: Host broker (Mặc định: "mqtt-broker" trên Compose, "emqx-broker-mqtt" trên K3s).
  - MQTT_BROKER_PORT: Cổng broker (Mặc định: 1883 trên Compose, 8883 trên K3s).
  - MQTT_TLS_ENABLED: "true" nếu dùng TLS (Mặc định: "false").
  - MQTT_PASSWORD:    Mật khẩu mặc định của UAV (Mặc định: "demo-uav-password-change-me").
  - SIMULATOR_MODE:   "fleet" (đoàn bay 5 chiếc), "single" (1 chiếc), "stress" (bắn tải HPA).
  - NUM_UAVS:         Số lượng UAV mô phỏng (Mặc định: 5).
  - PUBLISH_INTERVAL: Chu kỳ gửi telemetry tính bằng giây (Mặc định: 1.0).
  - UAV_ID:           ID dùng khi chạy mode "single" (Mặc định: "UAV-06").
"""

import argparse
import json
import logging
import os
import ssl
import sys
import time
from typing import Any, Callable, Dict, Optional

try:
    import paho.mqtt.client as mqtt
except ImportError:
    print("Thiếu thư viện 'paho-mqtt'. Hãy cài đặt: pip install paho-mqtt", file=sys.stderr)
    sys.exit(1)

from domain.flight_model import UAVFlightModel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Simulator] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("Simulator")


# ==============================================================================
# 1. TẦNG MẠNG MQTT & BẢO MẬT (Network Transport)
# ==============================================================================


from adapters.mqtt_transport import MQTTTransport
from agent import UAVAgent


def run_fleet(cfg: Dict[str, Any]):
    """Kịch bản đoàn bay chuẩn (mặc định 5 UAVs, UAV-04 bay lệch quỹ đạo)."""
    num_uavs = cfg["num_uavs"]
    logger.info(f"=== BẮT ĐẦU CHẾ ĐỘ ĐOÀN BAY ({num_uavs} UAVs) ===")
    logger.info(f"Broker: {cfg['host']}:{cfg['port']} | TLS: {cfg['use_tls']}")

    agents = []
    for i in range(1, num_uavs + 1):
        uav_id = f"UAV-{i:02d}"
        is_deviant = (i == 4)  # UAV-04 là máy bay lệch hành lang an toàn

        flight_model = UAVFlightModel(
            uav_id=uav_id,
            is_deviant=is_deviant,
            orbit_radius_km=0.4 + (i * 0.15),
            altitude_m=50.0 + (i * 10),
            speed_kmh=35.0 + (i * 5),
            initial_angle_deg=float(i * (360 / max(num_uavs, 1)))
        )
        transport = MQTTTransport(
            host=cfg["host"],
            port=cfg["port"],
            username=uav_id if cfg["use_tls"] else None,
            password=cfg["password"] if cfg["use_tls"] else None,
            client_id=f"sim-{uav_id.lower()}",
            use_tls=cfg["use_tls"],
            uav_id=uav_id
        )
        agents.append(UAVAgent(flight_model, transport))

    for agent in agents:
        agent.start()

    logger.info(f"Toàn bộ {num_uavs} UAV đã sẵn sàng. Bắt đầu vòng lặp telemetry (chu kỳ {cfg['interval']}s)...")
    step_count = 0
    try:
        while True:
            step_count += 1
            summaries = []
            for agent in agents:
                data = agent.tick(dt=cfg["interval"])
                flag = " [LECH QUY DAO!]" if data["is_deviant"] and data["distance_from_center_km"] > 1.2 else ""
                summaries.append(f"{data['uav_id']}: r={data['distance_from_center_km']}km pin={data['battery']}%{flag}")

            if step_count % 5 == 1:
                logger.info(" | ".join(summaries))

            time.sleep(cfg["interval"])
    except KeyboardInterrupt:
        logger.info("Đang dừng đoàn bay...")
    finally:
        for agent in agents:
            agent.stop()
        logger.info("Đã ngắt kết nối an toàn.")


def run_single(cfg: Dict[str, Any]):
    """Kịch bản test 1 chiếc UAV đơn lẻ (dành cho UAV mới tạo từ Dashboard)."""
    uav_id = cfg["uav_id"]
    logger.info(f"=== TEST UAV ĐƠN LẺ: {uav_id} ===")
    logger.info(f"Broker: {cfg['host']}:{cfg['port']} | TLS: {cfg['use_tls']}")

    flight_model = UAVFlightModel(uav_id=uav_id, is_deviant=cfg.get("deviant", False), orbit_radius_km=0.7)
    transport = MQTTTransport(
        host=cfg["host"],
        port=cfg["port"],
        username=uav_id if cfg["use_tls"] else None,
        password=cfg["password"] if cfg["use_tls"] else None,
        client_id=f"sim-{uav_id.lower()}",
        use_tls=cfg["use_tls"],
        uav_id=uav_id
    )
    agent = UAVAgent(flight_model, transport)
    agent.start()

    logger.info(f"Bắt đầu gửi tọa độ cho {uav_id}...")
    try:
        while True:
            data = agent.tick(dt=cfg["interval"])
            logger.info(f"[{uav_id}] lat={data['lat']}, lon={data['lon']}, alt={data['alt']}m, dist={data['distance_from_center_km']}km, pin={data['battery']}%")
            time.sleep(cfg["interval"])
    except KeyboardInterrupt:
        logger.info(f"Dừng UAV {uav_id}...")
    finally:
        agent.stop()


def run_stress(cfg: Dict[str, Any]):
    """Kịch bản Stress Test HPA: Bắn tải cao với nhiều drone giả lập cùng lúc."""
    drones_count = cfg["num_uavs"]
    logger.info(f"=== BẮT ĐẦU STRESS TEST HPA: {drones_count} DRONES ===")
    logger.info(f"Broker: {cfg['host']}:{cfg['port']} | Chu kỳ: {cfg['interval']}s")

    transport = MQTTTransport(
        host=cfg["host"],
        port=cfg["port"],
        username="uav-simulator" if cfg["use_tls"] else None,
        password=cfg["password"] if cfg["use_tls"] else None,
        client_id="sim-stress-tester",
        use_tls=cfg["use_tls"]
    )
    transport.connect()

    fleet = [
        UAVFlightModel(
            uav_id=f"STRESS-{i:03d}",
            is_deviant=(i % 10 == 0),
            orbit_radius_km=0.5 + (i * 0.02),
            initial_angle_deg=float(i * 15)
        )
        for i in range(1, drones_count + 1)
    ]
    fleet_by_id = {m.uav_id: m for m in fleet}

    def on_stress_command(topic: str, payload: Dict[str, Any]) -> None:
        targets = fleet
        if topic.startswith("uav/"):
            parts = topic.split("/")
            target = fleet_by_id.get(parts[1]) if len(parts) >= 3 else None
            targets = [target] if target is not None else []
        for model in targets:
            ack = model.apply_command(payload)
            if ack is not None:
                transport.publish_status(model.uav_id, ack, qos=1)

    transport.on_command = on_stress_command

    total_sent = 0
    start_time = time.time()
    try:
        while True:
            for model in fleet:
                data = model.step(dt=cfg["interval"])
                transport.publish_telemetry(model.uav_id, data)
                for ack in model.pop_completed_acks():
                    transport.publish_status(model.uav_id, ack, qos=1)
                total_sent += 1

            elapsed = time.time() - start_time
            rate = total_sent / max(elapsed, 0.001)
            logger.info(f"Đã gửi {total_sent} gói tin | Tốc độ: {rate:.1f} msgs/sec | CPU Backend sẽ tăng...")
            time.sleep(cfg["interval"])
    except KeyboardInterrupt:
        logger.info("Dừng stress test...")
    finally:
        transport.disconnect()


def main():
    # 1. Đọc cấu hình từ biến môi trường (ưu tiên khi chạy trong Docker/K8s)
    env_host = os.getenv("MQTT_BROKER_HOST", "mqtt-broker")
    env_port = int(os.getenv("MQTT_BROKER_PORT", "1883"))
    env_tls = os.getenv("MQTT_TLS_ENABLED", "false").lower() in ("true", "1", "yes")
    env_pass = os.getenv("MQTT_PASSWORD", "demo-uav-password-change-me")
    env_mode = os.getenv("SIMULATOR_MODE", "fleet").lower()
    env_num_uavs = int(os.getenv("NUM_UAVS", "5"))
    env_interval = float(os.getenv("PUBLISH_INTERVAL", "1.0"))
    env_uav_id = os.getenv("UAV_ID", "UAV-06")

    # 2. Cho phép ghi đè bằng tham số dòng lệnh CLI (khi chạy test tay)
    parser = argparse.ArgumentParser(description="Trình giả lập UAV thống nhất (Docker Compose & K3s)")
    parser.add_argument("--host", default=env_host, help=f"Host MQTT Broker (mặc định: {env_host})")
    parser.add_argument("--port", type=int, default=env_port, help=f"Cổng MQTT (mặc định: {env_port})")
    parser.add_argument("--tls", action="store_true", default=env_tls, help="Bật mã hóa TLS")
    parser.add_argument("--password", default=env_pass, help="Mật khẩu MQTT")
    parser.add_argument("--mode", choices=["fleet", "single", "stress"], default=env_mode, help=f"Chế độ chạy (mặc định: {env_mode})")
    parser.add_argument("--num-uavs", type=int, default=env_num_uavs, help=f"Số lượng UAV (mặc định: {env_num_uavs})")
    parser.add_argument("--interval", type=float, default=env_interval, help=f"Chu kỳ gửi telemetry (mặc định: {env_interval}s)")
    parser.add_argument("--uav-id", default=env_uav_id, help="ID khi chạy mode single")
    parser.add_argument("--deviant", action="store_true", help="UAV bay chệch quỹ đạo trong mode single")

    args = parser.parse_args()

    cfg = {
        "host": args.host,
        "port": args.port,
        "use_tls": args.tls,
        "password": args.password,
        "num_uavs": args.num_uavs,
        "interval": args.interval,
        "uav_id": args.uav_id,
        "deviant": args.deviant
    }

    if args.mode == "fleet":
        run_fleet(cfg)
    elif args.mode == "single":
        run_single(cfg)
    elif args.mode == "stress":
        run_stress(cfg)


if __name__ == "__main__":
    main()
