"""Read-only projection of the current simulated runtime."""

import json
from urllib.request import urlopen


def runtime_snapshot(system):
    control = system.control
    stage = system.estado()["etapa"]
    return {
        "MachineState": stage,
        "EntrySensor": system.sensores["IR1"].detecta(),
        "GripADC": system.sensores["SP"].leer(),
        "CompletedBoxes": system.totales["total"],
        "CycleId": system.id_ciclo if control else "",
        "ActiveFault": system.motivo if system.emergencia or (
            control and control.estado == "FALLO") else "",
        "UpdatedAt": system.last_update.isoformat(),
    }


def read_runtime(port):
    with urlopen(f"http://127.0.0.1:{port}/api/runtime", timeout=1) as response:
        return json.load(response)
