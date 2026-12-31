"""Relational data model.

Conventions
- All timestamps are naive UTC.
- `tamper_events` and `audit_logs` are append-only and hash-chained
  (UPDATE/DELETE are blocked by database triggers, see db_init.py).
- `simulated` marks rows produced by the virtual IoT simulator or the
  synthetic seed so they can never be confused with field data.
"""
from sqlalchemy import (JSON, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import relationship

from .db import Base, utcnow


class Role(Base):
    __tablename__ = "roles"
    id = Column(Integer, primary_key=True)
    name = Column(String(40), unique=True, nullable=False)
    label = Column(String(80), nullable=False)
    permissions = Column(JSON, nullable=False, default=list)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(60), unique=True, nullable=False, index=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(160))
    phone = Column(String(20))
    password_hash = Column(String(256), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=False)
    division = Column(String(60))
    active = Column(Boolean, default=True, nullable=False)
    language = Column(String(5), default="en")
    created_at = Column(DateTime, default=utcnow)
    last_login = Column(DateTime)
    role = relationship("Role", lazy="joined")


class SecurityOfficer(Base):
    __tablename__ = "security_officers"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    badge_no = Column(String(30), unique=True, nullable=False)
    rank = Column(String(60))
    division = Column(String(60), index=True)
    post_station_id = Column(Integer, ForeignKey("stations.id"))
    on_duty = Column(Boolean, default=True)
    phone = Column(String(20))
    user = relationship("User", lazy="joined")


class Station(Base):
    __tablename__ = "stations"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True, nullable=False)
    name = Column(String(120), nullable=False)
    name_hi = Column(String(120))
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    geofence_m = Column(Integer, default=1500)
    division = Column(String(60))
    zone = Column(String(20))
    is_checkpoint = Column(Boolean, default=False)
    is_yard = Column(Boolean, default=False)


class Route(Base):
    __tablename__ = "routes"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), unique=True, nullable=False)
    name = Column(String(160), nullable=False)
    distance_km = Column(Float, default=0)
    stops = relationship("RouteStop", order_by="RouteStop.seq", lazy="selectin")


class RouteStop(Base):
    __tablename__ = "route_stops"
    id = Column(Integer, primary_key=True)
    route_id = Column(Integer, ForeignKey("routes.id"), nullable=False, index=True)
    station_id = Column(Integer, ForeignKey("stations.id"), nullable=False)
    seq = Column(Integer, nullable=False)
    km = Column(Float, nullable=False)
    is_scheduled_stop = Column(Boolean, default=True)
    station = relationship("Station", lazy="joined")


class Train(Base):
    __tablename__ = "trains"
    id = Column(Integer, primary_key=True)
    number = Column(String(20), unique=True, nullable=False)
    name = Column(String(120))
    route_id = Column(Integer, ForeignKey("routes.id"))
    status = Column(String(20), default="SCHEDULED")  # SCHEDULED | RUNNING | HALTED | COMPLETED
    progress_km = Column(Float, default=0)
    lat = Column(Float)
    lon = Column(Float)
    speed_kmh = Column(Float, default=0)
    position_source = Column(String(20))
    position_at = Column(DateTime)
    last_station_id = Column(Integer, ForeignKey("stations.id"))
    next_station_id = Column(Integer, ForeignKey("stations.id"))
    origin_station_id = Column(Integer, ForeignKey("stations.id"))
    dest_station_id = Column(Integer, ForeignKey("stations.id"))
    guard_user_id = Column(Integer, ForeignKey("users.id"))
    stopped_since = Column(DateTime)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    simulated = Column(Boolean, default=True)
    route = relationship("Route", lazy="joined")
    wagons = relationship("Wagon", order_by="Wagon.position", lazy="selectin", back_populates="train")


