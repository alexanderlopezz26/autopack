from autopack.vision import CATEGORIAS
from autopack.actuadores import ActuatorBlocked


class Controlador:
    TERMINAL_STATES = {"FINALIZADO", "FALLO", "RECHAZADO", "REVISION"}
    LIMITES = {"ESPERA": 60, "CENTRADO": 60, "PRESION": 90, "GIRO": 600, "BAJADA": 60, "SALIDA": 60}
    WAITING_FOR = {"ESPERA": "IR1", "CENTRADO": "IR2", "PRESION": "SP",
                   "GIRO": "IR7", "BAJADA": "IR2", "SALIDA": "IR6"}

    def __init__(self, sensores, actuadores, vision, registro):
        self.sensores = sensores
        self.actuadores = actuadores
        self.vision = vision
        self.registro = registro
        self.estado = "ESPERA"
        self.tiempo = 0.0
        self.inicio_etapa = 0.0
        self.vueltas = 0
        self.objetivo_vueltas = 5
        self.categoria = "pendiente"
        self.inspection = None
        self.fault = None
        self.ir7_anterior = False
        self.ultimo_pulso = -1.0
        self.eventos = ["Sistema listo; S1 cerrado a 47 grados"]
        self.ultima_muestra = {}
        self.actuadores["S1"].mover(47)

    def cambiar(self, estado, mensaje):
        # Cada plazo se mide desde la transición, usando el reloj de la muestra.
        self.estado = estado
        self.inicio_etapa = self.tiempo
        self.eventos.append(mensaje)

    def detener_todo(self):
        for actuador in self.actuadores.values():
            actuador.detener()

    def fallar(self, mensaje, *, code="controller_error", component="controller"):
        self.fault = {"code": code, "component": component, "stage": self.estado, "condition": mensaje}
        self.detener_todo()
        self.cambiar("FALLO", mensaje + "; detener y corregir el escenario antes de reiniciar")

    def actualizar(self, muestra):
        if self.estado in self.TERMINAL_STATES:
            return
        self.ultima_muestra = muestra
        self.tiempo = muestra["tiempo"]
        try:
            for nombre, sensor in self.sensores.items():
                sensor.actualizar(muestra[nombre])
            for nombre, actuador in self.actuadores.items():
                actuador.bloqueado = muestra["bloqueado"] == nombre
                if actuador.bloqueado and actuador.estado not in ("DETENIDO", "RETENIDO"):
                    raise ActuatorBlocked(actuador, f"Actuador {nombre} bloqueado durante el proceso")
            if muestra["emergencia"] == "1":
                self.fallar("Paro de emergencia simulado", code="emergency_stop")
            else:
                transcurrido = self.tiempo - self.inicio_etapa
                # Comparar con el vencimiento evita perder el límite al restar tiempos fraccionarios.
                if self.estado in self.LIMITES and self.tiempo >= self.inicio_etapa + self.LIMITES[self.estado]:
                    self.fallar(f"Tiempo de espera agotado en {self.estado}", code="stage_timeout",
                                component=self.WAITING_FOR[self.estado])
                else:
                    self.paso(muestra, transcurrido)
        except ActuatorBlocked as error:
            component = next(name for name, actuator in self.actuadores.items() if actuator is error.component)
            self.fallar(str(error), code="actuator_blocked", component=component)
        except (RuntimeError, ValueError, OSError, ImportError) as error:
            self.fallar(str(error))
        self.registro.guardar(self, muestra)

    def paso(self, muestra, dt):
        s, a = self.sensores, self.actuadores
        if self.estado == "ESPERA":
            if s["IR2"].detecta():
                self.cambiar("CLASIFICAR", "Caja ya centrada; banda detenida")
            elif s["IR1"].detecta():
                a["MB"].encender()
                self.cambiar("CENTRADO", "IR1 detectó entrada; banda encendida")
        elif self.estado == "CENTRADO":
            if s["IR2"].detecta():
                a["MB"].detener()
                self.cambiar("CLASIFICAR", "IR2 detectó caja centrada")
        elif self.estado == "CLASIFICAR":
            self.inspection = muestra.get("inspection")
            if self.inspection:
                self.eventos.append(f"Inspection {self.inspection.version}: {self.inspection.reason}")
                if self.inspection.decision != "accept":
                    self.detener_todo()
                    terminal = "RECHAZADO" if self.inspection.decision == "reject" else "REVISION"
                    self.cambiar(terminal, self.inspection.reason)
                    return
            color, detalle = self.vision.clasificar(muestra)
            categorias = CATEGORIAS
            if color not in categorias:
                raise RuntimeError("Etiqueta desconocida o ambigua: " + detalle)
            self.categoria = categorias[color]
            a["AL"].extender()
            self.cambiar("PRESION", f"Etiqueta {color}: {self.categoria}; {detalle}; elevando caja")
        elif self.estado == "PRESION":
            if s["SP"].sujeta():
                a["AL"].detener()
                a["ST"].mover(512)
                self.cambiar("BRAZO_AVANCE", f"SP >= {s['SP'].umbral}; brazo avanza 512 pasos (90 grados)")
        elif self.estado == "BRAZO_AVANCE" and dt >= 1.0:
            a["ST"].detener()
            self.cambiar("ESPERA_FILM", "Brazo alcanzó posición; esperar 2 segundos")
        elif self.estado == "ESPERA_FILM" and dt >= 2.0:
            a["S1"].mover(0)
            self.cambiar("SOLTAR", "Servo a 0 grados; libera film")
        elif self.estado == "SOLTAR" and dt >= 0.1 - 1e-8:
            a["ST"].mover(0)
            self.cambiar("BRAZO_RETORNO", "Brazo regresa a origen")
        elif self.estado == "BRAZO_RETORNO" and dt >= 1.0:
            a["ST"].detener()
            self.cambiar("ESPERA_GIRO", "Brazo detenido; esperar 1 segundo")
        elif self.estado == "ESPERA_GIRO" and dt >= 1.0:
            self.ir7_anterior = s["IR7"].detecta()
            a["ME"].encender()
            self.cambiar("GIRO", f"Motor de emplaye encendido; objetivo {self.objetivo_vueltas} vueltas")
        elif self.estado == "GIRO":
            if not s["SP"].sujeta():
                raise RuntimeError("Pérdida de sujeción durante el giro")
            detectado = s["IR7"].detecta()
            # El flanco evita contar una señal sostenida y el intervalo filtra pulsos cercanos.
            if detectado and not self.ir7_anterior and self.tiempo - self.ultimo_pulso >= 0.2 - 1e-8:
                self.vueltas += 1
                self.ultimo_pulso = self.tiempo
                self.eventos.append(f"IR7: vuelta {self.vueltas}/{self.objetivo_vueltas}")
            self.ir7_anterior = detectado
            if self.vueltas >= self.objetivo_vueltas:
                a["ME"].detener()
                a["S1"].mover(47)
                self.cambiar("SUJETAR_FILM", "Giro completo; pinza cierra a 47 grados")
        elif self.estado == "SUJETAR_FILM" and dt >= 0.5 - 1e-8:
            a["HN"].calentar()
            self.cambiar("CORTE", "Hilo de nicrom encendido por 2 segundos")
        elif self.estado == "CORTE" and dt >= 2.0 - 1e-8:
            a["HN"].detener()
            self.cambiar("ESPERA_BAJADA", "Corte terminado; esperar 1 segundo")
        elif self.estado == "ESPERA_BAJADA" and dt >= 1.0:
            # IR2 libre permite distinguir el retorno a la banda de una señal atascada.
            if s["IR2"].detecta():
                self.fallar("IR2 sigue activo antes de bajar: retorno no verificable",
                            code="unexpected_sensor_state", component="IR2")
                return
            a["AL"].retraer()
            self.cambiar("BAJADA", "Bajando caja hasta IR2")
        elif self.estado == "BAJADA":
            if s["IR2"].detecta():
                a["AL"].detener()
                self.cambiar("ESPERA_SALIDA", "IR2 confirma retorno a banda")
        elif self.estado == "ESPERA_SALIDA" and dt >= 0.5 - 1e-8:
            if s["IR6"].detecta():
                raise RuntimeError("IR6 ocupado antes de transportar a salida")
            a["MB"].encender()
            self.cambiar("SALIDA", "Banda encendida hacia salida")
        elif self.estado == "SALIDA":
            if s["IR6"].detecta():
                self.detener_todo()
                self.cambiar("FINALIZADO", "IR6 detectó salida; ciclo finalizado")
