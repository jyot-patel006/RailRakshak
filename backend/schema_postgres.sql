-- =====================================================================================
-- RailRakshak — hand-written PostgreSQL DDL (equivalent of backend/app/models.py)
-- =====================================================================================
--
-- Purpose
--   A readable, reviewable copy of the schema for DBAs and for a PostgreSQL / PostGIS
--   pilot deployment. The application itself does NOT need this file: on start-up
--   backend/app/db_init.py runs SQLAlchemy create_all() plus the append-only triggers.
--
-- Equivalence with models.py
--   * Table names, column names, lengths, NOT NULL, PRIMARY / UNIQUE / FOREIGN keys and
--     index names match what SQLAlchemy create_all() emits for PostgreSQL.
--   * Column DEFAULTs below are an ADDITION. In models.py those defaults are applied by
--     Python (SQLAlchemy client-side defaults), so create_all() emits no DEFAULT clause.
--     They are listed here so manual inserts behave like the application does.
--   * SQLAlchemy Float  -> DOUBLE PRECISION (what PostgreSQL's FLOAT means).
--   * All timestamps are naive UTC (TIMESTAMP WITHOUT TIME ZONE), as in models.py.
--   * Section 5 (PostGIS) is OPTIONAL and not used by the current application code.
--
-- Usage
--   createdb railrakshak
--   psql -d railrakshak -f backend/schema_postgres.sql
--   export RR_DATABASE_URL=postgresql+psycopg://user:pass@host/railrakshak
--   (psycopg[binary] is listed in backend/requirements.txt)
-- =====================================================================================

BEGIN;

-- -------------------------------------------------------------------------------------
-- 1. Identity, people and access control
-- -------------------------------------------------------------------------------------

CREATE TABLE roles (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(40)  NOT NULL UNIQUE,          -- admin | dso | rpf | station_master | guard | maintenance | control_room
    label           VARCHAR(80)  NOT NULL,
    permissions     JSON         NOT NULL DEFAULT '[]'      -- e.g. ["view","alerts.ack"] or ["*"]
);

CREATE TABLE users (
    id              SERIAL PRIMARY KEY,
    username        VARCHAR(60)  NOT NULL,
    full_name       VARCHAR(120) NOT NULL,
    email           VARCHAR(160),
    phone           VARCHAR(20),
    password_hash   VARCHAR(256) NOT NULL,                  -- pbkdf2_sha512$<iter>$<salt hex>$<digest hex>
    role_id         INTEGER      NOT NULL REFERENCES roles (id),
    division        VARCHAR(60),
    active          BOOLEAN      NOT NULL DEFAULT TRUE,
    language        VARCHAR(5)   DEFAULT 'en',
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    last_login      TIMESTAMP WITHOUT TIME ZONE
);
CREATE UNIQUE INDEX ix_users_username ON users (username);

-- -------------------------------------------------------------------------------------
-- 2. Railway network, rolling stock and devices
-- -------------------------------------------------------------------------------------

CREATE TABLE stations (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(10)  NOT NULL UNIQUE,
    name            VARCHAR(120) NOT NULL,
    name_hi         VARCHAR(120),
    lat             DOUBLE PRECISION NOT NULL,
    lon             DOUBLE PRECISION NOT NULL,
    geofence_m      INTEGER      DEFAULT 1500,              -- station limits radius used by the rule engine
    division        VARCHAR(60),
    zone            VARCHAR(20),
    is_checkpoint   BOOLEAN      DEFAULT FALSE,
    is_yard         BOOLEAN      DEFAULT FALSE
);

CREATE TABLE security_officers (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER      NOT NULL UNIQUE REFERENCES users (id),
    badge_no        VARCHAR(30)  NOT NULL UNIQUE,
    rank            VARCHAR(60),
    division        VARCHAR(60),
    post_station_id INTEGER      REFERENCES stations (id),
    on_duty         BOOLEAN      DEFAULT TRUE,
    phone           VARCHAR(20)
);
CREATE INDEX ix_security_officers_division ON security_officers (division);

CREATE TABLE routes (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(20)  NOT NULL UNIQUE,
    name            VARCHAR(160) NOT NULL,
    distance_km     DOUBLE PRECISION DEFAULT 0
);

CREATE TABLE route_stops (
    id              SERIAL PRIMARY KEY,
    route_id        INTEGER      NOT NULL REFERENCES routes (id),
    station_id      INTEGER      NOT NULL REFERENCES stations (id),
    seq             INTEGER      NOT NULL,
    km              DOUBLE PRECISION NOT NULL,
    is_scheduled_stop BOOLEAN    DEFAULT TRUE
);
CREATE INDEX ix_route_stops_route_id ON route_stops (route_id);

CREATE TABLE trains (
    id              SERIAL PRIMARY KEY,
    number          VARCHAR(20)  NOT NULL UNIQUE,
    name            VARCHAR(120),
    route_id        INTEGER      REFERENCES routes (id),
    status          VARCHAR(20)  DEFAULT 'SCHEDULED',       -- SCHEDULED | RUNNING | HALTED | COMPLETED
    progress_km     DOUBLE PRECISION DEFAULT 0,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    speed_kmh       DOUBLE PRECISION DEFAULT 0,
    position_source VARCHAR(20),                            -- GPS | LAST_KNOWN | SCHEDULE
    position_at     TIMESTAMP WITHOUT TIME ZONE,
    last_station_id INTEGER      REFERENCES stations (id),
    next_station_id INTEGER      REFERENCES stations (id),
    origin_station_id INTEGER    REFERENCES stations (id),
    dest_station_id INTEGER      REFERENCES stations (id),
    guard_user_id   INTEGER      REFERENCES users (id),
    stopped_since   TIMESTAMP WITHOUT TIME ZONE,
    started_at      TIMESTAMP WITHOUT TIME ZONE,
    completed_at    TIMESTAMP WITHOUT TIME ZONE,
    simulated       BOOLEAN      DEFAULT TRUE
);

CREATE TABLE wagons (
    id              SERIAL PRIMARY KEY,
    number          VARCHAR(20)  NOT NULL UNIQUE,
    wagon_type      VARCHAR(30),                            -- BCN, BOXN, VPU, SLR, BLCS ...
    train_id        INTEGER      REFERENCES trains (id),
    position        INTEGER,
    cargo           VARCHAR(120),
    consignor       VARCHAR(120),
    declared_value_inr DOUBLE PRECISION,
    origin_station_id INTEGER    REFERENCES stations (id),
    dest_station_id INTEGER      REFERENCES stations (id),
    rfid_wagon_tag  VARCHAR(40)
);
CREATE INDEX ix_wagons_train_id ON wagons (train_id);

CREATE TABLE devices (
    id              SERIAL PRIMARY KEY,
    device_uid      VARCHAR(40)  NOT NULL,
    kind            VARCHAR(20)  NOT NULL,                  -- SEAL_NODE | GATEWAY | READER
    hw_version      VARCHAR(10)  DEFAULT 'A',
    firmware_version VARCHAR(20) DEFAULT '1.0.0',
    secret_hex      VARCHAR(128) NOT NULL,                  -- per-device HMAC key (Version B: secure element)
    status          VARCHAR(20)  DEFAULT 'ACTIVE',          -- ACTIVE | INACTIVE | MAINTENANCE | RETIRED
    battery_pct     DOUBLE PRECISION,
    battery_mv      INTEGER,
    temp_c          DOUBLE PRECISION,
    rssi            INTEGER,
    online          BOOLEAN      DEFAULT FALSE,
    last_seen       TIMESTAMP WITHOUT TIME ZONE,
    last_seq        INTEGER      DEFAULT -1,
    last_lat        DOUBLE PRECISION,
    last_lon        DOUBLE PRECISION,
    last_fix_at     TIMESTAMP WITHOUT TIME ZONE,
    gps_accuracy_m  DOUBLE PRECISION,
    low_battery_flag BOOLEAN     DEFAULT FALSE,
    simulated       BOOLEAN      DEFAULT TRUE,
    registered_at   TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    notes           TEXT
);
CREATE UNIQUE INDEX ix_devices_device_uid ON devices (device_uid);

CREATE TABLE gateways (
    id              SERIAL PRIMARY KEY,
    gateway_uid     VARCHAR(40)  NOT NULL UNIQUE,
    device_id       INTEGER      NOT NULL UNIQUE REFERENCES devices (id),
    train_id        INTEGER      UNIQUE REFERENCES trains (id),
    cellular_online BOOLEAN      DEFAULT FALSE,
    gps_fix         BOOLEAN      DEFAULT FALSE,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    accuracy_m      DOUBLE PRECISION,
    last_seen       TIMESTAMP WITHOUT TIME ZONE
);

-- -------------------------------------------------------------------------------------
-- 3. Seals, custody, telemetry, security events and response
-- -------------------------------------------------------------------------------------

CREATE TABLE seals (
    id              SERIAL PRIMARY KEY,
    serial          VARCHAR(30)  NOT NULL UNIQUE,           -- printed + QR (identification only)
    seal_uid        VARCHAR(40)  NOT NULL UNIQUE,           -- NFC tag UID (authenticated via CMAC)
    tag_key_hex     VARCHAR(64)  NOT NULL,
    tag_counter     INTEGER      DEFAULT 0,                 -- last accepted SUN counter (replay protection)
    device_id       INTEGER      UNIQUE REFERENCES devices (id),
    status          VARCHAR(20)  DEFAULT 'AVAILABLE',
    -- AVAILABLE | INSTALLED | ARMED | SUSPICIOUS | TAMPERED | AUTHORIZED_OPEN | MISSING | INSPECTION | INACTIVE | RETIRED
    status_reason   VARCHAR(200),
    tamper_latched  BOOLEAN      DEFAULT FALSE,
    reuse_count     INTEGER      DEFAULT 0,
    max_reuse_cycles INTEGER     DEFAULT 200,
    last_verified_at TIMESTAMP WITHOUT TIME ZONE,
    last_verified_station_id INTEGER REFERENCES stations (id),
    registered_at   TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    retired_at      TIMESTAMP WITHOUT TIME ZONE
);
CREATE INDEX ix_seals_status ON seals (status);

CREATE TABLE authorizations (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(30)  NOT NULL UNIQUE,           -- AUTH-<year>-<n>
    seal_id         INTEGER      NOT NULL REFERENCES seals (id),
    wagon_id        INTEGER      REFERENCES wagons (id),
    station_id      INTEGER      REFERENCES stations (id),
    requested_by_id INTEGER      REFERENCES users (id),
    approved_by_id  INTEGER      REFERENCES users (id),
    status          VARCHAR(20)  DEFAULT 'PENDING',         -- PENDING | APPROVED | REJECTED | USED | EXPIRED
    reason          VARCHAR(200),
    valid_from      TIMESTAMP WITHOUT TIME ZONE,
    valid_to        TIMESTAMP WITHOUT TIME ZONE,
    token           VARCHAR(128),                           -- HMAC(device key, code|seal_uid|valid_to_epoch)
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    used_at         TIMESTAMP WITHOUT TIME ZONE
);

CREATE TABLE seal_assignments (
    id              SERIAL PRIMARY KEY,
    seal_id         INTEGER      NOT NULL REFERENCES seals (id),
    wagon_id        INTEGER      NOT NULL REFERENCES wagons (id),
    train_id        INTEGER      REFERENCES trains (id),
    install_station_id INTEGER   REFERENCES stations (id),
    installed_by_id INTEGER      REFERENCES users (id),
    installed_at    TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    removed_at      TIMESTAMP WITHOUT TIME ZONE,
    removed_by_id   INTEGER      REFERENCES users (id),
    removal_reason  VARCHAR(200),
    authorization_id INTEGER     REFERENCES authorizations (id),
    record_signature VARCHAR(128),                          -- server HMAC over the installation record
    active          BOOLEAN      DEFAULT TRUE
);
CREATE INDEX ix_seal_assignments_seal_id  ON seal_assignments (seal_id);
CREATE INDEX ix_seal_assignments_wagon_id ON seal_assignments (wagon_id);
CREATE INDEX ix_seal_assignments_train_id ON seal_assignments (train_id);
CREATE INDEX ix_seal_assignments_active   ON seal_assignments (active);

CREATE TABLE ingest_ledger (
    id              SERIAL PRIMARY KEY,
    device_id       INTEGER      NOT NULL REFERENCES devices (id),
    seq             INTEGER      NOT NULL,
    received_at     TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    payload_sha256  VARCHAR(64),
    CONSTRAINT uq_ledger_device_seq UNIQUE (device_id, seq)    -- duplicate & replay rejection
);

CREATE TABLE sensor_readings (
    id              SERIAL PRIMARY KEY,
    device_id       INTEGER      NOT NULL REFERENCES devices (id),
    seq             INTEGER,
    ts              TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    received_at     TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    battery_pct     DOUBLE PRECISION,
    battery_mv      INTEGER,
    temp_c          DOUBLE PRECISION,
    rssi            INTEGER,
    cable_ok        BOOLEAN,
    door_closed     BOOLEAN,
    enclosure_closed BOOLEAN,
    vib_rms_g       DOUBLE PRECISION,
    buffered        BOOLEAN      DEFAULT FALSE,
    simulated       BOOLEAN      DEFAULT TRUE
);
CREATE INDEX ix_sensor_device_ts ON sensor_readings (device_id, ts);

CREATE TABLE gps_locations (
    id              SERIAL PRIMARY KEY,
    device_id       INTEGER      REFERENCES devices (id),
    train_id        INTEGER      REFERENCES trains (id),
    ts              TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    fix             BOOLEAN,
    accuracy_m      DOUBLE PRECISION,
    speed_kmh       DOUBLE PRECISION,
    source          VARCHAR(20),                            -- GPS | GATEWAY_GPS | LAST_KNOWN
    simulated       BOOLEAN      DEFAULT TRUE
);
CREATE INDEX ix_gps_train_ts ON gps_locations (train_id, ts);

-- Append-only, hash-chained security event history (see section 4 for the triggers).
CREATE TABLE tamper_events (
    id              SERIAL PRIMARY KEY,
    device_id       INTEGER      REFERENCES devices (id),
    device_uid      VARCHAR(40),
    seal_id         INTEGER      REFERENCES seals (id),
    wagon_id        INTEGER      REFERENCES wagons (id),
    train_id        INTEGER      REFERENCES trains (id),
    seq             INTEGER,
    event_type      VARCHAR(40)  NOT NULL,
    classification  VARCHAR(20)  NOT NULL,                  -- INFO | NORMAL | SUSPICIOUS | TAMPER | AUTHORIZED
    device_ts       TIMESTAMP WITHOUT TIME ZONE NOT NULL,   -- when it happened (device clock)
    received_at     TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    accuracy_m      DOUBLE PRECISION,
    location_source VARCHAR(20),                            -- GPS | GATEWAY_GPS | LAST_KNOWN | FIXED_READER | MOBILE_GPS
    nearest_station_id INTEGER   REFERENCES stations (id),
    station_distance_m DOUBLE PRECISION,
    via             VARCHAR(20),                            -- LORA_GATEWAY | CELLULAR | HTTP | MQTT | RFID | MOBILE | SERVER | SIMULATOR
    buffered        BOOLEAN      DEFAULT FALSE,
    simulated       BOOLEAN      DEFAULT TRUE,
    signature_valid BOOLEAN      DEFAULT TRUE,
    detail          VARCHAR(300),
    payload_raw     TEXT,
    prev_hash       VARCHAR(64)  NOT NULL,
    hash            VARCHAR(64)  NOT NULL UNIQUE
);
CREATE INDEX ix_tamper_events_seal_id            ON tamper_events (seal_id);
CREATE INDEX ix_tamper_events_wagon_id           ON tamper_events (wagon_id);
CREATE INDEX ix_tamper_events_train_id           ON tamper_events (train_id);
CREATE INDEX ix_tamper_events_event_type         ON tamper_events (event_type);
CREATE INDEX ix_tamper_events_device_ts          ON tamper_events (device_ts);
CREATE INDEX ix_tamper_events_nearest_station_id ON tamper_events (nearest_station_id);

CREATE TABLE alerts (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(30)  NOT NULL UNIQUE,           -- ALT-<year>-<n> (synthetic history: ALT-H-<n>)
    event_id        INTEGER      REFERENCES tamper_events (id),
    train_id        INTEGER      REFERENCES trains (id),
    wagon_id        INTEGER      REFERENCES wagons (id),
    seal_id         INTEGER      REFERENCES seals (id),
    device_id       INTEGER      REFERENCES devices (id),
    alert_type      VARCHAR(40)  NOT NULL,
    title           VARCHAR(200),
    severity        VARCHAR(10)  NOT NULL,                  -- LOW | MEDIUM | HIGH | CRITICAL
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    accuracy_m      DOUBLE PRECISION,
    location_source VARCHAR(20),
    nearest_station_id INTEGER   REFERENCES stations (id),
    station_distance_m DOUBLE PRECISION,
    assigned_officer_id INTEGER  REFERENCES security_officers (id),
    recommended_response TEXT,
    status          VARCHAR(20)  DEFAULT 'OPEN',            -- OPEN | ACKNOWLEDGED | RESOLVED | FALSE_ALARM
    escalation_level INTEGER     DEFAULT 0,
    occurrences     INTEGER      DEFAULT 1,
    high_risk_zone  BOOLEAN      DEFAULT FALSE,
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    acknowledged_at TIMESTAMP WITHOUT TIME ZONE,
    acknowledged_by_id INTEGER   REFERENCES users (id),
    resolved_at     TIMESTAMP WITHOUT TIME ZONE,
    simulated       BOOLEAN      DEFAULT TRUE
);
CREATE INDEX ix_alerts_train_id   ON alerts (train_id);
CREATE INDEX ix_alerts_alert_type ON alerts (alert_type);
CREATE INDEX ix_alerts_severity   ON alerts (severity);
CREATE INDEX ix_alerts_status     ON alerts (status);
CREATE INDEX ix_alerts_created_at ON alerts (created_at);

CREATE TABLE notifications (
    id              SERIAL PRIMARY KEY,
    alert_id        INTEGER      REFERENCES alerts (id),
    channel         VARCHAR(20),                            -- WEB | SMS | EMAIL | PUSH | GUARD | TABLET
    recipient       VARCHAR(160),
    message         TEXT,
    status          VARCHAR(20),                            -- values written by the code: SIMULATED | DELIVERED
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc')
);
CREATE INDEX ix_notifications_alert_id ON notifications (alert_id);

CREATE TABLE incidents (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(30)  NOT NULL UNIQUE,
    alert_id        INTEGER      REFERENCES alerts (id),
    title           VARCHAR(200),
    severity        VARCHAR(10),
    status          VARCHAR(30)  DEFAULT 'DETECTED',
    -- DETECTED > ALERTED > ASSIGNED > ACKNOWLEDGED > INVESTIGATING > EVIDENCE_COLLECTED > RESOLVED > REPORTED
    train_id        INTEGER      REFERENCES trains (id),
    wagon_id        INTEGER      REFERENCES wagons (id),
    seal_id         INTEGER      REFERENCES seals (id),
    station_id      INTEGER      REFERENCES stations (id),
    assigned_officer_id INTEGER  REFERENCES security_officers (id),
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    acknowledged_at TIMESTAMP WITHOUT TIME ZONE,
    investigation_started_at TIMESTAMP WITHOUT TIME ZONE,
    resolved_at     TIMESTAMP WITHOUT TIME ZONE,
    reported_at     TIMESTAMP WITHOUT TIME ZONE,
    resolution      TEXT,
    outcome         VARCHAR(30),                            -- THEFT_CONFIRMED | ATTEMPT_PREVENTED | FALSE_ALARM | DEVICE_FAULT | AUTHORIZED
    loss_inr        DOUBLE PRECISION,                       -- officer-entered, never estimated
    protected_value_inr DOUBLE PRECISION,                   -- officer-entered
    simulated       BOOLEAN      DEFAULT TRUE
);
CREATE INDEX ix_incidents_created_at ON incidents (created_at);

CREATE TABLE investigation_records (
    id              SERIAL PRIMARY KEY,
    incident_id     INTEGER      NOT NULL REFERENCES incidents (id),
    user_id         INTEGER      REFERENCES users (id),
    action          VARCHAR(40),
    note            TEXT,
    evidence_path   VARCHAR(300),
    evidence_sha256 VARCHAR(64),
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc')
);
CREATE INDEX ix_investigation_records_incident_id ON investigation_records (incident_id);

CREATE TABLE maintenance_records (
    id              SERIAL PRIMARY KEY,
    device_id       INTEGER      REFERENCES devices (id),
    seal_id         INTEGER      REFERENCES seals (id),
    user_id         INTEGER      REFERENCES users (id),
    action          VARCHAR(30),                            -- INSPECT | APPROVE_REUSE | BATTERY_REPLACE | REPAIR | FIRMWARE_UPDATE | RETIRE | ACTIVATE | DEACTIVATE | MAINTENANCE_MODE
    result          VARCHAR(30),
    notes           TEXT,
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc')
);
CREATE INDEX ix_maintenance_records_device_id ON maintenance_records (device_id);
CREATE INDEX ix_maintenance_records_seal_id   ON maintenance_records (seal_id);

CREATE TABLE firmware_releases (
    id              SERIAL PRIMARY KEY,
    version         VARCHAR(20)  NOT NULL,
    hw_version      VARCHAR(10)  NOT NULL,
    sha256          VARCHAR(64),
    signature       VARCHAR(256),                           -- seeded values are placeholders, not real signatures
    notes           TEXT,
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc')
);

CREATE TABLE offline_sync_records (
    id              SERIAL PRIMARY KEY,
    source_uid      VARCHAR(40),
    started_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    completed_at    TIMESTAMP WITHOUT TIME ZONE,
    received        INTEGER      DEFAULT 0,
    accepted        INTEGER      DEFAULT 0,
    duplicates      INTEGER      DEFAULT 0,
    rejected        INTEGER      DEFAULT 0,
    oldest_event_ts TIMESTAMP WITHOUT TIME ZONE,
    newest_event_ts TIMESTAMP WITHOUT TIME ZONE,
    simulated       BOOLEAN      DEFAULT TRUE
);

CREATE TABLE rfid_readers (
    id              SERIAL PRIMARY KEY,
    reader_uid      VARCHAR(40)  NOT NULL UNIQUE,
    station_id      INTEGER      REFERENCES stations (id),
    kind            VARCHAR(20),                            -- FIXED_PORTAL | HANDHELD | MOBILE_APP
    status          VARCHAR(20)  DEFAULT 'OK',
    last_heartbeat  TIMESTAMP WITHOUT TIME ZONE,
    simulated       BOOLEAN      DEFAULT TRUE
);

CREATE TABLE checkpoint_scans (
    id              SERIAL PRIMARY KEY,
    reader_id       INTEGER      REFERENCES rfid_readers (id),
    pass_id         VARCHAR(40),
    train_id        INTEGER      REFERENCES trains (id),
    station_id      INTEGER      REFERENCES stations (id),
    wagon_id        INTEGER      REFERENCES wagons (id),
    expected_seal_id INTEGER     REFERENCES seals (id),
    read_seal_uid   VARCHAR(40),
    auth_ok         BOOLEAN,
    result          VARCHAR(30),
    -- VERIFIED | SEAL_MISMATCH | AUTH_FAILED | MISSED_READ | NOT_VERIFIED | MISSING | READER_FAULT | MANUAL_INTACT | MANUAL_DAMAGED | MANUAL_ABSENT
    detail          VARCHAR(200),
    user_id         INTEGER      REFERENCES users (id),
    created_at      TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    simulated       BOOLEAN      DEFAULT TRUE
);
CREATE INDEX ix_checkpoint_scans_pass_id  ON checkpoint_scans (pass_id);
CREATE INDEX ix_checkpoint_scans_train_id ON checkpoint_scans (train_id);

-- Append-only, hash-chained operator audit trail (see section 4 for the triggers).
CREATE TABLE audit_logs (
    id              SERIAL PRIMARY KEY,
    ts              TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'utc'),
    user_id         INTEGER      REFERENCES users (id),
    username        VARCHAR(60),
    action          VARCHAR(60)  NOT NULL,
    entity          VARCHAR(40),
    entity_id       VARCHAR(40),
    details         TEXT,                                   -- canonical JSON
    ip              VARCHAR(45),
    prev_hash       VARCHAR(64)  NOT NULL,
    hash            VARCHAR(64)  NOT NULL UNIQUE
);
CREATE INDEX ix_audit_logs_ts ON audit_logs (ts);

