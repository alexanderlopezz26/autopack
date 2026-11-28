import asyncio
import socket
from datetime import UTC, datetime, timedelta

import pytest
from asyncua import Client, ua


def test_opcua_reads_runtime_and_reports_stale(tmp_path):
    from autopack.hmi import SistemaHMI
    from autopack.ot import NAMESPACE, OpcUaMirror
    from autopack.runtime import runtime_snapshot

    async def exercise():
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        endpoint = f"opc.tcp://127.0.0.1:{port}/autopack/"
        system = SistemaHMI(tmp_path)
        mirror = OpcUaMirror(endpoint)
        await mirror.initialize()
        async with mirror.server:
            async with Client(endpoint) as client:
                index = await client.get_namespace_index(NAMESPACE)
                state = client.get_node(ua.NodeId("MachineState", index))
                grip = client.get_node(ua.NodeId("GripADC", index))
                fresh = client.get_node(ua.NodeId("Fresh", index))
                assert not await fresh.read_value()
                system.iniciar("test")
                system.entradas({"cliente": "test", "version": system.version,
                                 "ir": dict.fromkeys(system.IRS, True),
                                 "presion": 950, "etiqueta": "rojo"})
                snapshot = runtime_snapshot(system)
                await mirror.publish(snapshot)
                assert await state.read_value() == "CLASIFICAR"
                assert await grip.read_value() == 950
                assert await fresh.read_value()
                snapshot["UpdatedAt"] = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
                await mirror.publish(snapshot)
                assert not await fresh.read_value()
                with pytest.raises(ua.UaStatusCodeError):
                    await state.write_value("changed")
            async with Client(endpoint) as client:
                index = await client.get_namespace_index(NAMESPACE)
                assert not await client.get_node(ua.NodeId("Fresh", index)).read_value()
        system.cerrar()

    asyncio.run(exercise())
