import json
import os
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
            html = response.read().decode()
            assert 'aria-controls="vista-operations"' in html
            assert 'aria-controls="vista-configuracion"' in html
            assert html.index('id="vista-configuracion"') > html.index('id="vista-operations"')
            assert 'id="operations-connection-form"' not in html[html.index('id="vista-operations"'):html.index('id="vista-configuracion"')]
            assert 'id="operations-connection-form"' in html
            assert 'id="operations-db-password"' in html
            assert 'id="settings-controller-state"' in html
            assert 'id="settings-db-state"' in html
            assert '<details id="operations-connection-details">' in html
            assert 'id="cal-profile-quality"' in html
            assert 'id="calibration-workspace"' in html
            assert 'id="walkthrough-machine"' in html
            assert 'id="diagnostics-machine-host"' in html
            assert 'id="diagnostics-machine" viewBox=' not in html
            assert html.count('id="walkthrough-machine"') == 1
            assert 'id="process-operating-help"' in html
            assert 'src="/autopack-logo.png"' in html
            assert "Preparar PostgreSQL paso a paso" in html
        with urlopen(f"{base}/station-diagram.js", timeout=3) as response:
            assert response.status == 200
            assert "cloneNode(true)" in response.read().decode()
        with urlopen(f"{base}/autopack-logo.png", timeout=3) as response:
            assert response.read().startswith(b"\x89PNG\r\n\x1a\n")
        with urlopen(f"{base}/api/estado", timeout=3) as response:
            assert not json.load(response)["operations_configured"]
        with urlopen(f"{base}/api/operations/config", timeout=3) as response:
            config = json.load(response)
            assert config["configured"] is False
            assert config["remember_supported"] == (os.name == "nt")
        with pytest.raises(HTTPError) as error:
            urlopen(f"{base}/api/operations/status", timeout=3)
        with error.value as response:
            assert response.status == 503
            assert json.load(response)["code"] == "not_configured"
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
        operations_js = (BASE / "hmi/operations.js").read_text(encoding="utf-8")
        assert "·" not in operations_js
        assert "AutoPack |" in (BASE / "hmi/app.js").read_text(encoding="utf-8")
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


def test_postgresql_connection_activates_operations_only_after_schema_check(tmp_path, monkeypatch):
    import autopack.operations as operations_module

    created = []

    scenario = {"value": "schema"}

    class FakeOperations:
        def __init__(self, dsn):
            created.append(dsn)

        def check_schema(self):
            return None

    monkeypatch.setattr(operations_module, "Operations", FakeOperations)
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    payload = {"host": "127.0.0.1", "port": "5432", "database": "autopack",
               "user": "operator", "password": "never-return-this", "sslmode": "disable"}
    request = Request(f"{base}/api/operations/connect", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=3) as response:
            result = json.load(response)
            assert response.status == 200
        assert result == {"connected": True, "remembered": False}
        assert "never-return-this" not in json.dumps(result)
        assert len(created) == 1
        with urlopen(f"{base}/api/operations/status", timeout=3) as response:
            assert json.load(response) == {"connected": True}
        with urlopen(f"{base}/api/estado", timeout=3) as response:
            assert json.load(response)["operations_configured"]
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_postgresql_connection_rejects_remote_plaintext_and_missing_schema(tmp_path, monkeypatch):
    import autopack.operations as operations_module

    scenario = {"value": "schema"}

    class FakeOperations:
        def __init__(self, dsn):
            self.dsn = dsn

        def check_schema(self):
            if scenario["value"] == "schema":
                raise operations_module.SchemaNotReady(("orders",))
            raise operations_module.psycopg.OperationalError("password private-value was rejected")

    monkeypatch.setattr(operations_module, "Operations", FakeOperations)
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    payload = {"host": "db.example", "port": "5432", "database": "autopack",
               "user": "operator", "password": "private-value", "sslmode": "disable"}
    request = Request(f"{base}/api/operations/connect", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=3)
        with error.value as response:
            assert response.status == 400
            assert "solo se puede desactivar" in json.load(response)["error"]
        payload.update(host="127.0.0.1", sslmode="disable")
        request = Request(f"{base}/api/operations/connect", data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=3)
        with error.value as response:
            result = json.load(response)
            assert response.status == 409
            assert result["code"] == "schema_missing"
            assert "private-value" not in json.dumps(result)
        scenario["value"] = "connection"
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=3)
        with error.value as response:
            result = json.load(response)
            assert response.status == 503
            assert result["code"] == "connection_failed"
            assert "private-value" not in json.dumps(result)
        with urlopen(f"{base}/api/estado", timeout=3) as response:
            assert not json.load(response)["operations_configured"]
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_postgresql_connection_can_be_remembered_without_returning_credentials(tmp_path, monkeypatch):
    import autopack.operations as operations_module
    import autopack.local_credentials as credential_store

    saved = []

    class FakeOperations:
        def __init__(self, dsn):
            self.dsn = dsn

        def check_schema(self):
            return None

    monkeypatch.setattr(operations_module, "Operations", FakeOperations)
    monkeypatch.setattr(credential_store, "save_dsn", saved.append)
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    payload = {"host": "127.0.0.1", "port": "55432", "database": "autopack",
               "user": "operator", "password": "never-return-this", "sslmode": "disable",
               "remember": True}
    request = Request(f"{base}/api/operations/connect", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=3) as response:
            result = json.load(response)
        assert result == {"connected": True, "remembered": True}
        assert len(saved) == 1
        assert "never-return-this" in saved[0]
        assert "never-return-this" not in json.dumps(result)
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_windows_credential_store_protects_and_restores_dsn(tmp_path):
    import os

    from autopack.local_credentials import load_dsn, save_dsn

    if os.name != "nt":
        pytest.skip("Windows DPAPI is available only on Windows")
    path = tmp_path / "connection.dpapi"
    secret_dsn = "host=127.0.0.1 port=55432 dbname=autopack user=autopack_app password=private-test-value"
    save_dsn(secret_dsn, path)
    assert path.read_bytes() != secret_dsn.encode()
    assert load_dsn(path) == secret_dsn
