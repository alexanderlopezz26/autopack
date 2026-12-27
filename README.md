# AutoPack — Plataforma de Simulación, HMI y Diagnóstico Industrial

[![AutoPack CI](https://github.com/alexanderlopezz26/autopack/actions/workflows/checks.yml/badge.svg)](https://github.com/alexanderlopezz26/autopack/actions/workflows/checks.yml)
[![Release](https://img.shields.io/github/v/release/alexanderlopezz26/autopack)](https://github.com/alexanderlopezz26/autopack/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.14](https://img.shields.io/badge/Python-3.14.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Windows x64](https://img.shields.io/badge/Portable-Windows%20x64-0078D6?logo=windows&logoColor=white)](docs/portable-windows.md)

**Idioma / Language:** [Español](README.md) · [English](README.en.md)

**AutoPack** es una plataforma local de ingeniería industrial y *virtual commissioning* que simula una celda automatizada de emplayado y clasificación de cajas. Combina un controlador de estados discretos con enclavamientos de sensores, una **HMI web bilingüe (Español / English)**, inspección visual con OpenCV y TensorFlow CPU, laboratorio de diagnóstico y comparación de recetas, trazabilidad opcional en PostgreSQL, y adaptadores IT/OT para **OPC UA**, **MQTT** y banco **ESP32**.

---

## Capacidades principales

| Módulo | Descripción |
| --- | --- |
| **Controlador de celda y PackML** | Máquina de estados discretos en [`autopack/controlador.py`](autopack/controlador.py) con **16 estados de secuencia** (`ESPERA → CENTRADO → CLASIFICAR → PRESION → BRAZO_AVANCE → ESPERA_FILM → SOLTAR → BRAZO_RETORNO → ESPERA_GIRO → GIRO → SUJETAR_FILM → CORTE → ESPERA_BAJADA → BAJADA → ESPERA_SALIDA → SALIDA`) y **6 estados terminales** (`FINALIZADO`, `FALLO`, `RECHAZADO`, `REVISION`, `RETENIDO`, `DETENIDO`), más capa de mapeo **ISA-TR88.00.02 / PackML** y diagnóstico de transiciones permitidas/rechazadas en [`autopack/packml.py`](autopack/packml.py). |
| **Gemelo Digital 3D y fidelidad** | Ensamble 3D interactivo y banco GPIO ESP32 (`hmi/digital-twin-3d.js`) sincronizado 1:1 con el controlador, más auditoría automatizada de fidelidad física/lógica en [`autopack/twin_fidelity.py`](autopack/twin_fidelity.py). |
| **Virtual Commissioning (13 escenarios)** | Biblioteca estandarizada y determinista en [`autopack/commissioning.py`](autopack/commissioning.py) (arranque normal, parada controlada, falta de producto, etiqueta ausente/mal colocada, atasco, fallo de sensor/actuador, timeout, error de comunicación, recuperación, reinicio e intervención de mantenimiento) con huella SHA-256 repetible. |
| **HMI web local (ES / EN)** | Interfaz responsive con control segmentado **Sistema / Claro / Oscuro**, recorrido guiado de 6 etapas, paneles de Commissioning, OEE filtrado, Mantenimiento, VisionLineEdge y *Content Security Policy* (CSP) estricta. |
| **Inspección visual y VisionLineEdge** | Clasificación de etiquetas (OpenCV + TensorFlow CPU / Keras H5), demostración visual de 4 casos, calibración de perfiles y contrato cerrado de 8 pasos **AutoPack ↔ VisionLineEdge** en [`autopack/visionline_bridge.py`](autopack/visionline_bridge.py) (autónomo en simulación, HTTP opcional sin dependencia obligatoria). |
| **OEE real y mantenimiento** | Cálculo real de Disponibilidad, Rendimiento, Calidad, OEE, paros y tiempos de ciclo en [`autopack/production_oee.py`](autopack/production_oee.py) con filtros por periodo, lote y turno (sin datos ficticios), junto con diagnóstico por componente, Pareto de paros, intervenciones, guías de recuperación e indicadores MTBF/MTTR sin RUL inventado en [`autopack/maintenance.py`](autopack/maintenance.py). |
| **Operaciones y calidad (PostgreSQL)** | Flujo opcional de órdenes de producción, retención de no conformidades, reinspección fotográfica (huella SHA-256) y liberación directa con tokens separados y credenciales cifradas mediante DPAPI en Windows. |
| **Integración IT/OT e interfaz I/O** | Contrato documentado de I/O y compuerta de seguridad física en [`autopack/io_interface.py`](autopack/io_interface.py), espejo **OPC UA** de solo lectura (`urn:autopack:cell-01`), broker/gateway **MQTT** con TLS opcional y firmware de referencia para banco **ESP32**. |
| **Distribución portable Windows x64** | Paquete autocontenido `AutoPack-portable-x64.zip` con lanzador nativo de bandeja (.NET 10 WinForms), CPython 3.14.11 embebido y monitoreo remoto opcional vía **Cloudflare Quick Tunnel + PIN** en modo solo lectura con auditoría de actividad. |

---

## Arquitectura

```mermaid
flowchart LR
    Launcher[".NET 10 Tray Launcher\n(AutoPack.exe)"] --> Server["servidor_hmi.py\n(Local HTTP + API)"]
    HMI["Web HMI (ES/EN)\nBrowser / App Window"] <--> Server
    Server <--> Controller["Controlador\n(16+6 Discrete FSM)"]
    Controller <--> Sim["Sensores & Actuadores\nIR1..IR7, SP / MB..HN"]
    Controller --> Vision["OpenCV + TensorFlow CPU\n(Keras H5 / Calibration)"]
    Server --> SQLite[("SQLite\nDiagnostics & CSV")]
    Server -. opcional .-> PG[("PostgreSQL 18\nOrders & Quality")]
    Server -. opcional .-> OPCUA["OPC UA Mirror\n(Read-Only)"]
    Server -. opcional .-> MQTT["MQTT Gateway\n& ESP32 Bench"]
```

```text
├── autopack/          # Controlador, sensores, actuadores, diagnóstico, visión, PostgreSQL, OPC UA, MQTT
├── hmi/               # HMI web (HTML/CSS/JS), i18n (ES/EN), temas, esquema de estación y login remoto
├── launcher/          # Lanzador de bandeja Windows x64 autocontenido (.NET 10 WinForms)
├── migrations/        # Migraciones SQL incrementales para PostgreSQL (001–005)
├── firmware/          # Sketch de referencia ESP32 (MQTT + debounce + ACK)
├── datos/             # Recetas y lotes CSV de demostración
├── modelos/cajas/     # Modelo Keras H5 por defecto y etiquetas
├── docs/              # Guía portable Windows, mapa de arquitectura offline y evaluación de visión
├── tests/             # Suite automatizada con pytest (controlador, HMI, i18n, seguridad, PostgreSQL, portable)
├── main.py            # Ejecutor CLI determinista de simulación CSV
└── servidor_hmi.py    # Servidor HTTP local de la HMI y APIs
```

Consulta la arquitectura detallada en [ARCHITECTURE.md](ARCHITECTURE.md) *(en inglés)*, la referencia de virtual commissioning, PackML, interfaz I/O y VisionLineEdge en [docs/virtual-commissioning.md](docs/virtual-commissioning.md) *(en inglés)* y el mapa navegable offline en [docs/diagnostics-architecture.html](docs/diagnostics-architecture.html) (también servido en `/architecture` cuando la HMI está en ejecución).

---

## Flujos destacados

- **Comparación pareada de recetas (Laboratorio de diagnóstico)**: compara una receta base contra una candidata bajo exactamente los mismos escenarios y dispositivos simulados recién instanciados. Al ajustar las vueltas objetivo a `3` con el CSV incluido, el ciclo normal pasa de **23.15 s** a **21.20 s** simulados (`GIRO` baja de `5.00 s` a `3.00 s`), mientras que la banda bloqueada se detiene exactamente a **1.00 s** en ambos perfiles.
- **Trazabilidad de calidad con separación de roles (PostgreSQL)**: las cajas rechazadas o en revisión entran a **No conformidades** → decisión de **retrabajo** o **descarte** → **reinspección** subiendo evidencia PNG (verificada con SHA-256 y límites de tamaño/resolución) → **liberación directa** autorizada con un token independiente (`AUTOPACK_RELEASE_TOKEN`) sin alterar los contadores originales de ciclo.
- **Replay determinista de secuencias JSON**: carga [`docs/examples/centering-deadline.json`](docs/examples/centering-deadline.json) en **Diagnóstico → Secuencia sintética JSON** para reproducir paso a paso un `stage_timeout` en `CENTRADO` a los **64.1 s** (inspeccionando la transición exacta entre `64.099 s` y `64.100 s`) sin modificar el controlador en vivo ni el historial.

---

## Uso rápido — Portable para Windows (sin instalación)

1. Descarga **`AutoPack-portable-x64.zip`** y su archivo `.sha256` desde [GitHub Releases](https://github.com/alexanderlopezz26/autopack/releases/latest).
2. Extrae la carpeta completa `AutoPack-portable-x64` (no ejecutes el binario desde dentro del ZIP).
3. Ejecuta **`AutoPack.exe`**: el asistente inicial permite elegir el idioma (**Español / English**) y la carpeta de datos persistentes (por defecto `%LOCALAPPDATA%\AutoPack\data`). Para cerrar correctamente, usa el icono de bandeja → **Detener AutoPack y salir**.

Opcionalmente permite acceso remoto temporal desde celular mediante **Cloudflare Quick Tunnel + PIN de 6 dígitos** (desactivado por defecto). Consulta [docs/portable-windows.md](docs/portable-windows.md) *(en inglés)* para actualizaciones, importación no destructiva de datos, reparación del runtime y compilación local.

---

## Inicio rápido para desarrollo (código fuente)

AutoPack utiliza **CPython 3.14.11** como entorno unificado para la HMI, OpenCV, TensorFlow CPU y PostgreSQL.

```powershell
py -3.14 -m venv .venv-core
.\.venv-core\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-core.txt

# Simulador determinista en terminal (CSV)
.\.venv-core\Scripts\python.exe main.py --records .autopack-local/demo-csv

# HMI web local
.\.venv-core\Scripts\python.exe servidor_hmi.py --puerto 8876 --registros .autopack-local/demo-hmi
```

Abre `http://127.0.0.1:8876` (o ejecuta `iniciar_hmi.bat` para abrir en un puerto libre).

### Integraciones opcionales

- **PostgreSQL**: crea un rol/base local, define `AUTOPACK_DSN`, aplica migraciones con `python -m autopack.operations migrate` y configura la conexión en **Configuración → Conexión PostgreSQL** (cifrada con DPAPI en Windows).
- **OPC UA**: con la HMI activa en `127.0.0.1:8765`, ejecuta `python -m autopack.ot serve` y `python -m autopack.ot read`.
- **MQTT y banco ESP32**: inicia `python -m autopack.broker init`, `python -m autopack.broker serve`, `python -m autopack.mqtt_gateway` y emula eventos con `python -m autopack.bench_emulator --boot aabbccddeeff0011 --sequence 1`. Consulta [firmware/README.md](firmware/README.md) *(en inglés)*.
- **Evaluación offline de visión**: consulta [docs/vision-evaluation.md](docs/vision-evaluation.md) *(en inglés)* para ejecutar `python -m autopack.evaluate`.

---

## Pruebas, CI y construcción del portable

```powershell
.\.venv-core\Scripts\python.exe -m pytest tests -q
pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1
```

GitHub Actions (`.github/workflows/checks.yml`) verifica en cada push/PR hacia `main`:

1. Lint estático con **Ruff**, consistencia de dependencias (`pip check`), compilación Python y compatibilidad del modelo Keras H5 en CPython 3.14.11.
2. Validación de sintaxis JavaScript (`node --check`) en todos los módulos de `hmi/`.
3. Suite completa de `pytest` con reporte de cobertura (`pytest-cov`) contra **PostgreSQL 18** y prueba de humo del simulador CLI.
4. Compilación completa del paquete portable Windows x64, verificación SHA-256, extracción en ruta con espacios, autoprueba del lanzador (`--self-test`) y smoke test de arranque/cierre controlado (`--smoke-test`).

---

## Decisiones técnicas y límites

- **Máquina de estados centralizada**: todos los permisos de movimiento residen en `Controlador.paso` y `Controlador.actualizar` (comparando timestamps contra el vencimiento de cada etapa para evitar errores de redondeo en los límites).
- **Aislamiento entre operación en vivo y diagnóstico**: el laboratorio y el replay instancian controladores y dispositivos nuevos por corrida, dejando intacto el estado de la celda activa.
- **No reanudación automática tras fallo**: los estados terminales dejan de procesar muestras y exigen la secuencia explícita *reconocer → retirar condición → restablecer* antes de iniciar otro ciclo.
- **Alcance de simulación**: los tiempos, enclavamientos y métricas corresponden al modelo discreto; no sustituye un PLC certificado, la validación física del banco ESP32 ni pruebas independientes de visión con cámara real en planta.
- **Despliegue web / Docker con HTTPS**: detrás de un proxy TLS (Render, Hugging Face Spaces, AWS ALB o Nginx), configura `AUTOPACK_HOST=0.0.0.0`, `AUTOPACK_DEPLOYMENT_MODE=web`, `AUTOPACK_HTTPS_ONLY=1`, `AUTOPACK_ALLOWED_HOSTS=<tu-dominio>` y opcionalmente `DATABASE_URL`/`AUTOPACK_DSN` o `AUTOPACK_MQTT_TLS=1` (soporta `${PORT:-8080}`, activos HMI precomprimidos con `gzip`+`ETag`, telemetría OEE en `/api/estado`, Bandit SAST en CI y `.github/workflows/deploy-web.yml`; mantiene `127.0.0.1` y `0` por defecto en el portable).

Consulta el historial de versiones en [CHANGELOG.md](CHANGELOG.md) *(en inglés)* y la política de reporte en [SECURITY.md](SECURITY.md) *(en inglés)*. Licencia [MIT](LICENSE).
