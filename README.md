# RailRakshak

**Smart Seals. Secure Cargo. Safer Railways.**

RailRakshak is a reusable electronic seal and cargo-theft detection system designed for Indian Railways freight wagons, parcel vans and containers. Each seal watches the wagon door, its own seal cable and its casing. It raises an alarm on the train and in the divisional security control room, and it keeps signed records through network outages. This repository contains a working software prototype, a hardware-free IoT simulator, reference ESP32 firmware and the full design documentation.

> **Prototype status.** All railway data is synthetic, and simulated records are labelled *Simulated* everywhere in the UI. SMS and e-mail delivery are simulated. The firmware is reference code that has not yet been flashed to hardware. Battery, range and detection figures in the docs are design targets unless stated as measured. This is not an Indian Railways system.

## What works today

| Area | What you can do |
|---|---|
| Security console (16 pages) | Dashboard, live train rakes, wagon monitoring, seal management, GIS security map, alerts, incident workflow, analytics, PDF/Excel reports, device health, IoT simulator, users, audit log, settings. Dark and light themes, English and Hindi. |
| IoT simulator | Install, arm, start a journey, run normal movement, tamper, open a door, remove or replace a seal, drain the battery, drop the cellular link or GNSS, restart a device, do an authorized unlock, pass an RFID checkpoint, complete the journey. Every action goes through the same signed ingestion pipeline as real hardware. |
| RPF officer app | Phone-first PWA at `/officer`: NFC (Web NFC) or QR lookup, seal verification with GPS, offline queue with automatic sync, alert acknowledgement, photo evidence, seal install and removal. |
| Security | Per-device HMAC message authentication, replay and duplicate rejection, hash-chained append-only event and audit history (database triggers block edits), signed opening authorizations the seal can verify offline, four-eyes approval, role-based access for 7 roles, PBKDF2-SHA512 passwords. |
| Detection | Rule engine with station geofences. Vibration alone is never treated as theft. Missing seal, missed read and faulty reader are told apart. Unacknowledged alerts escalate. An Isolation Forest model runs as a labelled experiment. |
| Tests | 18 required scenarios checked end to end through the API (`backend/tests`), plus a measurement harness (`tools/measure.py`). |

## Quick start (development)

Requirements: Python 3.11+ and Node.js 20+.

```bash
# 1. Backend: API on http://127.0.0.1:8000, docs at /docs
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
uvicorn app.main:app --reload --reload-dir app

# 2. Frontend: http://localhost:5173 (proxies /api and /ws to the backend)
cd frontend
npm install
npm run dev
```

On first start the backend creates `backend/data/railrakshak.db` and loads synthetic data: 19 stations, 3 routes, 3 trains, 38 wagons, 60 seals and 90 days of resolved history. Sign in with any demo account. The password for all of them is `Rail@2026`.

| Username | Role |
|---|---|
| `admin` | System Administrator |
| `dso.delhi` | Divisional Security Officer |
| `control.op` | Control Room Operator |
| `rpf.sharma` | RPF Officer (opens the officer app) |
| `sm.kota` | Station Master |
| `guard.cont` | Guard / Train Manager |
| `maint.eng` | Maintenance Engineer |

To start again from a clean slate, stop the backend and delete `backend/data/`.

### Full stack with Docker

```bash
docker compose up --build          # http://localhost:8080
```

This runs PostgreSQL with PostGIS, a Mosquitto MQTT broker (the backend subscribes to `railrakshak/+/events`), the API and the built frontend behind nginx. Set `RR_DB_PASSWORD`, `RR_JWT_SECRET` and `RR_RECORD_KEY` before sharing a deployment.

## A 3-minute demo

