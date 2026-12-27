"""Tests for ISA-TR88.00.02 / PackML mapping and transition diagnostics."""

from autopack.packml import (
    PACKML_MODES,
    PACKML_STATE_CODES,
    SEQUENCE_STATES,
    StateDiagnosticsTracker,
    build_packml_diagnostics,
    full_state_model_catalog,
    is_legal_transition,
    map_state,
    resolve_packml_mode,
)


def test_all_16_sequence_states_and_terminals_map_to_valid_packml():
    assert len(SEQUENCE_STATES) == 16
    catalog = full_state_model_catalog()
    assert len(catalog["sequence_states"]) == 16
    for idx, entry in enumerate(catalog["sequence_states"], start=1):
        assert entry["sequence_step"] == idx
        assert entry["packml_state"] in PACKML_STATE_CODES
        assert entry["packml_code"] == PACKML_STATE_CODES[entry["packml_state"]]
        assert entry["allowed_transitions"]

    assert map_state("ESPERA")["packml_state"] == "IDLE"
    assert map_state("GIRO")["packml_state"] == "EXECUTE"
    assert map_state("SALIDA")["packml_state"] == "COMPLETING"
    assert map_state("FINALIZADO")["packml_state"] == "COMPLETE"
    assert map_state("FALLO")["packml_state"] == "ABORTED"
    assert map_state("EMERGENCIA")["packml_state"] == "ABORTED"
    assert map_state("RECHAZADO")["packml_state"] == "HELD"
    assert map_state("REVISION")["packml_state"] == "HELD"
    assert map_state("DETENIDO")["packml_state"] == "STOPPED"


def test_transition_legality_and_rejected_command_diagnostics():
    assert is_legal_transition("ESPERA", "CENTRADO")
    assert is_legal_transition("PRESION", "BRAZO_AVANCE")
    assert is_legal_transition("SALIDA", "FINALIZADO")
    assert not is_legal_transition("ESPERA", "CORTE")
    assert not is_legal_transition("CENTRADO", "GIRO")
    assert not is_legal_transition("FINALIZADO", "CORTE")

    tracker = StateDiagnosticsTracker()
    tracker.observe("ESPERA", 1.0, reason="start")
    tracker.observe("CENTRADO", 2.0, reason="IR1")
    assert len(tracker.transitions) == 2

    # Starting in MAINTENANCE mode must be rejected and logged with reason.
    res_maint = tracker.evaluate_command("APAGADO", "start", mode="MAINTENANCE", record=True)
    assert not res_maint["allowed"]
    assert "MAINTENANCE" in res_maint["reason"]

    # Starting while a fault/alarm is pending must be rejected.
    res_alarm = tracker.evaluate_command("APAGADO", "start", mode="MANUAL", has_pending_alarm=True, record=True)
    assert not res_alarm["allowed"]
    assert "acknowledge" in res_alarm["reason"]

    # Manual I/O during AUTOMATIC (CSV) mode must be rejected.
    res_io = tracker.evaluate_command("CENTRADO", "manual_io", mode="AUTOMATIC", activo=True, record=True)
    assert not res_io["allowed"]
    assert "AUTOMATIC" in res_io["reason"]

    # Reset while active must be rejected.
    res_reset = tracker.evaluate_command("GIRO", "reset", mode="MANUAL", activo=True, record=True)
    assert not res_reset["allowed"]
    assert len(tracker.rejected) == 4


def test_build_packml_diagnostics_contains_tags_timing_and_alarms():
    mode_name, mode_code = resolve_packml_mode("csv", maintenance_active=False)
    assert (mode_name, mode_code) == ("AUTOMATIC", PACKML_MODES["AUTOMATIC"])
    assert resolve_packml_mode("csv", maintenance_active=True) == ("MAINTENANCE", PACKML_MODES["MAINTENANCE"])

    tracker = StateDiagnosticsTracker()
    tracker.observe("GIRO", 10.0, reason="wrap_start")
    diag = build_packml_diagnostics(
        stage="GIRO",
        runtime_mode="csv",
        activo=True,
        time_in_state_s=4.5,
        cycle_seconds=12.5,
        vueltas=3,
        objetivo_vueltas=5,
        tracker=tracker,
    )
    assert diag["packml_state"] == "EXECUTE"
    assert diag["mode"] == "AUTOMATIC"
    assert diag["sequence"]["step"] == 10
    assert diag["sequence"]["waiting_for"] == "IR7"
    assert diag["time_in_state_s"] == 4.5
    assert diag["deadline_remaining_s"] == 595.5
    assert diag["tags"]["Status"]["StateCurrentName"] == "EXECUTE"
    assert diag["tags"]["Status"]["SubStateName"] == "GIRO"
    assert "non-certified" in diag["standard"]
