"""Bounded commissioning cases driven by an independent stage/command oracle."""

from math import inf, nextafter

import pytest

from autopack.controlador import Controlador
from autopack.diagnostics import DiagnosticTrace
from autopack.objetos import crear_dispositivos
from autopack.quality import Inspection
from autopack.vision import VisionSimulada


# One expected powered command per stage. S1 is a position latch, checked separately.
POWER = {
    "CENTRADO": {"MB": "ENCENDIDO"},
    "PRESION": {"AL": "EXTENDIENDO"},
    "BRAZO_AVANCE": {"ST": "MOVIENDO"},
    "BRAZO_RETORNO": {"ST": "MOVIENDO"},
    "GIRO": {"ME": "ENCENDIDO"},
    "CORTE": {"HN": "CALENTANDO"},
    "BAJADA": {"AL": "RETRAYENDO"},
    "SALIDA": {"MB": "ENCENDIDO"},
}
TERMINAL = {"FINALIZADO", "FALLO", "RECHAZADO", "REVISION"}
NOMINAL = (
    (0, "CENTRADO", {"IR1": 100}),
    (1, "CLASIFICAR", {"IR2": 100}),
    (2, "PRESION", {}),
    (3, "BRAZO_AVANCE", {}),
    (4, "ESPERA_FILM", {}),
    (6, "SOLTAR", {}),
    (6.125, "BRAZO_RETORNO", {}),
    (7.125, "ESPERA_GIRO", {}),
    (8.125, "GIRO", {}),
)


class Scenario:
    def __init__(self, turns=1):
        self.trace = DiagnosticTrace()
        self.control = Controlador(*crear_dispositivos(), VisionSimulada(), self.trace)
        self.control.objetivo_vueltas = turns
        self.delivered = []

    def step(self, time, expected_stage, **inputs):
        sample = dict(tiempo=time, IR1=3000, IR2=3000, IR6=3000, IR7=3000,
                      SP=900, etiqueta_demo="rojo", emergencia="0", bloqueado="") | inputs
        self.delivered.append((time, inputs))
        self.control.actualizar(sample)
        assert self.control.estado == expected_stage, self.delivered
        commands = {key: device.estado for key, device in self.control.actuadores.items() if key != "S1"}
        expected = dict.fromkeys(("MB", "AL", "ST", "ME", "HN"), "DETENIDO") | POWER.get(expected_stage, {})
        assert commands == expected, self.delivered
        servo = self.control.actuadores["S1"]
        if expected_stage in TERMINAL:
            assert servo.estado == "RETENIDO", self.delivered
        else:
            opened = expected_stage in {"SOLTAR", "BRAZO_RETORNO", "ESPERA_GIRO", "GIRO"}
            assert (servo.estado, servo.angulo) == (("ABIERTO", 0) if opened else ("CERRADO", 47)), self.delivered
        assert 0 <= self.control.vueltas <= self.control.objetivo_vueltas, self.delivered

    def reach(self, target):
        if target == "ESPERA":
            return
        for step in NOMINAL + (
            (9, "SUJETAR_FILM", {"IR7": 100}),
            (9.5, "CORTE", {}),
            (11.5, "ESPERA_BAJADA", {}),
            (12.5, "BAJADA", {}),
            (13.5, "ESPERA_SALIDA", {"IR2": 100}),
            (14, "SALIDA", {}),
        ):
            time, stage, inputs = step
            self.step(time, stage, **inputs)
            if stage == target:
                return
        raise AssertionError(target)


