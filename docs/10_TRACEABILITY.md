# Requirement traceability matrix

**Status key**

- **Implemented:** working code you can run.
- **Simulated:** working, but driven by virtual hardware or a mocked external service.
- **Design:** documented, not built.
- **Not done:** an explicit gap.

Paths are relative to the repository root.

## Core seal functions (brief §2)

| Requirement | Status | Where |
|---|---|---|
| Unique authenticated electronic identity | Implemented (HMAC per device); Design (ATECC608B in Version B) | `backend/app/security.py`, `pipeline.py` step 1, `firmware/seal_node` |
| Detect unauthorized opening | Implemented / Simulated | `rules.py` `DOOR_OPEN`; reed switch GPIO27 |
| Detect seal cutting or damage | Implemented / Simulated | `rules.py` `CABLE_CUT`; loop GPIO26 plus coded-loop ADC GPIO32 |
| Detect forced removal | Implemented / Simulated | `FORCED_REMOVAL`; mount switch GPIO33 plus shock |
| Detect unauthorized replacement | Implemented | Signature failure (`SEAL_AUTH_FAILURE`); checkpoint UID mismatch (`SEAL_REPLACED`) |
| Timestamps and location | Implemented | `pipeline.resolve_location` (GPS → gateway annotation → train → last known, with accuracy) |
| Local alerts | Simulated (guard unit); Design (firmware buzzer/OLED) | `simulator._send` guard alerts; `train_gateway.ino guardAlarm` |
| Remote alerts | Implemented | `alerting.raise_alert`, WebSocket bus |
| Store during outages and auto-sync | Implemented / Simulated | Simulator flash (SQLite), `pipeline.ingest_batch`, firmware LittleFS logs |
| Contactless verification | Implemented (SUN-style MAC check); Simulated (tag taps); Web NFC in officer app | `checkpoint.py`, `frontend/src/pages/Officer.tsx` |
| Battery health monitoring | Implemented | Heartbeats → `sensor_readings`, low-battery alert, device health page |
| Secure event history | Implemented | Hash-chained `tamper_events` and `audit_logs` with append-only triggers (`db_init.py`) |
| Authorized opening and reuse | Implemented | `services.request/approve_authorization`, `inspect_seal`; four-eyes rule in `routes_ops.decide` |
| Minimal structural modification | Design | `docs/02_HARDWARE.md`, mounting section |

## Hardware (brief §3)

| Requirement | Status | Where |
|---|---|---|
| Component list, BOM with Indian prices, Versions A and B | Design | `docs/02_HARDWARE.md`, `docs/08_COST_FEASIBILITY.md` |
| Block diagram, circuit, pin tables | Design | `docs/02_HARDWARE.md`, `docs/03_ARCHITECTURE.md` |
| Power, battery calculation, life estimate | Design (estimate only) | `docs/02_HARDWARE.md` |
| Embedded firmware | Implemented as reference code, **not compiled or flashed** | `firmware/seal_node`, `firmware/train_gateway`, `firmware/platformio.ini` |
| Enclosure, attachment, assembly, hardware tests | Design | `docs/02_HARDWARE.md` |
| Passive RFID vs active IoT explained | Design | `docs/02_HARDWARE.md`, `checkpoint.py` docstring |

## Security layers (brief §4)

| Layer | Status | Notes |
|---|---|---|
| L1 identity, wagon binding, signed install record | Implemented | `SealAssignment.record_signature` |
| L2 physical tamper, persistent latch | Implemented / Simulated | `tamper_latched`; NVS latch in firmware |
| L3 GPS, geofences, last-known fallback, accuracy | Implemented | Station `geofence_m`; route geometry is a straight-line approximation |
| L4 offline: storage, sync, dedupe, anti-modification | Implemented | Ingest ledger, flash write-ahead, append-only triggers |
| L4 encrypted storage | Design | ESP32 flash encryption (`docs/04_SECURITY.md`) |
| L5 rule-based fraud detection | Implemented | `rules.py`, unscheduled stops, high-risk zones (`alerting.high_risk`) |
| L5 AI (Isolation Forest) | Implemented as an experiment, not used for alerting | `routes_analytics.anomalies`; training data needs in Analytics page and report |
| L6 fixed portals and handheld readers | Simulated | `checkpoint.process_pass`, simulator portal reads |
| L6 mobile verification | Implemented | `/api/mobile/verify`, officer PWA |
| L6 camera-based identification | **Not done** | Future enhancement (OCR of wagon numbers at portals) |
| Missing seal vs failed reader or missed scan | Implemented | `MISSED_READ` / `READER_FAULT` / `NOT_VERIFIED` / `MISSING` |

## Communication (brief §5)

| Requirement | Status | Where |
|---|---|---|
| Compare models A, B, C and recommend one | Design | `docs/03_ARCHITECTURE.md` |
| Shared train gateway | Simulated, plus firmware reference | `simulator.gateway_event`, `train_gateway.ino` |
| Guard / Train Manager alerts | Simulated | Guard notifications and local guard unit |
| Tunnel, remote route and outage limitations | Design | `docs/03_ARCHITECTURE.md` |

## Software modules (brief §6)

