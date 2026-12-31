# RailRakshak — System Architecture

> **Smart Seals. Secure Cargo. Safer Railways.**
>
> This document describes the architecture **as it is implemented in this repository**, and marks clearly
> which parts are **simulated**, **reference-only** (written but not built or flashed) or **proposed** for a field pilot.
> Source files are cited so engineers can check every claim.

| Label | Meaning |
|---|---|
| **Implemented** | Working code in `backend/` or `frontend/`, exercised by `backend/tests/test_scenarios.py` |
| **Simulated** | Virtual hardware in `backend/app/simulator.py`. It sends signed messages into the *same* pipeline real devices use |
| **Reference firmware** | `firmware/seal_node/seal_node.ino`, `firmware/train_gateway/train_gateway.ino`. Written, **not compiled or flashed** in this repo |
| **Proposed** | Design for a pilot (Docker Compose, PostGIS, mTLS, secure element and so on). Not in the code yet |

---

## 0. Technology stack at a glance

| Layer | Technology | Where |
|---|---|---|
| Backend API | Python, FastAPI, SQLAlchemy 2, PyJWT, uvicorn | `backend/app/main.py` |
| Database | SQLite (WAL mode) by default. PostgreSQL if `RR_DATABASE_URL` is set | `backend/app/config.py`, `db.py` |
| Live updates | WebSocket `/ws` fed by an in-process bus | `backend/app/bus.py`, `main.py` |
| Device transport | HTTP `POST /api/ingest/event` and `/api/ingest/batch`, plus an optional MQTT bridge (`RR_MQTT_ENABLED=1`) | `routes_device.py`, `mqtt_bridge.py` |
| Background jobs | One worker thread every 5 s: offline detection, escalation, authorization expiry | `workers.py` |
| Virtual hardware | Simulator thread with emulated device flash (separate SQLite file) | `simulator.py` |
| Frontend | React 19, Vite, Tailwind, Leaflet maps, Recharts | `frontend/src` |
| Analytics | Rule engine (live alerting) + **experimental** Isolation Forest (scikit-learn, display only) | `rules.py`, `routes_analytics.py` |
| Reports | PDF (reportlab) and Excel (openpyxl) | `routes_analytics.py` |
| Firmware | ESP32 Arduino core, SX1276 LoRa, mbedTLS HMAC, LittleFS, NVS | `firmware/` |

---

## 1. Overall system architecture

```mermaid
flowchart LR
    subgraph RAKE["Freight rake (one train)"]
        S1["Smart seal node<br/>wagon 1"]
        S2["Smart seal node<br/>wagon 2"]
        SN["Smart seal node<br/>wagon N"]
        TAG["Passive NFC tag<br/>(NTAG 424 style, inside seal)"]
        GW["Train gateway<br/>LoRa + GNSS + 4G<br/>Guard unit: buzzer + OLED"]
        S1 -- "LoRa 865-867 MHz" --> GW
        S2 -- "LoRa" --> GW
        SN -- "LoRa" --> GW
    end

    subgraph FIELD["Fixed and mobile checkpoints"]
        PORTAL["RFID portal reader<br/>(yard / interchange)"]
        HH["Handheld reader"]
        PHONE["RPF officer phone<br/>(/officer web app, Web NFC)"]
    end

    subgraph CLOUD["RailRakshak backend (FastAPI)"]
        ING["Ingest pipeline<br/>pipeline.ingest()"]
        RULE["Rule engine<br/>rules.evaluate()"]
        CHK["Checkpoint logic<br/>checkpoint.py"]
        ALR["Alerting<br/>alerting.raise_alert()"]
        WRK["Worker<br/>offline / escalation / expiry"]
        DB[("Database<br/>SQLite or PostgreSQL")]
        BUS["Live bus<br/>WebSocket /ws"]
        MQ["MQTT bridge<br/>(optional)"]
    end

    subgraph USERS["People"]
        CR["Control room dashboard"]
        RPF["RPF officers"]
        GUARD["Guard / Train Manager"]
        DSO["DSO / Station Master"]
    end

    GW -- "MQTT railrakshak/GW_ID/events" --> MQ
    GW -- "HTTP /api/ingest/*" --> ING
    MQ --> ING
    TAG -.->|"tap / portal read"| PORTAL
    TAG -.->|"tap"| PHONE
    PORTAL -- "POST /api/checkpoints/pass" --> CHK
    HH -- "POST /api/checkpoints/pass" --> CHK
    PHONE -- "POST /api/mobile/verify" --> CHK
    ING --> RULE --> ALR
    CHK --> ALR
    WRK --> ALR
    ING --> DB
    CHK --> DB
    ALR --> DB
    ALR --> BUS
    ING --> BUS
    BUS --> CR
    BUS --> RPF
    ALR -- "notifications (simulated SMS / e-mail / push)" --> RPF
    ALR -- "GUARD channel" --> GUARD
    GW -- "local alarm, works offline" --> GUARD
    DSO -- "approve opening (four-eyes)" --> CLOUD
```

**In simple words:** Every wagon gets a battery-powered smart seal. The seals don't talk to the internet themselves.
They send short signed radio messages (LoRa) to **one gateway per train**. The gateway has GPS and a 4G modem.
It adds its own position to each message and forwards it to the server. The server checks the signature and decides
whether the message means "normal", "suspicious" or "tamper". It then saves everything in a tamper-proof log and alerts
the control room, the nearest RPF officer and the Guard. Separately, each seal has a passive NFC tag. Readers at
checkpoints and officers' phones can read that tag to confirm the right seal is still on the right wagon.

What exists today: the **backend, dashboard, officer web app and simulator are implemented**. The seal and gateway are
**simulated** in software (`simulator.py`) and **reference firmware** exists for both. The MQTT bridge is implemented
but off by default.

---

## 2. Hardware block diagram

