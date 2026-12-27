"""Diagnostics, maintenance interventions, component health, recovery playbooks, and honest MTBF/MTTR.

Evaluates predictive maintenance readiness strictly on sample sufficiency and
NEVER fabricates Remaining Useful Life (RUL) or synthetic wear estimates.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

COMPONENTS: tuple[dict[str, str], ...] = (
    {"id": "IR1", "name_es": "Sensor IR entrada", "name_en": "Entry IR sensor", "group": "sensor"},
    {"id": "IR2", "name_es": "Sensor IR centrado/descenso", "name_en": "Center/descent IR sensor", "group": "sensor"},
    {"id": "IR6", "name_es": "Sensor IR salida", "name_en": "Exit IR sensor", "group": "sensor"},
    {"id": "IR7", "name_es": "Sensor IR conteo vueltas", "name_en": "Wrap count IR sensor", "group": "sensor"},
    {"id": "SP", "name_es": "Sensor presión sujeción", "name_en": "Clamp pressure sensor", "group": "sensor"},
    {"id": "MB", "name_es": "Motor banda transportadora", "name_en": "Conveyor belt motor", "group": "actuator"},
    {"id": "ME", "name_es": "Motor de emplaye", "name_en": "Turntable wrap motor", "group": "actuator"},
    {"id": "AL", "name_es": "Actuador lineal elevación", "name_en": "Linear lift actuator", "group": "actuator"},
    {"id": "HN", "name_es": "Hilo de nicrom (corte)", "name_en": "Nichrome hot-wire cutter", "group": "actuator"},
    {"id": "S1", "name_es": "Servo pinza de film", "name_en": "Film clamp servo", "group": "actuator"},
    {"id": "ST", "name_es": "Stepper brazo de film", "name_en": "Film arm stepper", "group": "actuator"},
    {"id": "vision", "name_es": "Subsistema de visión IA", "name_en": "AI vision subsystem", "group": "vision"},
    {"id": "input_link", "name_es": "Enlace de entradas / comunicación", "name_en": "Input communication link", "group": "comms"},
    {"id": "controller", "name_es": "Controlador / enclavamiento", "name_en": "Controller / interlock", "group": "control"},
)

VALID_COMPONENT_IDS = {c["id"] for c in COMPONENTS}
VALID_INTERVENTION_TYPES = ("inspection", "cleaning", "calibration", "replacement", "reset", "preventive")

PREDICTIVE_MIN_CYCLES = 20
PREDICTIVE_MIN_FAULTS_PER_COMPONENT = 5

RECOVERY_RUNBOOKS: dict[str, dict[str, Any]] = {
    "stage_timeout": {
        "code": "stage_timeout",
        "title_es": "Tiempo de espera agotado en etapa",
        "title_en": "Stage timeout exceeded",
        "steps": [
            "1. Reconocer la alarma en la HMI (acknowledge) y verificar la etapa detenida.",
            "2. Comprobar presencia física de caja y alimentación/lectura ADC del sensor esperado (IR1, IR2, SP, IR7 o IR6).",
            "3. Verificar que no existan obstrucciones mecánicas en la banda o en el elevador.",
            "4. Retirar la condición de fallo (clear), restablecer el enclavamiento (reset) y validar con un ciclo de commissioning.",
        ],
    },
    "actuator_blocked": {
        "code": "actuator_blocked",
        "title_es": "Actuador bloqueado mecánicamente",
        "title_en": "Actuator mechanically blocked",
        "steps": [
            "1. Verificar paro seguro (todos los actuadores en DETENIDO/RETENIDO) y activar modo MAINTENANCE.",
            "2. Inspeccionar transmisión, rodillos, puente H / relé y carga mecánica del actuador afectado.",
            "3. Registrar la intervención de mantenimiento realizada y retirar el bloqueo.",
            "4. Salir de modo MAINTENANCE, ejecutar acknowledge -> clear -> reset y correr escenario de verificación.",
        ],
    },
    "unexpected_sensor_state": {
        "code": "unexpected_sensor_state",
        "title_es": "Estado inesperado de sensor (enclavamiento)",
        "title_en": "Unexpected sensor state (interlock)",
        "steps": [
            "1. No forzar el descenso ni el arranque de banda mientras IR2 o IR6 permanezcan activos.",
            "2. Limpiar el lente infrarrojo, comprobar cableado y verificar retorno a > 400 ADC en reposo.",
            "3. Confirmar despeje de la zona central/salida y completar secuencia acknowledge -> clear -> reset.",
        ],
    },
    "communication_loss": {
        "code": "communication_loss",
        "title_es": "Pérdida de comunicación / watchdog",
        "title_en": "Communication / watchdog loss",
        "steps": [
            "1. Confirmar que el controlador ejecutó parada segura tras expirar el lease de 5 s.",
            "2. Verificar conectividad local HTTP / OPC UA / MQTT y revisar registros de red.",
            "3. Restablecer la sesión de supervisión, completar recuperación y verificar heartbeat activo.",
        ],
    },
    "inspection_review": {
        "code": "inspection_review",
        "title_es": "Inspección visual en revisión o rechazo",
        "title_en": "Visual inspection review or rejection",
        "steps": [
            "1. Revisar evidencia visual y puntuación de confianza en Operaciones -> Inspección / No conformidades.",
            "2. Registrar disposición de calidad (retrabajo o descarte) antes de liberar el puesto.",
            "3. Si la incidencia se repite, verificar iluminación, perfil de calibración y umbral de confianza.",
        ],
    },
    "emergency_stop": {
        "code": "emergency_stop",
        "title_es": "Paro de emergencia / parada controlada",
        "title_en": "Emergency / controlled stop",
        "steps": [
            "1. Verificar el motivo del paro y confirmar condiciones seguras en la celda.",
            "2. Liberar el pulsador físico de emergencia externo (en hardware real) o la condición simulada.",
            "3. Ejecutar restablecimiento explícito (reset) antes de solicitar un nuevo ciclo.",
        ],
    },
    "controller_error": {
        "code": "controller_error",
        "title_es": "Error de secuencia / atasco de salida",
        "title_en": "Sequence error / exit jam",
        "steps": [
            "1. Revisar el último evento de secuencia (ej. IR6 ocupado en ESPERA_SALIDA o pérdida de presión SP en GIRO).",
            "2. Despejar la caja retenida y comprobar lectura de sensores en reposo.",
            "3. Completar recuperación y ejecutar escenario 'normal_startup' en Commissioning.",
        ],
    },
}


class MaintenanceStore:
    """SQLite-backed maintenance intervention log, maintenance mode state, and diagnostics aggregator."""

    def __init__(self, folder: Path | str) -> None:
        self.folder = Path(folder)
        self.path = self.folder / "maintenance.sqlite3"

    @contextmanager
    def _db(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("""
                CREATE TABLE IF NOT EXISTS maintenance_interventions (
                    id TEXT PRIMARY KEY,
                    recorded_at TEXT NOT NULL,
                    technician TEXT NOT NULL,
                    component TEXT NOT NULL,
                    intervention_type TEXT NOT NULL,
                    duration_minutes REAL NOT NULL,
                    related_cycle_id TEXT,
                    notes TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS maintenance_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            yield conn

    def get_mode(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"active": False, "technician": None, "reason": "", "updated_at": None}
        with self._db() as db:
            row = db.execute("SELECT value FROM maintenance_state WHERE key = 'mode'").fetchone()
        if not row:
            return {"active": False, "technician": None, "reason": "", "updated_at": None}
        return json.loads(row["value"])

    def set_mode(self, *, active: bool, technician: str = "operator", reason: str = "") -> dict[str, Any]:
        tech = str(technician or "").strip()[:80]
        if not tech:
            raise ValueError("Indica el nombre del técnico u operador.")
        state = {
            "active": bool(active),
            "technician": tech,
            "reason": str(reason or "").strip()[:300],
            "updated_at": datetime.now(UTC).isoformat(),
        }
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO maintenance_state (key, value) VALUES ('mode', ?)",
                (json.dumps(state, ensure_ascii=False),),
            )
        return state

    def log_intervention(self, data: dict[str, Any]) -> dict[str, Any]:
        technician = str(data.get("technician", "")).strip()
        component = str(data.get("component", "")).strip()
        itype = str(data.get("intervention_type", "")).strip().lower()
        notes = str(data.get("notes", "")).strip()
        related = str(data.get("related_cycle_id") or "").strip()[:64] or None
        raw_dur = data.get("duration_minutes", 0)
        if isinstance(raw_dur, bool):
            raise ValueError("La duración en minutos debe ser numérica.")
        try:
            duration = round(float(raw_dur), 2)
        except (TypeError, ValueError):
            raise ValueError("La duración en minutos debe ser numérica.") from None

        if not 1 <= len(technician) <= 80:
            raise ValueError("Indica el técnico responsable (1–80 caracteres).")
        if component not in VALID_COMPONENT_IDS:
            raise ValueError(f"Componente desconocido: {component}")
        if itype not in VALID_INTERVENTION_TYPES:
            raise ValueError(f"Tipo de intervención inválido. Usa: {', '.join(VALID_INTERVENTION_TYPES)}")
        if not 1 <= len(notes) <= 500:
            raise ValueError("Describe la intervención realizada (1–500 caracteres).")
        if not 0.0 <= duration <= 1440.0:
            raise ValueError("La duración debe estar entre 0 y 1440 minutos.")

        record = {
            "id": str(uuid4()),
            "recorded_at": datetime.now(UTC).isoformat(),
            "technician": technician,
            "component": component,
            "intervention_type": itype,
            "duration_minutes": duration,
            "related_cycle_id": related,
            "notes": notes,
        }
        with self._db() as db:
            db.execute(
                """INSERT INTO maintenance_interventions
                   (id, recorded_at, technician, component, intervention_type, duration_minutes, related_cycle_id, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    record["id"],
                    record["recorded_at"],
                    record["technician"],
                    record["component"],
                    record["intervention_type"],
                    record["duration_minutes"],
                    record["related_cycle_id"],
                    record["notes"],
                ),
            )
        return record

    def list_interventions(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM maintenance_interventions ORDER BY recorded_at DESC, rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def _collect_faults_and_cycles(self) -> tuple[list[dict[str, Any]], int, float, list[float]]:
        """Aggregate real faults, operating seconds, and recovery times from SQLite stores."""
        faults: list[dict[str, Any]] = []
        total_cycles = 0
        operating_seconds = 0.0
        recovery_durations_s: list[float] = []

        # 1. Production runtime telemetry (live HMI runs).
        oee_path = self.folder / "production_telemetry.sqlite3"
        if oee_path.exists():
            with closing(sqlite3.connect(oee_path)) as conn:
                conn.row_factory = sqlite3.Row
                try:
                    rows = conn.execute("SELECT * FROM production_cycles ORDER BY ended_at DESC").fetchall()
                except sqlite3.Error:
                    rows = []
            for r in rows:
                total_cycles += 1
                if r["outcome"] in ("FINALIZADO", "RECHAZADO", "REVISION"):
                    operating_seconds += float(r["cycle_seconds"])
                if r["outcome"] in ("FALLO", "EMERGENCIA", "DETENIDO") or r["fault_code"]:
                    faults.append({
                        "source": "runtime",
                        "cycle_id": r["cycle_id"],
                        "at": r["ended_at"],
                        "code": r["fault_code"] or r["outcome"].lower(),
                        "component": r["fault_component"] or "controller",
                        "stage": r["outcome"],
                        "condition": r["stop_reason"] or r["outcome"],
                        "downtime_seconds": float(r["downtime_seconds"]),
                        "severity": "high" if r["outcome"] in ("FALLO", "EMERGENCIA") else "warning",
                    })

        # 2. Diagnostic bench cycles (diagnostics.sqlite3).
        diag_path = self.folder / "diagnostics.sqlite3"
        if diag_path.exists():
            with closing(sqlite3.connect(diag_path)) as conn:
                try:
                    rows = conn.execute(
                        "SELECT id, scenario, summary, recovery FROM diagnostic_cycles ORDER BY rowid DESC"
                    ).fetchall()
                except sqlite3.Error:
                    rows = []
            for ident, scenario, summary_raw, recovery_raw in rows:
                total_cycles += 1
                summary = json.loads(summary_raw)
                recovery = json.loads(recovery_raw)
                if summary.get("outcome") == "FINALIZADO":
                    operating_seconds += float(summary.get("seconds", 0.0))
                alarm = summary.get("alarm")
                if alarm:
                    rec_s = None
                    if len(recovery) >= 2:
                        try:
                            t0 = datetime.fromisoformat(recovery[0]["at"])
                            t1 = datetime.fromisoformat(recovery[-1]["at"])
                            rec_s = max(0.0, round((t1 - t0).total_seconds(), 2))
                            recovery_durations_s.append(rec_s)
                        except (KeyError, ValueError):
                            pass
                    faults.append({
                        "source": "diagnostic_bench",
                        "cycle_id": ident,
                        "scenario": scenario,
                        "at": alarm.get("raised_at") or summary.get("ended_at"),
                        "code": alarm.get("code", "controller_error"),
                        "component": alarm.get("component", "controller"),
                        "stage": alarm.get("stage", summary.get("outcome")),
                        "condition": alarm.get("condition", ""),
                        "downtime_seconds": round(float(summary.get("seconds", 0.0)), 3),
                        "recovery_seconds": rec_s,
                        "severity": alarm.get("severity", "high"),
                    })

        faults.sort(key=lambda item: item.get("at") or "", reverse=True)
        return faults, total_cycles, round(operating_seconds, 3), recovery_durations_s

    def overview(self) -> dict[str, Any]:
        """Build complete maintenance, component diagnostics, Pareto, trends, and honest indicators."""
        faults, total_cycles, operating_seconds, recovery_durations_s = self._collect_faults_and_cycles()
        interventions = self.list_interventions(limit=100)
        mode = self.get_mode()

        for inv in interventions:
            if float(inv["duration_minutes"]) > 0:
                recovery_durations_s.append(round(float(inv["duration_minutes"]) * 60.0, 2))

        # Component aggregation.
        comp_faults: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for f in faults:
            comp_faults[f["component"]].append(f)
        comp_interventions = Counter(i["component"] for i in interventions)

        by_component: list[dict[str, Any]] = []
        for comp in COMPONENTS:
            cid = comp["id"]
            c_faults = comp_faults.get(cid, [])
            fault_count = len(c_faults)
            status = "recurring_fault" if fault_count >= 2 else ("attention" if fault_count == 1 else "nominal")
            last_code = c_faults[0]["code"] if c_faults else None
            by_component.append({
                **comp,
                "fault_count": fault_count,
                "intervention_count": comp_interventions.get(cid, 0),
                "downtime_seconds": round(sum(float(x.get("downtime_seconds", 0.0)) for x in c_faults), 3),
                "last_fault_at": c_faults[0]["at"] if c_faults else None,
                "last_fault_code": last_code,
                "status": status,
                "runbook": RECOVERY_RUNBOOKS.get(last_code) if last_code else None,
            })

        # Stop causes Pareto.
        cause_counts = Counter((f["code"], f["component"]) for f in faults)
        total_faults = len(faults)
        stop_causes = [
            {
                "code": code,
                "component": comp,
                "count": cnt,
                "share_pct": round(100.0 * cnt / total_faults, 1) if total_faults else 0.0,
            }
            for (code, comp), cnt in cause_counts.most_common()
        ]

        # Recurring alarms (>= 2 occurrences of same component + code).
        recurring_alarms = [
            {
                "code": code,
                "component": comp,
                "count": cnt,
                "runbook": RECOVERY_RUNBOOKS.get(code, RECOVERY_RUNBOOKS["controller_error"]),
            }
            for (code, comp), cnt in cause_counts.most_common()
            if cnt >= 2
        ]

        # Daily trends (UTC date buckets).
        daily = Counter((f["at"] or "")[:10] for f in faults if f.get("at"))
        trends = [{"date": day, "faults": daily[day]} for day in sorted(daily.keys())[-14:]]

        # Honest maintenance indicators (no invented RUL!).
        mtbf_s = round(operating_seconds / total_faults, 2) if (total_faults >= 2 and operating_seconds > 0) else None
        mttr_s = round(sum(recovery_durations_s) / len(recovery_durations_s), 2) if recovery_durations_s else None

        max_comp_faults = max((len(v) for v in comp_faults.values()), default=0)
        predictive_ready = (
            total_cycles >= PREDICTIVE_MIN_CYCLES
            and max_comp_faults >= PREDICTIVE_MIN_FAULTS_PER_COMPONENT
        )
        if predictive_ready:
            hot_components = [
                {"component": cid, "fault_count": len(items)}
                for cid, items in comp_faults.items()
                if len(items) >= PREDICTIVE_MIN_FAULTS_PER_COMPONENT
            ]
            predictive = {
                "status": "trend_observed_no_rul",
                "data_sufficient": True,
                "rul_estimate": None,
                "hot_components": hot_components,
                "message": (
                    "Existen datos suficientes para alertar recurrencia estadística por componente, "
                    "pero no se inventa RUL ni vida útil sin calibración de desgaste físico."
                ),
            }
        else:
            predictive = {
                "status": "insufficient_data",
                "data_sufficient": False,
                "rul_estimate": None,
                "cycles_observed": total_cycles,
                "cycles_required": PREDICTIVE_MIN_CYCLES,
                "max_component_faults": max_comp_faults,
                "component_faults_required": PREDICTIVE_MIN_FAULTS_PER_COMPONENT,
                "message": (
                    f"Datos insuficientes para análisis predictivo ({total_cycles}/{PREDICTIVE_MIN_CYCLES} ciclos, "
                    f"{max_comp_faults}/{PREDICTIVE_MIN_FAULTS_PER_COMPONENT} fallos por componente). "
                    "No se calcula ni estima RUL sintético."
                ),
            }

        return {
            "maintenance_mode": mode,
            "fault_history": faults[:100],
            "by_component": by_component,
            "stop_causes": stop_causes,
            "recurring_alarms": recurring_alarms,
            "trends": trends,
            "interventions": interventions,
            "recovery_runbooks": list(RECOVERY_RUNBOOKS.values()),
            "indicators": {
                "data_origin": "simulated_and_diagnostic_records",
                "total_cycles_observed": total_cycles,
                "total_faults_observed": total_faults,
                "total_interventions": len(interventions),
                "operating_simulated_seconds": operating_seconds,
                "mtbf_simulated_seconds": mtbf_s,
                "mtbf_status": "observed" if mtbf_s is not None else "insufficient_data",
                "mttr_seconds": mttr_s,
                "mttr_status": "observed" if mttr_s is not None else "insufficient_data",
                "predictive_maintenance": predictive,
            },
        }
