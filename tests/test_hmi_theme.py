from threading import Thread
from urllib.request import urlopen

from servidor_hmi import crear_servidor


def test_theme_selector_and_assets_are_served(tmp_path):
    server, system, stop, lock = crear_servidor(0, tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base, timeout=3) as response:
            html = response.read().decode("utf-8")
            assert response.status == 200

        assert html.index('src="/theme.js"') < html.index('href="/styles.css"')
        assert html.index('href="/styles.css"') < html.index('href="/themes.css"')
        assert '<link rel="icon" type="image/png" href="/autopack-logo.png">' in html
        assert 'id="theme-select"' in html
        assert '<option value="system">Sistema</option>' in html
        assert '<option value="light">Claro</option>' in html
        assert '<option value="dark">Oscuro</option>' in html

        with urlopen(f"{base}/styles.css", timeout=3) as response:
            styles_css = response.read().decode("utf-8")
        assert ".controles-hmi { position: static; top: auto;" in styles_css

        with urlopen(f"{base}/theme.js", timeout=3) as response:
            theme_js = response.read().decode("utf-8")
            assert "text/javascript" in response.headers.get("Content-Type", "")
        assert "prefers-color-scheme: dark" in theme_js
        assert "autopack.theme.preference" in theme_js
        assert "localStorage.setItem" in theme_js
        assert "document.cookie" in theme_js
        assert "Max-Age=31536000; SameSite=Lax" in theme_js
        assert 'preference === "system"' in theme_js

        with urlopen(f"{base}/themes.css", timeout=3) as response:
            theme_css = response.read().decode("utf-8")
            assert "text/css" in response.headers.get("Content-Type", "")
        assert 'html[data-theme="light"]' in theme_css
        assert 'html[data-theme="light"] .pestanas button[aria-selected="true"] svg' in theme_css
        assert "--diag-ground: #f3f6f9" in theme_css
        assert "prefers-reduced-motion" in theme_css
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)
