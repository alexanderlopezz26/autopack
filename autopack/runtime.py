"""Read-only projection of the current simulated runtime."""

import json
from urllib.request import urlopen

from autopack.packml import map_state


def runtime_snapshot(system):
    control = system.control
    state_view = system.estado()
    stage = state_view["etapa"]
    packml = map_state(stage)
    return {
        "MachineState": stage,
        "PackMLState": packml["packml_state"],
        "ExecutionSource": "simulated",
        "EntrySensor": system.sensores["IR1"].detecta(),
        "GripADC": system.sensores["SP"].leer(),
        "CompletedBoxes": system.totales["total"],
        "CycleId": system.id_ciclo if control else "",
        "ActiveFault": system.motivo if system.emergencia or (
            control and control.estado == "FALLO") else "",
        "SensorsJSON": json.dumps(state_view["sensores"], ensure_ascii=False),
        "ActuatorsJSON": json.dumps(state_view["actuadores"], ensure_ascii=False),
        "UpdatedAt": system.last_update.isoformat(),
    }


def read_runtime(port):
    with urlopen(f"http://127.0.0.1:{port}/api/runtime", timeout=1) as response:
        return json.load(response)
