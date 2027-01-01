# AutoPack architecture

`main.py` and `servidor_hmi.py` share `Controlador`. The terminal uses simulated 50 ms steps while the HMI samples a monotonic clock. Both feed the controller simulated sensors and use its final state to determine which cycles count. The HMI serializes input handling and runtime ticks under the same lock.

The local inventory replaces its CSV atomically after acquiring a filesystem lock and deduplicates by cycle ID. Runtime traces record simulated seconds. Local inventory timestamps include the local UTC offset.

HMI contact expires after five monotonic seconds. A heartbeat or sensor input arriving after the deadline triggers the stop before it can renew the lease. Recovery requires an explicit reset and start. Stopping leaves recorded terminal outcomes intact.

The original H5 takes RGB images fit to 224 × 224 and scaled to [-1, 1]. The exported class order is background, missing label, red, blue, green. The legacy webcam uses 0.80 confidence and three consecutive frames for acceptance. Calibration writes separate candidates and an activation pointer. Both core runtime and vision inference share a single unified CPython 3.14.11 environment (`.venv-core` in development, or the embedded runtime inside the Windows portable package).

## Diagnostic lab

The local HMI serves `GET /api/diagnostics` for scenarios, recent cycles and metrics, and `GET /api/diagnostics/cycles/{id}` for archived replay. `POST /api/diagnostics/start` takes a cycle UUID and a preset name. The runner stores the preset version with each cycle. Exact UUID retries return the original cycle. `POST /api/diagnostics/recovery` takes the cycle UUID and one of `acknowledge`, `clear`, or `reset`. The loopback Host and browser Origin checks apply. This HMI trusts local clients.

The station schematic derives its visible landmarks from archived readings and controller transitions. The timeline retains each sample until the next timestamp. IR detection uses the same threshold as `SensorIR.detecta` and SP uses the cycle's saved recipe. The servo lane represents the recorded close command. The renderer uses SVG and DOM text, and the slider, buttons and textual signal states cover keyboard and non-color access.

The commissioning lab reads editable parameter limits with `GET /api/diagnostics/experiments` and runs paired batches with `POST` to the same path. Only the turn target, IR7 interval, and pressure confirmation delay can differ from the baseline CSV. The HTTP handler admits one comparison at a time through a lock independent of the live controller. Each trial creates fresh simulated devices and returns summary metrics without writing to SQLite or inventory. No migration is required.

Each run creates new simulated devices and calls the shared `Controlador`. Fault scenarios modify the input samples or simulate the delivery of a stop on link loss. An uncertain vision fixture exercises the existing inspection decision. A trace captures changed sensor and actuator values, transitions, turns, inspection decisions, and controller messages. Cycle summaries and snapshots commit together in `diagnostics.sqlite3` under the HMI records directory. SQLite serializes starts and recovery actions. A pending alarm can block later starts across a process restart. An interruption before commit leaves no partial diagnostic cycle. The historical browser timeline advances through stored snapshots and issues read requests.

Acknowledgment records operator receipt. Clearing records fixture removal. Reset releases the lab's start interlock, and a fresh cycle needs a new start request. The live HMI runtime, inventory, bench, gateway and order executor use their existing paths. Diagnostic alarms and metrics describe the discrete simulation.

### Diagnostic calculations

- Completed, failed, rejected and review counts use terminal states from the latest 100 cycles. Alarm frequency counts each raised alarm once, grouped by controller code.
- Mean completed cycle time divides the sum of completed cycle durations by completed-cycle count. Throughput divides completed count by total simulated cycle seconds across all outcomes and multiplies by 3,600.
- Stage time sums the interval from each snapshot until its successor under the earlier snapshot's stage. The comparison uses terminal durations grouped by scenario and reports an arithmetic mean for all outcomes in each group.
- Recovery timestamps are UTC wall time. Planned shifts and an ideal cycle time are absent, so the dashboard reports simulated durations and throughput. Physical availability, OEE, MTBF and MTTR remain open.

The [offline map](docs/diagnostics-architecture.html) links these paths to their implementation and test.

## Operations

The HMI hosts a loopback HTTP API. `POST /api/orders` takes an order UUID and 1–100 colors. The token protects order creation. `GET /api/orders`, `GET /api/orders/{id}`, `GET /api/orders/{id}/events`, and `GET /api/bench` provide read views on the local machine. Browser origins and Host headers are restricted to the local server. The dashboard renders database fields as text.

The explicit terminal executor runs a discrete simulation with the shared controller. It uses a recipe snapshot and a stable UUID derived from order UUID and box position. A PostgreSQL session lock guards each executor and recovery. Cycle outcomes and transition events commit in the same transaction. Completed units are derived from committed cycle rows. Recovery records an abort for a cycle left running and preserves earlier outcomes. If PostgreSQL fails, the executor cannot advance new cycles and the UI returns a service-unavailable response for the affected reads. The standalone HMI simulator and CSV inventory use a separate local workflow.

`simulated_seconds` sums controller durations among rows with recorded durations. Throughput divides completed units by that sum and scales to one simulated hour. Interrupted cycles can lack an observed duration. PLC-style interlocks always run inside the controller runtime. Bench events and supervisory commands have their own database tables.

## Quality holds and dispositions

A rejected or review cycle is held while it has no row in `quality_dispositions`. This rule applies to existing cycles after migration. `GET /api/quality/holds` returns the oldest 100 open cases. `POST /api/quality/disposition` requires a separate bearer token and takes an order UUID, box position, action, operator identifier, and reason. A single insert commits the disposition and records its UTC timestamp. Identical retries return the original record. Competing decisions return a conflict. Existing cycle outcomes, inspection evidence, and completed unit counts are preserved.