```mermaid
flowchart TB
    subgraph SEAL["Smart seal node — Version A (prototype)"]
        MCU["ESP32-WROOM-32<br/>deep sleep, ext1 wake"]
        LOOP["Seal cable loop<br/>GPIO26 continuity + GPIO32 ADC coded resistance"]
        REED["Door reed switch<br/>GPIO27"]
        LID["Enclosure lid switch<br/>GPIO25"]
        MOUNT["Mount / back-plate switch<br/>GPIO33"]
        IMU["MPU-6050 accelerometer<br/>I2C + motion INT GPIO34"]
        RTC["DS3231 RTC<br/>I2C"]
        LORA["SX1276 868 MHz LoRa<br/>(Ra-01H / RFM95W-868), SPI"]
        BAT["Li-ion cell<br/>divider on GPIO35, switched by GPIO13"]
        BUZ["Buzzer GPIO4 + red/green LEDs"]
        FLASH["LittleFS event log<br/>+ NVS (seq, tamper latch, armed)"]
        NFC["Passive NFC tag<br/>(independent of MCU)"]
        LOOP --> MCU
        REED --> MCU
        LID --> MCU
        MOUNT --> MCU
        IMU --> MCU
        RTC --> MCU
        BAT --> MCU
        MCU --> LORA
        MCU --> BUZ
        MCU <--> FLASH
    end

    subgraph GWB["Train gateway (loco cab or brake van)"]
        GMCU["ESP32"]
        GLORA["SX1276 868 MHz LoRa"]
        GNSS["u-blox NEO-6M/M8N GNSS"]
        MODEM["SIMCom A7670 / SIM7600 4G"]
        OLED["SSD1306 OLED + buzzer + ACK button<br/>(Guard unit)"]
        GQ["LittleFS queue /q.log"]
        GLORA <--> GMCU
        GNSS --> GMCU
        GMCU <--> MODEM
        GMCU --> OLED
        GMCU <--> GQ
    end

    LORA <-.->|"LoRa SF9 / 125 kHz, sync word 0x5A"| GLORA
    MODEM -- "4G MQTT / HTTP" --> SRV["Backend"]

    subgraph VB["Version B (proposed industrial variant)"]
        SE["ATECC608B secure element<br/>(keys never leave chip)"]
        ADAPT["Adaptive heartbeat"]
    end
```

**In simple words:** The seal is a small low-power computer (ESP32) that sleeps almost all the time. It wakes up when
any of four "tripwires" changes: the seal cable breaks, the door opens, someone opens the seal's own box, or someone
pulls the seal off its bracket. It also wakes when the accelerometer feels movement, and on a regular heartbeat timer.
It writes every event to its own flash memory **before** sending it by radio. The gateway is a bigger box per train
with GPS, 4G and a small screen and buzzer for the Guard.

Pin numbers come from the `#define PIN_…` / `LORA_…` blocks at the top of `firmware/seal_node/seal_node.ino` and `firmware/train_gateway/train_gateway.ino`.
They are a bench starting point and have **not been verified on hardware**. Version B (secure element, adaptive heartbeat)
is **proposed**. The `devices.hw_version` column and the seeded `firmware_releases` row for HW "B" only model it.

---

## 3. Sensor communication architecture

```mermaid
sequenceDiagram
    autonumber
    participant SEN as Sensors (loop, reed, lid, mount, IMU)
    participant SEAL as Seal MCU
    participant FL as Seal flash (LittleFS + NVS)
    participant GW as Train gateway
    participant Q as Gateway queue (LittleFS)
    participant SRV as Backend pipeline

    SEN->>SEAL: GPIO goes HIGH, ext1 wake from deep sleep
    SEAL->>SEAL: readMask(), nextSeq() from NVS
    SEAL->>SEAL: compact payload JSON + HMAC-SHA256(device key)
    SEAL->>FL: appendLog(seq, frame) BEFORE sending
    SEAL->>GW: LoRa frame "payload|sig" (up to 3 tries, 600 ms ACK wait)
    GW-->>SEAL: "ACK:device:seq" (ACK = received by gateway)
    GW->>GW: add gw annotation (gateway GNSS lat/lon/fix/acc/speed)
    GW->>Q: enqueue envelope (buffered=true if MQTT down)
    GW->>SRV: MQTT publish railrakshak/GW_ID/events (flushQueue every 5 s)
    SRV->>SRV: verify HMAC on exact payload text, check seq, apply rules
    Note over SEAL,FL: No ACK? The frame stays unsynced and is resent at the next wake (resendBacklog)
```

**In simple words:** A sensor change wakes the seal. The seal builds a message, signs it with its secret key, saves it
in its own memory and then radios it to the gateway. The gateway replies "got it" so the seal can go back to sleep.
The gateway stamps where the train is and queues the message for the server. If something fails, the message is still
saved and is sent again later. Nothing is lost just because the network was down.

Design notes, from the code:

- **The gateway never re-signs or changes the seal's payload.** The server checks the seal's signature over the exact
  bytes the seal produced (module docstring of `pipeline.py`). The gateway's GNSS annotation `gw` sits **outside** the signature.
- The gateway ACKs **before** forwarding. The ACK only means "received by gateway" (`train_gateway.ino`, `onSealFrame()`).
- LoRa settings: SF9, 125 kHz bandwidth, CRC on, sync word `0x5A`, 14 dBm (`seal_node.ino`, `setup()`). 865–867 MHz is
  the licence-exempt band in India. **Check current WPC rules before field use.**

---

## 4. IoT data flow (one pipeline for every transport)

```mermaid
flowchart TD
    A1["Real gateway via MQTT<br/>mqtt_bridge._on_message"] --> ING
    A2["Real device / emulator via HTTP<br/>POST /api/ingest/event or /batch"] --> ING
    A3["Simulator<br/>simulator._send (via=SIMULATOR or LORA_GATEWAY)"] --> ING
    ING["pipeline.ingest(envelope, via)<br/>holds WRITE_LOCK, one DB transaction"]
    ING --> P0{"payload is a string<br/>and valid JSON?"}
    P0 -- no --> RJ1["rejected"]
    P0 -- yes --> P1{"device known<br/>and not RETIRED/INACTIVE?"}
    P1 -- no --> RJ2["rejected (+ audit INGEST_REJECTED for unknown)"]
    P1 -- yes --> P2{"HMAC-SHA256 valid?"}
    P2 -- no --> FL["AUTH_FAILURE event (TAMPER)<br/>alert SEAL_AUTH_FAILURE CRITICAL<br/>status = flagged"]
    P2 -- yes --> P3{"(device, seq) already<br/>in ingest_ledger?"}
    P3 -- yes --> DUP["duplicate (no write)"]
    P3 -- no --> P4{"seq ≤ last_seq and<br/>not buffered?"}
    P4 -- yes --> RJ3["rejected: stale sequence<br/>(audit REPLAY_SUSPECTED)"]
    P4 -- no --> LED["insert ingest_ledger row<br/>update device health"]
    LED --> K{"device kind"}
    K -- GATEWAY --> GWP["update train position, gps_locations,<br/>unscheduled-stop check"]
    K -- SEAL_NODE --> HB{"HEARTBEAT?"}
    HB -- yes --> SR["sensor_readings row<br/>low-battery check"]
    HB -- no --> LOC["resolve_location()<br/>device GPS, then gateway GPS,<br/>then fresh train position, then last known"]
    LOC --> EV["rules.evaluate()"]
    EV --> TE["append_event() to hash-chained tamper_events"]
    TE --> ST["update seal status (sticky TAMPERED/MISSING)"]
    ST --> AL["raise_alert() if rule says so"]
    AL --> COMMIT["COMMIT, then publish to /ws"]
    GWP --> COMMIT
    SR --> COMMIT
    FL --> COMMIT
```

