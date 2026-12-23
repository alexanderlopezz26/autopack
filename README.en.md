# AutoPack — Industrial Simulation, HMI & Diagnostics Platform

**Idioma / Language:** [Español](README.md) · [English](README.en.md)

**AutoPack** is a local industrial engineering and virtual commissioning platform that simulates an automated box-wrapping and classification cell. It combines a discrete-state controller with sensor interlocks, a **bilingual web HMI (Spanish / English)**, visual inspection powered by OpenCV and TensorFlow CPU, a diagnostics and recipe-comparison lab, optional PostgreSQL traceability, and IT/OT adapters for **OPC UA**, **MQTT**, and an **ESP32** bench.

---

## Key Capabilities

| Module | Description |
| --- | --- |
| **Cell Controller** | Discrete state machine (`ESPERA`, `CENTRADO`, `INSPECCION`, `ELEVACION`, `PRESION`, `GIRO`, `CORTE`, `DESCENSO`, `SALIDA`) with 5 simulated sensors (`IR1`, `IR2`, `IR6`, `IR7`, `SP`), 6 actuators (`MB`, `AL`, `ME`, `ST`, `S1`, `HN`), interlocks, and timeout/fault detection. |
| **Local Web HMI (ES / EN)** | Responsive interface with **System / Light / Dark** themes, 6-stage guided walkthrough, interactive controls, CSV simulation, and strict Content Security Policy (CSP). |
| **Visual Inspection & Calibration** | Label classification (OpenCV + TensorFlow CPU / Keras H5) with a deterministic 4-fixture synthetic visual demo, quality profile training, and validation gates. |
| **Diagnostics Lab** | Fault injection (link loss, blocked conveyor, stuck IR2, pressure timeout), step-by-step replay on the station schematic, synthetic JSON sequence replay, and paired recipe comparisons. |
| **Operations & Quality (PostgreSQL)** | Optional production orders workflow, non-conformance holds, photographic reinspection (SHA-256 fingerprinting), and direct release approval with separated bearer tokens and Windows DPAPI credential protection. |
| **IT/OT Integration** | Read-only **OPC UA** mirror (`urn:autopack:cell-01`), **MQTT** broker/gateway with idempotent deduplication, and reference **ESP32** bench firmware. |
| **Windows x64 Portable Build** | Self-contained `AutoPack-portable-x64.zip` bundling a native .NET 10 WinForms tray launcher and embedded CPython 3.14.11. No installer, no Windows services, and no Python/.NET required on the target machine. |

---

## Repository Structure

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

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed technical architecture and [docs/diagnostics-architecture.html](docs/diagnostics-architecture.html) for an offline navigable topology map (also served at `/architecture` while the HMI is running).

---

## Quick Start — Windows Portable (No Installation)

1. Download **`AutoPack-portable-x64.zip`** (and its `.sha256` checksum) from GitHub **Releases**.
2. Extract the full `AutoPack-portable-x64` folder (do not run the executable from inside the ZIP).
3. Launch **`AutoPack.exe`**.
   - The first-run wizard lets you select the language (**Español / English**) and persistent data folder (defaults to `%LOCALAPPDATA%\AutoPack\data`).
   - The HMI opens in a standalone app window while the launcher stays in the Windows system tray.
   - To shut down cleanly, right-click the tray icon and choose **Stop AutoPack and exit**.

The portable package embeds CPython 3.14.11 and all pinned dependencies (TensorFlow CPU, OpenCV, Pillow, `psycopg`). It also supports opt-in mobile monitoring via **Cloudflare Quick Tunnel + 6-digit session PIN** (disabled by default).

See [docs/portable-windows.md](docs/portable-windows.md) (Spanish) for update, data import, runtime repair, and local build details.

---

## Quick Start — Development from Source

AutoPack uses **CPython 3.14.11** as a single unified runtime for the HMI, OpenCV, TensorFlow CPU, and PostgreSQL.

### 1. Create the virtual environment and install pinned dependencies

```powershell
py -3.14 -m venv .venv-core
.\.venv-core\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-core.txt
```

### 2. Run the CLI simulator (CSV)

