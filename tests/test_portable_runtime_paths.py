import importlib
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from autopack import paths


def test_portable_data_root_is_external_and_development_defaults_are_unchanged(monkeypatch, tmp_path):
    monkeypatch.delenv("AUTOPACK_DATA_DIR", raising=False)
    assert paths.get_data_root() == paths.APP_ROOT
    assert paths.get_local_data_root() == paths.APP_ROOT / ".autopack-local"

    selected = tmp_path / "AutoPack user data"
    monkeypatch.setenv("AUTOPACK_DATA_DIR", str(selected))
    assert paths.get_data_root() == selected
    assert paths.get_local_data_root() == selected


def test_local_credentials_follow_the_selected_portable_data_root(monkeypatch, tmp_path):
    selected = tmp_path / "per-user-data"
    monkeypatch.setenv("AUTOPACK_DATA_DIR", str(selected))

    import autopack.local_credentials as credentials
    importlib.reload(credentials)
    try:
        assert credentials.CONFIG_PATH == selected / "postgres-connection.dpapi"
    finally:
        monkeypatch.delenv("AUTOPACK_DATA_DIR", raising=False)
        importlib.reload(credentials)


def test_launcher_shutdown_endpoint_requires_the_ephemeral_token(tmp_path):
    from servidor_hmi import crear_servidor

    token = "only-this-launcher-knows-this-token"
    server, system, stop, lock = crear_servidor(
        0, tmp_path / "records", calibration_base=tmp_path, shutdown_token=token
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{server.server_port}/api/shutdown"
    try:
        rejected = Request(
            endpoint,
            data=json.dumps({"token": "wrong"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as error:
            urlopen(rejected, timeout=3)
        assert error.value.code == 403

        accepted = Request(
            endpoint,
            data=json.dumps({"token": token}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(accepted, timeout=3) as response:
            assert response.status == 200
            assert json.load(response) == {"status": "stopping"}
        thread.join(timeout=3)
        assert not thread.is_alive()
    finally:
        if thread.is_alive():
            server.shutdown()
            thread.join(timeout=3)
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()


def test_unreadable_dpapi_blob_is_quarantined_without_deleting_the_ciphertext(tmp_path):
    from autopack.local_credentials import _quarantine_unreadable

    path = tmp_path / "postgres-connection.dpapi"
    ciphertext = b"opaque-machine-bound-ciphertext"
    path.write_bytes(ciphertext)

    backup = _quarantine_unreadable(path)

    assert backup is not None
    assert not path.exists()
    assert backup.name.startswith("postgres-connection.dpapi.unreadable-")
    assert backup.read_bytes() == ciphertext


def test_local_credentials_resolve_data_root_dynamically_without_reload(monkeypatch, tmp_path):
    import autopack.local_credentials as credentials

    first = tmp_path / "first-data"
    second = tmp_path / "second-data"
    monkeypatch.setenv("AUTOPACK_DATA_DIR", str(first))
    assert credentials._default_config_path() == first / "postgres-connection.dpapi"
    assert credentials.load_dsn() is None

    monkeypatch.setenv("AUTOPACK_DATA_DIR", str(second))
    assert credentials._default_config_path() == second / "postgres-connection.dpapi"
    assert credentials.load_dsn() is None


def test_launcher_does_not_leak_secrets_in_command_line_or_smoke_diagnostics():
    launcher = (paths.APP_ROOT / "launcher" / "Program.cs").read_text(encoding="utf-8")

    assert 'start.Environment.Remove(name);' in launcher
    assert 'start.Environment["AUTOPACK_SHUTDOWN_TOKEN"] = token;' in launcher
    assert 'WriteDiagnostic("TOKEN' not in launcher
    assert '--shutdown-token' not in launcher


def test_hmi_vision_falls_back_to_bundled_default_model(monkeypatch, tmp_path):
    from autopack.hmi import SistemaHMI

    user_data = tmp_path / "user-data"
    bundled_root = tmp_path / "bundled-app"
    bundled_model = bundled_root / "modelos" / "cajas"
    bundled_model.mkdir(parents=True)
    (bundled_model / "labels.txt").write_text("0 Rojo\n", encoding="utf-8")
    (bundled_model / "keras_model.h5").write_bytes(b"placeholder")

    monkeypatch.setenv("AUTOPACK_DATA_DIR", str(user_data))
    monkeypatch.setattr("autopack.hmi.APP_ROOT", bundled_root)

    captured = []

    class DummyCamera:
        def cerrar(self):
            pass

    def factory(model_dir):
        captured.append(model_dir)
        return DummyCamera()

    system = SistemaHMI(tmp_path / "records", fabrica_camara=factory)
    try:
        system.configurar_ia(True)
        assert captured == [bundled_model]
    finally:
        system.cerrar()


def test_remote_tunnel_pin_authentication_csrf_and_shutdown_isolation(tmp_path):
    from http.client import HTTPConnection
    from servidor_hmi import crear_servidor

    admin_token = "admin-only-loopback-token"
    remote_host = "demo-autopack.trycloudflare.com"
    pin = "654321"
    server, system, stop, lock = crear_servidor(
        0, tmp_path / "records", calibration_base=tmp_path, shutdown_token=admin_token
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port
    try:
        # 1. Remote host rejected before enabling
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/estado", headers={"Host": remote_host})
        assert conn.getresponse().status == 403
        conn.close()

        # 2. Configure remote tunnel from loopback with admin token
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        body = json.dumps({"token": admin_token, "enabled": True, "host": remote_host, "pin": pin}).encode()
        conn.request("POST", "/api/remote/configure", body=body,
                     headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        conn.close()

        # 3. Remote requests without X-Forwarded-Proto: https are rejected with 426
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/", headers={"Host": remote_host})
        assert conn.getresponse().status == 426
        conn.close()

        # Unauthenticated HTTPS remote GET / redirects to /remote-login; /api/estado returns 401
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/", headers={"Host": remote_host, "X-Forwarded-Proto": "https"})
        resp = conn.getresponse()
        assert resp.status == 302
        assert resp.getheader("Location") == "/remote-login"
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/estado", headers={"Host": remote_host, "X-Forwarded-Proto": "https"})
        assert conn.getresponse().status == 401
        conn.close()

        # 4. Wrong PIN returns 401; valid PIN returns 200 + HttpOnly Secure session cookie
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/remote/login", body=json.dumps({"pin": "000000"}).encode(),
                     headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Origin": f"https://{remote_host}", "Content-Type": "application/json"})
        assert conn.getresponse().status == 401
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/remote/login", body=json.dumps({"pin": pin}).encode(),
                     headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Origin": f"https://{remote_host}", "Content-Type": "application/json"})
        resp = conn.getresponse()
        assert resp.status == 200
        set_cookie = resp.getheader("Set-Cookie") or ""
        assert "autopack_remote_session=" in set_cookie
        assert "HttpOnly" in set_cookie and "Secure" in set_cookie
        cookie_pair = set_cookie.split(";", 1)[0]
        conn.close()

        # 5. Authenticated remote GET succeeds
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/estado", headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Cookie": cookie_pair})
        assert conn.getresponse().status == 200
        conn.close()

        # 6. Remote POST to /api/shutdown is ALWAYS blocked (403)
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/shutdown", body=json.dumps({"token": admin_token}).encode(),
                     headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Origin": f"https://{remote_host}",
                              "Cookie": cookie_pair, "Content-Type": "application/json"})
        assert conn.getresponse().status == 403
        conn.close()

        # 7. Disabling remote tunnel immediately blocks previous session
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        body = json.dumps({"token": admin_token, "enabled": False}).encode()
        conn.request("POST", "/api/remote/configure", body=body,
                     headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/estado", headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Cookie": cookie_pair})
        assert conn.getresponse().status == 403
        conn.close()
    finally:
        server.shutdown()
        thread.join(timeout=3)
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()


def test_settings_api_updates_simulation_vision_and_hides_remote_pin_externally(tmp_path):
    from http.client import HTTPConnection
    from servidor_hmi import crear_servidor

    admin_token = "settings-admin-token"
    remote_host = "settings-test.trycloudflare.com"
    pin = "246810"
    server, system, stop, lock = crear_servidor(
        0, tmp_path / "records", calibration_base=tmp_path, shutdown_token=admin_token
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port
    local_host = f"127.0.0.1:{port}"
    try:
        # Update simulation parameters and verify /api/estado reflects vueltas & umbral immediately and on /api/iniciar
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/settings/simulation",
                     body=json.dumps({"vueltas": 10, "umbral_presion": 1200}).encode(),
                     headers={"Host": local_host, "Content-Type": "application/json"})
        resp = conn.getresponse()
        assert resp.status == 200
        assert json.loads(resp.read())["simulation"]["vueltas"] == 10
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/estado", headers={"Host": local_host})
        idle_state = json.loads(conn.getresponse().read())
        assert idle_state["objetivo"] == 10
        assert idle_state["umbral"] == 1200
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/iniciar",
                     body=json.dumps({"cliente": "test-client", "ia": False}).encode(),
                     headers={"Host": local_host, "Content-Type": "application/json"})
        started_state = json.loads(conn.getresponse().read())
        assert started_state["objetivo"] == 10
        assert started_state["umbral"] == 1200
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/parar", body=b"{}",
                     headers={"Host": local_host, "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/restablecer", body=b"{}",
                     headers={"Host": local_host, "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        conn.close()

        # Update vision confidence threshold
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/settings/vision",
                     body=json.dumps({"confidence_threshold": 0.88, "active_profile": "default"}).encode(),
                     headers={"Host": local_host, "Content-Type": "application/json"})
        resp = conn.getresponse()
        assert resp.status == 200
        assert json.loads(resp.read())["vision"]["confidence_threshold"] == 0.88
        assert system.confidence_threshold == 0.88
        conn.close()

        # Enable remote tunnel and verify PIN is visible locally ONLY
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/remote/configure",
                     body=json.dumps({"token": admin_token, "enabled": True, "host": remote_host, "pin": pin}).encode(),
                     headers={"Host": local_host, "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/settings", headers={"Host": local_host})
        local_settings = json.loads(conn.getresponse().read())
        assert local_settings["remote"]["pin"] == pin
        assert local_settings["remote"]["can_manage"] is True
        conn.close()

        # Login remotely and check /api/settings does NOT leak PIN
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/api/remote/login", body=json.dumps({"pin": pin}).encode(),
                     headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Origin": f"https://{remote_host}", "Content-Type": "application/json"})
        cookie_pair = (conn.getresponse().getheader("Set-Cookie") or "").split(";", 1)[0]
        conn.close()

        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/api/settings", headers={"Host": remote_host, "X-Forwarded-Proto": "https", "Cookie": cookie_pair})
        remote_settings = json.loads(conn.getresponse().read())
        assert remote_settings["remote"]["pin"] is None
        assert remote_settings["remote"]["can_manage"] is False
        conn.close()
    finally:
        server.shutdown()
        thread.join(timeout=3)
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
