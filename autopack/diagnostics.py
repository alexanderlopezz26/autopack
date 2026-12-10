"""Isolated diagnostic cycles, read-only replay and durable alarm recovery."""
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from autopack.controlador import Controlador
from autopack.objetos import crear_dispositivos
from autopack.quality import Inspection
from autopack.simulacion import SimulacionCSV, leer_configuracion
from autopack.vision import VisionSimulada


SCENARIOS = {
    "normal": "Ciclo normal",
    "entry_sensor_stuck_off": "IR1 inactivo durante la espera",
    "center_sensor_stuck_on": "IR2 activo antes de bajar",
    "conveyor_blocked": "Banda bloqueada al arrancar",
    "slow_pressure": "Confirmación de presión fuera de plazo",
    "communication_loss": "Pérdida simulada del enlace de entradas",
    "uncertain_vision": "Inspección visual incierta",
}
RECOVERY = ("acknowledge", "clear", "reset")
HISTORY_LIMIT = 100
SCENARIO_VERSION = 1
EXPECTED_FAULTS = {
    "entry_sensor_stuck_off": ("stage_timeout", "ESPERA"),
    "center_sensor_stuck_on": ("unexpected_sensor_state", "ESPERA_BAJADA"),
    "conveyor_blocked": ("actuator_blocked", "ESPERA"),
    "slow_pressure": ("stage_timeout", "PRESION"),
    "communication_loss": ("communication_loss", "CENTRADO"),
    "uncertain_vision": ("inspection_review", "CLASIFICAR"),
}


def now():
    return datetime.now(UTC).isoformat()


def cycle_id(value):
    if not isinstance(value, str):
        raise ValueError("Se requiere un identificador UUID de ciclo.")
    try:
        return str(UUID(value))
    except ValueError:
        raise ValueError("Identificador de ciclo inválido.") from None


class RecoveryConflict(ValueError):
    pass


class DiagnosticTrace:
    def __init__(self, *, capture_samples=False):
        self.events = []
        self.previous = None
        self.capture_samples = capture_samples

    def guardar(self, control, sample):
        snapshot = {
            "stage": control.estado,
            "sensors": {key: sensor.leer() for key, sensor in control.sensores.items()},
            "actuators": {key: actuator.estado for key, actuator in control.actuadores.items()},
            "rounds": control.vueltas,
            "category": control.categoria,
            "label": sample.get("etiqueta_demo", "pendiente"),
            "inspection": asdict(control.inspection) if control.inspection else None,
        }
        if self.capture_samples:
            snapshot.update(
                stage_elapsed=round(control.tiempo - control.inicio_etapa, 3),
                blocked=sample["bloqueado"], emergency=sample["emergencia"] == "1",
            )
        if self.capture_samples or snapshot != self.previous or control.eventos:
            self.events.append({"sequence": len(self.events) + 1, "seconds": control.tiempo,
                                **snapshot, "messages": list(control.eventos)})
            self.previous = snapshot
        control.eventos.clear()


