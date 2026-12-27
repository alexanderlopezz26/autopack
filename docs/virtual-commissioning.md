# AutoPack Virtual Commissioning & Industrial Digital Twin Reference

This document specifies AutoPack's deterministic virtual commissioning suite, Digital Twin fidelity verification, ISA-TR88.00.02 / PackML mapping layer, controller I/O interface, VisionLineEdge 8-step contract, real OEE calculations, and maintenance diagnostics.

> **Verification boundary:** AutoPack clearly distinguishes between **(a) simulated execution** (default discrete Python controller + synthetic OpenCV fixtures), **(b) external controller validation** (OPC UA mirror, MQTT gateway, and external PLC I/O harness), and **(c) reference hardware testing** (ESP32 bench firmware). AutoPack does **not** claim formal machine safety certification, SIL/PL rating, or OMAC/ISA compliance certification.

---

## 1. Digital Twin Fidelity Verification (`autopack/twin_fidelity.py`)

The 3D Digital Twin (`hmi/digital-twin-3d.js`) and kinematic verifier (`compute_twin_kinematics`, `verify_trace_fidelity`) are strictly bound to the controller's discrete 16-state FSM and real actuator/sensor states:

- **Logical state ↔ actuator binding:** `MB` runs only in `CENTRADO`/`SALIDA`; `ME` runs only in `GIRO` while `SP >= umbral_presion`; `HN` heats only in `CORTE` and never simultaneously with `ME` or `MB`; `AL` extends only in `PRESION` and retracts only in `BAJADA`; terminal states (`FINALIZADO`, `FALLO`, `RECHAZADO`, `REVISION`, `DETENIDO`, `EMERGENCIA`) enforce safe-stop (`DETENIDO`/`RETENIDO`) on every actuator.
- **Sensor ↔ transition causality:** Every sensor-gated transition (`IR1`, `IR2`, `SP`, `IR7`, `IR6`) is checked against the exact sensor threshold (`< 400` ADC for IR, `>= umbral_presion` for SP).
- **Timing & dwell fidelity:** Verifies monotonic timestamps and all mandatory dwell durations (`BRAZO_AVANCE >= 1.0 s`, `ESPERA_FILM >= 2.0 s`, `SOLTAR >= 0.1 s`, `BRAZO_RETORNO >= 1.0 s`, `ESPERA_GIRO >= 1.0 s`, `SUJETAR_FILM >= 0.5 s`, `CORTE >= 2.0 s`, `ESPERA_BAJADA >= 1.0 s`, `ESPERA_SALIDA >= 0.5 s`).
- **Recovery sequence fidelity:** Verifies strict 3-step alarm recovery order (`acknowledge -> clear -> reset`).

---

## 2. Standardized Commissioning Scenario Library (`autopack/commissioning.py`)

Exposed via `GET /api/commissioning/scenarios` and `POST /api/commissioning/run`, every scenario declares explicit initial conditions, expected sequence, observed results, Digital Twin fidelity verification, pass/fail criteria, and a deterministic SHA-256 fingerprint:

| Scenario ID | Category | Expected Outcome | PackML Outcome | Expected Fault / Component |
| --- | --- | --- | --- | --- |
| `normal_startup` | operation | `FINALIZADO` | `COMPLETE` | None |
| `controlled_stop` | operation | `FALLO` | `ABORTED` | `emergency_stop` / `controller` |
| `missing_product` | fault | `FALLO` | `ABORTED` | `stage_timeout` / `IR1` |
| `missing_label` | quality | `RECHAZADO` | `HELD` | `missing_label` / `vision` |
| `misplaced_label` | quality | `REVISION` | `HELD` | `inspection_review` / `vision` |
| `jam` | fault | `FALLO` | `ABORTED` | `controller_error` / `controller` |
| `sensor_fault` | fault | `FALLO` | `ABORTED` | `unexpected_sensor_state` / `IR2` |
| `timeout` | fault | `FALLO` | `ABORTED` | `stage_timeout` / `SP` |
| `actuator_fault` | fault | `FALLO` | `ABORTED` | `actuator_blocked` / `MB` |
| `communication_error` | fault | `FALLO` | `ABORTED` | `communication_loss` / `input_link` |
| `recovery` | lifecycle | `IDLE` | `IDLE` | `actuator_blocked` / `MB` (recovered) |
| `restart` | lifecycle | `FINALIZADO` | `COMPLETE` | None (clean reset + deterministic repeat) |
| `maintenance_intervention` | maintenance | `FINALIZADO` | `COMPLETE` | Start blocked in `MAINTENANCE`, verified post-exit |

---

## 3. PackML / ISA-TR88.00.02 Mapping Layer (`autopack/packml.py`)

AutoPack preserves its native 16 operational sequence states (`ESPERA` through `SALIDA`) and exposes a standardized PackML mapping via `GET /api/state-model` and live inside `GET /api/estado`:

- **Operating Modes:** `AUTOMATIC (1)` (CSV simulation), `MANUAL (2)` (interactive HMI), `SEMI_AUTOMATIC (3)`, `MAINTENANCE (4)` (blocks automatic/manual start until explicitly cleared).
- **State Mapping:**
  - `APAGADO`, `DETENIDO` → `STOPPED (2)`
  - `ESPERA`, `ESPERA_VISION`, `ESPERA_RETIRO` → `IDLE (4)`
  - `CENTRADO`..`ESPERA_SALIDA` (14 active stages) → `EXECUTE (6)` (with `SubStateName` and step 1–16)
  - `SALIDA` → `COMPLETING (16)`
  - `FINALIZADO` → `COMPLETE (17)`
  - `RECHAZADO`, `REVISION`, `RETENIDO` → `HELD (11)`
  - `FALLO`, `EMERGENCIA` → `ABORTED (9)`
  - Recovery steps: `acknowledge`/`clear` → `CLEARING (1)`, `reset` → `RESETTING (15)`
