"""Digital Twin kinematic projection and control-model fidelity verifier.

Compares logical FSM states, simulated mechanical motion, sensor inputs,
actuator commands, dwell/timeout timings, events, faults, and 3-step recovery
sequences against the AutoPack control specification so every twin animation
and transition is provably bound to the controller.
"""

from __future__ import annotations

from typing import Any

from autopack.packml import is_legal_transition, map_state

IR_THRESHOLD = 400
SAFE_STOP_ACTUATOR_STATES = {"DETENIDO", "RETENIDO"}

# Verified physical scale and mechanical envelope limits of the AutoPack cell.
CELL_ENVELOPE_LIMITS: dict[str, tuple[float, float]] = {
    "box_x_mm": (-100.0, 1200.0),
    "lift_mm": (0.0, 180.0),
    "arm_steps": (0.0, 512.0),
    "arm_angle_deg": (0.0, 90.0),
    "servo_deg": (0.0, 47.0),
    "sp_adc": (0.0, 4095.0),
    "ir_adc": (0.0, 4095.0),
}

# Minimum dwell durations enforced by Controlador.paso (seconds).
EXPECTED_STAGE_DWELLS: dict[str, float] = {
    "BRAZO_AVANCE": 1.0,
    "ESPERA_FILM": 2.0,
    "SOLTAR": 0.1,
    "BRAZO_RETORNO": 1.0,
    "ESPERA_GIRO": 1.0,
    "SUJETAR_FILM": 0.5,
    "CORTE": 2.0,
    "ESPERA_BAJADA": 1.0,
    "ESPERA_SALIDA": 0.5,
}

# Stages where the box is elevated and clamped by SP >= umbral.
ELEVATED_STAGES = {
    "BRAZO_AVANCE",
    "ESPERA_FILM",
    "SOLTAR",
    "BRAZO_RETORNO",
    "ESPERA_GIRO",
    "GIRO",
    "SUJETAR_FILM",
    "CORTE",
    "ESPERA_BAJADA",
}

TERMINAL_OUTCOMES = {"FINALIZADO", "FALLO", "RECHAZADO", "REVISION", "DETENIDO", "EMERGENCIA"}


def _ir_detected(sensors: dict[str, Any], name: str) -> bool:
    raw = sensors.get(name)
    if isinstance(raw, dict):
        return bool(raw.get("detecta"))
    if isinstance(raw, (int, float)):
        return raw < IR_THRESHOLD
    return False


def _sp_value(sensors: dict[str, Any]) -> int:
    raw = sensors.get("SP", 0)
    if isinstance(raw, dict):
        return int(raw.get("valor", 0))
    return int(raw or 0)


def _actuator_state(actuators: dict[str, Any], name: str) -> str:
    raw = actuators.get(name, "DETENIDO")
    if isinstance(raw, dict):
        return str(raw.get("estado", "DETENIDO"))
    return str(raw)