def run_scenario(recipe, scenario):
    trace = DiagnosticTrace()
    sensors, actuators = crear_dispositivos()
    controller = Controlador(sensors, actuators, VisionSimulada(), trace)
    signals = recipe
    if scenario == "slow_pressure":
        signals = recipe | {"presion_sp_s": controller.LIMITES["PRESION"] + 1}
    simulation = SimulacionCSV(signals)
    simulation.configurar(controller)
    started_at = now()
    try:
        for sample in simulation.muestras(controller):
            stage = controller.estado
            if scenario == "entry_sensor_stuck_off":
                sample["IR1"] = 3000
            elif scenario == "center_sensor_stuck_on" and stage in ("CENTRADO", "ESPERA_BAJADA"):
                sample["IR2"] = 100
            elif scenario == "conveyor_blocked":
                sample["bloqueado"] = "MB"
            elif scenario == "uncertain_vision":
                sample["inspection"] = Inspection("review", "ambiguous_label", version="diagnostic-fixture-1")
            elif scenario == "communication_loss" and stage == "CENTRADO":
                controller.tiempo = sample["tiempo"]
                controller.fallar("Se interrumpió la entrega simulada de entradas",
                                   code="communication_loss", component="input_link")
                trace.guardar(controller, sample)
                break
            controller.actualizar(sample)
    finally:
        controller.detener_todo()

    fault = controller.fault
    if controller.estado == "REVISION":
        fault = {"code": "inspection_review", "component": "vision", "stage": "CLASIFICAR",
                 "condition": controller.inspection.reason}
    ended_at = now()
    alarm = None
    if fault:
        confirmed = EXPECTED_FAULTS.get(scenario) == (fault["code"], fault["stage"])
        alarm = {**fault, "severity": "warning" if controller.estado == "REVISION" else "high",
                 "raised_at": ended_at, "certainty": "confirmed_simulated_condition" if confirmed else "insufficient_evidence",
                 "diagnosis": SCENARIOS[scenario] if confirmed else "Revisa la receta y las señales registradas.",
                 "recovery": "Retira el escenario simulado y restablece antes de iniciar otro ciclo."}
    return {"scenario": scenario, "scenario_version": SCENARIO_VERSION, "recipe": recipe,
            "signal_overrides": {key: value for key, value in signals.items() if value != recipe[key]},
            "started_at": started_at, "ended_at": ended_at, "outcome": controller.estado,
            "seconds": controller.tiempo, "alarm": alarm, "events": trace.events}


def summarize(cycles):
    outcomes, faults, stages, scenarios = {}, {}, {}, {}
    for cycle in cycles:
        outcome = cycle["outcome"]
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
        scenario = scenarios.setdefault(cycle["scenario"], {"cycles": 0, "completed": 0, "seconds": 0.0})
        scenario["cycles"] += 1
        scenario["completed"] += outcome == "FINALIZADO"
        scenario["seconds"] += cycle["seconds"]
        if cycle["alarm"]:
            code = cycle["alarm"]["code"]
            faults[code] = faults.get(code, 0) + 1
        for stage, seconds in cycle["stage_seconds"].items():
            stages[stage] = stages.get(stage, 0) + seconds
    completed = [cycle["seconds"] for cycle in cycles if cycle["outcome"] == "FINALIZADO"]
    observed_seconds = sum(cycle["seconds"] for cycle in cycles)
    return {"cycles": len(cycles), "outcomes": outcomes, "alarms_by_code": faults,
            "simulated_seconds": round(observed_seconds, 3),
            "mean_completed_seconds": round(sum(completed) / len(completed), 3) if completed else None,
            "completed_per_simulated_hour": round(3600 * len(completed) / observed_seconds, 2)
            if observed_seconds else None,
            "scenarios": {name: {"cycles": stats["cycles"], "completed": stats["completed"],
                                 "mean_seconds": round(stats["seconds"] / stats["cycles"], 3)}
                          for name, stats in scenarios.items()},
            "stage_seconds": {stage: round(seconds, 3) for stage, seconds in stages.items()}}


def stages_from_events(events):
    durations = {}
    for current, following in zip(events, events[1:]):
        stage = current["stage"]
        durations[stage] = durations.get(stage, 0) + following["seconds"] - current["seconds"]
    return {stage: round(seconds, 3) for stage, seconds in durations.items()}


def cycle_payload(ident, summary, recovery):
    payload = json.loads(summary)
    log = json.loads(recovery)
    if payload["alarm"]:
        payload["alarm"].update(
            id=ident,
            acknowledged_at=next((entry["at"] for entry in log if entry["action"] == "acknowledge"), None),
            cleared_at=next((entry["at"] for entry in log if entry["action"] == "clear"), None),
        )
        payload["alarm"]["active"] = payload["alarm"]["cleared_at"] is None
    return {"id": ident, **payload, "recovery_log": log}


