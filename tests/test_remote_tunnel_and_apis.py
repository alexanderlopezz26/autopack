"""Integration tests for virtual commissioning APIs and hardened remote Cloudflare Tunnel access."""

import http.client
import json
import threading

from servidor_hmi import crear_servidor


def _start_server(tmp_path, *, shutdown_token="admin-secret-token"):
    srv, sistema, detener, cerrojo = crear_servidor(
        0,
        tmp_path / "registros",
        calibration_base=tmp_path,
        shutdown_token=shutdown_token,
    )
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    return srv, sistema, detener, cerrojo, hilo


def _stop_server(srv, sistema, detener, cerrojo, hilo):
    detener.set()
    srv.shutdown()
    with cerrojo:
        sistema.cerrar()
    srv.server_close()
    hilo.join(timeout=3)


def test_virtual_commissioning_http_apis_end_to_end(tmp_path):
    srv, sistema, detener, cerrojo, hilo = _start_server(tmp_path)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        local_headers = {"Host": f"127.0.0.1:{srv.server_port}"}
        post_headers = {
            **local_headers,
            "Origin": f"http://127.0.0.1:{srv.server_port}",
            "Content-Type": "application/json",
        }

        # 1. Commissioning catalog (13 scenarios) + full deterministic suite run.
        conn.request("GET", "/api/commissioning/scenarios", headers=local_headers)
        r = conn.getresponse()
        body = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert len(body["scenarios"]) == 13

        conn.request("POST", "/api/commissioning/run", body=json.dumps({"scenarios": ["normal_startup", "actuator_fault"]}), headers=post_headers)
        r = conn.getresponse()
        run_body = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert run_body["all_passed"] is True
        assert run_body["total"] == 2

        # 2. PackML state model catalog + live diagnostics.
        conn.request("GET", "/api/state-model", headers=local_headers)
        r = conn.getresponse()
        sm = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert len(sm["sequence_states"]) == 16
        assert sm["live"]["packml_state"] == "STOPPED"

        # 3. I/O contract & physical control safety gate (denied by default).
        conn.request("GET", "/api/io/contract", headers=local_headers)
        r = conn.getresponse()
        io_doc = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert io_doc["default_mode"] == "simulated"
        assert io_doc["physical_control_enabled"] is False

        conn.request(
            "POST",
            "/api/io/physical-check",
            body=json.dumps({"operator_confirmed": True, "hardware_safety_acknowledged": True}),
            headers=post_headers,
        )
        r = conn.getresponse()
        gate = json.loads(r.read().decode("utf-8"))
        assert r.status == 403
        assert gate["allowed"] is False

        # 4. VisionLineEdge 8-step simulated cycle.
        conn.request("GET", "/api/visionline/contract", headers=local_headers)
        r = conn.getresponse()
        vl_status = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert vl_status["optional_dependency"] is True

        conn.request("POST", "/api/visionline/cycle", body=json.dumps({"fixture": "missing"}), headers=post_headers)
        r = conn.getresponse()
        vl_cycle = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert vl_cycle["visionline"]["decision"] == "FAIL"
        assert vl_cycle["controller_outcome"] == "RECHAZADO"
        assert len(vl_cycle["steps"]) == 8
        assert vl_cycle["evidence_png_b64"]

        # 5. OEE starts honest (no fake 100%) and accepts batch/shift context.
        conn.request("GET", "/api/oee?period=today", headers=local_headers)
        r = conn.getresponse()
        oee0 = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert oee0["has_data"] is False
        assert oee0["overall_pct"] is None

        conn.request("POST", "/api/oee/context", body=json.dumps({"batch_id": "LOT-COMM-01", "shift": "T2"}), headers=post_headers)
        r = conn.getresponse()
        ctx = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert ctx == {"batch_id": "LOT-COMM-01", "shift": "T2"}

        # 6. Maintenance interventions & mode toggle.
        conn.request(
            "POST",
            "/api/maintenance/interventions",
            body=json.dumps({
                "technician": "Ing. QA",
                "component": "IR2",
                "intervention_type": "cleaning",
                "duration_minutes": 5,
                "notes": "Limpieza de lente IR2.",
            }),
            headers=post_headers,
        )
        r = conn.getresponse()
        assert r.status == 201
        r.read()

        conn.request(
            "POST",
            "/api/maintenance/mode",
            body=json.dumps({"active": True, "technician": "Ing. QA", "reason": "Revisión programada"}),
            headers=post_headers,
        )
        r = conn.getresponse()
        assert r.status == 200
        assert json.loads(r.read().decode("utf-8"))["active"] is True

        # Starting a cycle while in MAINTENANCE mode must fail cleanly with 400.
        conn.request("POST", "/api/iniciar", body=json.dumps({"cliente": "test-op"}), headers=post_headers)
        r = conn.getresponse()
        assert r.status == 400
        assert "MAINTENANCE" in json.loads(r.read().decode("utf-8"))["error"]

        conn.request("GET", "/api/maintenance/overview", headers=local_headers)
        r = conn.getresponse()
        maint = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert len(maint["interventions"]) == 1
        assert maint["indicators"]["predictive_maintenance"]["rul_estimate"] is None
        conn.close()
    finally:
        _stop_server(srv, sistema, detener, cerrojo, hilo)


