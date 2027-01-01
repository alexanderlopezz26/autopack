"""Documented I/O interface, controller simulation harness, and physical-control safety gate.

Simulated mode is always the default. Enabling physical control requires an
explicit environment gate, local-only access, independent pre-flight checks,
and explicit acknowledgment that machine safety functions remain in external
hardwired safety hardware — never inside the web application.
"""

from __future__ import annotations

import os
from typing import Any

from autopack.controlador import Controlador
from autopack.objetos import crear_dispositivos
from autopack.packml import map_state
from autopack.vision import VisionSimulada

SAFETY_BOUNDARY_NOTICE = (
    "Las funciones de seguridad de máquina (paro de emergencia cableado, relés de "
    "seguridad, cortinas ópticas y protecciones térmicas) pertenecen estrictamente "
    "al hardware de seguridad independiente y NUNCA se ejecutan en la aplicación web."
)

CONTROLLER_MODES: dict[str, dict[str, Any]] = {
    "simulated": {
        "id": "simulated",
        "label_es": "Controlador simulado (predeterminado)",
        "label_en": "Simulated controller (default)",
        "validation_level": "simulated",
        "default": True,
        "physical_outputs": False,
    },
    "external_plc": {
        "id": "external_plc",
        "label_es": "PLC externo compatible (contrato I/O)",
        "label_en": "Compatible external PLC (I/O contract)",
        "validation_level": "external_controller",
        "default": False,
        "physical_outputs": False,
    },
    "opcua_mirror": {
        "id": "opcua_mirror",
        "label_es": "Señales OPC UA (espejo solo lectura)",
        "label_en": "OPC UA signals (read-only mirror)",
        "validation_level": "external_controller",
        "default": False,
        "physical_outputs": False,
    },
    "mqtt_gateway": {
        "id": "mqtt_gateway",
        "label_es": "Eventos MQTT (gateway y banco)",
        "label_en": "MQTT events (gateway and bench)",
        "validation_level": "external_controller",
        "default": False,
        "physical_outputs": False,
    },
    "esp32_bench": {
        "id": "esp32_bench",
        "label_es": "Hardware de referencia ESP32 (banco de pruebas)",
        "label_en": "ESP32 reference hardware (test bench)",
        "validation_level": "physical_bench_reference",
        "default": False,
        "physical_outputs": True,
    },
}

