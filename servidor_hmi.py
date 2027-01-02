"""Servidor local de la HMI."""
import argparse
import base64
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import webbrowser
from collections import deque
from dataclasses import asdict
from datetime import UTC, datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from autopack.hmi import SistemaHMI
from autopack.calibracion import Calibracion
from autopack.commissioning import list_commissioning_scenarios, run_commissioning_suite
from autopack.diagnostics import Diagnostics, RecoveryConflict
from autopack import scenario_replay
from autopack import experiments
from autopack.io_interface import (
    io_contract_document,
    probe_opcua_mirror,
    run_plc_io_sequence,
    validate_physical_control_request,
)
from autopack.maintenance import MaintenanceStore
from autopack.nonconformance import DispositionConflict, MAX_REINSPECTION_REQUEST
from autopack.packml import full_state_model_catalog
from autopack.runtime import runtime_snapshot
from autopack.paths import ensure_portable_keras_home, get_data_root
from autopack.simulacion import leer_configuracion
from autopack.visionline_bridge import VisionLineBridge
from autopack.settings import (
    VALID_LANGUAGES,
    VALID_THEMES,
    VERSION_ID_RE,
    list_vision_profiles,
    load_settings,
    save_settings,
    settings_path,
    simulation_defaults,
    validate_simulation,
)

BASE = Path(__file__).resolve().parent


def ensure_postgres_for_dsn(dsn):
    """Start only a verified local PostgreSQL Windows service matching this DSN."""
    from autopack.postgres_service import ensure_local_postgres

    result = ensure_local_postgres(dsn)
    if result.message:
        print(f"[PostgreSQL] {result.message}", flush=True)
    return result


def inspection_demo():
    import cv2
    from autopack.demo_images import DEMO_LABELS, draw_box
    from autopack.operations import simulate
    from autopack.quality_vision import inspect_image
    from autopack.simulacion import leer_configuracion

    recipe = leer_configuracion(BASE / "datos/simulacion_hmi.csv")
    samples = []
    for name, label in DEMO_LABELS.items():
        image = draw_box(label)
        inspection = inspect_image(image)
        outcome, seconds, _ = simulate(recipe, "rojo", inspection)
        encoded, png = cv2.imencode(".png", image)
        if not encoded:
            raise OSError("Could not encode the demo image")
        samples.append({"id": name, "inspection": asdict(inspection), "outcome": outcome,
                        "simulated_seconds": seconds, "png": base64.b64encode(png).decode("ascii")})
    return {"source": "synthetic_fixture", "samples": samples}


