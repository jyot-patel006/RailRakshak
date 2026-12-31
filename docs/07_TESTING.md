# Testing and validation

This document has three parts:

1. **Scenario tests.** The 18 required scenarios, how to demonstrate each one, and the automated check that guards it.
2. **Metrics.** Proposed targets for a field pilot, kept apart from what has actually been measured.
3. **Hardware test plan.** What still needs physical hardware.

Nothing here reports a hardware measurement, because none has been made yet.

## 1. Scenario tests

Automated: `backend/tests/test_scenarios.py` drives each scenario through the public API against a throw-away database. The outcome is whatever the real pipeline and rule engine produce; no result is hard-coded. Run it with `cd backend && .venv/Scripts/python -m pytest -q`.

Last run: 6 tests passed. They cover all 18 scenarios, the device path and access control, the authorization rules (four-eyes, single-use, code-required removal) and the compact LoRa payload.

| # | Scenario | How to demonstrate (IoT simulator) | Expected system behaviour | Automated assertion |
|---|---|---|---|---|
| 1 | Normal cargo journey | Install seal → Activate seal → Start journey | All wagons green; no alerts | All wagons `INTACT`; no alerts for the train |
| 2 | Unauthorized wagon opening | Select wagon → Simulate unauthorized opening | Red wagon. High alert inside station limits, critical outside them. Officer assigned. | Classification `TAMPER`, alert raised, wagon `RED` |
| 3 | Seal cable damage | Simulate tampering (cut cable) | Critical `SEAL_CABLE_CUT` alert, incident opened, recommended response | Type, severity, incident and officer all present |
| 4 | Forced seal removal | Simulate seal removal | Critical `FORCED_REMOVAL` alert; device goes silent | Covered with 14 |
| 5 | Seal replacement | Simulate seal replacement | Message fails signature check → `SEAL_AUTH_FAILURE`; next checkpoint reads the wrong UID → `SEAL_REPLACED` | Ingest returns `flagged`; checkpoint result `SEAL_MISMATCH` |
| 6 | Authorized opening | At a station: Authorized unlock | Signed authorization verified, wagon blue, no alert; door events classified `AUTHORIZED` | Unlock and door open are both `AUTHORIZED` with no alert; wagon `BLUE` |
| 7 | Network disconnection | Disconnect internet | Seal messages go to device flash; the server keeps the last known state | Covered with 8 |
| 8 | Tampering during network failure | Disconnect, then tamper | Guard unit alarms locally; control room is not yet aware | Result `stored_offline`; guard alert present; wagon not yet `TAMPERED` on the server |
| 9 | Automatic sync after reconnection | Restore internet | Backlog synced in order, tamper alert raised, event marked as synced from offline storage | Accepted ≥ 1, rejected 0, wagon `TAMPERED`, event `buffered=true` |
| — | Replay of synced messages | Replay last 5 messages | Every replay rejected as a duplicate | duplicates = received, accepted = 0 |
| 10 | GPS signal loss | Simulate GPS unavailability, then open a door | Alert carries `LAST_KNOWN` location with an accuracy flag | Location source is `LAST_KNOWN` (or gateway annotation if fresh) |
| 11 | Low battery | Simulate low battery | Low-severity maintenance alert; wagon yellow | `LOW_BATTERY` alert; wagon `YELLOW` |
| 12 | Normal train vibration | Simulate normal movement | Classified `NORMAL`; no alert | Every result `NORMAL`, no alert |
| 13 | RFID checkpoint verification | Pass RFID checkpoint | Intact seals `VERIFIED` with a fresh tag counter | Intact wagon `VERIFIED` |
| 14 | Missing seal detection | Seal removal → Pass RFID checkpoint | Wagon purple; high `SEAL_MISSING` alert | Removed wagon `MISSING`, `PURPLE` |
| — | Missed read vs reader fault | Checkpoint with 100% missed reads | Reader flagged faulty; healthy seals not reported missing; seals with other warning signs still escalated | Healthy wagon `READER_FAULT`; removed wagon `NOT_VERIFIED` |
| 15 | Multiple simultaneous alerts | Several attacks in a row | Each recorded separately; repeats from one seal merged | ≥ 2 open alerts on the train |
| 16 | Control room escalation | Leave a critical alert unacknowledged | Level 1 → Divisional Security Officer, level 2 → administrator (simulated SMS and e-mail) | `escalation_level ≥ 1` after the worker runs |
| 17 | Device restart | Restart seal device | `BOOT` event; sequence continues from flash; tamper latch reported | `BOOT` classified `TAMPER` on a latched seal |
| 18 | Seal reuse after inspection | Complete journey → Smart seals → Inspect → Pass | Seal back to `AVAILABLE`; its tamper history is still on record | `INSPECTION` → `AVAILABLE`; `tamper_history` true |
| — | Incident workflow | Open incident → acknowledge → investigate → upload photo → resolve → PDF | Workflow only moves forward; evidence stored with SHA-256; report generated | Backward move rejected (409); PDF begins `%PDF` |
| — | Tamper-evident history | Audit log → Verify integrity | Both hash chains intact; the database refuses edits | Chains intact; `UPDATE tamper_events` raises an error |
| — | Device path and access control | `tools/device_emulator.py` | Signed HTTP accepted; replay is a duplicate; forged payload is flagged; a Guard cannot run the simulator | `test_http_ingestion_and_auth` |