IO_SIGNALS: tuple[dict[str, Any], ...] = (
    {
        "id": "IR1",
        "direction": "input",
        "signal_type": "AI/DI",
        "data_type": "UInt16 (0..4095) / Bool (<400)",
        "esp32_gpio": "GPIO33",
        "plc_tag": "%I0.0 / %IW64",
        "opcua_node": "EntrySensor",
        "mqtt_field": "state.EntrySensor",
        "active_logic": "ACTIVE_LOW (ADC < 400)",
        "fail_safe": "FREE (3000 ADC)",
        "description": "Entry presence sensor before centering conveyor",
    },
    {
        "id": "IR2",
        "direction": "input",
        "signal_type": "AI/DI",
        "data_type": "UInt16 (0..4095) / Bool (<400)",
        "esp32_gpio": "GPIO32",
        "plc_tag": "%I0.1 / %IW66",
        "opcua_node": "SensorsJSON.IR2",
        "mqtt_field": "state.Sensors.IR2",
        "active_logic": "ACTIVE_LOW (ADC < 400)",
        "fail_safe": "FREE (3000 ADC)",
        "description": "Centering and descent confirmation sensor",
    },
    {
        "id": "IR7",
        "direction": "input",
        "signal_type": "AI/DI",
        "data_type": "UInt16 (0..4095) / Bool (<400)",
        "esp32_gpio": "GPIO36 (VP)",
        "plc_tag": "%I0.2 / %IW68",
        "opcua_node": "SensorsJSON.IR7",
        "mqtt_field": "state.Sensors.IR7",
        "active_logic": "RISING_EDGE_DEBOUNCED (>=200 ms)",
        "fail_safe": "FREE (3000 ADC)",
        "description": "Turntable wrap revolution counter sensor",
    },
    {
        "id": "IR6",
        "direction": "input",
        "signal_type": "AI/DI",
        "data_type": "UInt16 (0..4095) / Bool (<400)",
        "esp32_gpio": "GPIO34",
        "plc_tag": "%I0.3 / %IW70",
        "opcua_node": "SensorsJSON.IR6",
        "mqtt_field": "state.Sensors.IR6",
        "active_logic": "ACTIVE_LOW (ADC < 400)",
        "fail_safe": "FREE (3000 ADC)",
        "description": "Exit presence confirmation sensor",
    },
    {
        "id": "SP",
        "direction": "input",
        "signal_type": "AI",
        "data_type": "UInt16 (0..4095 ADC)",
        "esp32_gpio": "GPIO39 (VN)",
        "plc_tag": "%IW72",
        "opcua_node": "GripADC",
        "mqtt_field": "telemetry.sp_adc",
        "active_logic": "CLAMPED when ADC >= umbral_presion",
        "fail_safe": "0 ADC (unclamped)",
        "description": "Top clamping pressure sensor (ADC counts)",
    },
    {
        "id": "ESTOP",
        "direction": "input",
        "signal_type": "DI_SAFETY",
        "data_type": "Bool (external hardwired NC)",
        "esp32_gpio": "External safety relay (not web-controlled)",
        "plc_tag": "%I1.0 (Safety Relay Aux)",
        "opcua_node": "ActiveFault",
        "mqtt_field": "state.ActiveFault",
        "active_logic": "FAIL_SAFE_OPEN (hardwired)",
        "fail_safe": "DE_ENERGIZED",
        "description": "External emergency stop status feedback (safety lives in hardware)",
    },
    {
        "id": "MB",
        "direction": "output",
        "signal_type": "DO",
        "data_type": "Enum (DETENIDO | ENCENDIDO)",
        "esp32_gpio": "GPIO13 (Relay active LOW)",
        "plc_tag": "%Q0.0",
        "opcua_node": "ActuatorsJSON.MB",
        "mqtt_field": "state.Actuators.MB",
        "active_logic": "RELAY_ACTIVE_LOW",
        "fail_safe": "DETENIDO (HIGH)",
        "description": "Main conveyor belt drive motor",
    },
    {
        "id": "ME",
        "direction": "output",
        "signal_type": "DO",
        "data_type": "Enum (DETENIDO | ENCENDIDO)",
        "esp32_gpio": "GPIO25/GPIO26 (L298N)",
        "plc_tag": "%Q0.1",
        "opcua_node": "ActuatorsJSON.ME",
        "mqtt_field": "state.Actuators.ME",
        "active_logic": "H_BRIDGE_FWD",
        "fail_safe": "DETENIDO (OFF)",
        "description": "Turntable stretch-wrap drive motor",
    },
    {
        "id": "AL",
        "direction": "output",
        "signal_type": "DO_2BIT",
        "data_type": "Enum (DETENIDO | EXTENDIENDO | RETRAYENDO)",
        "esp32_gpio": "GPIO16/GPIO17 (H-Bridge)",
        "plc_tag": "%Q0.2 / %Q0.3",
        "opcua_node": "ActuatorsJSON.AL",
        "mqtt_field": "state.Actuators.AL",
        "active_logic": "H_BRIDGE_EXTEND_RETRACT",
        "fail_safe": "DETENIDO (OFF)",
        "description": "Linear lift/clamping actuator",
    },
    {
        "id": "HN",
        "direction": "output",
        "signal_type": "DO_THERMAL",
        "data_type": "Enum (DETENIDO | CALENTANDO)",
        "esp32_gpio": "GPIO14 (Thermal relay)",
        "plc_tag": "%Q0.4",
        "opcua_node": "ActuatorsJSON.HN",
        "mqtt_field": "state.Actuators.HN",
        "active_logic": "ACTIVE_HIGH (2.0 s dwell max)",
        "fail_safe": "DETENIDO (OFF)",
        "description": "Nichrome hot-wire film cutter (interlocked against ME/MB)",
    },
    {
        "id": "S1",
        "direction": "output",
        "signal_type": "PWM",
        "data_type": "UInt8 angle (0° open | 47° closed)",
        "esp32_gpio": "GPIO27 (PWM 50 Hz)",
        "plc_tag": "%QW80",
        "opcua_node": "ActuatorsJSON.S1",
        "mqtt_field": "state.Actuators.S1",
        "active_logic": "0=ABIERTO, 47=CERRADO",
        "fail_safe": "RETENIDO (hold position)",
        "description": "Film clamp servo actuator",
    },
    {
        "id": "ST",
        "direction": "output",
        "signal_type": "STEPPER",
        "data_type": "UInt16 steps (0 home | 512 extended)",
        "esp32_gpio": "GPIO23,21,22,19 (ULN2003 28BYJ-48)",
        "plc_tag": "%QW82",
        "opcua_node": "ActuatorsJSON.ST",
        "mqtt_field": "state.Actuators.ST",
        "active_logic": "4_PHASE_UNIPOLAR",
        "fail_safe": "DETENIDO (coils off)",
        "description": "Film delivery arm stepper motor",
    },
)