class Wagon(Base):
    __tablename__ = "wagons"
    id = Column(Integer, primary_key=True)
    number = Column(String(20), unique=True, nullable=False)
    wagon_type = Column(String(30))  # BCN, BOXN, VPU (parcel van), SLR, BLC container flat...
    train_id = Column(Integer, ForeignKey("trains.id"), index=True)
    position = Column(Integer)
    cargo = Column(String(120))
    consignor = Column(String(120))
    declared_value_inr = Column(Float)  # optional, entered by commercial staff
    origin_station_id = Column(Integer, ForeignKey("stations.id"))
    dest_station_id = Column(Integer, ForeignKey("stations.id"))
    rfid_wagon_tag = Column(String(40))  # rolling-stock tag read by portals
    train = relationship("Train", back_populates="wagons")


class Device(Base):
    """Active electronics: seal nodes, train gateways and RFID readers."""
    __tablename__ = "devices"
    id = Column(Integer, primary_key=True)
    device_uid = Column(String(40), unique=True, nullable=False, index=True)
    kind = Column(String(20), nullable=False)  # SEAL_NODE | GATEWAY | READER
    hw_version = Column(String(10), default="A")
    firmware_version = Column(String(20), default="1.0.0")
    secret_hex = Column(String(128), nullable=False)  # HMAC key (in Version B held in secure element)
    status = Column(String(20), default="ACTIVE")  # ACTIVE | INACTIVE | MAINTENANCE | RETIRED
    battery_pct = Column(Float)
    battery_mv = Column(Integer)
    temp_c = Column(Float)
    rssi = Column(Integer)
    online = Column(Boolean, default=False)
    last_seen = Column(DateTime)
    last_seq = Column(Integer, default=-1)
    last_lat = Column(Float)
    last_lon = Column(Float)
    last_fix_at = Column(DateTime)
    gps_accuracy_m = Column(Float)
    low_battery_flag = Column(Boolean, default=False)
    simulated = Column(Boolean, default=True)
    registered_at = Column(DateTime, default=utcnow)
    notes = Column(Text)


class Gateway(Base):
    __tablename__ = "gateways"
    id = Column(Integer, primary_key=True)
    gateway_uid = Column(String(40), unique=True, nullable=False)
    device_id = Column(Integer, ForeignKey("devices.id"), unique=True, nullable=False)
    train_id = Column(Integer, ForeignKey("trains.id"), unique=True)
    cellular_online = Column(Boolean, default=False)
    gps_fix = Column(Boolean, default=False)
    lat = Column(Float)
    lon = Column(Float)
    accuracy_m = Column(Float)
    last_seen = Column(DateTime)
    device = relationship("Device", lazy="joined")


class Seal(Base):
    __tablename__ = "seals"
    id = Column(Integer, primary_key=True)
    serial = Column(String(30), unique=True, nullable=False)  # printed + QR (identification only)
    seal_uid = Column(String(40), unique=True, nullable=False)  # NFC tag UID (authenticated via CMAC)
    tag_key_hex = Column(String(64), nullable=False)
    tag_counter = Column(Integer, default=0)  # monotonic tap counter (replay protection)
    device_id = Column(Integer, ForeignKey("devices.id"), unique=True)
    status = Column(String(20), default="AVAILABLE", index=True)
    # AVAILABLE | INSTALLED | ARMED | SUSPICIOUS | TAMPERED | AUTHORIZED_OPEN | MISSING | INSPECTION | INACTIVE | RETIRED
    status_reason = Column(String(200))
    tamper_latched = Column(Boolean, default=False)
    reuse_count = Column(Integer, default=0)
    max_reuse_cycles = Column(Integer, default=200)
    last_verified_at = Column(DateTime)
    last_verified_station_id = Column(Integer, ForeignKey("stations.id"))
    registered_at = Column(DateTime, default=utcnow)
    retired_at = Column(DateTime)
    device = relationship("Device", lazy="joined")


