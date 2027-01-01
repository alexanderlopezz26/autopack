"""Tests for Objective 4 (Controller I/O & safety gate) and Objective 5 (VisionLineEdge contract)."""

from pathlib import Path

import pytest

from autopack.io_interface import (
    CONTROLLER_MODES,
    ExternalPlcTestHarness,
    IO_SIGNALS,
    io_contract_document,
    validate_physical_control_request,
)
from autopack.simulacion import leer_configuracion
from autopack.visionline_bridge import VisionLineBridge, map_visionline_decision

RECIPE = Path(__file__).resolve().parents[1] / "datos/simulacion_hmi.csv"


def test_io_contract_defaults_to_simulated_and_documents_all_signals():
    doc = io_contract_document()
    assert doc["default_mode"] == "simulated"
    assert doc["active_mode"] == "simulated"
    assert doc["physical_control_enabled"] is False
    assert "NUNCA" in doc["safety_boundary"]
    signal_ids = {s["id"] for s in IO_SIGNALS}
    assert {"IR1", "IR2", "IR6", "IR7", "SP", "ESTOP", "MB", "ME", "AL", "HN", "S1", "ST"}.issubset(signal_ids)
    assert set(CONTROLLER_MODES.keys()) == {"simulated", "external_plc", "opcua_mirror", "mqtt_gateway", "esp32_bench"}


def test_physical_control_gate_requires_all_independent_validations():
    # Blocked by default env flag even when local & confirmed.
    blocked_env = validate_physical_control_request(
        access="local",
        operator_confirmed=True,
        hardware_safety_acknowledged=True,
        has_active_fault=False,
        heartbeat_valid=True,
        env_flag="0",
    )
    assert blocked_env["allowed"] is False
    assert any("AUTOPACK_ALLOW_PHYSICAL_CONTROL" in r for r in blocked_env["reasons"])

    # Blocked from remote sessions even if env flag is enabled!
    blocked_remote = validate_physical_control_request(
        access="remote",
        operator_confirmed=True,
        hardware_safety_acknowledged=True,
        has_active_fault=False,
        heartbeat_valid=True,
        env_flag="1",
    )
    assert blocked_remote["allowed"] is False
    assert any("remotas" in r for r in blocked_remote["reasons"])

    # Blocked when active fault exists or hardware safety not acknowledged.
    blocked_fault = validate_physical_control_request(
        access="local",
        operator_confirmed=True,
        hardware_safety_acknowledged=False,
        has_active_fault=True,
        heartbeat_valid=True,
        env_flag="1",
    )
    assert blocked_fault["allowed"] is False
    assert len(blocked_fault["reasons"]) == 2

    # Allowed only when ALL independent gates pass.
    allowed = validate_physical_control_request(
        access="local",
        operator_confirmed=True,
        hardware_safety_acknowledged=True,
        has_active_fault=False,
        heartbeat_valid=True,
        env_flag="1",
    )
    assert allowed["allowed"] is True
    assert allowed["reasons"] == []


def test_external_plc_harness_executes_io_frames_deterministically():
    harness = ExternalPlcTestHarness(objetivo_vueltas=2, umbral_presion=900)
    s0 = harness.step({"tiempo": 0.0, "IR1": False, "IR2": False, "SP": 0})
    assert s0["stage"] == "ESPERA"
    assert s0["packml_state"] == "IDLE"
    assert s0["outputs"]["MB"] == "DETENIDO"

    s1 = harness.step({"tiempo": 0.5, "IR1": True, "IR2": False, "SP": 0})
    assert s1["stage"] == "CENTRADO"
    assert s1["packml_state"] == "EXECUTE"
    assert s1["outputs"]["MB"] == "ENCENDIDO"

    s2 = harness.step({"tiempo": 1.0, "IR1": False, "IR2": True, "SP": 0})
    assert s2["stage"] == "CLASIFICAR"
    assert s2["outputs"]["MB"] == "DETENIDO"

    s3 = harness.step({"tiempo": 1.1, "IR1": False, "IR2": True, "SP": 0, "etiqueta_demo": "azul"})
    assert s3["stage"] == "PRESION"
    assert s3["outputs"]["AL"] == "EXTENDIENDO"

    s4 = harness.step({"tiempo": 2.0, "IR1": False, "IR2": False, "SP": 950})
    assert s4["stage"] == "BRAZO_AVANCE"
    assert s4["outputs"]["ST_steps"] == 512


@pytest.mark.parametrize("fixture_id,expected_vl,expected_outcome,expected_packml", [
    ("correct", "PASS", "FINALIZADO", "COMPLETE"),
    ("missing", "FAIL", "RECHAZADO", "HELD"),
    ("shifted", "FAIL", "RECHAZADO", "HELD"),
    ("tilted", "FAIL", "RECHAZADO", "HELD"),
    ("uncertain", "ERROR", "REVISION", "HELD"),
])
def test_visionline_8_step_simulated_cycle_end_to_end(
    tmp_path, fixture_id, expected_vl, expected_outcome, expected_packml
):
    recipe = leer_configuracion(RECIPE)
    bridge = VisionLineBridge(tmp_path)
    result = bridge.run_cycle(recipe, fixture_id=fixture_id, part_id=f"BOX-{fixture_id.upper()}")

    assert result["adapter_mode"] == "simulated"
    assert result["visionline"]["decision"] == expected_vl
    assert result["controller_outcome"] == expected_outcome
    assert result["packml_outcome"] == expected_packml
    assert result["twin_fidelity_passed"] is True
    assert result["evidence_png_b64"]
    assert len(result["visionline"]["image_sha256"]) == 64
    assert [s["step"] for s in result["steps"]] == [1, 2, 3, 4, 5, 6, 7, 8]

    status = bridge.status()
    assert status["optional_dependency"] is True
    assert len(status["recent_cycles"]) == 1
    assert status["recent_cycles"][0]["controller_outcome"] == expected_outcome


