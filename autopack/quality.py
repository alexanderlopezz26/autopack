"""Color and label geometry for a front-facing box in a fixed camera fixture."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Inspection:
    decision: str
    reason: str
    color: str | None = None
    version: str = "hsv-geometry-1"


def inspect_label(bgr):
    import cv2

    if bgr is None or bgr.ndim != 3 or bgr.shape[2] != 3 or min(bgr.shape[:2]) < 100:
        return Inspection("review", "invalid_image")
    height, width = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    area = height * width
    cardboard = cv2.inRange(hsv, (8, 45, 65), (35, 220, 245))
    inner = cardboard[height//8:7*height//8, width//8:7*width//8]
    if cv2.countNonZero(inner) < 0.65 * inner.size:
        return Inspection("review", "box_not_confirmed")

    masks = {
        "rojo": cv2.bitwise_or(cv2.inRange(hsv, (0, 145, 85), (7, 255, 255)),
                             cv2.inRange(hsv, (170, 145, 85), (179, 255, 255))),
        "verde": cv2.inRange(hsv, (39, 125, 65), (85, 255, 255)),
        "azul": cv2.inRange(hsv, (94, 125, 65), (135, 255, 255)),
    }
    candidates = []
    for color, mask in masks.items():
        mask[:height//8] = mask[7*height//8:] = 0
        mask[:, :width//8] = mask[:, 7*width//8:] = 0
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        candidates.extend((color, contour) for contour in contours if cv2.contourArea(contour) >= area * 0.002)
    if not candidates:
        return Inspection("reject", "missing_label", "sin_etiqueta")
    if len(candidates) != 1:
        return Inspection("review", "ambiguous_label")

    color, contour = candidates[0]
    (x, y), (side_a, side_b), angle = cv2.minAreaRect(contour)
    rect_area = side_a * side_b
    if (not area * 0.012 <= rect_area <= area * 0.065
            or min(side_a, side_b) == 0
            or max(side_a, side_b) / min(side_a, side_b) < 1.35
            or cv2.contourArea(contour) / rect_area < 0.78):
        return Inspection("review", "ambiguous_label", color)
    angle = ((angle + (90 if side_b > side_a else 0) + 90) % 180) - 90
    if abs(x / width - 0.5) > 0.08 or abs(y / height - 0.5) > 0.08 or abs(angle) > 12:
        return Inspection("reject", "misplaced_label", color)
    return Inspection("accept", "within_tolerance", color)
