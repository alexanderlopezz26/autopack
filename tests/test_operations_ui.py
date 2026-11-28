import json
from threading import Thread
from urllib.request import urlopen

from servidor_hmi import crear_servidor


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
