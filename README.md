# AutoPack — Plataforma de Simulación, HMI y Diagnóstico Industrial

**Idioma / Language:** [Español](README.md) · [English](README.en.md)

**AutoPack** es una plataforma local de ingeniería industrial y *virtual commissioning* que simula una celda automatizada de emplayado y clasificación de cajas. Combina un controlador de estados discretos con enclavamientos de sensores, una **HMI web bilingüe (Español / English)**, inspección visual con OpenCV y TensorFlow CPU, laboratorio de diagnóstico y comparación de recetas, trazabilidad opcional en PostgreSQL, y adaptadores IT/OT para **OPC UA**, **MQTT** y banco **ESP32**.

---

## Capacidades principales

| Módulo | Descripción |
| --- | --- |
| **Controlador de celda** | Máquina de estados discretos (`ESPERA`, `CENTRADO`, `INSPECCION`, `ELEVACION`, `PRESION`, `GIRO`, `CORTE`, `DESCENSO`, `SALIDA`) con 5 sensores simulados (`IR1`, `IR2`, `IR6`, `IR7`, `SP`), 6 actuadores (`MB`, `AL`, `ME`, `ST`, `S1`, `HN`), enclavamientos y detección de fallos/timeouts. |
| **HMI web local (ES / EN)** | Interfaz responsive con temas **Sistema / Claro / Oscuro**, recorrido guiado de 6 etapas, control interactivo, simulación CSV y CSP estricta. |
| **Inspección visual y calibración** | Clasificación de etiquetas (OpenCV + TensorFlow CPU / Keras H5) con demostración visual determinista de 4 casos sintéticos, entrenamiento de perfiles de calidad y puertas de validación. |
| **Laboratorio de diagnóstico** | Inyección de fallos (pérdida de enlace, banda bloqueada, IR2 atascado, timeout de presión), reproducción paso a paso sobre esquema de estación, replay de secuencias JSON sintéticas y comparación pareada de recetas. |
| **Operaciones y calidad (PostgreSQL)** | Flujo opcional de órdenes de producción, retención de no conformidades, reinspección con evidencia fotográfica (SHA-256) y liberación directa con tokens separados y credenciales cifradas mediante DPAPI en Windows. |
| **Integración IT/OT** | Espejo **OPC UA** de solo lectura (`urn:autopack:cell-01`), broker/gateway **MQTT** con deduplicación e idempotencia, y firmware de referencia para banco **ESP32**. |
| **Distribución portable Windows x64** | Paquete autocontenido `AutoPack-portable-x64.zip` con lanzador nativo de bandeja (.NET 10 WinForms) y CPython 3.14.11 embebido. Sin instalador, sin servicios de Windows y sin requerir Python/.NET en el equipo destino. |

---

## Arquitectura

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

Consulta la documentación técnica detallada en [ARCHITECTURE.md](ARCHITECTURE.md) y el mapa navegable offline en [docs/diagnostics-architecture.html](docs/diagnostics-architecture.html) (también servido en `/architecture` cuando la HMI está en ejecución).

---

## Uso rápido — Portable para Windows (sin instalación)

1. Descarga **`AutoPack-portable-x64.zip`** (y su archivo `.sha256`) desde la sección **Releases** de GitHub.
2. Extrae la carpeta completa `AutoPack-portable-x64` (no ejecutes el binario desde dentro del ZIP).
3. Ejecuta **`AutoPack.exe`**.
   - El asistente inicial permite elegir el idioma (**Español / English**) y la carpeta de datos persistentes (por defecto `%LOCALAPPDATA%\AutoPack\data`).
   - La HMI se abre en una ventana independiente y el lanzador permanece en la bandeja del sistema junto al reloj.
   - Para cerrar correctamente, usa el menú del icono de bandeja → **Detener AutoPack y salir**.

El paquete incluye CPython 3.14.11 embebido y todas las dependencias (TensorFlow CPU, OpenCV, Pillow, `psycopg`). Opcionalmente permite habilitar acceso remoto temporal desde celular mediante **Cloudflare Quick Tunnel + PIN de 6 dígitos** (desactivado por defecto).

Consulta [docs/portable-windows.md](docs/portable-windows.md) para detalles de actualización, importación de datos, reparación del runtime y compilación local del ZIP.

---

## Inicio rápido para desarrollo (código fuente)

