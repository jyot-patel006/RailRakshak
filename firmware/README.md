# Firmware

| Image | Hardware | Role |
|---|---|---|
| `seal_node/` | ESP32-WROOM-32, SX1276 868 MHz (Ra-01H / RFM95W-868), MPU-6050, DS3231, 18650 cell | Seal on each wagon: sensors, deep sleep, signed events, flash log, LoRa |
| `train_gateway/` | ESP32, SX1276 868 MHz, NEO-6M/M8N GNSS, A7670/SIM7600 4G, SSD1306, buzzer, ACK button | One per rake: relays seal frames, adds GNSS, store-and-forward to MQTT, Guard alarm |

**Status.** This is reference code written together with the backend. The message formats match the server exactly, and `tools/device_emulator.py` exercises the same format over HTTP. It has **not been compiled or flashed** in this repository. Expect to fix library-version details on first build, and verify every pin on the bench before connecting a battery.

## Build

```bash
pip install platformio
cd firmware
pio run -e seal_node -t upload
pio run -e train_gateway -t upload
```

You can also open each `.ino` in Arduino IDE 2 (ESP32 core 3.x) and install the libraries listed in `platformio.ini`.

## Provisioning

1. In the console, open **Smart seals** and choose **Register seal**. Copy the device ID, device key and tag key. The key is shown only once.
2. Put the values in `seal_node/config.h`, or in a git-ignored `config.local.h`. Never commit real keys.
3. Program the NTAG 424 DNA tag with the tag key and SUN messaging enabled; see `docs/02_HARDWARE.md`.
4. Gateway keys come from the `devices` row of kind `GATEWAY`. Put them in `gw_config.h`.

## Frame formats

- **LoRa uplink (seal → gateway):** `<compact payload JSON>|<hex HMAC-SHA256(device_key, payload)>`, for example
  `{"d":"RRS-A-0001","s":42,"t":1767182400,"e":"CC","b":87,"m":3950,"f":1}|9f…`. The server expands short keys after checking the signature (`pipeline.expand_compact`). Frames over 255 bytes are never sent.
- **LoRa downlink (gateway → seal):**
  - `ACK:<device>:<seq>`
  - `AUTH:<device>:<code>:<valid_to_epoch>:<token>`
  - `ARM:<device>`
- **MQTT (gateway → server):** topic `railrakshak/<gateway>/events`, body `{"payload": "...", "sig": "...", "gw": {...}, "buffered": true?}`.
- **MQTT downlink:** `railrakshak/<gateway>/downlink`.
