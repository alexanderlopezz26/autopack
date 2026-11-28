import json
from datetime import UTC, datetime, timedelta

import pytest


def test_bench_contract_rejects_cross_source_duplicates_and_invalid_sequence():
    from autopack.mqtt_gateway import bench_event, bench_ack

    topic = "autopack/bench/bench-01/events"
    raw = {"v": 1, "boot": "aabbccddeeff0011", "seq": 4, "kind": "press"}
    assert bench_event(topic, json.dumps(raw).encode()) == ("bench-01", raw["boot"], 4)
    assert bench_ack(raw["boot"], 4, True) == "aabbccddeeff0011:4:stored"
    for bad in (raw | {"seq": True}, raw | {"seq": 0}, raw | {"v": 2}, raw | {"kind": "motion"}):
        with pytest.raises(ValueError):
            bench_event(topic, json.dumps(bad).encode())
    with pytest.raises(ValueError):
        bench_event("autopack/cell-01/events", json.dumps(raw).encode())


def test_command_validates_expiry_and_action():
    from autopack.mqtt_gateway import snapshot_command

    now = datetime.now(UTC)
    command = {"v": 1, "id": "6f50aff8-2ebe-4f35-8071-ff5f3a21fc42",
               "action": "snapshot", "expires_at": (now + timedelta(seconds=10)).isoformat()}
    assert snapshot_command(json.dumps(command).encode(), now)[1] == "ready"
    assert snapshot_command(json.dumps(command | {"expires_at": now.isoformat()}).encode(), now)[1] == "expired"
    with pytest.raises(ValueError):
        snapshot_command(json.dumps(command | {"action": "start"}).encode(), now)