**In simple words:** No matter how a message arrives (a real gateway over MQTT, a device over HTTP, or the built-in
simulator), it goes through **exactly the same function**, `pipeline.ingest`. That function checks the message really
came from that seal, refuses copies and old replays, works out where it happened, decides what it means and only then
saves it and tells the dashboard. The simulator cannot cheat: it doesn't write alerts or seal states directly
(`simulator.py` module docstring).

Location priority (`pipeline.resolve_location`, lines 76–101):

| Priority | Source label | Accuracy reported |
|---|---|---|
| 1 | `GPS`: the device's own fix (a field for future seals with GNSS. Version A seals have none) | `acc_m` or HDOP × 5 |
| 2 | `GATEWAY_GPS`: the gateway annotation `gw` | gateway `acc_m` + 20 m × wagon position (offset from the loco) |
| 3 | `GATEWAY_GPS`: the train's last gateway fix, if less than 120 s old and the message is not buffered | 750 m |
| 4 | `LAST_KNOWN`: the device's last fix, with its age | unknown (null) |
| 5 | `LAST_KNOWN`: the train's stored position | unknown (null) |

---

## 5. Seal installation workflow

```mermaid
sequenceDiagram
    autonumber
    actor INST as Installer (seals.install)
    participant UI as Dashboard / Simulator
    participant API as POST /api/seals/{id}/assign
    participant SVC as services.install_seal
    participant DB as Database
    participant SEAL as Seal node

    INST->>UI: choose AVAILABLE seal + wagon
    UI->>API: {wagon_id}
    API->>SVC: install_seal(seal, wagon, user)
    SVC->>SVC: checks: seal AVAILABLE, wagon has no active seal, device ACTIVE
    SVC->>DB: seal_assignments row + record_signature (server HMAC over seal/uid/wagon/train/by/at)
    SVC->>DB: seal.status = INSTALLED, tamper_latched = false
    SVC->>DB: audit_logs SEAL_INSTALLED (hash-chained)
    API-->>UI: assignment_id + record_signature
    Note over SEAL: Seal emits SEAL_INSTALLED (simulator) then ARMED once door and cable are closed
    SEAL->>DB: ARMED event via pipeline, seal.status = ARMED (refused if cable open or door open)
```

**In simple words:** Only a seal in stock (`AVAILABLE`) can be fitted, and only to a wagon that has no seal yet. The
server writes a signed installation record, so nobody can later quietly change which seal went on which wagon. The seal
starts watching (`ARMED`) only after it reports that the door is shut and the cable is closed.

Notes:

- `SEAL_INSTALLED` and `ARMED` are rule-engine events (`rules.evaluate`). An `ARMED` message reporting `cable_ok=false`
  or `door_closed=false` is recorded but the seal is **not** armed.
- In the **reference firmware** the seal arms only after an `ARM:<device>` LoRa downlink sets `install_ok` in NVS
  (`seal_node.ino`: `loraSend()` and the arming block at the end of `setup()`). When the MQTT bridge is enabled,
  `services.install_seal` publishes that frame to `railrakshak/<GW_ID>/downlink` through `mqtt_bridge.send_downlink`.
  With MQTT disabled (development, simulator) the call does nothing, and the simulator sends `ARMED` itself.

---

## 6. Tamper detection workflow

```mermaid
flowchart TD
    E["Seal event arrives (signature OK)"] --> T{"event type"}
    T -- "CABLE_CUT / DOOR_OPEN" --> AO{"seal AUTHORIZED_OPEN?"}
    AO -- yes --> AUTH["AUTHORIZED (blue), no alert"]
    AO -- no --> ARM{"seal armed?<br/>ARMED/SUSPICIOUS/TAMPERED/MISSING"}
    ARM -- no --> INFO1["INFO, not armed"]
    ARM -- yes --> CC{"CABLE_CUT?"}
    CC -- yes --> C1["TAMPER, seal TAMPERED<br/>SEAL_CABLE_CUT CRITICAL"]
    CC -- "no (door)" --> IS{"inside station geofence?"}
    IS -- yes --> D1["TAMPER<br/>UNAUTHORIZED_OPENING HIGH"]
    IS -- no --> D2["TAMPER<br/>UNAUTHORIZED_OPENING_OUTSIDE_STATION CRITICAL"]
    T -- ENCLOSURE_OPEN --> EN["TAMPER, ENCLOSURE_TAMPER CRITICAL<br/>(armed or not)"]
    T -- FORCED_REMOVAL --> FR{"authorized open?"}
    FR -- yes --> AUTH
    FR -- no --> FR2["TAMPER, FORCED_REMOVAL CRITICAL"]
    T -- "VIBRATION / VIBRATION_ANOMALY" --> MV{"speed ≥ stationary threshold (5 km/h)?"}
    MV -- yes --> N1["NORMAL (transit vibration)"]
    MV -- no --> IS2{"inside station?"}
    IS2 -- yes --> I2["INFO (loading / shunting)"]
    IS2 -- no --> SIG{"manual-handling signature?<br/>1-15 Hz, 0.2-3 g peak, ≥ 20 s"}
    SIG -- yes --> SU["SUSPICIOUS (orange)<br/>SUSPICIOUS_ACTIVITY MEDIUM"]
    SIG -- no --> N2["NORMAL"]
    T -- AUTH_UNLOCK --> AU{"token valid for this seal,<br/>APPROVED, not expired,<br/>right station?"}
    AU -- yes --> AUO["AUTHORIZED, seal AUTHORIZED_OPEN"]
    AU -- no --> AUF["TAMPER<br/>UNAUTHORIZED_UNLOCK_ATTEMPT HIGH"]
    T -- BOOT --> BT{"tamper_latched in payload?"}
    BT -- yes --> BT1["TAMPER (latch survives restart)"]
    BT -- no --> BT2["INFO"]
```

