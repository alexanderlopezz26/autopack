import csv
from pathlib import Path


class Registro:
    def __init__(self, ruta, consola=True):
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.archivo = open(ruta, "w", encoding="utf-8", newline="")
        self.consola = consola
        self.campos = ["tiempo", "estado", "vueltas", "categoria", "IR1", "IR2", "IR6", "IR7", "SP", "MB", "ME", "AL", "HN", "S1", "ST", "servo_grados", "stepper_pasos", "evento"]
        self.escritor = csv.DictWriter(self.archivo, fieldnames=self.campos)
        self.escritor.writeheader()
        self._pendientes = 0

    def guardar(self, control, muestra):
        fila = {s: objeto.leer() for s, objeto in control.sensores.items()}
        fila.update({a: objeto.estado for a, objeto in control.actuadores.items()})
        fila.update(tiempo=control.tiempo, estado=control.estado, vueltas=control.vueltas,
                    categoria=control.categoria, servo_grados=control.actuadores["S1"].angulo,
                    stepper_pasos=control.actuadores["ST"].posicion,
                    evento=" | ".join(control.eventos))
        self.escritor.writerow(fila)
        self._pendientes += 1
        if control.eventos or self._pendientes >= 20:
            self.archivo.flush()
            self._pendientes = 0
        if self.consola and control.eventos:
            salidas = " ".join(f"{a}={obj.estado}" for a, obj in control.actuadores.items())
            print(f"[{control.tiempo:6.1f} s] {control.estado}: {fila['evento']}\n           {salidas}")
        control.eventos.clear()

    def cerrar(self):
        self.archivo.flush()
        self.archivo.close()
