"""Clasificación de cajas con el modelo de Teachable Machine."""
import threading
import time
import json
from pathlib import Path

CATEGORIAS = {"rojo": "medicamentos en caja", "azul": "ampolletas",
              "verde": "soluciones", "sin_etiqueta": "caja sin etiqueta"}


def load_keras_model(path):
    """Load Keras H5 models exported from Keras 2 / Teachable Machine under Keras 3."""
    from autopack.paths import ensure_portable_keras_home

    ensure_portable_keras_home()
    import tensorflow as tf

    class _CompatDepthwiseConv2D(tf.keras.layers.DepthwiseConv2D):
        def __init__(self, *args, groups=1, **kwargs):
            super().__init__(*args, **kwargs)

    custom_objects = {"DepthwiseConv2D": _CompatDepthwiseConv2D}
    try:
        return tf.keras.models.load_model(path, compile=False, custom_objects=custom_objects)
    except ValueError as error:
        if "named input(s)" not in str(error):
            raise
        import h5py
        from keras.src.legacy.saving import legacy_h5_format, saving_utils

        with h5py.File(path, "r") as handle:
            cfg = json.loads(handle.attrs["model_config"])
            layers = [item for item in cfg["config"]["layers"] if item.get("class_name") != "InputLayer"]
            if len(layers) != 2:
                raise
            submodels = []
            for sub_cfg in layers:
                sub_layers = [item for item in sub_cfg["config"]["layers"] if item.get("class_name") != "InputLayer"]
                input_layer = next((item for item in sub_cfg["config"]["layers"] if item.get("class_name") == "InputLayer"), None)
                shape = tuple(input_layer["config"]["batch_input_shape"][1:]) if input_layer else (1280,)
                inp = tf.keras.Input(shape=shape)
                x = inp
                for layer_cfg in sub_layers:
                    layer = saving_utils.model_from_config(layer_cfg, custom_objects=custom_objects)
                    x = layer(x)
                    if isinstance(x, (list, tuple)):
                        x = x[0]
                submodels.append(tf.keras.Model(inp, x, name=sub_cfg["config"]["name"]))
            model = tf.keras.Sequential([tf.keras.Input(shape=(224, 224, 3)), *submodels], name=cfg["config"]["name"])
            legacy_h5_format.load_weights_from_hdf5_group(handle["model_weights"], model)
            return model


class VisionSimulada:
    def clasificar(self, muestra):
        return muestra["etiqueta_demo"], "clasificación recibida por el controlador"


class ModeloCajas:
    def __init__(self, carpeta, *, use_active=True):
        import numpy as np
        from PIL import Image, ImageOps
        self.np, self.Image, self.ImageOps = np, Image, ImageOps
        carpeta = Path(carpeta)
        puntero = carpeta.parent / "activo.json"
        if use_active and puntero.exists():
            version = json.loads(puntero.read_text(encoding="utf-8"))["version"]
            if not isinstance(version, str) or len(version) != 32 or any(c not in "0123456789abcdef" for c in version):
                raise ValueError("Versión de modelo no válida")
            carpeta = carpeta.parent / "versiones" / version
        nombres = []
        for line in (carpeta / "labels.txt").read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                index, label = line.split(maxsplit=1)
                if int(index) != len(nombres):
                    raise ValueError("Model label indices must follow output order")
                nombres.append(label.strip().upper())
        equivalencias = {"NADA": "nada", "CAJA SIN ETIQUETA": "sin_etiqueta",
                         "ROJO": "rojo", "AZUL": "azul", "VERDE": "verde"}
        personalizadas = carpeta / "categorias.json"
        if personalizadas.exists():
            categorias = json.loads(personalizadas.read_text(encoding="utf-8"))
            equivalencias = {clave.upper(): clave for clave in categorias}
            if "nada" not in categorias:
                raise ValueError("Falta la clase de fondo vacío")
        else:
            categorias = None
        if len(nombres) < 2 or len(set(nombres)) != len(nombres) or set(nombres) != set(equivalencias):
            raise ValueError("Las etiquetas no coinciden con las categorías del modelo")
        self.etiquetas = [equivalencias[nombre] for nombre in nombres]
        self.modelo = load_keras_model(carpeta / "keras_model.h5")
        if self.modelo.input_shape[1:] != (224, 224, 3) or self.modelo.output_shape[-1] != len(nombres):
            raise ValueError("La entrada o el número de salidas del modelo no coincide con las etiquetas")
        if categorias:
            CATEGORIAS.update({clave: nombre for clave, nombre in categorias.items() if clave != "nada"})

    def predecir(self, rgb):
        # Preparo la imagen como en la exportación de Teachable Machine.
        imagen = self.Image.fromarray(rgb).convert("RGB")
        imagen = self.ImageOps.fit(imagen, (224, 224), self.Image.Resampling.LANCZOS)
        datos = (self.np.asarray(imagen, dtype=self.np.float32) / 127.5 - 1)[None, ...]
        valores = self.modelo(datos, training=False).numpy()[0]
        if not self.np.isfinite(valores).all():
            raise ValueError("El modelo produjo una lectura inválida")
        indice = int(self.np.argmax(valores))
        return self.etiquetas[indice], float(valores[indice])