**In simple words:** "Hard" signals, like a cut cable, an opened door, an opened seal box or a seal pulled off, are
treated as tampering straight away, because they are physical facts. "Soft" signals like vibration are never enough
for a red alert on their own. Shaking is normal while the train moves. Only a slow, rhythmic "someone is working on
this door" pattern while the train is stopped **outside** a station turns the wagon **orange (suspicious)**, never red.
A door opened by staff holding a valid digital permission turns the wagon **blue** instead of raising an alarm.

Severity and response rules (`alerting.raise_alert`):

- **De-duplication.** The same alert type on the same seal (or device) while still OPEN/ACKNOWLEDGED inside
  `alert_dedupe_window_s` (default 600 s) increments `occurrences` instead of creating a new alert.
- **High-risk zone.** If there were 3 or more TAMPER events near the same station in the last 30 days, MEDIUM is raised
  to HIGH and HIGH to CRITICAL. The recommended response then carries a high-risk note.
- An officer is auto-assigned for **MEDIUM and above**: the on-duty officer in the station's division with the fewest
  open alerts.
- An incident is auto-opened for **HIGH and above**.
- A tampered or missing seal stays that way. Later "normal" events cannot turn a `TAMPERED`/`MISSING` seal back to
  `ARMED`. Only removal and then inspection can (the sticky-status block in `pipeline._ingest`).

The vibration thresholds are **placeholders to be calibrated with field data** (`rules.manual_handling_signature`).

---

## 7. Online alert workflow

```mermaid
sequenceDiagram
    autonumber
    participant SEAL as Seal
    participant GW as Gateway
    participant API as pipeline.ingest
    participant AL as alerting.raise_alert
    participant DB as Database
    participant WS as WebSocket /ws
    participant CR as Control room
    participant OFF as RPF officer
    participant GU as Guard unit

    SEAL->>GW: CABLE_CUT frame (signed)
    GW->>GU: guardAlarm(): buzzer + OLED "SEAL ALARM" (instant, local)
    GW->>API: envelope via MQTT/HTTP
    API->>AL: decision.alert = SEAL_CABLE_CUT CRITICAL
    AL->>DB: alerts row + recommended_response + assigned officer
    AL->>DB: notifications WEB, TABLET (HIGH+), SMS/EMAIL/PUSH (officer), GUARD
    AL->>DB: incidents row (HIGH+) + investigation_records DETECTED
    API->>DB: COMMIT
    AL-->>WS: kind "alert"
    API-->>WS: kinds "event", "device", "wagon"
    WS-->>CR: live dashboard + alarm sound / banner
    WS-->>OFF: officer app alert list
    OFF->>CR: POST /api/alerts/{id}/ack (escalation stops)
```

**In simple words:** When a seal reports tampering, two things happen at once. The Guard's box on the train beeps
right away, without waiting for the internet. The server creates an alert that says where it happened, how sure the
location is, who should respond and what they should do, and pushes it live to every open dashboard. The alert stays
"open" and keeps escalating until someone acknowledges it.

Notification channels are stored in the `notifications` table. **SMS, e-mail and push are simulated** (status
`SIMULATED`) unless the setting `live_sms_gateway=1`, and even then **no real SMS gateway is integrated in this repo**.
External dependency for a pilot: an SMS/e-mail provider, or an Indian Railways messaging service.

---

## 8. Offline synchronization workflow

```mermaid
sequenceDiagram
    autonumber
    participant SEAL as Seal (flash log)
    participant GW as Gateway (q.log)
    participant GU as Guard unit
    participant SRV as Backend
    participant DB as Database

    Note over GW,SRV: Train enters tunnel / remote section, cellular DOWN
    SEAL->>GW: DOOR_OPEN frame (written to seal flash first)
    GW-->>SEAL: ACK
    GW->>GU: local alarm "No network: stored"
    GW->>GW: enqueue with "buffered": true
    Note over SRV: Worker sees seals AND gateway silent, logs DEVICE_OFFLINE as INFO "probable network outage", no alert
    Note over GW,SRV: Cellular restored
    GW->>SRV: flushQueue(): oldest first, up to 50 per 5 s
    SRV->>SRV: ingest each: signature check, (device, seq) ledger, buffered relaxes stale-seq and clock-skew checks only
    SRV->>DB: tamper event with buffered = true and the ORIGINAL device timestamp
    SRV->>DB: offline_sync_records row (received / accepted / duplicates / rejected, oldest / newest)
    SRV-->>SRV: bus "sync" summary to dashboards
    Note over GW,SRV: Re-sending the same frames returns "duplicate", never a second alert
```

**In simple words:** In a tunnel or a no-signal stretch, the seals and the gateway keep working. Every event is saved
on the device and the Guard is warned locally. When the signal returns, the saved events are uploaded in order. The
server keeps the time the event *actually happened*, marks it "buffered" (delivered late) and ignores anything it has
already received. So syncing twice never creates double alerts.

How the server tells "the whole train went quiet" apart from "one seal went quiet" (`workers.check_offline`):

| Situation | Classification | Alert |
|---|---|---|
| Seal silent past `offline_timeout_s`, **gateway still online**, seal ARMED/SUSPICIOUS, train RUNNING | SUSPICIOUS | `SEAL_COMM_LOST` MEDIUM |
| Seal silent **and gateway also silent** | INFO: "probable network outage" | none |
| Device not on a running train | INFO | none |

Simulator equivalents (Simulator page and `/api/sim/{train_id}/action`): `disconnect_internet`, `restore_internet`
(upload with `buffered=true`), `resend_last` (replays the last 5 frames to prove duplicates are rejected).

---

## 9. RFID / NFC verification workflow

