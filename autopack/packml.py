"""ISA-TR88.00.02 / PackML mapping and transition diagnostics layer.

Preserves AutoPack's native 16-state discrete sequence model and terminal states
while exposing a standardized PackML view (operating modes, unit states, tag
structure, allowed/rejected transitions, dwell/timeout diagnostics, and alarms).
This is an engineering mapping layer and does not claim formal OMAC/ISA machine
certification.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

STANDARD_REFERENCE = "ISA-TR88.00.02 / OMAC PackML (engineering mapping, non-certified)"

PACKML_STATE_CODES: dict[str, int] = {
    "UNDEFINED": 0,
    "CLEARING": 1,
    "STOPPED": 2,
    "STARTING": 3,
    "IDLE": 4,
    "SUSPENDED": 5,
    "EXECUTE": 6,
    "STOPPING": 7,
    "ABORTING": 8,
    "ABORTED": 9,
    "HOLDING": 10,
    "HELD": 11,
    "UNHOLDING": 12,
    "SUSPENDING": 13,
    "UNSUSPENDING": 14,
    "RESETTING": 15,
    "COMPLETING": 16,
    "COMPLETE": 17,
}

PACKML_MODES: dict[str, int] = {
    "AUTOMATIC": 1,
    "MANUAL": 2,
    "SEMI_AUTOMATIC": 3,
    "MAINTENANCE": 4,
}

# Complete 16-state sequence + supervisory/terminal mapping to PackML.
AUTOPACK_TO_PACKML: dict[str, dict[str, Any]] = {
    "APAGADO": {
        "packml_state": "STOPPED",
        "sequence_step": 0,
        "phase": "stopped",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "ESPERA", "trigger": "start_cycle", "guard": "mode != MAINTENANCE and no pending alarm"},
        ],
    },
    "ESPERA_VISION": {
        "packml_state": "IDLE",
        "sequence_step": 1,
        "phase": "wait",
        "waiting_for": "vision",
        "timeout_s": 60.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "ESPERA", "trigger": "stable_label_detected", "guard": "vision.estable in CATEGORIAS"},
            {"to": "EMERGENCIA", "trigger": "emergency_stop", "guard": "always"},
        ],
    },
    "ESPERA_RETIRO": {
        "packml_state": "IDLE",
        "sequence_step": 16,
        "phase": "exit",
        "waiting_for": "vision",
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "ESPERA_VISION", "trigger": "box_removed", "guard": "vision.estable == 'nada'"},
            {"to": "EMERGENCIA", "trigger": "emergency_stop", "guard": "always"},
        ],
    },
    "ESPERA": {
        "packml_state": "IDLE",
        "sequence_step": 1,
        "phase": "wait",
        "waiting_for": "IR1",
        "timeout_s": 60.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "CENTRADO", "trigger": "IR1_detected", "guard": "IR1 < 400 and MB not blocked"},
            {"to": "CLASIFICAR", "trigger": "IR2_already_centered", "guard": "IR2 < 400"},
            {"to": "FALLO", "trigger": "timeout_or_fault", "guard": "dt >= 60s or emergency or actuator_blocked"},
        ],
    },
    "CENTRADO": {
        "packml_state": "EXECUTE",
        "sequence_step": 2,
        "phase": "transport",
        "waiting_for": "IR2",
        "timeout_s": 60.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "CLASIFICAR", "trigger": "IR2_detected", "guard": "IR2 < 400"},
            {"to": "FALLO", "trigger": "timeout_or_fault", "guard": "dt >= 60s or emergency or MB blocked or link_loss"},
        ],
    },
    "CLASIFICAR": {
        "packml_state": "EXECUTE",
        "sequence_step": 3,
        "phase": "inspection",
        "waiting_for": "vision",
        "timeout_s": None,
        "dwell_s": 0.0,
        "allowed_transitions": [
            {"to": "PRESION", "trigger": "inspection_accept", "guard": "valid color and AL not blocked"},
            {"to": "RECHAZADO", "trigger": "inspection_reject", "guard": "inspection.decision == 'reject'"},
            {"to": "REVISION", "trigger": "inspection_review", "guard": "inspection.decision == 'review'"},
            {"to": "FALLO", "trigger": "unknown_or_missing_label", "guard": "color not in CATEGORIAS or AL blocked"},
        ],
    },
    "PRESION": {
        "packml_state": "EXECUTE",
        "sequence_step": 4,
        "phase": "clamp",
        "waiting_for": "SP",
        "timeout_s": 90.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "BRAZO_AVANCE", "trigger": "SP_threshold_reached", "guard": "SP >= umbral and ST not blocked"},
            {"to": "FALLO", "trigger": "timeout_or_fault", "guard": "dt >= 90s or emergency or AL/ST blocked"},
        ],
    },
    "BRAZO_AVANCE": {
        "packml_state": "EXECUTE",
        "sequence_step": 5,
        "phase": "film",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 1.0,
        "allowed_transitions": [
            {"to": "ESPERA_FILM", "trigger": "arm_advance_complete", "guard": "dt >= 1.0s"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or ST blocked"},
        ],
    },
    "ESPERA_FILM": {
        "packml_state": "EXECUTE",
        "sequence_step": 6,
        "phase": "film",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 2.0,
        "allowed_transitions": [
            {"to": "SOLTAR", "trigger": "film_dwell_complete", "guard": "dt >= 2.0s and S1 not blocked"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or S1 blocked"},
        ],
    },
    "SOLTAR": {
        "packml_state": "EXECUTE",
        "sequence_step": 7,
        "phase": "film",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 0.1,
        "allowed_transitions": [
            {"to": "BRAZO_RETORNO", "trigger": "servo_released", "guard": "dt >= 0.1s and ST not blocked"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or ST blocked"},
        ],
    },
    "BRAZO_RETORNO": {
        "packml_state": "EXECUTE",
        "sequence_step": 8,
        "phase": "film",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 1.0,
        "allowed_transitions": [
            {"to": "ESPERA_GIRO", "trigger": "arm_home_complete", "guard": "dt >= 1.0s"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or ST blocked"},
        ],
    },
    "ESPERA_GIRO": {
        "packml_state": "EXECUTE",
        "sequence_step": 9,
        "phase": "wrap",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 1.0,
        "allowed_transitions": [
            {"to": "GIRO", "trigger": "wrap_dwell_complete", "guard": "dt >= 1.0s and ME not blocked"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or ME blocked"},
        ],
    },
    "GIRO": {
        "packml_state": "EXECUTE",
        "sequence_step": 10,
        "phase": "wrap",
        "waiting_for": "IR7",
        "timeout_s": 600.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "SUJETAR_FILM", "trigger": "target_turns_reached", "guard": "vueltas >= objetivo_vueltas and SP >= umbral"},
            {"to": "FALLO", "trigger": "grip_loss_timeout_or_fault", "guard": "SP < umbral or dt >= 600s or ME/S1 blocked"},
        ],
    },
    "SUJETAR_FILM": {
        "packml_state": "EXECUTE",
        "sequence_step": 11,
        "phase": "cut",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 0.5,
        "allowed_transitions": [
            {"to": "CORTE", "trigger": "clamp_closed_dwell", "guard": "dt >= 0.5s and HN not blocked"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or HN blocked"},
        ],
    },
    "CORTE": {
        "packml_state": "EXECUTE",
        "sequence_step": 12,
        "phase": "cut",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": 2.0,
        "allowed_transitions": [
            {"to": "ESPERA_BAJADA", "trigger": "cut_dwell_complete", "guard": "dt >= 2.0s"},
            {"to": "FALLO", "trigger": "emergency_or_blocked", "guard": "emergency or HN blocked"},
        ],
    },
    "ESPERA_BAJADA": {
        "packml_state": "EXECUTE",
        "sequence_step": 13,
        "phase": "release",
        "waiting_for": "IR2_free",
        "timeout_s": None,
        "dwell_s": 1.0,
        "allowed_transitions": [
            {"to": "BAJADA", "trigger": "descent_interlock_ok", "guard": "dt >= 1.0s and IR2 >= 400 and AL not blocked"},
            {"to": "FALLO", "trigger": "IR2_stuck_on", "guard": "dt >= 1.0s and IR2 < 400"},
        ],
    },
    "BAJADA": {
        "packml_state": "EXECUTE",
        "sequence_step": 14,
        "phase": "release",
        "waiting_for": "IR2",
        "timeout_s": 60.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "ESPERA_SALIDA", "trigger": "IR2_return_confirmed", "guard": "IR2 < 400"},
            {"to": "FALLO", "trigger": "timeout_or_fault", "guard": "dt >= 60s or emergency or AL blocked"},
        ],
    },
    "ESPERA_SALIDA": {
        "packml_state": "EXECUTE",
        "sequence_step": 15,
        "phase": "exit",
        "waiting_for": "IR6_free",
        "timeout_s": None,
        "dwell_s": 0.5,
        "allowed_transitions": [
            {"to": "SALIDA", "trigger": "exit_clear_start_conveyor", "guard": "dt >= 0.5s and IR6 >= 400 and MB not blocked"},
            {"to": "FALLO", "trigger": "IR6_occupied_or_blocked", "guard": "dt >= 0.5s and (IR6 < 400 or MB blocked)"},
        ],
    },
    "SALIDA": {
        "packml_state": "COMPLETING",
        "sequence_step": 16,
        "phase": "exit",
        "waiting_for": "IR6",
        "timeout_s": 60.0,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "FINALIZADO", "trigger": "IR6_exit_confirmed", "guard": "IR6 < 400"},
            {"to": "FALLO", "trigger": "timeout_or_fault", "guard": "dt >= 60s or emergency or MB blocked"},
        ],
    },
    "FINALIZADO": {
        "packml_state": "COMPLETE",
        "sequence_step": 16,
        "phase": "terminal",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset", "guard": "operator reset"},
            {"to": "ESPERA", "trigger": "next_batch_box", "guard": "automatic CSV batch or webcam"},
        ],
    },
    "FALLO": {
        "packml_state": "ABORTED",
        "sequence_step": 0,
        "phase": "terminal",
        "waiting_for": "recovery",
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset_after_clear", "guard": "acknowledge -> clear -> reset"},
        ],
    },
    "EMERGENCIA": {
        "packml_state": "ABORTED",
        "sequence_step": 0,
        "phase": "terminal",
        "waiting_for": "recovery",
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset_after_clear", "guard": "emergency cleared and operator reset"},
        ],
    },
    "RECHAZADO": {
        "packml_state": "HELD",
        "sequence_step": 3,
        "phase": "terminal",
        "waiting_for": "quality_disposition",
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset_after_hold", "guard": "quality hold acknowledged and reset"},
        ],
    },
    "REVISION": {
        "packml_state": "HELD",
        "sequence_step": 3,
        "phase": "terminal",
        "waiting_for": "quality_review",
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset_after_review", "guard": "review acknowledged and reset"},
        ],
    },
    "RETENIDO": {
        "packml_state": "HELD",
        "sequence_step": 0,
        "phase": "terminal",
        "waiting_for": "quality_disposition",
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset_after_hold", "guard": "hold cleared and reset"},
        ],
    },
    "DETENIDO": {
        "packml_state": "STOPPED",
        "sequence_step": 0,
        "phase": "terminal",
        "waiting_for": None,
        "timeout_s": None,
        "dwell_s": None,
        "allowed_transitions": [
            {"to": "APAGADO", "trigger": "reset", "guard": "operator reset"},
        ],
    },
}

SEQUENCE_STATES: tuple[str, ...] = (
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
)

RECOVERY_ACTION_TO_PACKML: dict[str, str] = {
    "acknowledge": "CLEARING",
    "clear": "CLEARING",
    "reset": "RESETTING",
}


def map_state(stage: str) -> dict[str, Any]:
    """Return the ISA-TR88.00.02 / PackML mapping for an AutoPack stage."""
    info = AUTOPACK_TO_PACKML.get(stage)
    if info is None:
        return {
            "autopack_state": stage,
            "packml_state": "UNDEFINED",
            "packml_code": PACKML_STATE_CODES["UNDEFINED"],
            "sequence_step": 0,
            "phase": "unknown",
            "waiting_for": None,
            "timeout_s": None,
            "dwell_s": None,
            "allowed_transitions": [],
        }
    packml_name = info["packml_state"]
    return {
        "autopack_state": stage,
        "packml_state": packml_name,
        "packml_code": PACKML_STATE_CODES[packml_name],
        "sequence_step": info["sequence_step"],
        "phase": info["phase"],
        "waiting_for": info["waiting_for"],
        "timeout_s": info["timeout_s"],
        "dwell_s": info["dwell_s"],
        "allowed_transitions": [
            {
                **t,
                "packml_to": AUTOPACK_TO_PACKML.get(t["to"], {}).get("packml_state", "UNDEFINED"),
            }
            for t in info["allowed_transitions"]
        ],
    }


def is_legal_transition(from_stage: str, to_stage: str) -> bool:
    """Return True if transitioning directly from from_stage to to_stage is legal."""
    if from_stage == to_stage:
        return True
    info = AUTOPACK_TO_PACKML.get(from_stage)
    if info is None:
        return False
    allowed = {item["to"] for item in info["allowed_transitions"]}
    return to_stage in allowed


def resolve_packml_mode(runtime_mode: str | None, *, maintenance_active: bool = False) -> tuple[str, int]:
    """Map AutoPack runtime mode and maintenance interlock to PackML operating mode."""
    if maintenance_active:
        return "MAINTENANCE", PACKML_MODES["MAINTENANCE"]
    normalized = str(runtime_mode or "manual").strip().lower()
    if normalized == "csv":
        return "AUTOMATIC", PACKML_MODES["AUTOMATIC"]
    if normalized == "semi_automatic":
        return "SEMI_AUTOMATIC", PACKML_MODES["SEMI_AUTOMATIC"]
    return "MANUAL", PACKML_MODES["MANUAL"]


@dataclass
class StateDiagnosticsTracker:
    """Tracks state entry times, allowed transitions, and rejected commands/transitions."""

    max_entries: int = 40
    last_stage: str = "APAGADO"
    stage_entered_monotonic: float = 0.0
    transitions: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=40))
    rejected: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=40))

    def observe(self, stage: str, now_monotonic: float, *, reason: str = "state_change") -> None:
        if stage != self.last_stage:
            prev_info = map_state(self.last_stage)
            next_info = map_state(stage)
            self.transitions.append({
                "at": datetime.now(UTC).isoformat(),
                "from_state": self.last_stage,
                "to_state": stage,
                "packml_from": prev_info["packml_state"],
                "packml_to": next_info["packml_state"],
                "reason": reason,
                "allowed": True,
            })
            self.last_stage = stage
            self.stage_entered_monotonic = now_monotonic

    def record_rejection(self, current_stage: str, requested_action: str, reason: str,
                         *, requested_target: str | None = None) -> dict[str, Any]:
        entry = {
            "at": datetime.now(UTC).isoformat(),
            "current_state": current_stage,
            "packml_state": map_state(current_stage)["packml_state"],
            "requested_action": requested_action,
            "requested_target": requested_target,
            "reason": reason,
            "allowed": False,
        }
        self.rejected.append(entry)
        return entry

    def evaluate_command(
        self,
        current_stage: str,
        command: str,
        *,
        mode: str = "MANUAL",
        activo: bool = False,
        emergencia: bool = False,
        has_pending_alarm: bool = False,
        record: bool = False,
    ) -> dict[str, Any]:
        """Evaluate whether a supervisory command is allowed in the current state/mode."""
        cmd = str(command or "").strip().lower()
        mapping = map_state(current_stage)
        allowed = True
        target = None
        reason = "Transición permitida por el modelo de control."

        if cmd in ("start", "iniciar", "simular"):
            target = "ESPERA"
            if mode == "MAINTENANCE":
                allowed = False
                reason = "Arranque rechazado: la celda está en modo MAINTENANCE."
            elif has_pending_alarm:
                allowed = False
                reason = "Arranque rechazado: existe una alarma pendiente sin completar acknowledge -> clear -> reset."
            elif emergencia or current_stage in ("FALLO", "EMERGENCIA", "RECHAZADO", "REVISION", "FINALIZADO"):
                allowed = False
                reason = f"Arranque rechazado en estado {current_stage} ({mapping['packml_state']}): restablece primero."
            elif activo or current_stage != "APAGADO":
                allowed = False
                reason = f"Arranque rechazado: ya existe un ciclo activo en {current_stage}."
        elif cmd in ("reset", "restablecer"):
            target = "APAGADO"
            if activo:
                allowed = False
                reason = f"Restablecimiento rechazado en {current_stage}: detén el ciclo antes de restablecer."
        elif cmd in ("stop", "parar", "emergency_stop"):
            target = "EMERGENCIA"
            if emergencia:
                allowed = False
                reason = "Paro de emergencia ya activo."
        elif cmd in ("manual_io", "entradas"):
            target = current_stage
            if mode == "AUTOMATIC":
                allowed = False
                reason = "Entradas manuales rechazadas en modo AUTOMATIC (CSV)."
            elif emergencia:
                allowed = False
                reason = "Entradas manuales rechazadas bajo paro de emergencia."
        else:
            allowed = False
            reason = f"Comando desconocido: {command}"

        if not allowed and record:
            self.record_rejection(current_stage, cmd, reason, requested_target=target)

        return {
            "allowed": allowed,
            "command": cmd,
            "current_state": current_stage,
            "packml_state": mapping["packml_state"],
            "target_state": target,
            "packml_target": map_state(target)["packml_state"] if target else None,
            "reason": reason,
        }


def build_packml_diagnostics(
    *,
    stage: str,
    runtime_mode: str = "manual",
    activo: bool = False,
    emergencia: bool = False,
    time_in_state_s: float = 0.0,
    cycle_seconds: float = 0.0,
    vueltas: int = 0,
    objetivo_vueltas: int = 5,
    fault: dict[str, Any] | None = None,
    motivo: str = "",
    maintenance_active: bool = False,
    tracker: StateDiagnosticsTracker | None = None,
    pending_alarm: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the standardized PackML tag tree and state-transition diagnostic report."""
    mapping = map_state(stage)
    mode_name, mode_code = resolve_packml_mode(runtime_mode, maintenance_active=maintenance_active)
    elapsed = round(max(0.0, float(time_in_state_s)), 3)
    timeout_s = mapping["timeout_s"]
    deadline_remaining = round(max(0.0, timeout_s - elapsed), 3) if timeout_s is not None and activo else None

    alarms: list[dict[str, Any]] = []
    if fault:
        alarms.append({
            "code": fault.get("code", "controller_error"),
            "component": fault.get("component", "controller"),
            "stage": fault.get("stage", stage),
            "message": fault.get("condition", motivo),
            "severity": "high",
            "active": True,
        })
    elif emergencia:
        alarms.append({
            "code": "emergency_stop",
            "component": "controller",
            "stage": stage,
            "message": motivo or "Paro de emergencia activo",
            "severity": "high",
            "active": True,
        })
    if pending_alarm:
        alarms.append({
            "code": pending_alarm.get("code", "diagnostic_alarm"),
            "component": pending_alarm.get("component", "controller"),
            "stage": pending_alarm.get("stage", stage),
            "message": pending_alarm.get("condition", ""),
            "severity": pending_alarm.get("severity", "high"),
            "active": bool(pending_alarm.get("active", True)),
        })

    rejected_list = list(tracker.rejected) if tracker else []
    recent_transitions = list(tracker.transitions) if tracker else []
    has_pending = bool(pending_alarm)

    command_matrix = {
        cmd: (
            tracker.evaluate_command(
                stage,
                cmd,
                mode=mode_name,
                activo=activo,
                emergencia=emergencia,
                has_pending_alarm=has_pending,
                record=False,
            )
            if tracker
            else StateDiagnosticsTracker().evaluate_command(
                stage,
                cmd,
                mode=mode_name,
                activo=activo,
                emergencia=emergencia,
                has_pending_alarm=has_pending,
                record=False,
            )
        )
        for cmd in ("start", "stop", "reset", "manual_io")
    }

    return {
        "standard": STANDARD_REFERENCE,
        "autopack_state": stage,
        "packml_state": mapping["packml_state"],
        "packml_code": mapping["packml_code"],
        "mode": mode_name,
        "mode_code": mode_code,
        "sequence": {
            "step": mapping["sequence_step"],
            "total_steps": len(SEQUENCE_STATES),
            "phase": mapping["phase"],
            "waiting_for": mapping["waiting_for"],
            "vueltas": vueltas,
            "objetivo_vueltas": objetivo_vueltas,
            "cycle_seconds": round(float(cycle_seconds), 3),
            "active": bool(activo),
        },
        "time_in_state_s": elapsed,
        "timeout_s": timeout_s,
        "deadline_remaining_s": deadline_remaining,
        "allowed_transitions": mapping["allowed_transitions"],
        "command_evaluation": command_matrix,
        "recent_transitions": recent_transitions[-10:],
        "rejected_transitions": rejected_list[-10:],
        "last_rejected_transition": rejected_list[-1] if rejected_list else None,
        "alarms": alarms,
        "tags": {
            "Status": {
                "UnitModeCurrent": mode_code,
                "UnitModeCurrentName": mode_name,
                "StateCurrent": mapping["packml_code"],
                "StateCurrentName": mapping["packml_state"],
                "SubStateName": stage,
                "SubStateStep": mapping["sequence_step"],
                "CurMachSpeed": 1.0 if activo and mapping["packml_state"] == "EXECUTE" else 0.0,
            },
            "Admin": {
                "StateTimeSeconds": elapsed,
                "AlarmCount": len(alarms),
                "StopReason": motivo if (emergencia or fault or stage in ("FALLO", "DETENIDO")) else "",
            },
        },
    }


def full_state_model_catalog() -> dict[str, Any]:
    """Return the complete documented 16+terminal AutoPack <-> PackML mapping table."""
    return {
        "standard": STANDARD_REFERENCE,
        "sequence_states": [map_state(state) for state in SEQUENCE_STATES],
        "supervisory_and_terminal_states": [
            map_state(state)
            for state in ("APAGADO", "FINALIZADO", "FALLO", "RECHAZADO", "REVISION", "RETENIDO", "DETENIDO", "EMERGENCIA")
        ],
        "packml_modes": PACKML_MODES,
        "packml_state_codes": PACKML_STATE_CODES,
        "recovery_mapping": RECOVERY_ACTION_TO_PACKML,
    }