## 2. Metrics: targets vs measured

### Measured (simulation only)

These come from `tools/measure.py`. Full numbers and caveats are in [measured_simulation_results.md](measured_simulation_results.md). They describe the software running on a laptop with virtual devices.

| Metric | Measured in simulation |
|---|---|
| Detection latency (signed event → alert committed) | median ≈ 16 ms, p95 ≈ 25 ms (varies run to run by a few ms) |
| Alert delivery latency (HTTP ingest → WebSocket client) | median ≈ 9–15 ms, p95 ≈ 18–25 ms across runs |
| False positives on synthetic normal vibration | 0 of 800 events |
| Missed detections on delivered hard-tamper messages | 0 of 60 |
| Offline storage footprint | ≈ 580 bytes per stored message (≈ 1,700 per MB of flash) |
| Sync reliability | 330 of 330 stored messages accepted after reconnection; replays all rejected |
| Checkpoint classification | Removed seal reported missing on every pass; random missed reads on intact seals never reported as missing |

**Why these numbers prove less than they seem to.** The vibration test uses synthetic feature distributions that the rules were written around, so a 0% false-positive rate is a consistency check, not an accuracy claim. The latency figures exclude LoRa airtime, gateway queueing and the 4G round trip.

### Proposed field-pilot targets (not yet measured)

| Metric | Target | How it would be measured |
|---|---|---|
| Detection latency (sensor trip → event in seal flash) | < 1 s | Logic analyser on the wake pin and flash write |
| Alert delivery (sensor trip → control room) with coverage | < 30 s at p95 | GNSS-timestamped trip vs alert time, over 200 trials across routes |
| Alert delivery without coverage | Guard alarm < 5 s; control room on reconnection | Tunnel and remote-section trials |
| Battery life, Version A (18650) | About 10 days on an unmodified DevKit (enough for a demo); about 9 months estimated on a bare module with the low-power fixes (`02_HARDWARE.md` §9) | Current profiling with a power analyser plus a 30-day soak |
| Battery life, Version B | 5-year design target (`02_HARDWARE.md` §9) | Duty-cycle profiling and accelerated discharge |
| False positives in normal running | < 1 per 10,000 wagon-km | Instrumented rakes on revenue service, no tampering |
| Missed detection, staged tampering | 0 of ≥ 100 staged attempts per attack type | Red-team trials: cut, pry, bypass loop, magnet spoof, removal |
| RFID read reliability at a portal | ≥ 99.5% per seal at ≤ 30 km/h | Portal trials with metal wagons, rain and dust |
| Offline storage | ≥ 7 days of events at the design event rate | Flash partition sizing plus a soak test |
| Sync reliability | 100%, no loss or duplication | Randomised link drops during a 72-hour run |
| LoRa coverage | Every seal reaches the gateway on a 58-wagon rake (~700 m) | RSSI and SNR survey for each wagon position, gateway at loco and at brake van |

## 3. Hardware test plan

The bench, environmental and field procedures are in `02_HARDWARE.md` under *Hardware testing procedure*. The suggested order is:

1. Bench tests for each sensor.
2. Current profiling.
3. A firmware soak test.
4. LoRa range tests in a yard, inside and outside metal wagons.
5. Environmental pre-compliance against the IEC 60529 IP rating, IEC 60068-2 environmental tests, and IEC 61373 / EN 50155 railway vibration and shock. These are targets to test against; nothing is certified.
6. A controlled pilot on one rake with RPF escort.
