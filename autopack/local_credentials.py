"""Store a local PostgreSQL DSN protected with the current Windows account."""
from __future__ import annotations

import ctypes
import json
import os
from uuid import uuid4
from ctypes import wintypes
from pathlib import Path

from autopack.paths import get_local_data_root


def _default_config_path() -> Path:
    return get_local_data_root() / "postgres-connection.dpapi"


CONFIG_PATH = _default_config_path()


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _windows_api():
    if os.name != "nt":
        raise OSError("El almacenamiento cifrado de conexión requiere Windows.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt.CryptProtectData.argtypes = [ctypes.POINTER(_DataBlob), wintypes.LPCWSTR,
                                      ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                      wintypes.DWORD, ctypes.POINTER(_DataBlob)]
    crypt.CryptProtectData.restype = wintypes.BOOL
    crypt.CryptUnprotectData.argtypes = [ctypes.POINTER(_DataBlob), ctypes.c_void_p,
                                        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                        wintypes.DWORD, ctypes.POINTER(_DataBlob)]
    crypt.CryptUnprotectData.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    return crypt, kernel


def _blob(data: bytes):
    buffer = ctypes.create_string_buffer(data)
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))), buffer


def _quarantine_unreadable(path: Path) -> Path | None:
    """Preserve ciphertext that the current Windows account cannot decrypt."""
    if not path.is_file():
        return None
    backup = path.with_name(path.name + ".unreadable-" + uuid4().hex)
    try:
        path.replace(backup)
    except OSError:
        return None
    return backup


def _read_protected(path: Path) -> bytes | None:
    if not path.exists():
        return None
    crypt, kernel = _windows_api()
    source, source_buffer = _blob(path.read_bytes())
    plain = _DataBlob()
    if not crypt.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0,
                                    ctypes.byref(plain)):
        error_code = ctypes.get_last_error()
        backup = _quarantine_unreadable(path)
        message = "Windows no pudo descifrar la conexión PostgreSQL con esta cuenta."
        if backup is not None:
            message += f" El archivo cifrado original se conservó como {backup.name}."
        else:
            message += " El archivo original no se modificó."
        raise OSError(error_code, message)
    try:
        return ctypes.string_at(plain.pbData, plain.cbData)
    finally:
        kernel.LocalFree(plain.pbData)
        del source_buffer


def _write_protected(payload: bytes, path: Path) -> None:
    crypt, kernel = _windows_api()
    source, source_buffer = _blob(payload)
    protected = _DataBlob()
    if not crypt.CryptProtectData(ctypes.byref(source), "AutoPack PostgreSQL", None, None, None,
                                  0x1, ctypes.byref(protected)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(ctypes.string_at(protected.pbData, protected.cbData))
        os.replace(temporary, path)
    finally:
        kernel.LocalFree(protected.pbData)
        del source_buffer


def _connection_metadata(dsn: str) -> dict[str, str]:
    from psycopg.conninfo import conninfo_to_dict

    values = conninfo_to_dict(dsn)
    host = values.get("host") or "localhost"
    port = values.get("port") or "5432"
    database = values.get("dbname") or "postgres"
    user = values.get("user") or ""
    return {"host": host, "port": port, "database": database, "user": user,
            "label": f"{database} — {user}@{host}:{port}"}


def _decode_connections(payload: bytes | None) -> list[dict[str, str]]:
    if not payload:
        return []
    try:
        saved = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        # Migrate the previous encrypted single-DSN format on the next save.
        dsn = payload.decode("utf-8")
        return [{"id": "saved-1", "dsn": dsn, **_connection_metadata(dsn)}]
    if not isinstance(saved, dict) or saved.get("version") != 1 or not isinstance(saved.get("connections"), list):
        raise ValueError("El archivo local de conexiones no tiene un formato válido.")
    return [item for item in saved["connections"]
            if isinstance(item, dict) and isinstance(item.get("id"), str)
            and isinstance(item.get("dsn"), str)]


def save_dsn(dsn: str, path: Path | None = None, preserve_id: str | None = None) -> None:
    target = path if path is not None else _default_config_path()
    connections = _decode_connections(_read_protected(target))
    previous = next((item for item in connections if item["dsn"] == dsn), None)
    record = {"id": previous["id"] if previous else uuid4().hex,
              "dsn": dsn, **_connection_metadata(dsn)}
    remaining = [item for item in connections if item["dsn"] != dsn]
    preserved = next((item for item in remaining if item["id"] == preserve_id), None)
    if preserved and preserved["id"] != record["id"]:
        remaining = [item for item in remaining if item["id"] != preserve_id]
        connections = [record, preserved, *remaining][:5]
    else:
        connections = [record, *remaining][:5]
    payload = json.dumps({"version": 1, "connections": connections}, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    _write_protected(payload, target)


def load_dsn(path: Path | None = None) -> str | None:
    target = path if path is not None else _default_config_path()
    connections = _decode_connections(_read_protected(target))
    return connections[0]["dsn"] if connections else None


def list_connections(path: Path | None = None) -> list[dict[str, str]]:
    target = path if path is not None else _default_config_path()
    return [{key: value for key, value in item.items() if key != "dsn"}
            for item in _decode_connections(_read_protected(target))]


def load_connection(connection_id: str, path: Path | None = None) -> str | None:
    target = path if path is not None else _default_config_path()
    return next((item["dsn"] for item in _decode_connections(_read_protected(target))
                 if item["id"] == connection_id), None)


def forget_dsn(path: Path | None = None, connection_id: str | None = None) -> None:
    target = path if path is not None else _default_config_path()
    if connection_id is None:
        target.unlink(missing_ok=True)
        return
    connections = [item for item in _decode_connections(_read_protected(target))
                   if item["id"] != connection_id]
    if not connections:
        target.unlink(missing_ok=True)
        return
    payload = json.dumps({"version": 1, "connections": connections}, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    _write_protected(payload, target)
