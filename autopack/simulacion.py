"""Lectura de CSV y señales para la simulación."""
import csv

from autopack.vision import CATEGORIAS


def _csv_rows(stream, path):
    reader = csv.reader(stream, strict=True)
    try:
        for row in reader:
            yield reader.line_num, row
    except csv.Error as error:
        raise ValueError(f"{path.name}, línea {reader.line_num}: CSV incorrecto ({error})") from error


RECIPE_LIMITS = {
    "usar_ia": (0, 1), "vueltas": (1, 100), "umbral_presion": (1, 4095),
    "presion_simulada": (0, 4095), "entrada_ir1_s": (0.2, 50),
    "centrado_ir2_s": (0.2, 50), "presion_sp_s": (0.2, 80),
    "intervalo_ir7_s": (0.4, 5), "bajada_ir2_s": (0.2, 50),
    "salida_ir6_s": (0.2, 50),
}
INTEGER_PARAMETERS = {"usar_ia", "vueltas", "umbral_presion", "presion_simulada"}


def validate_recipe_value(name, value):
    if type(value) not in (int, float):
        raise ValueError(f"Valor numérico inválido en {name}")
    minimum, maximum = RECIPE_LIMITS[name]
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} debe estar entre {minimum} y {maximum}")
    if name in INTEGER_PARAMETERS:
        if int(value) != value:
            raise ValueError(f"{name} debe ser entero")
        return int(value)
    return value


def leer_configuracion(ruta):
    valores = {}
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        rows = _csv_rows(archivo, ruta)
        if next(rows, (0, []))[1] != ["parametro", "valor"]:
            raise ValueError("El CSV debe tener las columnas parametro,valor")
        for line, row in rows:
            if not row:
                continue
            if len(row) != 2:
                raise ValueError(f"{ruta.name}, línea {line}: se esperan un parámetro y un valor")
            nombre, raw_value = row
            if nombre not in RECIPE_LIMITS or nombre in valores:
                raise ValueError(f"Parámetro desconocido, repetido o fila incorrecta: {nombre}")
            try:
                valor = float(raw_value)
            except ValueError:
                raise ValueError(f"Valor numérico inválido en {nombre}") from None
            valores[nombre] = validate_recipe_value(nombre, valor)
    if set(valores) != set(RECIPE_LIMITS):
        raise ValueError("Faltan parámetros en simulacion_hmi.csv")
    return valores


def leer_cajas(ruta):
    colores = []
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        rows = _csv_rows(archivo, ruta)
        if next(rows, (0, []))[1] != ["color"]:
            raise ValueError(f"{ruta.name} debe tener una sola columna con encabezado color")
        for line, fila in rows:
            if not fila:
                continue
            color = fila[0].strip().lower()
            if len(fila) != 1 or color not in CATEGORIAS:
                permitidos = ", ".join(CATEGORIAS)
                raise ValueError(f"{ruta.name}, línea {line}: usa un color por fila ({permitidos})")
            colores.append(color)
    if not colores:
        raise ValueError(f"{ruta.name} debe incluir al menos una caja")
    return colores


class SimulacionCSV:
    def __init__(self, parametros):
        self.parametros = parametros
        self.presion = 0

    def configurar(self, control):
        """Carga vueltas y umbral de sujeción."""
        control.objetivo_vueltas = self.parametros["vueltas"]
        control.sensores["SP"].umbral = self.parametros["umbral_presion"]

    def muestras(self, control):
        """Genera lecturas cada 0.05 segundos simulados."""
        paso = 0
        while control.estado not in control.TERMINAL_STATES:
            tiempo = round(paso * 0.05, 4)
            ir, presion = self.leer(control, tiempo)
            # 100: detectado. 3000: libre.
            muestra = {nombre: 100 if detecta else 3000 for nombre, detecta in ir.items()}
            muestra.update(tiempo=tiempo, SP=presion, etiqueta_demo="rojo",
                           imagen="", bloqueado="", emergencia="0")
            yield muestra
            paso += 1

    def leer(self, control, tiempo):
        p = self.parametros
        etapa = control.estado
        transcurrido = tiempo - control.inicio_etapa
        ir = dict.fromkeys(("IR1", "IR2", "IR6", "IR7"), False)
        # Los tiempos se cuentan desde el inicio de cada etapa.
        if etapa == "ESPERA":
            ir["IR1"] = transcurrido >= p["entrada_ir1_s"]
        elif etapa == "CENTRADO":
            ir["IR2"] = transcurrido >= p["centrado_ir2_s"]
        elif etapa == "PRESION" and transcurrido >= p["presion_sp_s"]:
            self.presion = p["presion_simulada"]
        elif etapa == "GIRO":
            periodo = p["intervalo_ir7_s"]
            # Alterno IR7 para simular el paso de cada vuelta.
            ir["IR7"] = transcurrido >= periodo and transcurrido % periodo < periodo / 2
        elif etapa == "BAJADA":
            ir["IR2"] = transcurrido >= p["bajada_ir2_s"]
            if ir["IR2"]:
                self.presion = 0
        elif etapa == "SALIDA":
            ir["IR6"] = transcurrido >= p["salida_ir6_s"]
        return ir, self.presion
