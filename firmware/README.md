# AutoPack ESP32 bench

The bench uses a low-voltage input and LED. The academic `CODIGO_BANDA_NUEVO.ino` documents the separate prototype and its five inputs. Bench firmware uses the device's verified pinout and a separate sketch.

## Build the disabled reference configuration

Arduino CLI 1.5.1 and Espressif Arduino-ESP32 core 3.3.8 compiled this sketch against the generic ESP32 target. The core supplies Wi-Fi and ESP-MQTT. Use the actual board FQBN once its variant is confirmed.

```powershell
arduino-cli compile --fqbn esp32:esp32:esp32 --build-path .autopack-local/esp32-build firmware/Bench
```

## Prepare the isolated bench

1. Record the board marking, SoC, variant, 3.3 V GPIO rating, USB port, board pinout, and whether existing firmware needs preservation.
2. Choose an input that supports an internal pull-up and avoids boot strapping. Use the board LED and confirm its polarity. If the board has no accessible LED, confirm an appropriate resistor and LED circuit from its board documentation before connecting one.
3. Copy `Bench/secrets.example.h` to `Bench/secrets.h`. Set the verified pins and LED polarity, the isolated Wi-Fi credentials, and the broker URI and bench password. Set `AUTOPACK_CONFIGURED` to 1 only after checking the board wiring. Leave the button open on startup and use a momentary connection to ground on the verified input.
4. Keep the HMI and PostgreSQL on loopback. Bind the MQTT broker to the private interface on an isolated lab network after verifying access for the PC and the ESP32. The MQTT link uses plaintext credentials inside that network.
5. Compile with the confirmed FQBN. Upload only after confirming the port and whether the prior flash image may be replaced.

## Physical acceptance

Use the HMI bench event list and a serial console at 115200 baud. For one valid press, record the serial event, one PostgreSQL/HMI row for the same boot ID and sequence, the application ACK, and the LED pulse. Hold the button to verify one event. Replay the same ID with the emulator and verify one row. Disconnect the isolated Wi-Fi or stop the broker, then reconnect and verify behavior within and after the 20-second retry window. Record board variant, build, date, log, and observed LED behavior.

GPIO sampling uses 40 ms debounce. The firmware queues one event, retries every 1.2 seconds while connected for up to 20 seconds, and pulses the LED for 300 ms on a matching `stored` or `duplicate` ACK. Subscriber and gateway use QoS 1. A pending event is volatile across device reboots. A database row records reception time, so startup/reconnect timing should be captured separately from serial evidence.

Reference sources are the [Espressif Arduino core](https://github.com/espressif/arduino-esp32) and [ESP-MQTT](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/protocols/mqtt.html).
