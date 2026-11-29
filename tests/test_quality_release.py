import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from autopack.quality import Inspection
from test_reinspection import png


def test_release_requires_an_approver_and_a_reason():
    from autopack.nonconformance import validate_release

    data = {"approver": " QA lead ", "reason": " Label verified "}
    assert validate_release(data) == ("QA lead", "Label verified")
    for invalid in (data | {"approver": False}, data | {"reason": ""},
                    data | {"reason": "x" * 501}, data | {"release": True}):
        with pytest.raises(ValueError):
            validate_release(invalid)


@pytest.mark.skipif(not os.getenv("AUTOPACK_TEST_DSN"), reason="dedicated PostgreSQL test database required")
def test_only_conforming_rework_can_be_released_once_without_a_new_cycle():
    import psycopg

    from autopack.nonconformance import DispositionConflict
    from autopack.operations import Operations

    store = Operations(os.environ["AUTOPACK_TEST_DSN"])
    store.migrate()
    order_id = str(uuid4())
    store.create({"id": order_id, "colors": ["rojo"] * 3})
    store.run(order_id, {2: Inspection("reject", "missing_label"), 3: Inspection("reject", "misplaced_label")})
    for position, action in ((2, "rework"), (3, "scrap")):
        store.record_disposition(order_id, position, {"action": action, "operator": "qa", "reason": "test"})
    data = {"approver": "qa-lead", "reason": "Replacement label verified"}
    failed = store.record_reinspection(order_id, 2, "qa", png("missing"))
    for position in (1, 2, 3):
        with pytest.raises(DispositionConflict):
            store.record_release(order_id, position, data)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with store.connect() as db:
            db.execute("INSERT INTO quality_releases (reinspection_id, approver, reason) VALUES (%s, %s, %s)",
                       (failed["id"], data["approver"], data["reason"]))
    accepted = store.record_reinspection(order_id, 2, "qa", png("correct"))
    assert [row["position"] for row in store.release_queue(order_id)] == [2]
    original_events = store.events(order_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(store.record_release, order_id, 2, data) for _ in range(2)]
        first, retry = (result.result() for result in results)
    assert first == retry
    assert first["reinspection_id"] == accepted["id"]
    with pytest.raises(DispositionConflict):
        store.record_release(order_id, 2, data | {"reason": "Different decision"})
    final = store.order(order_id)
    assert final["release_pending"] == 0 and final["released"] == 1
    assert final["completed"] == 1 and final["rejected"] == 2
    assert len(final["cycles"]) == 3 and store.events(order_id) == original_events
    assert final["cycles"][1]["release"]["approver"] == "qa-lead"
    assert not store.release_queue(order_id)