def test_cloudflare_remote_tunnel_sessions_restrictions_revocation_and_audit(tmp_path):
    srv, sistema, detener, cerrojo, hilo = _start_server(tmp_path, shutdown_token="tok-123456")
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        local_headers = {
            "Host": f"127.0.0.1:{srv.server_port}",
            "Origin": f"http://127.0.0.1:{srv.server_port}",
            "Content-Type": "application/json",
        }
        tunnel_host = "autopack-test-cell.trycloudflare.com"
        pin = "482913"

        # 1. Configure remote tunnel from local host.
        conn.request(
            "POST",
            "/api/remote/configure",
            body=json.dumps({"token": "tok-123456", "enabled": True, "host": tunnel_host, "pin": pin}),
            headers=local_headers,
        )
        r = conn.getresponse()
        assert r.status == 200
        r.read()

        remote_base = {
            "Host": tunnel_host,
            "X-Forwarded-Proto": "https",
            "CF-Connecting-IP": "198.51.100.42",
        }

        # 1b. Non-HTTPS request on remote tunnel host must be rejected with 426.
        conn.request("GET", "/", headers={"Host": tunnel_host})
        r = conn.getresponse()
        r.read()
        assert r.status == 426

        # 2. Unauthenticated remote GET / redirects to /remote-login; /api/estado returns 401.
        conn.request("GET", "/", headers=remote_base)
        r = conn.getresponse()
        r.read()
        assert r.status == 302
        assert r.getheader("Location") == "/remote-login"

        conn.request("GET", "/api/estado", headers=remote_base)
        r = conn.getresponse()
        r.read()
        assert r.status == 401

        # 3. Wrong PIN returns 401; valid PIN returns 200 + Secure HttpOnly SameSite=Lax cookie.
        remote_post = {
            **remote_base,
            "Origin": f"https://{tunnel_host}",
            "Content-Type": "application/json",
        }
        conn.request("POST", "/api/remote/login", body=json.dumps({"pin": "000000"}), headers=remote_post)
        r = conn.getresponse()
        r.read()
        assert r.status == 401

        conn.request("POST", "/api/remote/login", body=json.dumps({"pin": pin}), headers=remote_post)
        r = conn.getresponse()
        r.read()
        assert r.status == 200
        set_cookie = r.getheader("Set-Cookie") or ""
        assert "HttpOnly" in set_cookie
        assert "Secure" in set_cookie
        assert "SameSite=Lax" in set_cookie
        cookie_pair = set_cookie.split(";", 1)[0]

        authed_get = {**remote_base, "Cookie": cookie_pair}
        authed_post = {**remote_post, "Cookie": cookie_pair}

        # 4. Authenticated remote GET /api/estado succeeds and flags remote_read_only=True.
        conn.request("GET", "/api/estado", headers=authed_get)
        r = conn.getresponse()
        estado = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        assert estado["remote_read_only"] is True
        assert estado["access_scope"] == "remote"

        # 5. Sensitive machine control & local admin endpoints MUST be blocked (403) remotely!
        for blocked_path, payload in [
            ("/api/iniciar", {"cliente": "remote-phone"}),
            ("/api/simular", {"cliente": "remote-phone"}),
            ("/api/entradas", {"version": 1}),
            ("/api/contacto", {"cliente": "remote-phone", "version": 1}),
            ("/api/parar", {}),
            ("/api/restablecer", {}),
            ("/api/settings/simulation", {"vueltas": 3}),
            ("/api/settings/ui", {"language": "en"}),
            ("/api/maintenance/mode", {"active": True}),
            ("/api/maintenance/interventions", {"technician": "x", "component": "IR2", "notes": "remote"}),
            ("/api/visionline/cycle", {"fixture": "correct"}),
            ("/api/diagnostics/start", {"scenario": "normal"}),
            ("/api/diagnostics/recovery", {"action": "reset"}),
            ("/api/operations/connect", {}),
            ("/api/shutdown", {"token": "tok-123456"}),
        ]:
            conn.request("POST", blocked_path, body=json.dumps(payload), headers=authed_post)
            r = conn.getresponse()
            r.read()
            assert r.status == 403, f"Expected 403 for remote POST {blocked_path}, got {r.status}"

        # 6. Disconnecting tunnel revokes all active remote sessions immediately.
        conn.request(
            "POST",
            "/api/remote/configure",
            body=json.dumps({"token": "tok-123456", "enabled": False}),
            headers=local_headers,
        )
        r = conn.getresponse()
        r.read()
        assert r.status == 200

        # Re-enabling tunnel with a new PIN MUST NOT accept the old session cookie!
        conn.request(
            "POST",
            "/api/remote/configure",
            body=json.dumps({"token": "tok-123456", "enabled": True, "host": tunnel_host, "pin": "991122"}),
            headers=local_headers,
        )
        r = conn.getresponse()
        r.read()
        assert r.status == 200

        conn.request("GET", "/api/estado", headers=authed_get)
        r = conn.getresponse()
        r.read()
        assert r.status == 401

        # 7. Audit log captured all remote events & blocked sensitive operations (local-only).
        conn.request("GET", "/api/remote/activity", headers=authed_get)
        r = conn.getresponse()
        r.read()
        assert r.status in (401, 403)

        conn.request("GET", "/api/remote/activity", headers={"Host": f"127.0.0.1:{srv.server_port}"})
        r = conn.getresponse()
        audit = json.loads(r.read().decode("utf-8"))
        assert r.status == 200
        event_types = {e["event"] for e in audit["events"]}
        assert {"tunnel_configured", "login_failed", "login_success", "blocked_sensitive_operation", "tunnel_disabled"}.issubset(event_types)
        assert (tmp_path / "logs" / "remote_audit.jsonl").is_file()
        conn.close()
    finally:
        _stop_server(srv, sistema, detener, cerrojo, hilo)


