from threading import Thread
from urllib.request import urlopen

from servidor_hmi import crear_servidor


def test_guided_walkthrough_is_bound_to_the_live_hmi_state(tmp_path):
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base, timeout=3) as response:
            html = response.read().decode("utf-8")
        with urlopen(base + "/app.js", timeout=3) as response:
            app = response.read().decode("utf-8")
        with urlopen(base + "/walkthrough.js", timeout=3) as response:
            walkthrough = response.read().decode("utf-8")
        with urlopen(base + "/styles.css", timeout=3) as response:
            styles = response.read().decode("utf-8")

        for key in ("IR1", "IR2", "IR7", "IR6", "SP", "vision", "MB", "AL", "ME", "ST", "S1", "HN"):
            assert f'data-walkthrough-key="{key}"' in html
        for element in (
            'id="walkthrough-play"',
            'id="walkthrough-sensors"',
            'id="walkthrough-actuators"',
            'id="quality-demo-summary"',
        ):
            assert element in html

        assert 'new CustomEvent("autopack:statechange"' in app
        assert 'addEventListener("autopack:statechange"' in walkthrough
        assert "state.actuadores" in walkthrough
        assert "state.sensores" in walkthrough
        assert "prefers-reduced-motion: reduce" in styles
        assert ".walkthrough-box" in styles
        assert "#diagnostics-box" in styles
        assert "box-shadow: none;" in styles
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)
