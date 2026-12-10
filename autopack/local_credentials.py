"""Store a local PostgreSQL DSN protected with the current Windows account."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from pathlib import Path


CONFIG_PATH = Path(__file__).resolve().parent.parent / ".autopack-local" / "postgres-connection.dpapi"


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


def save_dsn(dsn: str, path: Path = CONFIG_PATH) -> None:
    crypt, kernel = _windows_api()
    source, source_buffer = _blob(dsn.encode("utf-8"))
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


def load_dsn(path: Path = CONFIG_PATH) -> str | None:
    if not path.exists():
        return None
    crypt, kernel = _windows_api()
    source, source_buffer = _blob(path.read_bytes())
    plain = _DataBlob()
    if not crypt.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0,
                                    ctypes.byref(plain)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(plain.pbData, plain.cbData).decode("utf-8")
    finally:
        kernel.LocalFree(plain.pbData)
        del source_buffer


def forget_dsn(path: Path = CONFIG_PATH) -> None:
    path.unlink(missing_ok=True)
