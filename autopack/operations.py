"""PostgreSQL-backed packaging orders executed by the existing simulator."""

import argparse
import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path
from uuid import UUID, uuid4, uuid5

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from autopack.controlador import Controlador
from autopack.nonconformance import (DispositionConflict, reinspection_evidence,
                                   validate_disposition, validate_operator, validate_release)
from autopack.objetos import crear_dispositivos
from autopack.simulacion import SimulacionCSV, leer_configuracion
from autopack.vision import VisionSimulada


ROOT = Path(__file__).resolve().parents[1]
COLORS = ("rojo", "azul", "verde", "sin_etiqueta")
RECIPE = "csv-v1"
OUTCOMES = {"FINALIZADO": "completed", "FALLO": "aborted",
            "RECHAZADO": "rejected", "REVISION": "review"}


def validate_order(data):
    if set(data) != {"id", "colors"} or not isinstance(data["id"], str):
        raise ValueError("Provide an order UUID and a list of colors")
    order_id = str(UUID(data["id"]))
    colors = data["colors"]
    if not isinstance(colors, list) or not 1 <= len(colors) <= 100 or any(c not in COLORS for c in colors):
        raise ValueError("Provide between 1 and 100 supported colors")
    return order_id, colors


class EventTrace:
    def __init__(self):
        self.events = []

    def guardar(self, control, sample):
        self.events.extend((control.tiempo, control.estado, message) for message in control.eventos)
        control.eventos.clear()


def simulate(parameters, color, inspection):
    trace = EventTrace()
    sensors, actuators = crear_dispositivos()
    control = Controlador(sensors, actuators, VisionSimulada(), trace)
    simulation = SimulacionCSV(parameters)
    simulation.configurar(control)
    try:
        for sample in simulation.muestras(control):
            control.actualizar(sample | {"etiqueta_demo": color, "inspection": inspection})
    finally:
        control.detener_todo()
    return OUTCOMES[control.estado], control.tiempo, trace.events


class SchemaNotReady(Exception):
    def __init__(self, missing):
        self.missing = tuple(missing)
        super().__init__(", ".join(self.missing))


