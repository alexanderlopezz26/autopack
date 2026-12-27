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

    # Unreachable optional VisionLineEdge HTTP server degrades cleanly without blocking AutoPack.
    recipe = leer_configuracion(RECIPE)
    bridge = VisionLineBridge(tmp_path, visionline_url="http://127.0.0.1:1")
    result = bridge.run_cycle(recipe, fixture_id="correct", use_http=True)
    assert result["adapter_mode"] == "simulated"
    assert result["fallback_note"]
    assert result["controller_outcome"] == "FINALIZADO"
