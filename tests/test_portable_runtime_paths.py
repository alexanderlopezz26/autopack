import importlib
import json
from http.server import HTTPServer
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