def compute_twin_kinematics(
    snapshot: dict[str, Any],
    *,
    umbral_presion: int = 900,
    objetivo_vueltas: int = 5,
) -> dict[str, Any]:
    """Derive deterministic physical twin kinematics strictly from a controller snapshot."""
    stage = str(snapshot.get("stage") or snapshot.get("etapa") or "APAGADO")
    sensors = snapshot.get("sensors") or snapshot.get("sensores") or {}
    actuators = snapshot.get("actuators") or snapshot.get("actuadores") or {}
    rounds = int(snapshot.get("rounds") if "rounds" in snapshot else snapshot.get("vueltas", 0))
    target = max(1, int(objetivo_vueltas))

    ir1 = _ir_detected(sensors, "IR1")
    ir2 = _ir_detected(sensors, "IR2")
    ir6 = _ir_detected(sensors, "IR6")
    ir7 = _ir_detected(sensors, "IR7")
    sp_adc = _sp_value(sensors)
    sp_clamped = sp_adc >= umbral_presion

    mb = _actuator_state(actuators, "MB")
    me = _actuator_state(actuators, "ME")
    al = _actuator_state(actuators, "AL")
    hn = _actuator_state(actuators, "HN")
    s1 = _actuator_state(actuators, "S1")
    st = _actuator_state(actuators, "ST")

    # Longitudinal box position along the 1200 mm cell (0=entry IR1, 600=center IR2, 1200=exit IR6).
    if stage in ("APAGADO", "ESPERA", "ESPERA_VISION"):
        box_x_mm = 0.0 if ir1 else -100.0
    elif stage == "CENTRADO":
        box_x_mm = 600.0 if ir2 else 300.0
    elif stage in ("CLASIFICAR", "RECHAZADO", "REVISION", "PRESION", "BAJADA", "ESPERA_SALIDA") or stage in ELEVATED_STAGES:
        box_x_mm = 600.0
    elif stage == "SALIDA":
        box_x_mm = 1200.0 if ir6 else 900.0
    elif stage in ("FINALIZADO", "ESPERA_RETIRO"):
        box_x_mm = 1200.0
    else:
        # Fault/Emergency preserves last observed sensor zone.
        box_x_mm = 1200.0 if ir6 else (600.0 if (ir2 or sp_clamped) else (0.0 if ir1 else -100.0))

    # Vertical lift height (0 mm on belt, 180 mm elevated under pressure plate).
    if stage in ELEVATED_STAGES:
        lift_mm = 180.0
    elif stage == "PRESION":
        lift_mm = 180.0 if sp_clamped else 90.0
    elif stage == "BAJADA":
        lift_mm = 0.0 if ir2 else 90.0
    else:
        lift_mm = 0.0

    # Arm stepper position (0 or 512 steps) and servo clamp angle (0° open, 47° closed).
    arm_steps = snapshot.get("stepper")
    if arm_steps is None:
        arm_steps = 512 if stage in ("BRAZO_AVANCE", "ESPERA_FILM", "SOLTAR") else 0
    servo_deg = snapshot.get("servo")
    if servo_deg is None:
        servo_deg = 0 if s1 == "ABIERTO" or stage in ("SOLTAR", "BRAZO_RETORNO", "ESPERA_GIRO", "GIRO") else 47

    packml = map_state(stage)

    return {
        "stage": stage,
        "packml_state": packml["packml_state"],
        "sequence_step": packml["sequence_step"],
        "box_x_mm": round(float(box_x_mm), 1),
        "lift_mm": round(float(lift_mm), 1),
        "arm_steps": int(arm_steps),
        "arm_angle_deg": round(90.0 * int(arm_steps) / 512.0, 1),
        "servo_deg": int(servo_deg),
        "conveyor_running": mb == "ENCENDIDO",
        "turntable_running": me == "ENCENDIDO",
        "lift_command": al,
        "heater_active": hn == "CALENTANDO",
        "wrap_rounds": rounds,
        "wrap_progress": round(min(1.0, rounds / target), 3),
        "sensors_active": {"IR1": ir1, "IR2": ir2, "IR6": ir6, "IR7": ir7, "SP": sp_clamped},
        "sp_adc": sp_adc,
        "esp32_gpio": {
            "GPIO33_IR1": "LOW" if ir1 else "HIGH",
            "GPIO32_IR2": "LOW" if ir2 else "HIGH",
            "GPIO36_IR7": "LOW" if ir7 else "HIGH",
            "GPIO39_SP": sp_adc,
            "GPIO34_IR6": "LOW" if ir6 else "HIGH",
            "GPIO13_MB": "LOW" if mb == "ENCENDIDO" else "HIGH",
            "GPIO25_26_ME": "FWD" if me == "ENCENDIDO" else "STOP",
            "GPIO16_17_AL": al,
            "GPIO14_HN": "HIGH" if hn == "CALENTANDO" else "LOW",
            "GPIO27_S1": f"{int(servo_deg)}deg",
            "GPIO23_21_22_19_ST": f"{int(arm_steps)}steps/{st}",
        },
    }


