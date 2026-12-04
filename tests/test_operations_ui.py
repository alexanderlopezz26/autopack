import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from servidor_hmi import BASE, crear_servidor


def test_operations_demo_via_http_without_postgresql(tmp_path):
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base, timeout=3) as response:
            assert 'aria-controls="vista-operations"' in response.read().decode()
        with urlopen(f"{base}/api/estado", timeout=3) as response:
            assert not json.load(response)["operations_configured"]
        with urlopen(f"{base}/api/quality/demo", timeout=5) as response:
            demo = json.load(response)
        assert demo["source"] == "synthetic_fixture"
        assert [
            (sample["id"], sample["inspection"]["reason"], sample["outcome"])
            for sample in demo["samples"]
        ] == [
            ("correct", "within_tolerance", "completed"),
            ("missing", "missing_label", "rejected"),
            ("shifted", "misplaced_label", "rejected"),
            ("tilted", "misplaced_label", "rejected"),
        ]
        assert all(sample["png"].startswith("iVBORw0KGgo") for sample in demo["samples"])
        assert system.inventario.resumen()["total"] == 0
        assert not system.activo
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_hmi_csv_uses_configured_input_files(tmp_path):
    config = tmp_path / "recipe.csv"
    boxes = tmp_path / "boxes.csv"
    records = tmp_path / "records"
    recipe = (BASE / "datos/simulacion_hmi.csv").read_text(encoding="utf-8")
    config.write_text(recipe.replace("salida_ir6_s,2", 'salida_ir6_s,"2'), encoding="utf-8")
    boxes.write_text("color\nverde\n", encoding="utf-8")
    server, system, stop, lock = crear_servidor(0, records, config_path=config, boxes_path=boxes)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request = Request(f"http://127.0.0.1:{server.server_port}/api/simular",
                      data=b'{"cliente":"test","ia":false}',
                      headers={"Content-Type": "application/json"})
    try:
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=3)
        with error.value as response:
            assert response.code == 400
            assert "recipe.csv" in json.load(response)["error"]
        assert not records.exists()
        config.write_text(recipe, encoding="utf-8")
        with urlopen(request, timeout=3) as response:
            assert json.load(response)["activo"]
        with lock:
            assert system.etiqueta == "verde"
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)

def test_hmi_secondary_navigation_assets_are_served(tmp_path):
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base, timeout=3) as response:
            html = response.read().decode()
        with urlopen(f"{base}/navigation.js", timeout=3) as response:
            navigation = response.read().decode()
        with urlopen(f"{base}/styles.css", timeout=3) as response:
            styles = response.read().decode()

        for view in (
            "operations-view-inspection",
            "operations-view-quality",
            "operations-view-rework",
            "operations-view-release",
            "operations-view-orders",
            "diagnostics-view-bench",
            "diagnostics-view-metrics",
            "diagnostics-view-lab",
        ):
            assert f'id="{view}"' in html

        assert 'data-subview-group="operations"' in html
        assert 'data-subview-group="diagnostics"' in html
        assert 'id="diagnostics-view-replay"' not in html
        assert 'id="diagnostics-replay"' in html
        assert html.index('class="diagnostics-workspace"') < html.index('id="diagnostics-replay"') < html.index('id="diagnostics-view-metrics"')
        assert "autopack:subviewchange" in navigation
        assert ".subnav-button[aria-selected=\"true\"]" in styles
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)