```powershell
.\.venv-core\Scripts\python.exe main.py --records .autopack-local/demo-csv
```

### 3. Launch the local web HMI

```powershell
.\.venv-core\Scripts\python.exe servidor_hmi.py --puerto 8876 --registros .autopack-local/demo-hmi
```

Open `http://127.0.0.1:8876` in your browser (or run `iniciar_hmi.bat` to open automatically on an available local port).

- **Process**: expand the 6-stage guided walkthrough or run **Simulate CSV** with the webcam disabled to process the sample batch (`datos/simulacion_hmi.csv`).
- **Operations → Inspection**: automatically runs the visual detector against 4 synthetic fixtures (correct, missing, shifted, and tilted labels).
- **Diagnostics (`/?vista=diagnostics`)**: inject fault scenarios, step through recorded events on the station schematic, replay [docs/examples/centering-deadline.json](docs/examples/centering-deadline.json) without saving, or run paired recipe comparisons.

---

## Optional Integrations

### PostgreSQL (Orders, Non-Conformances, Reinspection & Release)

PostgreSQL is strictly optional and external. To enable persistent operations:

```sql
CREATE ROLE autopack_app LOGIN PASSWORD 'replace-with-a-local-password';
CREATE DATABASE autopack OWNER autopack_app;
```

Apply migrations from PowerShell:

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '5432'
$env:PGDATABASE = 'autopack'
$env:PGUSER = 'autopack_app'
$secure = Read-Host 'PostgreSQL password' -AsSecureString
$env:PGPASSWORD = [pscredential]::new('autopack_app', $secure).GetNetworkCredential().Password
$env:AUTOPACK_DSN = "host=$env:PGHOST port=$env:PGPORT dbname=$env:PGDATABASE user=$env:PGUSER sslmode=disable"
.\.venv-core\Scripts\python.exe -m autopack.operations migrate
```

Then configure the connection in **Settings → PostgreSQL Connection** inside the HMI (on Windows, credentials are encrypted per-user with DPAPI). To seed synthetic quality cases into a demo database, run `python -m autopack.operations quality-demo`.

### OPC UA (Read-Only Mirror)

With the HMI running on `127.0.0.1:8765`:

```powershell
.\.venv-core\Scripts\python.exe -m autopack.ot serve
.\.venv-core\Scripts\python.exe -m autopack.ot read
```

### MQTT & ESP32 Bench

```powershell
.\.venv-core\Scripts\python.exe -m autopack.broker init
.\.venv-core\Scripts\python.exe -m autopack.broker serve
```

In separate terminals, start `python -m autopack.mqtt_gateway` and test with `python -m autopack.bench_emulator --boot aabbccddeeff0011 --sequence 1`. See [firmware/README.md](firmware/README.md) for physical ESP32 compilation and acceptance testing.

---

## Vision Evaluation & Portable Packaging

- **Offline vision evaluation**: see [docs/vision-evaluation.md](docs/vision-evaluation.md) for confusion matrices and precision/recall/F1 metrics via `python -m autopack.evaluate`.
- **Build the Windows x64 portable package** (requires Git, Python 3.10+ x64, and .NET 10 SDK):

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1
```

Outputs `artifacts\portable\AutoPack-portable-x64.zip` and its `.sha256` checksum.

---

## Testing & Continuous Integration

Run the full test suite locally:

```powershell
.\.venv-core\Scripts\python.exe -m pytest -q
```

GitHub Actions (`.github/workflows/checks.yml`) automatically verifies on every push/PR to `main`:

1. Dependency consistency (`pip check`), Python bytecode compilation, and Keras H5 model compatibility on CPython 3.14.11.
2. JavaScript syntax checks (`node --check`) across all `hmi/*.js` scripts.
3. Full `pytest` suite against **PostgreSQL 18** and a standalone CLI simulator smoke test.
4. Full Windows x64 portable ZIP build, SHA-256 verification, clean extraction into a path with spaces, launcher `--self-test`, and controlled startup/shutdown `--smoke-test`.

> **Scope:** AutoPack is a local simulation and virtual commissioning platform designed for testing, diagnostics, and engineering demonstrations; it is not a certified production PLC controller.
