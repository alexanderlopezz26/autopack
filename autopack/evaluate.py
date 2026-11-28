"""Evaluate HSV geometry and the original CNN on a grouped capture manifest."""

import argparse
import csv
import hashlib
import json
import math
import platform
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter_ns

from autopack.quality import inspect_label


COLORS = {"nada", "sin_etiqueta", "rojo", "azul", "verde"}
DEFECTS = {"ok", "missing_label", "misplaced_label", "review"}
FIELDS = {"image", "session", "box", "condition", "split", "color", "defect"}


def capture_manifest(path):
    rows = []
    root = path.resolve().parent
    groups = {}
    hashes = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if set(reader.fieldnames or []) != FIELDS or len(reader.fieldnames) != len(FIELDS):
            raise ValueError("Capture manifest requires " + ", ".join(sorted(FIELDS)))
        for row in reader:
            if set(row) != FIELDS or not all(row.values()):
                raise ValueError(f"Missing or unexpected fields on line {reader.line_num}")
            if row["split"] not in {"develop", "tune", "test"} or row["color"] not in COLORS or row["defect"] not in DEFECTS:
                raise ValueError(f"Unsupported split or annotation on line {reader.line_num}")
            for field in ("session", "box"):
                if groups.setdefault((field, row[field]), row["split"]) != row["split"]:
                    raise ValueError(f"Capture {field} appears in more than one split")
            image = (root / row["image"]).resolve()
            if not image.is_relative_to(root) or not image.is_file():
                raise ValueError(f"Invalid image path on line {reader.line_num}")
            with image.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            if digest in hashes:
                raise ValueError(f"Duplicate image content on line {reader.line_num}")
            hashes.add(digest)
            rows.append(row | {"path": image})
    return rows


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def summary(observations, *, rejected="review"):
    labels = sorted({label for truth, prediction, _ in observations for label in (truth, prediction)})
    counts = Counter((truth, prediction) for truth, prediction, _ in observations)
    matrix = {truth: {pred: counts[truth, pred] for pred in labels} for truth in labels}
    classes = {}
    for label in labels:
        support = sum(matrix[label].values())
        predicted = sum(row[label] for row in matrix.values())
        correct = matrix[label][label]
        classes[label] = {"support": support, "predicted": predicted,
                          "precision": ratio(correct, predicted), "recall": ratio(correct, support),
                          "f1": ratio(2 * correct, support + predicted)}
    latencies = sorted(latency for _, _, latency in observations)
    coverage = [truth == pred for truth, pred, _ in observations if pred != rejected]
    f1 = [metrics["f1"] for metrics in classes.values() if metrics["support"]]
    return {"samples": len(observations), "matrix": matrix, "by_class": classes,
            "macro_f1": ratio(sum(f1), len(f1)),
            "coverage": ratio(len(coverage), len(observations)),
            "error_among_covered": ratio(coverage.count(False), len(coverage)),
            "latency_ms": {name: latencies[math.ceil(p * len(latencies)) - 1] if latencies else None
                           for name, p in (("p50", 0.50), ("p95", 0.95))}}


def defect_rates(observations):
    defect = {"missing_label", "misplaced_label"}
    false_accepts = sum(truth in defect and pred == "ok" for truth, pred, _ in observations)
    false_rejects = sum(truth == "ok" and pred in defect for truth, pred, _ in observations)
    defect_count = sum(truth in defect for truth, _, _ in observations)
    ok_count = sum(truth == "ok" for truth, _, _ in observations)
    return {"false_accepts": false_accepts, "defective_samples": defect_count,
            "false_accept_rate": ratio(false_accepts, defect_count),
            "false_rejects": false_rejects, "conforming_samples": ok_count,
            "false_reject_rate": ratio(false_rejects, ok_count)}


def evaluate(rows, model_folder=None):
    import cv2

    model = None
    if model_folder:
        from autopack.vision import ModeloCajas
        model = ModeloCajas(model_folder, use_active=False)
    results = defaultdict(lambda: defaultdict(list))
    for row in rows:
        bgr = cv2.imread(str(row["path"]))
        if bgr is None:
            raise ValueError(f"Cannot decode {row['image']}")
        tick = perf_counter_ns()
        result = inspect_label(bgr)
        hsv_ms = (perf_counter_ns() - tick) / 1e6
        prediction = "ok" if result.decision == "accept" else result.reason if result.decision == "reject" else "review"
        results["hsv_color"][row["condition"]].append((row["color"], result.color or "review", hsv_ms))
        results["hsv_defect"][row["condition"]].append((row["defect"], prediction, hsv_ms))
        if model:
            tick = perf_counter_ns()
            label, confidence = model.predecir(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            cnn_ms = (perf_counter_ns() - tick) / 1e6
            results["cnn_color"][row["condition"]].append(
                (row["color"], label if confidence >= 0.80 else "review", cnn_ms))
    report = {}
    for name, conditions in results.items():
        total = [item for observations in conditions.values() for item in observations]
        overall = summary(total)
        if name == "hsv_defect":
            overall.update(defect_rates(total))
        report[name] = {"overall": overall,
                        "conditions": {condition: summary(items) for condition, items in conditions.items()}}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--split", choices=("develop", "tune", "test"), required=True)
    parser.add_argument("--original-model", type=Path)
    args = parser.parse_args()
    rows = [row for row in capture_manifest(args.manifest) if row["split"] == args.split]
    if not rows:
        parser.error("No images in the requested split")
    meta = {"split": args.split, "python": platform.python_version(), "machine": platform.machine(),
            "hsv_version": "hsv-geometry-1", "cnn_threshold": 0.80 if args.original_model else None,
            "sessions": len({row["session"] for row in rows}), "boxes": len({row["box"] for row in rows})}
    if args.original_model:
        with (args.original_model / "keras_model.h5").open("rb") as source:
            meta["model_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
    print(json.dumps({"metadata": meta, "metrics": evaluate(rows, args.original_model)}, indent=2))


if __name__ == "__main__":
    main()
