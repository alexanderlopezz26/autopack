"""Simulación del lote CSV en terminal."""
import argparse
import sys
from pathlib import Path

from autopack.paths import get_data_root
from uuid import uuid4

from autopack.controlador import Controlador
from autopack.inventario import Inventario
from autopack.objetos import crear_dispositivos
from autopack.registro import Registro
from autopack.simulacion import SimulacionCSV, leer_cajas, leer_configuracion
from autopack.vision import VisionSimulada

BASE = Path(__file__).resolve().parent


def main(ruta_configuracion=BASE / "datos/simulacion_hmi.csv",
         ruta_cajas=BASE / "datos/cajas_simulacion.csv",
         carpeta_registros=None):
    registro = controlador = None
    try:
        parametros = leer_configuracion(Path(ruta_configuracion))
        cajas = leer_cajas(Path(ruta_cajas))
        carpeta = Path(carpeta_registros) if carpeta_registros is not None else get_data_root() / "registros"
        registro = Registro(carpeta / "ultima_ejecucion.csv")
        inventario = Inventario(carpeta / "inventario.csv")
        print(f"AutoPack | Lote: {len(cajas)} cajas | sin webcam ni hardware")
        print("Tiempo simulado: cada caja comienza en 0 segundos; no hay espera real.")
        completadas = 0
        # Cada fila del CSV inicia una caja nueva.
        for numero, color in enumerate(cajas, start=1):
            print(f"\nCaja {numero}/{len(cajas)} | Color: {color}")
            sensores, actuadores = crear_dispositivos()
            controlador = Controlador(sensores, actuadores, VisionSimulada(), registro)
            controlador.eventos.append(f"Caja {numero}/{len(cajas)}: {color}")
            simulacion = SimulacionCSV(parametros)
            simulacion.configurar(controlador)
            for muestra in simulacion.muestras(controlador):
                muestra["etiqueta_demo"] = color
                controlador.actualizar(muestra)
            controlador.detener_todo()
            print(f"Resultado: {controlador.estado}. Vueltas: {controlador.vueltas}. "
                  f"Categoría: {controlador.categoria}")
            if controlador.estado != "FINALIZADO":
                print(f"Lote detenido: {completadas}/{len(cajas)} cajas completadas.")
                return 1
            inventario.guardar(uuid4().hex, color, controlador.categoria, "simulada")
            completadas += 1
        print(f"\nLote terminado: {completadas}/{len(cajas)} cajas completadas.")
        print(f"Registro: {carpeta / 'ultima_ejecucion.csv'}")
        print(f"Inventario acumulado: {carpeta / 'inventario.csv'}")
        return 0
    except KeyboardInterrupt:
        print("Ejecución interrumpida; salidas detenidas.")
        return 130
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        print(f"No se pudo completar: {error}", file=sys.stderr)
        return 2
    finally:
        if controlador:
            controlador.detener_todo()
        if registro:
            registro.cerrar()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a simulated AutoPack batch")
    parser.add_argument("--config", type=Path, default=BASE / "datos/simulacion_hmi.csv")
    parser.add_argument("--boxes", type=Path, default=BASE / "datos/cajas_simulacion.csv")
    parser.add_argument("--records", type=Path, default=get_data_root() / "registros")
    args = parser.parse_args()
    sys.exit(main(args.config, args.boxes, args.records))
