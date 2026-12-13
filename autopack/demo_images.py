"""Generate controlled label fixtures for the software demo."""

import argparse
from pathlib import Path

from autopack.paths import get_local_data_root

import cv2
import numpy as np


DEMO_LABELS = {
    "correct": ((160, 120), (64, 31), 0),
    "missing": None,
    "shifted": ((205, 120), (64, 31), 0),
    "tilted": ((160, 120), (64, 31), 22),
}


def draw_box(label=None, *, box=True):
    image = np.full((240, 320, 3), 25, dtype=np.uint8)
    if box:
        cv2.rectangle(image, (24, 19), (295, 220), (65, 137, 192), -1)
    if label:
        vertices = cv2.boxPoints(label).astype(np.int32)
        cv2.fillConvexPoly(image, vertices, (15, 15, 230))
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=get_local_data_root() / "demo-images")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for name, label in DEMO_LABELS.items():
        if not cv2.imwrite(str(args.output / f"{name}.png"), draw_box(label)):
            raise OSError(f"Could not write fixture {name}")
    print(args.output)


if __name__ == "__main__":
    main()
