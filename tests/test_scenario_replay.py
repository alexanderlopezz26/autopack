import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from autopack import scenario_replay
from servidor_hmi import crear_servidor


EXAMPLE = Path(__file__).resolve().parents[1] / "docs/examples/centering-deadline.json"
SAMPLE = {"ms": 0, "IR1": 100, "IR2": 3000, "IR6": 3000, "IR7": 3000, "SP": 900}


def test_deadline_preview_reproduces_trace():
    data = scenario_replay.decode(EXAMPLE.read_bytes())
    result = scenario_replay.run(data)
    assert result == scenario_replay.run(data)
    assert result["outcome_terminal"] and result["outcome"] == "FALLO"
    assert result["ignored_samples"] == 1
    assert [event["seconds"] for event in result["events"]] == [4.1, 64.099, 64.1]
    assert [event["stage_elapsed"] for event in result["events"]] == [0, 59.999, 0]
    assert result["alarm"]["code"] == "stage_timeout"
    assert result["alarm"]["stage"] == "CENTRADO"
    final = result["events"][-1]
    assert final["sensors"]["IR2"] == 100
    assert final["actuators"]["MB"] == "DETENIDO"


def test_incomplete_and_combined_fault():
    def run(*samples):
        return scenario_replay.run({"version": 1, "samples": list(samples)})

    result = run(SAMPLE)
    assert result["outcome"] == "CENTRADO" and not result["outcome_terminal"]
    assert result["alarm"] is None
    result = run(SAMPLE, SAMPLE | {"ms": 1, "IR2": 100, "blocked": "MB", "emergency": True})
    assert result["alarm"]["code"] == "actuator_blocked"
    assert result["events"][-1]["blocked"] == "MB"
    assert result["events"][-1]["emergency"] is True


@pytest.mark.parametrize("patch", [
    {"ms": -1}, {"ms": 900_001}, {"ms": 0.0}, {"ms": True}, {"ms": float("inf")},
    {"IR1": float("nan")}, {"IR2": 4096}, {"SP": -1}, {"IR7": True},
    {"blocked": "other"}, {"emergency": 1}, {"command": "start"},
])
def test_invalid_fields(patch):
    with pytest.raises(ValueError, match="Muestra 1"):
        scenario_replay.run({"version": 1, "samples": [SAMPLE | patch]})


@pytest.mark.parametrize("samples", [
    [], [SAMPLE] * 129, [SAMPLE, SAMPLE],
    [SAMPLE | {"ms": 1}, SAMPLE], [{"ms": 0}],
    [SAMPLE, SAMPLE | {"ms": 1, "emergency": True}, SAMPLE | {"ms": 2, "SP": -1}],
])
def test_validates_entire_sequence_before_running(samples):
    with pytest.raises(ValueError):
        scenario_replay.run({"version": 1, "samples": samples})


@pytest.mark.parametrize("raw", [b"{", b'"\xff"', b'{"version":1,"version":1}', b"[" * 1100])
def test_malformed_document(raw):
    with pytest.raises(ValueError):
        scenario_replay.decode(raw)


def test_preview_http_isolated_from_live_and_history(tmp_path):
    recipe = tmp_path / "recipe.csv"
    recipe.write_bytes((EXAMPLE.parents[2] / "datos/simulacion_hmi.csv").read_bytes())
    server, live, stop, lock = crear_servidor(0, tmp_path, config_path=recipe)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, raw=None):
        req = Request(f"http://127.0.0.1:{server.server_port}{path}", raw, {"Content-Type": "application/json"})
        with urlopen(req, timeout=4) as response:
            return json.load(response)

    try:
        with lock:
            live.reloj = lambda: 10.0
            live.iniciar("fixture")
        initial = request("/api/estado")
        history = request("/api/diagnostics")
        assert initial["activo"]
        endpoint = "/api/diagnostics/preview"
        # Pause live ticks so autonomous CSV logging cannot change the byte comparison.
        with lock:
            files = {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()}
            assert request(endpoint, EXAMPLE.read_bytes())["alarm"]["code"] == "stage_timeout"
            for raw in (b"{", b" " * (scenario_replay.MAX_BYTES + 1)):
                with pytest.raises(HTTPError) as error:
                    request(endpoint, raw)
                assert error.value.code == 400
            assert {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()} == files
        assert request("/api/estado") == initial
        assert request("/api/diagnostics") == history
    finally:
        stop.set()
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        with lock:
            live.cerrar()
