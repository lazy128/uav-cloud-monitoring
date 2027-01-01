import sys
import threading
import uuid
import paho.mqtt.client as mqtt

topic = "uav/UAV-01/telemetry"
marker = uuid.uuid4().hex.encode()
ready, received = threading.Event(), threading.Event()
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect = lambda c, *_: c.subscribe(topic, qos=1)
client.on_subscribe = lambda *_: ready.set()


def check(client, data, msg):
    if msg.payload == marker:
        received.set()


client.on_message = check
client.connect(sys.argv[1])
client.loop_start()
if not ready.wait(10):
    raise RuntimeError("subscriber offline")
sender = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
sender.connect(sys.argv[2])
sender.loop_start()
sender.publish(topic, marker, qos=1).wait_for_publish(5)
if not received.wait(12):
    raise RuntimeError("MQTT delivery failed")
print(f"MQTT QoS1 {sys.argv[2]} -> {sys.argv[1]} received")
for c in (client, sender):
    c.disconnect()
    c.loop_stop()
