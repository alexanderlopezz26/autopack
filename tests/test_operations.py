import os
from uuid import uuid4

import pytest


def test_order_contract_rejects_invalid_and_distinguishes_box_identity():
    from autopack.operations import validate_order

    ref = str(uuid4())
    assert validate_order({"id": ref, "colors": ["rojo", "rojo"]}) == (ref, ["rojo", "rojo"])
    for colors in ([], "rojo", ["nada"], ["rojo"] * 101, [True]):
        with pytest.raises(ValueError):
            validate_order({"id": ref, "colors": colors})


@pytest.mark.skipif(not os.getenv("AUTOPACK_TEST_DSN"), reason="dedicated PostgreSQL test database required")
def test_order_closes_once_and_recovers_interrupted_cycle():
    from autopack.operations import Operations
    from autopack.quality import Inspection

    store = Operations(os.environ["AUTOPACK_TEST_DSN"])
    store.migrate()
    store.check_schema()
    first = str(uuid4())
    data = {"id": first, "colors": ["azul", "azul", "rojo"]}
    store.create(data)
    assert store.create(data)["pending"] == 3
    with pytest.raises(ValueError):
        store.create(data | {"colors": ["rojo"]})
    order = store.run(first, {2: Inspection("reject", "misplaced_label", "azul")})
    assert order["status"] == "closed"
    assert (order["completed"], order["rejected"], order["pending"]) == (2, 1, 0)
    assert len({cycle["id"] for cycle in order["cycles"]}) == 3
    assert order["cycles"][1]["inspection"]["reason"] == "misplaced_label"
    assert store.run(first) == order
    assert store.events(first)

    second = str(uuid4())
    store.create({"id": second, "colors": ["rojo", "verde"]})
    with store.connect() as connection:
        connection.execute("UPDATE orders SET status = 'running' WHERE id = %s", (second,))
        connection.execute("UPDATE cycles SET status = 'running', started_at = now() "
                           "WHERE order_id = %s AND position = 1", (second,))
    recovered = store.recover(second)
    assert recovered["status"] == "aborted"
    assert (recovered["completed"], recovered["aborted"], recovered["pending"]) == (0, 1, 1)
    assert store.run(second) == recovered
