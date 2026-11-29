import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest


def test_disposition_contract():
    from autopack.nonconformance import validate_disposition

    data = {"action": "rework", "operator": " turn-01 ", "reason": " Replace the label "}
    assert validate_disposition(data) == ("rework", "turn-01", "Replace the label")
    for bad in (data | {"action": "release"}, data | {"reason": " "},
                data | {"operator": "x" * 81}, data | {"operator": True},
                data | {"approved": True}, data | {"reason": "\x00"}):
        with pytest.raises(ValueError):
            validate_disposition(bad)


@pytest.mark.skipif(not os.getenv("AUTOPACK_TEST_DSN"), reason="dedicated PostgreSQL test database required")
def test_rejected_and_review_boxes_are_held_with_one_audited_decision():
    from autopack.nonconformance import DispositionConflict
    from autopack.operations import Operations
    from autopack.quality import Inspection

    store = Operations(os.environ["AUTOPACK_TEST_DSN"])
    store.migrate()
    order_id = str(uuid4())
    store.create({"id": order_id, "colors": ["rojo"] * 3})
    with pytest.raises(DispositionConflict):
        store.record_disposition(order_id, 1, {"action": "scrap", "operator": "qa", "reason": "test"})
    order = store.run(order_id, {2: Inspection("reject", "missing_label"),
                                 3: Inspection("review", "ambiguous_label")})
    assert order["quality_pending"] == 2
    assert [row["position"] for row in store.quality_queue(order_id)] == [2, 3]
    data = {"action": "rework", "operator": "qa-01", "reason": "Apply a new label and reinspect"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(store.record_disposition, order_id, 2, data) for _ in range(2)]
        first, retry = (future.result() for future in futures)
    assert first == retry
    assert first["operator"] == "qa-01" and first["decided_at"].utcoffset().total_seconds() == 0
    with pytest.raises(DispositionConflict):
        store.record_disposition(order_id, 2, data | {"action": "scrap"})
    with pytest.raises(DispositionConflict):
        store.record_disposition(order_id, 1, data)
    with pytest.raises(LookupError):
        store.record_disposition(order_id, 4, data)
    final = store.order(order_id)
    assert final["quality_pending"] == 1
    assert (final["completed"], final["rejected"], final["review"]) == (1, 1, 1)
    assert final["cycles"][1]["inspection"]["reason"] == "missing_label"
    assert final["cycles"][1]["disposition"]["action"] == "rework"