def test_visionline_decision_mapping_and_graceful_http_degradation(tmp_path):
    assert map_visionline_decision("PASS").decision == "accept"
    assert map_visionline_decision("FAIL").decision == "reject"
    assert map_visionline_decision("ERROR").decision == "review"

    # Unreachable optional VisionLineEdge HTTP server MUST default to safe hold (REVISION / HELD)!
    recipe = leer_configuracion(RECIPE)
    bridge = VisionLineBridge(tmp_path, visionline_url="http://127.0.0.1:1")
    fail_safe = bridge.run_cycle(recipe, fixture_id="correct", use_http=True)
    assert fail_safe["adapter_mode"] == "http_fail_safe"
    assert fail_safe["controller_outcome"] == "REVISION"
    assert fail_safe["packml_outcome"] == "HELD"
    assert fail_safe["fallback_note"]

    # Timeout simulated fixture also drives the cell safely into REVISION / HELD.
    timeout_res = bridge.run_cycle(recipe, fixture_id="timeout_fault")
    assert timeout_res["controller_outcome"] == "REVISION"
    assert timeout_res["packml_outcome"] == "HELD"
    assert timeout_res["twin_fidelity_passed"] is True

    # Explicit offline demo fallback works only when explicitly requested.
    explicit_fb = bridge.run_cycle(recipe, fixture_id="correct", use_http=True, fallback_to_sim=True)
    assert explicit_fb["adapter_mode"] == "simulated"
    assert explicit_fb["controller_outcome"] == "FINALIZADO"


def test_visionline_live_loopback_http_contract_pass_fail_and_500(tmp_path):
    """Test real HTTP integration against a loopback VisionLineEdge-compatible server."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received = []
    next_mode = {"mode": "PASS"}

    class FakeVisionLineHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length))
            received.append((self.path, payload))
            if next_mode["mode"] == "500":
                self.send_response(500)
                self.end_headers()
                return
            resp = json.dumps({
                "id": payload["id"],
                "part_id": payload["part_id"],
                "image_reference": payload["image"],
                "image_sha256": "a" * 64,
                "model_version": "visionline-live-test-1.0",
                "protocol": "http-v1",
                "threshold": 0.5,
                "score": 0.12 if next_mode["mode"] == "PASS" else 0.92,
                "decision": next_mode["mode"],
                "error": "" if next_mode["mode"] == "PASS" else "defect_detected",
                "inference_ms": 4.2,
                "delivery": {"status": "acknowledged", "attempts": 1, "duplicates": 0},
            }).encode("utf-8")
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    srv = HTTPServer(("127.0.0.1", 0), FakeVisionLineHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        recipe = leer_configuracion(RECIPE)
        bridge = VisionLineBridge(tmp_path, visionline_url=f"http://127.0.0.1:{srv.server_port}")

        next_mode["mode"] = "PASS"
        r_pass = bridge.run_cycle(recipe, fixture_id="correct", part_id="VL-LIVE-1", use_http=True)
        assert r_pass["adapter_mode"] == "http"
        assert r_pass["controller_outcome"] == "FINALIZADO"
        assert received[-1][0] == "/api/v1/inspections/"
        assert received[-1][1]["part_id"] == "VL-LIVE-1"

        next_mode["mode"] = "FAIL"
        r_fail = bridge.run_cycle(recipe, fixture_id="missing", part_id="VL-LIVE-2", use_http=True)
        assert r_fail["adapter_mode"] == "http"
        assert r_fail["controller_outcome"] == "RECHAZADO"

        next_mode["mode"] = "500"
        r_err = bridge.run_cycle(recipe, fixture_id="correct", part_id="VL-LIVE-3", use_http=True)
        assert r_err["adapter_mode"] == "http_fail_safe"
        assert r_err["controller_outcome"] == "REVISION"
        assert r_err["packml_outcome"] == "HELD"
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)


def test_live_opcua_mirror_and_probe_with_real_hmi_runtime(tmp_path):
    """Verify real loopback OpcUaMirror + asyncua Client probe against live runtime_snapshot."""
    import asyncio
    import socket
    from autopack.hmi import SistemaHMI
    from autopack.io_interface import probe_opcua_mirror, run_plc_io_sequence
    from autopack.ot import OpcUaMirror
    from autopack.runtime import runtime_snapshot

    plc = run_plc_io_sequence()
    assert plc["final_stage"] == "BRAZO_AVANCE"
    assert plc["physical_outputs_energized"] is False

    # Offline probe reports honest not_running status.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]
    offline = probe_opcua_mirror(f"opc.tcp://127.0.0.1:{unused_port}/autopack/", timeout=0.5)
    assert offline["reachable"] is False
    assert offline["status"] == "not_running"

    # Live OPC UA mirror publishes extended PackML + I/O nodes read back by real Client.
    async def run_live():
        with socket.socket() as res:
            res.bind(("127.0.0.1", 0))
            port = res.getsockname()[1]
        endpoint = f"opc.tcp://127.0.0.1:{port}/autopack/"
        system = SistemaHMI(tmp_path)
        mirror = OpcUaMirror(endpoint)
        await mirror.initialize()
        async with mirror.server:
            system.avanzar()
            await mirror.publish(runtime_snapshot(system))
            result = await asyncio.to_thread(probe_opcua_mirror, endpoint, timeout=3.0)
            assert result["reachable"] is True
            assert result["status"] == "verified_live_opcua"
            assert result["snapshot"]["PackMLState"] == "STOPPED"
            assert result["snapshot"]["ExecutionSource"] == "simulated"
        system.cerrar()

    asyncio.run(run_live())