class SealAssignment(Base):
    __tablename__ = "seal_assignments"
    id = Column(Integer, primary_key=True)
    seal_id = Column(Integer, ForeignKey("seals.id"), nullable=False, index=True)
    wagon_id = Column(Integer, ForeignKey("wagons.id"), nullable=False, index=True)
    train_id = Column(Integer, ForeignKey("trains.id"), index=True)
    install_station_id = Column(Integer, ForeignKey("stations.id"))
    installed_by_id = Column(Integer, ForeignKey("users.id"))
    installed_at = Column(DateTime, default=utcnow)
    removed_at = Column(DateTime)
    removed_by_id = Column(Integer, ForeignKey("users.id"))
    removal_reason = Column(String(200))
    authorization_id = Column(Integer, ForeignKey("authorizations.id"))
    record_signature = Column(String(128))  # server HMAC over the installation record
    active = Column(Boolean, default=True, index=True)
    seal = relationship("Seal", lazy="joined")


class Authorization(Base):
    """Signed approval for an authorized opening (no passwords ever stored on seals)."""
    __tablename__ = "authorizations"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), unique=True, nullable=False)
    seal_id = Column(Integer, ForeignKey("seals.id"), nullable=False)
    wagon_id = Column(Integer, ForeignKey("wagons.id"))
    station_id = Column(Integer, ForeignKey("stations.id"))
    requested_by_id = Column(Integer, ForeignKey("users.id"))
    approved_by_id = Column(Integer, ForeignKey("users.id"))
    status = Column(String(20), default="PENDING")  # PENDING | APPROVED | REJECTED | USED | EXPIRED
    reason = Column(String(200))
    valid_from = Column(DateTime)
    valid_to = Column(DateTime)
    token = Column(String(128))  # HMAC(device key, code|seal_uid|valid_to) — verifiable offline by the seal
    created_at = Column(DateTime, default=utcnow)
    used_at = Column(DateTime)


class IngestLedger(Base):
    """Every accepted (device, seq) pair — basis of duplicate & replay rejection."""
    __tablename__ = "ingest_ledger"
    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False)
    seq = Column(Integer, nullable=False)
    received_at = Column(DateTime, default=utcnow)
    payload_sha256 = Column(String(64))
    __table_args__ = (UniqueConstraint("device_id", "seq", name="uq_ledger_device_seq"),)


class SensorReading(Base):
    __tablename__ = "sensor_readings"
    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False)
    seq = Column(Integer)
    ts = Column(DateTime, nullable=False)
    received_at = Column(DateTime, default=utcnow)
    battery_pct = Column(Float)
    battery_mv = Column(Integer)
    temp_c = Column(Float)
    rssi = Column(Integer)
    cable_ok = Column(Boolean)
    door_closed = Column(Boolean)
    enclosure_closed = Column(Boolean)
    vib_rms_g = Column(Float)
    buffered = Column(Boolean, default=False)
    simulated = Column(Boolean, default=True)
    __table_args__ = (Index("ix_sensor_device_ts", "device_id", "ts"),)


class GpsLocation(Base):
    __tablename__ = "gps_locations"
    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"))
    train_id = Column(Integer, ForeignKey("trains.id"))
    ts = Column(DateTime, nullable=False)
    lat = Column(Float)
    lon = Column(Float)
    fix = Column(Boolean)
    accuracy_m = Column(Float)
    speed_kmh = Column(Float)
    source = Column(String(20))  # GPS | GATEWAY_GPS | LAST_KNOWN
    simulated = Column(Boolean, default=True)
    __table_args__ = (Index("ix_gps_train_ts", "train_id", "ts"),)


