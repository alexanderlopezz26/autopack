"""Read-only OPC UA mirror of the local HMI runtime."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

from asyncua import Client, Server, ua

from autopack.runtime import read_runtime

NAMESPACE = "urn:autopack:cell-01"
ENDPOINT = "opc.tcp://127.0.0.1:4840/autopack/"
FIELDS = {
    "MachineState": ("APAGADO", ua.VariantType.String),
    "PackMLState": ("STOPPED", ua.VariantType.String),
    "ExecutionSource": ("simulated", ua.VariantType.String),
    "EntrySensor": (False, ua.VariantType.Boolean),
    "GripADC": (0, ua.VariantType.UInt16),
    "CompletedBoxes": (0, ua.VariantType.UInt64),
    "CycleId": ("", ua.VariantType.String),
    "ActiveFault": ("", ua.VariantType.String),
    "SensorsJSON": ("{}", ua.VariantType.String),
    "ActuatorsJSON": ("{}", ua.VariantType.String),
    "UpdatedAt": ("", ua.VariantType.String),
    "Fresh": (False, ua.VariantType.Boolean),
    "Snapshot": ("{}", ua.VariantType.String),
}


class OpcUaMirror:
    def __init__(self, endpoint=ENDPOINT):
        if urlsplit(endpoint).hostname != "127.0.0.1":
            raise ValueError("Use the loopback address for the local OPC UA mirror")
        self.endpoint = endpoint
        self.server = Server()
        self.nodes = {}
        self.last = None

    async def initialize(self):
        await self.server.init()
        self.server.set_endpoint(self.endpoint)
        self.server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        self.server.set_identity_tokens([ua.AnonymousIdentityToken])
        index = await self.server.register_namespace(NAMESPACE)
        cell = await self.server.nodes.objects.add_object(index, "AutoPackCell")
        for name, (initial, kind) in FIELDS.items():
            self.nodes[name] = await cell.add_variable(ua.NodeId(name, index), name, initial, kind)

    async def publish(self, snapshot):
        if snapshot is not None:
            self.last = snapshot.copy()
        if self.last is None:
            return
        values = self.last.copy()
        age = (datetime.now(UTC) - datetime.fromisoformat(values["UpdatedAt"])).total_seconds()
        values["Fresh"] = snapshot is not None and 0 <= age <= 2
        values["Snapshot"] = json.dumps(values)
        for name, value in values.items():
            await self.nodes[name].write_value(value, FIELDS[name][1])


async def serve(endpoint, hmi_port):
    mirror = OpcUaMirror(endpoint)
    await mirror.initialize()
    async with mirror.server:
        while True:
            try:
                state = await asyncio.to_thread(read_runtime, hmi_port)
            except (OSError, ValueError):
                state = None
            await mirror.publish(state)
            await asyncio.sleep(0.2)


async def read_once(endpoint):
    async with Client(endpoint, timeout=4) as client:
        index = await client.get_namespace_index(NAMESPACE)
        return await client.get_node(ua.NodeId("Snapshot", index)).read_value()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("serve", "read"))
    parser.add_argument("--endpoint", default=ENDPOINT)
    parser.add_argument("--hmi-port", type=int, default=8765)
    args = parser.parse_args()
    if args.mode == "serve":
        try:
            asyncio.run(serve(args.endpoint, args.hmi_port))
        except KeyboardInterrupt:
            pass
    else:
        print(asyncio.run(read_once(args.endpoint)))


if __name__ == "__main__":
    main()