class Operations:
    database_error = psycopg.Error

    def __init__(self, dsn):
        self.dsn = dsn

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=3,
                               options="-c timezone=UTC -c statement_timeout=5000")

    def check_schema(self):
        required = ("recipes", "orders", "cycles", "cycle_events", "bench_events",
                    "quality_dispositions", "quality_reinspections", "quality_releases")
        with self.connect() as db:
            rows = db.execute(
                "SELECT name, to_regclass(name) IS NOT NULL AS present "
                "FROM unnest(%s::text[]) AS required(name)", (list(required),)).fetchall()
        missing = [row["name"] for row in rows if not row["present"]]
        if missing:
            raise SchemaNotReady(missing)

    def migrate(self):
        with self.connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(1841238912)")
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (id text PRIMARY KEY)")
            for path in sorted((ROOT / "migrations").glob("*.sql")):
                if not db.execute("SELECT id FROM schema_migrations WHERE id = %s", (path.name,)).fetchone():
                    db.execute(path.read_text(encoding="utf-8"))
                    db.execute("INSERT INTO schema_migrations VALUES (%s)", (path.name,))

    def create(self, data):
        order_id, colors = validate_order(data)
        parameters = leer_configuracion(ROOT / "datos/simulacion_hmi.csv")
        parameters["usar_ia"] = 0
        encoded = json.dumps(parameters, sort_keys=True, separators=(",", ":")).encode()
        recipe_id = f"{RECIPE}:{hashlib.sha256(encoded).hexdigest()}"
        with self.connect() as db:
            db.execute("INSERT INTO recipes VALUES (%s, %s) ON CONFLICT DO NOTHING",
                       (recipe_id, Jsonb(parameters)))
            row = db.execute("INSERT INTO orders (id, recipe_id) VALUES (%s, %s) "
                             "ON CONFLICT DO NOTHING RETURNING id", (order_id, recipe_id)).fetchone()
            if row:
                with db.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO cycles (id, order_id, position, color) VALUES (%s, %s, %s, %s)",
                        [(uuid5(UUID(order_id), str(i)), order_id, i, color)
                         for i, color in enumerate(colors, 1)])
            result = self.order(order_id, db)
            if [cycle["color"] for cycle in result["cycles"]] != colors:
                raise ValueError("Order UUID already has a different batch")
            return result

    def order(self, order_id, db=None):
        if db is None:
            with self.connect() as connection:
                return self.order(order_id, connection)
        db.execute("SELECT id FROM orders WHERE id = %s FOR SHARE", (order_id,))
        row = db.execute("SELECT * FROM orders WHERE id = %s", (order_id,)).fetchone()
        if row is None:
            raise LookupError("Order not found")
        cycles = db.execute(
            """SELECT c.*, to_jsonb(d) - 'cycle_id' AS disposition,
                      verified.id IS NOT NULL AS rework_verified,
                      to_jsonb(q) - 'evidence_decision' AS release,
                      COALESCE((
                          SELECT jsonb_agg(to_jsonb(r) - 'cycle_id' ORDER BY r.id)
                          FROM (
                              SELECT * FROM quality_reinspections WHERE cycle_id = c.id
                              ORDER BY id DESC LIMIT 20
                          ) r
                      ), '[]'::jsonb) AS reinspections
               FROM cycles c LEFT JOIN quality_dispositions d ON d.cycle_id = c.id
               LEFT JOIN quality_reinspections verified ON verified.cycle_id = c.id AND verified.decision = 'accept'
               LEFT JOIN quality_releases q ON q.reinspection_id = verified.id
               WHERE c.order_id = %s ORDER BY c.position""", (order_id,)).fetchall()
        counts = {status: sum(c["status"] == status for c in cycles)
                  for status in ("pending", "running", *OUTCOMES.values())}
        seconds = sum(c["simulated_seconds"] or 0 for c in cycles)
        quality_pending = sum(c["status"] in ("rejected", "review") and c["disposition"] is None for c in cycles)
        rework_pending = sum(c["disposition"] is not None and c["disposition"]["action"] == "rework"
                             and not c["rework_verified"]
                             for c in cycles)
        released = sum(c["release"] is not None for c in cycles)
        release_pending = sum(c["rework_verified"] and c["release"] is None for c in cycles)
        return row | counts | {"cycles": cycles, "quality_pending": quality_pending,
                              "rework_pending": rework_pending, "release_pending": release_pending,
                              "released": released, "simulated_seconds": seconds,
                              "completed_per_simulated_hour": 3600 * counts["completed"] / seconds if seconds else None}

    def list_orders(self):
        with self.connect() as db:
            return db.execute("SELECT id, recipe_id, status, created_at FROM orders "
                              "ORDER BY created_at DESC, id LIMIT 50").fetchall()

    def events(self, order_id, after_position=0):
        with self.connect() as db:
            return db.execute(
                "SELECT e.*, c.position FROM cycle_events e JOIN cycles c ON c.id = e.cycle_id "
                "WHERE c.order_id = %s AND c.position > %s ORDER BY c.position, e.sequence",
                (order_id, after_position)).fetchall()

    def bench_events(self):
        with self.connect() as db:
            return db.execute("SELECT * FROM bench_events ORDER BY recorded_at DESC LIMIT 50").fetchall()

    def quality_queue(self, order_id=None):
        with self.connect() as db:
            return db.execute(
                """SELECT c.id AS cycle_id, c.order_id, c.position, c.status, c.finished_at,
                          c.inspection, c.inspection_source
                   FROM cycles c LEFT JOIN quality_dispositions d ON d.cycle_id = c.id
                   WHERE c.status IN ('rejected', 'review') AND d.cycle_id IS NULL
                     AND (%s::uuid IS NULL OR c.order_id = %s::uuid)
                   ORDER BY c.finished_at, c.order_id, c.position LIMIT 100""",
                (order_id, order_id)).fetchall()

    def record_disposition(self, order_id, position, data):
        action, operator, reason = validate_disposition(data)
        if type(position) is not int or not 1 <= position <= 100:
            raise ValueError("La posición de la caja debe estar entre 1 y 100.")
        with self.connect() as db:
            cycle = db.execute("SELECT id, status FROM cycles WHERE order_id = %s AND position = %s",
                               (order_id, position)).fetchone()
            if cycle is None:
                raise LookupError("Caja no encontrada.")
            if cycle["status"] not in ("rejected", "review"):
                raise DispositionConflict("Solo las cajas rechazadas o en revisión admiten una decisión de calidad.")
            cycle_id = cycle["id"]
            saved = db.execute(
                """INSERT INTO quality_dispositions (cycle_id, action, operator, reason)
                   VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING *""",
                (cycle_id, action, operator, reason)).fetchone()
            if saved is not None:
                return saved
            saved = db.execute("SELECT * FROM quality_dispositions WHERE cycle_id = %s", (cycle_id,)).fetchone()
            if (saved["action"], saved["operator"], saved["reason"]) != (action, operator, reason):
                raise DispositionConflict("La caja ya tiene una decisión de calidad.")
            return saved

    def rework_queue(self, order_id=None):
        with self.connect() as db:
            return db.execute(
                """SELECT c.id AS cycle_id, c.order_id, c.position, c.color, c.inspection
                   FROM quality_dispositions d JOIN cycles c ON c.id = d.cycle_id
                   WHERE d.action = 'rework' AND (%s::uuid IS NULL OR c.order_id = %s::uuid)
                     AND NOT EXISTS (
                         SELECT 1 FROM quality_reinspections r
                         WHERE r.cycle_id = d.cycle_id AND r.decision = 'accept'
                     )
                   ORDER BY d.decided_at, c.order_id, c.position LIMIT 100""",
                (order_id, order_id)).fetchall()

    def record_reinspection(self, order_id, position, operator, encoded):
        from autopack.quality import Inspection

        if type(position) is not int or not 1 <= position <= 100:
            raise ValueError("La posición de la caja debe estar entre 1 y 100.")
        operator = validate_operator(operator)
        digest, inspection = reinspection_evidence(encoded)
        with self.connect() as db:
            cycle = db.execute("SELECT id, color FROM cycles WHERE order_id = %s AND position = %s",
                               (order_id, position)).fetchone()
            if cycle is None:
                raise LookupError("Caja no encontrada.")
            cycle_id = cycle["id"]
            disposition = db.execute("SELECT action FROM quality_dispositions WHERE cycle_id = %s FOR UPDATE",
                                     (cycle_id,)).fetchone()
            if not disposition or disposition["action"] != "rework":
                raise DispositionConflict("La caja debe tener una decisión de retrabajo.")
            existing = db.execute("SELECT * FROM quality_reinspections WHERE cycle_id = %s AND image_sha256 = %s",
                                  (cycle_id, digest)).fetchone()
            if existing:
                if existing["operator"] != operator:
                    raise DispositionConflict("La imagen ya fue registrada por otro operador.")
                return existing
            if db.execute("SELECT 1 FROM quality_reinspections WHERE cycle_id = %s AND decision = 'accept'",
                          (cycle_id,)).fetchone():
                raise DispositionConflict("El retrabajo ya tiene una reinspección conforme.")
            if inspection.decision == "accept" and inspection.color != cycle["color"]:
                inspection = Inspection("review", "unexpected_label_color", inspection.color, inspection.version)
            return db.execute(
                """INSERT INTO quality_reinspections (cycle_id, image_sha256, operator, inspection)
                   VALUES (%s, %s, %s, %s) RETURNING *""",
                (cycle_id, digest, operator, Jsonb(asdict(inspection)))).fetchone()

    def release_queue(self, order_id=None):
        with self.connect() as db:
            return db.execute(
                """SELECT c.id AS cycle_id, c.order_id, c.position, c.color, r.checked_at,
                          r.id AS reinspection_id
                   FROM quality_reinspections r JOIN cycles c ON c.id = r.cycle_id
                   LEFT JOIN quality_releases q ON q.reinspection_id = r.id
                   WHERE r.decision = 'accept' AND q.reinspection_id IS NULL
                     AND (%s::uuid IS NULL OR c.order_id = %s::uuid)
                   ORDER BY r.checked_at, r.id LIMIT 100""", (order_id, order_id)).fetchall()

    def record_release(self, order_id, position, data):
        approver, reason = validate_release(data)
        if type(position) is not int or not 1 <= position <= 100:
            raise ValueError("La posición de la caja debe estar entre 1 y 100.")
        with self.connect() as db:
            row = db.execute(
                """SELECT r.id FROM cycles c
                   LEFT JOIN quality_reinspections r ON r.cycle_id = c.id AND r.decision = 'accept'
                   WHERE c.order_id = %s AND c.position = %s""", (order_id, position)).fetchone()
            if row is None:
                raise LookupError("Caja no encontrada.")
            if row["id"] is None:
                raise DispositionConflict("La liberación exige una reinspección conforme.")
            evidence_id = row["id"]
            result = db.execute(
                """INSERT INTO quality_releases (reinspection_id, approver, reason)
                   VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
                   RETURNING reinspection_id, approver, reason, released_at""",
                (evidence_id, approver, reason)).fetchone()
            if result is not None:
                return result
            existing = db.execute(
                """SELECT reinspection_id, approver, reason, released_at FROM quality_releases
                   WHERE reinspection_id = %s""", (evidence_id,)).fetchone()
            if (existing["approver"], existing["reason"]) != (approver, reason):
                raise DispositionConflict("La caja ya tiene una aprobación de liberación.")
            return existing

    def lock_order(self, db, order_id):
        lock = db.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS claimed",
                          (order_id,)).fetchone()
        if not lock["claimed"]:
            raise ValueError("Order already has an active executor")

    def run(self, order_id, inspections=None, *, inspection_source="synthetic_fixture"):
        order_id = str(UUID(str(order_id)))
        inspections = inspections or {}
        with self.connect() as db:
            self.lock_order(db, order_id)
            order = self.order(order_id, db)
            if order["status"] == "running":
                raise ValueError("Recover the interrupted order before starting another run")
            if order["status"] != "pending":
                return order
            if set(inspections) - {cycle["position"] for cycle in order["cycles"]}:
                raise ValueError("Inspection position is outside the order")
            parameters = db.execute("SELECT parameters FROM recipes WHERE id = %s",
                                    (order["recipe_id"],)).fetchone()["parameters"]
            db.execute("UPDATE orders SET status = 'running' WHERE id = %s", (order_id,))
            db.commit()
            for cycle in order["cycles"]:
                inspection = inspections.get(cycle["position"])
                if inspection and inspection.decision == "accept" and inspection.color != cycle["color"]:
                    from autopack.quality import Inspection
                    inspection = Inspection("review", "unexpected_label_color", inspection.color, inspection.version)
                db.execute("UPDATE cycles SET status = 'running', started_at = now() WHERE id = %s", (cycle["id"],))
                db.commit()
                outcome, seconds, events = simulate(parameters, cycle["color"], inspection)
                with db.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO cycle_events (cycle_id, sequence, simulated_seconds, state, detail) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        [(cycle["id"], number, *event) for number, event in enumerate(events, 1)])
                db.execute("UPDATE cycles SET status = %s, finished_at = now(), simulated_seconds = %s,"
                           " inspection = %s, inspection_source = %s WHERE id = %s",
                           (outcome, seconds, Jsonb(asdict(inspection)) if inspection else None,
                            inspection_source if inspection else None, cycle["id"]))
                if outcome == "aborted" or cycle["position"] == len(order["cycles"]):
                    db.execute("UPDATE orders SET status = %s WHERE id = %s",
                               ("aborted" if outcome == "aborted" else "closed", order_id))
                    break
                db.commit()
            return self.order(order_id, db)

    def recover(self, order_id):
        order_id = str(UUID(str(order_id)))
        with self.connect() as db:
            self.lock_order(db, order_id)
            order = self.order(order_id, db)
            if order["status"] == "running":
                rows = db.execute(
                    "UPDATE cycles SET status = 'aborted', finished_at = now() "
                    "WHERE order_id = %s AND status = 'running' RETURNING id", (order_id,)).fetchall()
                for row in rows:
                    db.execute("INSERT INTO cycle_events (cycle_id, sequence, state, detail) "
                               "VALUES (%s, 1, 'FALLO', 'Interrupted execution recovered')", (row["id"],))
                db.execute("UPDATE orders SET status = 'aborted' WHERE id = %s", (order_id,))
            return self.order(order_id, db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    commands.add_parser("quality-demo")
    for command in ("run", "recover"):
        action = commands.add_parser(command)
        action.add_argument("order_id")
        if command == "run":
            action.add_argument("--image", action="append", default=[], metavar="POSITION=PATH")
            action.add_argument("--image-source", choices=("synthetic_fixture", "image_input"), default="image_input")
    args = parser.parse_args()
    if not os.getenv("AUTOPACK_DSN"):
        parser.error("Set AUTOPACK_DSN for the dedicated AutoPack database")
    store = Operations(os.environ["AUTOPACK_DSN"])
    if args.command == "migrate":
        store.migrate()
        return
    if args.command == "quality-demo":
        from autopack.demo_images import DEMO_LABELS, draw_box
        from autopack.quality_vision import inspect_image

        order_id = str(uuid4())
        samples = [draw_box(label) for label in DEMO_LABELS.values()]
        samples.append(draw_box(box=False))
        store.create({"id": order_id, "colors": ["rojo"] * len(samples)})
        result = store.run(order_id, {position: inspect_image(image) for position, image in enumerate(samples, 1)})
    elif args.command == "recover":
        result = store.recover(args.order_id)
    else:
        inspections = {}
        if args.image:
            import cv2
            from autopack.quality_vision import inspect_image
            for assignment in args.image:
                position, path = assignment.split("=", 1)
                inspections[int(position)] = inspect_image(cv2.imread(path))
        result = store.run(args.order_id, inspections, inspection_source=args.image_source)
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