class TamperEvent(Base):
    """Append-only, hash-chained security event history (all non-heartbeat events)."""
    __tablename__ = "tamper_events"
    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"))
    device_uid = Column(String(40))
    seal_id = Column(Integer, ForeignKey("seals.id"), index=True)
    wagon_id = Column(Integer, ForeignKey("wagons.id"), index=True)
    train_id = Column(Integer, ForeignKey("trains.id"), index=True)
    seq = Column(Integer)
    event_type = Column(String(40), nullable=False, index=True)
    classification = Column(String(20), nullable=False)  # INFO | NORMAL | SUSPICIOUS | TAMPER | AUTHORIZED
    device_ts = Column(DateTime, nullable=False, index=True)
    received_at = Column(DateTime, default=utcnow)
    lat = Column(Float)
    lon = Column(Float)
    accuracy_m = Column(Float)
    location_source = Column(String(20))
    nearest_station_id = Column(Integer, ForeignKey("stations.id"), index=True)
    station_distance_m = Column(Float)
    via = Column(String(20))  # LORA_GATEWAY | CELLULAR | HTTP | MQTT | RFID | MOBILE | SERVER | SIMULATOR
    buffered = Column(Boolean, default=False)
    simulated = Column(Boolean, default=True)
    signature_valid = Column(Boolean, default=True)
    detail = Column(String(300))
    payload_raw = Column(Text)
    prev_hash = Column(String(64), nullable=False)
    hash = Column(String(64), nullable=False, unique=True)


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), unique=True, nullable=False)
    event_id = Column(Integer, ForeignKey("tamper_events.id"))
    train_id = Column(Integer, ForeignKey("trains.id"), index=True)
    wagon_id = Column(Integer, ForeignKey("wagons.id"))
    seal_id = Column(Integer, ForeignKey("seals.id"))
    device_id = Column(Integer, ForeignKey("devices.id"))
    alert_type = Column(String(40), nullable=False, index=True)
    title = Column(String(200))
    severity = Column(String(10), nullable=False, index=True)  # LOW | MEDIUM | HIGH | CRITICAL
    lat = Column(Float)
    lon = Column(Float)
    accuracy_m = Column(Float)
    location_source = Column(String(20))
    nearest_station_id = Column(Integer, ForeignKey("stations.id"))
    station_distance_m = Column(Float)
    assigned_officer_id = Column(Integer, ForeignKey("security_officers.id"))
    recommended_response = Column(Text)
    status = Column(String(20), default="OPEN", index=True)  # OPEN | ACKNOWLEDGED | RESOLVED | FALSE_ALARM
    escalation_level = Column(Integer, default=0)
    occurrences = Column(Integer, default=1)
    high_risk_zone = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow, index=True)
    acknowledged_at = Column(DateTime)
    acknowledged_by_id = Column(Integer, ForeignKey("users.id"))
    resolved_at = Column(DateTime)
    simulated = Column(Boolean, default=True)


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    alert_id = Column(Integer, ForeignKey("alerts.id"), index=True)
    channel = Column(String(20))  # WEB | SMS | EMAIL | PUSH | GUARD | TABLET
    recipient = Column(String(160))
    message = Column(Text)
    status = Column(String(20))  # SIMULATED (external channel mocked) | DELIVERED (in-app / local)
    created_at = Column(DateTime, default=utcnow)


class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), unique=True, nullable=False)
    alert_id = Column(Integer, ForeignKey("alerts.id"))
    title = Column(String(200))
    severity = Column(String(10))
    status = Column(String(30), default="DETECTED")
    # DETECTED > ALERTED > ASSIGNED > ACKNOWLEDGED > INVESTIGATING > EVIDENCE_COLLECTED > RESOLVED > REPORTED
    train_id = Column(Integer, ForeignKey("trains.id"))
    wagon_id = Column(Integer, ForeignKey("wagons.id"))
    seal_id = Column(Integer, ForeignKey("seals.id"))
    station_id = Column(Integer, ForeignKey("stations.id"))
    assigned_officer_id = Column(Integer, ForeignKey("security_officers.id"))
    created_at = Column(DateTime, default=utcnow, index=True)
    acknowledged_at = Column(DateTime)
    investigation_started_at = Column(DateTime)
    resolved_at = Column(DateTime)
    reported_at = Column(DateTime)
    resolution = Column(Text)
    outcome = Column(String(30))  # THEFT_CONFIRMED | ATTEMPT_PREVENTED | FALSE_ALARM | DEVICE_FAULT | AUTHORIZED
    loss_inr = Column(Float)        # officer-entered, never estimated by the system
    protected_value_inr = Column(Float)  # officer-entered value of cargo verified intact after intervention
    simulated = Column(Boolean, default=True)


