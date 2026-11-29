import json
import os
import secrets
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Event
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest


@contextmanager
def process(command, env):
    child = subprocess.Popen([sys.executable, *command], env=env)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=10)


def available_port():
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        return reservation.getsockname()[1]


def wait_for_port(child, port):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        assert child.poll() is None, f"Service exited with status {child.returncode}"
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    pytest.fail(f"Service did not listen on port {port}")


def request(port, path, payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers), timeout=5) as response:
        if path == "/":
            return response.read().decode()
        return json.load(response)


def check_commands(port, password):
    from paho.mqtt import client as mqtt

    topic = "autopack/cell-01"
    ready = Event()
    received = Queue()
    operator = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    operator.username_pw_set("operator", password)
    operator.on_connect = lambda client, *args: client.subscribe(f"{topic}/acks", qos=1)
    operator.on_subscribe = lambda client, data, mid, codes, props: ready.set()
    operator.on_message = lambda client, data, message: received.put(json.loads(message.payload))
    operator.connect("127.0.0.1", port)
    operator.loop_start()
    try:
        assert ready.wait(5)
        now = datetime.now(UTC)
        expires = (now + timedelta(seconds=20)).isoformat()
        valid = {"v": 1, "id": str(uuid4()), "action": "snapshot", "expires_at": expires}
        expired = valid | {"id": str(uuid4()), "expires_at": (now - timedelta(seconds=1)).isoformat()}
        for command, expected in ((valid, "applied"), (valid, "duplicate"), (expired, "expired")):
            operator.publish(f"{topic}/commands", json.dumps(command), qos=1)
            ack = received.get(timeout=5)
            assert (ack["id"], ack["status"]) == (command["id"], expected)
    finally:
        operator.disconnect()
        operator.loop_stop()


