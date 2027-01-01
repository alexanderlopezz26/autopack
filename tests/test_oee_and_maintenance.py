"""Tests for Objective 6 (Real OEE + filters) and Objective 7 (Maintenance & Diagnostics)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from autopack.diagnostics import Diagnostics
from autopack.hmi import SistemaHMI
from autopack.maintenance import MaintenanceStore
from autopack.production_oee import ProductionOEE, ideal_cycle_seconds
from autopack.simulacion import leer_configuracion

RECIPE = Path(__file__).resolve().parents[1] / "datos/simulacion_hmi.csv"


def test_oee_reports_no_fake_data_when_empty(tmp_path):
    store = ProductionOEE(tmp_path)
    summary = store.summary()
    assert summary["has_data"] is False
    assert summary["data_origin"] == "simulated_runtime"
    assert summary["availability_pct"] is None
    assert summary["performance_pct"] is None
    assert summary["quality_pct"] is None
    assert summary["overall_pct"] is None
    assert summary["production"]["total_cycles"] == 0


def test_oee_math_and_period_batch_shift_filters(tmp_path):
    store = ProductionOEE(tmp_path)
    now = datetime(2026, 12, 27, 15, 0, 0, tzinfo=UTC)
    ideal = ideal_cycle_seconds(leer_configuracion(RECIPE))
    assert ideal == 23.1

    # Batch A, Shift T1: 2 good cycles (25.0s each), 1 rejected (25.0s), 1 fault stop (25.0s downtime).
    # run_seconds = 75.0, downtime = 25.0 -> planned = 100.0 -> Availability = 75.0%
    # ideal_sum = 3 * 23.1 = 69.3 / 75.0 -> Performance = 92.4%
    # Quality = 2 / 3 -> 66.7%
    # OEE = 75.0 * 92.4 * 66.7 / 10000 = 46.2%
    for idx in range(2):
        store.record_cycle(
            cycle_id=f"c-good-{idx}",
            outcome="FINALIZADO",
            cycle_seconds=25.0,
            ideal_seconds=ideal,
            batch_id="LOT-A",
            shift="T1",
            ended_at=(now - timedelta(hours=1)).isoformat(),
        )
    store.record_cycle(
        cycle_id="c-rej-1",
        outcome="RECHAZADO",
        cycle_seconds=25.0,
        ideal_seconds=ideal,
        batch_id="LOT-A",
        shift="T1",
        fault_code="missing_label",
        fault_component="vision",
        ended_at=(now - timedelta(hours=1)).isoformat(),
    )
    store.record_cycle(
        cycle_id="c-fault-1",
        outcome="FALLO",
        cycle_seconds=25.0,
        ideal_seconds=ideal,
        downtime_seconds=25.0,
        batch_id="LOT-A",
        shift="T1",
        fault_code="actuator_blocked",
        fault_component="MB",
        stop_reason="Actuador MB bloqueado",
        ended_at=(now - timedelta(hours=1)).isoformat(),
    )
    # Batch B, Shift T2, older (10 days ago): 1 good cycle.
    store.record_cycle(
        cycle_id="c-old-1",
        outcome="FINALIZADO",
        cycle_seconds=23.1,
        ideal_seconds=ideal,
        batch_id="LOT-B",
        shift="T2",
        ended_at=(now - timedelta(days=10)).isoformat(),
    )

    s_a = store.summary(period="24h", batch="LOT-A", shift="T1", now=now)
    assert s_a["has_data"] is True
    assert s_a["availability_pct"] == 75.0
    assert s_a["performance_pct"] == 92.4
    assert s_a["quality_pct"] == 66.7
    assert s_a["overall_pct"] == 46.2
    assert s_a["production"] == {"total_cycles": 4, "good": 2, "rejected": 1, "review": 0, "failed_stops": 1}
    assert s_a["stops"]["count"] == 1
    assert s_a["stops"]["downtime_seconds"] == 25.0
    assert s_a["cycle_time"]["mean_seconds"] == 25.0

    # Filter to 7d excludes the 10-day-old LOT-B cycle.
    s_b_7d = store.summary(period="7d", batch="LOT-B", now=now)
    assert s_b_7d["has_data"] is False

    # Filter to 30d includes LOT-B cycle with 100% OEE.
    s_b_30d = store.summary(period="30d", batch="LOT-B", shift="T2", now=now)
    assert s_b_30d["has_data"] is True
    assert s_b_30d["overall_pct"] == 100.0
    assert "oee" in s_b_30d["formulas"] and "units" in s_b_30d["formulas"]

    csv_text = store.export_csv(period="24h", batch="LOT-A", shift="T1", now=now)
    lines = [line for line in csv_text.splitlines() if line.strip()]
    assert len(lines) == 5  # header + 4 LOT-A cycles
    assert "cycle_id,started_at,ended_at,batch_id" in lines[0]
    assert "LOT-A" in lines[1]


def test_maintenance_diagnostics_interventions_and_no_fake_rul(tmp_path):
    diag = Diagnostics(tmp_path, RECIPE)
    # Trigger two MB faults to test recurring alarm detection + recovery MTTR.
    for _ in range(2):
        cid = str(uuid4())
        diag.start({"id": cid, "scenario": "conveyor_blocked"})
        diag.recover({"id": cid, "action": "acknowledge"})
        diag.recover({"id": cid, "action": "clear"})
        diag.recover({"id": cid, "action": "reset"})
    diag.start({"id": str(uuid4()), "scenario": "normal"})

    maint = MaintenanceStore(tmp_path)
    mode = maint.set_mode(active=True, technician="Ing. Lopez", reason="Inspección de banda MB")
    assert mode["active"] is True

    intervention = maint.log_intervention({
        "technician": "Ing. Lopez",
        "component": "MB",
        "intervention_type": "inspection",
        "duration_minutes": 12.5,
        "notes": "Limpieza de rodillo motriz y verificación de relé GPIO13.",
    })
    assert intervention["component"] == "MB"

    overview = maint.overview()
    assert overview["maintenance_mode"]["active"] is True
    assert len(overview["fault_history"]) == 2
    assert len(overview["interventions"]) == 1
    assert len(overview["recurring_alarms"]) == 1
    assert overview["recurring_alarms"][0]["component"] == "MB"
    assert overview["recurring_alarms"][0]["count"] == 2

    mb_entry = next(c for c in overview["by_component"] if c["id"] == "MB")
    assert mb_entry["status"] == "recurring_fault"
    assert mb_entry["intervention_count"] == 1
    assert mb_entry["runbook"] is not None

    # Predictive maintenance MUST NOT invent RUL with only 3 cycles.
    pred = overview["indicators"]["predictive_maintenance"]
    assert pred["status"] == "insufficient_data"
    assert pred["data_sufficient"] is False
    assert pred["rul_estimate"] is None
    assert overview["indicators"]["mttr_status"] == "observed"
    assert overview["indicators"]["mtbf_status"] == "observed"


def test_hmi_maintenance_mode_blocks_start_and_records_rejection(tmp_path):
    system = SistemaHMI(tmp_path)
    try:
        system.set_maintenance_mode(True)
        with pytest.raises(ValueError, match="MAINTENANCE"):
            system.iniciar("op-1")
        state = system.estado()
        assert state["packml"]["mode"] == "MAINTENANCE"
        assert state["packml"]["last_rejected_transition"] is not None
        assert "MAINTENANCE" in state["packml"]["last_rejected_transition"]["reason"]
    finally:
        system.cerrar()
