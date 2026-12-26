"""Registro de cajas que terminaron el ciclo."""
import csv
import os
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


class Inventario:
    CAMPOS = ["id_ciclo", "fecha", "hora", "color", "categoria", "origen",
              "cantidad_tipo", "total_acumulado"]

    def __init__(self, ruta):
        self.ruta = Path(ruta)
        self._resumen_cache = None

    def filas(self):
        if not self.ruta.exists():
            return []
        with self.ruta.open(encoding="utf-8-sig", newline="") as archivo:
            lector = csv.DictReader(archivo)
            if lector.fieldnames != self.CAMPOS:
                raise ValueError("El inventario tiene columnas distintas a las esperadas")
            return list(lector)

    @contextmanager
    def bloquear(self):
        # Evita que terminal y HMI escriban al mismo tiempo.
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self.ruta.with_suffix(".lock").open("a+b") as archivo:
            if archivo.tell() == 0:
                archivo.write(b"0")
                archivo.flush()
            archivo.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(archivo.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(archivo.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                archivo.seek(0)
                if os.name == "nt":
                    msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(archivo.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _csv_safe(valor):
        texto = str(valor)
        if texto.lstrip("\ufeff \t").startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
            return "'" + texto
        return texto

    def guardar(self, identificador, color, categoria, origen):
        with self.bloquear():
            filas = self.filas()
            if any(fila["id_ciclo"] == identificador for fila in filas):
                return
            ahora = datetime.now().astimezone()
            cantidad = sum(fila["categoria"] == categoria for fila in filas) + 1
            filas.append(dict(zip(self.CAMPOS, [
                self._csv_safe(identificador), ahora.date().isoformat(),
                ahora.strftime("%H:%M:%S%z"), self._csv_safe(color),
                self._csv_safe(categoria), self._csv_safe(origen),
                cantidad, len(filas) + 1,
            ])))
            temporal = self.ruta.with_suffix(".tmp")
            with temporal.open("w", encoding="utf-8-sig", newline="") as archivo:
                escritor = csv.DictWriter(archivo, fieldnames=self.CAMPOS)
                escritor.writeheader()
                escritor.writerows(filas)
            # Reemplazo el CSV cuando termina la escritura.
            temporal.replace(self.ruta)
            self._resumen_cache = None

    def resumen(self):
        if not self.ruta.exists():
            self._resumen_cache = None
            return {"total": 0, "categorias": {}}
        stat = self.ruta.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        if self._resumen_cache is not None and self._resumen_cache[0] == key:
            return self._resumen_cache[1]
        filas = self.filas()
        resultado = {"total": len(filas), "categorias": dict(Counter(f["categoria"] for f in filas))}
        self._resumen_cache = (key, resultado)
        return resultado
