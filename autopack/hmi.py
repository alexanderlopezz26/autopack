"""Control de la HMI, lote CSV y webcam."""
import time
from uuid import uuid4
from collections import deque
from datetime import UTC, datetime
from dataclasses import asdict
from pathlib import Path

from autopack.controlador import Controlador
from autopack.objetos import crear_dispositivos
from autopack.registro import Registro
from autopack.vision import VisionSimulada, CamaraIA, CATEGORIAS
from autopack.quality import Inspection
from autopack.inventario import Inventario
from autopack.packml import StateDiagnosticsTracker, build_packml_diagnostics
from autopack.paths import APP_ROOT, get_data_root
from autopack.production_oee import (
    ProductionOEE,
    current_shift,
    default_batch_id,
    ideal_cycle_seconds,
    validate_batch_id,
    validate_shift,
)
from autopack.settings import resolve_vision_model_dir
from autopack.simulacion import SimulacionCSV, leer_cajas, leer_configuracion


class RegistroHMI(Registro):
    def __init__(self, ruta, consola=False):
        super().__init__(ruta, consola=consola)
        self.eventos = deque(maxlen=80)

    def guardar(self, control, muestra):
        for mensaje in control.eventos:
            self.eventos.append({"tiempo": round(control.tiempo, 2), "mensaje": mensaje})
        super().guardar(control, muestra)