AutoPack utiliza **CPython 3.14.11** como entorno unificado para la HMI, OpenCV, TensorFlow CPU y PostgreSQL.

### 1. Crear el entorno e instalar dependencias

```powershell
py -3.14 -m venv .venv-core
.\.venv-core\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-core.txt
```

### 2. Ejecutar el simulador desde terminal (CSV)

```powershell
.\.venv-core\Scripts\python.exe main.py --records .autopack-local/demo-csv
```

### 3. Iniciar la HMI web local

```powershell
.\.venv-core\Scripts\python.exe servidor_hmi.py --puerto 8876 --registros .autopack-local/demo-hmi
```

Abre `http://127.0.0.1:8876` en el navegador (o ejecuta `iniciar_hmi.bat` para abrir directamente en un puerto libre).

- **Proceso**: expande el recorrido guiado de 6 etapas o ejecuta **Simular CSV** con la webcam desactivada para procesar el lote de ejemplo (`datos/simulacion_hmi.csv`).
- **Operaciones → Inspección**: ejecuta automáticamente el diagnóstico visual sobre 4 imágenes sintéticas (correcta, ausente, desplazada e inclinada).
- **Diagnóstico (`/?vista=diagnostics`)**: ejecuta escenarios de fallo, recorre el historial en el esquema de estación, reproduce [docs/examples/centering-deadline.json](docs/examples/centering-deadline.json) sin guardar o compara recetas en paralelo.

---

## Integraciones opcionales

### PostgreSQL (órdenes, no conformidades, reinspección y liberación)

PostgreSQL es completamente opcional y externo. Para habilitar el módulo de operaciones persistentes:

```sql
CREATE ROLE autopack_app LOGIN PASSWORD 'replace-with-a-local-password';
CREATE DATABASE autopack OWNER autopack_app;
```

Aplica las migraciones desde PowerShell:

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

Después configura la conexión en **Configuración → Conexión PostgreSQL** dentro de la HMI (en Windows el DSN se cifra con DPAPI para el usuario actual). Para poblar casos sintéticos de calidad en una base de pruebas: `python -m autopack.operations quality-demo`.

### OPC UA (espejo de solo lectura)

Con la HMI activa en `127.0.0.1:8765`:

```powershell
.\.venv-core\Scripts\python.exe -m autopack.ot serve
.\.venv-core\Scripts\python.exe -m autopack.ot read
```

### MQTT y banco ESP32

```powershell
.\.venv-core\Scripts\python.exe -m autopack.broker init
.\.venv-core\Scripts\python.exe -m autopack.broker serve
```

En terminales separadas, inicia `python -m autopack.mqtt_gateway` y prueba con `python -m autopack.bench_emulator --boot aabbccddeeff0011 --sequence 1`. Consulta [firmware/README.md](firmware/README.md) para compilar y probar en un ESP32 físico.

---

## Evaluación de visión y construcción del portable

- **Evaluación offline de visión**: consulta [docs/vision-evaluation.md](docs/vision-evaluation.md) para métricas de precisión/recall/F1 y matrices de confusión con `python -m autopack.evaluate`.
- **Generar el portable Windows x64** (requiere Git, Python 3.10+ x64 y .NET 10 SDK):

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1
```

Genera `artifacts\portable\AutoPack-portable-x64.zip` y su archivo `.sha256`.

---

## Pruebas e integración continua (CI)

Ejecuta la suite completa localmente:

```powershell
.\.venv-core\Scripts\python.exe -m pytest -q
```

GitHub Actions (`.github/workflows/checks.yml`) valida automáticamente en cada push/PR hacia `main`:

1. Consistencia de dependencias (`pip check`), compilación de bytecode Python y compatibilidad del modelo Keras H5 en CPython 3.14.11.
2. Validación de sintaxis JavaScript (`node --check`) en todos los módulos de `hmi/`.
3. Suite completa de `pytest` contra **PostgreSQL 18** y prueba de humo del simulador CLI.
4. Compilación completa del paquete portable Windows x64, verificación SHA-256, extracción en ruta con espacios, autoprueba del lanzador (`--self-test`) y smoke test de arranque y apagado controlado (`--smoke-test`).

> **Alcance:** AutoPack es una plataforma local de simulación y *virtual commissioning* orientada a pruebas, diagnóstico y formación; no sustituye un controlador industrial certificado ni la validación física de seguridad en planta.