```mermaid
flowchart TD
    P["Train passes portal or officer taps seal<br/>POST /api/checkpoints/pass or /api/mobile/verify"] --> RR{"reader healthy?<br/>reader_ok and read rate ≥ 50% (when 4 or more seals)"}
    RR --> W["for each wagon with an active seal"]
    W --> R{"tag read?"}
    R -- "yes, UID differs from assignment" --> MM["SEAL_MISMATCH<br/>SEAL_REPLACED CRITICAL<br/>seal TAMPERED"]
    R -- "yes, UID matches" --> MAC{"CMAC valid and<br/>counter newer than last seen?"}
    MAC -- yes --> V["VERIFIED<br/>last_verified_at / station updated"]
    MAC -- no --> AF["AUTH_FAILED (cloned or replayed tap)<br/>SEAL_AUTH_FAILURE CRITICAL<br/>seal TAMPERED"]
    R -- no --> F{"reader fault?"}
    F -- "yes + warning signs (seal tampered/missing or device silent)" --> NV1["NOT_VERIFIED<br/>SEAL_NOT_VERIFIED MEDIUM"]
    F -- "yes, no warning signs" --> RF["READER_FAULT (not evidence of theft)<br/>+ one READER_FAULT LOW alert per pass"]
    F -- no --> AL{"active seal alive on LoRa<br/>and not tampered?"}
    AL -- yes --> MR["MISSED_READ, re-scan advised, no alert"]
    AL -- no --> TM{"seal MISSING, or TAMPERED and<br/>(forced removal since install<br/>or device silent)?"}
    TM -- yes --> MS["MISSING<br/>SEAL_MISSING HIGH<br/>seal MISSING"]
    TM -- "no (e.g. cut seal still reporting,<br/>or intact seal silent)" --> NV2["NOT_VERIFIED<br/>SEAL_NOT_VERIFIED MEDIUM"]
```

**In simple words:** A passive tag can't call for help on its own. It only answers when a reader asks. So checkpoints
are an **independent second opinion**. If the tag answers with the right ID and a fresh, correctly signed counter, the
seal is verified. If a different tag is on the wagon, someone has swapped the seal. If the tag's signature is wrong or
its counter is old, it is a clone or a replayed tap. If the tag simply wasn't read, the system does **not** jump to
"stolen". First it asks whether the reader is healthy and whether the seal is still talking over radio. Only when both
point to a problem does it raise an alarm.

The tag is an **NTAG 424 DNA-style SUN emulation**: `cmac = HMAC-SHA256(tag_key, "seal_uid|counter")` truncated to 16 hex
chars (`security.tag_cmac`). A real NTAG 424 DNA uses AES-128 CMAC. The server-side check would change to AES-CMAC
when real tags are used (**external dependency**). Officer phones using Web NFC can usually read only the tag serial.
That is recorded as a **UID-only read** (`auth_ok = null`), which confirms identity but does not authenticate the seal
(`checkpoint.manual_verification`).

---

## 10. Incident escalation workflow

```mermaid
stateDiagram-v2
    [*] --> DETECTED
    DETECTED --> ALERTED: alert raised, no officer free
    DETECTED --> ASSIGNED: officer auto-assigned
    ALERTED --> ASSIGNED: POST /alerts/ID/assign
    ASSIGNED --> ACKNOWLEDGED: POST /alerts/ID/ack
    ACKNOWLEDGED --> INVESTIGATING
    INVESTIGATING --> EVIDENCE_COLLECTED: evidence upload (SHA-256)
    EVIDENCE_COLLECTED --> RESOLVED: outcome required
    INVESTIGATING --> RESOLVED
    RESOLVED --> REPORTED: PDF report generated
    REPORTED --> [*]
```

```mermaid
flowchart LR
    O["Alert OPEN<br/>(MEDIUM / HIGH / CRITICAL)"] --> T1{"age ≥ escalation_l1_s<br/>(default 120 s)"}
    T1 -- yes --> L1["Level 1: SMS + e-mail to all active DSO users<br/>audit ALERT_ESCALATED"]
    L1 --> T2{"age ≥ escalation_l2_s<br/>(default 300 s)"}
    T2 -- yes --> L2["Level 2: SMS + e-mail to admin users<br/>(Sr. DSC / Admin)"]
    O -- "acknowledged" --> STOP["escalation stops"]
```

**In simple words:** Serious alerts (HIGH and CRITICAL) automatically open an **incident case file**. The case moves
forward step by step and can never move backwards. An officer must record an outcome before closing it. Evidence
photos are fingerprinted with SHA-256 so later tampering would show. If nobody acknowledges an alert in time, the system
automatically escalates it to the Divisional Security Officer and then to senior officers and administrators.

The timing values above are **demo defaults** (`config.DEFAULT_SETTINGS`). They can be changed on the Settings page.
Resolving an incident also closes its alert. Incident outcomes are `THEFT_CONFIRMED`, `ATTEMPT_PREVENTED`, `FALSE_ALARM`,
`DEVICE_FAULT` and `AUTHORIZED`. Loss and protected-value amounts are **typed in by officers**. The system never estimates them.

---

## 11. Database ER diagram

The table-by-table description is in [05_DATABASE.md](05_DATABASE.md). This diagram shows every table in
`backend/app/models.py` with its primary key, unique keys and foreign keys. To keep it readable, columns that are not
keys are left out.

