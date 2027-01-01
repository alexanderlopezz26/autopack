"""Digital Twin fidelity tests comparing logical state, motion, I/O, timing, faults, and recovery."""

import json
import subprocess
from pathlib import Path

import pytest

from autopack.diagnostics import Diagnostics, run_scenario
from autopack.hmi import SistemaHMI
from autopack.simulacion import leer_configuracion
from autopack.twin_fidelity import (
    check_envelope_and_collisions,
    compute_twin_kinematics,
    verify_pause_and_reset_fidelity,
    verify_trace_fidelity,
)

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "datos/simulacion_hmi.csv"


@pytest.mark.parametrize("scenario,expected_outcome,expected_code,expected_component", [
    ("normal", "FINALIZADO", None, None),
    ("entry_sensor_stuck_off", "FALLO", "stage_timeout", "IR1"),
    ("center_sensor_stuck_on", "FALLO", "unexpected_sensor_state", "IR2"),
    ("conveyor_blocked", "FALLO", "actuator_blocked", "MB"),
    ("slow_pressure", "FALLO", "stage_timeout", "SP"),
    ("communication_loss", "FALLO", "communication_loss", "input_link"),
    ("uncertain_vision", "REVISION", "inspection_review", "vision"),
])
def test_digital_twin_fidelity_across_all_diagnostic_scenarios(
    scenario, expected_outcome, expected_code, expected_component
):
    recipe = leer_configuracion(RECIPE)
    result = run_scenario(recipe, scenario)
    report = verify_trace_fidelity(
        result["events"],
        recipe,
        expected_outcome=expected_outcome,
        expected_fault_code=expected_code,
        expected_component=expected_component,
        alarm=result["alarm"],
    )
    assert report["passed"], f"Violations for {scenario}: {report['violations']}"
    assert report["checks_run"] >= 20
    assert report["kinematics_summary"]["final_safe_stopped"] is True
    if scenario == "normal":
        assert report["kinematics_summary"]["initial_box_x_mm"] <= 0.0
        assert report["kinematics_summary"]["final_box_x_mm"] == 1200.0
        assert report["kinematics_summary"]["max_lift_mm"] == 180.0
        assert report["kinematics_summary"]["max_wrap_rounds"] == recipe["vueltas"]
        assert report["kinematics_summary"]["final_packml_state"] == "COMPLETE"


def test_fidelity_verifier_catches_illegal_actuator_and_timing_violations():
    recipe = leer_configuracion(RECIPE)
    bad_trace = [
        {
            "sequence": 1,
            "seconds": 0.0,
            "stage": "ESPERA",
            "sensors": {"IR1": 3000, "IR2": 3000, "IR6": 3000, "IR7": 3000, "SP": 0},
            "actuators": {"MB": "ENCENDIDO", "ME": "ENCENDIDO", "AL": "DETENIDO",
                          "HN": "CALENTANDO", "S1": "CERRADO", "ST": "DETENIDO"},
            "rounds": 0,
        },
        {
            "sequence": 2,
            "seconds": 0.5,
            "stage": "FINALIZADO",
            "sensors": {"IR1": 3000, "IR2": 3000, "IR6": 3000, "IR7": 3000, "SP": 0},
            "actuators": {"MB": "ENCENDIDO", "ME": "DETENIDO", "AL": "DETENIDO",
                          "HN": "DETENIDO", "S1": "RETENIDO", "ST": "DETENIDO"},
            "rounds": 0,
        },
    ]
    report = verify_trace_fidelity(bad_trace, recipe)
    assert not report["passed"]
    checks = {v["check"] for v in report["violations"]}
    assert "actuator_stage_binding" in checks
    assert "grip_interlock" in checks
    assert "thermal_interlock" in checks
    assert "terminal_safe_stop" in checks
    assert "illegal_transition" in checks


def test_fidelity_verifies_3_step_recovery_sequence(tmp_path):
    store = Diagnostics(tmp_path, RECIPE)
    from uuid import uuid4

    cid = str(uuid4())
    store.start({"id": cid, "scenario": "conveyor_blocked"})
    store.recover({"id": cid, "action": "acknowledge"})
    store.recover({"id": cid, "action": "clear"})
    recovered = store.recover({"id": cid, "action": "reset"})
    report = verify_trace_fidelity(
        recovered["events"],
        leer_configuracion(RECIPE),
        expected_outcome="FALLO",
        expected_fault_code="actuator_blocked",
        expected_component="MB",
        alarm=recovered["alarm"],
        recovery_log=recovered["recovery_log"],
    )
    assert report["passed"], report["violations"]

    # Out-of-order recovery must fail fidelity audit.
    bad_recovery = verify_trace_fidelity(
        recovered["events"],
        leer_configuracion(RECIPE),
        recovery_log=[{"action": "reset", "at": "2026-12-27T00:00:00+00:00"}],
    )
    assert not bad_recovery["passed"]
    assert any(v["check"] == "recovery_order" for v in bad_recovery["violations"])