def validate_physical_control_request(
    *,
    access: str,
    operator_confirmed: bool,
    hardware_safety_acknowledged: bool,
    has_active_fault: bool,
    heartbeat_valid: bool,
    env_flag: str | None = None,
) -> dict[str, Any]:
    """Independent safety gate required before any physical control output can be enabled."""
    flag = os.getenv("AUTOPACK_ALLOW_PHYSICAL_CONTROL", "0") if env_flag is None else env_flag
    checks = {
        "env_explicit_enable": flag == "1",
        "local_host_only": access == "local",
        "operator_confirmed": bool(operator_confirmed),
        "hardware_safety_acknowledged": bool(hardware_safety_acknowledged),
        "no_active_fault": not bool(has_active_fault),
        "heartbeat_valid": bool(heartbeat_valid),
    }
    reasons: list[str] = []
    if not checks["env_explicit_enable"]:
        reasons.append("Requiere habilitación explícita del entorno (AUTOPACK_ALLOW_PHYSICAL_CONTROL=1).")
    if not checks["local_host_only"]:
        reasons.append("El control físico está prohibido desde sesiones remotas o web.")
    if not checks["operator_confirmed"]:
        reasons.append("Requiere confirmación explícita del operador local.")
    if not checks["hardware_safety_acknowledged"]:
        reasons.append("Requiere confirmar que la seguridad de máquina reside en hardware independiente.")
    if not checks["no_active_fault"]:
        reasons.append("No se puede habilitar control físico mientras existe un fallo o paro activo.")
    if not checks["heartbeat_valid"]:
        reasons.append("El watchdog/heartbeat de supervisión no está vigente.")

    return {
        "allowed": all(checks.values()),
        "checks": checks,
        "reasons": reasons,
        "safety_boundary": SAFETY_BOUNDARY_NOTICE,
    }


def io_contract_document(*, active_mode: str = "simulated", physical_enabled: bool = False) -> dict[str, Any]:
    """Return the complete documented I/O contract and active controller mode."""
    return {
        "contract_version": "1.0",
        "default_mode": "simulated",
        "active_mode": active_mode if active_mode in CONTROLLER_MODES else "simulated",
        "physical_control_enabled": bool(physical_enabled),
        "safety_boundary": SAFETY_BOUNDARY_NOTICE,
        "modes": list(CONTROLLER_MODES.values()),
        "signals": list(IO_SIGNALS),
    }


class _MemoryTrace:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def guardar(self, control, muestra) -> None:
        self.records.append({
            "tiempo": control.tiempo,
            "estado": control.estado,
            "eventos": list(control.eventos),
        })
        control.eventos.clear()


class ExternalPlcTestHarness:
    """Deterministic I/O test harness for external PLC / controller signal verification.

    Accepts standardized I/O frames (PLC-style booleans or raw 0..4095 ADC counts)
    and evaluates them against the shared Controlador without affecting the live HMI.
    """

    def __init__(self, *, objetivo_vueltas: int = 5, umbral_presion: int = 900, source: str = "external_plc") -> None:
        self.sensors, self.actuators = crear_dispositivos()
        self.sensors["SP"].umbral = int(umbral_presion)
        self.trace = _MemoryTrace()
        self.controller = Controlador(self.sensors, self.actuators, VisionSimulada(), self.trace)
        self.controller.objetivo_vueltas = int(objetivo_vueltas)
        self.source = source

    @staticmethod
    def _coerce_ir(value: Any) -> int:
        if isinstance(value, bool):
            return 100 if value else 3000
        if isinstance(value, int) and 0 <= value <= 4095:
            return value
        raise ValueError(f"Señal IR inválida: {value!r}")

    def step(self, io_frame: dict[str, Any]) -> dict[str, Any]:
        """Apply one external I/O input frame and return the resulting actuator & PackML image."""
        tiempo = float(io_frame["tiempo"])
        sp = int(io_frame.get("SP", 0))
        if not 0 <= sp <= 4095:
            raise ValueError("SP debe estar entre 0 y 4095 ADC")
        sample = {
            "tiempo": tiempo,
            "IR1": self._coerce_ir(io_frame.get("IR1", False)),
            "IR2": self._coerce_ir(io_frame.get("IR2", False)),
            "IR6": self._coerce_ir(io_frame.get("IR6", False)),
            "IR7": self._coerce_ir(io_frame.get("IR7", False)),
            "SP": sp,
            "etiqueta_demo": str(io_frame.get("etiqueta_demo", "rojo")),
            "imagen": "",
            "bloqueado": str(io_frame.get("bloqueado", "")),
            "emergencia": "1" if io_frame.get("emergencia") in (True, 1, "1") else "0",
        }
        if "inspection" in io_frame:
            sample["inspection"] = io_frame["inspection"]
        self.controller.actualizar(sample)
        return {
            "source": self.source,
            "tiempo": self.controller.tiempo,
            "stage": self.controller.estado,
            "packml_state": map_state(self.controller.estado)["packml_state"],
            "vueltas": self.controller.vueltas,
            "categoria": self.controller.categoria,
            "fault": self.controller.fault,
            "inputs": {k: s.leer() for k, s in self.sensors.items()},
            "outputs": {
                **{k: a.estado for k, a in self.actuators.items()},
                "S1_deg": self.actuators["S1"].angulo,
                "ST_steps": self.actuators["ST"].posicion,
            },
        }