```mermaid
erDiagram
    roles ||--o{ users : "role_id"
    users ||--o| security_officers : "user_id"
    stations ||--o{ security_officers : "post_station_id"
    routes ||--o{ route_stops : "route_id"
    stations ||--o{ route_stops : "station_id"
    routes ||--o{ trains : "route_id"
    users ||--o{ trains : "guard_user_id"
    stations ||--o{ trains : "origin/dest/last/next"
    trains ||--o{ wagons : "train_id"
    stations ||--o{ wagons : "origin/dest"
    devices ||--o| gateways : "device_id"
    trains ||--o| gateways : "train_id"
    devices ||--o| seals : "device_id"
    stations ||--o{ seals : "last_verified_station_id"
    seals ||--o{ seal_assignments : "seal_id"
    wagons ||--o{ seal_assignments : "wagon_id"
    trains ||--o{ seal_assignments : "train_id"
    authorizations ||--o{ seal_assignments : "authorization_id"
    seals ||--o{ authorizations : "seal_id"
    users ||--o{ authorizations : "requested_by / approved_by"
    devices ||--o{ ingest_ledger : "device_id"
    devices ||--o{ sensor_readings : "device_id"
    devices ||--o{ gps_locations : "device_id"
    trains ||--o{ gps_locations : "train_id"
    devices ||--o{ tamper_events : "device_id"
    seals ||--o{ tamper_events : "seal_id"
    wagons ||--o{ tamper_events : "wagon_id"
    trains ||--o{ tamper_events : "train_id"
    tamper_events ||--o{ alerts : "event_id"
    security_officers ||--o{ alerts : "assigned_officer_id"
    alerts ||--o{ notifications : "alert_id"
    alerts ||--o{ incidents : "alert_id"
    incidents ||--o{ investigation_records : "incident_id"
    devices ||--o{ maintenance_records : "device_id"
    seals ||--o{ maintenance_records : "seal_id"
    stations ||--o{ rfid_readers : "station_id"
    rfid_readers ||--o{ checkpoint_scans : "reader_id"
    seals ||--o{ checkpoint_scans : "expected_seal_id"
    users ||--o{ audit_logs : "user_id"

    roles {
        int id PK
        string name UK
    }
    users {
        int id PK
        string username UK
        int role_id FK
    }
    security_officers {
        int id PK
        int user_id FK
        string badge_no UK
        int post_station_id FK
    }
    stations {
        int id PK
        string code UK
    }
    routes {
        int id PK
        string code UK
    }
    route_stops {
        int id PK
        int route_id FK
        int station_id FK
    }
    trains {
        int id PK
        string number UK
        int route_id FK
        int guard_user_id FK
    }
    wagons {
        int id PK
        string number UK
        int train_id FK
    }
    devices {
        int id PK
        string device_uid UK
        string secret_hex
    }
    gateways {
        int id PK
        string gateway_uid UK
        int device_id FK
        int train_id FK
    }
    seals {
        int id PK
        string serial UK
        string seal_uid UK
        int device_id FK
    }
    seal_assignments {
        int id PK
        int seal_id FK
        int wagon_id FK
        int authorization_id FK
        string record_signature
    }
    authorizations {
        int id PK
        string code UK
        int seal_id FK
        string token
    }
    ingest_ledger {
        int id PK
        int device_id FK
        int seq
    }
    sensor_readings {
        int id PK
        int device_id FK
        datetime ts
    }
    gps_locations {
        int id PK
        int train_id FK
        datetime ts
    }
    tamper_events {
        int id PK
        int seal_id FK
        string prev_hash
        string hash UK
    }
    alerts {
        int id PK
        string code UK
        int event_id FK
    }
    notifications {
        int id PK
        int alert_id FK
    }
    incidents {
        int id PK
        string code UK
        int alert_id FK
    }
    investigation_records {
        int id PK
        int incident_id FK
        string evidence_sha256
    }
    maintenance_records {
        int id PK
        int device_id FK
        int seal_id FK
    }
    firmware_releases {
        int id PK
        string version
    }
    offline_sync_records {
        int id PK
        string source_uid
    }
    rfid_readers {
        int id PK
        string reader_uid UK
    }
    checkpoint_scans {
        int id PK
        int reader_id FK
        int expected_seal_id FK
    }
    audit_logs {
        int id PK
        string prev_hash
        string hash UK
    }
    system_settings {
        string key PK
    }
```

**In simple words:** Seals, wagons and trains are linked through **assignment records**. Those records are closed when a
seal is removed and never deleted, so the full history of "which seal was on which wagon, when" survives. Every security
event goes into `tamper_events`, and every human action goes into `audit_logs`. Both are **chained like a blockchain**:
each row contains a fingerprint of the row before it. The database itself refuses edits or deletions in those two tables.

`ingest_ledger` also has a composite unique key `(device_id, seq)`. It is the basis of duplicate and replay rejection.
Not every reference is a declared foreign key. Some `stations`, `trains`, `wagons`, `seals`, `devices` and `users`
references on `alerts`, `incidents`, `checkpoint_scans` and `tamper_events` are left off the diagram for clarity. They
are all listed in 05_DATABASE.md.

---

## 12. Cloud deployment architecture

> **Status: implemented for development; hardening proposed.** `docker-compose.yml` runs `db` (postgis/postgis:16-3.4),
> `mqtt` (eclipse-mosquitto:2, `infra/mosquitto.conf`), `backend` (`backend/Dockerfile`, Python 3.12, `requirements.txt` incl. `psycopg[binary]`)
> and `frontend` (`frontend/Dockerfile`, nginx with `frontend/nginx.conf`). It has been run end to end: simulator scenarios through nginx,
> a signed message published to Mosquitto and ingested, and both hash chains verified intact on PostgreSQL. The development broker
> listens on 1883 without authentication; the TLS 8883 listener, per-gateway credentials and ACLs below are the pilot configuration.

```mermaid
flowchart TB
    subgraph EDGE["Field"]
        G1["Train gateways (4G)"]
        R1["Checkpoint readers"]
        PH["Officer phones"]
        BR["Browsers (control room)"]
    end

    subgraph DC["Docker Compose host (pilot: Railway data centre / RailTel / GovCloud)"]
        NG["frontend: nginx<br/>serves React build,<br/>TLS, reverse-proxies /api and /ws"]
        BE["backend: uvicorn app.main:app<br/>FastAPI + worker + MQTT bridge"]
        MQ["mosquitto: MQTT broker<br/>8883 TLS, per-gateway credentials + ACL<br/>railrakshak/GW_ID/events, /downlink"]
        PG[("postgres: PostgreSQL 16 + PostGIS<br/>RR_DATABASE_URL")]
        VOL[("volume: evidence files<br/>RR_DATA_DIR")]
    end

    G1 -- "MQTT over TLS 8883" --> MQ
    R1 -- "HTTPS" --> NG
    PH -- "HTTPS" --> NG
    BR -- "HTTPS + WSS" --> NG
    NG -- "/api, /ws" --> BE
    MQ -- "subscribe railrakshak/+/events" --> BE
    BE --> PG
    BE --> VOL
```

`docker-compose.yml` services (current development settings, with pilot hardening noted):

| Service | Image | Key settings |
|---|---|---|
| `backend` | Python 3.12 slim + `requirements.txt` (includes `psycopg[binary]`) | `RR_DATABASE_URL=postgresql+psycopg://…`, `RR_JWT_SECRET`, `RR_RECORD_KEY`, `RR_MQTT_ENABLED=1`, `RR_MQTT_HOST=mosquitto`, `RR_MQTT_TLS=1`, `RR_CORS_ORIGINS` |
| `frontend` | nginx serving `frontend/dist` | `location /api` and `location /ws` (with `Upgrade` headers) proxied to `backend:8000` |
| `db` | `postgis/postgis:16-3.4` | schema from `backend/schema_postgres.sql` (or `init_db()` on first start) |
| `mqtt` | `eclipse-mosquitto:2` | Dev: 1883 anonymous. Pilot: TLS listener 8883, `allow_anonymous false`, ACL: gateway `RRG-xxxx` may publish only `railrakshak/RRG-xxxx/events` and subscribe only `…/downlink` |

