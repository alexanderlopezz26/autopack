"""MQTT gateway for read-only simulated state and independent ESP32 bench events."""

import argparse
import json
import logging
import os
import re
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

from paho.mqtt import client as mqtt

from autopack.operations import Operations
from autopack.runtime import read_runtime


CELL = "autopack/cell-01"
BENCH = "autopack/bench"
DEVICE = r"[a-z][a-z0-9-]{0,31}"
LOGGER = logging.getLogger(__name__)


def payload_object(payload):
    if len(payload) > 512:
        raise ValueError("Message too large")
    result = json.loads(payload)
    if not isinstance(result, dict) or type(result.get("v")) is not int or result["v"] != 1:
        raise ValueError("Unsupported message version")
    return result


def bench_event(topic, payload):
    match = re.fullmatch(f"{BENCH}/({DEVICE})/events", topic)
    data = payload_object(payload)
    if (not match or set(data) != {"v", "boot", "seq", "kind"} or data["kind"] != "press"
            or not isinstance(data["boot"], str) or not re.fullmatch("[0-9a-f]{16}", data["boot"])
            or type(data["seq"]) is not int or not 1 <= data["seq"] <= 4294967295):
        raise ValueError("Invalid bench event")
    return match[1], data["boot"], data["seq"]


def bench_ack(boot, sequence, stored):
    return f"{boot}:{sequence}:{'stored' if stored else 'duplicate'}"


def snapshot_command(payload, now):
    data = payload_object(payload)
    if (set(data) != {"v", "id", "action", "expires_at"} or data["action"] != "snapshot"
            or not isinstance(data["id"], str) or not isinstance(data["expires_at"], str)):
        raise ValueError("Invalid command")
    command_id = str(UUID(data["id"]))
    expires = datetime.fromisoformat(data["expires_at"])
    if expires.utcoffset() is None:
        raise ValueError("Expiry requires a timezone")
    lifetime = (expires - now).total_seconds()
    if lifetime > 60:
        raise ValueError("Expiry exceeds 60 seconds")
    return command_id, "ready" if lifetime > 0 else "expired", expires


def configured_client(client_id):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    client.username_pw_set(os.environ["AUTOPACK_MQTT_USER"], os.environ["AUTOPACK_MQTT_PASSWORD"])
    if os.environ.get("AUTOPACK_MQTT_TLS") == "1":
        ca_certs = os.environ.get("AUTOPACK_MQTT_CA_CERTS") or None
        client.tls_set(ca_certs=ca_certs)
    client.reconnect_delay_set(1, 10)
    client.max_queued_messages_set(20)
    return client


class Gateway:
    def __init__(self, store, hmi_port):
        self.store = store
        self.hmi_port = hmi_port
        self.connected = False
        self.previous_state = None
        self.session_id = str(uuid4())
        self.sequence = 0
        self.client = configured_client("autopack-gateway")
        self.client.will_set(f"{CELL}/availability", '{"v":1,"online":false}', 1, True)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def publish(self, suffix, payload, retain=False):
        return self.client.publish(f"{CELL}/{suffix}", json.dumps(payload), qos=1, retain=retain)

    def on_connect(self, client, userdata, flags, reason_code, properties):
        self.connected = not reason_code.is_failure
        if self.connected:
            self.previous_state = None
            client.subscribe([(f"{BENCH}/+/events", 1), (f"{CELL}/commands", 1)])
            self.publish("availability", {"v": 1, "online": True}, retain=True)

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False

    def snapshot(self):
        try:
            view = read_runtime(self.hmi_port)
            age = (datetime.now(UTC) - datetime.fromisoformat(view["UpdatedAt"])).total_seconds()
            if 0 <= age <= 2:
                return view
        except (OSError, ValueError):
            pass
        return None

    def publish_state(self):
        state = self.snapshot()
        sample = {"v": 1, "source": "simulated", "fresh": state is not None, "state": state}
        self.publish("state", sample, retain=True)
        if state:
            self.publish("telemetry", {"v": 1, "source": "simulated", "sp_adc": state["GripADC"],
                                       "measured_at": state["UpdatedAt"]})
        transition = (state["CycleId"], state["MachineState"]) if state else None
        if transition != self.previous_state:
            self.sequence += 1
            self.publish("events", sample | {"event_id": str(uuid4()), "session_id": self.session_id,
                                             "sequence": self.sequence, "timestamp": datetime.now(UTC).isoformat()})
            self.previous_state = transition

    def handle_bench(self, message):
        device, boot, sequence = bench_event(message.topic, message.payload)
        with self.store.connect() as db:
            stored = db.execute("INSERT INTO bench_events (device, boot, sequence) VALUES (%s, %s, %s) "
                                "ON CONFLICT DO NOTHING RETURNING sequence", (device, boot, sequence)).fetchone()
        self.client.publish(f"{BENCH}/{device}/acks", bench_ack(boot, sequence, stored is not None), qos=1)

    def handle_command(self, message):
        command, status, expires = snapshot_command(message.payload, datetime.now(UTC))
        state = self.snapshot() if status == "ready" else None
        if status == "ready":
            status = "applied" if state else "unavailable"
        with self.store.connect() as db:
            row = db.execute("INSERT INTO mqtt_commands (id, expires_at, status) VALUES (%s, %s, %s) "
                             "ON CONFLICT DO NOTHING RETURNING status", (command, expires, status)).fetchone()
        self.publish("acks", {"v": 1, "id": command, "status": status if row else "duplicate",
                              "state": state if row else None})

    def on_message(self, client, userdata, message):
        if message.retain:
            return
        try:
            if message.topic == f"{CELL}/commands":
                self.handle_command(message)
            else:
                self.handle_bench(message)
        except (ValueError, UnicodeError):
            LOGGER.warning("Ignored invalid MQTT message")
        except self.store.database_error:
            LOGGER.warning("Database unavailable for MQTT event or command")


def main():
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker-host", default="127.0.0.1")
    parser.add_argument("--broker-port", type=int, default=1883)
    parser.add_argument("--hmi-port", type=int, default=8765)
    args = parser.parse_args()
    gateway = Gateway(Operations(os.environ["AUTOPACK_DSN"]), args.hmi_port)
    gateway.client.connect_async(args.broker_host, args.broker_port)
    gateway.client.loop_start()
    try:
        while True:
            if gateway.connected:
                gateway.publish_state()
            time.sleep(1)
    except KeyboardInterrupt:
        if gateway.connected:
            gateway.publish("availability", {"v": 1, "online": False}, retain=True).wait_for_publish(2)
    finally:
        gateway.client.disconnect()
        gateway.client.loop_stop()


if __name__ == "__main__":
    main()
