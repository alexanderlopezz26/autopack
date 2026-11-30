import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from autopack import experiments
from servidor_hmi import crear_servidor


RECIPE = Path(__file__).resolve().parents[1] / "datos/simulacion_hmi.csv"
BATCH = {"scenarios": ["normal", "conveyor_blocked"], "repetitions": 2, "candidate": {"vueltas": 3}}


def test_matched_batches_are_deterministic():
    comparison = experiments.compare(RECIPE, BATCH)
    assert comparison == experiments.compare(RECIPE, BATCH)
    base, candidate = comparison["baseline"], comparison["candidate"]
    assert base["recipe"]["vueltas"] == 5
    assert candidate["recipe"] == base["recipe"] | {"vueltas": 3}
    for profile, seconds, rotation in [(base, 23.15, 10), (candidate, 21.2, 6)]:
        metrics = profile["metrics"]
        assert metrics["outcomes"] == {"FINALIZADO": 2, "FALLO": 2}
        assert metrics["alarms_by_code"] == {"actuator_blocked": 2}
        assert metrics["scenarios"]["normal"]["mean_seconds"] == seconds
        assert metrics["scenarios"]["conveyor_blocked"]["mean_seconds"] == 1
        assert metrics["stage_seconds"]["GIRO"] == rotation
        normal = metrics["scenarios"]["normal"]["mean_stage_seconds"]
        blocked = metrics["scenarios"]["conveyor_blocked"]["mean_stage_seconds"]
        assert normal["GIRO"] == rotation / BATCH["repetitions"]
        assert sum(normal.values()) == pytest.approx(seconds)
        assert sum(blocked.values()) == pytest.approx(1)
        assert "GIRO" not in blocked
        assert sum(metrics["stage_seconds"].values()) == pytest.approx(metrics["simulated_seconds"])
        assert metrics["completed_per_simulated_hour"] == round(7200 / metrics["simulated_seconds"], 2)
    same = experiments.compare(RECIPE, BATCH | {"candidate": {}})
    assert same["baseline"] == same["candidate"]


@pytest.mark.parametrize("changes", [
    {"scenarios": []}, {"scenarios": ["normal", "normal"]}, {"scenarios": [[]]},
    {"repetitions": True}, {"repetitions": 4}, {"candidate": {"usar_ia": 1}},
    {"candidate": {"vueltas": 1.5}}, {"candidate": {"presion_sp_s": float("nan")}},
])
def test_invalid_experiment_is_rejected(changes):
    with pytest.raises(ValueError):
        experiments.compare(RECIPE, BATCH | changes)


def test_http_experiment_slot_and_live_isolation(tmp_path, monkeypatch):
    entered = threading.Event()
    proceed = threading.Event()
    real_compare = experiments.compare

    def delayed(*args):
        entered.set()
        assert proceed.wait(timeout=5)
        return real_compare(*args)

    monkeypatch.setattr(experiments, "compare", delayed)
    server, live, stop, lock = crear_servidor(0, tmp_path)
    listener = threading.Thread(target=server.serve_forever, daemon=True)
    listener.start()
    endpoint = f"http://127.0.0.1:{server.server_port}"

    def request(path, data=None, origin=None):
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        body = json.dumps(data).encode() if data is not None else None
        with urlopen(Request(endpoint + path, data=body, headers=headers), timeout=6) as response:
            return json.load(response)

    path = "/api/diagnostics/experiments"
    try:
        assert request(path)["parameters"]["vueltas"]["default"] == 5
        with pytest.raises(HTTPError) as denied:
            request(path, BATCH, origin="https://example.invalid")
        assert denied.value.code == 403 and not entered.is_set()
        fault_id = str(uuid4())
        request("/api/diagnostics/start", {"id": fault_id, "scenario": "conveyor_blocked"})
        with lock:
            live.reloj = lambda: 100.0
            live.iniciar("fixture")
        before_live = request("/api/estado")
        before_history = request("/api/diagnostics")
        assert before_live["activo"] and before_history["pending"] == fault_id
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(request, path, BATCH)
            try:
                assert entered.wait(timeout=4)
                with pytest.raises(HTTPError) as conflict:
                    request(path, BATCH)
                assert conflict.value.code == 409
                assert request("/api/estado") == before_live
            finally:
                proceed.set()
            assert first.result(timeout=6)["source"] == "simulation"
        assert request("/api/estado") == before_live
        assert request("/api/diagnostics") == before_history
        with pytest.raises(HTTPError) as invalid:
            request(path, BATCH | {"candidate": {"vueltas": 101}})
        assert invalid.value.code == 400
        assert request(path, BATCH)["candidate"]["metrics"]["cycles"] == 4
    finally:
        stop.set()
        server.shutdown()
        listener.join(timeout=5)
        with lock:
            live.cerrar()
        server.server_close()
