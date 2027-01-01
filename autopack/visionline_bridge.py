"""AutoPack <-> VisionLineEdge integration contract (simulated by default, optional HTTP).

Implements the full 8-step closed-loop inspection cycle:
1. Machine detects product (IR1 -> CENTRADO -> IR2).
2. Inspection request is triggered with UUID, part_id, and recipe_id.
3. VisionLineEdge receives part_id and recipe/image reference.
4. Inspection runs (local OpenCV deterministic simulator or optional live VisionLineEdge HTTP).
5. Verdict is returned (PASS / FAIL / ERROR + score, threshold, SHA-256, latency).
6. Simulated AutoPack controller decides next state (FINALIZADO / RECHAZADO / REVISION).
7. Event is durably logged in SQLite for traceability.
8. HMI receives structured result + visual evidence (PNG base64) without requiring camera or PLC.

VisionLineEdge is strictly optional and never blocks AutoPack startup.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from autopack.controlador import Controlador
from autopack.diagnostics import DiagnosticTrace
from autopack.objetos import crear_dispositivos
from autopack.packml import map_state
from autopack.quality import Inspection
from autopack.simulacion import SimulacionCSV
from autopack.twin_fidelity import verify_trace_fidelity
from autopack.vision import VisionSimulada

CONTRACT_VERSION = "1.0"
HISTORY_LIMIT = 50

SIMULATED_FIXTURES: dict[str, dict[str, Any]] = {
    "correct": {
        "id": "correct",
        "label_es": "Etiqueta correcta (conforme)",
        "label_en": "Correct label (conforming)",
        "expected_color": "rojo",
        "demo_label": "correct",
        "recipe_id": "RCP-MED-RED-01",
    },
    "missing": {
        "id": "missing",
        "label_es": "Etiqueta ausente (rechazo)",
        "label_en": "Missing label (reject)",
        "expected_color": "rojo",
        "demo_label": "missing",
        "recipe_id": "RCP-MED-RED-01",
    },
    "shifted": {
        "id": "shifted",
        "label_es": "Etiqueta desplazada (rechazo)",
        "label_en": "Shifted label (reject)",
        "expected_color": "rojo",
        "demo_label": "shifted",
        "recipe_id": "RCP-MED-RED-01",
    },
    "tilted": {
        "id": "tilted",
        "label_es": "Etiqueta inclinada (rechazo)",
        "label_en": "Tilted label (reject)",
        "expected_color": "rojo",
        "demo_label": "tilted",
        "recipe_id": "RCP-MED-RED-01",
    },
    "uncertain": {
        "id": "uncertain",
        "label_es": "Inspección incierta (revisión)",
        "label_en": "Uncertain inspection (review)",
        "expected_color": "rojo",
        "demo_label": "correct",
        "force_decision": "review",
        "recipe_id": "RCP-MED-RED-01",
    },
    "timeout_fault": {
        "id": "timeout_fault",
        "label_es": "Timeout / fallo de comunicación VisionLine (paro seguro HELD)",
        "label_en": "VisionLine timeout / comms fault (safe hold HELD)",
        "expected_color": "rojo",
        "demo_label": "correct",
        "force_timeout": True,
        "recipe_id": "RCP-MED-RED-01",
    },
}

VISION_SCOPE_NOTICE = (
    "El detector visual está especializado en cajas kraft y etiquetas en posiciones definidas; "
    "no sustituye una validación independiente con imágenes reales de planta ni visión industrial general."
)


def map_visionline_decision(vl_decision: str, *, reason: str = "", model_version: str = "visionline-sim-1.0") -> Inspection:
    """Map VisionLineEdge PASS/FAIL/ERROR verdicts onto AutoPack's Inspection contract."""
    norm = str(vl_decision or "").strip().upper()
    if norm == "PASS":
        return Inspection("accept", reason or "visionline_pass", version=model_version)
    if norm == "FAIL":
        return Inspection("reject", reason or "visionline_fail", version=model_version)
    return Inspection("review", reason or "visionline_error_or_uncertain", version=model_version)