def crear_servidor(puerto=8765, carpeta_registros=None, *, operations=None, order_token=None,
                   quality_token=None, release_token=None, shutdown_token=None,
                   config_path=BASE / "datos/simulacion_hmi.csv",
                   boxes_path=BASE / "datos/cajas_simulacion.csv", calibration_base=None,
                   host=None, https_only=None, deployment_mode=None, allowed_hosts=None,
                   remote_session_ttl_s=43200):
    session_ttl = max(0.05, float(remote_session_ttl_s))
    data_root = Path(calibration_base) if calibration_base is not None else get_data_root()
    ensure_portable_keras_home(data_root)
    bind_host = (host if host is not None else os.getenv("AUTOPACK_HOST", "127.0.0.1")).strip() or "127.0.0.1"
    enforce_https = (
        bool(https_only) if https_only is not None else os.getenv("AUTOPACK_HTTPS_ONLY") == "1"
    )
    mode = (
        (deployment_mode if deployment_mode is not None else os.getenv("AUTOPACK_DEPLOYMENT_MODE", "local"))
        .strip()
        .lower()
    )
    if mode not in {"local", "web"}:
        mode = "local"
    raw_allowed = (
        allowed_hosts
        if allowed_hosts is not None
        else f"{os.getenv('AUTOPACK_ALLOWED_HOSTS', '')},{os.getenv('RENDER_EXTERNAL_HOSTNAME', '')}".split(",")
    )
    remote_host_pattern = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
    allowed_web_hosts = {
        str(item or "").strip().lower()
        for item in raw_allowed
        if remote_host_pattern.match(str(item or "").strip().lower())
    }
    app_settings = load_settings(data_root, config_path)
    sistema = SistemaHMI(
        carpeta_registros or data_root / "registros",
        data_root=data_root,
        confidence_threshold=app_settings["vision"]["confidence_threshold"],
        active_profile=app_settings["vision"]["active_profile"],
        default_vueltas=app_settings["simulation"]["vueltas"],
        default_umbral=app_settings["simulation"]["umbral_presion"],
    )
    diagnostics = Diagnostics(sistema.carpeta, config_path)
    maintenance_store = MaintenanceStore(sistema.carpeta)
    visionline_bridge = VisionLineBridge(sistema.carpeta)
    if maintenance_store.get_mode().get("active"):
        sistema.maintenance_mode = True
    experiment_slot = threading.Lock()
    calibracion = Calibracion(data_root)
    calibracion_calidad = Calibracion(data_root, perfil="calidad")
    # El reloj y los botones comparten este bloqueo.
    cerrojo = threading.Lock()
    release_enabled = bool(release_token) and release_token not in (quality_token, order_token)
    remote_lock = threading.RLock()
    remote_state = {"enabled": False, "host": None, "pin": None, "secret": None, "failures": [], "sessions": {}}
    remote_audit = deque(maxlen=200)
    remote_audit_path = data_root / "logs" / "remote_audit.jsonl"
    remote_cookie_name = "autopack_remote_session"

    def log_remote_event(event_type, *, client_ip="unknown", method="", path="", status=200, detail=""):
        entry = {
            "at": datetime.now(UTC).isoformat(),
            "event": event_type,
            "client_ip": str(client_ip)[:64],
            "method": method,
            "path": path,
            "status": int(status),
            "detail": str(detail)[:240],
        }
        with remote_lock:
            remote_audit.append(entry)
        try:
            remote_audit_path.parent.mkdir(parents=True, exist_ok=True)
            with remote_audit_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return entry

    REMOTE_RESTRICTED_POST_EXACT = {
        "/api/iniciar",
        "/api/simular",
        "/api/entradas",
        "/api/contacto",
        "/api/parar",
        "/api/restablecer",
        "/api/vision",
        "/api/settings/simulation",
        "/api/settings/vision",
        "/api/settings/ui",
        "/api/maintenance/mode",
        "/api/maintenance/interventions",
        "/api/io/physical-check",
        "/api/oee/context",
        "/api/visionline/cycle",
        "/api/diagnostics/start",
        "/api/diagnostics/recovery",
        "/api/diagnostics/experiments",
    }
    REMOTE_RESTRICTED_POST_PREFIXES = ("/api/calibracion/",)
    pg_recovery_lock = threading.Lock()
    pg_last_recovery = {"ts": 0.0}
    static_manifest = {
        "/": ("index.html", "text/html"),
        "/styles.css": ("styles.css", "text/css"),
        "/app.js": ("app.js", "text/javascript"),
        "/calibracion.js": ("calibracion.js", "text/javascript"),
        "/operations.js": ("operations.js", "text/javascript"),
        "/station-diagram.js": ("station-diagram.js", "text/javascript"),
        "/autopack-logo.png": ("autopack-logo.png", "image/png"),
        "/diagnostics.js": ("diagnostics.js", "text/javascript"),
        "/i18n.js": ("i18n.js", "text/javascript"),
        "/remote-login.js": ("remote-login.js", "text/javascript"),
        "/theme.js": ("theme.js", "text/javascript"),
        "/themes.css": ("themes.css", "text/css"),
        "/settings.js": ("settings.js", "text/javascript"),
        "/experiments.js": ("experiments.js", "text/javascript"),
        "/navigation.js": ("navigation.js", "text/javascript"),
        "/walkthrough.js": ("walkthrough.js", "text/javascript"),
        "/digital-twin-3d.js": ("digital-twin-3d.js", "text/javascript"),
        "/commissioning.js": ("commissioning.js", "text/javascript"),
    }
    static_cache = {}
    for route_path, (fname, mime) in static_manifest.items():
        raw_bytes = (BASE / "hmi" / fname).read_bytes()
        is_image = mime.startswith("image/")
        gz_bytes = None if is_image else gzip.compress(raw_bytes, compresslevel=6)
        etag = f'"{hashlib.sha256(raw_bytes).hexdigest()[:16]}"'
        static_cache[route_path] = (raw_bytes, gz_bytes, etag, mime if is_image else f"{mime}; charset=utf-8", is_image)

    class Peticion(BaseHTTPRequestHandler):
        timeout = 4

        def log_message(self, formato, *args):
            pass

        def responder(self, codigo, contenido, tipo="application/json; charset=utf-8", extra_headers=None):
            if isinstance(contenido, dict):
                contenido = json.dumps(contenido, ensure_ascii=False, default=str).encode("utf-8")
            try:
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(contenido)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
                self.send_header("Cross-Origin-Opener-Policy", "same-origin")
                if enforce_https:
                    self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains; preload")
                if tipo.startswith("text/html"):
                    self.send_header(
                        "Content-Security-Policy",
                        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                        "script-src 'self'; frame-ancestors 'none'; base-uri 'self'",
                    )
                for header_name, header_value in (extra_headers or ()):
                    self.send_header(header_name, header_value)
                self.end_headers()
                self.wfile.write(contenido)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                pass

        def local_hosts(self):
            port = self.server.server_port
            return {f"127.0.0.1:{port}", f"localhost:{port}"}

        def normalized_host(self):
            raw = (self.headers.get("Host") or "").strip().lower()
            return raw[:-4] if raw.endswith(":443") else raw

        def is_local_request(self):
            return self.headers.get("Host") in self.local_hosts()

        def active_remote_host(self):
            with remote_lock:
                if not remote_state["enabled"] or not remote_state["host"]:
                    return None
                return remote_state["host"]

        def is_remote_request(self):
            active_host = self.active_remote_host()
            return bool(active_host) and self.normalized_host() == active_host

        def expected_remote_cookie(self):
            with remote_lock:
                if not remote_state["enabled"] or not remote_state["secret"] or not remote_state["host"]:
                    return None
                return hmac.new(remote_state["secret"], remote_state["host"].encode("utf-8"), "sha256").hexdigest()

        def has_remote_session(self):
            raw_cookie = self.headers.get("Cookie") or ""
            jar = SimpleCookie()
            try:
                jar.load(raw_cookie)
            except Exception:
                return False
            morsel = jar.get(remote_cookie_name)
            if not morsel or not morsel.value:
                return False
            token_hash = hashlib.sha256(morsel.value.encode("utf-8")).hexdigest()
            now = time.monotonic()
            expired = False
            with remote_lock:
                if not remote_state["enabled"] or not remote_state["host"]:
                    return False
                sessions = remote_state.setdefault("sessions", {})
                exp = sessions.get(token_hash)
                if exp is not None:
                    if exp > now:
                        return True
                    sessions.pop(token_hash, None)
                    expired = True
            if expired:
                log_remote_event(
                    "session_expired",
                    client_ip=self.client_ip(),
                    method=self.command,
                    path=urlsplit(self.path).path,
                    status=401,
                    detail="Sesión remota expirada por TTL",
                )
                return False
            expected = self.expected_remote_cookie()
            return bool(expected) and hmac.compare_digest(morsel.value, expected)

        def is_web_request(self):
            if mode != "web":
                return False
            host_only = self.normalized_host().split(":", 1)[0]
            return host_only in allowed_web_hosts or host_only in {"127.0.0.1", "localhost"}

        def is_https_forwarded(self):
            proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
            return proto == "https"

        def client_ip(self):
            cf_ip = (self.headers.get("CF-Connecting-IP") or "").strip()
            if cf_ip:
                return cf_ip[:64]
            xff = (self.headers.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
            if xff:
                return xff[:64]
            return (self.client_address[0] if self.client_address else "unknown")

        def require_access(self, *, allow_public_remote=False):
            ruta = urlsplit(self.path).path
            if enforce_https and not self.is_https_forwarded() and ruta not in ("/healthz", "/readyz"):
                host_hdr = self.normalized_host()
                if self.command in ("GET", "HEAD"):
                    self.responder(308, b"", "text/plain; charset=utf-8",
                                   extra_headers=[("Location", f"https://{host_hdr}{self.path}")])
                else:
                    self.responder(426, {"error": "Se requiere HTTPS."})
                return None
            if self.is_local_request():
                return "local"
            if self.is_web_request():
                return "web"
            if self.is_remote_request():
                if not self.is_https_forwarded():
                    self.responder(426, {"error": "Se requiere HTTPS para el acceso remoto."})
                    return None
                if allow_public_remote or self.has_remote_session():
                    return "remote"
                log_remote_event(
                    "unauthorized_access",
                    client_ip=self.client_ip(),
                    method=self.command,
                    path=ruta,
                    status=302 if (self.command == "GET" and not ruta.startswith("/api/")) else 401,
                    detail="Sesión remota ausente o expirada",
                )
                if self.command == "GET" and not ruta.startswith("/api/"):
                    self.responder(302, b"", "text/plain; charset=utf-8",
                                   extra_headers=[("Location", "/remote-login")])
                else:
                    self.responder(401, {"error": "Autenticación remota requerida"})
                return None
            self.responder(403, {"error": "Host no permitido"})
            return None

        def require_local_host(self):
            if mode != "web" and self.is_local_request():
                return True
            self.responder(403, {"error": "Host no permitido"})
            return False

        def has_token(self, token):
            actual = self.headers.get("Authorization", "").encode("utf-8")
            return bool(token) and hmac.compare_digest(actual, f"Bearer {token}".encode("utf-8"))

        def connect_operations(self, data):
            nonlocal operations
            fields = {"host", "port", "database", "user", "password", "sslmode"}
            if not fields.issubset(data) or set(data) - fields - {"remember"} or any(not isinstance(data[key], str) for key in fields) or not isinstance(data.get("remember", False), bool):
                self.responder(400, {"error": "Completa los datos de conexión solicitados."})
                return
            host, database, username = (data[key].strip() for key in ("host", "database", "user"))
            port_text = data["port"].strip()
            if (not host or len(host) > 253 or not database or len(database) > 63
                    or not username or len(username) > 63 or len(data["password"]) > 1024
                    or not port_text.isascii() or not port_text.isdecimal()
                    or not 1 <= int(port_text) <= 65535):
                self.responder(400, {"error": "Revisa host, puerto, base de datos y usuario."})
                return
            sslmode = data["sslmode"]
            if sslmode not in ("require", "disable"):
                self.responder(400, {"error": "Selecciona un modo SSL válido."})
                return
            if sslmode == "disable" and host.lower() not in ("localhost", "127.0.0.1", "::1"):
                self.responder(400, {"error": "SSL solo se puede desactivar para conexiones locales."})
                return
            service_result = None
            try:
                from psycopg.conninfo import make_conninfo
                from autopack.operations import Operations, SchemaNotReady
                dsn = make_conninfo("", host=host, port=int(port_text), dbname=database,
                                    user=username, password=data["password"], sslmode=sslmode,
                                    connect_timeout=3)
                service_result = ensure_postgres_for_dsn(dsn)
                if service_result.status == "port_mismatch":
                    self.responder(409, {"code": "local_port_mismatch",
                                         "detected_port": service_result.candidate_port,
                                         "error": service_result.message})
                    return
                candidate = Operations(dsn)
                candidate.check_schema()
            except SchemaNotReady as error:
                self.responder(409, {"code": "schema_missing", "missing": error.missing,
                                     "error": "PostgreSQL responde, pero falta el esquema de AutoPack. "
                                              "Cierra la HMI y aplica las migraciones indicadas en la guía de conexión."})
                return
            except Exception as error:
                from psycopg import Error as DatabaseError
                if isinstance(error, DatabaseError):
                    self.responder(503, {"code": "connection_failed",
                                         "error": (service_result.message if service_result else "") or
                                                  "No se pudo conectar. Comprueba el servidor, puerto, base, usuario, contraseña y acceso de red."})
                    return
                raise
            remembered = False
            if data.get("remember", False):
                try:
                    from autopack.local_credentials import save_dsn
                    save_dsn(dsn)
                    remembered = True
                except OSError as error:
                    self.responder(501, {"code": "secure_storage_unavailable",
                                         "error": str(error) if os.name != "nt" else "No se pudo guardar la conexión cifrada en este equipo."})
                    return
            operations = candidate
            self.responder(200, {"connected": True, "remembered": remembered})

        def reconnect_operations(self, data):
            nonlocal operations
            if set(data) != {"profile_id"} or not isinstance(data["profile_id"], str):
                self.responder(400, {"error": "Selecciona una conexión guardada."})
                return
            service_result = None
            try:
                from autopack.local_credentials import load_connection, save_dsn
                from autopack.operations import Operations, SchemaNotReady
                dsn = load_connection(data["profile_id"])
                if dsn is None:
                    self.responder(404, {"error": "La conexión guardada ya no está disponible."})
                    return
                service_result = ensure_postgres_for_dsn(dsn)
                if service_result.status == "port_mismatch":
                    self.responder(409, {"code": "local_port_mismatch",
                                         "detected_port": service_result.candidate_port,
                                         "error": service_result.message})
                    return
                candidate = Operations(dsn)
                candidate.check_schema()
                save_dsn(dsn)
            except SchemaNotReady as error:
                self.responder(409, {"code": "schema_missing", "missing": error.missing,
                                     "error": "PostgreSQL responde, pero falta el esquema de AutoPack."})
                return
            except Exception as error:
                from psycopg import Error as DatabaseError
                if isinstance(error, DatabaseError):
                    self.responder(503, {"code": "connection_failed",
                                         "error": (service_result.message if service_result else "") or
                                                  "No se pudo reconectar. Comprueba que el servidor PostgreSQL esté iniciado."})
                    return
                if isinstance(error, (OSError, ValueError)):
                    self.responder(503, {"code": "secure_storage_unavailable",
                                         "error": "No se pudo recuperar de forma segura la conexión guardada."})
                    return
                raise
            operations = candidate
            self.responder(200, {"connected": True, "profile_id": data["profile_id"]})

        def reconnect_local_instance(self, data):
            nonlocal operations
            if set(data) != {"profile_id"} or not isinstance(data["profile_id"], str):
                self.responder(400, {"error": "Selecciona una conexión guardada."})
                return
            try:
                from psycopg.conninfo import conninfo_to_dict, make_conninfo
                from autopack.local_credentials import load_connection, list_connections, save_dsn
                from autopack.operations import Operations, SchemaNotReady

                original_dsn = load_connection(data["profile_id"])
                if original_dsn is None:
                    self.responder(404, {"error": "La conexión guardada ya no está disponible."})
                    return

                detected = ensure_postgres_for_dsn(original_dsn)
                if detected.status != "port_mismatch" or not detected.candidate_port:
                    self.responder(409, {"code": detected.status,
                                         "error": detected.message or
                                                  "No hay una instancia PostgreSQL local alternativa que se pueda comprobar con seguridad."})
                    return

                # This is an explicit user action. Preserve the saved profile and
                # try the single detected local instance using the same credentials.
                candidate_dsn = make_conninfo(original_dsn, port=detected.candidate_port)
                startup = ensure_postgres_for_dsn(candidate_dsn)
                if startup.status not in {"ready", "started", "recovered"}:
                    self.responder(503, {"code": startup.status,
                                         "error": startup.message or
                                                  "No se pudo iniciar con seguridad la instancia local detectada."})
                    return

                candidate = Operations(candidate_dsn)
                candidate.check_schema()
                save_dsn(candidate_dsn, preserve_id=data["profile_id"])

                values = conninfo_to_dict(candidate_dsn)
                host = values.get("host") or "localhost"
                port = values.get("port") or "5432"
                database = values.get("dbname") or "postgres"
                username = values.get("user") or ""
                profile = next((item for item in list_connections()
                                if item.get("host") == host and item.get("port") == port
                                and item.get("database") == database and item.get("user") == username), None)
            except SchemaNotReady as error:
                self.responder(409, {"code": "schema_missing", "missing": error.missing,
                                     "error": "La instancia local responde, pero no contiene el esquema completo de AutoPack. No se guardó el puerto nuevo."})
                return
            except Exception as error:
                from psycopg import Error as DatabaseError
                if isinstance(error, DatabaseError):
                    self.responder(503, {"code": "connection_failed",
                                         "error": "La instancia local se inició, pero no se pudo validar la base, el usuario o el esquema. Se conservó el perfil original."})
                    return
                if isinstance(error, (OSError, ValueError)):
                    self.responder(503, {"code": "secure_storage_unavailable",
                                         "error": "No se pudo leer o guardar de forma segura la conexión local verificada."})
                    return
                raise

            operations = candidate
            self.responder(200, {"connected": True,
                                 "profile_id": profile["id"] if profile else None,
                                 "remembered": True,
                                 "port": int(port)})

        def forget_saved_connection(self, data):
            if set(data) != {"profile_id"} or not isinstance(data["profile_id"], str):
                self.responder(400, {"error": "Selecciona una conexión guardada."})
                return
            from autopack.local_credentials import forget_dsn, list_connections
            try:
                known = any(profile["id"] == data["profile_id"] for profile in list_connections())
            except (OSError, ValueError):
                self.responder(503, {"error": "No se pudo leer la configuración cifrada de PostgreSQL."})
                return
            if not known:
                self.responder(404, {"error": "La conexión guardada ya no está disponible."})
                return
            try:
                forget_dsn(connection_id=data["profile_id"])
            except (OSError, ValueError):
                self.responder(503, {"error": "No se pudo actualizar la lista cifrada de conexiones."})
                return
            self.responder(200, {"removed": True})

        def order_request(self, path, data=None):
            if operations is None:
                self.responder(503, {"error": "Operations database is not configured"})
                return
            try:
                if data is not None:
                    if not self.has_token(order_token):
                        self.responder(401, {"error": "An order token is required"})
                        return
                    self.responder(200, operations.create(data))
                elif path == "/api/orders":
                    self.responder(200, {"orders": operations.list_orders()})
                elif path == "/api/bench":
                    self.responder(200, {"events": operations.bench_events()})
                else:
                    parts = path.removeprefix("/api/orders/").split("/")
                    order_id = str(UUID(parts[0]))
                    if parts[1:] == ["events"]:
                        self.responder(200, {"events": operations.events(order_id)})
                    elif len(parts) == 1:
                        self.responder(200, operations.order(order_id))
                    else:
                        self.responder(404, {"error": "Resource not found"})
            except ValueError as error:
                self.responder(400, {"error": str(error)})
            except LookupError:
                self.responder(404, {"error": "Order not found"})
            except operations.database_error:
                self.responder(503, {"error": "Operations database unavailable"})

        def quality_request(self, path, data=None):
            if operations is None:
                self.responder(503, {"error": "PostgreSQL de operaciones no está configurado."})
                return
            try:
                if data is None:
                    queue, query = {
                        "/api/quality/holds": ("holds", operations.quality_queue),
                        "/api/quality/reworks": ("reworks", operations.rework_queue),
                        "/api/quality/releases": ("releases", operations.release_queue),
                    }[path]
                    self.responder(200, {queue: query()})
                    return
                releasing = path == "/api/quality/release"
                token = (release_token if release_enabled else None) if releasing else quality_token
                if not token:
                    self.responder(403, {"error": "La aprobación de liberación está deshabilitada."
                                         if releasing else "El registro de decisiones de calidad está deshabilitado."})
                    return
                if not self.has_token(token):
                    self.responder(401, {"error": "Se requiere el token de aprobación de liberaciones."
                                         if releasing else "El token de calidad es obligatorio y debe ser válido."})
                    return
                order_id = data.pop("order_id", None)
                position = data.pop("position", None)
                if not isinstance(order_id, str):
                    raise ValueError("Indica un identificador de orden válido.")
                try:
                    order_id = str(UUID(order_id))
                except ValueError:
                    raise ValueError("Indica un identificador de orden válido.") from None
                if releasing:
                    result = operations.record_release(order_id, position, data)
                elif path == "/api/quality/reinspection":
                    if set(data) != {"operator", "image"}:
                        raise ValueError("Indica un operador y una imagen PNG.")
                    result = operations.record_reinspection(order_id, position, data["operator"], data["image"])
                else:
                    result = operations.record_disposition(order_id, position, data)
                self.responder(200, result)
            except ValueError as error:
                self.responder(400, {"error": str(error)})
            except LookupError as error:
                self.responder(404, {"error": str(error)})
            except DispositionConflict as error:
                self.responder(409, {"error": str(error)})
            except operations.database_error:
                self.responder(503, {"error": "No se pudo acceder a PostgreSQL de operaciones."})

        def diagnostic_request(self, path, data=None):
            try:
                if path == "/api/diagnostics" and data is None:
                    result = diagnostics.overview()
                elif path == "/api/diagnostics/start" and data is not None:
                    result = diagnostics.start(data)
                elif path == "/api/diagnostics/recovery" and data is not None:
                    result = diagnostics.recover(data)
                elif path == "/api/diagnostics/preview" and data is not None:
                    result = scenario_replay.run(data)
                elif path == "/api/diagnostics/experiments":
                    if data is None:
                        result = experiments.configuration(config_path)
                    else:
                        if not experiment_slot.acquire(blocking=False):
                            raise RecoveryConflict("Ya hay un experimento en ejecución.")
                        try:
                            result = experiments.compare(config_path, data)
                        finally:
                            experiment_slot.release()
                elif path.startswith("/api/diagnostics/cycles/") and data is None:
                    result = diagnostics.read(path.removeprefix("/api/diagnostics/cycles/"))
                else:
                    self.responder(404, {"error": "Acción de diagnóstico desconocida."})
                    return
                self.responder(200, result)
            except RecoveryConflict as error:
                self.responder(409, {"error": str(error)})
            except ValueError as error:
                self.responder(400, {"error": str(error)})
            except LookupError as error:
                self.responder(404, {"error": str(error)})
            except (sqlite3.Error, OSError):
                self.responder(503, {"error": "No se pudo acceder al registro o a la receta de diagnóstico."})

        def do_GET(self):
            ruta = urlsplit(self.path).path
            if ruta == "/healthz":
                self.responder(200, {"status": "ok"})
                return
            if ruta == "/readyz":
                if operations is None:
                    self.responder(200, {"status": "ok", "operations": "not_configured"})
                    return
                try:
                    operations.check_schema()
                    self.responder(200, {"status": "ok", "operations": "connected"})
                except Exception:
                    self.responder(503, {"status": "degraded", "operations": "unavailable"})
                return
            public_remote = ruta in ("/remote-login", "/remote-login.js", "/autopack-logo.png", "/theme.js", "/i18n.js")
            access = self.require_access(allow_public_remote=public_remote)
            if not access:
                return
            if ruta == "/remote-login":
                self.responder(200, (BASE / "hmi" / "remote-login.html").read_bytes(), "text/html; charset=utf-8")
                return
            if ruta == "/api/diagnostics" or ruta.startswith("/api/diagnostics/"):
                self.diagnostic_request(ruta)
                return
            if ruta == "/api/commissioning/scenarios":
                self.responder(200, {"scenarios": list_commissioning_scenarios()})
                return
            if ruta == "/api/state-model":
                with cerrojo:
                    live_packml = sistema.estado()["packml"]
                self.responder(200, {**full_state_model_catalog(), "live": live_packml})
                return
            if ruta == "/api/io/contract":
                self.responder(200, io_contract_document(active_mode="simulated", physical_enabled=False))
                return
            if ruta == "/api/io/physical-check":
                with cerrojo:
                    has_fault = sistema.emergencia or (sistema.control is not None and sistema.control.estado == "FALLO")
                    hb_ok = (time.monotonic() - sistema.ultimo_contacto <= sistema.HEARTBEAT_TIMEOUT) or not sistema.activo
                gate = validate_physical_control_request(
                    access=access,
                    operator_confirmed=True,
                    hardware_safety_acknowledged=True,
                    has_active_fault=has_fault,
                    heartbeat_valid=hb_ok,
                )
                self.responder(200, gate)
                return
            if ruta == "/api/io/opcua-probe":
                if not self.require_local_host():
                    return
                query = parse_qs(urlsplit(self.path).query)
                endpoint = (query.get("endpoint") or ["opc.tcp://127.0.0.1:4840/autopack/"])[0]
                try:
                    self.responder(200, probe_opcua_mirror(endpoint))
                except ValueError as error:
                    self.responder(400, {"error": str(error)})
                return
            if ruta == "/api/visionline/contract":
                self.responder(200, visionline_bridge.status())
                return
            if ruta == "/api/oee/export":
                query = parse_qs(urlsplit(self.path).query)
                period = (query.get("period") or ["all"])[0]
                batch = (query.get("batch") or [None])[0]
                shift = (query.get("shift") or [None])[0]
                try:
                    with cerrojo:
                        csv_text = sistema.oee_store.export_csv(period=period, batch=batch, shift=shift)
                    self.responder(
                        200,
                        csv_text.encode("utf-8"),
                        "text/csv; charset=utf-8",
                        extra_headers=[("Content-Disposition", 'attachment; filename="autopack-oee-cycles.csv"')],
                    )
                except ValueError as error:
                    self.responder(400, {"error": str(error)})
                return
            if ruta == "/api/oee":
                query = parse_qs(urlsplit(self.path).query)
                period = (query.get("period") or ["all"])[0]
                batch = (query.get("batch") or [None])[0]
                shift = (query.get("shift") or [None])[0]
                try:
                    with cerrojo:
                        summary = sistema.oee_store.summary(
                            period=period,
                            batch=batch,
                            shift=shift,
                            active_batch=sistema.batch_id,
                            active_shift=sistema.shift,
                        )
                    self.responder(200, summary)
                except ValueError as error:
                    self.responder(400, {"error": str(error)})
                return
            if ruta == "/api/maintenance/overview":
                self.responder(200, maintenance_store.overview())
                return
            if ruta == "/api/remote/activity":
                if not self.require_local_host():
                    return
                with remote_lock:
                    events = list(remote_audit)
                    active_sessions = len(remote_state.get("sessions") or {})
                self.responder(200, {"active_sessions": active_sessions, "events": list(reversed(events))})
                return
            if ruta == "/architecture":
                self.responder(200, (BASE / "docs/diagnostics-architecture.html").read_bytes(), "text/html; charset=utf-8")
                return
            architecture_sources = {
                "/servidor_hmi.py", "/main.py", "/autopack/controlador.py", "/autopack/simulacion.py",
                "/autopack/diagnostics.py", "/autopack/scenario_replay.py", "/autopack/experiments.py", "/autopack/hmi.py", "/autopack/quality.py",
                "/autopack/operations.py", "/autopack/ot.py", "/autopack/mqtt_gateway.py",
                "/hmi/diagnostics.js", "/hmi/experiments.js", "/hmi/index.html", "/hmi/styles.css",
                "/hmi/app.js", "/tests/test_diagnostics.py", "/tests/test_experiments.py",
            }
            if ruta in architecture_sources:
                if access != "local":
                    self.responder(403, {"error": "Recurso disponible solo en modo local"})
                    return
                self.responder(200, (BASE / ruta[1:]).read_bytes(), "text/plain; charset=utf-8")
                return
            if ruta in ("/api/quality/holds", "/api/quality/reworks", "/api/quality/releases"):
                self.quality_request(ruta)
                return
            if ruta == "/api/operations/status":
                if operations is None:
                    self.responder(503, {"code": "not_configured", "error": "Conecta PostgreSQL para habilitar las consultas."})
                    return
                try:
                    operations.check_schema()
                    self.responder(200, {"connected": True})
                except Exception as error:
                    from autopack.operations import SchemaNotReady
                    if isinstance(error, SchemaNotReady):
                        self.responder(409, {"code": "schema_missing", "missing": error.missing,
                                             "error": "Falta el esquema de AutoPack. Cierra la HMI y aplica las migraciones indicadas en la guía."})
                    elif isinstance(error, operations.database_error):
                        recovered = False
                        dsn = getattr(operations, "dsn", None)
                        now = time.monotonic()
                        with pg_recovery_lock:
                            can_recover = bool(dsn) and (now - pg_last_recovery["ts"] >= 15.0)
                            if can_recover:
                                pg_last_recovery["ts"] = now
                        if can_recover and dsn:
                            try:
                                from autopack.postgres_service import connect_with_recovery
                                connect_with_recovery(dsn, operations.check_schema, max_attempts=3, base_delay=0.4)
                                recovered = True
                            except SchemaNotReady as schema_err:
                                self.responder(409, {"code": "schema_missing", "missing": schema_err.missing,
                                                     "error": "Falta el esquema de AutoPack. Cierra la HMI y aplica las migraciones indicadas en la guía."})
                                return
                            except Exception:
                                recovered = False
                        if recovered:
                            self.responder(200, {"connected": True, "recovered": True})
                        else:
                            self.responder(503, {"code": "database_unavailable",
                                                 "error": "PostgreSQL no responde. Comprueba que el servidor esté disponible."})
                    else:
                        raise
                return
            if ruta == "/api/operations/config":
                from autopack.local_credentials import list_connections
                try:
                    profiles = list_connections()
                except (OSError, ValueError):
                    self.responder(503, {"error": "No se pudo leer la configuración cifrada de PostgreSQL."})
                    return
                self.responder(200, {"configured": operations is not None,
                                     "remembered": bool(profiles),
                                     "remember_supported": os.name == "nt",
                                     "connections": profiles})
                return
            if ruta == "/api/quality/demo":
                try:
                    self.responder(200, inspection_demo())
                except ImportError:
                    self.responder(503, {"error": "La demo requiere el entorno .venv-core de AutoPack."})
                except (OSError, ValueError):
                    self.responder(503, {"error": "No se pudo preparar la demo de inspección."})
                return
            if ruta in ("/api/orders", "/api/bench") or ruta.startswith("/api/orders/"):
                self.order_request(ruta)
                return
            if ruta == "/api/runtime":
                with cerrojo:
                    snapshot = runtime_snapshot(sistema)
                self.responder(200, snapshot)
                return
            if ruta in ("/api/calibracion", "/api/calibracion/calidad"):
                estado = calibracion_calidad.estado() if ruta.endswith("/calidad") else calibracion.estado()
                import importlib.util
                estado["vision_disponible"] = importlib.util.find_spec("tensorflow") is not None
                self.responder(200, estado)
                return
            if ruta == "/api/camara.jpg":
                with cerrojo:
                    imagen = sistema.camara.imagen() if sistema.camara else None
                self.responder(200 if imagen else 204, imagen or b"", "image/jpeg")
                return
            if ruta == "/api/settings":
                with remote_lock:
                    r_enabled = bool(remote_state["enabled"])
                    r_host = remote_state["host"] if r_enabled else None
                    r_pin = remote_state["pin"] if (r_enabled and access == "local") else None
                with cerrojo:
                    payload = {
                        "simulation": dict(app_settings["simulation"]),
                        "simulation_defaults": simulation_defaults(config_path),
                        "vision": {
                            "confidence_threshold": app_settings["vision"]["confidence_threshold"],
                            "active_profile": app_settings["vision"]["active_profile"],
                            "profiles": list_vision_profiles(data_root),
                        },
                        "remote": {
                            "enabled": r_enabled,
                            "host": r_host,
                            "url": f"https://{r_host}" if r_host else None,
                            "pin": r_pin,
                            "can_manage": access == "local",
                            "read_only_mode": access == "remote",
                        },
                        "ui": dict(app_settings["ui"]),
                    }
                self.responder(200, payload)
                return
            if ruta == "/api/estado":
                with cerrojo:
                    estado = sistema.estado()
                    oee_summary = sistema.oee_store.summary(
                        period="all",
                        active_batch=sistema.batch_id,
                        active_shift=sistema.shift,
                    )
                estado["operations_configured"] = operations is not None
                estado["quality_writes_enabled"] = operations is not None and bool(quality_token)
                estado["release_writes_enabled"] = operations is not None and release_enabled
                estado["access_scope"] = access
                estado["remote_read_only"] = access == "remote"
                estado["oee"] = oee_summary
                self.responder(200, estado)
                return
            if ruta not in static_cache:
                self.responder(404, {"error": "Recurso no encontrado"})
                return
            raw_bytes, gz_bytes, etag, tipo_respuesta, _is_img = static_cache[ruta]
            extra = [("ETag", etag), ("Vary", "Accept-Encoding")]
            if ruta != "/":
                extra.append(("Cache-Control", "public, max-age=3600"))
            if self.headers.get("If-None-Match") == etag:
                self.responder(304, b"", tipo_respuesta, extra_headers=extra)
                return
            if gz_bytes is not None and "gzip" in (self.headers.get("Accept-Encoding") or "").lower():
                extra.append(("Content-Encoding", "gzip"))
                self.responder(200, gz_bytes, tipo_respuesta, extra_headers=extra)
                return
            self.responder(200, raw_bytes, tipo_respuesta, extra_headers=extra)

        def do_POST(self):
            ruta = urlsplit(self.path).path
            if ruta in ("/api/shutdown", "/api/remote/configure"):
                if not self.require_local_host():
                    return
                access = "local"
            else:
                access = self.require_access(allow_public_remote=(ruta == "/api/remote/login"))
                if not access:
                    return
            try:
                origen = self.headers.get("Origin")
                if access == "local":
                    permitidos = {f"http://{host}" for host in self.local_hosts()}
                elif access == "web":
                    host_hdr = self.normalized_host()
                    permitidos = {f"https://{host_hdr}"}
                    if not enforce_https:
                        permitidos.add(f"http://{host_hdr}")
                else:
                    active_host = self.active_remote_host()
                    permitidos = {f"https://{active_host}"} if active_host else set()
                if origen and origen not in permitidos:
                    self.responder(403, {"error": "Origen no permitido"})
                    return
                if access == "remote" and not origen:
                    self.responder(403, {"error": "Origen requerido para acceso remoto"})
                    return
                if access == "remote" and (
                    ruta in REMOTE_RESTRICTED_POST_EXACT
                    or any(ruta.startswith(prefix) for prefix in REMOTE_RESTRICTED_POST_PREFIXES)
                ):
                    log_remote_event(
                        "blocked_sensitive_operation",
                        client_ip=self.client_ip(),
                        method="POST",
                        path=ruta,
                        status=403,
                        detail="Operación de control/calibración bloqueada desde acceso remoto",
                    )
                    self.responder(
                        403,
                        {"error": "Operación sensible restringida a la estación local por seguridad."},
                    )
                    return
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Se requiere JSON")
                longitud = int(self.headers.get("Content-Length", 0))
                maximo = {"/api/calibracion/imagen": 9 * 1024 * 1024,
                          "/api/diagnostics/preview": scenario_replay.MAX_BYTES,
                          "/api/quality/reinspection": MAX_REINSPECTION_REQUEST}.get(self.path, 4096)
                if not 0 < longitud <= maximo:
                    raise ValueError("Tamaño de mensaje no válido")
                raw = self.rfile.read(longitud)
                datos = scenario_replay.decode(raw) if self.path == "/api/diagnostics/preview" else json.loads(raw)
                if not isinstance(datos, dict):
                    raise ValueError("Se requiere un objeto JSON")
                if self.path == "/api/shutdown":
                    supplied = datos.get("token")
                    if (not shutdown_token or not isinstance(supplied, str)
                            or not hmac.compare_digest(supplied, shutdown_token)):
                        self.responder(403, {"error": "Token de cierre no válido"})
                        return
                    self.responder(200, {"status": "stopping"})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return
                if self.path == "/api/remote/configure":
                    supplied = datos.get("token")
                    if (not shutdown_token or not isinstance(supplied, str)
                            or not hmac.compare_digest(supplied, shutdown_token)):
                        self.responder(403, {"error": "Token de administración no válido"})
                        return
                    enabled = bool(datos.get("enabled", False))
                    if not enabled:
                        with remote_lock:
                            remote_state.update({
                                "enabled": False,
                                "host": None,
                                "pin": None,
                                "secret": None,
                                "failures": [],
                                "sessions": {},
                            })
                        log_remote_event(
                            "tunnel_disabled",
                            client_ip=self.client_ip(),
                            method="POST",
                            path=ruta,
                            status=200,
                            detail="Túnel remoto desactivado y sesiones revocadas",
                        )
                        self.responder(200, {"enabled": False})
                        return
                    host = str(datos.get("host", "")).strip().lower()
                    pin = str(datos.get("pin", "")).strip()
                    if not remote_host_pattern.fullmatch(host) or len(pin) < 6 or len(pin) > 32:
                        self.responder(400, {"error": "Host remoto o PIN no válido"})
                        return
                    with remote_lock:
                        remote_state.update({
                            "enabled": True,
                            "host": host,
                            "pin": pin,
                            "secret": secrets.token_bytes(32),
                            "failures": [],
                            "sessions": {},
                        })
                    log_remote_event(
                        "tunnel_configured",
                        client_ip=self.client_ip(),
                        method="POST",
                        path=ruta,
                        status=200,
                        detail=f"Túnel HTTPS configurado para {host}",
                    )
                    self.responder(200, {"enabled": True, "host": host})
                    return
                if self.path == "/api/remote/login":
                    now = time.monotonic()
                    supplied_pin = str(datos.get("pin", "")).strip()
                    rate_limited = False
                    valid = False
                    session_token = None
                    with remote_lock:
                        remote_state["failures"] = [ts for ts in remote_state["failures"] if now - ts < 300]
                        if len(remote_state["failures"]) >= 5:
                            rate_limited = True
                        else:
                            expected_pin = remote_state["pin"]
                            valid = bool(remote_state["enabled"] and expected_pin) and hmac.compare_digest(supplied_pin, expected_pin)
                            if not valid:
                                remote_state["failures"].append(now)
                            else:
                                remote_state["failures"].clear()
                                sessions = remote_state.setdefault("sessions", {})
                                for k, exp in list(sessions.items()):
                                    if exp <= now:
                                        sessions.pop(k, None)
                                while len(sessions) >= 128:
                                    sessions.pop(next(iter(sessions)))
                                session_token = secrets.token_hex(32)
                                sessions[hashlib.sha256(session_token.encode("utf-8")).hexdigest()] = now + session_ttl
                    if rate_limited:
                        log_remote_event(
                            "login_rate_limited",
                            client_ip=self.client_ip(),
                            method="POST",
                            path=ruta,
                            status=429,
                            detail="Límite de intentos excedido (5/5 min)",
                        )
                        self.responder(429, {"error": "Demasiados intentos. Espera 5 minutos."})
                        return
                    if not valid:
                        log_remote_event(
                            "login_failed",
                            client_ip=self.client_ip(),
                            method="POST",
                            path=ruta,
                            status=401,
                            detail="PIN incorrecto",
                        )
                        self.responder(401, {"error": "PIN incorrecto"})
                        return
                    log_remote_event(
                        "login_success",
                        client_ip=self.client_ip(),
                        method="POST",
                        path=ruta,
                        status=200,
                        detail="Sesión remota de monitoreo autenticada",
                    )
                    cookie = f"{remote_cookie_name}={session_token}; Path=/; HttpOnly; SameSite=Lax; Secure; Max-Age={int(max(1, session_ttl))}"
                    self.responder(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie)])
                    return
                if self.path == "/api/remote/logout":
                    raw_cookie = self.headers.get("Cookie") or ""
                    jar = SimpleCookie()
                    try:
                        jar.load(raw_cookie)
                        morsel = jar.get(remote_cookie_name)
                        if morsel and morsel.value:
                            token_hash = hashlib.sha256(morsel.value.encode("utf-8")).hexdigest()
                            with remote_lock:
                                remote_state.setdefault("sessions", {}).pop(token_hash, None)
                    except Exception:
                        pass
                    log_remote_event(
                        "logout",
                        client_ip=self.client_ip(),
                        method="POST",
                        path=ruta,
                        status=200,
                        detail="Sesión remota revocada por el usuario",
                    )
                    cookie = f"{remote_cookie_name}=; Path=/; HttpOnly; SameSite=Lax; Secure; Max-Age=0"
                    self.responder(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie)])
                    return
                if self.path == "/api/commissioning/run":
                    recipe = leer_configuracion(config_path) | {"usar_ia": 0}
                    req_ids = datos.get("scenarios")
                    if req_ids is not None:
                        if not isinstance(req_ids, list) or not all(isinstance(x, str) for x in req_ids):
                            raise ValueError("scenarios debe ser una lista de identificadores.")
                    report = run_commissioning_suite(recipe, req_ids, recipe_path=config_path)
                    self.responder(200, report)
                    return
                if self.path == "/api/visionline/cycle":
                    recipe = leer_configuracion(config_path) | {"usar_ia": 0}
                    fixture_id = str(datos.get("fixture", "correct")).strip()
                    part_id = datos.get("part_id")
                    recipe_id = datos.get("recipe_id")
                    use_http = bool(datos.get("use_http", False))
                    fallback_to_sim = bool(datos.get("fallback_to_sim", False))
                    result = visionline_bridge.run_cycle(
                        recipe,
                        fixture_id=fixture_id,
                        part_id=part_id if isinstance(part_id, str) else None,
                        recipe_id=recipe_id if isinstance(recipe_id, str) else None,
                        use_http=use_http,
                        fallback_to_sim=fallback_to_sim,
                    )
                    self.responder(200, result)
                    return
                if self.path == "/api/io/simulate-plc":
                    frames = datos.get("frames")
                    if frames is not None and not isinstance(frames, list):
                        raise ValueError("frames debe ser una lista de tramas I/O.")
                    result = run_plc_io_sequence(frames)
                    self.responder(200, result)
                    return
                if self.path == "/api/io/physical-check":
                    with cerrojo:
                        has_fault = sistema.emergencia or (sistema.control is not None and sistema.control.estado == "FALLO")
                        hb_ok = (time.monotonic() - sistema.ultimo_contacto <= sistema.HEARTBEAT_TIMEOUT) or not sistema.activo
                    gate = validate_physical_control_request(
                        access=access,
                        operator_confirmed=bool(datos.get("operator_confirmed", False)),
                        hardware_safety_acknowledged=bool(datos.get("hardware_safety_acknowledged", False)),
                        has_active_fault=has_fault,
                        heartbeat_valid=hb_ok,
                    )
                    self.responder(200 if gate["allowed"] else 403, gate)
                    return
                if self.path == "/api/oee/context":
                    with cerrojo:
                        ctx = sistema.set_production_context(
                            batch_id=datos.get("batch_id"),
                            shift=datos.get("shift"),
                        )
                    self.responder(200, ctx)
                    return
                if self.path == "/api/maintenance/interventions":
                    rec = maintenance_store.log_intervention(datos)
                    self.responder(201, rec)
                    return
                if self.path == "/api/maintenance/mode":
                    if not self.require_local_host():
                        return
                    active = bool(datos.get("active", False))
                    with cerrojo:
                        sistema.set_maintenance_mode(active)
                    state = maintenance_store.set_mode(
                        active=active,
                        technician=str(datos.get("technician", "operator")),
                        reason=str(datos.get("reason", "")),
                    )
                    self.responder(200, state)
                    return
                if self.path.startswith("/api/diagnostics/"):
                    self.diagnostic_request(self.path, datos)
                    return
                if self.path == "/api/operations/connect":
                    if not self.require_local_host():
                        return
                    self.connect_operations(datos)
                    return
                if self.path == "/api/operations/reconnect":
                    if not self.require_local_host():
                        return
                    self.reconnect_operations(datos)
                    return
                if self.path == "/api/operations/reconnect-local-instance":
                    if not self.require_local_host():
                        return
                    self.reconnect_local_instance(datos)
                    return
                if self.path == "/api/operations/forget":
                    if not self.require_local_host():
                        return
                    self.forget_saved_connection(datos)
                    return
                if self.path == "/api/orders":
                    self.order_request(self.path, datos)
                    return
                if self.path in ("/api/quality/disposition", "/api/quality/reinspection", "/api/quality/release"):
                    self.quality_request(self.path, datos)
                    return
                with cerrojo:
                    if self.path == "/api/settings/ui":
                        if "language" in datos:
                            lang = str(datos["language"]).strip().lower()
                            if lang not in VALID_LANGUAGES:
                                raise ValueError("Idioma no válido")
                            app_settings["ui"]["language"] = lang
                        if "theme" in datos:
                            theme = str(datos["theme"]).strip().lower()
                            if theme not in VALID_THEMES:
                                raise ValueError("Tema no válido")
                            app_settings["ui"]["theme"] = theme
                        save_settings(data_root, app_settings)
                        self.responder(200, {"ui": dict(app_settings["ui"])})
                        return
                    if self.path == "/api/settings/simulation":
                        if sistema.activo:
                            raise ValueError("Detén el ciclo antes de cambiar parámetros de simulación")
                        defaults = simulation_defaults(config_path)
                        if datos.get("reset") is True:
                            app_settings["simulation"] = dict(defaults)
                        else:
                            app_settings["simulation"] = validate_simulation(datos, app_settings["simulation"])
                        save_settings(data_root, app_settings)
                        sistema.aplicar_configuracion_manual(
                            app_settings["simulation"]["vueltas"],
                            app_settings["simulation"]["umbral_presion"],
                        )
                        self.responder(200, {"simulation": dict(app_settings["simulation"])})
                        return
                    if self.path == "/api/settings/vision":
                        if sistema.activo:
                            raise ValueError("Detén el ciclo antes de cambiar la configuración de visión IA")
                        if "confidence_threshold" in datos:
                            raw_t = datos["confidence_threshold"]
                            if isinstance(raw_t, bool):
                                raise ValueError("El umbral de confianza debe ser numérico")
                            threshold = round(float(raw_t), 2)
                            if not 0.50 <= threshold <= 0.99:
                                raise ValueError("El umbral de confianza debe estar entre 0.50 y 0.99")
                            app_settings["vision"]["confidence_threshold"] = threshold
                        if "active_profile" in datos:
                            profile = str(datos["active_profile"]).strip()
                            if profile != "default" and not VERSION_ID_RE.fullmatch(profile):
                                raise ValueError("Perfil de modelo IA no válido")
                            available_ids = {item["id"] for item in list_vision_profiles(data_root) if item["available"]}
                            if profile not in available_ids:
                                raise ValueError("El perfil de modelo seleccionado no está disponible")
                            app_settings["vision"]["active_profile"] = profile
                        save_settings(data_root, app_settings)
                        sistema.confidence_threshold = app_settings["vision"]["confidence_threshold"]
                        sistema.active_vision_profile = app_settings["vision"]["active_profile"]
                        if sistema.usar_ia:
                            sistema.configurar_ia(False)
                            sistema.configurar_ia(True)
                        self.responder(200, {
                            "vision": {
                                "confidence_threshold": app_settings["vision"]["confidence_threshold"],
                                "active_profile": app_settings["vision"]["active_profile"],
                                "profiles": list_vision_profiles(data_root),
                            }
                        })
                        return
                    if self.path.startswith("/api/calibracion/"):
                        if sistema.activo:
                            raise ValueError("Detén el ciclo antes de calibrar")
                        es_calidad = self.path.startswith("/api/calibracion/calidad/")
                        destino = calibracion_calidad if es_calidad else calibracion
                        acciones = {"categoria": destino.categoria, "imagen": destino.imagen,
                                    "entrenar": destino.iniciar}
                        if es_calidad:
                            acciones["eliminar_categoria"] = destino.eliminar_categoria
                        accion = self.path.rsplit("/", 1)[-1]
                        if accion == "aplicar":
                            sistema.configurar_ia(False)
                            destino.aplicar()
                            if not es_calidad:
                                active_ver = destino.estado().get("version_activa")
                                if active_ver and VERSION_ID_RE.fullmatch(active_ver):
                                    app_settings["vision"]["active_profile"] = active_ver
                                    sistema.active_vision_profile = active_ver
                                    save_settings(data_root, app_settings)
                        elif accion in acciones:
                            acciones[accion](datos)
                        else:
                            raise ValueError("Acción de calibración desconocida")
                        estado = destino.estado()
                    else:
                        estado = None
                    if estado is not None:
                        pass
                    elif self.path in ("/api/iniciar", "/api/simular", "/api/vision") and calibracion.estado()["fase"] == "entrenando":
                        raise ValueError("Espera a que termine la calibración")
                    elif self.path == "/api/iniciar":
                        sistema.iniciar(datos.get("cliente"), usar_ia=datos.get("ia"))
                    elif self.path == "/api/simular":
                        override = app_settings["simulation"] if settings_path(data_root).is_file() else None
                        sistema.iniciar(datos.get("cliente"), config_path,
                                        usar_ia=datos.get("ia"), ruta_cajas=boxes_path,
                                        parametros_override=override)
                    elif self.path == "/api/vision":
                        sistema.configurar_ia(datos.get("ia"))
                    elif self.path == "/api/contacto":
                        sistema.contacto(datos)
                    elif self.path == "/api/entradas":
                        sistema.entradas(datos)
                    elif self.path == "/api/parar":
                        sistema.parar()
                    elif self.path == "/api/restablecer":
                        sistema.reiniciar()
                    else:
                        self.responder(404, {"error": "Acción desconocida"})
                        return
                    if estado is None:
                        estado = sistema.estado()
                self.responder(200, estado)
            except (ValueError, TypeError, UnicodeDecodeError) as error:
                self.responder(400, {"error": str(error)})
            except OSError:
                self.responder(503, {"error": "Local storage or I/O operation failed."})

    servidor = ThreadingHTTPServer((bind_host, puerto), Peticion)
    servidor.daemon_threads = True
    detener = threading.Event()

    def reloj_control():
        while True:
            with cerrojo:
                sistema.avanzar()
                delay = 0.05 if getattr(sistema, "activo", False) else 0.25
            if detener.wait(delay):
                break

    hilo = threading.Thread(target=reloj_control, daemon=True)
    hilo.start()
    return servidor, sistema, detener, cerrojo


