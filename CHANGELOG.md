# Changelog

All notable changes to **AutoPack** are documented in this file. Prebuilt Windows x64 portable archives are published under [GitHub Releases](https://github.com/alexanderlopezz26/autopack/releases).

## v1.2.1 — 2027-01-01

### Fixed
- **Remote Tunnel HTTPS & Sensitive Operation Isolation (`servidor_hmi.py`, `launcher/Program.cs`, `tests/test_remote_tunnel_and_apis.py`)**: enforced `X-Forwarded-Proto: https` (HTTP 426 otherwise) on remote tunnel requests, expanded remote read-only POST restrictions to block `/api/maintenance/interventions`, `/api/visionline/cycle`, `/api/diagnostics/{start,recovery,experiments}`, `/api/contacto`, and `/api/settings/ui` (protecting local workstation settings and preventing remote side effects), and enforced Cloudflare Authenticode signature verification before launching any discovered `cloudflared.exe`.
- **Portable `KERAS_HOME` Isolation (`autopack/paths.py`, `autopack/vision.py`, `servidor_hmi.py`, `launcher/Program.cs`)**: routed Keras cache to `<data_root>/cache/keras` (and a temp cache during `--self-test`) so TensorFlow/Keras model loading never fails with `PermissionError` on locked or non-portable `%USERPROFILE%\.keras` directories.
- **HMI & Launcher ES/EN Internationalization (`hmi/i18n.js`, `launcher/Program.cs`)**: added 61 missing English translations for the 3D Digital Twin, ESP32 bench, Commissioning, PackML, VisionLineEdge, OEE, Maintenance, and Quick Guide views, and localized remaining hardcoded Spanish launcher dialogs.

### Added
- **Supply Chain & Release Integrity (`.github/workflows/release.yml`, `crear_portable_windows.ps1`)**: added CycloneDX 1.5 SBOM (`AutoPack-sbom.cdx.json`) and GitHub Actions build provenance attestation (`actions/attest-build-provenance`), plus Windows SmartScreen and SHA-256 verification notes in `LEEME-PORTABLE.txt`.

## v1.2.0 — 2027-01-02 (Goal 05 Deep Virtual Commissioning Evolution)

### Added
- **Digital Twin Envelope, Collision & Pause/Reset Verification (`autopack/twin_fidelity.py`, `hmi/digital-twin-3d.js`)**: added physical cell bounds (`X`, `Z lift`, `ST`, `S1`, `ADC`), 4 mechanical collision invariants, mid-cycle pause/reset zero-ghost-motion verification across `CENTRADO`/`PRESION`/`GIRO`/`CORTE`, and a live engineering telemetry HUD (`#twin-kinematics-hud`) beneath the 3D viewport.
- **Commissioning Evidence Inspector, Regression Diff & JSON Export (`autopack/commissioning.py`, `hmi/commissioning.js`)**: added `compare_commissioning_runs()`, clickable row evidence inspector (preconditions, expected vs observed sequence, acceptance criteria, collision/envelope summary), and downloadable JSON commissioning report.
- **PackML Command Matrix, Interactive PLC/OPC UA Verification & Physical Safety Gate (`autopack/io_interface.py`, `servidor_hmi.py`, `hmi/commissioning.js`)**: added live PackML command evaluation matrix + 16-state reference table, `POST /api/io/simulate-plc`, loopback-only `GET /api/io/opcua-probe` (verified against a real `OpcUaMirror` + `asyncua.Client`), and read-only `GET /api/io/physical-check` pre-flight gate diagnostics.
- **VisionLineEdge Fail-Safe Hold (`autopack/visionline_bridge.py`)**: defaulted HTTP timeout/unreachable errors to safe `REVISION` (PackML `HELD`) instead of silent pass, added `timeout_fault` fixture, live loopback HTTP contract tests (`PASS`/`FAIL`/`500`), and explicit kraft-box visual scope notice.
- **OEE Formulas, CSV Export, Maintenance History/Trends & Remote Session Expiration (`autopack/production_oee.py`, `servidor_hmi.py`, `hmi/app.js`, `hmi/commissioning.js`)**: exposed ISO 22400 formulas/units + formula-safe `GET /api/oee/export`, added Maintenance fault history table and daily trend view, added configurable `remote_session_ttl_s` with `session_expired` audit logging, and added an explicit `Cerrar sesión remota` button in remote read-only mode.

### Changed
- **Full-HMI UI/UX, Typography, Forms & Remote Login Redesign (`hmi/remote-login.html`, `hmi/remote-login.js`, `hmi/index.html`, `hmi/styles.css`, `hmi/themes.css`, `hmi/i18n.js`)**: upgraded `/remote-login` to match the HMI Design System with the 3-state segmented theme control + circular `startViewTransition` reveal, read-only security badge and reassurance strip, doubled error validation (`aria-invalid` / `:user-invalid`), and loading feedback; balanced desktop/tablet/mobile KPI grids for OEE (4×2) and Maintenance (5 + full-width predictive/RUL callout); added semantic soft-fill status badges, balanced prose measure (`68ch`), centered dashed empty states, `>= 44px` mobile touch targets, and form `:user-invalid` cues across dark and light modes.

### Fixed
- **HMI Layout, Diagram & i18n Round-Trip (`hmi/index.html`, `hmi/styles.css`, `hmi/i18n.js`)**: moved `<footer>` below `#diagnostics-view` so it no longer renders above the Diagnostics subnav, resolved the top-left SVG label collision in the station diagram, fixed button styling on `<a id="oee-export-csv" class="boton secundario">`, prevented sticky header subnav clipping with `scroll-margin-top`, and drained synchronous `MutationObserver` records (`observer.takeRecords()`) in `hmi/i18n.js` so switching `ES -> EN -> ES` restores Spanish labels accurately without reload.

## v1.2.0 — 2026-12-27

### Added
- **Digital Twin Fidelity Suite (`autopack/twin_fidelity.py`, `tests/test_twin_fidelity.py`)**: deterministic kinematic model and 8-dimension control-fidelity auditor checking logical state, actuator/sensor bindings, thermal/grip interlocks, dwell timings, safe stops, and 3-step recovery; fixed `hmi/digital-twin-3d.js` live-state mapping so every 3D motion tracks all 16 controller states and terminal states 1:1.
- **13-Scenario Virtual Commissioning Library (`autopack/commissioning.py`, `GET /api/commissioning/scenarios`, `POST /api/commissioning/run`)**: reproducible scenarios covering normal startup, controlled stop, missing product, missing label, misplaced label, jam, sensor fault, timeout, actuator fault, communication error, recovery, restart, and maintenance intervention with deterministic SHA-256 comparison digests.
- **ISA-TR88.00.02 / PackML Mapping & Transition Diagnostics (`autopack/packml.py`, `GET /api/state-model`)**: non-destructive mapping of all 16 operational states and terminal states to PackML modes/states/tags, tracking allowed transitions, rejected commands with reasons, time in state, deadlines, and alarms.
- **Controller I/O Interface & Physical Safety Gate (`autopack/io_interface.py`, `GET /api/io/contract`, `POST /api/io/physical-check`)**: documented ESP32/PLC/OPC UA/MQTT signal table, external PLC test harness, extended OPC UA mirror nodes (`PackMLState`, `ExecutionSource`, `SensorsJSON`, `ActuatorsJSON`), and multi-factor physical-control safety boundary keeping simulated mode as default and machine safety strictly outside the web app.
- **AutoPack ↔ VisionLineEdge 8-Step Contract (`autopack/visionline_bridge.py`, `GET /api/visionline/contract`, `POST /api/visionline/cycle`)**: closed-loop inspection cycle running autonomously in simulation with synthetic OpenCV PNG evidence and optional non-blocking HTTP integration (`AUTOPACK_VISIONLINE_URL`).
- **Real Simulator OEE & Maintenance Module (`autopack/production_oee.py`, `autopack/maintenance.py`, `/api/oee`, `/api/oee/context`, `/api/maintenance/*`)**: honest Availability/Performance/Quality/OEE from actual simulator cycles with period/batch/shift filters (showing `Sin datos` when empty instead of synthetic 100%), component diagnostics, Pareto stop causes, recurring alarms, recovery playbooks, intervention logging, PackML `MAINTENANCE` mode, and observed MTBF/MTTR with a strict data-sufficiency gate (no fabricated RUL).
- **HMI Virtual Commissioning Panels (`hmi/commissioning.js`, `hmi/index.html`, `hmi/styles.css`, `hmi/themes.css`, `hmi/i18n.js`)**: bilingual ES/EN subviews for Commissioning, PackML & I/O Contract, VisionLineEdge 8-step evidence, filtered OEE, Maintenance, and Remote Activity log with container-responsive tables verified across 5 viewports in dark and light modes.
- **Documentation**: added [docs/virtual-commissioning.md](docs/virtual-commissioning.md) and updated `ARCHITECTURE.md`, `docs/portable-windows.md`, `README.md`, and `README.en.md`.

### Fixed
- **Cloudflare Quick Tunnel reliability & remote security (`launcher/Program.cs`, `servidor_hmi.py`)**: replaced raw UDP/53 NS-only DNS checks with DNS-over-HTTPS (DoH) readiness probes plus direct HTTPS login verification, added `http2 -> quic` protocol fallback and unexpected-disconnect process watchdog, cleared active sessions on reconfigure/disable, switched remote session cookie to `SameSite=Lax` while preserving strict HTTPS `Origin` CSRF checks, enforced read-only remote monitoring (`HTTP 403` on sensitive machine control/calibration/config endpoints), fixed a lock re-entrancy deadlock on failed remote logins, and added persistent remote activity auditing (`logs/remote_audit.jsonl`, `GET /api/remote/activity`).

## v1.1.1 — 2026-12-26

### Security
- Replaced static remote HMAC session cookies with revocable server-side random tokens (`secrets.token_hex(32)`), SHA-256 storage, 12 h server expiry, bounded session eviction, `SameSite=Strict`, and true server-side invalidation on `/api/remote/logout`.
- Restricted `/api/operations/{connect,reconnect,reconnect-local-instance,forget}` to `require_local_host()` so remote PIN sessions cannot trigger SSRF or modify local PostgreSQL DPAPI profiles.
- Prevented raw `OSError` filesystem path disclosure in HTTP error responses and neutralized CSV formula injection in `autopack/inventario.py`.
- Hardened `Dockerfile` (non-root `appuser`, `.dockerignore`, `requirements-core.txt`, `AUTOPACK_HOST=0.0.0.0`, dynamic `${PORT:-8080}`) and aligned `docker-compose.yml` (`AUTOPACK_DSN`, required `AUTOPACK_DB_PASSWORD`, `AUTOPACK_HTTPS_ONLY`).
- Standardized `AUTOPACK_HTTPS_ONLY=1` (`308`/`426` HTTP→HTTPS enforcement, HSTS preload, `Cross-Origin-Opener-Policy`), added `AUTOPACK_DEPLOYMENT_MODE=web`, `AUTOPACK_ALLOWED_HOSTS` / `RENDER_EXTERNAL_HOSTNAME`, `DATABASE_URL` alias, `--host`, and `/healthz` + `/readyz` endpoints.
- Added precompressed `gzip` + SHA-256 `ETag` (`304 Not Modified`) static caching for `hmi/*`, real-time `oee` telemetry in `/api/estado`, optional MQTT TLS (`AUTOPACK_MQTT_TLS=1`, `AUTOPACK_MQTT_CA_CERTS`), skeleton shimmer CSS, Bandit SAST in CI, and optional `.github/workflows/deploy-web.yml`.
- Wired live OEE KPI strip (`OEE`, `Disponibilidad`, `Rendimiento`, `Calidad`) into the main HMI header and reduced idle CPU usage in `reloj_control()` (0.25 s cadence when idle, 0.05 s when active).
- Added interactive zero-dependency 3D Digital Twin & real ESP32 Electronics Bench (`hmi/digital-twin-3d.js`) mapped 1:1 to `CODIGO_BANDA_NUEVO.ino` GPIO pins (IR1/IR2/IR7/SP/IR6, MB, ME, AL, HN, S1, ST 28BYJ-48 + L298N + ULN2003), camera orbit/zoom/presets, autonomous 3D demo cycle, and 3-step quick-start guide.
- Redesigned HMI appearance controls with a 3-state segmented control (System / Light / Dark) and circular `document.startViewTransition()` clip-path reveal, added proper panel padding & 1.52× camera framing (390px canvas) to the 3D Digital Twin, aligned `OEE en vivo` into a single 4-column desktop telemetry bar, and eliminated mobile header clipping.

## v1.1.0 — 2026-12-26

### Performance
- Added mtime/size-keyed summary caching in `autopack/inventario.py` to avoid re-reading `inventario.csv` on every state refresh.
- Buffered CSV logging flushes in `autopack/registro.py` (flush on events, every 20 ticks, and on close) to remove synchronous disk flushes from the 50 ms control loop.
- Combined the `SELECT ... FOR SHARE` and `SELECT * FROM orders` round-trips into a single query in `autopack/operations.py`.
- Upgraded HMI polling in `hmi/app.js` to adaptive cadence (150 ms while active, 800 ms when idle, paused when tab is hidden with immediate `visibilitychange` resume).

### Added
- Added `Dockerfile` and `docker-compose.yml` (AutoPack HMI + PostgreSQL 18) for multi-environment execution beyond Windows portable builds.

## v1.0.1 — 2026-12-22

### Added
- MIT `LICENSE`, `SECURITY.md`, `.gitattributes`, and `ruff.toml` linting configuration.
- Automated tag-triggered Windows x64 portable release workflow (`.github/workflows/release.yml`).
- Build-time guard in `crear_portable_windows.ps1` rejecting internal development documents from portable payloads.
- Ruff static checks and `pytest-cov` coverage reporting in GitHub Actions CI.

### Improved
- Standardized bilingual `README.md` (Spanish) and `README.en.md` (English) with verified controller state-machine documentation, Mermaid architecture diagram, highlights, and technical scope.
- Translated `docs/portable-windows.md` to English for consistent technical documentation across `docs/`.

### Verification
- Automated CI checks: `ruff check`, `pip check`, Python bytecode compilation, HMI JS syntax checks (`node --check`), full `pytest` suite against PostgreSQL 18 on CPython 3.14.11, and Windows x64 portable self-test and smoke-test.

## v1.0.0 — 2026-12-22

### Added
- Full ES / EN internationalization across the web HMI, remote login page, and Windows `.NET 10` system-tray launcher, with persisted language and System / Light / Dark theme preferences.
- Strict Content Security Policy (CSP), opt-in mobile monitoring via Cloudflare Quick Tunnel + 6-digit PIN, and safe local PostgreSQL recovery with backoff.
- Self-contained Windows x64 portable distribution (`AutoPack-portable-x64.zip`) bundling embedded CPython 3.14.11, TensorFlow CPU, OpenCV, Pillow, `psycopg`, and the default Keras H5 box-classification model.
