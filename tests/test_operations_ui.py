import json
import os
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

import servidor_hmi
from autopack.postgres_service import PostgresServiceResult
from servidor_hmi import BASE, crear_servidor


@pytest.fixture(autouse=True)
def prevent_real_postgresql_service_changes(monkeypatch):
    monkeypatch.setattr(servidor_hmi, "ensure_postgres_for_dsn",
                        lambda dsn: PostgresServiceResult("not_applicable"))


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
            assert 'id="operations-saved-connection"' in html
            assert 'id="operations-reconnect"' in html
            assert 'id="operations-forget-connection"' in html
            assert 'id="operations-adopt-local-port"' in html
            assert 'id="cal-profile-quality"' in html
            assert 'id="calibration-workspace"' in html
            assert 'id="cal-add-class-title">Añadir un tipo de caja' in html
            assert 'id="walkthrough-machine"' in html
            assert 'class="walkthrough-component walkthrough-hilo-corte"' in html
            assert 'viewBox="0 0 960 320"' in html
            assert 'x="477" y="130" text-anchor="middle">PRESIÓN' in html
            assert 'x="690" y="110">HN' in html
            assert 'x="690" y="145">ST' in html
            assert 'x="55" y="226">MB' in html
            assert 'cx="110" cy="205" r="6"' in html
            assert 'x="110" y="225" text-anchor="middle">IR1' in html
            assert 'x="360" y="225" text-anchor="middle">IR2' in html
            assert 'x="588" y="225" text-anchor="middle">IR7' in html
            assert 'x="865" y="225" text-anchor="middle">IR6' in html
            assert 'cy="270" r="5"' in html
            assert 'y="300">Entrada' in html
            assert 'id="diagnostics-machine-host"' in html
            assert 'id="diagnostics-machine" viewBox=' not in html
            assert html.count('id="walkthrough-machine"') == 1
            assert 'id="process-operating-help"' in html
            assert 'src="/autopack-logo.png"' in html
            assert "Preparar PostgreSQL paso a paso" in html
        with urlopen(f"{base}/station-diagram.js", timeout=3) as response:
            assert response.status == 200
            station_script = response.read().decode()
            assert "cloneNode(true)" in station_script
            assert 'classList.add("diagnostics-station")' in station_script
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
        assert "reconnectSaved(true)" in operations_js
        assert "15000" in operations_js
        assert "reconnect-local-instance" in operations_js
        assert "Se detectó una instancia local en otro puerto; espera la confirmación para probarla." in operations_js
        styles = (BASE / "hmi/styles.css").read_text(encoding="utf-8")
        assert ".presion-titulo .indicador" in styles
        assert 'grid-template: "station console" auto / minmax(0, 2fr) minmax(295px, .8fr)' in styles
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


def test_saved_connection_profiles_are_limited_sanitized_and_reconnectable(monkeypatch):
    import autopack.local_credentials as credential_store

    storage = {"payload": None}
    monkeypatch.setattr(credential_store, "_read_protected", lambda path: storage["payload"])
    monkeypatch.setattr(credential_store, "_write_protected",
                        lambda payload, path: storage.__setitem__("payload", payload))
    for index in range(6):
        credential_store.save_dsn(
            f"host=127.0.0.1 port={5432 + index} dbname=pack_{index} user=operator password=private-{index}")

    profiles = credential_store.list_connections()
    assert len(profiles) == 5
    assert profiles[0]["database"] == "pack_5"
    assert "dsn" not in profiles[0]
    assert "password" not in json.dumps(profiles)
    assert credential_store.load_connection(profiles[0]["id"]).endswith("password=private-5")

    removed = profiles[2]["id"]
    credential_store.forget_dsn(connection_id=removed)
    assert all(profile["id"] != removed for profile in credential_store.list_connections())


