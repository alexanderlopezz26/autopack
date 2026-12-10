from concurrent.futures import ThreadPoolExecutor
import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from autopack.diagnostics import Diagnostics, RecoveryConflict, run_scenario
from autopack.simulacion import leer_configuracion
from servidor_hmi import crear_servidor


RECIPE = Path(__file__).resolve().parents[1] / "datos/simulacion_hmi.csv"


@pytest.mark.parametrize("scenario,outcome,code,component,seconds", [
    ("normal", "FINALIZADO", None, None, 23.15),
    ("entry_sensor_stuck_off", "FALLO", "stage_timeout", "IR1", 60.0),
    ("center_sensor_stuck_on", "FALLO", "unexpected_sensor_state", "IR2", 16.75),
    ("conveyor_blocked", "FALLO", "actuator_blocked", "MB", 1.0),
    ("slow_pressure", "FALLO", "stage_timeout", "SP", 93.05),
    ("communication_loss", "FALLO", "communication_loss", "input_link", 1.05),
    ("uncertain_vision", "REVISION", "inspection_review", "vision", 3.05),
])
def test_scenario_evidence(scenario, outcome, code, component, seconds):
    recipe = leer_configuracion(RECIPE)
    result = run_scenario(recipe, scenario)
    events = result["events"]
    assert result["seconds"] == seconds
    assert result["outcome"] == events[-1]["stage"] == outcome
    assert events[-1]["seconds"] == seconds
    assert [event["sequence"] for event in events] == list(range(1, len(events) + 1))
    assert [event["seconds"] for event in events] == sorted(event["seconds"] for event in events)
    assert all(event["label"] == "rojo" for event in events)
    assert set(events[-1]["actuators"].values()) == {"DETENIDO", "RETENIDO"}
    assert events == run_scenario(recipe, scenario)["events"]
    if code:
        assert result["alarm"]["code"] == code
        assert result["alarm"]["component"] == component
        assert result["alarm"]["certainty"] == "confirmed_simulated_condition"
    else:
        assert result["alarm"] is None
        assert events[-1]["rounds"] == recipe["vueltas"]
    if outcome == "REVISION":
        assert events[-1]["inspection"]["reason"] == "ambiguous_label"
        assert all(event["actuators"]["AL"] == "DETENIDO" for event in events)


def test_recovery_survives_restart_and_retries(tmp_path):
    store = Diagnostics(tmp_path, RECIPE)
    fault = {"id": str(uuid4()), "scenario": "entry_sensor_stuck_off"}
    normal = {"id": str(uuid4()), "scenario": "normal"}
    original = store.start(fault)
    store = Diagnostics(tmp_path, RECIPE)
    assert store.overview()["pending"] == fault["id"]
    assert store.start(fault) == original
    with pytest.raises(RecoveryConflict):
        store.start(fault | {"scenario": "normal"})
    with pytest.raises(RecoveryConflict):
        store.recover({"id": fault["id"], "action": "reset"})
    for action in ("acknowledge", "clear"):
        data = {"id": fault["id"], "action": action}
        result = store.recover(data)
        assert result == store.recover(data)
        assert result["events"] == original["events"]
        assert result["alarm"]["acknowledged_at"]
        assert result["alarm"]["active"] is (action == "acknowledge")
        with pytest.raises(RecoveryConflict):
            store.start(normal)
    store.recover({"id": fault["id"], "action": "reset"})
    assert store.overview()["pending"] is None
    assert len(store.overview()["cycles"]) == 1
    follow_up = store.start(normal)
    assert follow_up["outcome"] == "FINALIZADO"
    assert follow_up["events"] == run_scenario(leer_configuracion(RECIPE), "normal")["events"]
    metrics = store.overview()["metrics"]
    assert metrics["outcomes"] == {"FINALIZADO": 1, "FALLO": 1}
    assert metrics["alarms_by_code"] == {"stage_timeout": 1}
    assert metrics["mean_completed_seconds"] == 23.15
    assert metrics["completed_per_simulated_hour"] == 43.30
    assert sum(metrics["stage_seconds"].values()) == pytest.approx(83.15)