class CamaraIA:
    def __init__(self, carpeta, indice=0, *, confidence_threshold=0.80, use_active=True):
        self.carpeta, self.indice = Path(carpeta), indice
        self.confidence_threshold = float(confidence_threshold)
        self.use_active = bool(use_active)
        self.detener = threading.Event()
        self.cerrojo = threading.Lock()
        self.generation = 0
        self.datos = {"lista": False, "clase": "pendiente", "estable": "pendiente",
                      "puntuacion": 0, "inspection": None, "error": "", "instante": time.monotonic()}
        self.jpeg = None
        # La cámara corre en otro hilo para no bloquear la HMI.
        self.hilo = threading.Thread(target=self.ejecutar, daemon=True)
        self.hilo.start()

    def estado(self):
        with self.cerrojo:
            return self.datos.copy()

    def imagen(self):
        with self.cerrojo:
            return self.jpeg

    def reset_history(self):
        with self.cerrojo:
            self.generation += 1
            self.datos["estable"] = "pendiente"

    def ejecutar(self):
        captura = None
        try:
            import cv2
            modelo = ModeloCajas(self.carpeta, use_active=self.use_active)
            from autopack.quality_vision import load_active_quality_model
            quality_model = load_active_quality_model(self.carpeta.parent / "calidad")
            if self.detener.is_set():
                return
            captura = cv2.VideoCapture(self.indice)
            if not captura.isOpened():
                raise RuntimeError(f"No se pudo abrir la webcam {self.indice}")
            anterior, repeticiones, last_generation = None, 0, -1
            inspeccion_anterior, inspecciones_repetidas, inspeccion_estable = None, 0, None
            while not self.detener.is_set():
                with self.cerrojo:
                    generation = self.generation
                ok, cuadro = captura.read()
                if not ok:
                    raise RuntimeError("La webcam dejó de entregar imágenes")
                clase, puntuacion = modelo.predecir(cv2.cvtColor(cuadro, cv2.COLOR_BGR2RGB))
                candidata = clase if puntuacion >= self.confidence_threshold else "pendiente"
                if quality_model is not None and candidata in CATEGORIAS:
                    inspection = quality_model.inspect(cuadro)
                    current_inspection = (inspection.decision, inspection.reason, inspection.version, inspection.color)
                    if current_inspection == inspeccion_anterior:
                        inspecciones_repetidas += 1
                    else:
                        inspeccion_anterior, inspecciones_repetidas = current_inspection, 1
                    inspeccion_estable = current_inspection if inspecciones_repetidas >= 3 else None
                    inspection_data = {"decision": inspection.decision if inspeccion_estable else "review",
                                       "reason": inspection.reason if inspeccion_estable else "quality_unstable",
                                       "color": inspection.color,
                                       "version": inspection.version}
                else:
                    inspection_data = None
                    inspeccion_anterior, inspecciones_repetidas, inspeccion_estable = None, 0, None
                ok, jpeg = cv2.imencode(".jpg", cuadro, [cv2.IMWRITE_JPEG_QUALITY, 75])
                with self.cerrojo:
                    if generation != self.generation:
                        continue
                    consecutive = generation == last_generation and candidata == anterior
                    repeticiones = repeticiones + 1 if consecutive else 1
                    anterior, last_generation = candidata, generation
                    estable = candidata if repeticiones >= 3 else "pendiente"
                    self.datos = {"lista": True, "clase": clase, "estable": estable,
                                  "puntuacion": puntuacion, "inspection": inspection_data,
                                  "error": "", "instante": time.monotonic()}
                    self.jpeg = jpeg.tobytes() if ok else None
                self.detener.wait(0.15)
        except Exception as error:
            with self.cerrojo:
                self.datos["error"] = str(error)
                self.datos["lista"] = False
        finally:
            if captura is not None:
                captura.release()

    def cerrar(self):
        self.detener.set()
        self.hilo.join(timeout=2)