def test_remote_session_ttl_expiration_and_new_endpoints(tmp_path):
    import time

    srv, sistema, detener, cerrojo = crear_servidor(
        0,
        tmp_path / "registros",
        calibration_base=tmp_path,
        shutdown_token="tok-ttl",
        remote_session_ttl_s=0.15,
    )
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        local_headers = {
            "Host": f"127.0.0.1:{srv.server_port}",
            "Origin": f"http://127.0.0.1:{srv.server_port}",
            "Content-Type": "application/json",
        }
        # New PLC simulation & OEE CSV export endpoints.
        conn.request("POST", "/api/io/simulate-plc", body="{}", headers=local_headers)
        r = conn.getresponse()
        plc = json.loads(r.read().decode("utf-8"))
        assert r.status == 200 and plc["final_stage"] == "BRAZO_AVANCE"

        conn.request("GET", "/api/oee/export?period=all", headers={"Host": f"127.0.0.1:{srv.server_port}"})
        r = conn.getresponse()
        csv_body = r.read().decode("utf-8")
        assert r.status == 200 and "cycle_id,started_at" in csv_body

        # Configure tunnel & log in with short 0.15s TTL.
        host = "ttl-check.trycloudflare.com"
        conn.request(
            "POST",
            "/api/remote/configure",
            body=json.dumps({"token": "tok-ttl", "enabled": True, "host": host, "pin": "739104"}),
            headers=local_headers,
        )
        assert conn.getresponse().status == 200
        conn.close()
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)

        remote_post = {
            "Host": host,
            "Origin": f"https://{host}",
            "X-Forwarded-Proto": "https",
            "Content-Type": "application/json",
        }
        conn.request("POST", "/api/remote/login", body=json.dumps({"pin": "739104"}), headers=remote_post)
        r = conn.getresponse()
        r.read()
        assert r.status == 200
        cookie_pair = (r.getheader("Set-Cookie") or "").split(";", 1)[0]

        # Wait past TTL and verify session expires with 401 + session_expired audit event!
        time.sleep(0.25)
        conn.request("GET", "/api/estado", headers={"Host": host, "X-Forwarded-Proto": "https", "Cookie": cookie_pair})
        r = conn.getresponse()
        r.read()
        assert r.status == 401

        conn.request("GET", "/api/remote/activity", headers={"Host": f"127.0.0.1:{srv.server_port}"})
        r = conn.getresponse()
        audit = json.loads(r.read().decode("utf-8"))
        assert any(e["event"] == "session_expired" for e in audit["events"])
        conn.close()
    finally:
        _stop_server(srv, sistema, detener, cerrojo, hilo)