def test_legacy_single_connection_is_read_and_migrated_to_profile_list(monkeypatch):
    import autopack.local_credentials as credential_store

    storage = {"payload": b"host=127.0.0.1 port=55432 dbname=autopack user=operator password=old-secret"}
    monkeypatch.setattr(credential_store, "_read_protected", lambda path: storage["payload"])
    monkeypatch.setattr(credential_store, "_write_protected",
                        lambda payload, path: storage.__setitem__("payload", payload))

    profile = credential_store.list_connections()[0]
    assert profile["id"] == "saved-1"
    assert profile["database"] == "autopack"
    assert "old-secret" not in json.dumps(profile)
    credential_store.save_dsn("host=127.0.0.1 port=55433 dbname=autopack_lab user=operator password=new-secret")
    assert credential_store.load_dsn().endswith("password=new-secret")
    assert len(credential_store.list_connections()) == 2


def test_saved_connection_api_reconnects_without_returning_dsn(tmp_path, monkeypatch):
    import autopack.operations as operations_module
    import autopack.local_credentials as credential_store

    profile = {"id": "safe-profile-id", "label": "autopack — operator@127.0.0.1:55432",
               "host": "127.0.0.1", "port": "55432", "database": "autopack", "user": "operator"}
    secret_dsn = "host=127.0.0.1 port=55432 dbname=autopack user=operator password=private-value"
    saved = []

    class FakeOperations:
        def __init__(self, dsn):
            assert dsn == secret_dsn

        def check_schema(self):
            return None

    monkeypatch.setattr(operations_module, "Operations", FakeOperations)
    monkeypatch.setattr(credential_store, "list_connections", lambda: [profile])
    monkeypatch.setattr(credential_store, "load_connection", lambda profile_id: secret_dsn
                        if profile_id == profile["id"] else None)
    monkeypatch.setattr(credential_store, "save_dsn", saved.append)
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{base}/api/operations/config", timeout=3) as response:
            config = json.load(response)
        assert config["connections"] == [profile]
        assert "private-value" not in json.dumps(config)

        request = Request(f"{base}/api/operations/reconnect", data=json.dumps(
            {"profile_id": profile["id"]}).encode(), headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=3) as response:
            result = json.load(response)
        assert result == {"connected": True, "profile_id": profile["id"]}
        assert "private-value" not in json.dumps(result)
        assert saved == [secret_dsn]
        with urlopen(f"{base}/api/operations/status", timeout=3) as response:
            assert json.load(response) == {"connected": True}
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_reconnect_reports_detected_local_postgres_port_without_mutating_saved_profile(tmp_path, monkeypatch):
    from autopack import operations as operations_module

    secret_dsn = "host=127.0.0.1 port=55432 dbname=autopack user=operator password=private-value"
    monkeypatch.setattr(servidor_hmi, "ensure_postgres_for_dsn",
                        lambda dsn: PostgresServiceResult(
                            "port_mismatch", "La instancia local está en el puerto 5432.",
                            service_name="postgresql-x64-18", requested_port=55432, candidate_port=5432))
    monkeypatch.setattr("autopack.local_credentials.load_connection",
                        lambda profile_id: secret_dsn if profile_id == "saved-profile" else None)
    monkeypatch.setattr(operations_module, "Operations",
                        lambda dsn: (_ for _ in ()).throw(AssertionError("No debe probarse el puerto equivocado.")))

    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request = Request(f"http://127.0.0.1:{server.server_port}/api/operations/reconnect",
                      data=json.dumps({"profile_id": "saved-profile"}).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=3)
        with error.value as response:
            result = json.load(response)
            assert response.status == 409
            assert result["code"] == "local_port_mismatch"
            assert result["detected_port"] == 5432
            assert "puerto 5432" in result["error"]
            assert "private-value" not in json.dumps(result)
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_explicit_local_instance_adoption_starts_then_validates_schema_before_saving(tmp_path, monkeypatch):
    from autopack import operations as operations_module
    from psycopg.conninfo import conninfo_to_dict

    secret_dsn = "host=127.0.0.1 port=55432 dbname=autopack user=operator password=private-value sslmode=disable"
    attempts = []
    saved = []
    monkeypatch.setattr("autopack.local_credentials.load_connection",
                        lambda profile_id: secret_dsn if profile_id == "saved-profile" else None)
    monkeypatch.setattr(servidor_hmi, "ensure_postgres_for_dsn", lambda dsn: (
        attempts.append(dsn) or
        (PostgresServiceResult("port_mismatch", "Puerto distinto", candidate_port=5432)
         if "55432" in dsn else PostgresServiceResult("started", "Servicio iniciado", requested_port=5432))
    ))

    class FakeOperations:
        def __init__(self, dsn):
            self.dsn = dsn
            assert "port=5432" in dsn

        def check_schema(self):
            return None

    monkeypatch.setattr(operations_module, "Operations", FakeOperations)
    monkeypatch.setattr("autopack.local_credentials.save_dsn", lambda dsn, preserve_id=None: saved.append((dsn, preserve_id)))

    def profiles():
        values = conninfo_to_dict(saved[-1][0]) if saved else {}
        return [{"id": "new-local-profile", "host": values.get("host"),
                 "port": values.get("port"), "database": values.get("dbname"),
                 "user": values.get("user"), "label": "autopack local"}] if saved else []

    monkeypatch.setattr("autopack.local_credentials.list_connections", profiles)

    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request = Request(f"http://127.0.0.1:{server.server_port}/api/operations/reconnect-local-instance",
                      data=json.dumps({"profile_id": "saved-profile"}).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=3) as response:
            result = json.load(response)
        assert result == {"connected": True, "profile_id": "new-local-profile",
                          "remembered": True, "port": 5432}
        assert len(attempts) == 2
        assert "port=5432" in attempts[1]
        assert len(saved) == 1
        assert "private-value" in saved[0][0]
        assert saved[0][1] == "saved-profile"
        assert "private-value" not in json.dumps(result)
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/operations/status", timeout=3) as response:
            assert json.load(response) == {"connected": True}
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_local_port_adoption_does_not_save_when_schema_is_incomplete(tmp_path, monkeypatch):
    from autopack import operations as operations_module

    secret_dsn = "host=127.0.0.1 port=55432 dbname=autopack user=operator password=private-value"
    saved = []
    monkeypatch.setattr("autopack.local_credentials.load_connection",
                        lambda profile_id: secret_dsn if profile_id == "saved-profile" else None)
    monkeypatch.setattr(servidor_hmi, "ensure_postgres_for_dsn", lambda dsn: (
        PostgresServiceResult("port_mismatch", "Puerto distinto", candidate_port=5432)
        if "55432" in dsn else PostgresServiceResult("started", "Servicio iniciado", requested_port=5432)
    ))

    class IncompleteOperations:
        def __init__(self, dsn):
            self.dsn = dsn

        def check_schema(self):
            raise operations_module.SchemaNotReady(("orders",))

    monkeypatch.setattr(operations_module, "Operations", IncompleteOperations)
    monkeypatch.setattr("autopack.local_credentials.save_dsn", saved.append)

    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request = Request(f"http://127.0.0.1:{server.server_port}/api/operations/reconnect-local-instance",
                      data=json.dumps({"profile_id": "saved-profile"}).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=3)
        with error.value as response:
            result = json.load(response)
            assert response.status == 409
            assert result["code"] == "schema_missing"
            assert result["missing"] == ["orders"]
            assert "private-value" not in json.dumps(result)
        assert saved == []
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_local_port_adoption_keeps_source_profile_when_five_profiles_are_saved(monkeypatch):
    import autopack.local_credentials as credential_store

    storage = {"payload": None}
    monkeypatch.setattr(credential_store, "_read_protected", lambda path: storage["payload"])
    monkeypatch.setattr(credential_store, "_write_protected",
                        lambda payload, path: storage.__setitem__("payload", payload))
    for index in range(5):
        credential_store.save_dsn(
            f"host=127.0.0.1 port={55432 + index} dbname=autopack_{index} user=operator password=secret-{index}")
    before = credential_store.list_connections()
    source = before[-1]
    original_dsn = credential_store.load_connection(source["id"])
    detected_dsn = "host=127.0.0.1 port=5432 dbname=autopack_4 user=operator password=secret-4"

    credential_store.save_dsn(detected_dsn, preserve_id=source["id"])

    after = credential_store.list_connections()
    assert len(after) == 5
    assert after[0]["port"] == "5432"
    assert any(item["id"] == source["id"] for item in after)
    assert credential_store.load_connection(source["id"]) == original_dsn
    assert "secret-4" not in json.dumps(after)