@pytest.mark.skipif(not os.getenv("AUTOPACK_TEST_DSN"), reason="dedicated PostgreSQL test database required")
def test_http_opcua_and_mqtt_through_independent_processes(tmp_path, monkeypatch):
    from autopack.bench_emulator import press
    from autopack.broker import initialize_credentials
    from autopack.operations import Operations
    from autopack.quality import Inspection

    store = Operations(os.environ["AUTOPACK_TEST_DSN"])
    store.migrate()
    local = tmp_path / "mqtt"
    initialize_credentials(local)
    environment = dict(os.environ)
    token = secrets.token_hex(32)
    quality_token = secrets.token_hex(32)
    release_token = secrets.token_hex(32)
    environment.update(AUTOPACK_DSN=store.dsn, AUTOPACK_ORDER_TOKEN=token, AUTOPACK_QUALITY_TOKEN=quality_token)
    environment["AUTOPACK_RELEASE_TOKEN"] = release_token

    def credentials(user):
        return {"AUTOPACK_MQTT_USER": user,
                "AUTOPACK_MQTT_PASSWORD": (local / f"{user}.secret").read_text()}

    monkeypatch.setenv("AUTOPACK_MQTT_USER", "bench-01")
    monkeypatch.setenv("AUTOPACK_MQTT_PASSWORD", credentials("bench-01")["AUTOPACK_MQTT_PASSWORD"])
    with ExitStack() as cleanup:
        hmi, broker, opc = (available_port() for _ in range(3))
        server = cleanup.enter_context(process(
            ["servidor_hmi.py", "--puerto", str(hmi), "--registros", str(tmp_path / "records")], environment))
        wait_for_port(server, hmi)
        assert "Órdenes de embalaje" in request(hmi, "/")
        order = {"id": str(uuid4()), "colors": ["rojo", "azul"]}
        with pytest.raises(HTTPError, match="401"):
            request(hmi, "/api/orders", order)
        with pytest.raises(HTTPError, match="400"):
            request(hmi, "/api/orders", order | {"colors": []}, token)
        assert request(hmi, "/api/orders", order, token)["pending"] == 2
        assert store.run(order["id"])["completed"] == 2
        assert request(hmi, f"/api/orders/{order['id']}")["status"] == "closed"
        assert request(hmi, f"/api/orders/{order['id']}/events")["events"]
        assert request(hmi, "/api/estado")["quality_writes_enabled"]
        assert request(hmi, "/api/estado")["release_writes_enabled"]
        held_order = str(uuid4())
        store.create({"id": held_order, "colors": ["rojo"]})
        store.run(held_order, {1: Inspection("reject", "missing_label")})
        decision = {"order_id": held_order, "position": 1, "action": "rework",
                    "operator": "qa-test", "reason": "Replace label"}
        with pytest.raises(HTTPError, match="401"):
            request(hmi, "/api/quality/disposition", decision, token)
        with pytest.raises(HTTPError, match="400"):
            request(hmi, "/api/quality/disposition", decision | {"reason": ""}, quality_token)
        assert request(hmi, "/api/quality/disposition", decision, quality_token)["action"] == "rework"
        with pytest.raises(HTTPError, match="409"):
            request(hmi, "/api/quality/disposition", decision | {"action": "scrap"}, quality_token)
        assert request(hmi, f"/api/orders/{held_order}")["quality_pending"] == 0
        import base64
        import cv2
        from autopack.demo_images import DEMO_LABELS, draw_box

        _, image = cv2.imencode(".png", draw_box(DEMO_LABELS["correct"]))
        reinspection = {"order_id": held_order, "position": 1, "operator": "qa-test",
                        "image": base64.b64encode(image).decode("ascii")}
        assert any(row["order_id"] == held_order for row in request(hmi, "/api/quality/reworks")["reworks"])
        release = {"order_id": held_order, "position": 1, "approver": "qa-lead", "reason": "Evidence confirmed"}
        with pytest.raises(HTTPError, match="409"):
            request(hmi, "/api/quality/release", release, release_token)
        with pytest.raises(HTTPError, match="401"):
            request(hmi, "/api/quality/reinspection", reinspection, token)
        with pytest.raises(HTTPError, match="400"):
            request(hmi, "/api/quality/reinspection", reinspection | {"image": "invalid"}, quality_token)
        assert request(hmi, "/api/quality/reinspection", reinspection, quality_token)["decision"] == "accept"
        after = request(hmi, f"/api/orders/{held_order}")
        assert after["rework_pending"] == after["completed"] == 0
        assert after["release_pending"] == 1 and after["released"] == 0
        assert after["cycles"][0]["reinspections"][0]["inspection"]["reason"] == "within_tolerance"
        assert any(row["order_id"] == held_order for row in request(hmi, "/api/quality/releases")["releases"])
        for lower_role in (None, token, quality_token):
            with pytest.raises(HTTPError, match="401"):
                request(hmi, "/api/quality/release", release, lower_role)
        assert request(hmi, "/api/quality/release", release, release_token)["approver"] == "qa-lead"
        persisted = request(hmi, f"/api/orders/{held_order}")
        assert persisted["released"] == 1 and persisted["release_pending"] == persisted["completed"] == 0

        endpoint = f"opc.tcp://127.0.0.1:{opc}/autopack/"
        opc_server = cleanup.enter_context(process(
            ["-m", "autopack.ot", "serve", "--hmi-port", str(hmi), "--endpoint", endpoint], environment))
        wait_for_port(opc_server, opc)
        request(hmi, "/api/iniciar", {"cliente": "test", "ia": False})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = subprocess.check_output(
                [sys.executable, "-m", "autopack.ot", "read", "--endpoint", endpoint],
                env=environment, text=True, timeout=5)
            snapshot = json.loads(result)
            if snapshot and snapshot["MachineState"] == "ESPERA" and snapshot["Fresh"]:
                break
        else:
            pytest.fail("The OPC UA client did not observe the HMI transition")

        broker_command = ["-m", "autopack.broker", "serve", "--directory", str(local), "--port", str(broker)]
        broker_context = process(broker_command, environment)
        broker_process = cleanup.enter_context(broker_context)
        wait_for_port(broker_process, broker)
        cleanup.enter_context(process(["-m", "autopack.mqtt_gateway", "--broker-port", str(broker),
                                       "--hmi-port", str(hmi)], environment | credentials("gateway")))
        boot = secrets.token_hex(8)
        assert press("127.0.0.1", broker, boot, 1).endswith(":stored")
        assert press("127.0.0.1", broker, boot, 1).endswith(":duplicate")
        rows = request(hmi, "/api/bench")["events"]
        assert sum(row["boot"] == boot for row in rows) == 1
        check_commands(broker, credentials("operator")["AUTOPACK_MQTT_PASSWORD"])
        broker_process.terminate()
        broker_process.wait(timeout=10)
        restarted = cleanup.enter_context(process(broker_command, environment))
        wait_for_port(restarted, broker)
        assert press("127.0.0.1", broker, boot, 2).endswith(":stored")