- **Diagnostics:** Exposes current state, allowed transitions with guards, rejected transitions log with explicit reasons, time in state, remaining stage timeout, active alarms, and PackML `Status`/`Admin` tags.

---

## 4. Controller I/O Interface & Physical Safety Boundary (`autopack/io_interface.py`)

Exposed via `GET /api/io/contract` and `POST /api/io/physical-check`:

| Signal | Direction | Type | ESP32 GPIO | PLC Tag | OPC UA Node | Fail-Safe |
| --- | --- | --- | --- | --- | --- | --- |
| `IR1` | Input | AI/DI | `GPIO33` | `%I0.0 / %IW64` | `EntrySensor` | `FREE (3000 ADC)` |
| `IR2` | Input | AI/DI | `GPIO32` | `%I0.1 / %IW66` | `SensorsJSON.IR2` | `FREE (3000 ADC)` |
| `IR7` | Input | AI/DI | `GPIO36 (VP)` | `%I0.2 / %IW68` | `SensorsJSON.IR7` | `FREE (3000 ADC)` |
| `IR6` | Input | AI/DI | `GPIO34` | `%I0.3 / %IW70` | `SensorsJSON.IR6` | `FREE (3000 ADC)` |
| `SP` | Input | AI | `GPIO39 (VN)` | `%IW72` | `GripADC` | `0 ADC` |
| `ESTOP` | Input | DI_SAFETY | External safety relay | `%I1.0` | `ActiveFault` | Hardwired open |
| `MB` | Output | DO | `GPIO13` | `%Q0.0` | `ActuatorsJSON.MB` | `DETENIDO` |
| `ME` | Output | DO | `GPIO25/26` | `%Q0.1` | `ActuatorsJSON.ME` | `DETENIDO` |
| `AL` | Output | DO_2BIT | `GPIO16/17` | `%Q0.2 / %Q0.3` | `ActuatorsJSON.AL` | `DETENIDO` |
| `HN` | Output | DO_THERMAL | `GPIO14` | `%Q0.4` | `ActuatorsJSON.HN` | `DETENIDO` |
| `S1` | Output | PWM | `GPIO27` | `%QW80` | `ActuatorsJSON.S1` | `RETENIDO` |
| `ST` | Output | STEPPER | `GPIO23,21,22,19` | `%QW82` | `ActuatorsJSON.ST` | `DETENIDO` |

- **Simulated mode is always the default.**
- **Physical control safety gate:** Requires `AUTOPACK_ALLOW_PHYSICAL_CONTROL=1`, local loopback host (`access == "local"`), explicit operator confirmation, explicit hardware-safety acknowledgment, zero active faults, and valid heartbeat. Machine safety functions (E-stop, safety relays, light curtains, thermal interlocks) must NEVER be moved into the web application.

---

## 5. VisionLineEdge 8-Step Integration Contract (`autopack/visionline_bridge.py`)

Exposed via `GET /api/visionline/contract` and `POST /api/visionline/cycle`:

1. **Product detected:** `IR1` detects incoming box and conveyor centers it at `IR2`.
2. **Inspection requested:** AutoPack emits a UUID request with `part_id` and `recipe_id` at `CLASIFICAR`.
3. **VisionLine receives request:** Aligned with VisionLineEdge's `POST /api/v1/inspections/` contract.
4. **Inspection executed:** Defaults to local deterministic OpenCV simulation (`correct`, `missing`, `shifted`, `tilted`, `uncertain`); optionally calls a running VisionLineEdge HTTP server when `AUTOPACK_VISIONLINE_URL` is configured, degrading safely if unavailable.
5. **Result returned:** Maps `PASS -> accept`, `FAIL -> reject`, `ERROR -> review` with score, threshold, SHA-256 digest, and latency.
6. **Controller decides next state:** `Controlador` transitions deterministically to `FINALIZADO`, `RECHAZADO`, or `REVISION`.
7. **Event recorded:** Persisted in `visionline_events.sqlite3`.
8. **HMI evidence rendered:** Displays verdict, traceability metadata, 8-step sequence, and PNG evidence without requiring a physical camera, PLC, or external VisionLineEdge instance.

---

## 6. Real OEE & Maintenance Indicators (`autopack/production_oee.py`, `autopack/maintenance.py`)

- **OEE (`GET /api/oee?period=...&batch=...&shift=...`, `POST /api/oee/context`):** Computes Availability, Performance (against recipe-derived ideal cycle time), Quality, OEE, good/rejected/review counts, cycle times, and stops strictly from observed simulator runs. When zero cycles match a filter, returns `has_data: false` and `null` KPIs (never fake 100% demo numbers).
- **Maintenance (`GET /api/maintenance/overview`, `POST /api/maintenance/interventions`, `POST /api/maintenance/mode`):** Tracks fault history, component health, Pareto stop causes, recurring alarms (`>= 2` occurrences), daily trends, intervention logs, recovery playbooks, and observed MTBF/MTTR. Predictive readiness enforces sample sufficiency (`>= 20` cycles and `>= 5` faults on a component) and **never fabricates RUL or synthetic remaining-life numbers**.