1. Sign in as `control.op` and open **IoT simulator**. Choose train CONT-58701.
2. Press **Install seal**, then **Activate seal**, then **Start journey**. The rake turns green on the dashboard.
3. Press **Simulate normal movement**. The vibration is classified as normal and no alert is raised.
4. Select wagon 3 and press **Simulate tampering (cut cable)**. A critical alert arrives with an audible alarm, an officer is assigned and an incident opens.
5. Press **Disconnect internet**, then tamper with wagon 6. The Guard unit alarms locally while the control room sees nothing yet. Press **Restore internet**: the stored event syncs, marked as delivered from offline storage.
6. Press **Simulate seal removal** on wagon 8, then **Pass RFID checkpoint**. Wagon 8 turns purple (missing); intact seals verify.
7. Open the incident, acknowledge it, upload a photo, resolve it and download the PDF report. Then open **Audit log → Verify integrity**.

## Repository layout

```
backend/            FastAPI app (app/), tests, requirements, Dockerfile, schema_postgres.sql
  app/pipeline.py     single ingestion pipeline (HTTP, MQTT, simulator)
  app/rules.py        rule-based detection engine
  app/checkpoint.py   RFID/NFC checkpoint verification
  app/simulator.py    virtual seals and gateways
frontend/           React + TypeScript + Tailwind console and officer PWA
firmware/           ESP32 seal node and train gateway (Arduino/PlatformIO)
tools/              device_emulator.py (signed HTTP device), measure.py (simulation metrics)
docs/               design documentation (see below)
infra/              Mosquitto config
```

## Documentation

| File | Contents |
|---|---|
| [docs/01_PROJECT_REPORT.md](docs/01_PROJECT_REPORT.md) | Executive summary, abstract, problem analysis, solution, USP, novelty, comparison, roadmap, references |
| [docs/02_HARDWARE.md](docs/02_HARDWARE.md) | Component selection, BOMs for Version A and B, circuit, pin tables, power and battery life, enclosure, mounting, assembly, hardware tests |
| [docs/03_ARCHITECTURE.md](docs/03_ARCHITECTURE.md) | 13 Mermaid diagrams, communication model comparison |
| [docs/04_SECURITY.md](docs/04_SECURITY.md) | Threat model, implemented and proposed controls |
| [docs/05_DATABASE.md](docs/05_DATABASE.md) | Schema, keys, indexes, retention ([SQL](backend/schema_postgres.sql)) |
| [docs/06_API.md](docs/06_API.md) | REST, WebSocket, device envelope, MQTT and LoRa formats |
| [docs/07_TESTING.md](docs/07_TESTING.md) | Test plan for the 18 scenarios, targets vs measured results |
| [docs/measured_simulation_results.md](docs/measured_simulation_results.md) | Numbers from `tools/measure.py` (simulation only) |
| [docs/08_COST_FEASIBILITY.md](docs/08_COST_FEASIBILITY.md) | Costs, scenarios, TCO, ROI framework, feasibility |
| [docs/09_PITCH.md](docs/09_PITCH.md) | 12 slides, pitches, scripts, jury Q&A, poster, demo strategy |
| [docs/10_TRACEABILITY.md](docs/10_TRACEABILITY.md) | Requirement traceability matrix |

## Testing

```bash
cd backend && .venv/Scripts/python -m pytest -q      # 18 scenarios + device-path checks
.venv/Scripts/python ../tools/measure.py              # regenerates docs/measured_simulation_results.md
python tools/device_emulator.py --device <uid> --key <hex> --seq 1 --type CABLE_CUT --replay
```

## Technology

FastAPI, SQLAlchemy, SQLite or PostgreSQL/PostGIS, WebSockets, MQTT (paho, Mosquitto), scikit-learn · React 19, TypeScript, Tailwind CSS 4, Recharts, Leaflet with OpenStreetMap, Lucide · ESP32 (Arduino core), SX1276 LoRa, u-blox GNSS, SIMCom 4G · Docker Compose. Every component is open source; the only recurring costs are hosting and SIM data.

## Licence

Prototype for an innovation challenge. Add a licence before publishing.