| Module | Status | Where |
|---|---|---|
| A Admin dashboard (all listed KPIs, live alerts, map) | Implemented | `pages/Dashboard.tsx`, `/api/dashboard/summary` |
| B Live train monitoring with 7 status colours plus icons and labels | Implemented | `components/TrainRake.tsx`, `WagonPanel.tsx` |
| C Live GIS map with filters | Implemented | `pages/LiveMap.tsx`, `/api/map` |
| D Real-time alerts (all listed fields, audible alarm, escalation) | Implemented | `pages/Alerts.tsx`, `alerting.py`, `workers.escalate` |
| D SMS, e-mail, push and tablet delivery | Simulated (logged as `SIMULATED`) | `notifications` table |
| D Control-room tablet procurement estimate | Design | `docs/08_COST_FEASIBILITY.md` |
| E RPF mobile app | Implemented as a **PWA** (not Flutter or React Native) | `pages/Officer.tsx`; uses the same API a native app would |
| F Incident workflow, tamper-evident trail | Implemented | `pages/IncidentDetail.tsx`, `routes_ops` incidents |
| G Device management, firmware versions | Implemented (firmware OTA is Design) | `pages/Devices.tsx`, `pages/Seals.tsx` |
| H Analytics and reports, PDF and Excel | Implemented | `routes_analytics.py`, `pages/Analytics.tsx`, `pages/Reports.tsx` |
| Prevented-loss reporting | Implemented as officer-entered values only | Never estimated by the system |

## Simulator (brief §7)

| Requirement | Status | Where |
|---|---|---|
| All 14 required buttons, plus checkpoint, restart, replay and suspicious halt | Implemented | `pages/Simulator.tsx`, `simulator.Simulator._do` |
| Same event schema and pipeline as hardware | Implemented | `pipeline.ingest` is the only entry point; frame format matches the firmware |
| Simulated data labelled | Implemented | `simulated` flag on every table; *Simulated* tags in the UI |

## Stack (brief §8)

| Item | Status | Notes |
|---|---|---|
| React, TypeScript, Tailwind, Recharts, Lucide, Leaflet with OSM | Implemented | |
| Shadcn UI | Not used | A small custom component set (`components/ui.tsx`) keeps the bundle and visual system tight |
| FastAPI, REST, WebSockets, MQTT, background workers | Implemented | Workers are threads (`workers.py`) |
| PostgreSQL / PostGIS | Implemented via Docker Compose; SQLite for development | Distances computed in Python; PostGIS columns optional (`schema_postgres.sql`) |
| SQLite for offline storage | Implemented | Simulator device flash; officer app uses `localStorage` |
| Redis | Not used | Not justified at prototype scale; the in-process bus would move to Redis pub/sub when running multiple instances |
| Docker and Compose | Implemented | `docker-compose.yml` |

## Pages (brief §9)

All 16 are implemented, plus the officer app:

| # | Page | Route |
|---|---|---|
| 1 | Landing | `/` |
| 2 | Login | `/login` |
| 3 | Dashboard | `/app` |
| 4 | Live train tracking | `/app/trains` |
| 5 | Wagon monitoring | `/app/wagons` |
| 6 | Smart seal management | `/app/seals` |
| 7 | Live security map | `/app/map` |
| 8 | Alerts | `/app/alerts` |
| 9 | Incidents | `/app/incidents` |
| 10 | Analytics | `/app/analytics` |
| 11 | Reports | `/app/reports` |
| 12 | Device health | `/app/devices` |
| 13 | IoT simulator | `/app/simulator` |
| 14 | Users | `/app/users` |
| 15 | Audit log | `/app/audit` |
| 16 | Settings | `/app/settings` |
| — | Officer app | `/officer` |

Light and dark modes, Hindi and English (navigation, status labels and key terms), collapsible sidebar, responsive layout.

## Data, security and operations (brief §10–15)

| Requirement | Status | Where |
|---|---|---|
| All 20 listed entities | Implemented | `models.py` (plus ingest ledger, authorizations, firmware, readers, scans, settings) |
| ER diagram, SQL schema, indexes, retention | Design and SQL | `docs/05_DATABASE.md`, `backend/schema_postgres.sql` |
| Migrations | Partial | `create_all` plus triggers; Alembic proposed |
| No plaintext passwords on seals | Implemented | Seals hold only keys; openings use signed tokens |
| RBAC, 7 roles | Implemented | `security.ROLE_DEFS`, `require()` |
| Replay protection | Implemented | Ingest ledger, stale-sequence check, tag counters |
| Secure MQTT, TLS, secure OTA, key management | Design | `docs/04_SECURITY.md`; broker config notes |
| Records preserved after reset or reuse | Implemented | Asserted in the scenario tests |
| 13 Mermaid diagrams | Design | `docs/03_ARCHITECTURE.md` |
| Environmental requirements and compatibility | Design | `docs/02_HARDWARE.md` |
| 18 test scenarios and metrics | Implemented (simulation) | `docs/07_TESTING.md`, `backend/tests`, `tools/measure.py` |
| Costs, TCO, ROI, feasibility | Design | `docs/08_COST_FEASIBILITY.md` |
| Deliverables 1–30, presentation, pitches, Q&A | Docs | `docs/01_PROJECT_REPORT.md`, `docs/09_PITCH.md` |
