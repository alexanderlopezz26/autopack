"""Run a bounded synthetic sequence without accessing live state or storage."""

import json

from autopack.controlador import Controlador
from autopack.diagnostics import DiagnosticTrace
from autopack.objetos import crear_dispositivos
from autopack.vision import VisionSimulada


MAX_BYTES = 32 * 1024
MAX_SAMPLES = 128
MAX_MS = 900_000
SIGNALS = {"IR1", "IR2", "IR6", "IR7", "SP"}
ACTUATORS = {"MB", "AL", "ME", "ST", "S1", "HN"}


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("El escenario contiene campos duplicados.")
    return fields


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise ValueError("Se requiere un escenario JSON válido en UTF-8.") from None


def validate(data):
    if (not isinstance(data, dict) or set(data) != {"version", "samples"}
            or type(data["version"]) is not int or data["version"] != 1):
        raise ValueError("Se requiere la versión 1 y una lista de muestras.")
    samples = data["samples"]
    if not isinstance(samples, list) or not 1 <= len(samples) <= MAX_SAMPLES:
        raise ValueError(f"El escenario requiere de 1 a {MAX_SAMPLES} muestras.")
    previous = -1
    for index, sample in enumerate(samples, 1):
        prefix = f"Muestra {index}"
        required = SIGNALS | {"ms"}
        if not isinstance(sample, dict) or not required <= sample.keys() <= required | {"blocked", "emergency"}:
            raise ValueError(f"{prefix}: campos faltantes o desconocidos.")
        ms = sample["ms"]
        if type(ms) is not int or not previous < ms <= MAX_MS:
            raise ValueError(f"{prefix}: ms debe ser un entero creciente entre 0 y {MAX_MS}.")
        if any(type(sample[key]) is not int or not 0 <= sample[key] <= 4095 for key in SIGNALS):
            raise ValueError(f"{prefix}: las lecturas ADC deben ser enteros de 0 a 4095.")
        blocked = sample.get("blocked", "")
        if not isinstance(blocked, str) or (blocked and blocked not in ACTUATORS):
            raise ValueError(f"{prefix}: actuador bloqueado desconocido.")
        if type(sample.get("emergency", False)) is not bool:
            raise ValueError(f"{prefix}: emergency debe ser booleano.")
        previous = ms
    return samples


def run(data):
    samples = validate(data)
    trace = DiagnosticTrace(capture_samples=True)
    controller = Controlador(*crear_dispositivos(), VisionSimulada(), trace)
    for sample in samples:
        inputs = {key: sample[key] for key in SIGNALS}
        controller.actualizar(inputs | {
            "tiempo": sample["ms"] / 1000, "etiqueta_demo": "rojo",
            "bloqueado": sample.get("blocked", ""), "emergencia": "1" if sample.get("emergency") else "0",
        })
        if controller.estado in controller.TERMINAL_STATES:
            break
    alarm = controller.fault
    if alarm:
        alarm = alarm | {"severity": "high"}
    return {
        "scenario": "custom", "outcome": controller.estado, "seconds": controller.tiempo,
        "outcome_terminal": controller.estado in controller.TERMINAL_STATES,
        "ignored_samples": len(samples) - len(trace.events),
        "recipe": {"vueltas": controller.objetivo_vueltas, "umbral_presion": controller.sensores["SP"].umbral},
        "alarm": alarm, "events": trace.events,
    }