**In simple words:** For a pilot, the system is packaged as four containers. A web server shows the dashboard, the
application server does the work, a message broker receives data from train gateways and a PostgreSQL database stores
everything. All traffic is encrypted. Each train gateway has its own login and can only post to its own channel.

**Scaling path (proposed):**

1. **Single host (pilot, ~1 division).** As above. The in-process `WRITE_LOCK` (a Python `threading.RLock`) serialises
   hash-chain writes. This is correct only with **one backend process**.
2. **Several backend replicas.** Replace `WRITE_LOCK` with `pg_advisory_xact_lock` (already noted next to `WRITE_LOCK` in `common.py`).
   Replace the in-memory WebSocket bus with Redis pub/sub or PostgreSQL `LISTEN/NOTIFY`. Run the worker as one separate
   singleton. Replace count-based codes (`common.next_code`) with sequences.
3. **Zonal / national scale.** Partition `tamper_events`, `sensor_readings` and `gps_locations` by month (and optionally
   by zone). Use a clustered broker (EMQX/HiveMQ) per zone. Keep **per-zone hash chains** (one global chain becomes a
   write bottleneck) and anchor each zone's chain head periodically into a central ledger. Add read replicas for analytics.

---

## 13. Complete seal lifecycle

Real `seals.status` values from `models.Seal.status`. Transitions are taken from `services.py`, `pipeline.py`,
`checkpoint.py` and `routes_ops.py`.

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE: POST /api/seals (register, keys shown once)
    AVAILABLE --> INACTIVE: POST /seals/ID/status active=false
    INACTIVE --> AVAILABLE: POST /seals/ID/status active=true
    AVAILABLE --> INSTALLED: install_seal (signed assignment)
    INSTALLED --> ARMED: ARMED event (door + cable closed)
    ARMED --> SUSPICIOUS: handling-like vibration, stationary, outside station
    SUSPICIOUS --> ARMED: next ARMED event
    ARMED --> TAMPERED: cable cut / door open / lid open / forced removal
    SUSPICIOUS --> TAMPERED: hard tamper signal
    ARMED --> TAMPERED: checkpoint SEAL_MISMATCH or AUTH_FAILED
    ARMED --> AUTHORIZED_OPEN: AUTH_UNLOCK with valid signed token
    AUTHORIZED_OPEN --> ARMED: re-arm (ARMED event)
    INSTALLED --> TAMPERED: enclosure opened or checkpoint mismatch
    TAMPERED --> MISSING: healthy reader cannot read tag / officer ABSENT
    ARMED --> MISSING: officer reports ABSENT
    AUTHORIZED_OPEN --> INSPECTION: removal with authorization
    ARMED --> INSPECTION: journey completed (destination de-sealing)
    INSTALLED --> INSPECTION: removal
    TAMPERED --> INSPECTION: removal (tamper history kept)
    MISSING --> INSPECTION: removal / recovered
    SUSPICIOUS --> INSPECTION: removal
    INSPECTION --> AVAILABLE: inspect passed (reuse_count + 1)
    INSPECTION --> RETIRED: inspect failed or max_reuse_cycles reached
    AVAILABLE --> RETIRED: maintenance RETIRE
    INACTIVE --> RETIRED: maintenance RETIRE
    RETIRED --> [*]