def test_digital_twin_3d_js_matches_live_hmi_state_contract(tmp_path):
    """Verify hmi/digital-twin-3d.js maps real SistemaHMI.estado() payloads 1:1."""
    clock = [0.0]
    system = SistemaHMI(tmp_path, reloj=lambda: clock[0])
    try:
        system.entradas({
            "cliente": "twin-test",
            "version": system.version,
            "ir": {"IR1": False, "IR2": False, "IR6": False, "IR7": False},
            "presion": 0,
            "etiqueta": "azul",
        })
        system.iniciar("twin-test")
        clock[0] = 0.2
        system.entradas({
            "cliente": "twin-test",
            "version": system.version,
            "ir": {"IR1": True, "IR2": False, "IR6": False, "IR7": False},
            "presion": 0,
            "etiqueta": "azul",
        })
        centered_state = system.estado()
        assert centered_state["etapa"] == "CENTRADO"
        assert centered_state["actuadores"]["MB"]["estado"] == "ENCENDIDO"

        kin_py = compute_twin_kinematics(centered_state, umbral_presion=centered_state["umbral"],
                                         objetivo_vueltas=centered_state["objetivo"])
        assert kin_py["conveyor_running"] is True
        assert kin_py["esp32_gpio"]["GPIO13_MB"] == "LOW"
        assert kin_py["esp32_gpio"]["GPIO33_IR1"] == "LOW"

        # Verify JS digital-twin-3d.js maps the exact same live payload identically.
        payload_json = json.dumps(centered_state)
        node_script = (
            "const fs=require('fs'), vm=require('vm');"
            "const noop=()=>{};"
            "const fakeCanvas={getContext:()=>({clearRect:noop,fillRect:noop,beginPath:noop,moveTo:noop,"
            "lineTo:noop,closePath:noop,fill:noop,stroke:noop,save:noop,restore:noop,scale:noop,arc:noop,"
            "createLinearGradient:()=>({addColorStop:noop}),setLineDash:noop}),"
            "addEventListener:noop,getBoundingClientRect:()=>({width:600,height:390})};"
            "const ctx={window:{devicePixelRatio:1,requestAnimationFrame:noop},performance:{now:()=>0},"
            "Math,Number,String,Boolean,Set,Map,Object,Array,"
            "document:{getElementById:id=>id==='twin-3d-canvas'?fakeCanvas:null,"
            "querySelectorAll:()=>[],addEventListener:noop,documentElement:{dataset:{theme:'dark'}}}};"
            "vm.runInNewContext(fs.readFileSync('hmi/digital-twin-3d.js','utf8'), ctx);"
            f"const mapped = ctx.window.AutoPackTwin3D.mapLiveControllerState({payload_json});"
            "console.log(JSON.stringify(mapped));"
        )
        proc = subprocess.run(["node", "-e", node_script], cwd=ROOT, capture_output=True, text=True, check=True)
        mapped = json.loads(proc.stdout)
        assert mapped["etapa"] == "CENTRADO"
        assert mapped["mbOn"] is True
        assert mapped["meOn"] is False
        assert mapped["tag"] == "azul"
        assert mapped["pins"]["MB"]["active"] is True
        assert mapped["pins"]["IR1"]["active"] is True
        assert mapped["pins"]["IR2"]["active"] is False
        assert mapped["kinematics"]["interlocksOk"] is True
        assert mapped["kinematics"]["collisionAlert"] is False
    finally:
        system.cerrar()


def test_mechanical_collision_and_envelope_limits_detection():
    unsafe_kin = {
        "box_x_mm": 1500.0,
        "lift_mm": 180.0,
        "arm_steps": 512,
        "arm_angle_deg": 90.0,
        "servo_deg": 0,
        "sp_adc": 950,
        "conveyor_running": True,
        "turntable_running": True,
        "lift_command": "RETRAYENDO",
        "heater_active": True,
    }
    issues = check_envelope_and_collisions(unsafe_kin, {"IR1": 5000})
    codes = {i["check"] for i in issues}
    assert "physical_envelope_limit" in codes
    assert "sensor_scale_limit" in codes
    assert "collision_conveyor_lift" in codes
    assert "collision_turntable_arm" in codes
    assert "collision_lift_retract" in codes
    assert "collision_thermal_clamp" in codes


@pytest.mark.parametrize("pause_stage", ["CENTRADO", "PRESION", "GIRO", "CORTE"])
def test_pause_zero_ghost_motion_and_clean_reset_fidelity(pause_stage):
    recipe = leer_configuracion(RECIPE)
    res = verify_pause_and_reset_fidelity(recipe, pause_stage=pause_stage)
    assert res["passed"] is True, res
    assert res["zero_ghost_motion"] is True
    assert res["clean_reset_pose"] is True
    assert res["restart_fidelity_passed"] is True
