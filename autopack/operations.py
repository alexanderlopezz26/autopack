"""PostgreSQL-backed packaging orders executed by the existing simulator."""

import argparse
import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path
from uuid import UUID, uuid5

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from autopack.controlador import Controlador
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


class Operations:
    database_error = psycopg.Error

    def __init__(self, dsn):
        self.dsn = dsn

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=3,
                               options="-c timezone=UTC -c statement_timeout=5000")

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
        cycles = db.execute("SELECT * FROM cycles WHERE order_id = %s ORDER BY position",
                            (order_id,)).fetchall()
        counts = {status: sum(c["status"] == status for c in cycles)
                  for status in ("pending", "running", *OUTCOMES.values())}
        seconds = sum(c["simulated_seconds"] or 0 for c in cycles)
        return row | counts | {"cycles": cycles, "simulated_seconds": seconds,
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
    if args.command == "recover":
        result = store.recover(args.order_id)
    else:
        inspections = {}
        if args.image:
            import cv2
            from autopack.quality import inspect_label
            for assignment in args.image:
                position, path = assignment.split("=", 1)
                inspections[int(position)] = inspect_label(cv2.imread(path))
        result = store.run(args.order_id, inspections, inspection_source=args.image_source)
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
