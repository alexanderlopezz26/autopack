"""Send a virtual button press and wait for a correlated application ACK."""

import argparse
import json
import secrets
from queue import Empty, Queue
from threading import Event

from autopack.mqtt_gateway import BENCH, configured_client


def press(host, port, boot, sequence, device="bench-01"):
    scope = f"{BENCH}/{device}"
    prefix = f"{boot}:{sequence}:"
    subscribed = Event()
    replies = Queue(maxsize=2)
    client = configured_client(f"{device}-emulator")

    def on_connect(connection, userdata, flags, reason, properties):
        if not reason.is_failure:
            connection.subscribe(f"{scope}/acks", qos=1)

    def on_subscribe(connection, userdata, mid, reasons, properties):
        if reasons and not reasons[0].is_failure:
            subscribed.set()

    def on_message(connection, userdata, message):
        result = message.payload.decode("ascii", errors="replace")
        if result in (prefix + "stored", prefix + "duplicate") and not replies.full():
            replies.put_nowait(result)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    client.connect(host, port, keepalive=10)
    client.loop_start()
    try:
        if not subscribed.wait(5):
            raise TimeoutError("Bench subscription was not accepted")
        payload = json.dumps({"v": 1, "boot": boot, "seq": sequence, "kind": "press"})
        for _ in range(3):
            client.publish(f"{scope}/events", payload, qos=1)
            try:
                return replies.get(timeout=2)
            except Empty:
                pass
        raise TimeoutError("No correlated application ACK")
    finally:
        client.disconnect()
        client.loop_stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--boot", default=secrets.token_hex(8))
    parser.add_argument("--sequence", type=int, default=1)
    args = parser.parse_args()
    print(press(args.host, args.port, args.boot, args.sequence))


if __name__ == "__main__":
    main()
