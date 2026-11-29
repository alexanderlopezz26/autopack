import csv
import io
import tempfile
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from autopack.hmi import SistemaHMI
from autopack.inventario import Inventario
from autopack.simulacion import leer_cajas
from main import main


CONFIG = Path(__file__).resolve().parents[1] / "datos/simulacion_hmi.csv"


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class BaselineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CONFIG.parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def batch(self, body):
        path = self.root / "batch.csv"
        path.write_text("color\n" + body, encoding="utf-8")
        return path

    def hmi(self):
        clock = Clock()
        system = SistemaHMI(self.root, reloj=clock)
        self.addCleanup(system.cerrar)
        return system, clock

    def test_terminal_batches(self):
        for quantity in (2, 8, 15):
            with self.subTest(quantity=quantity):
                output = self.root / str(quantity)
                with redirect_stdout(io.StringIO()):
                    result = main(CONFIG, self.batch("rojo\n" * quantity), output)
                self.assertEqual(result, 0)
                rows = Inventario(output / "inventario.csv").filas()
                self.assertEqual(len({row["id_ciclo"] for row in rows}), quantity)
                with (output / "ultima_ejecucion.csv").open(encoding="utf-8", newline="") as trace:
                    completed = [row for row in csv.DictReader(trace) if row["estado"] == "FINALIZADO"]
                self.assertEqual(len(completed), quantity)
                self.assertEqual({row["vueltas"] for row in completed}, {"5"})

    def test_invalid_and_empty_batches_create_no_inventory(self):
        for body in ("", "rojo\nazul,verde\n", "unknown\n", '"rojo\n'):
            with self.subTest(body=body):
                path = self.batch(body)
                with self.assertRaises(ValueError):
                    leer_cajas(path)
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(main(CONFIG, path, self.root / "results"), 2)
                self.assertFalse((self.root / "results").exists())

    def test_hmi_finishes_batch_and_does_not_count_again(self):
        system, clock = self.hmi()
        system.iniciar("test", CONFIG, usar_ia=False, ruta_cajas=self.batch("rojo\nazul\n"))
        owner = {"cliente": "test", "version": system.version}
        for step in range(1, 4000):
            clock.now = step * 0.05
            if step % 20 == 0:
                system.contacto(owner)
            system.avanzar()
            if not system.activo:
                break
        for _ in range(10):
            system.avanzar()
        self.assertEqual(system.estado()["etapa"], "FINALIZADO")
        self.assertEqual([row["color"] for row in system.inventario.filas()], ["rojo", "azul"])
        system.parar()
        self.assertEqual(system.control.estado, "FINALIZADO")

    def test_recipe_parse_failure_and_retry(self):
        recipe = self.root / "recipe.csv"
        valid = CONFIG.read_text(encoding="utf-8")
        recipe.write_text(valid.replace("salida_ir6_s,2", 'salida_ir6_s,"2'), encoding="utf-8")
        boxes = self.batch("verde\n")
        records = self.root / "records"
        errors = io.StringIO()
        with redirect_stderr(errors):
            self.assertEqual(main(recipe, boxes, records), 2)
        self.assertIn("recipe.csv, línea 11", errors.getvalue())
        self.assertFalse(records.exists())
        recipe.write_text(valid, encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(recipe, boxes, records), 0)
        self.assertEqual([row["color"] for row in Inventario(records / "inventario.csv").filas()], ["verde"])

    def test_late_heartbeat_cannot_revive_cycle(self):
        system, clock = self.hmi()
        system.iniciar("test")
        clock.now = 5.1
        system.contacto({"cliente": "test", "version": system.version})
        system.avanzar()
        self.assertFalse(system.activo)
        self.assertTrue(system.emergencia)
        self.assertEqual(system.inventario.filas(), [])

    def test_late_manual_input_cannot_revive_cycle(self):
        system, clock = self.hmi()
        system.iniciar("test")
        clock.now = 5.1
        system.entradas({
            "cliente": "test", "version": system.version,
            "ir": dict.fromkeys(system.IRS, True), "presion": 1000, "etiqueta": "rojo",
        })
        self.assertFalse(system.activo)
        self.assertTrue(system.emergencia)

    def test_duplicate_inventory_retry(self):
        inventory = Inventario(self.root / "inventory.csv")
        for _ in range(2):
            inventory.guardar("stable-id", "azul", "ampolletas", "simulada")
        self.assertEqual(inventory.resumen()["total"], 1)

    def test_trace_failure_stops_outputs_and_latches(self):
        from unittest.mock import patch

        system, clock = self.hmi()
        system.iniciar("test")
        system.valores["IR1"] = True
        system.aplicar_lecturas()
        clock.now = 0.5
        with patch.object(system.registro, "guardar", side_effect=OSError("disk full")):
            system.avanzar()
        self.assertFalse(system.activo)
        self.assertTrue(system.emergencia)
        self.assertEqual(system.actuadores["MB"].estado, "DETENIDO")
        self.assertEqual(system.inventario.filas(), [])

    def test_camera_tracking_resets_before_a_new_capture_run(self):
        class Camera:
            resets = 0

            def reset_history(self):
                self.resets += 1

            def estado(self):
                return {"error": "", "lista": True, "instante": time.monotonic(), "estable": "pendiente"}

            def cerrar(self):
                pass

        camera = Camera()
        system = SistemaHMI(self.root, fabrica_camara=lambda _: camera)
        self.addCleanup(system.cerrar)
        system.iniciar("test", usar_ia=True)
        self.assertEqual(camera.resets, 1)
        self.assertEqual(system.estado()["etapa"], "ESPERA_VISION")
