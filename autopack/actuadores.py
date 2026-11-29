class ActuatorBlocked(RuntimeError):
    def __init__(self, component, message):
        super().__init__(message)
        self.component = component


class Actuador:
    # Estado y acciones que comparten los actuadores.
    def __init__(self, nombre, pines):
        self.nombre = nombre
        self.pines = pines
        self.estado = "DETENIDO"
        self.bloqueado = False

    def accionar(self, estado):
        if self.bloqueado:
            raise ActuatorBlocked(self, f"Actuador {self.nombre} bloqueado")
        self.estado = estado

    def detener(self):
        self.estado = "DETENIDO"


class Motor(Actuador):
    def encender(self):
        self.accionar("ENCENDIDO")


class ActuadorLineal(Actuador):
    def extender(self):
        self.accionar("EXTENDIENDO")

    def retraer(self):
        self.accionar("RETRAYENDO")


class Servo(Actuador):
    def __init__(self, nombre, pines):
        super().__init__(nombre, pines)
        self.angulo = 47

    def mover(self, angulo):
        if angulo not in (0, 47):
            raise ValueError("S1 utiliza 0 grados abierto y 47 cerrado")
        self.accionar("ABIERTO" if angulo == 0 else "CERRADO")
        self.angulo = angulo

    def detener(self):
        # En un paro, el servo mantiene su posición.
        self.estado = "RETENIDO"


class Stepper(Actuador):
    def __init__(self, nombre, pines):
        super().__init__(nombre, pines)
        self.posicion = 0

    def mover(self, pasos):
        if pasos not in (0, 512):
            raise ValueError("Las posiciones previstas son 0 y 512 pasos")
        self.accionar("MOVIENDO")
        self.posicion = pasos


class HiloNicrom(Actuador):
    def calentar(self):
        self.accionar("CALENTANDO")