def _simulated_visionline_inspect(request_id: str, part_id: str, recipe_id: str, fixture_id: str) -> dict[str, Any]:
    """Run VisionLineEdge-compatible inspection locally using synthetic OpenCV images."""
    import cv2
    from autopack.demo_images import DEMO_LABELS, draw_box
    from autopack.quality_vision import inspect_image

    spec = SIMULATED_FIXTURES[fixture_id]
    demo_key = spec["demo_label"]
    box_label = DEMO_LABELS[demo_key]

    started = time.perf_counter_ns()
    image = draw_box(box_label)
    if spec.get("force_timeout"):
        encoded, png_buf = cv2.imencode(".png", image)
        png_bytes = png_buf.tobytes() if encoded else b""
        inspection = Inspection("review", "visionline_timeout_safe_hold", version="visionline-fail-safe-1")
        return {
            "id": request_id,
            "part_id": part_id,
            "recipe_id": recipe_id,
            "image_reference": f"synthetic:{fixture_id}.png",
            "image_sha256": hashlib.sha256(png_bytes).hexdigest() if png_bytes else "",
            "model_version": "visionline-fail-safe-1",
            "protocol": "autopack-visionline-v1",
            "threshold": 0.50,
            "score": None,
            "decision": "ERROR",
            "reason": "visionline_timeout_safe_hold",
            "error": "Timeout simulado de VisionLineEdge: celda llevada a estado seguro REVISION (PackML HELD).",
            "inference_ms": 0.0,
            "latency_ms": 3000.0,
            "adapter_mode": "simulated_timeout",
            "evidence_png_b64": base64.b64encode(png_bytes).decode("ascii") if png_bytes else None,
            "delivery": {"status": "timeout", "attempts": 1, "duplicates": 0},
            "mapped_inspection": inspection,
        }
    inspection = inspect_image(image)
    if spec.get("force_decision") == "review":
        inspection = Inspection("review", "uncertain_score_band", version=inspection.version)
    encoded, png_buf = cv2.imencode(".png", image)
    if not encoded:
        raise OSError("Could not encode VisionLine evidence PNG")
    png_bytes = png_buf.tobytes()
    elapsed_ms = round((time.perf_counter_ns() - started) / 1_000_000, 3)

    if inspection.decision == "accept":
        vl_decision = "PASS"
        score = 0.08
    elif inspection.decision == "reject":
        vl_decision = "FAIL"
        score = 0.91
    else:
        vl_decision = "ERROR"
        score = 0.54

    return {
        "id": request_id,
        "part_id": part_id,
        "recipe_id": recipe_id,
        "image_reference": f"synthetic:{fixture_id}.png",
        "image_sha256": hashlib.sha256(png_bytes).hexdigest(),
        "model_version": f"visionline-sim/{inspection.version}",
        "protocol": "autopack-visionline-v1",
        "threshold": 0.50,
        "score": score,
        "decision": vl_decision,
        "reason": inspection.reason,
        "error": "" if vl_decision != "ERROR" else inspection.reason,
        "inference_ms": elapsed_ms,
        "latency_ms": elapsed_ms,
        "adapter_mode": "simulated",
        "evidence_png_b64": base64.b64encode(png_bytes).decode("ascii"),
        "delivery": {
            "status": "acknowledged",
            "attempts": 1,
            "duplicates": 0,
        },
        "mapped_inspection": inspection,
    }


