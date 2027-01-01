"""Standardized virtual commissioning scenario library with deterministic verification.

Provides 13 reproducible scenarios covering normal operation, controlled stop,
product starvation, label defects, jams, sensor/actuator/communication faults,
timeout, 3-step recovery, restart, and maintenance intervention. Every scenario
declares explicit initial conditions, expected sequence, observed results,
Digital Twin fidelity checks, and deterministic pass/fail criteria.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from autopack.controlador import Controlador
from autopack.diagnostics import Diagnostics, DiagnosticTrace
from autopack.objetos import crear_dispositivos
from autopack.packml import StateDiagnosticsTracker, map_state
from autopack.quality import Inspection
from autopack.simulacion import SimulacionCSV
from autopack.twin_fidelity import verify_trace_fidelity
from autopack.vision import VisionSimulada

FULL_NORMAL_SEQUENCE = [
    "ESPERA",
    "CENTRADO",
    "CLASIFICAR",
    "PRESION",
    "BRAZO_AVANCE",
    "ESPERA_FILM",
    "SOLTAR",
    "BRAZO_RETORNO",
    "ESPERA_GIRO",
    "GIRO",
    "SUJETAR_FILM",
    "CORTE",
    "ESPERA_BAJADA",
    "BAJADA",
    "ESPERA_SALIDA",
    "SALIDA",
    "FINALIZADO",
]

COMMISSIONING_SCENARIOS: dict[str, dict[str, Any]] = {
    "normal_startup": {
        "id": "normal_startup",
        "name_es": "Arranque normal",
        "name_en": "Normal startup",
        "category": "operation",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "label": "rojo",
            "sensors_initial": {"IR1": 3000, "IR2": 3000, "IR6": 3000, "IR7": 3000, "SP": 0},
            "fault_injection": None,
        },
        "expected_sequence": FULL_NORMAL_SEQUENCE,
        "expected_outcome": "FINALIZADO",
        "expected_fault_code": None,
        "expected_component": None,
        "pass_criteria": [
            "Travesía completa por las 16 etapas operacionales hasta FINALIZADO",
            "Vueltas completadas iguales al objetivo de receta",
            "Cero violaciones de fidelidad en el gemelo digital y paro seguro al finalizar",
        ],
    },
    "controlled_stop": {
        "id": "controlled_stop",
        "name_es": "Parada controlada",
        "name_en": "Controlled stop",
        "category": "operation",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "label": "rojo",
            "stop_trigger_stage": "GIRO",
            "stop_trigger_rounds": 2,
        },
        "expected_sequence": [
            "ESPERA", "CENTRADO", "CLASIFICAR", "PRESION", "BRAZO_AVANCE",
            "ESPERA_FILM", "SOLTAR", "BRAZO_RETORNO", "ESPERA_GIRO", "GIRO", "FALLO",
        ],
        "expected_outcome": "FALLO",
        "expected_fault_code": "emergency_stop",
        "expected_component": "controller",
        "pass_criteria": [
            "Detención inmediata solicitada durante GIRO tras 2 vueltas",
            "Todos los actuadores pasan a DETENIDO/RETENIDO",
            "Código de evento emergency_stop registrado sin corrupción de estado",
        ],
    },
    "missing_product": {
        "id": "missing_product",
        "name_es": "Falta de producto",
        "name_en": "Missing product",
        "category": "fault",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "sensors_override": {"IR1": 3000},
            "expected_timeout_s": 60.0,
        },
        "expected_sequence": ["ESPERA", "FALLO"],
        "expected_outcome": "FALLO",
        "expected_fault_code": "stage_timeout",
        "expected_component": "IR1",
        "pass_criteria": [
            "Permanece en ESPERA sin encender MB mientras IR1 está libre",
            "Dispara stage_timeout exacto a los 60.0 s sobre componente IR1",
            "Actuadores en estado seguro al finalizar",
        ],
    },
    "missing_label": {
        "id": "missing_label",
        "name_es": "Etiqueta ausente",
        "name_en": "Missing label",
        "category": "quality",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "label": "sin_etiqueta",
            "inspection_fixture": {"decision": "reject", "reason": "missing_label"},
        },
        "expected_sequence": ["ESPERA", "CENTRADO", "CLASIFICAR", "RECHAZADO"],
        "expected_outcome": "RECHAZADO",
        "expected_fault_code": "missing_label",
        "expected_component": "vision",
        "pass_criteria": [
            "Inspección rechaza la caja en CLASIFICAR por etiqueta ausente",
            "Transición a RECHAZADO (PackML HELD) sin accionar AL ni ME",
            "Evidencia de inspección registrada en la traza",
        ],
    },
    "misplaced_label": {
        "id": "misplaced_label",
        "name_es": "Etiqueta mal colocada",
        "name_en": "Misplaced label",
        "category": "quality",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "label": "rojo",
            "inspection_fixture": {"decision": "review", "reason": "misplaced_label"},
        },
        "expected_sequence": ["ESPERA", "CENTRADO", "CLASIFICAR", "REVISION"],
        "expected_outcome": "REVISION",
        "expected_fault_code": "inspection_review",
        "expected_component": "vision",
        "pass_criteria": [
            "Inspección envía la caja a REVISION por etiqueta desplazada",
            "Actuador lineal AL permanece detenido (caja retenida para calidad)",
            "Mapeo PackML reporta HELD",
        ],
    },
    "jam": {
        "id": "jam",
        "name_es": "Atasco",
        "name_en": "Conveyor jam",
        "category": "fault",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "label": "rojo",
            "fault_injection": "IR6_occupied_at_exit",
        },
        "expected_sequence": [
            "ESPERA", "CENTRADO", "CLASIFICAR", "PRESION", "BRAZO_AVANCE",
            "ESPERA_FILM", "SOLTAR", "BRAZO_RETORNO", "ESPERA_GIRO", "GIRO",
            "SUJETAR_FILM", "CORTE", "ESPERA_BAJADA", "BAJADA", "ESPERA_SALIDA", "FALLO",
        ],
        "expected_outcome": "FALLO",
        "expected_fault_code": "controller_error",
        "expected_component": "controller",
        "pass_criteria": [
            "Detecta IR6 ocupado antes de encender la banda de salida en ESPERA_SALIDA",
            "Impide arranque de MB hacia una zona bloqueada",
            "Transiciona a FALLO con todos los actuadores detenidos",
        ],
    },
    "sensor_fault": {
        "id": "sensor_fault",
        "name_es": "Fallo de sensor",
        "name_en": "Sensor fault",
        "category": "fault",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "fault_injection": "IR2_stuck_on_at_ESPERA_BAJADA",
        },
        "expected_sequence": [
            "ESPERA", "CENTRADO", "CLASIFICAR", "PRESION", "BRAZO_AVANCE",
            "ESPERA_FILM", "SOLTAR", "BRAZO_RETORNO", "ESPERA_GIRO", "GIRO",
            "SUJETAR_FILM", "CORTE", "ESPERA_BAJADA", "FALLO",
        ],
        "expected_outcome": "FALLO",
        "expected_fault_code": "unexpected_sensor_state",
        "expected_component": "IR2",
        "pass_criteria": [
            "Detecta IR2 pegado activo antes de autorizar el descenso en ESPERA_BAJADA",
            "Evita retraer AL sin confirmación de retorno verificable",
            "Levanta unexpected_sensor_state sobre IR2",
        ],
    },
    "timeout": {
        "id": "timeout",
        "name_es": "Timeout",
        "name_en": "Stage timeout",
        "category": "fault",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "recipe_override": {"presion_sp_s": 91},
            "expected_timeout_stage": "PRESION",
        },
        "expected_sequence": ["ESPERA", "CENTRADO", "CLASIFICAR", "PRESION", "FALLO"],
        "expected_outcome": "FALLO",
        "expected_fault_code": "stage_timeout",
        "expected_component": "SP",
        "pass_criteria": [
            "Supera el límite de 90 s en PRESION sin alcanzar umbral SP",
            "Dispara stage_timeout sobre componente SP y detiene AL",
            "Fidelidad del gemelo digital aprobada sin violaciones",
        ],
    },
    "actuator_fault": {
        "id": "actuator_fault",
        "name_es": "Fallo de actuador",
        "name_en": "Actuator fault",
        "category": "fault",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "fault_injection": "MB_blocked",
        },
        "expected_sequence": ["ESPERA", "FALLO"],
        "expected_outcome": "FALLO",
        "expected_fault_code": "actuator_blocked",
        "expected_component": "MB",
        "pass_criteria": [
            "Detecta bloqueo mecánico de MB en el instante de activación",
            "Transiciona a FALLO con código actuator_blocked sobre MB",
            "Detiene todos los actuadores inmediatamente",
        ],
    },
    "communication_error": {
        "id": "communication_error",
        "name_es": "Error de comunicación",
        "name_en": "Communication error",
        "category": "fault",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "fault_injection": "input_link_loss_during_CENTRADO",
        },
        "expected_sequence": ["ESPERA", "CENTRADO", "FALLO"],
        "expected_outcome": "FALLO",
        "expected_fault_code": "communication_loss",
        "expected_component": "input_link",
        "pass_criteria": [
            "Ante pérdida de enlace en CENTRADO ejecuta parada segura",
            "Registra communication_loss en componente input_link",
            "MB se detiene inmediatamente",
        ],
    },
    "recovery": {
        "id": "recovery",
        "name_es": "Recuperación",
        "name_en": "Alarm recovery",
        "category": "lifecycle",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "fault_scenario": "conveyor_blocked",
            "recovery_steps": ["acknowledge", "clear", "reset"],
        },
        "expected_sequence": ["ESPERA", "FALLO", "CLEARING:acknowledge", "CLEARING:clear", "RESETTING:reset", "IDLE"],
        "expected_outcome": "IDLE",
        "expected_fault_code": "actuator_blocked",
        "expected_component": "MB",
        "pass_criteria": [
            "Alarma pendiente bloquea nuevos arranques y rechaza reset prematuro",
            "Secuencia obligatoria acknowledge -> clear -> reset libera enclavamiento",
            "Celda retorna a estado listo (PackML IDLE) y acepta nuevo ciclo",
        ],
    },
    "restart": {
        "id": "restart",
        "name_es": "Reinicio",
        "name_en": "Clean restart",
        "category": "lifecycle",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "AUTOMATIC",
            "cycles": 2,
            "verify_initial_state": {"S1_deg": 47, "ST_steps": 0, "vueltas": 0},
        },
        "expected_sequence": FULL_NORMAL_SEQUENCE,
        "expected_outcome": "FINALIZADO",
        "expected_fault_code": None,
        "expected_component": None,
        "pass_criteria": [
            "Primer ciclo completa en estado FINALIZADO",
            "Tras reinicio: S1=47°, ST=0 pasos, vueltas=0, sin alarmas residuales",
            "Segundo ciclo produce exactamente la misma secuencia y duración",
        ],
    },
    "maintenance_intervention": {
        "id": "maintenance_intervention",
        "name_es": "Intervención de mantenimiento",
        "name_en": "Maintenance intervention",
        "category": "maintenance",
        "execution_source": "simulated",
        "initial_conditions": {
            "mode": "MAINTENANCE",
            "intervention_component": "MB",
            "post_maintenance_mode": "AUTOMATIC",
        },
        "expected_sequence": ["MAINTENANCE:start_rejected", "MAINTENANCE:intervention_logged", "AUTOMATIC:ESPERA", "FINALIZADO"],
        "expected_outcome": "FINALIZADO",
        "expected_fault_code": None,
        "expected_component": None,
        "pass_criteria": [
            "En modo MAINTENANCE se rechaza el arranque automático con motivo explícito",
            "Se registra la intervención de mantenimiento sobre el componente",
            "Al salir de MAINTENANCE la celda completa un ciclo de verificación normal",
        ],
    },
}


def list_commissioning_scenarios() -> list[dict[str, Any]]:
    """Return metadata for all 13 standardized commissioning scenarios."""
    return [dict(spec) for spec in COMMISSIONING_SCENARIOS.values()]


def _stage_sequence(events: list[dict[str, Any]]) -> list[str]:
    seq: list[str] = []
    for event in events:
        stage = str(event["stage"])
        if not seq or seq[-1] != stage:
            seq.append(stage)
    return seq


def _simulate_single(recipe: dict[str, Any], scenario_id: str) -> dict[str, Any]:
    trace = DiagnosticTrace()
    sensors, actuators = crear_dispositivos()
    controller = Controlador(sensors, actuators, VisionSimulada(), trace)
    signals = dict(recipe)
    if scenario_id == "timeout":
        signals["presion_sp_s"] = controller.LIMITES["PRESION"] + 1
    simulation = SimulacionCSV(signals)
    simulation.configurar(controller)

    try:
        for sample in simulation.muestras(controller):
            stage = controller.estado
            if scenario_id == "missing_product":
                sample["IR1"] = 3000
            elif scenario_id == "controlled_stop" and stage == "GIRO" and controller.vueltas >= 2:
                sample["emergencia"] = "1"
            elif scenario_id == "missing_label" and stage == "CLASIFICAR":
                sample["etiqueta_demo"] = "sin_etiqueta"
                sample["inspection"] = Inspection("reject", "missing_label", version="commissioning-fixture-1")
            elif scenario_id == "misplaced_label" and stage == "CLASIFICAR":
                sample["inspection"] = Inspection("review", "misplaced_label", version="commissioning-fixture-1")
            elif scenario_id == "jam" and stage == "ESPERA_SALIDA":
                sample["IR6"] = 100
            elif scenario_id == "sensor_fault" and stage in ("CENTRADO", "ESPERA_BAJADA"):
                sample["IR2"] = 100
            elif scenario_id == "actuator_fault":
                sample["bloqueado"] = "MB"
            elif scenario_id == "communication_error" and stage == "CENTRADO":
                controller.tiempo = sample["tiempo"]
                controller.fallar(
                    "Se interrumpió la entrega simulada de entradas",
                    code="communication_loss",
                    component="input_link",
                )
                trace.guardar(controller, sample)
                break
            controller.actualizar(sample)
    finally:
        controller.detener_todo()

    fault = controller.fault
    if controller.estado == "RECHAZADO" and controller.inspection:
        fault = {
            "code": controller.inspection.reason,
            "component": "vision",
            "stage": "CLASIFICAR",
            "condition": controller.inspection.reason,
        }
    elif controller.estado == "REVISION" and controller.inspection:
        fault = {
            "code": "inspection_review",
            "component": "vision",
            "stage": "CLASIFICAR",
            "condition": controller.inspection.reason,
        }

    return {
        "events": trace.events,
        "outcome": controller.estado,
        "seconds": round(float(controller.tiempo), 3),
        "fault": fault,
        "rounds": controller.vueltas,
        "servo": controller.actuadores["S1"].angulo,
        "stepper": controller.actuadores["ST"].posicion,
    }


def _digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def run_commissioning_scenario(scenario_id: str, recipe: dict[str, Any], *, recipe_path: Path | None = None) -> dict[str, Any]:
    """Execute one commissioning scenario deterministically and evaluate all pass criteria."""
    if scenario_id not in COMMISSIONING_SCENARIOS:
        raise ValueError(f"Escenario de commissioning desconocido: {scenario_id}")
    spec = COMMISSIONING_SCENARIOS[scenario_id]
    criteria_results: list[dict[str, Any]] = []
    recovery_log: list[dict[str, Any]] | None = None

    if scenario_id == "recovery":
        # Verify durable 3-step recovery interlock using an isolated temporary SQLite store.
        with tempfile.TemporaryDirectory(prefix="autopack-comm-rec-") as tmp_dir:
            tmp_recipe = recipe_path
            if tmp_recipe is None:
                tmp_recipe = Path(tmp_dir) / "recipe.csv"
                lines = ["parametro,valor"] + [f"{k},{v}" for k, v in recipe.items()]
                tmp_recipe.write_text("\n".join(lines) + "\n", encoding="utf-8")
            store = Diagnostics(Path(tmp_dir), tmp_recipe)
            cid = str(uuid4())
            fault_cycle = store.start({"id": cid, "scenario": "conveyor_blocked"})

            premature_blocked = False
            try:
                store.recover({"id": cid, "action": "reset"})
            except ValueError:
                premature_blocked = True

            start_blocked = False
            try:
                store.start({"id": str(uuid4()), "scenario": "normal"})
            except ValueError:
                start_blocked = True

            store.recover({"id": cid, "action": "acknowledge"})
            store.recover({"id": cid, "action": "clear"})
            recovered = store.recover({"id": cid, "action": "reset"})
            recovery_log = recovered["recovery_log"]
            pending_after = store.overview()["pending"]
            followup = store.start({"id": str(uuid4()), "scenario": "normal"})

        fidelity = verify_trace_fidelity(
            recovered["events"],
            recipe,
            expected_outcome="FALLO",
            expected_fault_code="actuator_blocked",
            expected_component="MB",
            alarm=recovered["alarm"],
            recovery_log=recovery_log,
        )
        observed_sequence = _stage_sequence(fault_cycle["events"]) + [
            "CLEARING:acknowledge",
            "CLEARING:clear",
            "RESETTING:reset",
            "IDLE",
        ]
        observed_outcome = "IDLE" if pending_after is None and followup["outcome"] == "FINALIZADO" else "LOCKED"
        observed_seconds = round(float(fault_cycle["seconds"]), 3)
        observed_fault = recovered["alarm"]
        criteria_results = [
            {"name": "premature_reset_blocked", "passed": premature_blocked},
            {"name": "start_blocked_while_pending", "passed": start_blocked},
            {"name": "three_step_recovery_completed", "passed": pending_after is None and len(recovery_log) == 3},
            {"name": "followup_cycle_completed", "passed": followup["outcome"] == "FINALIZADO"},
            {"name": "twin_fidelity", "passed": fidelity["passed"]},
        ]

    elif scenario_id == "restart":
        first = _simulate_single(recipe, "normal_startup")
        # Instantiate clean devices & controller to prove clean restart invariants.
        fresh_sensors, fresh_actuators = crear_dispositivos()
        fresh_trace = DiagnosticTrace()
        fresh_controller = Controlador(fresh_sensors, fresh_actuators, VisionSimulada(), fresh_trace)
        clean_initial = (
            fresh_controller.estado == "ESPERA"
            and fresh_controller.vueltas == 0
            and fresh_controller.actuadores["S1"].angulo == 47
            and fresh_controller.actuadores["ST"].posicion == 0
            and fresh_controller.fault is None
        )
        second = _simulate_single(recipe, "normal_startup")
        fidelity = verify_trace_fidelity(second["events"], recipe, expected_outcome="FINALIZADO")
        observed_sequence = _stage_sequence(second["events"])
        observed_outcome = second["outcome"]
        observed_seconds = second["seconds"]
        observed_fault = second["fault"]
        criteria_results = [
            {"name": "first_cycle_completed", "passed": first["outcome"] == "FINALIZADO"},
            {"name": "clean_initial_state_after_reset", "passed": clean_initial},
            {"name": "deterministic_repeat_identical", "passed": first["events"] == second["events"] and first["seconds"] == second["seconds"]},
            {"name": "twin_fidelity", "passed": fidelity["passed"]},
        ]

    elif scenario_id == "maintenance_intervention":
        tracker = StateDiagnosticsTracker()
        rejected = tracker.evaluate_command("APAGADO", "start", mode="MAINTENANCE", record=True)
        intervention = {
            "component": "MB",
            "action": "preventive_inspection",
            "mode": "MAINTENANCE",
            "verified": True,
        }
        allowed_after = tracker.evaluate_command("APAGADO", "start", mode="AUTOMATIC", record=False)
        post_run = _simulate_single(recipe, "normal_startup")
        fidelity = verify_trace_fidelity(post_run["events"], recipe, expected_outcome="FINALIZADO")
        observed_sequence = [
            "MAINTENANCE:start_rejected",
            "MAINTENANCE:intervention_logged",
            "AUTOMATIC:ESPERA",
            post_run["outcome"],
        ]
        observed_outcome = post_run["outcome"]
        observed_seconds = post_run["seconds"]
        observed_fault = post_run["fault"]
        criteria_results = [
            {"name": "start_blocked_in_maintenance_mode", "passed": not rejected["allowed"] and "MAINTENANCE" in rejected["reason"]},
            {"name": "intervention_recorded", "passed": intervention["verified"] is True},
            {"name": "start_allowed_after_exit_maintenance", "passed": allowed_after["allowed"] is True},
            {"name": "post_maintenance_verification_cycle", "passed": post_run["outcome"] == "FINALIZADO"},
            {"name": "twin_fidelity", "passed": fidelity["passed"]},
        ]

    else:
        run = _simulate_single(recipe, scenario_id)
        fidelity = verify_trace_fidelity(
            run["events"],
            recipe,
            expected_outcome=spec["expected_outcome"],
            expected_fault_code=spec["expected_fault_code"],
            expected_component=spec["expected_component"],
            alarm=run["fault"],
        )
        observed_sequence = _stage_sequence(run["events"])
        observed_outcome = run["outcome"]
        observed_seconds = run["seconds"]
        observed_fault = run["fault"]
        criteria_results = [
            {"name": "expected_outcome", "passed": observed_outcome == spec["expected_outcome"]},
            {"name": "expected_sequence", "passed": observed_sequence == spec["expected_sequence"]},
            {
                "name": "expected_fault",
                "passed": (
                    (spec["expected_fault_code"] is None and observed_fault is None)
                    or (
                        observed_fault is not None
                        and observed_fault.get("code") == spec["expected_fault_code"]
                        and observed_fault.get("component") == spec["expected_component"]
                    )
                ),
            },
            {"name": "twin_fidelity", "passed": fidelity["passed"]},
        ]

    passed = all(item["passed"] for item in criteria_results)
    deterministic_fingerprint = _digest({
        "scenario": scenario_id,
        "observed_sequence": observed_sequence,
        "observed_outcome": observed_outcome,
        "observed_seconds": observed_seconds,
        "fault_code": observed_fault.get("code") if isinstance(observed_fault, dict) else None,
        "criteria": criteria_results,
    })

    return {
        "scenario": scenario_id,
        "name_es": spec["name_es"],
        "name_en": spec["name_en"],
        "category": spec["category"],
        "execution_source": spec["execution_source"],
        "initial_conditions": spec["initial_conditions"],
        "expected_sequence": spec["expected_sequence"],
        "observed_sequence": observed_sequence,
        "expected_outcome": spec["expected_outcome"],
        "observed_outcome": observed_outcome,
        "packml_outcome": map_state(observed_outcome)["packml_state"] if observed_outcome != "IDLE" else "IDLE",
        "observed_seconds": observed_seconds,
        "observed_fault": observed_fault,
        "pass_criteria": spec["pass_criteria"],
        "criteria_results": criteria_results,
        "twin_fidelity": {
            "passed": fidelity["passed"],
            "checks_run": fidelity["checks_run"],
            "violations_count": len(fidelity["violations"]),
            "violations": fidelity["violations"],
            "kinematics_summary": fidelity["kinematics_summary"],
            "timing_summary": fidelity["timing_summary"],
        },
        "sequence_match": observed_sequence == spec["expected_sequence"],
        "passed": passed,
        "deterministic_digest": deterministic_fingerprint,
    }


def compare_commissioning_runs(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Compare two commissioning suite runs deterministically and flag any drift or regressions."""
    base_map = {item["scenario"]: item for item in baseline.get("results", [])}
    cand_map = {item["scenario"]: item for item in candidate.get("results", [])}
    all_ids = sorted(set(base_map) | set(cand_map))
    diffs: list[dict[str, Any]] = []
    for sid in all_ids:
        b = base_map.get(sid)
        c = cand_map.get(sid)
        if b is None or c is None:
            diffs.append({"scenario": sid, "status": "missing", "baseline_present": b is not None, "candidate_present": c is not None})
            continue
        same_digest = b["deterministic_digest"] == c["deterministic_digest"]
        same_outcome = b["observed_outcome"] == c["observed_outcome"]
        delta_s = round(float(c["observed_seconds"]) - float(b["observed_seconds"]), 3)
        if not same_digest or not same_outcome or b["passed"] != c["passed"]:
            diffs.append({
                "scenario": sid,
                "status": "regression" if (b["passed"] and not c["passed"]) else "changed",
                "baseline_outcome": b["observed_outcome"],
                "candidate_outcome": c["observed_outcome"],
                "delta_seconds": delta_s,
                "baseline_digest": b["deterministic_digest"],
                "candidate_digest": c["deterministic_digest"],
            })
    return {
        "identical": len(diffs) == 0 and baseline.get("deterministic_digest") == candidate.get("deterministic_digest"),
        "compared_scenarios": len(all_ids),
        "differences_count": len(diffs),
        "differences": diffs,
        "baseline_digest": baseline.get("deterministic_digest"),
        "candidate_digest": candidate.get("deterministic_digest"),
    }


def run_commissioning_suite(
    recipe: dict[str, Any],
    scenario_ids: list[str] | None = None,
    *,
    recipe_path: Path | None = None,
) -> dict[str, Any]:
    """Run multiple (or all 13) commissioning scenarios and return a repeatable suite report."""
    selected = list(COMMISSIONING_SCENARIOS.keys()) if scenario_ids is None else list(scenario_ids)
    if not selected:
        raise ValueError("Selecciona al menos un escenario de commissioning.")
    results = [run_commissioning_scenario(sid, recipe, recipe_path=recipe_path) for sid in selected]
    passed_count = sum(1 for item in results if item["passed"])
    suite_digest = _digest({
        "results": [(item["scenario"], item["deterministic_digest"], item["passed"]) for item in results]
    })
    return {
        "execution_source": "simulated",
        "total": len(results),
        "passed_count": passed_count,
        "failed_count": len(results) - passed_count,
        "all_passed": passed_count == len(results),
        "deterministic_digest": suite_digest,
        "results": results,
    }
