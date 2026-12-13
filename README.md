# AutoPack Industrial Intelligence Platform

AutoPack simulates a packaging cell with five simulated sensors, six simulated actuators, a web HMI, and optional visual inspection. The software builds on an individual Python simulator and a collaborative 2025 conveyor and stretch-wrap prototype. The ESP32 bench is limited to an input and an LED. The prototype firmware and original model are local reference material.

The project demonstrates discrete-state control, sensor interlocks, fault recovery, and IT/OT integration. Start with the [virtual commissioning walkthrough](PORTFOLIO_GUIDE.md#demostración-de-virtual-commissioning) to inject a link fault, recover the cell, and compare recipes. The [technical interview guide](PORTFOLIO_GUIDE.md) is in Spanish.

## Start the simulator

Run from the project directory in PowerShell. Python 3.14.11 is the recommended Windows runtime for the full core environment. The standard-library CSV and commissioning demos also run on Python 3.14.11.

```powershell
py -3.14 main.py --records .autopack-local/demo-csv
```

Install the pinned core environment to run the inspection demo, the optional integrations, and the test suite.

```powershell
py -3.14 -m venv .venv-core
.\.venv-core\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-core.txt
.\.venv-core\Scripts\python.exe servidor_hmi.py --puerto 8876 --registros .autopack-local/demo-hmi
```

Open [the local HMI](http://127.0.0.1:8876). In **Proceso**, expand **Recorrido guiado de una caja** to follow the six stages without sending commands to the controller. To run the software simulation, select **Simular CSV** with the webcam off to process the three example boxes. Keep the HMI open during the run so it maintains the controller heartbeat. The terminal executes the same state machine with a simulated clock and finishes without waiting for wall time. Use `--boxes` to point the terminal at another single-column `color` CSV. The default recipe is in `datos/simulacion_hmi.csv`.

AutoPack uses CPython 3.14.11 as its single supported Python version. The same requirements manifest includes the HMI, PostgreSQL, OpenCV and TensorFlow CPU dependencies. The Windows x64 and Linux x86-64 dependency sets are checked by CI; the Windows portable archive bundles an embeddable Python runtime and pinned wheels. [CPython 3.14.11 release](https://www.python.org/downloads/release/python-31411/) · [TensorFlow 2.22 Python 3.14 release support](https://github.com/tensorflow/tensorflow/releases/tag/v2.22.0)

After installing the core environment, you can also double-click `iniciar_hmi.bat` to open **Operaciones** on an available local port. Open **Operaciones → Inspección**; **Diagnóstico visual de cajas** loads four synthetic images automatically (correcta, ausente, desplazada e inclinada) and shows the detector result and simulated controller outcome. Use **Volver a ejecutar** to repeat it. If the panel cannot load the images, start the HMI with the `.venv-core` environment so OpenCV is available. Select **Proceso** to open the interactive simulator.

## Portable para Windows

La distribución de Windows 10/11 x64 es **AutoPack-portable-x64.zip**. Extrae la carpeta completa y ejecuta `AutoPack.exe`: un lanzador autocontenido de bandeja inicia el servidor HMI oculto y abre una ventana de navegador independiente. No hay instalador NSIS, servicio Windows ni escritura de registro de instalación; no se necesita Python, Git, Node ni .NET en el equipo de destino.

El ZIP incorpora CPython 3.14.11 embebido y el conjunto de dependencias fijadas, incluidas TensorFlow CPU, OpenCV, Pillow y psycopg. Si falta o se daña una dependencia, el lanzador lo detecta y ofrece repararla dentro de su propio runtime; no modifica otros Python del sistema.

La configuración y los datos persistentes se guardan fuera de la carpeta portable, por defecto en `%LOCALAPPDATA%\AutoPack\data`. El primer inicio permite elegir otra ubicación e importar mediante copia datos de una instalación anterior. Al sustituir la carpeta portable por una nueva versión, se conservan perfiles, credenciales DPAPI de esa cuenta, modelos, calibraciones, datasets y registros. En otra PC o cuenta se ejecuta el asistente inicial; la conexión DPAPI debe volver a validarse porque está ligada al usuario de Windows.

El lanzador permanece junto al reloj de Windows. Cerrar la ventana de la HMI no detiene el servidor; se puede reabrir desde el icono o elegir **Detener AutoPack y salir**. PostgreSQL permanece externo y opcional. AutoPack no instala servicios PostgreSQL, crea bases de datos ni ejecuta migraciones automáticamente.

Consulta [la guía del portable para Windows](docs/portable-windows.md) para la primera ejecución, actualización, importación de datos, reparación y construcción local.

Para generar el ZIP en el equipo de desarrollo se necesita Git, Python x64 3.10+ con pip y .NET 10 SDK. Ejecuta `pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1`. Se producen `dist\AutoPack-portable-x64.zip` y su archivo SHA-256. No se necesita NSIS. CI compila el portable, lo extrae en una ruta limpia y prueba el lanzador, las dependencias, el servidor y su cierre; no sube el paquete grande como artefacto de Actions.

### HMI appearance

The HMI offers **Sistema**, **Claro**, and **Oscuro** in the top-right header. Sistema follows the operating-system prefers-color-scheme setting and responds when it changes. Manual choices persist in the local browser across HMI restarts, including when the launcher selects a different local port. When no preference has been saved, the HMI follows the operating-system appearance (System).

### Run your own batch in the HMI

From the project directory, create a local batch and launch the HMI. Choose a new records directory for an empty inventory.

```powershell
New-Item -ItemType Directory -Force .autopack-local | Out-Null
Set-Content -Encoding utf8 .autopack-local/green-batch.csv -Value 'color','verde'
.\.venv-core\Scripts\python.exe servidor_hmi.py --abrir --puerto 0 --boxes .autopack-local/green-batch.csv --config datos/simulacion_hmi.csv --registros .autopack-local/green-run
```

In **Proceso**, turn the webcam off and select **Simular CSV**. When the cycle finishes, the inventory in `green-run/inventario.csv` gains one green box. The HMI reads both input files each time you start a batch. If it reports an invalid CSV, correct the file and select **Simular CSV** again. Stop the server with Ctrl+C. To run the same batch from the terminal, pass the same `--boxes` and `--config` to `main.py` and use `--records` for its output directory.



En **Diagnóstico → Banco**, ejecuta un escenario o selecciona un ciclo registrado. La sección **Reproducción de eventos y señales** aparece directamente debajo del esquema de la estación y permite pausar, avanzar por eventos, cambiar la velocidad y recorrer el tiempo. La caja, los sensores y actuadores resaltan sus estados registrados; la gráfica y los mensajes se actualizan al avanzar. Es una reproducción de solo lectura, separada del control en vivo.

## CI (integración continua)

GitHub Actions ejecuta **AutoPack CI** en cada pull request hacia `main`, en cada actualización de `main` y bajo solicitud manual. El flujo instala las dependencias fijadas, comprueba `pip`, compila el código Python, valida la sintaxis de los scripts JavaScript de la HMI, ejecuta `pytest` y realiza una ejecución de humo del simulador CSV.

El CI verifica el software y sus rutas HTTP con fixtures locales. No sustituye la aceptación del ESP32 físico, la webcam en el entorno real ni la evaluación independiente de imágenes de cajas.

Consulta [el registro de aceptación UX/UI](docs/ui-ux-acceptance.md) y el [sistema visual](DESIGN.md) para conocer los criterios aplicados a la HMI.

## Run the diagnostic lab

Use the unified AutoPack .venv-core environment (CPython 3.14.11) and a current browser. The diagnostic lab uses Python's standard library and a fresh simulated controller for each cycle. The records directory holds the local SQLite history.

```powershell
py -3.14 -S servidor_hmi.py --puerto 8876 --vista diagnostics --registros .autopack-local/diagnostic-demo
```

Open [Diagnostics](http://127.0.0.1:8876/?vista=diagnostics). Select **IR1 inactivo durante la espera** and run the scenario. The controller stops at 60 simulated seconds. Acknowledge the alarm, remove the simulated fault, and reset the lab. Select **Ciclo normal** and explicitly run it. Use the history selector and slider to inspect the old fault while keeping the current process state intact. The lab remembers the recovery sequence and selected-cycle evidence across server restarts.

The other fixtures cover IR2 remaining active before lowering, a blocked conveyor, pressure confirmation after the deadline, interruption of the simulated input link, and an uncertain inspection result. All scenarios use the same CSV recipe and a 50 ms simulated sampling interval. The normal case and fault traces can be reproduced with the same recipe, scenario version and controller code. Each saved cycle includes the recipe snapshot, signal parameter overrides, and timestamps. The fault lab uses synthetic signals and classification inputs.

The station schematic follows the selected recorded event. Sensor landmarks and confirmed control stages place the box at discrete points. Arrows show recorded actuator commands. For a normal cycle, advance to **Giro y emplayado** and check that ME, SP and the IR7 pulses agree with the signal chart. **Anterior** and **Siguiente** move one event. The time slider and chart scrub the simulated clock. Playback supports 0.5×, 1×, 2× and 4×. The dashboard summarizes the latest 100 cycles and compares their simulated durations.

### Replay a custom signal sequence

In **Diagnóstico**, choose [the centering deadline example](docs/examples/centering-deadline.json) under **Secuencia sintética JSON**, then select **Reproducir sin guardar**. The motor starts at 4.1 s, then stops at 64.1 s with `stage_timeout` in `CENTRADO`. Step backward to inspect the command and the elapsed stage time at 64.099 s.

Use a UTF-8 JSON object with `version: 1` and a `samples` array. Include `ms`, `IR1`, `IR2`, `IR6`, `IR7` and `SP` in each sample. Timestamps are increasing integer milliseconds from 0 to 900,000. ADC counts are integers from 0 to 4095. Optional `emergency` is a boolean and `blocked` is an actuator identifier (`MB`, `AL`, `ME`, `ST`, `S1`, `HN` or an empty string). The limits are 32 KiB and 128 samples. The runner uses the default simulated controller, a fixed red label and one controller update per sample. It validates the entire file, then stops at the first terminal state or at the end of the samples. The preview is temporary and leaves the active recipe, live controller and history untouched.

### Compare recipes in the commissioning lab

In **Diagnóstico**, follow **Comparar recetas en el laboratorio**. Keep the normal and blocked-conveyor scenarios selected, set **Vueltas objetivo** to 3, and run two repetitions. With the included CSV, the normal cycle averages 23.15 simulated seconds for the base and 21.20 for the candidate. Both profiles stop at 1.00 simulated second on a blocked conveyor. Each comparison uses the same scenarios for both recipes. Repetitions are deterministic.

Open **Tiempos por etapa** and select the normal scenario to see `GIRO` at 5.00 versus 3.00 seconds per trial. Select the blocked conveyor to inspect where time was spent before the stop. The chart uses a shared scale for both recipes within each scenario. Stage averages include every trial of that scenario, with zero time for stages the controller did not reach.

Download the JSON to preserve both effective recipes, the scenario version, counts, alarm codes and simulated durations. The simulator accepts one comparison at a time, with up to three repetitions per scenario and recipe. The maximum is 42 cycles. Completed boxes per simulated hour use the total duration of all runs, including failed and review outcomes. Changes to turn count do not measure wrap quality. These timings apply to the selected synthetic scenarios. The lab leaves the live cycle, diagnostic history and recipe CSV intact.

An equivalent PowerShell request, with the HMI running on port 8876:

```powershell
$body = @{scenarios=@('normal','conveyor_blocked'); repetitions=2; candidate=@{vueltas=3}} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8876/api/diagnostics/experiments -Method Post -ContentType application/json -Body $body
```

See the [diagnostic architecture map](docs/diagnostics-architecture.html) for the component topology, controller states, recovery and comparison flows. Open it in a browser to follow the code links offline. The HMI serves it at `/architecture`.

## Run a PostgreSQL order

Use an existing PostgreSQL server. In pgAdmin, connect to the server, open **Query Tool** on the `postgres` database, and create a dedicated application role and database. Replace the sample password locally. Run `CREATE DATABASE` as its own statement, outside a transaction.

```sql
CREATE ROLE autopack_app LOGIN PASSWORD 'replace-with-a-local-password';
CREATE DATABASE autopack OWNER autopack_app;
```

In PowerShell at the project root, apply the schema using the dedicated role. The password is read as a secure prompt, held only in the current shell, and is not part of the DSN:

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '5432'
$env:PGDATABASE = 'autopack'
$env:PGUSER = 'autopack_app'
$secure = Read-Host 'PostgreSQL password' -AsSecureString
$env:PGPASSWORD = [pscredential]::new('autopack_app', $secure).GetNetworkCredential().Password
$env:AUTOPACK_DSN = "host=$env:PGHOST port=$env:PGPORT dbname=$env:PGDATABASE user=$env:PGUSER sslmode=disable"
& .\.venv-core\Scripts\python.exe -m autopack.operations migrate
```

To connect in the HMI, clear the migration credentials from that shell before starting it, then open **Configuración → Conexión PostgreSQL**. Enter the same host, port, database, and role and type the password into the form. Select **Sin TLS** only for loopback connections; use **Exigir TLS** for remote databases. **Probar y conectar** checks the database and all AutoPack tables before enabling the pending-box, rework, release, and order queries. The form clears the password after the attempt. On Windows, leave **Recordar conexión cifrada en este equipo** selected to protect the DSN with DPAPI for the current Windows user. The HMI validates that saved connection automatically on each start; a temporarily unavailable database does not erase it. Uncheck the option to use the connection only for the current HMI session. On other operating systems, configure `AUTOPACK_DSN` in the server environment. The HMI never creates the database or applies migrations automatically. Operations shows only a compact PostgreSQL connection status.

```powershell
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
Remove-Item Env:AUTOPACK_DSN -ErrorAction SilentlyContinue
.\iniciar_hmi.bat
```

If a migration is missing, close the HMI, set the database environment again, run `migrate`, and restart the HMI. The optional `quality-demo` command inserts synthetic records; use it only with a dedicated demo database. The order-creation token remains required for the order API. For the command-line order tools below, configure `AUTOPACK_DSN` and `PGPASSWORD` (or a local libpq credential file) in that shell.

On Windows, AutoPack checks a saved loopback profile when the HMI starts and reconnects. It can start a PostgreSQL Windows service only when one installed instance can be identified unambiguously, its configured port exactly matches the saved profile, and both `pg_ctl` and the Windows process query confirm that the database engine is stopped. If Windows reports the service as running while those checks confirm the engine is absent, AutoPack can recover that stale service. It never restarts an active or uncertain engine, changes PostgreSQL configuration, requests elevation, creates a database, or applies migrations.

If the saved profile uses a different port from the single local PostgreSQL instance, the HMI reports both ports and offers **Probar instancia local detectada**. This is an explicit action: AutoPack reuses the encrypted credentials to try the detected local port, starts only the matching service if it is safe, validates every required AutoPack table, and only then saves a new encrypted profile. The original profile is retained. If schema validation fails, the new port is not saved. Remote PostgreSQL connections are never started or changed by this recovery flow.

If the service cannot be started because Windows denies permission, start the identified PostgreSQL service from an administrator PowerShell or grant the Windows account that runs AutoPack the appropriate service-start permission. To inspect the configured port, use PostgreSQL's service data directory and `postgres.exe -D <data-directory> -C port`; make sure the port in the HMI profile matches the intended database instance.

```powershell
$python = '.\.venv-core\Scripts\python.exe'
& $python -m autopack.operations migrate
& $python servidor_hmi.py --registros .autopack-local/demo-hmi
```

In a second shell with the same database and token configuration, create a synthetic order and execute it. Submitting the same UUID and colors returns the existing order. An explicit recovery closes an interrupted order as aborted.

```powershell
$python = '.\.venv-core\Scripts\python.exe'
$id = [guid]::NewGuid().ToString()
$body = @{ id = $id; colors = @('rojo','azul','verde','rojo','azul','verde','rojo','azul') } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8765/api/orders -Method Post -ContentType application/json -Body $body -Headers @{ Authorization = "Bearer $env:AUTOPACK_ORDER_TOKEN" }
& $python -m autopack.operations run $id
```

Open the orders panel, select the order, and refresh. It shows outcomes, inspection reasons, and cycle events. Use `run $id --image 2=path/to/image.jpg` on a new order to inspect the image for its second box before wrapping. Use `recover $id` when the executor was interrupted. Recover leaves unstarted boxes pending under the aborted order.

For a software-only visual demo, generate fixtures and execute a new all-red order with three boxes.

```powershell
& $python -m autopack.demo_images
$id = [guid]::NewGuid().ToString()
$body = @{ id = $id; colors = @('rojo','rojo','rojo') } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8765/api/orders -Method Post -ContentType application/json -Body $body -Headers @{ Authorization = "Bearer $env:AUTOPACK_ORDER_TOKEN" }
& $python -m autopack.operations run $id --image-source synthetic_fixture --image 1=.autopack-local/demo-images/correct.png --image 2=.autopack-local/demo-images/missing.png --image 3=.autopack-local/demo-images/shifted.png
```

## Record a quality disposition

Version 0.8.0 adds a quality queue for rejected boxes and boxes that require review. The oldest 100 pending cases appear under **Operaciones → No conformidades**. Select a case and record **Enviar a retrabajo** or **Autorizar descarte** with an operator identifier and a reason. The decision, operator, reason, and UTC timestamp appear on the source order. Recording a decision does not increment production or change the initial inspection.

With the PostgreSQL settings from the order demo in the current PowerShell session, run these commands. Choose a local quality token and enter it again in the HMI form. The order creation token is separate.

```powershell
$python = '.\.venv-core\Scripts\python.exe'
& $python -m autopack.operations migrate
& $python -m autopack.operations quality-demo
$token = Read-Host 'Choose a local quality token' -AsSecureString
$env:AUTOPACK_QUALITY_TOKEN = [pscredential]::new('quality', $token).GetNetworkCredential().Password
.\iniciar_hmi.bat
```

The seeded order has one completed box, three rejects and one review case. It uses synthetic images and creates the cases in the configured PostgreSQL database. Use a local demo database. The browser-only inspection demo remains available with the regular launcher.

The token authorizes quality writes on the loopback HMI. The recorded operator name is declared by the user. A rework decision creates a case for verification.

## Verify a rework with a new image

1. Use the quality demo above and record **Enviar a retrabajo** for box 2. Open **Operaciones → Reinspección de retrabajos** and select the box.
2. Generate local sample images with `python -m autopack.demo_images --output .autopack-local/reinspection-samples` using the core environment. The output directory must be new.
3. Upload `missing.png` with the quality token. The detector records a defect and the case stays pending. Upload `correct.png` for the same box. A conforming result removes the case from the reinspection queue. Open **Historial de reinspección** on the order to see both results.

The upload accepts an opaque, 8-bit color PNG up to 1 MiB and 2.5 megapixels, with both sides at least 100 px and neither above 4096 px. Use the [fixed camera setup](docs/vision-evaluation.md) for actual captures. AutoPack stores the SHA-256 fingerprint, detector result and version, operator identifier and UTC time. Keep the source photo separately if evidence must be retained. An exact repeat by the same operator returns the existing record.

Conforming evidence ends verification and queues the box for a separate quality approval.

## Approve direct release after reinspection

Apply the current schema with `python -m autopack.operations migrate`. Use the PostgreSQL settings and quality demo from the previous sections. In the HMI launch shell, set a distinct approval token and open the launcher again.

```powershell
$releaseToken = Read-Host 'Choose a separate approval token' -AsSecureString
$env:AUTOPACK_RELEASE_TOKEN = [pscredential]::new('quality-release', $releaseToken).GetNetworkCredential().Password
.\iniciar_hmi.bat
```

After the corrected box passes reinspection, select it under **Operaciones → Liberación directa**. Enter the quality lead identifier, reason, and approval token. The source order shows the approval, timestamp, and linked reinspection. The original cycle and shipment counters are preserved. Identical retries return the recorded approval.

The approval token must differ from the order and inspection tokens. Missing or reused approval configuration leaves the queue read-only. This local role token authorizes writes, while the quality lead identifier is provided by the operator. The recorded approval does not dispatch or actuate a physical box.

## Read the simulated cell over OPC UA


Keep the HMI running on port 8765. Start the mirror in another terminal, then read its snapshot from an independent client process.

```powershell
.\.venv-core\Scripts\python.exe -m autopack.ot serve
.\.venv-core\Scripts\python.exe -m autopack.ot read
```

Start a manual HMI cycle and read again. Stop the HMI and the mirror reports `Fresh=false`. The endpoint is loopback-only and exposes read-only nodes in the `urn:autopack:cell-01` namespace. Read the `Snapshot` node for a coherent view. See [architecture](ARCHITECTURE.md) for types and units.

## Run the MQTT bench demo

Initialize a local broker password file once. Keep the broker and gateway in separate terminals and the HMI and database running.

```powershell
.\.venv-core\Scripts\python.exe -m autopack.broker init
.\.venv-core\Scripts\python.exe -m autopack.broker serve
```

```powershell
$env:AUTOPACK_MQTT_USER = 'gateway'
$env:AUTOPACK_MQTT_PASSWORD = Get-Content -Raw .autopack-local/mqtt/gateway.secret
.\.venv-core\Scripts\python.exe -m autopack.mqtt_gateway
```

In another terminal, send and replay the same virtual press.

```powershell
$env:AUTOPACK_MQTT_USER = 'bench-01'
$env:AUTOPACK_MQTT_PASSWORD = Get-Content -Raw .autopack-local/mqtt/bench-01.secret
.\.venv-core\Scripts\python.exe -m autopack.bench_emulator --boot aabbccddeeff0011 --sequence 1
.\.venv-core\Scripts\python.exe -m autopack.bench_emulator --boot aabbccddeeff0011 --sequence 1
```

The first execution with a new ID returns `stored`, the next returns `duplicate`, and the HMI shows one row for that ID. Repeat with another sequence after restarting the broker. The [ESP32 bench guide](firmware/README.md) describes configuration and the physical acceptance test.

## Vision and calibration

AutoPack uses the same CPython 3.14.11 environment for the HMI, OpenCV and TensorFlow CPU. There is no second Python installation, optional IA virtual environment or separate requirements file. The portable runtime includes TensorFlow CPU and Pillow alongside the HMI dependencies.

Keep the original box model at `modelos/cajas/keras_model.h5` with its `labels.txt`. Model files and image datasets stay in the persistent data folder selected by the user; they are not published or embedded in the portable ZIP. In **Calibración**, the **Clasificación de cajas** and **No conformidades** profiles have separate categories, datasets, and active models. For quality, keep **Caja conforme**, add images for each defect you want to catch, and remove preset classes you do not use. Upload at least five images per class; ten or more varied images from different sessions are recommended. Training reserves 20% for an initial validation. A quality candidate cannot be activated unless it reaches 80% accuracy and has no defects classified as conforming in that split. Uncertain predictions go to manual review, and the existing label geometry checks remain an additional gate. The candidate is stored separately under `modelos/calidad/versiones/` and selected by `modelos/calidad/activo.json`; it never replaces the box-color classifier. CSV simulation does not require or use the quality model. This small holdout is not a real-world accuracy guarantee; evaluate new sessions with the [capture and evaluation guide](docs/vision-evaluation.md) before relying on the classifier for production decisions.

Windows uses the CPU build of TensorFlow. Native Windows GPU support is not part of this distribution; CUDA and cuDNN are not installed. The launcher validates native imports before startup and records diagnostics under the selected data directory.

## Tests and release validation

Use the unified environment for the project tests:

```powershell
.\.venv-core\Scripts\python.exe -m pytest -q
```

The CI workflow runs the PostgreSQL 18 suite on CPython 3.14.11 and builds the Windows portable ZIP. The Windows job verifies the embeddable runtime, dependency imports, H5 model save/load compatibility, launcher self-test, HMI HTTP startup and token-protected shutdown. These software checks do not replace physical ESP32 acceptance or independent evaluation of real images. The application remains a local lab simulation and is not a certified production controller.
