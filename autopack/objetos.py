from autopack.sensores import SensorIR, SensorPresion
from autopack.actuadores import Motor, ActuadorLineal, Servo, Stepper, HiloNicrom


def crear_dispositivos():
    # Pines del prototipo como referencia; aquí todo se simula.
    sensores = {
        "IR1": SensorIR("Entrada de caja", 33),
        "IR2": SensorIR("Caja centrada y retorno a banda", 32),
        "IR6": SensorIR("Salida de caja", 34),
        "IR7": SensorIR("Marca de vuelta", 36),
        "SP": SensorPresion("Sujeción de caja", 39),
    }
    actuadores = {
        "MB": Motor("Banda transportadora", [13]),
        "ME": Motor("Base de emplaye", [25, 26]),
        "AL": ActuadorLineal("Elevador", [16, 17]),
        "HN": HiloNicrom("Cortador", [14]),
        "S1": Servo("Pinza de film", [27]),
        "ST": Stepper("Brazo de film", [23, 21, 22, 19]),
    }
    return sensores, actuadores
