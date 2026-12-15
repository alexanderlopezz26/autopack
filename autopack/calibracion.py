"""Carga de imágenes y entrenamiento del clasificador."""
import base64
import io
import json
import math
import random
import re
import shutil
import threading
from pathlib import Path
from autopack.paths import APP_ROOT
from uuid import uuid4


class Calibracion:
    def __init__(self, base, perfil="producto"):
        if perfil not in ("producto", "calidad"):
            raise ValueError("Perfil de calibración no válido")
        self.base = Path(base)
        self.perfil = perfil
        self.carpeta = self.base / "calibracion" / ("calidad" if perfil == "calidad" else "producto")
        if perfil == "producto":
            self.carpeta = self.base / "calibracion"
        self.modelos = self.base / "modelos" / ("calidad" if perfil == "calidad" else "")
        self.versiones = self.modelos / "versiones"
        self.puntero = self.modelos / "activo.json"
        self.cerrojo = threading.RLock()
        self.trabajo = {"fase": "listo", "epoca": 0, "mensaje": "Prepara imágenes para cada categoría.", "candidato": None}
        historial = self.carpeta / "ultimo_entrenamiento.json"
        if historial.exists():
            try:
                anterior = json.loads(historial.read_text(encoding="utf-8"))
                candidato = anterior.get("candidato", "")
                if re.fullmatch(r"[0-9a-f]{32}", candidato) and (self.versiones / candidato / "keras_model.h5").is_file():
                    self.trabajo = anterior
            except (OSError, ValueError, TypeError):
                pass

    def categorias(self):
        ruta = self.carpeta / "categorias.json"
        if ruta.exists():
            return json.loads(ruta.read_text(encoding="utf-8"))
        if self.perfil == "calidad":
            return {"conforme": "Caja conforme", "caja_danada": "Caja dañada",
                    "sellado_defectuoso": "Sellado deficiente"}
        return {"rojo": "medicamentos en caja", "azul": "ampolletas", "verde": "soluciones", "sin_etiqueta": "caja sin etiqueta", "nada": "Fondo vacío / sin caja"}

    def estado(self):
        with self.cerrojo:
            categorias = [{"id": clave, "nombre": nombre, "imagenes": len(list((self.carpeta / "imagenes" / clave).glob("*.jpg")))} for clave, nombre in self.categorias().items()]
            version_activa = None
            if self.puntero.is_file():
                try:
                    version = json.loads(self.puntero.read_text(encoding="utf-8")).get("version")
                    if isinstance(version, str) and re.fullmatch(r"[0-9a-f]{32}", version):
                        if (self.versiones / version / "keras_model.h5").is_file():
                            version_activa = version
                except (OSError, ValueError, TypeError):
                    pass
            return {**self.trabajo, "perfil": self.perfil, "categorias": categorias,
                    "version_activa": version_activa}

    def libre(self):
        if self.trabajo["fase"] == "entrenando":
            raise ValueError("Espera a que termine el entrenamiento antes de modificar las imágenes")

    def categoria(self, datos):
        nombre = str(datos.get("nombre", "")).strip()
        clave = str(datos.get("id", "")).strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", clave) or clave == "desconocido" or not 1 <= len(nombre) <= 80:
            raise ValueError("Usa un identificador sin espacios (letras, números y _) y un nombre de hasta 80 caracteres")
        with self.cerrojo:
            self.libre()
            categorias = self.categorias()
            if clave not in categorias and len(categorias) >= 20:
                raise ValueError("Máximo 20 categorías")
            categorias[clave] = nombre
            self.carpeta.mkdir(parents=True, exist_ok=True)
            temporal = self.carpeta / "categorias.tmp"
            temporal.write_text(json.dumps(categorias, ensure_ascii=False), encoding="utf-8")
            temporal.replace(self.carpeta / "categorias.json")

    def eliminar_categoria(self, datos):
        clave = str(datos.get("id", "")).strip().lower()
        if self.perfil != "calidad" or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", clave):
            raise ValueError("Solo se pueden quitar clases de calidad válidas")
        if clave == "conforme":
            raise ValueError("La clase Conforme es obligatoria para el control de calidad")
        with self.cerrojo:
            self.libre()
            categorias = self.categorias()
            if clave not in categorias:
                raise ValueError("La clase ya no existe")
            del categorias[clave]
            self.carpeta.mkdir(parents=True, exist_ok=True)
            temporal = self.carpeta / "categorias.tmp"
            temporal.write_text(json.dumps(categorias, ensure_ascii=False), encoding="utf-8")
            temporal.replace(self.carpeta / "categorias.json")
            imagenes = (self.carpeta / "imagenes" / clave).resolve()
            if self.carpeta.resolve() in imagenes.parents:
                shutil.rmtree(imagenes, ignore_errors=True)

    def imagen(self, datos):
        from PIL import Image, ImageOps
        clave = datos.get("categoria")
        with self.cerrojo:
            self.libre()
            if clave not in self.categorias():
                raise ValueError("Categoría no válida")
            try:
                contenido = base64.b64decode(datos.get("imagen", ""), validate=True)
                if not contenido or len(contenido) > 6 * 1024 * 1024:
                    raise ValueError("Cada imagen debe pesar como máximo 6 MB")
                with Image.open(io.BytesIO(contenido)) as imagen:
                    if imagen.format not in ("PNG", "JPEG", "WEBP") or imagen.width * imagen.height > 20000000:
                        raise ValueError("Usa JPEG, PNG o WebP de hasta 20 megapíxeles")
                    imagen = ImageOps.exif_transpose(imagen).convert("RGB")
                    imagen.thumbnail((1600, 1600))
                    carpeta = self.carpeta / "imagenes" / clave
                    carpeta.mkdir(parents=True, exist_ok=True)
                    imagen.save(carpeta / (uuid4().hex + ".jpg"), quality=94)
            except (OSError, TypeError, base64.binascii.Error) as error:
                raise ValueError("No se pudo leer la imagen") from error

    def parametros(self, datos):
        epocas, lote, tasa = datos.get("epocas"), datos.get("lote"), datos.get("tasa")
        if type(epocas) is not int or not 1 <= epocas <= 500 or type(lote) is not int or not 1 <= lote <= 128:
            raise ValueError("Épocas: 1 a 500. Tamaño de lote: 1 a 128")
        if type(tasa) not in (int, float) or not math.isfinite(tasa) or not 0 < tasa <= 0.1:
            raise ValueError("La tasa debe ser mayor que cero y como máximo 0.1")
        categorias = self.categorias()
        if self.perfil == "calidad":
            if "conforme" not in categorias or len(categorias) < 2:
                raise ValueError("Conserva la clase Caja conforme y añade al menos un tipo de defecto")
        elif "nada" not in categorias or len(categorias) < 2:
            raise ValueError("Incluye al menos una categoría de caja y Nada / fondo vacío")
        if any(len(list((self.carpeta / "imagenes" / clave).glob("*.jpg"))) < 5 for clave in categorias):
            raise ValueError("Carga al menos cinco imágenes por categoría, incluido Nada / fondo vacío")
        return epocas, lote, float(tasa), categorias

    def iniciar(self, datos):
        with self.cerrojo:
            self.libre()
            parametros = self.parametros(datos)
            nombre_perfil = str(datos.get("nombre_perfil", "")).strip()[:80]
            self.trabajo = {"fase": "entrenando", "epoca": 0, "epocas": parametros[0], "mensaje": "Cargando MobileNetV2 local…", "candidato": None}
            threading.Thread(target=self.entrenar, args=(*parametros, nombre_perfil), daemon=True).start()

    def entrenar(self, epocas, lote, tasa, categorias, nombre_perfil=""):
        try:
            import numpy as np
            import tensorflow as tf
            from PIL import Image, ImageOps
            from autopack.vision import load_keras_model
            base_model_path = self.base / "modelos/cajas/keras_model.h5"
            if not base_model_path.is_file() and (APP_ROOT / "modelos/cajas/keras_model.h5").is_file():
                base_model_path = APP_ROOT / "modelos/cajas/keras_model.h5"
            original = load_keras_model(base_model_path)
            base = original.layers[0]
            if base.output_shape[-1] != 1280:
                raise ValueError("La base local no corresponde al extractor esperado de MobileNetV2")
            # Conservo el extractor y entreno solo el clasificador.
            base.trainable = False
            modelo = tf.keras.Sequential([base, tf.keras.layers.Dense(100, activation="relu"), tf.keras.layers.Dense(len(categorias), activation="softmax")])
            modelo.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=tasa), loss="sparse_categorical_crossentropy", metrics=["accuracy"])
            # Separo imágenes de cada clase para validar el resultado.
            train, valid = [], []
            for indice, clave in enumerate(categorias):
                archivos = sorted((self.carpeta / "imagenes" / clave).glob("*.jpg"))
                random.Random(42).shuffle(archivos)
                corte = max(1, int(len(archivos) * .2))
                valid.extend((p, indice) for p in archivos[:corte])
                train.extend((p, indice) for p in archivos[corte:])

            def dataset(filas, mezclar):
                def muestras():
                    for ruta, indice in filas:
                        with Image.open(ruta) as imagen:
                            imagen = ImageOps.fit(imagen.convert("RGB"), (224, 224), Image.Resampling.LANCZOS)
                            yield np.asarray(imagen, dtype=np.float32) / 127.5 - 1, np.int32(indice)
                ds = tf.data.Dataset.from_generator(muestras, output_signature=(tf.TensorSpec((224, 224, 3), tf.float32), tf.TensorSpec((), tf.int32)))
                if mezclar:
                    ds = ds.shuffle(min(len(filas), 1000), seed=42)
                return ds.batch(lote).prefetch(1)

            servicio = self
            class Progreso(tf.keras.callbacks.Callback):
                def on_epoch_end(self, epoch, logs=None):
                    with servicio.cerrojo:
                        servicio.trabajo.update(epoca=epoch + 1, mensaje=f"Época {epoch + 1} de {epocas}", metricas={k: float(v) for k, v in (logs or {}).items()})
            historia = modelo.fit(dataset(train, True), validation_data=dataset(valid, False), epochs=epocas, callbacks=[Progreso()], verbose=0)
            predicciones = modelo.predict(dataset(valid, False), verbose=0)
            reales = [indice for _, indice in valid]
            previstas = np.argmax(predicciones, axis=1).tolist()
            aciertos = sum(real == pred for real, pred in zip(reales, previstas))
            accuracy = aciertos / len(reales)
            por_categoria = {}
            falsos_conformes = 0
            defectos_validacion = 0
            for indice, clave in enumerate(categorias):
                filas = [(real, pred) for real, pred in zip(reales, previstas) if real == indice]
                correctos = sum(real == pred for real, pred in filas)
                por_categoria[clave] = {"aciertos": correctos, "muestras": len(filas),
                                        "recall": correctos / len(filas) if filas else 0.0}
                if self.perfil == "calidad" and clave != "conforme":
                    defectos_validacion += len(filas)
                    falsos_conformes += sum(pred == list(categorias).index("conforme") for _, pred in filas)
            validacion = {"accuracy": accuracy, "categorias": por_categoria}
            if self.perfil == "calidad":
                validacion["tasa_falsa_conformidad"] = falsos_conformes / defectos_validacion if defectos_validacion else 1.0
            prueba = modelo(np.zeros((1, 224, 224, 3), dtype=np.float32), training=False).numpy()
            if prueba.shape != (1, len(categorias)) or not np.isfinite(prueba).all():
                raise ValueError("El modelo candidato no superó la comprobación de salida")
            identificador = uuid4().hex
            # Guardo el candidato aparte del modelo original.
            carpeta = self.versiones / identificador
            carpeta.mkdir(parents=True)
            modelo.save(carpeta / "keras_model.h5", include_optimizer=False)
            comprobacion = tf.keras.models.load_model(carpeta / "keras_model.h5", compile=False)
            if comprobacion.output_shape[-1] != len(categorias):
                raise ValueError("No se pudo verificar el modelo guardado")
            (carpeta / "labels.txt").write_text("\n".join(f"{i} {clave}" for i, clave in enumerate(categorias)), encoding="utf-8")
            (carpeta / "categorias.json").write_text(json.dumps(categorias, ensure_ascii=False), encoding="utf-8")
            if nombre_perfil:
                (carpeta / "perfil.json").write_text(json.dumps({"name": nombre_perfil}, ensure_ascii=False), encoding="utf-8")
            (carpeta / "entrenamiento.json").write_text(json.dumps({"epocas": epocas, "lote": lote, "tasa": tasa, "historia": historia.history, "division": "80/20 por categoría; semilla 42"}), encoding="utf-8")
            with self.cerrojo:
                self.trabajo.update(fase="terminado", candidato=identificador, validacion=validacion,
                                    mensaje="Candidato guardado. El modelo activo no ha cambiado; revisa la validación antes de aplicarlo.")
                temporal = self.carpeta / "ultimo_entrenamiento.tmp"
                temporal.write_text(json.dumps(self.trabajo, ensure_ascii=False), encoding="utf-8")
                temporal.replace(self.carpeta / "ultimo_entrenamiento.json")
        except Exception as error:
            with self.cerrojo:
                self.trabajo.update(fase="error", mensaje=str(error), candidato=None)

    def aplicar(self):
        with self.cerrojo:
            if self.trabajo["fase"] != "terminado" or not self.trabajo.get("candidato"):
                raise ValueError("Primero debes terminar un entrenamiento correctamente")
            if self.perfil == "calidad":
                validacion = self.trabajo.get("validacion", {})
                if validacion.get("accuracy", 0) < 0.8 or validacion.get("tasa_falsa_conformidad", 1) != 0:
                    raise ValueError("El candidato debe alcanzar 80 % de acierto y cero defectos clasificados como conformes en la validación")
            version = self.trabajo["candidato"]
            if not (self.versiones / version / "keras_model.h5").is_file():
                raise ValueError("No se encontró el archivo del modelo candidato")
            # El puntero indica qué modelo cargará la webcam.
            self.modelos.mkdir(parents=True, exist_ok=True)
            temporal = self.puntero.with_suffix(".tmp")
            temporal.write_text(json.dumps({"version": version}), encoding="utf-8")
            temporal.replace(self.puntero)
            self.trabajo.update(mensaje=("Clasificador de calidad aplicado. Las inspecciones de webcam y de órdenes usarán esta versión."
                                         if self.perfil == "calidad" else "Modelo aplicado. Activa de nuevo Webcam para usarlo."))