class SistemaHMI:
    IRS = ("IR1", "IR2", "IR6", "IR7")
    COLORES = ("rojo", "azul", "verde", "sin_etiqueta", "desconocido")
    HEARTBEAT_TIMEOUT = 5.0

    def __init__(self, carpeta, reloj=time.monotonic, consola=False, fabrica_camara=CamaraIA, *,
                 data_root=None, confidence_threshold=0.80, active_profile="default",
                 default_vueltas=5, default_umbral=900):
        self.carpeta = Path(carpeta)
        self.data_root = Path(data_root) if data_root is not None else get_data_root()
        self.consola = consola
        self.fabrica_camara = fabrica_camara
        self.confidence_threshold = float(confidence_threshold)
        self.active_vision_profile = active_profile or "default"
        self.default_vueltas = int(default_vueltas)
        self.default_umbral = int(default_umbral)
        self.camara = None
        self.usar_ia = False
        self.esperando_retiro = False
        self.color_ciclo = None
        self.inventario = Inventario(self.carpeta / "inventario.csv")
        self.totales = self.inventario.resumen()
        self.oee_store = ProductionOEE(self.carpeta)
        self.state_tracker = StateDiagnosticsTracker()
        self.maintenance_mode = False
        self.batch_id = default_batch_id()
        self.shift = current_shift()
        self._cycle_recorded = False
        self._cycle_started_at = None
        self.reloj = reloj
        self.registro = None
        self.control = None
        self.activo = False
        self.emergencia = False
        self.propietario = None
        self.version = 0
        self.inicio = self.reloj()
        self.ultimo_contacto = self.inicio
        self.last_update = datetime.now(UTC)
        self.reiniciar()

    def set_production_context(self, *, batch_id=None, shift=None):
        if batch_id is not None:
            self.batch_id = validate_batch_id(batch_id)
        if shift is not None:
            self.shift = validate_shift(shift)
        return {"batch_id": self.batch_id, "shift": self.shift}

    def set_maintenance_mode(self, active: bool):
        if active and self.activo:
            raise ValueError("Detén el ciclo antes de activar el modo mantenimiento")
        self.maintenance_mode = bool(active)
        self.version += 1

    def _record_cycle_telemetry(self, outcome, *, fault_code=None, fault_component=None, stop_reason=None):
        if self._cycle_recorded or not getattr(self, "id_ciclo", None):
            return
        self._cycle_recorded = True
        recipe = self.simulacion.parametros if self.simulacion else None
        vueltas_obj = self.control.objetivo_vueltas if self.control else self.default_vueltas
        cycle_s = float(self.control.tiempo) if self.control else 0.0
        try:
            self.oee_store.record_cycle(
                cycle_id=self.id_ciclo,
                outcome=outcome,
                cycle_seconds=cycle_s,
                ideal_seconds=ideal_cycle_seconds(recipe, vueltas=vueltas_obj),
                batch_id=self.batch_id,
                shift=self.shift,
                mode="csv" if self.simulacion else "manual",
                source="webcam" if self.usar_ia else "simulated",
                label=self.etiqueta,
                category=self.control.categoria if self.control else "pendiente",
                fault_code=fault_code,
                fault_component=fault_component,
                stop_reason=stop_reason,
                started_at=self._cycle_started_at,
            )
        except OSError:
            pass

    def reiniciar(self):
        if self.activo:
            self.state_tracker.record_rejection(
                self.control.estado if self.control else "APAGADO",
                "reset",
                "Detén el sistema antes de restablecer",
                requested_target="APAGADO",
            )
            raise ValueError("Detén el sistema antes de restablecer")
        if self.registro:
            self.registro.cerrar()
        self.registro = None
        self.control = None
        self.sensores, self.actuadores = crear_dispositivos()
        self.sensores["SP"].umbral = self.default_umbral
        self.simulacion = None
        self.cajas_pendientes = None
        self.color_ciclo = None
        self.esperando_retiro = False
        self._cycle_recorded = False
        self._cycle_started_at = None
        self.valores = dict.fromkeys(self.IRS, False)
        self.presion = 0
        self.etiqueta = "rojo"
        self.emergencia = False
        self.propietario = None
        self.version += 1
        self.motivo = "Listo para iniciar un ciclo manual"
        for actuador in self.actuadores.values():
            actuador.detener()
        self.aplicar_lecturas()
        self.state_tracker.observe("APAGADO", self.reloj(), reason="reset")

    def aplicar_configuracion_manual(self, vueltas, umbral_presion):
        self.default_vueltas = int(vueltas)
        self.default_umbral = int(umbral_presion)
        if not self.activo:
            self.sensores["SP"].umbral = self.default_umbral
            if self.control is not None:
                self.control.objetivo_vueltas = self.default_vueltas
    def aplicar_lecturas(self):
        for nombre in self.IRS:
            self.sensores[nombre].actualizar(100 if self.valores[nombre] else 3000)
        self.sensores["SP"].actualizar(self.presion)

    def iniciar(self, cliente, ruta_csv=None, usar_ia=None, ruta_registro=None, *, ruta_cajas=None, parametros_override=None):
        if self.maintenance_mode:
            msg = "La celda está en modo MAINTENANCE; desactívalo antes de iniciar un ciclo"
            self.state_tracker.record_rejection(
                self.control.estado if self.control else "APAGADO", "start", msg, requested_target="ESPERA"
            )
            raise ValueError(msg)
        if self.activo or self.emergencia or self.control is not None:
            self.state_tracker.record_rejection(
                self.control.estado if self.control else "EMERGENCIA",
                "start",
                "Restablece el sistema antes de iniciar otro ciclo",
                requested_target="ESPERA",
            )
            raise ValueError("Restablece el sistema antes de iniciar otro ciclo")
        if not isinstance(cliente, str) or not 1 <= len(cliente) <= 100:
            raise ValueError("Identificador de pantalla inválido")
        # Reviso el CSV completo antes de arrancar.
        if parametros_override is not None:
            parametros = dict(parametros_override)
        else:
            parametros = leer_configuracion(ruta_csv) if ruta_csv else None
        elegida = bool(parametros["usar_ia"]) if parametros else self.usar_ia
        if usar_ia is not None:
            if type(usar_ia) is not bool:
                raise ValueError("La opción IA debe ser verdadera o falsa")
            elegida = usar_ia
        cajas = leer_cajas(ruta_cajas) if parametros and ruta_cajas and not elegida else None
        if elegida != self.usar_ia:
            self.configurar_ia(elegida)
        if self.usar_ia:
            self.camara.reset_history()
        self.color_ciclo = None
        self.esperando_retiro = False
        self._cycle_recorded = False
        self._cycle_started_at = datetime.now(UTC).isoformat()
        self.id_ciclo = uuid4().hex
        self.propietario = cliente
        self.inicio = self.ultimo_contacto = self.reloj()
        nombre = datetime.now().strftime("hmi_%Y%m%d_%H%M%S_%f.csv")
        self.registro = RegistroHMI(ruta_registro or self.carpeta / nombre, self.consola)
        self.control = Controlador(self.sensores, self.actuadores, VisionSimulada(), self.registro)
        self.control.objetivo_vueltas = self.default_vueltas
        self.sensores["SP"].umbral = self.default_umbral
        if parametros:
            self.simulacion = SimulacionCSV(parametros)
            self.simulacion.configurar(self.control)
            self.control.eventos.append(f"Configuración CSV cargada: {parametros}")
        if cajas is not None:
            self.cajas_pendientes = deque(cajas)
            self.etiqueta = self.cajas_pendientes.popleft()
        self.activo = True
        self.version += 1
        self.avanzar()

    def entradas(self, datos):
        if self.simulacion:
            raise ValueError("El modo CSV controla los sensores automáticamente")
        if datos.get("version") != self.version:
            raise ValueError("La pantalla debe actualizarse antes de enviar entradas")
        if self.propietario and datos.get("cliente") != self.propietario:
            raise ValueError("El ciclo está controlado desde otra pestaña")
        now = self.reloj()
        if self.expire_heartbeat(now):
            return
        ir = datos.get("ir")
        presion = datos.get("presion")
        etiqueta = datos.get("etiqueta")
        if not isinstance(ir, dict) or set(ir) != set(self.IRS) or any(type(v) is not bool for v in ir.values()):
            raise ValueError("Los cuatro infrarrojos deben tener valores verdadero o falso")
        if type(presion) is not int or not 0 <= presion <= 4095:
            raise ValueError("SP debe ser un entero entre 0 y 4095")
        if etiqueta not in self.COLORES:
            raise ValueError("Etiqueta no válida")
        if self.emergencia:
            return
        if self.control and not self.activo:
            # Permito soltar el botón aunque el ciclo ya terminó.
            self.valores = {nombre: self.valores[nombre] and ir[nombre] for nombre in self.IRS}
            self.aplicar_lecturas()
            return
        self.valores = ir.copy()
        self.presion = presion
        # El color se selecciona antes de iniciar.
        if not self.usar_ia and not self.activo:
            self.etiqueta = etiqueta
        self.ultimo_contacto = now
        self.aplicar_lecturas()
        # Leo aquí también para no perder pulsaciones rápidas.
        if self.activo:
            self.avanzar()

    def configurar_ia(self, activar):
        if self.activo:
            raise ValueError("Detén el sistema antes de cambiar la visión")
        if type(activar) is not bool:
            raise ValueError("La opción IA debe ser verdadera o falsa")
        if self.camara:
            self.camara.cerrar()
            self.camara = None
        self.usar_ia = False
        if activar:
            modelo, use_active = resolve_vision_model_dir(
                self.data_root, self.active_vision_profile, app_root=APP_ROOT
            )
            if self.fabrica_camara is CamaraIA:
                self.camara = CamaraIA(
                    modelo,
                    confidence_threshold=self.confidence_threshold,
                    use_active=use_active,
                )
            else:
                self.camara = self.fabrica_camara(modelo)
            self.usar_ia = True

    def nueva_caja(self, tiempo):
        # Reinicio el control por caja y conservo los envíos registrados.
        self.control = Controlador(self.sensores, self.actuadores, VisionSimulada(), self.registro)
        self.control.objetivo_vueltas = self.simulacion.parametros["vueltas"] if self.simulacion else self.default_vueltas
        self.sensores["SP"].umbral = self.simulacion.parametros["umbral_presion"] if self.simulacion else self.default_umbral
        self.control.inicio_etapa = tiempo
        self.control.tiempo = tiempo
        self.id_ciclo = uuid4().hex
        self._cycle_recorded = False
        self._cycle_started_at = datetime.now(UTC).isoformat()
        self.valores = dict.fromkeys(self.IRS, False)
        self.presion = 0
        if self.simulacion:
            self.simulacion = SimulacionCSV(self.simulacion.parametros)
            self.simulacion.configurar(self.control)
        self.aplicar_lecturas()

    def contacto(self, datos):
        if datos.get("cliente") != self.propietario or datos.get("version") != self.version:
            raise ValueError("La pantalla no controla este ciclo")
        now = self.reloj()
        if not self.expire_heartbeat(now):
            self.ultimo_contacto = now

    def expire_heartbeat(self, now):
        if self.activo and now - self.ultimo_contacto > self.HEARTBEAT_TIMEOUT:
            self.parar("Se perdió la comunicación con la pantalla")
            return True
        return False

    def avanzar(self):
        # Actualizo el ciclo con las entradas de la pantalla.
        self.last_update = datetime.now(UTC)
        if not self.activo:
            return
        ahora = self.reloj()
        # Doy margen a las pausas del navegador antes de pedir paro.
        if self.expire_heartbeat(ahora):
            return
        tiempo = round(ahora - self.inicio, 4)
        if self.usar_ia:
            vista = self.camara.estado()
            frame_timeout = 3 if vista["lista"] else 30
            if vista["error"] or time.monotonic() - vista["instante"] > frame_timeout:
                self.parar(vista["error"] or "Se perdió la imagen de la webcam")
                return
            if self.color_ciclo is None:
                self.control.tiempo = tiempo
                # Espero a que retiren la caja antes de aceptar otra.
                if self.esperando_retiro:
                    if vista["estable"] == "nada" and vista["instante"] > self.fin_ciclo_vision:
                        self.esperando_retiro = False
                    return
                if vista["estable"] not in CATEGORIAS:
                    return
                if self.control.estado == "FINALIZADO":
                    self.nueva_caja(tiempo)
                self.color_ciclo = vista["estable"]
                self.etiqueta = self.color_ciclo
                self.control.inicio_etapa = tiempo
                self.control.eventos.append(f"Webcam: caja aceptada como {self.color_ciclo}")
        if self.simulacion:
            self.valores, self.presion = self.simulacion.leer(self.control, tiempo)
            self.aplicar_lecturas()
        if self.usar_ia and self.control.estado == "ESPERA":
            self.valores["IR1"] = True
            self.valores["IR2"] = False
            self.aplicar_lecturas()
        muestra = {nombre: sensor.leer() for nombre, sensor in self.sensores.items()}
        muestra.update(tiempo=round(ahora-self.inicio, 4), etiqueta_demo=self.etiqueta,
                       imagen="", bloqueado="", emergencia="0")
        if self.usar_ia and self.color_ciclo is not None and vista.get("inspection"):
            muestra["inspection"] = Inspection(**vista["inspection"])
        try:
            self.control.actualizar(muestra)
        except OSError:
            self.parar("No se pudo guardar la traza del ciclo")
            return
        if self.control.estado == "FINALIZADO":
            self._record_cycle_telemetry("FINALIZADO")
            try:
                self.inventario.guardar(self.id_ciclo, self.etiqueta, self.control.categoria,
                                        "webcam" if self.usar_ia else "simulada")
                self.totales = self.inventario.resumen()
            except (OSError, ValueError) as error:
                self.parar(f"No se pudo guardar el inventario: {error}")
                return
            self.motivo = "Caja terminada y guardada en inventario"
            self.activo = self.usar_ia
            if self.usar_ia:
                self.color_ciclo = None
                self.esperando_retiro = True
                self.fin_ciclo_vision = time.monotonic()
                self.camara.reset_history()
                self.valores = dict.fromkeys(self.IRS, False)
                self.presion = 0
                self.aplicar_lecturas()
            elif self.cajas_pendientes:
                self.nueva_caja(tiempo)
                self.etiqueta = self.cajas_pendientes.popleft()
                self.activo = True
            elif self.cajas_pendientes is not None:
                self.motivo = "Lote CSV terminado. Pulsa Restablecer para iniciar otro lote."
        elif self.control.estado in ("RECHAZADO", "REVISION"):
            reason = self.control.inspection.reason if self.control.inspection else self.control.estado.lower()
            self._record_cycle_telemetry(
                self.control.estado,
                fault_code=reason,
                fault_component="vision",
                stop_reason=reason,
            )
            self.activo = False
            self.motivo = reason
        elif self.control.estado == "FALLO":
            fault = self.control.fault or {}
            self._record_cycle_telemetry(
                "FALLO",
                fault_code=fault.get("code", "controller_error"),
                fault_component=fault.get("component", "controller"),
                stop_reason=fault.get("condition") or (self.registro.eventos[-1]["mensaje"] if self.registro.eventos else "FALLO"),
            )
            self.activo = False
            self.motivo = self.registro.eventos[-1]["mensaje"]
        self.state_tracker.observe(self.control.estado, ahora, reason="runtime_tick")

    def parar(self, motivo="Paro de emergencia solicitado desde HMI"):
        if self.emergencia:
            return
        self.emergencia = True
        self.activo = False
        self.version += 1
        self.motivo = motivo
        self.valores = dict.fromkeys(self.IRS, False)
        self.aplicar_lecturas()
        for actuador in self.actuadores.values():
            actuador.detener()
        if self.control and self.control.estado not in self.control.TERMINAL_STATES:
            self.control.tiempo = round(self.reloj()-self.inicio, 4)
            self.control.fallar(motivo, code="emergency_stop", component="controller")
            self._record_cycle_telemetry(
                "EMERGENCIA",
                fault_code="emergency_stop",
                fault_component="controller",
                stop_reason=motivo,
            )
            try:
                self.registro.guardar(self.control, self.control.ultima_muestra)
            except OSError:
                self.motivo += "; el registro de paro no se pudo escribir"
        self.state_tracker.observe("EMERGENCIA", self.reloj(), reason=motivo)

    def estado(self):
        etapa = self.control.estado if self.control else "APAGADO"
        if self.activo and self.usar_ia and self.color_ciclo is None:
            etapa = "ESPERA_RETIRO" if self.esperando_retiro else "ESPERA_VISION"
        if self.emergencia:
            etapa = "EMERGENCIA"
        time_in_state = (
            max(0.0, self.control.tiempo - self.control.inicio_etapa)
            if self.control
            else 0.0
        )
        packml = build_packml_diagnostics(
            stage=etapa,
            runtime_mode="csv" if self.simulacion else "manual",
            activo=self.activo,
            emergencia=self.emergencia,
            time_in_state_s=time_in_state,
            cycle_seconds=self.control.tiempo if self.control else 0.0,
            vueltas=self.control.vueltas if self.control else 0,
            objetivo_vueltas=self.control.objetivo_vueltas if self.control else self.default_vueltas,
            fault=self.control.fault if self.control else None,
            motivo=self.motivo,
            maintenance_active=self.maintenance_mode,
            tracker=self.state_tracker,
        )
        return {
            "ia": self.usar_ia, "camara": self.camara.estado() if self.camara else None,
            "inventario": self.totales,
            "etapa": etapa, "activo": self.activo, "emergencia": self.emergencia,
            "maintenance_mode": self.maintenance_mode,
            "batch_id": self.batch_id, "shift": self.shift,
            "packml": packml,
            "version": self.version, "propietario": self.propietario,
            "tiempo": round(self.control.tiempo, 1) if self.control else 0,
            "vueltas": self.control.vueltas if self.control else 0,
            "objetivo": self.control.objetivo_vueltas if self.control else self.default_vueltas,
            "umbral": self.sensores["SP"].umbral,
            "modo": "csv" if self.simulacion else "manual",
            "parametros": self.simulacion.parametros if self.simulacion else None,
            "categoria": self.control.categoria if self.control else "pendiente",
            "inspection": asdict(self.control.inspection) if self.control and self.control.inspection else None,
            "etiqueta": self.etiqueta, "motivo": self.motivo,
            "sensores": {nombre: {"valor": sensor.leer(),
                         "detecta": sensor.sujeta() if nombre == "SP" else sensor.detecta()}
                         for nombre, sensor in self.sensores.items()},
            "actuadores": {nombre: {"estado": actuador.estado} for nombre, actuador in self.actuadores.items()},
            "servo": self.actuadores["S1"].angulo, "stepper": self.actuadores["ST"].posicion,
            "eventos": list(self.registro.eventos) if self.registro else [],
            "registro": Path(self.registro.archivo.name).name if self.registro else None,
        }

    def cerrar(self):
        if self.camara:
            self.camara.cerrar()
        if self.activo:
            self.parar("Servidor HMI detenido")
        if self.registro:
            self.registro.cerrar()