def test_concurrent_fault_starts_and_bad_recipe(tmp_path):
    store = Diagnostics(tmp_path, tmp_path / "invalid.csv")
    store.recipe_path.write_text("wrong,header\n", encoding="utf-8")
    with pytest.raises(ValueError):
        store.start({"id": str(uuid4()), "scenario": "normal"})
    assert store.overview()["cycles"] == []
    store = Diagnostics(tmp_path, RECIPE)
    start_gate = threading.Barrier(2)

    def start_fault():
        start_gate.wait(timeout=5)
        try:
            return store.start({"id": str(uuid4()), "scenario": "conveyor_blocked"})["id"]
        except RecoveryConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [result for result in pool.map(lambda _: start_fault(), range(2)) if result]
    assert len(results) == 1
    assert store.overview()["pending"] == results[0]
    assert len(store.overview()["cycles"]) == 1


def test_diagnostics_http_remains_isolated_from_live_runtime(tmp_path):
    server, live, stop, lock = crear_servidor(0, tmp_path)
    listener = threading.Thread(target=server.serve_forever, daemon=True)
    listener.start()
    base = f"http://127.0.0.1:{server.server_port}"

    def request(path, data=None, headers=None):
        if data is not None:
            data = json.dumps(data).encode()
        with urlopen(Request(base + path, data=data,
                             headers={"Content-Type": "application/json", **(headers or {})}), timeout=5) as response:
            return json.load(response) if response.headers.get_content_type() == "application/json" else response.read()

    try:
        before = request("/api/estado")
        start = {"id": str(uuid4()), "scenario": "conveyor_blocked"}
        with pytest.raises(HTTPError) as denied:
            request("/api/diagnostics/start", start, {"Origin": "https://example.invalid"})
        assert denied.value.code == 403
        assert request("/api/diagnostics")["cycles"] == []
        fault = request("/api/diagnostics/start", start)
        assert fault["outcome"] == "FALLO"
        with pytest.raises(HTTPError) as blocked:
            request("/api/diagnostics/start", {"id": str(uuid4()), "scenario": "normal"})
        assert blocked.value.code == 409
        with pytest.raises(HTTPError) as invalid:
            request("/api/diagnostics/cycles/invalid")
        assert invalid.value.code == 400
        assert request("/api/diagnostics/cycles/" + fault["id"]) == fault
        html = request("/").decode("utf-8")
        assert html.index('class="diagnostics-workspace"') < html.index('id="diagnostics-replay"')
        assert html.index('id="diagnostics-replay"') < html.index('id="diagnostics-view-metrics"')
        assert 'id="diagnostics-replay-empty"' in html
        assert 'id="diagnostics-replay-controls"' in html
        assert 'id="diagnostics-tab-replay"' not in html
        assert 'id="diagnostics-view-replay"' not in html
        assert b"Static relationships" in request("/architecture")
        assert b"class Controlador" in request("/autopack/controlador.py")
        assert request("/api/estado") == before
        assert list(tmp_path.iterdir()) == [tmp_path / "diagnostics.sqlite3"]
        with lock:
            live.reloj = lambda: 100.0
            live.iniciar("fixture")
        running = request("/api/estado")
        assert running["activo"] and running["etapa"] == "ESPERA"
        assert request("/api/diagnostics/cycles/" + fault["id"]) == fault
        assert request("/api/estado") == running
    finally:
        server.shutdown()
        listener.join(timeout=5)
        stop.set()
        with lock:
            live.cerrar()
        server.server_close()


def test_normal_diagnostic_trace_contains_replayable_sensor_and_actuator_frames():
    result = run_scenario(leer_configuracion(RECIPE), "normal")
    events = result["events"]
    assert len(events) > 2
    assert [event["sequence"] for event in events] == list(range(1, len(events) + 1))
    assert all(set(event["sensors"]) >= {"IR1", "IR2", "IR6", "IR7", "SP"} for event in events)
    assert all(set(event["actuators"]) >= {"MB", "AL", "ME", "ST", "S1", "HN"} for event in events)
    assert any(
        previous["sensors"] != following["sensors"]
        for previous, following in zip(events, events[1:])
    )
    assert any(
        previous["actuators"] != following["actuators"]
        for previous, following in zip(events, events[1:])
    )
