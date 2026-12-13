"""Run a local aMQTT broker with password authentication and topic ACLs."""

import argparse
import asyncio
import ipaddress
import secrets
from pathlib import Path

from autopack.paths import get_local_data_root

from amqtt.broker import Broker
from pwdlib import PasswordHash


CELL = "autopack/cell-01"
BENCH = "autopack/bench/bench-01"
ACCOUNTS = ("gateway", "operator", "bench-01")


def broker_config(host, port, password_file):
    address = ipaddress.IPv4Address(host)
    private_networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if not address.is_loopback and not any(address in ipaddress.ip_network(net) for net in private_networks):
        raise ValueError("Use loopback or a private address on the isolated bench LAN")
    return {
        "listeners": {"default": {"type": "tcp", "bind": f"{host}:{port}", "max_connections": 12}},
        "plugins": {
            "amqtt.plugins.authentication.FileAuthPlugin": {"password_file": str(password_file)},
            "amqtt.plugins.topic_checking.TopicAccessControlListPlugin": {
                "acl": {
                    "gateway": [f"{CELL}/commands", "autopack/bench/+/events"],
                    "operator": [f"{CELL}/{name}" for name in ("state", "telemetry", "acks", "events", "availability")]
                                + [f"{BENCH}/availability"],
                    "bench-01": [f"{BENCH}/acks"],
                },
                "publish_acl": {
                    "gateway": [f"{CELL}/{name}" for name in ("state", "telemetry", "acks", "events", "availability")]
                               + ["autopack/bench/+/acks"],
                    "operator": [f"{CELL}/commands"],
                    "bench-01": [f"{BENCH}/events", f"{BENCH}/availability"],
                },
            },
        },
    }


def initialize_credentials(directory):
    directory.mkdir(parents=True, exist_ok=False)
    hasher = PasswordHash.recommended()
    with (directory / "passwd").open("x", encoding="utf-8") as password_file:
        for user in ACCOUNTS:
            password = secrets.token_urlsafe(32)
            (directory / f"{user}.secret").write_text(password, encoding="utf-8")
            password_file.write(f"{user}:{hasher.hash(password)}\n")


async def run(host, port, password_file):
    broker = Broker(broker_config(host, port, password_file))
    await broker.start()
    try:
        await asyncio.Event().wait()
    finally:
        await broker.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("init", "serve"))
    parser.add_argument("--directory", type=Path, default=get_local_data_root() / "mqtt")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()
    if args.mode == "init":
        initialize_credentials(args.directory)
    else:
        try:
            asyncio.run(run(args.host, args.port, args.directory / "passwd"))
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
