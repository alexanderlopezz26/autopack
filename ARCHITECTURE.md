# AutoPack architecture

`main.py` and `servidor_hmi.py` share `Controlador`. The terminal uses simulated 50 ms steps while the HMI samples a monotonic clock. Both feed the controller simulated sensors and use its final state to determine which cycles count. The HMI serializes input handling and runtime ticks under the same lock.

The local inventory replaces its CSV atomically after acquiring a filesystem lock and deduplicates by cycle ID. Runtime traces record simulated seconds. Local inventory timestamps include the local UTC offset.

HMI contact expires after five monotonic seconds. A heartbeat or sensor input arriving after the deadline triggers the stop before it can renew the lease. Recovery requires an explicit reset and start. Stopping leaves recorded terminal outcomes intact.

The original H5 takes RGB images fit to 224 × 224 and scaled to [-1, 1]. The exported class order is background, missing label, red, blue, green. The legacy webcam uses 0.80 confidence and three consecutive frames for acceptance. Calibration writes separate candidates and an activation pointer. Baseline inference currently uses its original Python 3.11 environment. Core development uses an independent Python 3.15 environment.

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
| EntrySensor | Boolean | IR1 detection |
| GripADC | UInt16 | SP reading, 0–4095 simulated ADC counts |
| CompletedBoxes | UInt64 | Cumulative HMI CSV inventory count |
| CycleId | String | HMI cycle UUID as compact hex |
| ActiveFault | String | HMI fault or emergency reason |
| UpdatedAt | String | UTC timestamp of most recent runtime tick |
| Fresh | Boolean | Source age and reachability |
| Snapshot | String | Coherent JSON view of the previous fields |

## MQTT

The gateway runs separately from the HMI and broker. Its retained `state` and `availability` topics carry version 1 payloads. Clients must check the source timestamp even for retained data. Telemetry reports simulated SP in ADC counts. Transition observations include a gateway session ID, event UUID, sequence, and UTC timestamp. These observations are sampled, so the PostgreSQL order trace remains the durable record of each order simulation.

`autopack/cell-01/commands` accepts the supervised, read-only `snapshot` action with `v`, a UUID `id`, and `expires_at` as a timezone-aware instant up to 60 seconds in the future. Publish commands without retain. The gateway discards retained replays and responds on `acks` with `applied`, `duplicate`, `expired`, or `unavailable`. A broker restart cannot activate a simulator cycle. Broker failure affects only remote views and bench acknowledgments. The local HMI heartbeat governs the legacy interactive run.

The broker uses separate credentials and ACLs for gateway, operator, and bench. Password files and test data live in the ignored local workspace. The bench protocol uses `autopack/bench/bench-01/{events,acks,availability}`. PostgreSQL deduplicates by device, boot nonce, and sequence and commits before the application ACK. A device can retry if it receives no application ACK. The transport and the database acknowledge different steps.