The local operator identifier supports traceability and is self-reported under the shared quality token. Rework and scrap are recorded decisions. The application does not execute physical actions or release boxes to inventory.

`GET /api/quality/reworks` lists up to 100 rework dispositions awaiting conforming evidence. An authorized `POST /api/quality/reinspection` accepts a bounded PNG and runs the existing detector against the order's expected color. A different color requires review. PostgreSQL keeps immutable attempts and serializes writes on the disposition row. The cycle/image digest pair makes repeats by the same operator idempotent. An accepted attempt ends the verification queue for that cycle. The order includes its latest 20 attempts. Image bytes and filenames are discarded after inspection. No write changes the original cycle or shipment count.

`GET /api/quality/releases` lists up to 100 conforming reinspections awaiting approval. `POST /api/quality/release` accepts the order, box position, approver, and reason under a distinct local approval credential. PostgreSQL references conforming evidence through a foreign key and commits at most one decision per evidence ID. The order exposes the approval separately from the original cycle and its counters. There is no actuator or shipping side effect.

## OPC UA

The standalone mirror samples the HMI runtime over `/api/runtime` every 200 ms. It marks the last values stale on source loss or an update timestamp older than two seconds. OPC UA uses the loopback IPv4 interface with anonymous access and the NoSecurity policy. Read the `Snapshot` string for a coherent JSON object when the values must come from the same poll.

| Node | Type | Meaning |
| --- | --- | --- |
| MachineState | String | Current HMI runtime stage |
| PackMLState | String | Mapped ISA-TR88.00.02 / PackML state |
| ExecutionSource | String | Execution origin (`simulated` by default) |
| EntrySensor | Boolean | IR1 detection |
| GripADC | UInt16 | SP reading, 0–4095 simulated ADC counts |
| CompletedBoxes | UInt64 | Cumulative HMI CSV inventory count |
| CycleId | String | HMI cycle UUID as compact hex |
| ActiveFault | String | HMI fault or emergency reason |
| SensorsJSON | String | Live sensor readings JSON |
| ActuatorsJSON | String | Live actuator states JSON |
| UpdatedAt | String | UTC timestamp of most recent runtime tick |
| Fresh | Boolean | Source age and reachability |
| Snapshot | String | Coherent JSON view of the previous fields |

## Virtual commissioning, PackML, VisionLineEdge, OEE & maintenance

- `autopack/packml.py` maps all 16 native operational stages and terminal states to ISA-TR88.00.02 / PackML operating modes (`AUTOMATIC`, `MANUAL`, `SEMI_AUTOMATIC`, `MAINTENANCE`), states, and transition diagnostics (`GET /api/state-model`).
- `autopack/twin_fidelity.py` verifies logical state, physical envelope limits, 4 mechanical collision invariants, pause/reset zero-ghost-motion behavior, actuator/sensor bindings, thermal/grip interlocks, dwell timings, safe stops, and 3-step recovery against the control model, matching `hmi/digital-twin-3d.js` 1:1.
- `autopack/commissioning.py` runs 13 standardized reproducible commissioning scenarios (`GET /api/commissioning/scenarios`, `POST /api/commissioning/run`) with SHA-256 deterministic digests and run-to-run regression diffing (`compare_commissioning_runs`).
- `autopack/io_interface.py` documents the full I/O table across ESP32, PLC tags, OPC UA, and MQTT (`GET /api/io/contract`, `POST /api/io/simulate-plc`, `GET /api/io/opcua-probe`) and enforces an independent multi-factor safety gate (`GET`/`POST /api/io/physical-check`) keeping simulated mode as default and machine safety outside the web application.
- `autopack/visionline_bridge.py` implements the closed-loop 8-step AutoPack ↔ VisionLineEdge inspection contract (`GET /api/visionline/contract`, `POST /api/visionline/cycle`), running autonomously in simulation with optional non-blocking HTTP integration and fail-safe `REVISION` (PackML `HELD`) handling on timeout/comms errors.
- `autopack/production_oee.py` and `autopack/maintenance.py` persist real simulator production runs and maintenance records in SQLite (`GET /api/oee`, `GET /api/oee/export`, `POST /api/oee/context`, `GET /api/maintenance/overview`, `POST /api/maintenance/interventions`, `POST /api/maintenance/mode`) with transparent ISO 22400 formulas and without fabricating demo OEE values or RUL estimates. See [docs/virtual-commissioning.md](docs/virtual-commissioning.md).

## MQTT

The gateway runs separately from the HMI and broker. Its retained `state` and `availability` topics carry version 1 payloads. Clients must check the source timestamp even for retained data. Telemetry reports simulated SP in ADC counts. Transition observations include a gateway session ID, event UUID, sequence, and UTC timestamp. These observations are sampled, so the PostgreSQL order trace remains the durable record of each order simulation.

`autopack/cell-01/commands` accepts the supervised, read-only `snapshot` action with `v`, a UUID `id`, and `expires_at` as a timezone-aware instant up to 60 seconds in the future. Publish commands without retain. The gateway discards retained replays and responds on `acks` with `applied`, `duplicate`, `expired`, or `unavailable`. A broker restart cannot activate a simulator cycle. Broker failure affects only remote views and bench acknowledgments. The local HMI heartbeat governs the legacy interactive run.

The broker uses separate credentials and ACLs for gateway, operator, and bench. Password files and test data live in the ignored local workspace. The bench protocol uses `autopack/bench/bench-01/{events,acks,availability}`. PostgreSQL deduplicates by device, boot nonce, and sequence and commits before the application ACK. A device can retry if it receives no application ACK. The transport and the database acknowledge different steps.
