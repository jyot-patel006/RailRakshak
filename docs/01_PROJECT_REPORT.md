# RailRakshak: Project Report

**Smart Electronic Seal and Railway Cargo Theft Detection System**
*Smart Seals. Secure Cargo. Safer Railways.*

This report is written for innovation-challenge reviewers and railway security stakeholders. It summarises what RailRakshak is, why it is needed, how it works, what has been built and verified, and what remains before a field pilot. Detailed designs are in the companion documents listed in [§16](#16-companion-documents).

---

## 1. Executive summary

Freight and parcel cargo on Indian Railways is still secured mainly by mechanical locks, plastic or lead seals and manual inspection. A broken seal is usually discovered only at the next inspection, often hundreds of kilometres from where it was broken, with no record of when or where it happened.

RailRakshak replaces the passive seal with a reusable **electronic seal** that watches:

- the **seal cable** (a conductive loop),
- the **wagon door** (a magnetic reed switch),
- its own **enclosure** (a lid switch),
- its **mounting** (a removal switch),
- and **vibration** (an accelerometer).

Seals report over LoRa to **one shared gateway per train**. The gateway adds GNSS position and forwards events over 4G to a central server, and it sounds an alarm for the Guard or Train Manager straight away. When there is no network, as in tunnels or remote sections, every event is kept in signed form on the seal and the gateway and synchronised automatically later. Passive **NFC/RFID tags** on each seal let fixed portals and RPF phones independently verify seal identity at yards and interchanges.

On the server, a rule engine decides what each event means:

- an opening inside a station with a signed authorization is **authorized**;
- a cable cut outside station limits is **critical**;
- running-train vibration is **normal**.

Alerts reach a control-room console, RPF officers' phones and the Guard. Every event and administrative action is kept in a hash-chained, append-only history that survives seal reuse.

**What exists today** is a working software prototype:

- a 16-page security console,
- an RPF officer app,
- a hardware-free IoT simulator that drives the same ingestion pipeline real hardware would use,
- reference ESP32 firmware for the seal and the gateway,
- an automated test suite that checks the 18 required scenarios end to end.

It also runs as a Docker stack with PostgreSQL and an MQTT broker. Hardware has been designed but **not yet built or measured**.

## 2. Abstract (250 words)

Cargo theft and seal tampering on railway freight are typically discovered late, at the next manual inspection, leaving no reliable record of when or where a wagon was opened. We present RailRakshak, a reusable IoT electronic seal and monitoring platform for Indian Railways wagons, parcel vans and containers. Each seal combines a conductive seal-cable loop, a door reed switch, an enclosure switch, a removal switch and an accelerometer with an ESP32 microcontroller, a LoRa radio and an authenticated NFC tag. Seals sleep almost continuously and wake on any physical change. They sign each event with a per-device key, store it in flash and send it to a shared train gateway, which adds GNSS position, alarms the Guard locally and forwards events over 4G. During network outages events are buffered and later synchronised; duplicates and replays are rejected. A server-side rule engine combines sensor state, train speed and station geofences, so that authorized openings, transit vibration and genuine tampering are told apart. Passive tag checks at portals and by RPF phones independently confirm seal identity and distinguish a missing seal from a missed read or a faulty reader. Events and audit records are hash-chained and append-only, so tamper history survives seal reuse. We implemented the complete software stack: console, officer app, simulator, analytics and reports. An automated suite verifies eighteen operational scenarios through the same pipeline intended for hardware. Simulated pipeline latency is in the tens of milliseconds. Hardware battery life, radio coverage and field detection accuracy remain to be measured in a controlled pilot.

## 3. Problem analysis

### 3.1 Current practice

| Element | Practice today | Weakness |
|---|---|---|
| Seals | Plastic or lead seals, mechanical locks | Can be cut and replaced with lookalikes; no evidence of *when* |
| Detection | Manual inspection at yards and destination | Delay of hours to days; location unknown |
| Verification | Visual check of seal number by staff or RPF | Labour-intensive and error-prone; cannot detect cloned seals |
| Records | Paper registers, local spreadsheets | No central view; investigations reconstruct events by hand |
| Response | RPF informed after discovery | The opportunity to intercept has passed |

### 3.2 Root causes

1. **Seals are passive.** A seal can show that it was broken, but it cannot report *when* or *where*.
2. **Rakes run long distances through low-coverage terrain.** Any connected solution must work offline.
3. **Wagons are steel boxes.** Radio inside and between them is attenuated, so per-wagon cellular is unreliable and expensive.
4. **Openings are sometimes legitimate** (customs, commercial checks, destination unloading). A useful system must tell authorized from unauthorized access.
5. **Records can be altered.** Investigations need evidence that has not been edited afterwards.

### 3.3 Design requirements derived

The system must provide:

- **real-time** detection where coverage exists;
- **guaranteed recording** where it does not;
- **identity** that is hard to clone;
- **context** (speed, location, authorization) to avoid false alarms;
- **low per-wagon cost** with reuse;
- **minimal modification** to rolling stock;
- **tamper-evident history.**

## 4. Proposed solution

The design is described in full in [03_ARCHITECTURE.md](03_ARCHITECTURE.md). In outline:

```
Wagon seals (ESP32 + sensors + LoRa + NFC tag)
      │ LoRa 865–867 MHz, signed frames, ACKed
      ▼
Train gateway (loco or brake van): GNSS + 4G + Guard alarm unit + flash queue
      │ MQTT over 4G (store-and-forward)
      ▼
Central server: one ingestion pipeline → rule engine → alerts and incidents
      │                               │
      ▼                               ▼
Control room console          RPF officer app, Guard notifications
      ▲
RFID/NFC checkpoints (portals, handheld readers, phones): independent verification
```

**Recommended architecture: Model C (hybrid).** Model A gives each seal its own cellular connection; that costs too much and suffers inside steel wagons. Model B adds a shared LoRa gateway per train, which gives near-real-time alerts at low cost. Model C is Model B plus passive tag checkpoints, which still work when an active seal is dead, removed or jammed. Offline storage on both the seal and the gateway covers coverage gaps.

**Seal lifecycle:**

1. Register.
2. Install and bind to a wagon (signed record).
3. Arm.
4. Monitor.
5. Authorized opening or alarm.
6. Remove.
7. Inspect.
8. Reuse or retire.

The history is never erased.

## 5. Unique selling proposition

1. **It tells you where and when, not just that.** Tampering is detected the moment it happens and located by train GNSS, with an explicit accuracy and source on every location.
2. **It keeps working through outages.** The Guard is alarmed locally, and signed events sync later with duplicate and replay protection.
3. **It distinguishes real theft from noise.** Train speed, station geofences and signed authorizations keep normal running and legitimate openings out of the alert queue.
4. **It produces evidence that holds up.** Per-device message authentication, cloned-tag detection and an append-only, hash-chained event and audit history mean edits to the record can be detected.
5. **It is cheap per wagon and reusable.** One gateway serves a whole rake. A seal is estimated at about ₹3,000 for the student prototype and about ₹9,000 for the industrial version at volume, and it is reused for many journeys. Over five years, 10,000 wagons are estimated at about ₹3,700 per wagon per year all-in. These are estimates; see [08_COST_FEASIBILITY.md](08_COST_FEASIBILITY.md).

## 6. Innovation and novelty

- **One pipeline for hardware and simulation.** The simulator produces byte-identical signed messages that enter the same ingestion function as HTTP and MQTT traffic. A demonstration therefore exercises the production code path, not a mock.
- **Offline-verifiable authorizations.** An opening approval is a token the seal checks with its own key, so authorized opening works without network, is bound to one seal, one station and a time window, and needs two people (requester and approver).
- **Missing versus missed.** Checkpoint logic combines the passive tag read, the active seal's radio status and the reader's health. This avoids the most common failure of RFID-only schemes: raising theft alarms for missed reads.
- **Location honesty.** Every alert says whether its position came from GNSS, the gateway, or a last-known fallback, and how accurate it is.
- **Sticky tamper state.** Once tripped, a tamper latch survives restarts and battery swaps. Only a recorded inspection returns a seal to service, and the earlier tampering stays in the history.

## 7. Existing versus proposed system

| Aspect | Existing | RailRakshak |
|---|---|---|
| Detection time | At the next manual inspection (hours to days) | Seconds where there is coverage; on reconnection otherwise, with the Guard alarmed immediately |
| Location of incident | Unknown; inferred afterwards | GNSS or gateway position with an accuracy indicator; last-known fallback |
| Seal identity | Printed number | Authenticated NFC tag plus signed electronic identity; clones detected |
| Replacement detection | Visual, easily defeated | Signature failure plus checkpoint UID mismatch |
| Authorized openings | Paper or verbal | Signed, time-boxed, station-bound, four-eyes approval |
| Records | Paper and local files | Central, append-only, hash-chained, exportable to PDF and Excel |
| Manual inspection effort | Every wagon at every check | Exceptions only; portals and phones verify the rest |
| Analytics | Little or none | Hot-spot stations, route risk, response times, device health |
| Reuse | Single-use seals | Reusable for many journeys after inspection |

## 8. Hardware architecture (summary)

**Version A** is the student prototype. It is built from commodity modules:

- ESP32-WROOM-32,
- SX1276/78 LoRa (Ra-02),
- MPU-6050 accelerometer,
- DS3231 RTC,
- seal-cable loop with resistance coding,
- reed, lid and mount switches,
- an 18650 cell with protected charging,
- buzzer and LEDs, in an IP-rated ABS box.

**Version B** is the industrial design. It adds:

- a secure element for keys,
- an NTAG 424 DNA authenticated tag,
- a long-life primary or LiFePO₄ cell,
- a steel-braided sensing cable,
- a rugged IP67/IP68 enclosure,
- railway-grade testing.

Full BOMs, pin tables, the power budget and the battery-life estimate are in [02_HARDWARE.md](02_HARDWARE.md). The firmware is in `firmware/`; it is reference code and has not been flashed to hardware yet.

## 9. Software architecture (summary)

| Layer | Implementation |
|---|---|
| Backend | Python FastAPI, SQLAlchemy, SQLite (development) or PostgreSQL/PostGIS (Docker); WebSocket live bus; MQTT bridge; background workers for offline detection, escalation and authorization expiry |
| Detection | Rule engine (`rules.py`); checkpoint verification (`checkpoint.py`); experimental Isolation Forest on vibration features, not used for alerting |
| Frontend | React, TypeScript, Tailwind CSS, Recharts, Leaflet with OpenStreetMap; 16 console pages; English and Hindi; dark and light themes |
| Officer app | Phone-first PWA: Web NFC, QR, GPS capture, offline queue with idempotent sync, photo evidence |
| Security | HMAC per device, replay ledger, append-only hash chains, RBAC for 7 roles, PBKDF2-SHA512 passwords, JWT; see [04_SECURITY.md](04_SECURITY.md) |
| Data | 20+ tables; see [05_DATABASE.md](05_DATABASE.md) and `backend/schema_postgres.sql` |
| API | REST, WebSocket, device envelope, MQTT and LoRa formats; see [06_API.md](06_API.md) and `/docs` on a running server |

## 10. Results so far

| Item | Status |
|---|---|
| 18 required operational scenarios | Pass, automated end to end through the API (`backend/tests`) |
| PostgreSQL and MQTT deployment | Verified with Docker Compose: scenarios, an MQTT-ingested signed message, and hash-chain integrity |
| Pipeline latency (simulation) | Tens of milliseconds from signed event to alert; see [measured_simulation_results.md](measured_simulation_results.md) |
| Hardware | Designed, not built. No battery, range or field accuracy has been measured. |

Proposed field targets and the hardware test plan are in [07_TESTING.md](07_TESTING.md).

## 11. Feasibility (summary)

**Technical.** Every component is commercially available, and the software is complete enough to pilot. The main open risks are:

- radio performance across a full rake of steel wagons;
- tuning vibration thresholds on real wagons;
- enclosure survival under railway vibration and weather.

**Operational.** The system fits existing roles: the control room, RPF, Station Masters, Guards and maintenance. Seal installation takes about as long as a conventional seal plus one tap or scan.

**Regulatory.** LoRa uses the licence-exempt 865–867 MHz band (verify current WPC notification). Cellular gateways need M2M SIMs with KYC. Rolling-stock fitment would follow the RDSO approval path. Data should be hosted in India.

**Economic.** All figures are estimates:

| Scenario | Estimate |
|---|---|
| One 50-wagon train (pilot batch) | About ₹12.7 lakh capex; about ₹20.6 lakh 5-year total cost of ownership |
| 10,000 wagons | About ₹13.2 crore capex and about ₹1.07 crore a year to operate; about ₹18.7 crore 5-year TCO |
| Break-even for 10,000 wagons | About ₹3.7 crore a year in avoided losses and inspection effort |

The ROI is a formula with clearly labelled inputs, not invented savings. A pilot would supply real inputs from the officer-entered loss and cargo-intact values the system already records. Details are in [08_COST_FEASIBILITY.md](08_COST_FEASIBILITY.md).

**Two design points from the hardware study:**

- NFC tags read at only a few centimetres, so they suit handheld checks. Fixed portals on passing trains need UHF tags, so Version B carries both.
- Only the gateway has GNSS; a seal's location is the train's position when the gateway receives its message.

## 12. Implementation roadmap

| Phase | Scope | Exit criteria |
|---|---|---|
| 1. Research and selection | Problem study, architecture choice | Model C chosen *(done)* |
| 2–7. Design and software | Hardware design, architecture, UI, backend, simulator, firmware | Prototype and tests *(done in this repository)* |
| 8. Hardware integration | Build 10 Version A seals and 1 gateway; flash and fix firmware; bench tests | Every sensor detected on the bench; current profile measured |
| 9. Yard trials | One rake in a yard; LoRa survey; staged tampering; portal reads | Coverage map; detection results for each attack type |
| 10. Controlled pilot | 1–2 rakes on one route with RPF escort, 3 months | False alarms per 10,000 wagon-km; alert latency; operator feedback |
| 11. Version B | Secure element, rugged enclosure, environmental pre-compliance | Test reports against IEC 60529, IEC 60068-2, IEC 61373 / EN 50155 |
| 12. Divisional rollout | One division, integration with existing railway IT | Agreed SOPs; RDSO approval path |

## 13. Future enhancements

- Camera and OCR at portals to read wagon numbers and capture door images at checkpoints.
- Integration with railway freight-operations IT, so seals bind automatically to rake and consignment data.
- ECDSA device signatures and mutual-TLS MQTT using the Version B secure element; signed OTA firmware.
- A machine-learning model trained on labelled field vibration once pilot data exists.
- Energy harvesting (vibration or solar) for gateways on brake vans.
- A native Android app if Web NFC proves limiting on target devices.
- Container-specific variants (twist-lock and door-bar mounts) for ICD and port operations.

## 14. Limitations (stated plainly)

- Synthetic data only. There has been no field deployment.
- Firmware has not been compiled for or tested on hardware.
- SMS, e-mail and push are simulated.
- Route geometry is a straight-line approximation between stations.
- Vibration thresholds are placeholders until field data is recorded.
- A determined attacker with physical access and time can defeat any seal. The goal is fast, located, evidenced detection, not prevention.

## 15. Research references

Primary sources to consult and cite. Verify current editions before relying on them.

1. IEC 60529, *Degrees of protection provided by enclosures (IP Code).*
2. IEC 60068-2 series, *Environmental testing* (cold, dry heat, damp heat, vibration, shock).
3. IEC 61373, *Railway applications: rolling stock equipment, shock and vibration tests.*
4. EN 50155 / IEC 60571, *Railway applications: electronic equipment used on rolling stock.*
5. ISO 17712, *Freight containers: mechanical seals* (classification of indicative, security and high-security seals).
6. ISO 18185, *Freight containers: electronic seals.*
7. NXP, *NTAG 424 DNA* data sheet and application note on Secure Unique NFC (SUN) messages.
8. Microchip, *ATECC608B* data sheet.
9. Semtech, *SX1276/77/78/79* data sheet; LoRa modulation basics.
10. Espressif, *ESP32 Technical Reference Manual* (deep sleep, RTC GPIO, flash encryption, secure boot).
11. Liu, Ting, Zhou, *Isolation Forest*, IEEE ICDM 2008.
12. Government of India, Department of Telecommunications / WPC: notification on licence exemption for the 865–867 MHz band.
13. RDSO (Research Designs & Standards Organisation): procedures for vendor and product approval.
14. Indian Railways / Ministry of Railways annual reports and statistical summaries, for fleet size and freight volumes.
15. OWASP, *Password Storage Cheat Sheet* (PBKDF2 parameters).

## 16. Companion documents

| # | Deliverable | Location |
|---|---|---|
| 1–9 | Title, tagline, executive summary, abstract, problem, solution, USP, novelty, comparison | This report |
| 10, 12, 13 | Hardware architecture, circuit, components | [02_HARDWARE.md](02_HARDWARE.md) |
| 11 | Software architecture and diagrams | [03_ARCHITECTURE.md](03_ARCHITECTURE.md) |
| 14 | Embedded firmware | `firmware/` |
| 15–19 | Frontend, backend, database, mobile app, simulator | `frontend/`, `backend/`, [05_DATABASE.md](05_DATABASE.md) |
| 20 | API documentation | [06_API.md](06_API.md) |
| 21 | Testing | [07_TESTING.md](07_TESTING.md), [measured_simulation_results.md](measured_simulation_results.md) |
| 22–23 | Cost and feasibility | [08_COST_FEASIBILITY.md](08_COST_FEASIBILITY.md) |
| 24–26 | Roadmap, future, references | This report |
| 27–28 | README and installation | [README.md](../README.md) |
| 29 | Traceability | [10_TRACEABILITY.md](10_TRACEABILITY.md) |
| — | Security | [04_SECURITY.md](04_SECURITY.md) |
| — | Presentation, pitches, Q&A, poster | [09_PITCH.md](09_PITCH.md) |
