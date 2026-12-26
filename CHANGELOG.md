# Changelog

All notable changes to **AutoPack** are documented in this file. Prebuilt Windows x64 portable archives are published under [GitHub Releases](https://github.com/alexanderlopezz26/autopack/releases).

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