CREATE TABLE system_settings (
    key             VARCHAR(60)  PRIMARY KEY,
    value           VARCHAR(200)
);

-- -------------------------------------------------------------------------------------
-- 4. Append-only enforcement (identical to PG_TRIGGERS in backend/app/db_init.py)
-- -------------------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION rr_append_only() RETURNS trigger AS $$
   BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END; $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS tamper_events_append_only ON tamper_events;
CREATE TRIGGER tamper_events_append_only BEFORE UPDATE OR DELETE ON tamper_events
    FOR EACH ROW EXECUTE FUNCTION rr_append_only();

DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs;
CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION rr_append_only();

-- Recommended addition (NOT in db_init.py): row triggers do not fire on TRUNCATE.
-- CREATE TRIGGER tamper_events_no_truncate BEFORE TRUNCATE ON tamper_events
--     FOR EACH STATEMENT EXECUTE FUNCTION rr_append_only();
-- CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs
--     FOR EACH STATEMENT EXECUTE FUNCTION rr_append_only();

COMMIT;

-- -------------------------------------------------------------------------------------
-- 5. OPTIONAL: PostGIS geography columns (proposal; the application does not read them)
-- -------------------------------------------------------------------------------------
-- The app computes distances in Python (haversine, backend/app/geo.py). For national-scale
-- queries ("all tamper events within 5 km of a station", "nearest station") a spatial index
-- is far cheaper. Generated columns keep these in sync with lat/lon automatically, so no
-- application change is needed. The block is skipped when PostGIS is not installed.
--
-- NOTE: tamper_events is append-only. ADD COLUMN ... GENERATED STORED rewrites the table,
-- which does NOT fire row UPDATE triggers, so it is allowed. Run it before loading data.

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'postgis') THEN
    CREATE EXTENSION IF NOT EXISTS postgis;

    EXECUTE 'ALTER TABLE stations ADD COLUMN IF NOT EXISTS geog geography(Point, 4326)
             GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED';
    EXECUTE 'CREATE INDEX IF NOT EXISTS ix_stations_geog ON stations USING GIST (geog)';

    EXECUTE 'ALTER TABLE gps_locations ADD COLUMN IF NOT EXISTS geog geography(Point, 4326)
             GENERATED ALWAYS AS (CASE WHEN lat IS NOT NULL AND lon IS NOT NULL
                                  THEN ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography END) STORED';
    EXECUTE 'CREATE INDEX IF NOT EXISTS ix_gps_locations_geog ON gps_locations USING GIST (geog)';

    EXECUTE 'ALTER TABLE tamper_events ADD COLUMN IF NOT EXISTS geog geography(Point, 4326)
             GENERATED ALWAYS AS (CASE WHEN lat IS NOT NULL AND lon IS NOT NULL
                                  THEN ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography END) STORED';
    EXECUTE 'CREATE INDEX IF NOT EXISTS ix_tamper_events_geog ON tamper_events USING GIST (geog)';
  ELSE
    RAISE NOTICE 'PostGIS not available: optional geography columns skipped';
  END IF;
END $$;

-- Example spatial queries (PostGIS):
--   Nearest station to a point:
--     SELECT code, name, ST_Distance(geog, ST_MakePoint(77.67, 27.48)::geography) AS m
--     FROM stations ORDER BY geog <-> ST_MakePoint(77.67, 27.48)::geography LIMIT 1;
--   Is a point inside a station geofence?
--     SELECT code FROM stations
--     WHERE ST_DWithin(geog, ST_MakePoint(:lon, :lat)::geography, geofence_m);
--   Tamper hot-spots: TAMPER events within 5 km of each station in the last 90 days:
--     SELECT s.code, count(*) FROM stations s JOIN tamper_events e
--       ON ST_DWithin(s.geog, e.geog, 5000)
--     WHERE e.classification = 'TAMPER' AND e.device_ts > now() - interval '90 days'
--     GROUP BY s.code ORDER BY 2 DESC;