```

**In simple words:** A seal starts in stock, is fitted to a wagon, then "arms" itself. Normally it stays armed until the
destination, where it is removed, inspected and put back in stock for the next journey. If anything goes wrong on the
way, it becomes **suspicious** (orange), **tampered** (red) or **missing** (purple). Those states are "sticky": they
can't be cleared by the seal saying "I'm fine now". Only physical removal and an inspection by maintenance staff can
return the seal to service. Even then, **the record of what happened is kept forever**. After roughly 200 reuse cycles,
or a failed inspection, the seal is retired.

Notes:

- `SUSPICIOUS → ARMED` happens only if the seal sends another `ARMED` message. A `TAMPERED`/`MISSING` seal never goes
  back to `ARMED`/`SUSPICIOUS`/`INSTALLED` through device messages (`pipeline._ingest`).
- `RETIRED` and `INSPECTION` seals ignore status changes from device messages (`pipeline._ingest`).
- `inspect_seal` clears `tamper_latched` and makes the seal `AVAILABLE`. The history is kept in `tamper_events`,
  `alerts`, `seal_assignments`, `maintenance_records` and `audit_logs` (see 04_SECURITY.md §5).

---

## 14. Communication architecture comparison

Scores run from 1 (poor) to 5 (best) for each criterion. They are **engineering estimates for a design choice**, not
measured results. Model A means a cellular modem in every seal. Model B means seals send LoRa to one shared gateway
per train. Model C is Model B plus RFID/NFC checkpoints plus store-and-forward offline storage.

| Criterion | Model A: cellular per seal | Model B: seals → LoRa → train gateway | Model C: hybrid (B + RFID checkpoints + offline storage) | Why |
|---|:-:|:-:|:-:|---|
| Hardware cost per wagon | 2 | 4 | 4 | A needs a 4G modem, antenna and SIM in every seal. B and C share one gateway per rake. C adds only a low-cost passive tag per seal (readers are per station, not per wagon) |
| Network cost (recurring) | 1 | 5 | 5 | A pays for ~40–58 SIMs per rake. B and C pay for **one SIM per train** |
| Battery life | 1 | 4 | 4 | A 4G attach and transmit draws hundreds of mA at peak. A LoRa burst is ~tens of mA for a fraction of a second. The seal deep-sleeps between events |
| Range | 4 | 3 | 3 | Cellular works wherever there is coverage. LoRa only has to span one rake (~700 m), which is feasible on paper (**to be field-tested**) |
| Metallic wagon interference | 2 | 3 | 4 | Steel bodies attenuate both radios. A depends on a tower link from every wagon. B needs only wagon-to-gateway hops and can add a relay. C's passive checkpoint reads give a second path that doesn't depend on radio |
| Reliability | 3 | 3 | 5 | In A and B one failing link loses visibility. C cross-checks the active seal against an independent passive read, and the flash buffer covers outages |
| Installation complexity | 3 | 4 | 4 | A needs SIM provisioning per seal. B and C need one gateway per rake plus seal pairing. C's portal readers are a one-time station installation |
| Real-time alert capability | 4 | 4 | 4 | All three are real-time wherever coverage exists. B and C also give an **instant local Guard alarm** with no network at all |
| Nationwide scalability | 2 | 4 | 5 | A means SIM management for millions of seals. B and C scale by trains. C reuses checkpoint infrastructure at yards and interchanges |
| **Total (out of 45)** | **22** | **34** | **38** | |

### Recommendation: Model C (Model B + RFID checkpoints + offline storage)

This is what the prototype implements: seal nodes talk to the train gateway (simulated, plus reference firmware), the
gateway adds GNSS and forwards over 4G/MQTT, every message is buffered in flash, and the RFID/NFC checkpoint logic in
`checkpoint.py` cross-checks it all.

Why:

1. **It is cheap where it counts.** The expensive parts (GNSS, 4G modem, SIM, screen) appear **once per train**, not once per wagon.
2. **It survives outages by design.** Seals write to flash before sending. The gateway queues before uploading. The server de-duplicates by `(device, seq)`. A tunnel delays an alert but doesn't lose it.
3. **Two independent witnesses.** An active seal that has been destroyed or jammed goes silent. The passive tag can still be checked at the next checkpoint, and the checkpoint logic tells *reader fault*, *missed read* and *missing seal* apart, which avoids false theft alarms.
4. **The Guard is always the first responder.** The gateway's local alarm works with zero connectivity.

### Limitations (stated honestly)

| Situation | What happens | Mitigation |
|---|---|---|
| **Tunnels / deep cuttings** | No 4G and no GNSS. Events are stored and uploaded later with `buffered=true`. Location falls back to `LAST_KNOWN` with its age, or to the train's last gateway fix | Guard local alarm. Accuracy is shown on every alert. Chainage/odometry from the loco (**proposed**) |
| **Remote routes with no coverage for hours** | The control room learns late. Escalation timers start only when the alert reaches the server | Guard unit with an ACK button. A future satellite/NB-IoT fallback on the gateway (**proposed**). Higher checkpoint density |
| **Whole-train outage vs single silent seal** | The worker classifies "gateway also silent" as a network outage (INFO, no alert) and "only this seal silent while the gateway is online" as SUSPICIOUS | Implemented in `workers.check_offline` |
| **Gateway failure or theft** | All seals on the rake lose their uplink. Seals keep logging to flash, and checkpoints still verify tags | Gateway health is shown on the dashboard. **Proposed:** a second gateway in the brake van |
| **LoRa through steel bodies** | Unmeasured. Some wagons may need an external antenna or a mid-rake relay | Field trial required (see `docs/measured_simulation_results.md`, "Requires hardware") |
| **Passive tags on moving metal wagons** | Read rate at line speed is unmeasured. A low read rate is treated as `READER_FAULT`, not theft | On-metal tag inlays. Portals on slow-speed yard lines |
| **RF jamming** | A jammed seal looks like a silent seal | A silent seal with the gateway alive raises `SEAL_COMM_LOST`. The seal still logs to flash and latches tamper |

### Guard / Train Manager local alerts

- **Reference firmware.** On receiving any frame with type code `CC` (cable cut), `DO` (door open), `EO` (enclosure open)
  or `FR` (seal removed), `guardAlarm()` sounds the buzzer, blinks the alarm LED and shows "SEAL ALARM", the device and
  the event on the OLED. It also shows "Control room: sent" or "No network: stored". The Guard silences it with the ACK
  button (`train_gateway.ino`: `guardAlarm()`, `onSealFrame()`, `loop()`). The gateway does not verify signatures or
  authorizations, so a door opened under a valid authorization also shows on the Guard unit. The seal itself suppresses
  its buzzer when authorized, and the server classifies the event as AUTHORIZED.
- **Simulated.** While the virtual train is offline, tamper-type events are added to `guard_alerts` and published on the
  live bus as `guard_local` (`simulator._send`). The Simulator page shows them.
- **Server-side.** For alerts of MEDIUM or higher on a train with a guard, a `GUARD` notification row is created
  (`alerting.raise_alert`). Guard users (`guard` role) can view and acknowledge alerts and verify seals.

---

## 15. Known gaps between design and code

These are tracked so jury members and new engineers aren't surprised. Items found during the documentation review and since fixed are listed too, so the history is visible.

1. **Downlink timing (fixed in code, unverified on hardware).**
   - The gateway holds each downlink per device and transmits it about 30 ms after that seal's next uplink ACK. The seal listens for 250 ms after the ACK (`handleDownlink()`).
   - The gateway connects with `cleanSession=false`, so the broker keeps QoS 1 downlinks while the train is out of coverage.
   - The backend publishes downlinks only after the database commit (`common.after_commit`).
   - `ARM:` and `CLEAR:` frames now carry an epoch and an HMAC (`services.signed_command`) that the seal verifies before acting. `CLEAR:` is sent after a passed inspection and resets the on-device tamper latch.
   - Remaining risk: a seal that never transmits (removed or dead) never receives its downlink. That is acceptable, because it is then handled as missing.
2. **LoRa frame length (fixed).** SX127x packets are at most 255 bytes.
   - The seal firmware sends a compact payload (`{"d","s","t","e","b","m","f","x"}`), expanded by `pipeline.expand_compact` after the MAC check.
   - The longest frame, `AUTH_UNLOCK`, is about 244 bytes.
   - `emit()` checks the length before committing a sequence number. An oversize event is resent without its extras, never silently dropped.
3. **PostgreSQL driver (fixed).** `psycopg[binary]` is in `backend/requirements.txt`; the stale lock file was removed.
4. **Docker Compose (implemented).** See §12. TLS, broker authentication and ACLs are still pilot work.
5. **Envelope fields `buffered` and `gw` are not signed.**
   - `buffered` only relaxes the stale-sequence check. Duplicates are still rejected by the ledger, and forged sequence numbers fail the MAC.
   - `gw` affects reported location only.
   - Version B adds a gateway countersignature.
6. **Live-bus ordering (fixed).** Alert, checkpoint and worker messages are queued on the session and emitted after commit, so dashboards never show rolled-back state.