def check_envelope_and_collisions(
    kin: dict[str, Any],
    sensors: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Check physical scale bounds and mechanical collision invariants for one twin state."""
    issues: list[dict[str, str]] = []
    for key in ("box_x_mm", "lift_mm", "arm_steps", "arm_angle_deg", "servo_deg", "sp_adc"):
        lo, hi = CELL_ENVELOPE_LIMITS[key]
        val = float(kin.get(key, 0.0))
        if not (lo <= val <= hi):
            issues.append({
                "check": "physical_envelope_limit",
                "detail": f"{key}={val} fuera de rango mecánico [{lo}, {hi}].",
            })
    if sensors:
        for ir_name in ("IR1", "IR2", "IR6", "IR7"):
            raw = sensors.get(ir_name)
            val = raw.get("valor") if isinstance(raw, dict) else raw
            if isinstance(val, (int, float)):
                lo, hi = CELL_ENVELOPE_LIMITS["ir_adc"]
                if not (lo <= val <= hi):
                    issues.append({
                        "check": "sensor_scale_limit",
                        "detail": f"{ir_name}={val} fuera de rango ADC [0, 4095].",
                    })

    # Collision 1: Conveyor belt cannot move while the box is lifted off the belt.
    if kin["conveyor_running"] and kin["lift_mm"] > 0.0:
        issues.append({
            "check": "collision_conveyor_lift",
            "detail": f"Colisión potencial: MB encendido con elevador en {kin['lift_mm']} mm.",
        })
    # Collision 2: Turntable cannot spin while film delivery arm is extended into the wrap zone.
    if kin["turntable_running"] and kin["arm_steps"] > 0:
        issues.append({
            "check": "collision_turntable_arm",
            "detail": f"Colisión potencial: ME girando con brazo ST extendido ({kin['arm_steps']} pasos).",
        })
    # Collision 3: Lift cannot retract while arm is extended, turntable is moving, or heater is hot.
    if kin["lift_command"] == "RETRAYENDO" and (kin["arm_steps"] > 0 or kin["turntable_running"] or kin["heater_active"]):
        issues.append({
            "check": "collision_lift_retract",
            "detail": "Colisión potencial: AL retrayendo con ST extendido, ME girando o HN caliente.",
        })
    # Collision 4: Hot-wire cutter requires film clamped (47 deg) and zero belt/turntable motion.
    if kin["heater_active"] and (kin["servo_deg"] < 47 or kin["turntable_running"] or kin["conveyor_running"]):
        issues.append({
            "check": "collision_thermal_clamp",
            "detail": f"Interbloqueo térmico: HN activo con S1={kin['servo_deg']}° o ejes en movimiento.",
        })
    return issues


def verify_trace_fidelity(
    events: list[dict[str, Any]],
    recipe: dict[str, Any],
    *,
    expected_outcome: str | None = None,
    expected_fault_code: str | None = None,
    expected_component: str | None = None,
    alarm: dict[str, Any] | None = None,
    recovery_log: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit a complete simulated trace against all Digital Twin fidelity invariants."""
    violations: list[dict[str, Any]] = []
    checks_run = 0
    umbral = int(recipe.get("umbral_presion", 900))
    objetivo = int(recipe.get("vueltas", 5))

    def fail(check: str, detail: str, *, sequence: int | None = None, stage: str | None = None) -> None:
        violations.append({"check": check, "detail": detail, "sequence": sequence, "stage": stage})

    checks_run += 1
    if not events:
        fail("non_empty_trace", "La traza del gemelo digital está vacía.")
        return {
            "passed": False,
            "checks_run": checks_run,
            "violations": violations,
            "stage_transitions": [],
            "kinematics_summary": {},
            "timing_summary": {},
        }

    transitions: list[dict[str, Any]] = []
    stage_entry_time: dict[str, float] = {events[0]["stage"]: float(events[0]["seconds"])}
    prev_event: dict[str, Any] | None = None
    prev_rounds = 0
    kinematics_samples: list[dict[str, Any]] = []
    step_deltas: list[float] = []
    collision_violations = 0
    envelope_violations = 0

    for idx, event in enumerate(events):
        seq = int(event.get("sequence", idx + 1))
        sec = float(event["seconds"])
        stage = str(event["stage"])
        sensors = event["sensors"]
        actuators = event["actuators"]
        rounds = int(event.get("rounds", 0))
        kin = compute_twin_kinematics(event, umbral_presion=umbral, objetivo_vueltas=objetivo)
        kinematics_samples.append(kin)

        # 0. Physical scale bounds & mechanical collision invariants.
        checks_run += 4
        for issue in check_envelope_and_collisions(kin, sensors):
            fail(issue["check"], issue["detail"], sequence=seq, stage=stage)
            if issue["check"].startswith("collision_"):
                collision_violations += 1
            else:
                envelope_violations += 1

        # 1. Monotonic sequence & timestamps.
        checks_run += 1
        if seq != idx + 1:
            fail("sequence_order", f"Secuencia esperada {idx + 1}, observada {seq}.", sequence=seq, stage=stage)
        if prev_event is not None:
            checks_run += 1
            dt_step = round(sec - float(prev_event["seconds"]), 6)
            if dt_step < -1e-9:
                fail("monotonic_time", f"Tiempo retrocedió de {prev_event['seconds']} a {sec}.", sequence=seq, stage=stage)
            else:
                step_deltas.append(dt_step)

        # 2. Monotonic wrap count.
        checks_run += 1
        if rounds < prev_rounds:
            fail("monotonic_rounds", f"Vueltas disminuyeron de {prev_rounds} a {rounds}.", sequence=seq, stage=stage)
        prev_rounds = rounds

        # 3. Actuator <-> Logical Stage safety and control bindings.
        mb = _actuator_state(actuators, "MB")
        me = _actuator_state(actuators, "ME")
        al = _actuator_state(actuators, "AL")
        hn = _actuator_state(actuators, "HN")

        checks_run += 1
        if mb == "ENCENDIDO" and stage not in ("CENTRADO", "SALIDA"):
            fail("actuator_stage_binding", f"MB encendido ilegalmente en etapa {stage}.", sequence=seq, stage=stage)

        checks_run += 1
        if me == "ENCENDIDO" and stage != "GIRO":
            fail("actuator_stage_binding", f"ME encendido ilegalmente en etapa {stage}.", sequence=seq, stage=stage)

        checks_run += 1
        if me == "ENCENDIDO" and _sp_value(sensors) < umbral:
            fail("grip_interlock", f"ME encendido con SP={_sp_value(sensors)} < umbral={umbral}.", sequence=seq, stage=stage)

        checks_run += 1
        if hn == "CALENTANDO" and stage != "CORTE":
            fail("heater_stage_binding", f"HN calentando ilegalmente en etapa {stage}.", sequence=seq, stage=stage)

        checks_run += 1
        if hn == "CALENTANDO" and (me == "ENCENDIDO" or mb == "ENCENDIDO"):
            fail("thermal_interlock", "HN activo simultáneamente con movimiento de ME o MB.", sequence=seq, stage=stage)

        checks_run += 1
        if al == "EXTENDIENDO" and stage != "PRESION":
            fail("lift_stage_binding", f"AL extendiendo ilegalmente en etapa {stage}.", sequence=seq, stage=stage)
        if al == "RETRAYENDO" and stage != "BAJADA":
            fail("lift_stage_binding", f"AL retrayendo ilegalmente en etapa {stage}.", sequence=seq, stage=stage)

        # 4. Terminal state safe-stop invariant.
        if stage in TERMINAL_OUTCOMES:
            checks_run += 1
            unsafe = {k: _actuator_state(actuators, k) for k in actuators if _actuator_state(actuators, k) not in SAFE_STOP_ACTUATOR_STATES}
            if unsafe:
                fail("terminal_safe_stop", f"Actuadores activos en estado terminal {stage}: {unsafe}.", sequence=seq, stage=stage)

        # 5. Transition legality, sensor causality, and dwell timing.
        if prev_event is not None and stage != prev_event["stage"]:
            prev_stage = str(prev_event["stage"])
            entered_at = stage_entry_time.get(prev_stage, float(prev_event["seconds"]))
            dwell_observed = round(sec - entered_at, 4)

            checks_run += 1
            if not is_legal_transition(prev_stage, stage):
                fail("illegal_transition", f"Transición no permitida: {prev_stage} -> {stage}.", sequence=seq, stage=stage)

            # Check sensor-gated transitions.
            checks_run += 1
            if prev_stage == "ESPERA" and stage == "CENTRADO" and not _ir_detected(sensors, "IR1"):
                fail("sensor_causality", "Transición ESPERA -> CENTRADO sin detección de IR1.", sequence=seq, stage=stage)
            elif prev_stage == "CENTRADO" and stage == "CLASIFICAR" and not _ir_detected(sensors, "IR2"):
                fail("sensor_causality", "Transición CENTRADO -> CLASIFICAR sin detección de IR2.", sequence=seq, stage=stage)
            elif prev_stage == "PRESION" and stage == "BRAZO_AVANCE" and _sp_value(sensors) < umbral:
                fail("sensor_causality", f"Transición PRESION -> BRAZO_AVANCE con SP={_sp_value(sensors)} < {umbral}.", sequence=seq, stage=stage)
            elif prev_stage == "ESPERA_BAJADA" and stage == "BAJADA" and _ir_detected(sensors, "IR2"):
                fail("sensor_causality", "Transición ESPERA_BAJADA -> BAJADA con IR2 todavía activo.", sequence=seq, stage=stage)
            elif prev_stage == "BAJADA" and stage == "ESPERA_SALIDA" and not _ir_detected(sensors, "IR2"):
                fail("sensor_causality", "Transición BAJADA -> ESPERA_SALIDA sin confirmación de IR2.", sequence=seq, stage=stage)
            elif prev_stage == "ESPERA_SALIDA" and stage == "SALIDA" and _ir_detected(sensors, "IR6"):
                fail("sensor_causality", "Transición ESPERA_SALIDA -> SALIDA con IR6 ocupado.", sequence=seq, stage=stage)
            elif prev_stage == "SALIDA" and stage == "FINALIZADO" and not _ir_detected(sensors, "IR6"):
                fail("sensor_causality", "Transición SALIDA -> FINALIZADO sin detección de IR6.", sequence=seq, stage=stage)

            # Check minimum dwell duration on normal timed transitions.
            if prev_stage in EXPECTED_STAGE_DWELLS and stage not in ("FALLO", "EMERGENCIA"):
                checks_run += 1
                required = EXPECTED_STAGE_DWELLS[prev_stage]
                if dwell_observed + 1e-6 < required:
                    fail(
                        "dwell_timing",
                        f"Etapa {prev_stage} duró {dwell_observed}s, menor al mínimo {required}s.",
                        sequence=seq,
                        stage=stage,
                    )

            transitions.append({
                "sequence": seq,
                "at_seconds": sec,
                "from_stage": prev_stage,
                "to_stage": stage,
                "dwell_seconds": dwell_observed,
                "packml_to": map_state(stage)["packml_state"],
            })
            stage_entry_time[stage] = sec

        prev_event = event

    # 6. Final outcome & fault alignment.
    final_stage = str(events[-1]["stage"])
    if expected_outcome is not None:
        checks_run += 1
        if final_stage != expected_outcome:
            fail("expected_outcome", f"Resultado esperado {expected_outcome}, observado {final_stage}.", stage=final_stage)

    if expected_fault_code is not None:
        checks_run += 1
        if not alarm or alarm.get("code") != expected_fault_code:
            fail("expected_fault_code", f"Código de alarma esperado {expected_fault_code}, observado {alarm}.", stage=final_stage)

    if expected_component is not None:
        checks_run += 1
        if not alarm or alarm.get("component") != expected_component:
            fail("expected_component", f"Componente de alarma esperado {expected_component}, observado {alarm}.", stage=final_stage)

    # 7. Recovery sequence audit when provided.
    if recovery_log is not None:
        checks_run += 1
        observed_actions = [entry.get("action") for entry in recovery_log]
        valid_prefixes = [[], ["acknowledge"], ["acknowledge", "clear"], ["acknowledge", "clear", "reset"]]
        if observed_actions not in valid_prefixes:
            fail("recovery_order", f"Secuencia de recuperación inválida: {observed_actions}.")

    return {
        "passed": len(violations) == 0,
        "checks_run": checks_run,
        "violations": violations,
        "stage_transitions": transitions,
        "kinematics_summary": {
            "initial_box_x_mm": kinematics_samples[0]["box_x_mm"],
            "final_box_x_mm": kinematics_samples[-1]["box_x_mm"],
            "max_lift_mm": max(item["lift_mm"] for item in kinematics_samples),
            "max_arm_steps": max(item["arm_steps"] for item in kinematics_samples),
            "max_wrap_rounds": max(item["wrap_rounds"] for item in kinematics_samples),
            "final_packml_state": kinematics_samples[-1]["packml_state"],
            "final_safe_stopped": not (
                kinematics_samples[-1]["conveyor_running"]
                or kinematics_samples[-1]["turntable_running"]
                or kinematics_samples[-1]["heater_active"]
            ),
            "collision_violations": collision_violations,
            "envelope_violations": envelope_violations,
        },
        "timing_summary": {
            "total_seconds": float(events[-1]["seconds"]),
            "transition_count": len(transitions),
            "snapshots_verified": len(events),
            "max_step_delta_s": round(max(step_deltas), 4) if step_deltas else 0.0,
            "mean_step_delta_s": round(sum(step_deltas) / len(step_deltas), 4) if step_deltas else 0.0,
        },
    }


def verify_pause_and_reset_fidelity(recipe: dict[str, Any], *, pause_stage: str = "GIRO") -> dict[str, Any]:
    """Verify mid-cycle pause/stop freeze (zero ghost motion), clean reset, and repeatable restart."""
    from autopack.controlador import Controlador
    from autopack.diagnostics import DiagnosticTrace
    from autopack.objetos import crear_dispositivos
    from autopack.simulacion import SimulacionCSV
    from autopack.vision import VisionSimulada

    trace = DiagnosticTrace()
    sensors, actuators = crear_dispositivos()
    controller = Controlador(sensors, actuators, VisionSimulada(), trace)
    sim = SimulacionCSV(recipe)
    sim.configurar(controller)

    stopped_at = None
    for sample in sim.muestras(controller):
        if controller.estado == pause_stage:
            sample["emergencia"] = "1"
            stopped_at = sample["tiempo"]
        controller.actualizar(sample)
        if stopped_at is not None:
            # Feed 3 extra post-stop ticks to prove zero ghost motion after terminal stop.
            frozen_snapshot = {
                "stage": controller.estado,
                "actuators": {k: a.estado for k, a in controller.actuadores.items()},
                "rounds": controller.vueltas,
            }
            for extra in range(1, 4):
                ghost_sample = dict(sample)
                ghost_sample["tiempo"] = round(stopped_at + extra * 0.05, 4)
                ghost_sample["emergencia"] = "0"
                ghost_sample["IR7"] = 100
                controller.actualizar(ghost_sample)
            after_ghost = {
                "stage": controller.estado,
                "actuators": {k: a.estado for k, a in controller.actuadores.items()},
                "rounds": controller.vueltas,
            }
            zero_ghost_motion = frozen_snapshot == after_ghost
            break
    else:
        zero_ghost_motion = False

    pause_report = verify_trace_fidelity(trace.events, recipe, expected_outcome="FALLO")

    # Reset onto fresh controller/devices and confirm clean initial pose & normal restart.
    reset_sensors, reset_actuators = crear_dispositivos()
    reset_trace = DiagnosticTrace()
    reset_ctrl = Controlador(reset_sensors, reset_actuators, VisionSimulada(), reset_trace)
    initial_kin = compute_twin_kinematics({
        "stage": reset_ctrl.estado,
        "sensors": {k: s.leer() for k, s in reset_sensors.items()},
        "actuators": {k: a.estado for k, a in reset_actuators.items()},
        "servo": reset_ctrl.actuadores["S1"].angulo,
        "stepper": reset_ctrl.actuadores["ST"].posicion,
        "rounds": reset_ctrl.vueltas,
    })
    clean_reset = (
        initial_kin["box_x_mm"] == -100.0
        and initial_kin["lift_mm"] == 0.0
        and initial_kin["arm_steps"] == 0
        and initial_kin["servo_deg"] == 47
        and initial_kin["wrap_rounds"] == 0
    )

    restart_sim = SimulacionCSV(recipe)
    restart_sim.configurar(reset_ctrl)
    for sample in restart_sim.muestras(reset_ctrl):
        reset_ctrl.actualizar(sample)
    restart_report = verify_trace_fidelity(reset_trace.events, recipe, expected_outcome="FINALIZADO")

    return {
        "pause_stage": pause_stage,
        "stopped_at_seconds": stopped_at,
        "zero_ghost_motion": zero_ghost_motion,
        "pause_fidelity_passed": pause_report["passed"],
        "clean_reset_pose": clean_reset,
        "restart_fidelity_passed": restart_report["passed"],
        "passed": bool(zero_ghost_motion and pause_report["passed"] and clean_reset and restart_report["passed"]),
    }
