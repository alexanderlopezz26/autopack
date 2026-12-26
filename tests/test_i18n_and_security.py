import json
import subprocess
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from autopack import postgres_service
from servidor_hmi import crear_servidor


def test_i18n_dictionary_parity_and_non_empty():
    repo_root = Path(__file__).resolve().parent.parent
    script = (
        "const fs=require('fs'), vm=require('vm');"
        "const ctx={window:{location:{pathname:'/'},localStorage:{getItem:()=>null,setItem:()=>{}}},"
        "document:{cookie:'',documentElement:{dataset:{}},addEventListener:()=>{},dispatchEvent:()=>{}},"
        "CustomEvent:function(n,o){return {type:n,detail:o&&o.detail};}};"
        "vm.runInNewContext(fs.readFileSync('hmi/i18n.js','utf8'), ctx);"
        "const {DICT, PHRASE_MAP} = ctx.window.AutoPackI18n;"
        "console.log(JSON.stringify({es:Object.keys(DICT.es).sort(),en:Object.keys(DICT.en).sort(),"
        "esEmpty:Object.entries(DICT.es).filter(([,v])=>!String(v).trim()).map(([k])=>k),"
        "enEmpty:Object.entries(DICT.en).filter(([,v])=>!String(v).trim()).map(([k])=>k),"
        "phraseCount:Object.keys(PHRASE_MAP).length,"
        "phraseEmpty:Object.entries(PHRASE_MAP).filter(([k,v])=>!k.trim()||!String(v).trim()).map(([k])=>k)}));"
    )
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["es"] == data["en"]
    assert data["esEmpty"] == []
    assert data["enEmpty"] == []
    assert data["phraseCount"] >= 150
    assert data["phraseEmpty"] == []


