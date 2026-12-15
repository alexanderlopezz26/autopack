"""Optional, separately calibrated visual classifier for box quality defects."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from autopack.paths import get_data_root

from autopack.quality import Inspection, inspect_label


ACCEPT_THRESHOLD = 0.90
DEFECT_THRESHOLD = 0.90
QUALITY_MODEL_DIRECTORY = get_data_root() / "modelos" / "calidad"


class QualityModel:
    def __init__(self, version_directory: Path):
        import tensorflow as tf
        import numpy as np
        from PIL import Image, ImageOps

        self.np = np
        self.Image = Image
        self.ImageOps = ImageOps
        self.version_directory = Path(version_directory)
        categories_path = self.version_directory / "categorias.json"
        self.categories = json.loads(categories_path.read_text(encoding="utf-8"))
        labels = []
        for line in (self.version_directory / "labels.txt").read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                index, key = line.split(maxsplit=1)
                if int(index) != len(labels):
                    raise ValueError("Los índices de clase no corresponden a la salida del modelo")
                labels.append(key.strip())
        if "conforme" not in self.categories or set(labels) != set(self.categories):
            raise ValueError("El clasificador debe incluir Conforme y etiquetas consistentes")
        self.labels = labels
        self.version = self.version_directory.name
        from autopack.vision import load_keras_model
        self.model = load_keras_model(self.version_directory / "keras_model.h5")
        if self.model.input_shape[1:] != (224, 224, 3) or self.model.output_shape[-1] != len(labels):
            raise ValueError("La entrada o las clases del modelo no coinciden con su manifiesto")

    def predict_bgr(self, bgr):
        image = self.Image.fromarray(bgr[:, :, ::-1]).convert("RGB")
        image = self.ImageOps.fit(image, (224, 224), self.Image.Resampling.LANCZOS)
        batch = (self.np.asarray(image, dtype=self.np.float32) / 127.5 - 1)[None, ...]
        scores = self.model(batch, training=False).numpy()[0]
        if scores.shape != (len(self.labels),) or not self.np.isfinite(scores).all():
            raise ValueError("El modelo de calidad produjo una salida inválida")
        index = int(self.np.argmax(scores))
        return self.labels[index], float(scores[index])

    def inspect(self, bgr):
        geometric = inspect_label(bgr)
        return inspection_from_prediction(geometric, *self.predict_bgr(bgr), f"quality-{self.version}")


def inspection_from_prediction(geometric: Inspection, category: str, score: float, version: str) -> Inspection:
    if geometric.reason in ("invalid_image", "box_not_confirmed"):
        return geometric
    if category == "conforme":
        if score < ACCEPT_THRESHOLD:
            return Inspection("review", "quality_uncertain", geometric.color, version)
        # Preserve the existing label checks as a second, independent gate.
        return geometric
    if score < DEFECT_THRESHOLD:
        return Inspection("review", "quality_uncertain", geometric.color, version)
    return Inspection("reject", f"custom_defect:{category}", geometric.color, version)


@lru_cache(maxsize=4)
def _load_version(directory: str):
    return QualityModel(Path(directory))


def load_active_quality_model(model_directory: Path | None = None):
    root = Path(model_directory) if model_directory is not None else get_data_root() / "modelos" / "calidad"
    pointer = root / "activo.json"
    if not pointer.is_file():
        return None
    value = json.loads(pointer.read_text(encoding="utf-8"))
    version = value.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9a-f]{32}", version):
        raise ValueError("La versión activa del modelo de calidad no es válida")
    directory = root / "versiones" / version
    if not (directory / "keras_model.h5").is_file():
        raise ValueError("No se encuentra el modelo de calidad seleccionado")
    return _load_version(str(directory.resolve()))


def inspect_image(bgr):
    """Use the active learned inspector when present; fail closed on model errors."""
    try:
        model = load_active_quality_model()
        return model.inspect(bgr) if model is not None else inspect_label(bgr)
    except Exception:
        return Inspection("review", "quality_model_unavailable", version="quality-unavailable")
