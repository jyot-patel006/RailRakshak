# RailRakshak — Database Design

> Source of truth: `backend/app/models.py` (SQLAlchemy 2). A hand-written PostgreSQL equivalent, with optional
> PostGIS columns, is in [`backend/schema_postgres.sql`](../backend/schema_postgres.sql). It was checked column by
> column against SQLAlchemy's own PostgreSQL DDL for these models: names, types, NOT NULL, primary, unique and
> foreign keys, and all 31 indexes match.
> The ER diagram is in [03_ARCHITECTURE.md §11](03_ARCHITECTURE.md#11-database-er-diagram).

---

## 1. Engine and conventions

| Topic | Current implementation |
|---|---|
| Default engine | SQLite file `backend/data/railrakshak.db` (`RR_DATA_DIR` overrides the folder). Pragmas: `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=30000` (`db.py`) |
| PostgreSQL | Set `RR_DATABASE_URL=postgresql+psycopg://…`. `psycopg[binary]` is included in `backend/requirements.txt`; `docker compose up` uses PostgreSQL by default |
| Timestamps | **Naive UTC** everywhere (`db.utcnow()`), stored as `TIMESTAMP WITHOUT TIME ZONE` |
| Primary keys | Integer surrogate `id` on every table except `system_settings` (`key`) |
| Defaults | Applied by SQLAlchemy in Python. `schema_postgres.sql` adds equivalent `DEFAULT` clauses for manual inserts |
| Synthetic marker | `simulated BOOLEAN` on every table that can hold field data (trains, devices, sensor readings, GPS, events, alerts, incidents, sync records, readers, scans). Seed data and simulator output are `true`. Data from `/api/ingest/*` and the officer app is `false`, unless the payload itself says `"simulated": true` |
| Append-only tables | `tamper_events`, `audit_logs`: UPDATE/DELETE blocked by triggers and every row hash-chained (§4) |
| Sessions | `expire_on_commit=False`, `autoflush=False` (`db.SessionLocal`) |

---

## 2. Table-by-table description

Notation: **PK** primary key, **UK** unique, **FK** foreign key, **IX** indexed. "→ table" means a foreign key.

### 2.1 Identity and access

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `roles` | The seven RBAC roles and their permission lists | PK `id`, UK `name` | `permissions` JSON list, e.g. `["*"]` for admin. Seeded from `security.ROLE_DEFS` |
| `users` | Console and app users | PK `id`, UK+IX `username`, FK `role_id` → roles | `password_hash` (`pbkdf2_sha512$210000$salt$digest`), `active`, `division`, `language`, `last_login` |
| `security_officers` | RPF/DSO officer profile used for auto-assignment | PK `id`, UK `user_id` → users, UK `badge_no`, FK `post_station_id` → stations, IX `division` | `on_duty`, `rank`, `phone`. `alerting.pick_officer` selects on-duty officers in the station's division, preferring the one with the fewest open alerts |

### 2.2 Railway network and rolling stock

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `stations` | Stations, yards and checkpoints | PK `id`, UK `code` | `lat`, `lon`, `geofence_m` (1500 m, 2500 m for yards in the seed), `division`, `zone`, `is_checkpoint`, `is_yard`, `name_hi` (Hindi) |
| `routes` | Freight corridors | PK `id`, UK `code` | `distance_km` |
| `route_stops` | Ordered stops on a route | PK `id`, FK `route_id` → routes (IX), FK `station_id` → stations | `seq`, `km` (chainage from origin), `is_scheduled_stop` |
| `trains` | A rake on a journey | PK `id`, UK `number`; FKs `route_id`, `guard_user_id` → users, `last/next/origin/dest_station_id` → stations | `status` (SCHEDULED/RUNNING/HALTED/COMPLETED), live `lat/lon/speed_kmh/progress_km`, `position_source` (GPS/LAST_KNOWN/SCHEDULE), `position_at`, `stopped_since` (used by the unscheduled-stop rule) |
| `wagons` | Wagons / parcel vans / container flats | PK `id`, UK `number`, FK `train_id` (IX), `origin/dest_station_id` | `wagon_type` (BLCS, VPU, SLR, BCN…), `position` in rake (also used for the location-uncertainty offset), `cargo`, `consignor`, `declared_value_inr` (optional, never estimated), `rfid_wagon_tag` |

### 2.3 Devices

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `devices` | All active electronics: `SEAL_NODE`, `GATEWAY`, `READER` | PK `id`, UK+IX `device_uid` | `secret_hex` (per-device HMAC key. **Plain text in the prototype**, see 04_SECURITY F8), `status` (ACTIVE/INACTIVE/MAINTENANCE/RETIRED), health (`battery_pct`, `battery_mv`, `temp_c`, `rssi`, `online`, `last_seen`), **`last_seq`** (highest accepted sequence), last fix (`last_lat/lon/last_fix_at/gps_accuracy_m`), `low_battery_flag`, `hw_version`, `firmware_version` |
| `gateways` | Train gateway ↔ device ↔ train binding | PK `id`, UK `gateway_uid`, UK `device_id` → devices, UK `train_id` → trains | `cellular_online`, `gps_fix`, `lat/lon/accuracy_m`, `last_seen` |
| `rfid_readers` | Fixed portals, handheld readers and the virtual `MOBILE-APP` reader | PK `id`, UK `reader_uid`, FK `station_id` | `kind` (FIXED_PORTAL/HANDHELD/MOBILE_APP), `status` (OK/FAULT), `last_heartbeat` |
| `firmware_releases` | Release catalogue that the maintenance FIRMWARE_UPDATE action checks against | PK `id` | `version`, `hw_version`, `sha256`, `signature` (**seeded values are placeholders**, and no signature verification exists) |

### 2.4 Seals and custody

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `seals` | The reusable e-seal (mechanical body + NFC tag + optional electronics) | PK `id`, UK `serial` (printed/QR), UK `seal_uid` (NFC UID), UK `device_id` → devices, FK `last_verified_station_id`, IX `status` | `tag_key_hex` (SUN CMAC key), `tag_counter` (last accepted tap counter), `status` (10 values, see the lifecycle in 03 §13), `status_reason`, `tamper_latched`, `reuse_count` / `max_reuse_cycles` (200), `last_verified_at`, `retired_at` |
| `seal_assignments` | **Custody record**: which seal was on which wagon, from when to when | PK `id`; FKs `seal_id` (IX), `wagon_id` (IX), `train_id` (IX), `install_station_id`, `installed_by_id`, `removed_by_id` → users, `authorization_id` → authorizations; IX `active` | `record_signature` = server HMAC over {seal, uid, wagon, train, by, at}. Rows are **closed** (`active=false`, `removed_at`, `removal_reason`), never deleted. The code enforces at most one active assignment per wagon (`services.install_seal`), but there is no DB constraint for it |
| `authorizations` | Opening permissions | PK `id`, UK `code`; FKs `seal_id`, `wagon_id`, `station_id`, `requested_by_id`, `approved_by_id` | `status` PENDING/APPROVED/REJECTED/USED/EXPIRED, `valid_from/valid_to`, `token` = HMAC(device key, `code|seal_uid|valid_to_epoch`) |

### 2.5 Telemetry and ingestion

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `ingest_ledger` | Every accepted `(device, seq)` pair: the **replay/duplicate barrier** | PK `id`, FK `device_id`, **UK `(device_id, seq)`** `uq_ledger_device_seq` | `received_at`, `payload_sha256` |
| `sensor_readings` | Heartbeat telemetry (seal nodes only) | PK `id`, FK `device_id`, **IX `(device_id, ts)`** `ix_sensor_device_ts` | `ts` (device time), `battery_*`, `temp_c`, `rssi`, `cable_ok`, `door_closed`, `enclosure_closed`, `vib_rms_g`, `buffered` |
| `gps_locations` | Train track from gateway POSITION messages | PK `id`, FKs `device_id`, `train_id`, **IX `(train_id, ts)`** `ix_gps_train_ts` | `fix`, `accuracy_m`, `speed_kmh`, `source` (GPS/LAST_KNOWN) |
| `offline_sync_records` | One row per batch upload (gateway backlog flush) | PK `id` | `source_uid`, `received`, `accepted`, `duplicates`, `rejected`, `oldest_event_ts`, `newest_event_ts` |

### 2.6 Security events and response

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `tamper_events` | **Append-only, hash-chained** record of every non-heartbeat event (tamper, authorized, checkpoint, offline, low battery, gateway events) | PK `id`, UK `hash`; FKs `device_id`, `seal_id` (IX), `wagon_id` (IX), `train_id` (IX), `nearest_station_id` (IX); IX `event_type`, `device_ts` | `classification` (INFO/NORMAL/SUSPICIOUS/TAMPER/AUTHORIZED), `device_ts` (when it happened) vs `received_at` (when the server got it), `lat/lon/accuracy_m/location_source`, `station_distance_m`, `via`, `buffered`, `signature_valid`, `payload_raw` (exact signed text), `prev_hash` |
| `alerts` | Actionable alerts | PK `id`, UK `code`; FKs `event_id` → tamper_events, `train_id` (IX), `wagon_id`, `seal_id`, `device_id`, `nearest_station_id`, `assigned_officer_id` → security_officers, `acknowledged_by_id` → users; IX `alert_type`, `severity`, `status`, `created_at` | `recommended_response`, `escalation_level` (0/1/2), `occurrences` (dedupe counter), `high_risk_zone`, location fields |
| `notifications` | Every message generated for an alert | PK `id`, FK `alert_id` (IX) | `channel` (WEB/SMS/EMAIL/PUSH/GUARD/TABLET), `recipient`, `message`, `status`. The code writes `SIMULATED` or `DELIVERED`, although the model comment lists SIMULATED/SENT/FAILED/QUEUED |
| `incidents` | Case file for HIGH/CRITICAL alerts | PK `id`, UK `code`; FKs `alert_id`, `train_id`, `wagon_id`, `seal_id`, `station_id`, `assigned_officer_id`; IX `created_at` | `status` (8-step forward-only workflow), `outcome`, `resolution`, `loss_inr` / `protected_value_inr` (**officer-entered only**) |
| `investigation_records` | Timeline of an incident: actions, notes, evidence | PK `id`, FK `incident_id` (IX, NOT NULL), FK `user_id` | `action`, `note`, `evidence_path`, `evidence_sha256`, `lat/lon` |
| `checkpoint_scans` | One row per wagon per checkpoint pass or officer verification | PK `id`; FKs `reader_id`, `train_id` (IX), `station_id`, `wagon_id`, `expected_seal_id` → seals, `user_id`; IX `pass_id` | `read_seal_uid`, `auth_ok` (true / false / null for UID-only reads), `result` (VERIFIED, SEAL_MISMATCH, AUTH_FAILED, MISSED_READ, NOT_VERIFIED, MISSING, READER_FAULT, MANUAL_INTACT, MANUAL_DAMAGED, MANUAL_ABSENT) |
| `maintenance_records` | Inspection, reuse approval, battery, firmware, retire, (de)activation | PK `id`; FKs `device_id` (IX), `seal_id` (IX), `user_id` | `action`, `result`, `notes` |

### 2.7 Governance

| Table | Purpose | Keys | Notable columns |
|---|---|---|---|
| `audit_logs` | **Append-only, hash-chained** trail of human and system actions (login, install, approve, escalate, settings, reports, integrity checks…) | PK `id`, UK `hash`, FK `user_id`, IX `ts` | `username`, `action`, `entity`, `entity_id`, `details` (canonical JSON), `ip`, `prev_hash` |
| `system_settings` | Runtime-editable thresholds | PK `key` | `value` (numeric strings). If a key is missing, the default comes from `config.DEFAULT_SETTINGS` |

---

## 3. Indexing strategy

**Current indexes (all implemented)** support the actual query patterns in the routes and workers:

| Query pattern | Code | Index used |
|---|---|---|
| Look up device by UID on every ingest | `pipeline._ingest` | `ix_devices_device_uid` (unique) |
| Duplicate / replay check | `pipeline._ingest` | `uq_ledger_device_seq` (unique composite) |
| Active seal of a wagon / wagon of a seal | `serializers.active_assignment`, `context_for_device` | `ix_seal_assignments_wagon_id`, `…_seal_id`, `…_active` |
| Seal history and wagon timeline | `GET /api/wagons/{id}`, `GET /api/seals/{id}` | `ix_tamper_events_wagon_id`, `ix_tamper_events_seal_id` |
| Alert de-duplication window, open-alert lists, escalation | `alerting.raise_alert`, `workers.escalate`, `GET /api/alerts` | `ix_alerts_status`, `ix_alerts_alert_type`, `ix_alerts_created_at`, `ix_alerts_severity` |
| High-risk zone (TAMPER events near a station, 30 days) | `alerting.high_risk`, `/api/map` | `ix_tamper_events_nearest_station_id`, `ix_tamper_events_device_ts` |
| Battery history, train track | `GET /api/wagons/{id}`, `GET /api/trains/{id}` | `ix_sensor_device_ts`, `ix_gps_train_ts` |
| Login | `/api/auth/login` | `ix_users_username` (unique) |

**Proposed for PostgreSQL scale-up:**

- **Partial indexes** for the hot paths: `CREATE INDEX ON alerts (created_at) WHERE status IN ('OPEN','ACKNOWLEDGED')`.
  The escalation worker and dashboard only need open alerts.
- **Composite indexes** replacing single-column ones where the query always filters on both:
  `tamper_events (seal_id, classification)` (used by `tamper_history`), `alerts (seal_id, alert_type, status, created_at)` (dedupe),
  `seal_assignments (wagon_id) WHERE active` as a **partial unique index**, which also enforces "one active seal per wagon" in the database.
- **BRIN indexes** on `tamper_events.received_at`, `sensor_readings.ts` and `gps_locations.ts`. These tables are append-mostly in time order, so BRIN is tiny and fast for range scans.
- **GiST on PostGIS `geography`** columns (optional section of `schema_postgres.sql`) to replace the Python haversine scans in `geo.nearest_station` and the high-risk station counts.
- **Monthly range partitioning** on `tamper_events (device_ts)`, `sensor_readings (ts)` and `gps_locations (ts)`. This keeps indexes small and makes retention a cheap `DETACH PARTITION` instead of `DELETE`. Note: hash-chain verification walks rows in `id` order, which is unaffected by partitioning on time.

---

## 4. How the append-only, hash-chained tables work

1. `pipeline.append_event` and `common.audit` take the last row's `hash` (or `"GENESIS"`) as `prev_hash` and compute
   `hash = SHA-256(prev_hash + canonical_json(material))`.
   - Event material: `device_uid, seq, type, cls, ts, lat, lon, sig_ok, raw, wagon, train` (`common.event_material`).
   - Audit material: `ts, user, action, entity, entity_id, details` (`common.audit_material`).
2. **No forks.** `hold_chain_lock` acquires the process-wide `WRITE_LOCK` at the first chained insert and releases it
   only when the transaction ends (`after_transaction_end` listener). Two writers can never read the same chain head.
3. **No edits.** `db_init.init_db` installs triggers: on SQLite, `BEFORE UPDATE` and `BEFORE DELETE … RAISE(ABORT)`.
   On PostgreSQL, the `rr_append_only()` plpgsql function in a `BEFORE UPDATE OR DELETE … FOR EACH ROW` trigger.
4. **Verification.** `GET /api/integrity/verify` walks both chains from `GENESIS` and returns
   `{records, intact, first_broken_id, head}` per chain. The call is itself audited.

Limitations: `TRUNCATE` is not blocked on PostgreSQL (row triggers don't fire on it; `schema_postgres.sql` includes a
commented statement-level trigger to add). A superuser can drop triggers. See 04_SECURITY.md T8 for external anchoring.

---

## 5. Data retention strategy — **PROPOSAL**

> Nothing below is implemented. The prototype keeps everything indefinitely. Retention periods must be confirmed against
> Indian Railways / RPF record-keeping rules, the Indian Evidence Act / Bharatiya Sakshya Adhiniyam requirements for
> electronic records, and the DPDP Act 2023 for personal data. The figures are a starting proposal.

| Data | Hot (PostgreSQL primary) | Warm (read replica / compressed partitions) | Cold (object storage, WORM) | Rationale |
|---|---|---|---|---|
| `sensor_readings` (heartbeats) | **90 days raw** | Hourly / daily **aggregates** per device (min/avg/max battery, temp, RSSI, uptime %) for 2 years | Aggregates up to 7 years. Raw rows deleted after 90 days | Volume driver: 1 heartbeat / 15 min / seal ≈ 35k rows per seal per year. Raw data is only needed for recent diagnosis |
| `gps_locations` | 90 days raw | Down-sampled track (1 point per minute or per station passage) for 2 years | Track around incident locations kept with the incident | Second volume driver (gateway POSITION every 10 s while moving) |
| `ingest_ledger` | 90 days, but **at least as long as a device could still deliver buffered messages** | — | — | Needed only for de-duplication. Pruning older rows is safe because `devices.last_seq` still rejects lower sequence numbers on live messages. Buffered messages older than the window need an explicit "max buffer age" rule before pruning |
| `tamper_events` | 1 year | 1–7 years in monthly partitions | **≥ 7 years**, then review | Evidence. Append-only and hash-chained. Archive whole partitions together with the chain head hash at the partition boundary, so chain verification can continue across hot and cold storage |
| `audit_logs` | 1 year | 1–7 years | **≥ 7 years** | Accountability for approvals, removals, settings changes |
| `alerts`, `notifications`, `incidents`, `investigation_records`, evidence files | 2 years | 2–7 years | **≥ 7 years**, longer for incidents linked to FIR / court cases (legal hold flag) | Investigation and prosecution |
| `seal_assignments`, `maintenance_records`, `authorizations`, `checkpoint_scans` | 2 years | up to 7 years | ≥ 7 years | Chain of custody of each seal over its ~200-cycle life |
| `users` / personal data (names, phones, e-mails) | While employed + 1 year | — | Pseudonymise in archived audit rows if the law requires | DPDP Act: purpose limitation and minimisation |
| Synthetic rows (`simulated = true`) | Delete before go-live, or keep in a separate demo database | — | — | Must never mix with field evidence |

**Mechanics (proposed).** Monthly partitions plus a nightly job: create the next partitions; build aggregates for
`sensor_readings` and `gps_locations` older than 90 days; detach and drop expired raw partitions; export partitions past
the hot window to Parquet in WORM object storage (S3 Object Lock-compatible, RailTel / NIC cloud) with a SHA-256
manifest; record each archival step in `audit_logs`.

---

## 6. Synthetic demonstration data

Created once by `backend/app/seed.py` when the `users` table is empty. Deterministic random seed `2026`, but device
keys, tag keys and tag UIDs are generated with `os.urandom`, so they differ per install. **All people, trains, wagons,
consignors, incidents and values are fictional.** Station coordinates are approximate public locations, and route
geometry is straight lines between stations.

| Data | Content |
|---|---|
| Roles | 7, from `ROLE_DEFS` |
| Users | 14 demo users (`admin`, `dso.delhi`, `dso.howrah`, six `rpf.*`, `sm.kota`, `guard.cont`, `guard.pcl`, `maint.eng`, `control.op`), password `RR_DEMO_PASSWORD` (default `Rail@2026`). Security-officer profiles for the 8 RPF/DSO users |
| Stations | 19 (TKD, MTJ, KOTA, RTM, BRC, ST, JNPT, HWH, ASN, DHN, GAYA, DDU, PRYJ, CNB, MAS, AJJ, KPD, JTJ, SBC), with Hindi names, divisions, zones, checkpoint/yard flags |
| Routes | 3: Tughlakabad–JNPT container corridor (1,395 km), Howrah–Kanpur parcel route (1,011 km), Chennai–Bengaluru freight route (359 km) |
| Trains | 3: `CONT-58701` (16 BLCS container flats), `PCL-13009` (10 VPU parcel vans incl. 1 SLR), `FRT-62011` (12 BCN covered wagons). Each has a gateway device `RRG-000n` |
| Seals | 60 seals `RR-ES-00001…00060` with electronics `RRS-A-0001…0040` (HW A) and `RRS-B-0041…0060` (HW B), all `AVAILABLE`, with random prior `reuse_count` 0–25 |
| Readers | A `PORTAL-<code>` reader at every checkpoint station, handhelds `HH-KOTA-01`, `HH-DDU-01`, `HH-KPD-01`, and the virtual `MOBILE-APP` reader |
| Firmware releases | 1.0.0 (HW A) and 1.1.0 (HW B). Hashes and signatures are **random placeholders** |
| 90-day history | 150 resolved / false-alarm alerts (codes `ALT-H-…`) with hash-chained events, weighted towards synthetic hot-spots (MTJ, DDU, GAYA, JTJ, RTM) so the risk analytics are visibly non-uniform. Incidents `INC-H-…` with outcomes and officer-entered amounts for HIGH/CRITICAL ones. 334 vibration feature records (320 normal, 14 suspicious) for the experimental anomaly model. 18 maintenance records |

History alerts and incidents are excluded from the default `/api/alerts` and `/api/incidents` lists
(`include_history=false` filters `ALT-H-%` / `INC-H-%`), but they are included in analytics and reports. PDF and Excel
reports carry a "contains synthetic demonstration data" notice, and analytics responses carry a `note`. The virtual train simulator keeps its emulated device flash in a separate file,
`backend/data/sim_device_flash.db`.

To reset: stop the backend, delete `backend/data/railrakshak.db*` and `sim_device_flash.db`, and restart.

---

## 7. Migration approach

**Current (prototype).** `db_init.init_db()` runs at every start-up (`main.lifespan`):

1. `Base.metadata.create_all(engine)` creates missing tables and indexes. It **never alters** an existing table.
2. It installs the append-only triggers (`CREATE TRIGGER IF NOT EXISTS` on SQLite, `DROP … / CREATE …` on PostgreSQL).
3. `seed()` loads synthetic data if there are no users.

So any model change (new column, changed type) needs a fresh database in the prototype.

**Proposed (pilot): Alembic.**

- `alembic init backend/migrations`, with `target_metadata = app.db.Base.metadata` and the URL from `RR_DATABASE_URL`.
- Baseline revision `0001_baseline` = the current schema (matches `schema_postgres.sql`), plus the trigger function
  and triggers as `op.execute(...)`, because autogenerate does not detect triggers.
- After that, one reviewed revision per change. Use `alembic revision --autogenerate` only as a draft, and review every
  operation that touches `tamper_events` or `audit_logs`. **Those tables must only ever gain nullable columns or
  indexes.** Rewriting or backfilling existing rows would require disabling the append-only trigger and would break the
  hash chain, because the hash covers a fixed field list, not whole rows.
- Remove `create_all()` from start-up once Alembic owns the schema. Keep the seed behind an explicit `--demo` flag.
- CI: run `alembic upgrade head` on an empty PostgreSQL, then `pytest`. Also diff `alembic` vs `schema_postgres.sql`.
