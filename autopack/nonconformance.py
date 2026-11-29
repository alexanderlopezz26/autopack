"""Validation for recorded quality dispositions."""


class DispositionConflict(Exception):
    """The original cycle or existing decision prevents the requested action."""


def validate_disposition(data):
    if set(data) != {"action", "operator", "reason"}:
        raise ValueError("Indica una acción, un operador y un motivo.")
    action, operator, reason = (data[field] for field in ("action", "operator", "reason"))
    if action not in ("rework", "scrap"):
        raise ValueError("La acción debe ser retrabajo o descarte.")
    if not isinstance(operator, str) or not 1 <= len(operator.strip()) <= 80 or not operator.isprintable():
        raise ValueError("El operador debe tener entre 1 y 80 caracteres imprimibles.")
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500 or not reason.isprintable():
        raise ValueError("El motivo debe tener entre 1 y 500 caracteres imprimibles.")
    return action, operator.strip(), reason.strip()
