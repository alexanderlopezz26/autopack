import unittest

from autopack.controlador import Controlador
from autopack.objetos import crear_dispositivos
from autopack.vision import VisionSimulada


class Trace:
    def __init__(self):
        self.events = []

    def guardar(self, controller, sample):
        self.events.extend(controller.eventos)
        controller.eventos.clear()


class InterlockTests(unittest.TestCase):
    def setUp(self):
        sensors, actuators = crear_dispositivos()
        self.trace = Trace()
        self.control = Controlador(sensors, actuators, VisionSimulada(), self.trace)

    def sample(self, time, **overrides):
        sample = dict(tiempo=time, IR1=3000, IR2=3000, IR6=3000, IR7=3000,
                      SP=1000, etiqueta_demo="rojo", emergencia="0", bloqueado="")
        self.control.actualizar(sample | overrides)

    def reach_rotation(self):
        self.sample(0, IR1=100)
        self.sample(1, IR2=100)
        for time in (2, 3, 4, 6, 6.1, 7.2, 8.3):
            self.sample(time, SP=900)
        self.assertEqual(self.control.estado, "GIRO")

    def assert_stopped(self):
        self.assertEqual(self.control.estado, "FALLO")
        self.assertTrue(all(device.estado in {"DETENIDO", "RETENIDO"}
                            for device in self.control.actuadores.values()))

    def test_ir7_counts_only_rising_edges_and_filters_bounce(self):
        self.reach_rotation()
        for time, detected in ((8.4, True), (8.45, False), (8.50, True),
                               (8.8, True), (9.0, False), (9.1, True)):
            self.sample(time, IR7=100 if detected else 3000)
        self.assertEqual(self.control.vueltas, 2)

    def test_grip_below_adc_threshold_during_rotation_stops(self):
        self.reach_rotation()
        self.sample(9, SP=899)
        self.assert_stopped()
        self.assertIn("Pérdida de sujeción", self.trace.events[-1])

    def test_emergency_during_motion_latches(self):
        self.reach_rotation()
        self.sample(9, emergencia="1")
        self.sample(10, IR7=100)
        self.assert_stopped()
        self.assertEqual(self.control.vueltas, 0)

    def test_timeout_and_blocked_conveyor(self):
        self.sample(1, IR1=100)
        self.sample(61)
        self.assert_stopped()
        self.assertIn("Tiempo de espera", self.trace.events[-1])

    def test_active_conveyor_fault(self):
        self.sample(1, IR1=100)
        self.sample(2, bloqueado="MB")
        self.assert_stopped()
        self.assertIn("MB bloqueado", self.trace.events[-1])