@pytest.mark.parametrize("stage,start,limit,sensor,value,successor", [
    ("ESPERA", 0, 60, "IR1", 100, "CENTRADO"),
    ("CENTRADO", 0, 60, "IR2", 100, "CLASIFICAR"),
    ("PRESION", 2, 90, "SP", 900, "BRAZO_AVANCE"),
    ("GIRO", 8.125, 600, "IR7", 100, "SUJETAR_FILM"),
    ("BAJADA", 12.5, 60, "IR2", 100, "ESPERA_SALIDA"),
    ("SALIDA", 14, 60, "IR6", 100, "FINALIZADO"),
])
@pytest.mark.parametrize("edge", ["before", "at", "after"])
def test_stage_deadline(stage, start, limit, sensor, value, successor, edge):
    scenario = Scenario()
    scenario.reach(stage)
    deadline = start + limit
    timestamp = {"before": nextafter(deadline, -inf), "at": deadline, "after": nextafter(deadline, inf)}[edge]
    scenario.step(timestamp, successor if edge == "before" else "FALLO", **{sensor: value})
    if edge != "before":
        fault = scenario.control.fault
        assert (fault["code"], fault["stage"], fault["component"]) == ("stage_timeout", stage, sensor)
        trace_length = len(scenario.trace.events)
        scenario.step(deadline + 1, "FALLO", **{sensor: value})
        assert scenario.control.fault == fault
        assert len(scenario.trace.events) == trace_length


@pytest.mark.parametrize("timestamp,expected", [
    (nextafter(64.1, -inf), "CLASIFICAR"),
    (64.1, "FALLO"),
])
def test_fractional_centering_deadline(timestamp, expected):
    scenario = Scenario()
    scenario.step(4.1, "CENTRADO", IR1=100)
    scenario.step(timestamp, expected, IR2=100)
    if expected == "FALLO":
        terminal = scenario.trace.events[-1]
        assert terminal["stage"] == "FALLO"
        assert terminal["seconds"] == 64.1
        assert scenario.control.fault["code"] == "stage_timeout"


@pytest.mark.parametrize("turns", [1, 3, 5])
def test_wrap_path_with_duplicate_bounce_and_out_of_sequence_signals(turns):
    scenario = Scenario(turns)
    scenario.step(0, "ESPERA", IR6=100, IR7=100)
    scenario.reach("GIRO")
    for turn in range(turns):
        time = 9 + turn * 0.5
        scenario.step(time, "SUJETAR_FILM" if turn + 1 == turns else "GIRO", IR7=100)
        assert scenario.control.vueltas == turn + 1
        if turn + 1 < turns:
            scenario.step(time, "GIRO", IR7=100)
            scenario.step(time + 0.0625, "GIRO")
            scenario.step(time + 0.125, "GIRO", IR7=100)
            assert scenario.control.vueltas == turn + 1
            scenario.step(time + 0.25, "GIRO")
    scenario.step(time + 0.25, "SUJETAR_FILM", IR6=100)
    scenario.step(time + 0.5, "CORTE")
    scenario.step(time + 2.5, "ESPERA_BAJADA")
    scenario.step(time + 3.5, "BAJADA")
    scenario.step(time + 4.5, "ESPERA_SALIDA", IR2=100)
    scenario.step(time + 5, "SALIDA")
    scenario.step(time + 6, "FINALIZADO", IR6=100)
    terminal_count = len(scenario.trace.events)
    scenario.step(time + 7, "FINALIZADO", IR1=100)
    assert len(scenario.trace.events) == terminal_count


@pytest.mark.parametrize("stage,time,signals,code,component", [
    ("CENTRADO", 0.5, {"bloqueado": "MB", "IR2": 100}, "actuator_blocked", "MB"),
    ("GIRO", 9, {"SP": 899, "IR7": 100}, "controller_error", "controller"),
    ("ESPERA_BAJADA", 12.5, {"IR2": 100}, "unexpected_sensor_state", "IR2"),
    ("ESPERA_SALIDA", 14, {"IR6": 100}, "controller_error", "controller"),
])
def test_fault_precedes_motion_or_pulse(stage, time, signals, code, component):
    scenario = Scenario()
    scenario.reach(stage)
    turns = scenario.control.vueltas
    scenario.step(time, "FALLO", **signals)
    fault = scenario.control.fault
    assert (fault["code"], fault["stage"], fault["component"]) == (code, stage, component)
    assert scenario.control.vueltas == turns


@pytest.mark.parametrize("decision,terminal", [("review", "REVISION"), ("reject", "RECHAZADO")])
def test_already_centered_box_with_inspection_hold(decision, terminal):
    scenario = Scenario()
    scenario.step(0, "CLASIFICAR", IR1=100, IR2=100)
    scenario.step(1, terminal, inspection=Inspection(decision, "fixture"))
    scenario.step(2, terminal, SP=1000)
