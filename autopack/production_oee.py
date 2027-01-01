"""Real simulated production ledger and honest OEE analytics (Availability, Performance, Quality).

Computes KPIs exclusively from observed simulator cycles and real stop/downtime
events. Never presents fabricated or demo values as real production: when zero
cycles match a filter, OEE fields explicitly return None with has_data=False.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

VALID_SHIFTS = ("T1", "T2", "T3")
VALID_PERIODS = ("all", "today", "24h", "7d", "30d")
BATCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$")

# Fixed controller stage dwell durations from Controlador.paso (seconds).
FIXED_DWELL_SECONDS = 1.0 + 2.0 + 0.1 + 1.0 + 1.0 + 0.5 + 2.0 + 1.0 + 0.5


def current_shift(now: datetime | None = None) -> str:
    """Derive standard 8-hour industrial shift (T1: 06-14, T2: 14-22, T3: 22-06)."""
    dt = (now or datetime.now().astimezone())
    hour = dt.hour
    if 6 <= hour < 14:
        return "T1"
    if 14 <= hour < 22:
        return "T2"
    return "T3"


def default_batch_id(now: datetime | None = None) -> str:
    dt = now or datetime.now().astimezone()
    return f"LOT-{dt.strftime('%Y%m%d')}-01"


def validate_batch_id(value: str) -> str:
    cleaned = str(value or "").strip()
    if not BATCH_RE.fullmatch(cleaned):
        raise ValueError("Identificador de lote inválido (usa 1-48 caracteres alfanuméricos, '.', '_' o '-').")
    return cleaned


def validate_shift(value: str) -> str:
    cleaned = str(value or "").strip().upper()
    if cleaned not in VALID_SHIFTS:
        raise ValueError(f"Turno inválido. Usa uno de: {', '.join(VALID_SHIFTS)}.")
    return cleaned


def ideal_cycle_seconds(recipe: dict[str, Any] | None = None, *, vueltas: int = 5) -> float:
    """Compute theoretical ideal cycle time strictly from recipe timings and controller dwells."""
    if recipe:
        v = int(recipe.get("vueltas", vueltas))
        return round(
            float(recipe.get("entrada_ir1_s", 1.0))
            + float(recipe.get("centrado_ir2_s", 2.0))
            + float(recipe.get("presion_sp_s", 2.0))
            + v * float(recipe.get("intervalo_ir7_s", 1.0))
            + float(recipe.get("bajada_ir2_s", 2.0))
            + float(recipe.get("salida_ir6_s", 2.0))
            + FIXED_DWELL_SECONDS,
            3,
        )
    return round(1.0 + 2.0 + 2.0 + int(vueltas) * 1.0 + 2.0 + 2.0 + FIXED_DWELL_SECONDS, 3)


class ProductionOEE:
    """SQLite-backed production and OEE ledger for simulated runtime cycles."""

    def __init__(self, folder: Path | str) -> None:
        self.path = Path(folder) / "production_telemetry.sqlite3"

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("""
                CREATE TABLE IF NOT EXISTS production_cycles (
                    cycle_id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    ended_at TEXT NOT NULL,
                    batch_id TEXT NOT NULL,
                    shift TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    source TEXT NOT NULL,
                    label TEXT NOT NULL,
                    category TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    cycle_seconds REAL NOT NULL,
                    ideal_cycle_seconds REAL NOT NULL,
                    downtime_seconds REAL NOT NULL,
                    fault_code TEXT,
                    fault_component TEXT,
                    stop_reason TEXT
                )
            """)
            yield conn

    def record_cycle(
        self,
        *,
        cycle_id: str,
        outcome: str,
        cycle_seconds: float,
        ideal_seconds: float,
        batch_id: str | None = None,
        shift: str | None = None,
        mode: str = "manual",
        source: str = "simulated",
        label: str = "rojo",
        category: str = "pendiente",
        downtime_seconds: float | None = None,
        fault_code: str | None = None,
        fault_component: str | None = None,
        stop_reason: str | None = None,
        started_at: str | None = None,
        ended_at: str | None = None,
    ) -> dict[str, Any]:
        """Record one completed, rejected, review, or stopped simulated cycle idempotently."""
        now_dt = datetime.now(UTC)
        end_iso = ended_at or now_dt.isoformat()
        start_iso = started_at or (now_dt - timedelta(seconds=max(0.0, float(cycle_seconds)))).isoformat()
        resolved_batch = validate_batch_id(batch_id) if batch_id else default_batch_id()
        resolved_shift = validate_shift(shift) if shift else current_shift()
        norm_outcome = str(outcome).strip().upper()
        dur = max(0.0, round(float(cycle_seconds), 3))
        ideal = max(0.1, round(float(ideal_seconds), 3))
        if downtime_seconds is None:
            down = dur if norm_outcome in ("FALLO", "EMERGENCIA", "DETENIDO") else 0.0
        else:
            down = max(0.0, round(float(downtime_seconds), 3))

        with self._db() as db:
            db.execute(
                """INSERT OR IGNORE INTO production_cycles (
                    cycle_id, started_at, ended_at, batch_id, shift, mode, source,
                    label, category, outcome, cycle_seconds, ideal_cycle_seconds,
                    downtime_seconds, fault_code, fault_component, stop_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(cycle_id),
                    start_iso,
                    end_iso,
                    resolved_batch,
                    resolved_shift,
                    str(mode),
                    str(source),
                    str(label),
                    str(category),
                    norm_outcome,
                    dur,
                    ideal,
                    down,
                    fault_code,
                    fault_component,
                    stop_reason,
                ),
            )
        return {
            "cycle_id": str(cycle_id),
            "batch_id": resolved_batch,
            "shift": resolved_shift,
            "outcome": norm_outcome,
            "cycle_seconds": dur,
            "ideal_cycle_seconds": ideal,
            "downtime_seconds": down,
        }

    def list_cycles(
        self,
        *,
        period: str = "all",
        batch: str | None = None,
        shift: str | None = None,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        norm_period = (period or "all").strip().lower()
        if norm_period not in VALID_PERIODS:
            raise ValueError(f"Periodo inválido. Usa uno de: {', '.join(VALID_PERIODS)}.")
        if not self.path.exists():
            return []
        clauses: list[str] = []
        params: list[Any] = []
        ref = now or datetime.now(UTC)

        if norm_period == "today":
            cutoff = ref.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            clauses.append("ended_at >= ?")
            params.append(cutoff)
        elif norm_period == "24h":
            clauses.append("ended_at >= ?")
            params.append((ref - timedelta(hours=24)).isoformat())
        elif norm_period == "7d":
            clauses.append("ended_at >= ?")
            params.append((ref - timedelta(days=7)).isoformat())
        elif norm_period == "30d":
            clauses.append("ended_at >= ?")
            params.append((ref - timedelta(days=30)).isoformat())

        if batch and batch.strip() and batch.strip().lower() != "all":
            clauses.append("batch_id = ?")
            params.append(batch.strip())
        if shift and shift.strip() and shift.strip().lower() != "all":
            norm_shift = validate_shift(shift)
            clauses.append("shift = ?")
            params.append(norm_shift)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db() as db:
            rows = db.execute(
                f"SELECT * FROM production_cycles {where} ORDER BY ended_at DESC, rowid DESC",
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def summary(
        self,
        *,
        period: str = "all",
        batch: str | None = None,
        shift: str | None = None,
        now: datetime | None = None,
        active_batch: str | None = None,
        active_shift: str | None = None,
    ) -> dict[str, Any]:
        """Compute verified OEE and production KPIs strictly from recorded simulator cycles."""
        rows = self.list_cycles(period=period, batch=batch, shift=shift, now=now)
        if self.path.exists():
            with self._db() as db:
                batches = [
                    r["batch_id"]
                    for r in db.execute("SELECT DISTINCT batch_id FROM production_cycles ORDER BY batch_id DESC").fetchall()
                ]
        else:
            batches = []

        if active_batch and active_batch not in batches:
            batches.insert(0, active_batch)

        filters = {
            "period": (period or "all").strip().lower(),
            "batch": batch.strip() if batch and batch.strip() else "all",
            "shift": shift.strip().upper() if shift and shift.strip() and shift.strip().lower() != "all" else "all",
        }

        if not rows:
            return {
                "has_data": False,
                "data_origin": "simulated_runtime",
                "availability_pct": None,
                "performance_pct": None,
                "quality_pct": None,
                "overall_pct": None,
                "production": {
                    "total_cycles": 0,
                    "good": 0,
                    "rejected": 0,
                    "review": 0,
                    "failed_stops": 0,
                },
                "cycle_time": {
                    "mean_seconds": None,
                    "min_seconds": None,
                    "max_seconds": None,
                    "ideal_seconds": ideal_cycle_seconds(),
                },
                "stops": {
                    "count": 0,
                    "downtime_seconds": 0.0,
                    "run_seconds": 0.0,
                    "planned_seconds": 0.0,
                    "by_cause": {},
                },
                "filters": filters,
                "available_batches": batches,
                "available_shifts": list(VALID_SHIFTS),
                "active_context": {
                    "batch_id": active_batch or default_batch_id(),
                    "shift": active_shift or current_shift(),
                },
                "formulas": OEE_FORMULAS,
                "note": "Sin ciclos simulados registrados para los filtros actuales.",
            }

        good = sum(1 for r in rows if r["outcome"] == "FINALIZADO")
        rejected = sum(1 for r in rows if r["outcome"] == "RECHAZADO")
        review = sum(1 for r in rows if r["outcome"] == "REVISION")
        stop_rows = [r for r in rows if r["outcome"] in ("FALLO", "EMERGENCIA", "DETENIDO")]
        produced_rows = [r for r in rows if r["outcome"] in ("FINALIZADO", "RECHAZADO", "REVISION")]
        completed_durations = [float(r["cycle_seconds"]) for r in rows if r["outcome"] == "FINALIZADO" and float(r["cycle_seconds"]) > 0]

        run_seconds = round(sum(float(r["cycle_seconds"]) for r in produced_rows), 3)
        downtime_seconds = round(sum(float(r["downtime_seconds"]) for r in rows), 3)
        planned_seconds = round(run_seconds + downtime_seconds, 3)

        availability_pct = round(100.0 * run_seconds / planned_seconds, 1) if planned_seconds > 0 else 0.0
        ideal_sum = sum(float(r["ideal_cycle_seconds"]) for r in produced_rows)
        if produced_rows and run_seconds > 0:
            raw_perf = 100.0 * ideal_sum / run_seconds
            performance_pct = round(min(100.0, raw_perf), 1)
        else:
            raw_perf = 0.0
            performance_pct = 0.0
        quality_pct = round(100.0 * good / len(produced_rows), 1) if produced_rows else 0.0
        overall_pct = round((availability_pct * performance_pct * quality_pct) / 10000.0, 1)

        cause_counter = Counter(
            (r["fault_code"] or r["outcome"].lower())
            for r in stop_rows
        )

        return {
            "has_data": True,
            "data_origin": "simulated_runtime",
            "availability_pct": availability_pct,
            "performance_pct": performance_pct,
            "performance_uncapped_pct": round(raw_perf, 1),
            "quality_pct": quality_pct,
            "overall_pct": overall_pct,
            "production": {
                "total_cycles": len(rows),
                "good": good,
                "rejected": rejected,
                "review": review,
                "failed_stops": len(stop_rows),
            },
            "cycle_time": {
                "mean_seconds": round(sum(completed_durations) / len(completed_durations), 3) if completed_durations else None,
                "min_seconds": round(min(completed_durations), 3) if completed_durations else None,
                "max_seconds": round(max(completed_durations), 3) if completed_durations else None,
                "ideal_seconds": round(sum(float(r["ideal_cycle_seconds"]) for r in rows) / len(rows), 3),
            },
            "stops": {
                "count": len(stop_rows),
                "downtime_seconds": downtime_seconds,
                "run_seconds": run_seconds,
                "planned_seconds": planned_seconds,
                "by_cause": dict(cause_counter),
            },
            "filters": filters,
            "available_batches": batches,
            "available_shifts": list(VALID_SHIFTS),
            "active_context": {
                "batch_id": active_batch or default_batch_id(),
                "shift": active_shift or current_shift(),
            },
            "formulas": OEE_FORMULAS,
            "note": "Indicadores calculados exclusivamente con tiempos y eventos reales del simulador.",
        }

    def export_csv(
        self,
        *,
        period: str = "all",
        batch: str | None = None,
        shift: str | None = None,
        now: datetime | None = None,
    ) -> str:
        """Export filtered simulator production cycles to CSV with formula-injection neutralization."""
        rows = self.list_cycles(period=period, batch=batch, shift=shift, now=now)
        fields = [
            "cycle_id", "started_at", "ended_at", "batch_id", "shift", "mode", "source",
            "label", "category", "outcome", "cycle_seconds", "ideal_cycle_seconds",
            "downtime_seconds", "fault_code", "fault_component", "stop_reason",
        ]

        def safe(val: Any) -> str:
            text = "" if val is None else str(val)
            if text.lstrip("\ufeff \t").startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
                return "'" + text
            return text

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(fields)
        for row in rows:
            writer.writerow([safe(row.get(k)) for k in fields])
        return buf.getvalue()


OEE_FORMULAS: dict[str, str] = {
    "availability": "Disponibilidad (%) = (tiempo_operacion_s / (tiempo_operacion_s + tiempo_muerto_s)) * 100",
    "performance": "Rendimiento (%) = min(100, (sum(tiempo_ciclo_ideal_s) / tiempo_operacion_s) * 100)",
    "quality": "Calidad (%) = (ciclos_FINALIZADO / (FINALIZADO + RECHAZADO + REVISION)) * 100",
    "oee": "OEE (%) = (Disponibilidad * Rendimiento * Calidad) / 10000",
    "units": "Tiempos en segundos simulados (s); conteos en cajas/ciclos; porcentajes en %.",
}