class Diagnostics:
    def __init__(self, folder, recipe_path):
        self.path = Path(folder) / "diagnostics.sqlite3"
        self.recipe_path = recipe_path

    @contextmanager
    def database(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS diagnostic_cycles (
                id TEXT PRIMARY KEY, scenario TEXT NOT NULL, summary TEXT NOT NULL,
                events TEXT NOT NULL, recovery TEXT NOT NULL, pending INTEGER NOT NULL
            )""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_pending_diagnostic_cycle
                          ON diagnostic_cycles (pending) WHERE pending = 1""")
            yield db

    def overview(self):
        with self.database() as db:
            db.execute("BEGIN")
            rows = db.execute("""SELECT id, summary, recovery FROM diagnostic_cycles
                                 ORDER BY rowid DESC LIMIT ?""", (HISTORY_LIMIT,)).fetchall()
            pending = db.execute("SELECT id FROM diagnostic_cycles WHERE pending = 1").fetchone()
        cycles = []
        for ident, summary, recovery in rows:
            payload = cycle_payload(ident, summary, recovery)
            payload.pop("recipe")
            cycles.append(payload)
        return {"scenarios": SCENARIOS, "cycles": cycles, "window": HISTORY_LIMIT,
                "pending": pending[0] if pending else None, "metrics": summarize(cycles)}

    def read(self, ident):
        ident = cycle_id(ident)
        with self.database() as db:
            row = db.execute("""SELECT summary, events, recovery FROM diagnostic_cycles WHERE id = ?""",
                             (ident,)).fetchone()
        if row is None:
            raise LookupError("Ciclo de diagnóstico no encontrado.")
        summary, events, recovery = row
        return {**cycle_payload(ident, summary, recovery), "events": json.loads(events)}

    def start(self, data):
        if set(data) != {"id", "scenario"}:
            raise ValueError("Indica el identificador y el escenario.")
        ident = cycle_id(data["id"])
        scenario = data["scenario"]
        if not isinstance(scenario, str) or scenario not in SCENARIOS:
            raise ValueError("Escenario de diagnóstico desconocido.")
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT scenario FROM diagnostic_cycles WHERE id = ?", (ident,)).fetchone()
            if existing:
                if existing[0] != scenario:
                    raise RecoveryConflict("El identificador pertenece a otro escenario.")
            else:
                if db.execute("SELECT 1 FROM diagnostic_cycles WHERE pending = 1").fetchone():
                    raise RecoveryConflict("Completa la recuperación de la alarma antes de iniciar.")
                recipe = leer_configuracion(self.recipe_path) | {"usar_ia": 0}
                summary = run_scenario(recipe, scenario)
                events = summary.pop("events")
                summary["stage_seconds"] = stages_from_events(events)
                db.execute("INSERT INTO diagnostic_cycles VALUES (?, ?, ?, ?, '[]', ?)",
                           (ident, scenario, json.dumps(summary), json.dumps(events), int(bool(summary["alarm"]))))
        return self.read(ident)

    def recover(self, data):
        if set(data) != {"id", "action"} or data["action"] not in RECOVERY:
            raise ValueError("Acción de recuperación inválida.")
        ident = cycle_id(data["id"])
        action = data["action"]
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT pending, recovery FROM diagnostic_cycles WHERE id = ?", (ident,)).fetchone()
            if row is None:
                raise LookupError("Ciclo de diagnóstico no encontrado.")
            pending, log = row[0], json.loads(row[1])
            if not any(entry["action"] == action for entry in log):
                if not pending or action != RECOVERY[len(log)]:
                    raise RecoveryConflict("La acción no corresponde al estado de recuperación.")
                log.append({"action": action, "at": now()})
                db.execute("UPDATE diagnostic_cycles SET recovery = ?, pending = ? WHERE id = ?",
                           (json.dumps(log), int(action != "reset"), ident))
        return self.read(ident)