class InvestigationRecord(Base):
    __tablename__ = "investigation_records"
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))
    action = Column(String(40))
    note = Column(Text)
    evidence_path = Column(String(300))
    evidence_sha256 = Column(String(64))
    lat = Column(Float)
    lon = Column(Float)
    created_at = Column(DateTime, default=utcnow)


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"
    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"), index=True)
    seal_id = Column(Integer, ForeignKey("seals.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    action = Column(String(30))  # INSPECT | APPROVE_REUSE | BATTERY_REPLACE | REPAIR | FIRMWARE_UPDATE | RETIRE | ACTIVATE | DEACTIVATE
    result = Column(String(30))
    notes = Column(Text)
    created_at = Column(DateTime, default=utcnow)


class FirmwareRelease(Base):
    __tablename__ = "firmware_releases"
    id = Column(Integer, primary_key=True)
    version = Column(String(20), nullable=False)
    hw_version = Column(String(10), nullable=False)
    sha256 = Column(String(64))
    signature = Column(String(256))
    notes = Column(Text)
    created_at = Column(DateTime, default=utcnow)


class OfflineSyncRecord(Base):
    __tablename__ = "offline_sync_records"
    id = Column(Integer, primary_key=True)
    source_uid = Column(String(40))
    started_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime)
    received = Column(Integer, default=0)
    accepted = Column(Integer, default=0)
    duplicates = Column(Integer, default=0)
    rejected = Column(Integer, default=0)
    oldest_event_ts = Column(DateTime)
    newest_event_ts = Column(DateTime)
    simulated = Column(Boolean, default=True)


class RfidReader(Base):
    __tablename__ = "rfid_readers"
    id = Column(Integer, primary_key=True)
    reader_uid = Column(String(40), unique=True, nullable=False)
    station_id = Column(Integer, ForeignKey("stations.id"))
    kind = Column(String(20))  # FIXED_PORTAL | HANDHELD | MOBILE_APP
    status = Column(String(20), default="OK")
    last_heartbeat = Column(DateTime)
    simulated = Column(Boolean, default=True)


class CheckpointScan(Base):
    __tablename__ = "checkpoint_scans"
    id = Column(Integer, primary_key=True)
    reader_id = Column(Integer, ForeignKey("rfid_readers.id"))
    pass_id = Column(String(40), index=True)
    train_id = Column(Integer, ForeignKey("trains.id"), index=True)
    station_id = Column(Integer, ForeignKey("stations.id"))
    wagon_id = Column(Integer, ForeignKey("wagons.id"))
    expected_seal_id = Column(Integer, ForeignKey("seals.id"))
    read_seal_uid = Column(String(40))
    auth_ok = Column(Boolean)
    result = Column(String(30))
    # VERIFIED | SEAL_MISMATCH | AUTH_FAILED | MISSED_READ | NOT_VERIFIED | MISSING | READER_FAULT | MANUAL_INTACT | MANUAL_DAMAGED | MANUAL_ABSENT
    detail = Column(String(200))
    user_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=utcnow)
    simulated = Column(Boolean, default=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=utcnow, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    username = Column(String(60))
    action = Column(String(60), nullable=False)
    entity = Column(String(40))
    entity_id = Column(String(40))
    details = Column(Text)
    ip = Column(String(45))
    prev_hash = Column(String(64), nullable=False)
    hash = Column(String(64), nullable=False, unique=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key = Column(String(60), primary_key=True)
    value = Column(String(200))