DEFAULT_PLC_TEST_FRAMES: tuple[dict[str, Any], ...] = (
    {"tiempo": 0.0, "IR1": False, "IR2": False, "IR6": False, "IR7": False, "SP": 0, "etiqueta_demo": "azul"},
    {"tiempo": 0.5, "IR1": True, "IR2": False, "IR6": False, "IR7": False, "SP": 0, "etiqueta_demo": "azul"},
    {"tiempo": 1.2, "IR1": False, "IR2": True, "IR6": False, "IR7": False, "SP": 0, "etiqueta_demo": "azul"},
    {"tiempo": 1.3, "IR1": False, "IR2": True, "IR6": False, "IR7": False, "SP": 0, "etiqueta_demo": "azul"},
    {"tiempo": 2.0, "IR1": False, "IR2": False, "IR6": False, "IR7": False, "SP": 950, "etiqueta_demo": "azul"},
)


def run_plc_io_sequence(
    frames: list[dict[str, Any]] | None = None,
    *,
    objetivo_vueltas: int = 5,
    umbral_presion: int = 900,
) -> dict[str, Any]:
    """Run a deterministic sequence of external PLC I/O frames through ExternalPlcTestHarness."""
    selected = list(DEFAULT_PLC_TEST_FRAMES) if frames is None else list(frames)
    if not 1 <= len(selected) <= 100:
        raise ValueError("La secuencia PLC debe contener entre 1 y 100 tramas I/O.")
    harness = ExternalPlcTestHarness(
        objetivo_vueltas=objetivo_vueltas,
        umbral_presion=umbral_presion,
        source="external_plc_contract_test",
    )
    results = [harness.step(frame) for frame in selected]
    return {
        "validation_level": "external_controller_contract_test",
        "physical_outputs_energized": False,
        "frame_count": len(results),
        "final_stage": results[-1]["stage"],
        "final_packml_state": results[-1]["packml_state"],
        "steps": results,
    }


def probe_opcua_mirror(endpoint: str = "opc.tcp://127.0.0.1:4840/autopack/", *, timeout: float = 1.5) -> dict[str, Any]:
    """Probe a loopback-only local OPC UA mirror and return verified snapshot or honest offline status."""
    import asyncio
    import json
    from urllib.parse import urlsplit

    parsed = urlsplit(endpoint)
    if parsed.scheme != "opc.tcp" or parsed.hostname != "127.0.0.1":
        raise ValueError("Por seguridad solo se permite sondear el espejo OPC UA local en 127.0.0.1.")

    async def _read():
        from asyncua import Client, ua
        from autopack.ot import NAMESPACE

        async with Client(endpoint, timeout=timeout) as client:
            index = await client.get_namespace_index(NAMESPACE)
            raw_snapshot = await client.get_node(ua.NodeId("Snapshot", index)).read_value()
            fresh = await client.get_node(ua.NodeId("Fresh", index)).read_value()
            return json.loads(raw_snapshot), bool(fresh)

    try:
        snapshot, fresh = asyncio.run(_read())
        return {
            "reachable": True,
            "status": "verified_live_opcua" if fresh else "connected_stale",
            "endpoint": endpoint,
            "fresh": fresh,
            "snapshot": snapshot,
        }
    except Exception as exc:
        return {
            "reachable": False,
            "status": "not_running",
            "endpoint": endpoint,
            "fresh": False,
            "snapshot": None,
            "detail": f"Espejo OPC UA local no activo en {endpoint} ({type(exc).__name__}). Inicia 'python -m autopack.ot serve' para probarlo en vivo.",
        }
