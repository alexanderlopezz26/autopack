import base64
import json
import threading
from urllib.request import urlopen

import cv2
import numpy as np

from servidor_hmi import crear_servidor


def _start_server(tmp_path):
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, system, stop, lock, thread


def _stop_server(server, system, stop, lock, thread):
    server.shutdown()
    stop.set()
    with lock:
        system.cerrar()
    server.server_close()
    thread.join(timeout=5)


def test_quality_demo_returns_four_rendered_samples_and_real_outcomes(tmp_path):
    server, system, stop, lock, thread = _start_server(tmp_path)
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/quality/demo", timeout=10) as response:
            assert response.status == 200
            payload = json.load(response)
        assert payload["source"] == "synthetic_fixture"
        samples = {sample["id"]: sample for sample in payload["samples"]}
        assert set(samples) == {"correct", "missing", "shifted", "tilted"}
        expected = {
            "correct": ("accept", "within_tolerance", "completed"),
            "missing": ("reject", "missing_label", "rejected"),
            "shifted": ("reject", "misplaced_label", "rejected"),
            "tilted": ("reject", "misplaced_label", "rejected"),
        }
        for name, (decision, reason, outcome) in expected.items():
            sample = samples[name]
            assert sample["inspection"]["decision"] == decision
            assert sample["inspection"]["reason"] == reason
            assert sample["outcome"] == outcome
            assert sample["simulated_seconds"] > 0
            png = base64.b64decode(sample["png"], validate=True)
            image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
            assert image is not None
            assert image.shape == (240, 320, 3)
    finally:
        _stop_server(server, system, stop, lock, thread)


def test_hmi_serves_guided_walkthrough_and_quality_demo_markup(tmp_path):
    server, system, stop, lock, thread = _start_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        with urlopen(base, timeout=5) as response:
            html_content = response.read().decode("utf-8")
        with urlopen(f"{base}/walkthrough.js", timeout=5) as response:
            walkthrough = response.read().decode("utf-8")
        assert 'id="walkthrough"' in html_content
        assert 'id="walkthrough-next"' in html_content
        assert 'id="quality-demo-results"' in html_content
        assert "data-walkthrough-marker" in html_content
        assert 'id="walkthrough-previous"' in html_content
        assert 'id="walkthrough-reset"' in html_content
        assert 'id="walkthrough-play"' in html_content
        assert 'id="walkthrough-sensors"' in html_content
        assert 'id="walkthrough-actuators"' in html_content
        assert 'id="quality-demo-summary"' in html_content
        assert '$("previous")' in walkthrough
        assert '$("reset")' in walkthrough
        assert 'autopack:statechange' in walkthrough
    finally:
        _stop_server(server, system, stop, lock, thread)