def _http_visionline_inspect(
    base_url: str,
    request_id: str,
    part_id: str,
    recipe_id: str,
    image_name: str,
    *,
    timeout: float = 3.0,
) -> dict[str, Any]:
    """Call an optional running VisionLineEdge instance via POST /api/v1/inspections/."""
    endpoint = base_url.rstrip("/") + "/api/v1/inspections/"
    payload = json.dumps({
        "id": request_id,
        "part_id": part_id,
        "image": image_name,
        "recipe_id": recipe_id,
    }).encode("utf-8")
    req = Request(endpoint, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    started = time.perf_counter_ns()
    with urlopen(req, timeout=timeout) as resp:  # nosec B310 - URL validated to http/https
        body = json.loads(resp.read().decode("utf-8"))
    latency_ms = round((time.perf_counter_ns() - started) / 1_000_000, 3)
    vl_decision = str(body.get("decision", "ERROR")).upper()
    reason = str(body.get("error") or f"visionline_{vl_decision.lower()}")
    mapped = map_visionline_decision(vl_decision, reason=reason, model_version=str(body.get("model_version", "visionline-http")))
    return {
        "id": str(body.get("id", request_id)),
        "part_id": str(body.get("part_id", part_id)),
        "recipe_id": recipe_id,
        "image_reference": str(body.get("image_reference", image_name)),
        "image_sha256": str(body.get("image_sha256", "")),
        "model_version": str(body.get("model_version", "visionline-http")),
        "protocol": str(body.get("protocol", "http-v1")),
        "threshold": body.get("threshold", 0.5),
        "score": body.get("score"),
        "decision": vl_decision,
        "reason": reason,
        "error": str(body.get("error", "")),
        "inference_ms": body.get("inference_ms", latency_ms),
        "latency_ms": latency_ms,
        "adapter_mode": "http",
        "evidence_png_b64": None,
        "delivery": body.get("delivery") or {"status": "acknowledged", "attempts": 1, "duplicates": 0},
        "mapped_inspection": mapped,
    }


def _validated_visionline_url(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    cleaned = raw_url.strip()
    if cleaned.startswith(("http://127.0.0.1", "http://localhost", "https://")):
        return cleaned.rstrip("/")
    return None


class VisionLineBridge:
    """Manages AutoPack <-> VisionLineEdge contract execution and durable event logging."""

    def __init__(self, folder: Path | str, *, visionline_url: str | None = None) -> None:
        self.path = Path(folder) / "visionline_events.sqlite3"
        env_url = os.getenv("AUTOPACK_VISIONLINE_URL", "")
        self.visionline_url = _validated_visionline_url(visionline_url if visionline_url is not None else env_url)

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS visionline_cycles (
                    id TEXT PRIMARY KEY,
                    recorded_at TEXT NOT NULL,
                    part_id TEXT NOT NULL,
                    recipe_id TEXT NOT NULL,
                    fixture_id TEXT NOT NULL,
                    adapter_mode TEXT NOT NULL,
                    vl_decision TEXT NOT NULL,
                    controller_outcome TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
            """)
            yield conn

    def status(self) -> dict[str, Any]:
        """Return contract metadata, optional live-endpoint status, and recent logged cycles."""
        if not self.path.exists():
            rows = []
        else:
            with self._db() as db:
                rows = db.execute(
                    "SELECT payload FROM visionline_cycles ORDER BY rowid DESC LIMIT ?",
                    (HISTORY_LIMIT,),
                ).fetchall()
        recent = []
        for (raw,) in rows:
            item = json.loads(raw)
            item.pop("evidence_png_b64", None)
            recent.append(item)
        return {
            "contract_version": CONTRACT_VERSION,
            "optional_dependency": True,
            "default_adapter": "simulated",
            "fail_safe_policy": "safe_hold_revision",
            "vision_scope_notice": VISION_SCOPE_NOTICE,
            "configured_http_url": self.visionline_url,
            "fixtures": list(SIMULATED_FIXTURES.values()),
            "recent_cycles": recent,
        }

    def run_cycle(
        self,
        recipe: dict[str, Any],
        *,
        fixture_id: str = "correct",
        part_id: str | None = None,
        recipe_id: str | None = None,
        use_http: bool = False,
        fallback_to_sim: bool = False,
        image_name: str | None = None,
    ) -> dict[str, Any]:
        """Execute the full 8-step AutoPack <-> VisionLineEdge commissioning cycle."""
        if fixture_id not in SIMULATED_FIXTURES:
            raise ValueError(f"Fixture VisionLine desconocido: {fixture_id}")
        spec = SIMULATED_FIXTURES[fixture_id]
        request_id = str(uuid4())
        resolved_part_id = (part_id or f"AP-{request_id[:8].upper()}").strip()[:100]
        resolved_recipe_id = (recipe_id or spec["recipe_id"]).strip()[:64]

        steps: list[dict[str, Any]] = []
        trace = DiagnosticTrace()
        sensors, actuators = crear_dispositivos()
        controller = Controlador(sensors, actuators, VisionSimulada(), trace)
        simulation = SimulacionCSV(recipe)
        simulation.configurar(controller)

        vl_result: dict[str, Any] | None = None
        inspection_injected = False
        fallback_note: str | None = None

        try:
            for sample in simulation.muestras(controller):
                stage = controller.estado
                if stage == "ESPERA" and sample["IR1"] < 400 and not any(s["step"] == 1 for s in steps):
                    steps.append({
                        "step": 1,
                        "name": "product_detected",
                        "detail": f"IR1 detectó producto {resolved_part_id} y banda centra en IR2.",
                        "at_seconds": sample["tiempo"],
                    })
                if stage == "CLASIFICAR" and not inspection_injected:
                    inspection_injected = True
                    steps.append({
                        "step": 2,
                        "name": "inspection_requested",
                        "detail": f"Solicitud {request_id} disparada en CLASIFICAR para receta {resolved_recipe_id}.",
                        "at_seconds": sample["tiempo"],
                    })
                    steps.append({
                        "step": 3,
                        "name": "visionline_received",
                        "detail": f"VisionLineEdge recibe part_id={resolved_part_id}, recipe_id={resolved_recipe_id}.",
                        "at_seconds": sample["tiempo"],
                    })
                    if use_http and self.visionline_url:
                        try:
                            vl_result = _http_visionline_inspect(
                                self.visionline_url,
                                request_id,
                                resolved_part_id,
                                resolved_recipe_id,
                                image_name or f"{fixture_id}.png",
                            )
                        except (URLError, OSError, ValueError) as exc:
                            if fallback_to_sim:
                                fallback_note = f"VisionLine HTTP no disponible ({exc}); fallback explícito a simulación."
                                vl_result = _simulated_visionline_inspect(
                                    request_id, resolved_part_id, resolved_recipe_id, fixture_id
                                )
                            else:
                                fallback_note = f"VisionLine HTTP no disponible o timeout ({exc}); aplicado estado seguro REVISION (PackML HELD)."
                                vl_result = {
                                    "id": request_id,
                                    "part_id": resolved_part_id,
                                    "recipe_id": resolved_recipe_id,
                                    "image_reference": image_name or f"{fixture_id}.png",
                                    "image_sha256": "",
                                    "model_version": "visionline-http-fail-safe",
                                    "protocol": "http-v1",
                                    "threshold": 0.50,
                                    "score": None,
                                    "decision": "ERROR",
                                    "reason": "visionline_http_timeout_or_unreachable",
                                    "error": str(exc),
                                    "inference_ms": 0.0,
                                    "latency_ms": 0.0,
                                    "adapter_mode": "http_fail_safe",
                                    "evidence_png_b64": None,
                                    "delivery": {"status": "failed", "attempts": 1, "duplicates": 0},
                                    "mapped_inspection": Inspection(
                                        "review",
                                        "visionline_http_timeout_or_unreachable",
                                        version="visionline-http-fail-safe",
                                    ),
                                }
                    else:
                        vl_result = _simulated_visionline_inspect(
                            request_id, resolved_part_id, resolved_recipe_id, fixture_id
                        )
                    steps.append({
                        "step": 4,
                        "name": "inspection_executed",
                        "detail": f"Inspección completada en {vl_result['inference_ms']} ms (modo {vl_result['adapter_mode']}).",
                        "at_seconds": sample["tiempo"],
                    })
                    steps.append({
                        "step": 5,
                        "name": "result_returned",
                        "detail": f"Resultado VisionLine: {vl_result['decision']} (score={vl_result['score']}, razón={vl_result['reason']}).",
                        "at_seconds": sample["tiempo"],
                    })
                    sample["inspection"] = vl_result["mapped_inspection"]
                controller.actualizar(sample)
        finally:
            controller.detener_todo()

        assert vl_result is not None
        outcome = controller.estado
        packml_outcome = map_state(outcome)["packml_state"]
        steps.append({
            "step": 6,
            "name": "controller_decided",
            "detail": f"Controlador simulado decidió estado final {outcome} (PackML: {packml_outcome}).",
            "at_seconds": round(float(controller.tiempo), 3),
        })

        fidelity = verify_trace_fidelity(trace.events, recipe, expected_outcome=outcome)
        recorded_at = datetime.now(UTC).isoformat()
        steps.append({
            "step": 7,
            "name": "event_recorded",
            "detail": f"Evento de trazabilidad persistido con UUID {request_id}.",
            "at_seconds": round(float(controller.tiempo), 3),
        })
        steps.append({
            "step": 8,
            "name": "hmi_evidence_ready",
            "detail": "Resultado y evidencia visual listos para presentación en la HMI.",
            "at_seconds": round(float(controller.tiempo), 3),
        })

        summary_record = {
            "id": request_id,
            "contract_version": CONTRACT_VERSION,
            "recorded_at": recorded_at,
            "part_id": resolved_part_id,
            "recipe_id": resolved_recipe_id,
            "fixture_id": fixture_id,
            "adapter_mode": vl_result["adapter_mode"],
            "fallback_note": fallback_note,
            "visionline": {
                "decision": vl_result["decision"],
                "reason": vl_result["reason"],
                "score": vl_result["score"],
                "threshold": vl_result["threshold"],
                "model_version": vl_result["model_version"],
                "image_reference": vl_result["image_reference"],
                "image_sha256": vl_result["image_sha256"],
                "inference_ms": vl_result["inference_ms"],
                "latency_ms": vl_result["latency_ms"],
                "delivery": vl_result["delivery"],
            },
            "inspection": asdict(vl_result["mapped_inspection"]),
            "controller_outcome": outcome,
            "packml_outcome": packml_outcome,
            "simulated_seconds": round(float(controller.tiempo), 3),
            "twin_fidelity_passed": fidelity["passed"],
            "steps": steps,
        }

        with self._db() as db:
            db.execute(
                """INSERT INTO visionline_cycles
                   (id, recorded_at, part_id, recipe_id, fixture_id, adapter_mode, vl_decision, controller_outcome, payload)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    request_id,
                    recorded_at,
                    resolved_part_id,
                    resolved_recipe_id,
                    fixture_id,
                    vl_result["adapter_mode"],
                    vl_result["decision"],
                    outcome,
                    json.dumps(summary_record, ensure_ascii=False),
                ),
            )

        return {
            **summary_record,
            "evidence_png_b64": vl_result["evidence_png_b64"],
        }
