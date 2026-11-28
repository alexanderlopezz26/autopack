class Sensor:
    # Lectura común para los sensores.
    def __init__(self, nombre, pin):
        self.nombre = nombre
        self.pin = pin
        self._valor = 4095

    def actualizar(self, valor):
        if type(valor) is not int or not 0 <= valor <= 4095:
            raise ValueError(f"{self.nombre}: lectura fuera de 0 a 4095")
        self._valor = valor

    def leer(self):
        return self._valor


class SensorIR(Sensor):
    def detecta(self):
        return self.leer() < 400


class SensorPresion(Sensor):
    umbral = 900

    def sujeta(self):
        # El umbral está en cuentas ADC, no en pascales.
        return self.leer() >= self.umbral
