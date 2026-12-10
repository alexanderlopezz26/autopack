"""Validation for recorded quality dispositions."""

import base64
import hashlib
import struct


MAX_EVIDENCE_BYTES = 1024 * 1024
MAX_REINSPECTION_REQUEST = 4 * ((MAX_EVIDENCE_BYTES + 2) // 3) + 4096
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class DispositionConflict(Exception):
    """The original cycle or existing decision prevents the requested action."""


def validate_disposition(data):
    if set(data) != {"action", "operator", "reason"}:
        raise ValueError("Indica una acción, un operador y un motivo.")
    action, operator, reason = (data[field] for field in ("action", "operator", "reason"))
    if action not in ("rework", "scrap"):
        raise ValueError("La acción debe ser retrabajo o descarte.")
    operator = validate_operator(operator)
    return action, operator, validate_reason(reason)


def validate_release(data):
    if set(data) != {"approver", "reason"}:
        raise ValueError("Indica quién aprueba la liberación y el motivo.")
    return validate_operator(data["approver"]), validate_reason(data["reason"])


def validate_reason(reason):
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500 or not reason.isprintable():
        raise ValueError("El motivo debe tener entre 1 y 500 caracteres imprimibles.")
    return reason.strip()


def validate_operator(operator):
    if not isinstance(operator, str) or not 1 <= len(operator.strip()) <= 80 or not operator.isprintable():
        raise ValueError("El operador debe tener entre 1 y 80 caracteres imprimibles.")
    return operator.strip()


def pixel_png(data):
    if len(data) < 33 or not data.startswith(PNG_SIGNATURE) or data[8:16] != b"\x00\x00\x00\x0dIHDR":
        raise ValueError("Selecciona una imagen PNG válida.")
    width, height = struct.unpack_from(">II", data, 16)
    if not 100 <= min(width, height) or max(width, height) > 4096 or width * height > 2_500_000:
        raise ValueError("Usa una imagen de al menos 100 × 100 px y hasta 2,5 megapíxeles.")

    # Keep pixel chunks only so native decoding never expands compressed metadata.
    chunks = [PNG_SIGNATURE]
    offset = len(PNG_SIGNATURE)
    while offset + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + size + 12
        if end > len(data):
            break
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            chunks.append(data[offset:end])
        elif not kind[0] & 32:
            break
        if kind == b"IEND" and size == 0 and end == len(data):
            return b"".join(chunks)
        offset = end
    raise ValueError("El archivo PNG está incompleto o tiene un formato no admitido.")


def reinspection_evidence(encoded):
    from autopack.quality_vision import inspect_image

    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_EVIDENCE_BYTES + 2) // 3):
        raise ValueError("Selecciona un PNG de hasta 1 MiB.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise ValueError("La imagen debe enviarse como PNG en base64.") from None
    if len(data) > MAX_EVIDENCE_BYTES:
        raise ValueError("Selecciona un PNG de hasta 1 MiB.")
    pixels = pixel_png(data)
    import cv2
    import numpy as np

    try:
        image = cv2.imdecode(np.frombuffer(pixels, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    except cv2.error:
        raise ValueError("No se pudo leer la imagen PNG.") from None
    if image is None:
        raise ValueError("No se pudo leer la imagen PNG.")
    if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] not in (3, 4):
        raise ValueError("Selecciona un PNG a color de 8 bits por canal.")
    if image.shape[2] == 4 and not np.all(image[:, :, 3] == 255):
        raise ValueError("Selecciona un PNG sin zonas transparentes.")
    return hashlib.sha256(data).hexdigest(), inspect_image(image[:, :, :3])