def main():
    parser = argparse.ArgumentParser(description="HMI local de AutoPack")
    parser.add_argument("--host", default=os.getenv("AUTOPACK_HOST", "127.0.0.1"))
    parser.add_argument("--puerto", type=int, default=int(os.getenv("PORT", "8765")))
    parser.add_argument("--abrir", action="store_true", help="Abrir el navegador")
    parser.add_argument("--vista", choices=("proceso", "operaciones", "diagnostics"), default="proceso")
    parser.add_argument("--registros", type=Path, help="Carpeta de registros e inventario; útil para pruebas")
    parser.add_argument("--data-dir", type=Path, help="Directorio persistente de datos de esta instalación")
    parser.add_argument("--config", type=Path, default=BASE / "datos/simulacion_hmi.csv",
                        help="Receta para el botón Simular CSV")
    parser.add_argument("--boxes", type=Path, default=BASE / "datos/cajas_simulacion.csv",
                        help="Lote de colores para Simular CSV sin webcam")
    args = parser.parse_args()
    if args.data_dir is not None:
        os.environ["AUTOPACK_DATA_DIR"] = str(args.data_dir.expanduser().resolve())
    data_directory = args.data_dir.expanduser().resolve() if args.data_dir is not None else get_data_root()
    data_directory.mkdir(parents=True, exist_ok=True)
    operations = None
    dsn = os.getenv("AUTOPACK_DSN") or os.getenv("DATABASE_URL")
    if not dsn:
        try:
            from autopack.local_credentials import load_dsn
            dsn = load_dsn()
        except OSError:
            print("No se pudo recuperar la conexión PostgreSQL cifrada para este usuario de Windows.", flush=True)
    if dsn:
        from autopack.operations import Operations
        from autopack.postgres_service import connect_with_recovery
        operations = Operations(dsn)
        try:
            _, pg_result = connect_with_recovery(dsn, operations.check_schema, max_attempts=4, base_delay=0.6)
            if pg_result.message:
                print(f"[PostgreSQL] {pg_result.message}", flush=True)
        except Exception:
            # Keep the HMI available so Settings can repair an unavailable DB or schema.
            pass
    try:
        servidor, sistema, detener, cerrojo = crear_servidor(
            args.puerto, args.registros, operations=operations, order_token=os.getenv("AUTOPACK_ORDER_TOKEN"),
            quality_token=os.getenv("AUTOPACK_QUALITY_TOKEN"), release_token=os.getenv("AUTOPACK_RELEASE_TOKEN"),
            config_path=args.config, boxes_path=args.boxes, calibration_base=data_directory,
            shutdown_token=os.getenv("AUTOPACK_SHUTDOWN_TOKEN"), host=args.host)
    except OSError as error:
        print(f"No se pudo iniciar el servidor: {error}. Prueba --puerto 8766.")
        return 1
    direccion = f"http://127.0.0.1:{servidor.server_port}"
    if args.vista != "proceso":
        direccion += f"/?vista={args.vista}"
    print(f"AutoPack HMI: {direccion}\nMantén esta ventana abierta. Ctrl+C para cerrar.", flush=True)
    if args.abrir:
        webbrowser.open(direccion)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        detener.set()
        with cerrojo:
            sistema.cerrar()
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
