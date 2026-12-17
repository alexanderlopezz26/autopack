"""Persistent HMI simulation and vision settings stored under the AutoPack data root."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from autopack.paths import APP_ROOT
from autopack.simulacion import leer_configuracion

SETTINGS_FILENAME = "configuracion_hmi.json"
VERSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")

SIMULATION_FIELDS: dict[str, tuple[type, float, float]] = {
    "vueltas": (int, 1, 20),
    "umbral_presion": (int, 100, 3000),
    "presion_simulada": (int, 100, 3000),
    "entrada_ir1_s": (float, 0.1, 30.0),
    "centrado_ir2_s": (float, 0.1, 30.0),
    "presion_sp_s": (float, 0.1, 30.0),
    "intervalo_ir7_s": (float, 0.1, 10.0),
    "bajada_ir2_s": (float, 0.1, 30.0),
    "salida_ir6_s": (float, 0.1, 30.0),
}

DEFAULT_CONFIDENCE_THRESHOLD = 0.80
VALID_LANGUAGES = ("es", "en")
VALID_THEMES = ("system", "light", "dark")


def settings_path(data_root: Path) -> Path:
    return Path(data_root) / SETTINGS_FILENAME


def simulation_defaults(csv_path: Path | None = None) -> dict[str, Any]:
    source = Path(csv_path) if csv_path is not None else APP_ROOT / "datos" / "simulacion_hmi.csv"
    raw = leer_configuracion(source)
    result: dict[str, Any] = {"usar_ia": bool(raw.get("usar_ia", 0))}
    for key, (kind, _, _) in SIMULATION_FIELDS.items():
        result[key] = kind(raw[key])
    return result


def validate_simulation(payload: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    validated = dict(defaults)
    for key, (kind, low, high) in SIMULATION_FIELDS.items():
        if key not in payload:
            continue
        raw = payload[key]
        if isinstance(raw, bool):
            raise ValueError(f"Valor inválido para {key}")
        try:
            value = kind(float(raw)) if kind is int else round(float(raw), 2)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Valor numérico inválido para {key}") from error
        if not low <= value <= high:
            raise ValueError(f"{key} debe estar entre {low} y {high}")
        validated[key] = value
    return validated


def list_vision_profiles(data_root: Path) -> list[dict[str, Any]]:
    data_root = Path(data_root)
    default_dir = data_root / "modelos" / "cajas"
    if not (default_dir / "labels.txt").is_file():
        default_dir = APP_ROOT / "modelos" / "cajas"
    default_available = (default_dir / "labels.txt").is_file() and (default_dir / "keras_model.h5").is_file()
    profiles: list[dict[str, Any]] = [{
        "id": "default",
        "name": "Modelo base (demo por defecto)",
        "builtin": True,
        "available": default_available,
        "categories": _read_label_names(default_dir),
    }]

    versions_dir = data_root / "modelos" / "versiones"
    if versions_dir.is_dir():
        for entry in sorted(versions_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if not entry.is_dir() or not VERSION_ID_RE.fullmatch(entry.name):
                continue
            if not ((entry / "labels.txt").is_file() and (entry / "keras_model.h5").is_file()):
                continue
            name = f"Perfil entrenado ({entry.name[:8]})"
            meta_file = entry / "perfil.json"
            if meta_file.is_file():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    if isinstance(meta.get("name"), str) and meta["name"].strip():
                        name = meta["name"].strip()
                except (OSError, json.JSONDecodeError):
                    pass
            profiles.append({
                "id": entry.name,
                "name": name,
                "builtin": False,
                "available": True,
                "categories": _read_label_names(entry),
            })
    return profiles


def _read_label_names(model_dir: Path) -> list[str]:
    labels_file = model_dir / "labels.txt"
    if not labels_file.is_file():
        return []
    names = []
    for line in labels_file.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            parts = line.split(maxsplit=1)
            names.append(parts[1].strip() if len(parts) > 1 else parts[0].strip())
    return names


def resolve_vision_model_dir(data_root: Path, profile_id: str | None, *, app_root: Path = APP_ROOT) -> tuple[Path, bool]:
    """Return (model_directory, use_active_pointer) for the requested profile."""
    data_root = Path(data_root)
    if profile_id and profile_id != "default" and VERSION_ID_RE.fullmatch(profile_id):
        candidate = data_root / "modelos" / "versiones" / profile_id
        if (candidate / "labels.txt").is_file() and (candidate / "keras_model.h5").is_file():
            return candidate, False
    local_default = data_root / "modelos" / "cajas"
    if (local_default / "labels.txt").is_file():
        return local_default, False
    bundled = Path(app_root) / "modelos" / "cajas"
    if (bundled / "labels.txt").is_file():
        return bundled, False
    return local_default, False


def load_settings(data_root: Path, csv_path: Path | None = None) -> dict[str, Any]:
    try:
        defaults = simulation_defaults(csv_path)
    except (OSError, ValueError):
        defaults = simulation_defaults()
    result = {
        "simulation": dict(defaults),
        "vision": {
            "confidence_threshold": DEFAULT_CONFIDENCE_THRESHOLD,
            "active_profile": "default",
        },
        "ui": {
            "language": "es",
            "theme": "system",
        },
    }
    path = settings_path(data_root)
    if not path.is_file():
        return result
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return result
    if isinstance(saved.get("simulation"), dict):
        try:
            result["simulation"] = validate_simulation(saved["simulation"], defaults)
        except ValueError:
            pass
    if isinstance(saved.get("vision"), dict):
        v = saved["vision"]
        try:
            threshold = round(float(v.get("confidence_threshold", DEFAULT_CONFIDENCE_THRESHOLD)), 2)
            if 0.50 <= threshold <= 0.99:
                result["vision"]["confidence_threshold"] = threshold
        except (TypeError, ValueError):
            pass
        profile = str(v.get("active_profile", "default")).strip()
        if profile == "default" or VERSION_ID_RE.fullmatch(profile):
            result["vision"]["active_profile"] = profile
    if isinstance(saved.get("ui"), dict):
        ui = saved["ui"]
        lang = str(ui.get("language", "es")).strip().lower()
        if lang in VALID_LANGUAGES:
            result["ui"]["language"] = lang
        theme = str(ui.get("theme", "system")).strip().lower()
        if theme in VALID_THEMES:
            result["ui"]["theme"] = theme
    return result


def save_settings(data_root: Path, settings: dict[str, Any]) -> None:
    path = settings_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
