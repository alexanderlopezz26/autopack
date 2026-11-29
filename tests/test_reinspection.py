import base64
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import cv2
import numpy as np
import pytest

from autopack.demo_images import DEMO_LABELS, draw_box
from autopack.quality import Inspection


def png(label):
    ok, encoded = cv2.imencode(".png", draw_box(DEMO_LABELS[label]))
    assert ok
    return base64.b64encode(encoded).decode("ascii")


def test_image_evidence_validates_format_and_decodes_detector_output():
    from autopack.nonconformance import reinspection_evidence

    digest, inspection = reinspection_evidence(png("correct"))
    assert len(digest) == 64
    assert inspection.decision == "accept"
    oversized = bytearray(base64.b64decode(png("correct")))
    oversized[16:24] = struct.pack(">II", 4000, 4000)
    rgba = cv2.cvtColor(draw_box(DEMO_LABELS["correct"]), cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = np.uint8(127)
    _, transparent = cv2.imencode(".png", rgba)
    for bad in ("%%%invalid", base64.b64encode(b"not a PNG").decode(),
                base64.b64encode(oversized).decode(), base64.b64encode(transparent).decode()):
        with pytest.raises(ValueError):
            reinspection_evidence(bad)


@pytest.mark.skipif(not os.getenv("AUTOPACK_TEST_DSN"), reason="dedicated PostgreSQL test database required")
def test_reinspection_records_failure_then_pass_without_releasing_the_box():
    from autopack.nonconformance import DispositionConflict
    from autopack.operations import Operations

    store = Operations(os.environ["AUTOPACK_TEST_DSN"])
    store.migrate()
    order_id = str(uuid4())
    store.create({"id": order_id, "colors": ["rojo", "rojo", "rojo", "azul"]})
    store.run(order_id, {2: Inspection("reject", "missing_label"),
                         3: Inspection("reject", "missing_label"),
                         4: Inspection("review", "ambiguous_label")})
    with pytest.raises(DispositionConflict):
        store.record_reinspection(order_id, 2, "qa-01", png("correct"))
    for position, action in ((2, "rework"), (3, "scrap"), (4, "rework")):
        store.record_disposition(order_id, position, {"action": action, "operator": "qa-01", "reason": "test"})
    with pytest.raises(DispositionConflict):
        store.record_reinspection(order_id, 3, "qa-01", png("correct"))
    assert store.record_reinspection(order_id, 2, "qa-01", png("missing"))["decision"] == "reject"
    wrong_color = store.record_reinspection(order_id, 4, "qa-01", png("correct"))
    assert wrong_color["inspection"]["reason"] == "unexpected_label_color"
    assert wrong_color["decision"] == "review"
    evidence = png("correct")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(store.record_reinspection, order_id, 2, "qa-01", evidence) for _ in range(2)]
        first, retry = (future.result() for future in futures)
    assert first == retry
    assert first["decision"] == "accept"
    with pytest.raises(DispositionConflict):
        store.record_reinspection(order_id, 2, "qa-01", png("tilted"))
    final = store.order(order_id)
    assert (final["completed"], final["rejected"], final["review"]) == (1, 2, 1)
    assert final["rework_pending"] == 1
    assert [entry["decision"] for entry in final["cycles"][1]["reinspections"]] == ["reject", "accept"]
    assert [entry["position"] for entry in store.rework_queue(order_id)] == [4]
