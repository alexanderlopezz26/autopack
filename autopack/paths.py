"""Centralized paths for immutable application files and per-user AutoPack data."""
from __future__ import annotations

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]


def _configured_root() -> Path | None:
    value = os.environ.get("AUTOPACK_DATA_DIR", "").strip()
    if not value:
        return None
    return Path(value).expanduser().resolve()


def get_data_root() -> Path:
    """Return the persistent data root, preserving source-tree behavior in development.

    The portable launcher sets AUTOPACK_DATA_DIR to a per-user folder outside the
    portable application directory. A direct development run keeps using the
    repository root for legacy compatibility.
    """
    return _configured_root() or APP_ROOT


def get_local_data_root() -> Path:
    """Return user-local configuration storage.

    In portable mode this is the selected persistent data directory. In a source
    checkout it remains under .autopack-local, where DPAPI credentials already live.
    """
    return _configured_root() or (APP_ROOT / ".autopack-local")


def ensure_portable_keras_home(data_root: Path | None = None) -> Path:
    """Ensure KERAS_HOME points to a writable folder inside AutoPack's data directory.

    Prevents TensorFlow/Keras from failing with PermissionError when the OS user
    profile's ~/.keras directory is locked or non-portable.
    """
    existing = os.environ.get("KERAS_HOME", "").strip()
    if existing:
        target = Path(existing).expanduser()
    else:
        base = Path(data_root) if data_root is not None else get_local_data_root()
        target = base / "cache" / "keras"
        os.environ["KERAS_HOME"] = str(target)
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return target
