# AutoPack — Industrial Simulation, HMI & Diagnostics Platform

[![AutoPack CI](https://github.com/alexanderlopezz26/autopack/actions/workflows/checks.yml/badge.svg)](https://github.com/alexanderlopezz26/autopack/actions/workflows/checks.yml)
[![Release](https://img.shields.io/github/v/release/alexanderlopezz26/autopack)](https://github.com/alexanderlopezz26/autopack/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.14](https://img.shields.io/badge/Python-3.14.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Windows x64](https://img.shields.io/badge/Portable-Windows%20x64-0078D6?logo=windows&logoColor=white)](docs/portable-windows.md)

**Idioma / Language:** [Español](README.md) · [English](README.en.md)

**AutoPack** is a local industrial engineering and virtual commissioning platform that simulates an automated box-wrapping and classification cell. It combines a discrete-state controller with sensor interlocks, a **bilingual web HMI (Spanish / English)**, visual inspection powered by OpenCV and TensorFlow CPU, a diagnostics and recipe-comparison lab, optional PostgreSQL traceability, and IT/OT adapters for **OPC UA**, **MQTT**, and an **ESP32** bench.

---

## Key Capabilities

| Module | Description |
| --- | --- |
| **Cell Controller & PackML** | Discrete finite-state machine in [`autopack/controlador.py`](autopack/controlador.py) with **16 sequence states** (`ESPERA → CENTRADO → CLASIFICAR → PRESION → BRAZO_AVANCE → ESPERA_FILM → SOLTAR → BRAZO_RETORNO → ESPERA_GIRO → GIRO → SUJETAR_FILM → CORTE → ESPERA_BAJADA → BAJADA → ESPERA_SALIDA → SALIDA`) and **6 terminal states** (`FINALIZADO`, `FALLO`, `RECHAZADO`, `REVISION`, `RETENIDO`, `DETENIDO`), plus an **ISA-TR88.00.02 / PackML** mapping and transition diagnostics layer in [`autopack/packml.py`](autopack/packml.py). |
| **3D Digital Twin & Fidelity** | Interactive 3D cell & ESP32 GPIO bench (`hmi/digital-twin-3d.js`) synchronized 1:1 with the controller, plus automated physical/logical fidelity verification in [`autopack/twin_fidelity.py`](autopack/twin_fidelity.py). |
| **Virtual Commissioning (13 Scenarios)** | Standardized deterministic library in [`autopack/commissioning.py`](autopack/commissioning.py) (normal startup, controlled stop, missing product, missing/misplaced label, jam, sensor/actuator fault, timeout, communication error, recovery, restart, and maintenance intervention) with repeatable SHA-256 digests. |
| **Local Web HMI (ES / EN)** | Responsive interface with **System / Light / Dark** segmented theme control, 6-stage guided walkthrough, Commissioning, filtered OEE, Maintenance, VisionLineEdge panels, and strict Content Security Policy (CSP). |
| **Visual Inspection & VisionLineEdge** | Label classification (OpenCV + TensorFlow CPU / Keras H5), 4-fixture visual demo, quality profile calibration, and closed-loop 8-step **AutoPack ↔ VisionLineEdge** contract in [`autopack/visionline_bridge.py`](autopack/visionline_bridge.py) (autonomous simulation by default, optional non-blocking HTTP). |
| **Real OEE & Maintenance** | Verified Availability, Performance, Quality, OEE, stops, and cycle times in [`autopack/production_oee.py`](autopack/production_oee.py) with period, batch, and shift filters (zero fabricated data), plus component health, stop Pareto, interventions, recovery playbooks, and observed MTBF/MTTR without invented RUL in [`autopack/maintenance.py`](autopack/maintenance.py). |
| **Operations & Quality (PostgreSQL)** | Optional production orders workflow, non-conformance holds, photographic reinspection (SHA-256 fingerprinting), and direct release approval with separated bearer tokens and Windows DPAPI credential protection. |
| **IT/OT Integration & I/O Interface** | Documented controller I/O contract and physical safety gate in [`autopack/io_interface.py`](autopack/io_interface.py), read-only **OPC UA** mirror (`urn:autopack:cell-01`), **MQTT** broker/gateway with optional TLS, and reference **ESP32** bench firmware. |
| **Windows x64 Portable Build** | Self-contained `AutoPack-portable-x64.zip` bundling a native `.NET 10` WinForms tray launcher, embedded CPython 3.14.11, and optional read-only mobile monitoring via **Cloudflare Quick Tunnel + PIN** with activity auditing. |

---

## Architecture

```mermaid
flowchart LR
    Launcher[".NET 10 Tray Launcher\n(AutoPack.exe)"] --> Server["servidor_hmi.py\n(Local HTTP + API)"]
    HMI["Web HMI (ES/EN)\nBrowser / App Window"] <--> Server
    Server <--> Controller["Controlador\n(16+6 Discrete FSM)"]
    Controller <--> Sim["Sensors & Actuators\nIR1..IR7, SP / MB..HN"]
    Controller --> Vision["OpenCV + TensorFlow CPU\n(Keras H5 / Calibration)"]
    Server --> SQLite[("SQLite\nDiagnostics & CSV")]
    Server -. optional .-> PG[("PostgreSQL 18\nOrders & Quality")]
    Server -. optional .-> OPCUA["OPC UA Mirror\n(Read-Only)"]
    Server -. optional .-> MQTT["MQTT Gateway\n& ESP32 Bench"]
```

```text
├── autopack/          # Controller, sensors, actuators, diagnostics, vision, PostgreSQL, OPC UA, MQTT
├── hmi/               # Web HMI (HTML/CSS/JS), ES/EN i18n, themes, station diagram, remote login
├── launcher/          # Self-contained Windows x64 tray launcher (.NET 10 WinForms)
├── migrations/        # Incremental PostgreSQL SQL migrations (001–005)
├── firmware/          # Reference ESP32 bench sketch (MQTT + debounce + ACK)
├── datos/             # Sample CSV recipes and batches
├── modelos/cajas/     # Default bundled Keras H5 vision model and labels
├── docs/              # Windows portable guide, offline architecture map, vision evaluation guide
├── tests/             # Automated pytest suite (controller, HMI, i18n, security, PostgreSQL, portable)
├── main.py            # Deterministic CLI CSV simulation runner
└── servidor_hmi.py    # Local HTTP HMI server and APIs
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed technical architecture, [docs/virtual-commissioning.md](docs/virtual-commissioning.md) for the 13-scenario commissioning suite, PackML mapping, I/O interface, and VisionLineEdge contract, and [docs/diagnostics-architecture.html](docs/diagnostics-architecture.html) for an offline navigable topology map (also served at `/architecture` while the HMI is running).

---

## Highlights

- **Paired Recipe Comparison Lab**: evaluates a baseline recipe against a candidate under identical scenarios and freshly instantiated simulated devices. With the bundled CSV, setting target turns to `3` reduces the normal cycle from **23.15 s** to **21.20 s** simulated (`GIRO` drops from `5.00 s` to `3.00 s`), while the blocked-conveyor fault stops at **1.00 s** on both profiles.
- **Role-Separated Quality Governance (PostgreSQL)**: rejected or review boxes enter **Non-conformances** → **rework** or **scrap** disposition → **reinspection** via bounded PNG upload (SHA-256 fingerprinted) → **direct release** authorized by a separate approval token (`AUTOPACK_RELEASE_TOKEN`) without mutating original cycle counters.
- **Deterministic Synthetic JSON Replay**: load [`docs/examples/centering-deadline.json`](docs/examples/centering-deadline.json) under **Diagnostics → Synthetic JSON Sequence** to inspect a `stage_timeout` in `CENTRADO` at **64.1 s** (stepping between `64.099 s` and `64.100 s`) without altering the live controller or diagnostic history.

---

## Quick Start — Windows Portable (No Installation)

1. Download **`AutoPack-portable-x64.zip`** and its `.sha256` checksum from [GitHub Releases](https://github.com/alexanderlopezz26/autopack/releases/latest).
2. Extract the full `AutoPack-portable-x64` folder (do not run the executable from inside the ZIP).
3. Launch **`AutoPack.exe`**: the first-run wizard lets you select the language (**Español / English**) and persistent data folder (defaults to `%LOCALAPPDATA%\AutoPack\data`). To shut down cleanly, use the tray icon → **Stop AutoPack and exit**.

Optional mobile monitoring via **Cloudflare Quick Tunnel + 6-digit PIN** is available on demand (disabled by default). See [docs/portable-windows.md](docs/portable-windows.md) for updates, non-destructive data import, runtime repair, and local builds.

---

## Quick Start — Development from Source

AutoPack uses **CPython 3.14.11** as a single unified runtime for the HMI, OpenCV, TensorFlow CPU, and PostgreSQL.

```powershell
py -3.14 -m venv .venv-core
.\.venv-core\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-core.txt

# Deterministic CLI CSV simulator
.\.venv-core\Scripts\python.exe main.py --records .autopack-local/demo-csv

# Local web HMI
.\.venv-core\Scripts\python.exe servidor_hmi.py --puerto 8876 --registros .autopack-local/demo-hmi
```

Open `http://127.0.0.1:8876` (or run `iniciar_hmi.bat` to open on an available local port).

### Optional Integrations

- **PostgreSQL**: create a local role/database, set `AUTOPACK_DSN`, apply migrations with `python -m autopack.operations migrate`, and configure the connection in **Settings → PostgreSQL Connection** (encrypted with Windows DPAPI).
- **OPC UA**: with the HMI running on `127.0.0.1:8765`, run `python -m autopack.ot serve` and `python -m autopack.ot read`.
- **MQTT & ESP32 Bench**: run `python -m autopack.broker init`, `python -m autopack.broker serve`, `python -m autopack.mqtt_gateway`, and emulate presses with `python -m autopack.bench_emulator --boot aabbccddeeff0011 --sequence 1`. See [firmware/README.md](firmware/README.md).
- **Offline Vision Evaluation**: see [docs/vision-evaluation.md](docs/vision-evaluation.md) to run `python -m autopack.evaluate`.

---

## Testing, CI & Portable Packaging

```powershell
.\.venv-core\Scripts\python.exe -m pytest tests -q
pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1
```

GitHub Actions (`.github/workflows/checks.yml`) automatically verifies on every push/PR to `main`:

1. **Ruff** static lint checks, dependency consistency (`pip check`), Python bytecode compilation, and Keras H5 compatibility on CPython 3.14.11.
2. JavaScript syntax checks (`node --check`) across all `hmi/*.js` scripts.
3. Full `pytest` suite with coverage (`pytest-cov`) against **PostgreSQL 18** and a standalone CLI simulator smoke test.
4. Full Windows x64 portable ZIP build, SHA-256 verification, clean extraction into a path with spaces, launcher `--self-test`, and controlled startup/shutdown `--smoke-test`.

---

## Technical Decisions & Scope

- **Centralized FSM interlocks**: all motion permissions live inside `Controlador.paso` and `Controlador.actualizar` (comparing timestamps against stage deadlines directly to avoid floating-point subtraction drift).
- **Strict isolation between live control and diagnostics**: both the recipe lab and JSON replay instantiate fresh controllers and simulated devices per run, leaving live cell state untouched.
- **No automatic resume after faults**: terminal states ignore further samples and require an explicit *acknowledge → clear condition → reset* sequence before starting a new cycle.
- **Simulation scope**: timings, interlocks, and metrics belong to the discrete model; this project is not a certified production PLC controller and does not replace physical ESP32 bench or live-camera acceptance.
- **Web / Docker HTTPS deployment**: behind a TLS reverse proxy (Render, Hugging Face Spaces, AWS ALB, or Nginx), set `AUTOPACK_HOST=0.0.0.0`, `AUTOPACK_DEPLOYMENT_MODE=web`, `AUTOPACK_HTTPS_ONLY=1`, `AUTOPACK_ALLOWED_HOSTS=<your-domain>`, and optionally `DATABASE_URL`/`AUTOPACK_DSN` or `AUTOPACK_MQTT_TLS=1` (supports `${PORT:-8080}`, precompressed `gzip`+`ETag` HMI assets, live OEE telemetry in `/api/estado`, Bandit SAST in CI, and `.github/workflows/deploy-web.yml`; defaults to `127.0.0.1` and `0` for portable builds).

See [CHANGELOG.md](CHANGELOG.md) for release history and [SECURITY.md](SECURITY.md) for vulnerability reporting. Released under the [MIT License](LICENSE).