def test_hmi_i18n_selectors_security_headers_and_ui_persistence(tmp_path):
    server, system, stop, lock = crear_servidor(0, tmp_path, calibration_base=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base, timeout=3) as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200
            assert resp.headers.get("X-Frame-Options") == "DENY"
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("Referrer-Policy") == "no-referrer"
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "script-src 'self'" in csp
            assert "'unsafe-inline'" not in csp.split("script-src", 1)[1].split(";", 1)[0]

        assert 'src="/i18n.js"' in html
        assert 'id="lang-select"' in html
        assert '<option value="es" data-i18n-ignore>Español</option>' in html
        assert '<option value="en" data-i18n-ignore>English</option>' in html

        with urlopen(f"{base}/remote-login", timeout=3) as resp:
            remote_html = resp.read().decode("utf-8")
            assert resp.status == 200
            assert 'id="lang-select"' in remote_html
            assert 'id="theme-select"' in remote_html
            assert 'src="/remote-login.js"' in remote_html
            assert "<script>" not in remote_html

        req = Request(
            f"{base}/api/settings/ui",
            data=json.dumps({"language": "en", "theme": "dark"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=3) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200
            assert body["ui"] == {"language": "en", "theme": "dark"}

        with urlopen(f"{base}/api/settings", timeout=3) as resp:
            settings_body = json.loads(resp.read().decode("utf-8"))
            assert settings_body["ui"] == {"language": "en", "theme": "dark"}

        bad_req = Request(
            f"{base}/api/settings/ui",
            data=json.dumps({"language": "fr"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as exc:
            urlopen(bad_req, timeout=3)
        assert exc.value.code == 400
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_connect_with_recovery_retries_transient_errors(monkeypatch):
    calls = {"ensure": 0, "check": 0, "sleeps": []}

    def fake_ensure(dsn):
        calls["ensure"] += 1
        return postgres_service.PostgresServiceResult("started", "started")

    def fake_check():
        calls["check"] += 1
        if calls["check"] < 3:
            raise RuntimeError("the database system is starting up")
        return "ok"

    monkeypatch.setattr(postgres_service, "ensure_local_postgres", fake_ensure)
    result, svc = postgres_service.connect_with_recovery(
        "postgresql://user:pass@127.0.0.1:5432/autopack",
        fake_check,
        max_attempts=4,
        base_delay=0.1,
        sleep_fn=lambda d: calls["sleeps"].append(d),
    )
    assert result == "ok"
    assert svc.status == "started"
    assert calls["check"] == 3
    assert len(calls["sleeps"]) == 2


def test_connect_with_recovery_does_not_retry_auth_failure(monkeypatch):
    calls = {"check": 0}
    monkeypatch.setattr(
        postgres_service,
        "ensure_local_postgres",
        lambda dsn: postgres_service.PostgresServiceResult("ready"),
    )

    def fake_check():
        calls["check"] += 1
        raise RuntimeError("password authentication failed for user autopack")

    with pytest.raises(RuntimeError, match="password authentication failed"):
        postgres_service.connect_with_recovery(
            "postgresql://user:pass@127.0.0.1:5432/autopack",
            fake_check,
            max_attempts=4,
            base_delay=0.05,
            sleep_fn=lambda _d: None,
        )
    assert calls["check"] == 1


def test_autopack_https_only_and_web_mode(tmp_path):
    import http.client
    import threading
    from servidor_hmi import crear_servidor

    srv, sistema, detener, _ = crear_servidor(
        0,
        tmp_path / "registros",
        calibration_base=tmp_path,
        https_only=True,
        deployment_mode="web",
        allowed_hosts=["autopack.example.com"],
    )
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    try:
        port = srv.server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        # Plain HTTP redirects 308 to HTTPS and sends HSTS + COOP.
        conn.request("GET", "/", headers={"Host": "autopack.example.com"})
        r1 = conn.getresponse()
        r1.read()
        assert r1.status == 308
        assert r1.getheader("Location") == "https://autopack.example.com/"
        assert "max-age=31536000" in (r1.getheader("Strict-Transport-Security") or "")
        assert r1.getheader("Cross-Origin-Opener-Policy") == "same-origin"

        # /healthz and /readyz stay accessible without redirect.
        conn.request("GET", "/healthz", headers={"Host": "autopack.example.com"})
        r2 = conn.getresponse()
        r2.read()
        assert r2.status == 200

        conn.request("GET", "/readyz", headers={"Host": "autopack.example.com"})
        r3 = conn.getresponse()
        r3.read()
        assert r3.status == 200

        # Proxied HTTPS request to allowed web host succeeds.
        conn.request("GET", "/api/estado", headers={"Host": "autopack.example.com", "X-Forwarded-Proto": "https"})
        r4 = conn.getresponse()
        estado_body = json.loads(r4.read().decode("utf-8"))
        assert r4.status == 200
        assert "oee" in estado_body and "overall_pct" in estado_body["oee"]

        # Static HMI assets return gzip + ETag + 304 Not Modified.
        conn.request("GET", "/styles.css", headers={
            "Host": "autopack.example.com",
            "X-Forwarded-Proto": "https",
            "Accept-Encoding": "gzip",
        })
        r_css = conn.getresponse()
        r_css.read()
        assert r_css.status == 200
        assert r_css.getheader("Content-Encoding") == "gzip"
        etag = r_css.getheader("ETag")
        assert etag

        conn.request("GET", "/styles.css", headers={
            "Host": "autopack.example.com",
            "X-Forwarded-Proto": "https",
            "If-None-Match": etag,
        })
        r_304 = conn.getresponse()
        r_304.read()
        assert r_304.status == 304

        # 3D Digital Twin & ESP32 bench script is served compressed with ETag.
        conn.request("GET", "/digital-twin-3d.js", headers={
            "Host": "autopack.example.com",
            "X-Forwarded-Proto": "https",
            "Accept-Encoding": "gzip",
        })
        r_3d = conn.getresponse()
        r_3d.read()
        assert r_3d.status == 200
        assert r_3d.getheader("Content-Encoding") == "gzip"

        # Local-only SSRF endpoint remains blocked in web mode.
        conn.request("POST", "/api/operations/connect", body="{}", headers={
            "Host": "autopack.example.com",
            "X-Forwarded-Proto": "https",
            "Content-Type": "application/json",
        })
        r5 = conn.getresponse()
        r5.read()
        assert r5.status == 403
        conn.close()
    finally:
        detener.set()
        srv.shutdown()
        srv.server_close()
        sistema.cerrar()
