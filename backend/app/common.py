"""Shared helpers: settings, audit trail (hash-chained), codes, status derivation."""
import threading

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from . import config
from . import models as m
from .db import utcnow
from .security import canonical, chain_hash

# Serialises every write that extends a hash chain (single-writer, like SQLite itself).
# For multi-instance PostgreSQL deployments use pg_advisory_xact_lock instead.
WRITE_LOCK = threading.RLock()


def hold_chain_lock(db):
    """Keep WRITE_LOCK from the first chained row until the transaction ends, so
    no other writer can read a chain head that is about to change (prevents forks)."""
    if not db.info.get("rr_chain_lock"):
        WRITE_LOCK.acquire()
        db.info["rr_chain_lock"] = True


@event.listens_for(Session, "after_transaction_end")
def _release_chain_lock(session, transaction):
    if transaction.parent is None and session.info.pop("rr_chain_lock", False):
        WRITE_LOCK.release()


def after_commit(db, fn):
    """Run `fn` only if the current transaction commits (live-bus messages, MQTT downlinks).
    Listeners never see state that is later rolled back."""
    db.info.setdefault("rr_after_commit", []).append(fn)


def publish(db, kind, data):
    from .bus import bus
    after_commit(db, lambda: bus.publish(kind, data))


@event.listens_for(Session, "after_commit")
def _run_after_commit(session):
    for fn in session.info.pop("rr_after_commit", []):
        try:
            fn()
        except Exception:  # a failed side effect must never break the request
            import logging
            logging.getLogger("railrakshak").exception("after-commit hook failed")


@event.listens_for(Session, "after_rollback")
def _drop_after_commit(session):
    session.info.pop("rr_after_commit", None)


def get_setting(db, key: str) -> str:
    row = db.get(m.SystemSetting, key)
    return row.value if row else config.DEFAULT_SETTINGS.get(key)


def setting_int(db, key: str) -> int:
    return int(float(get_setting(db, key)))


def audit(db, action, user=None, entity=None, entity_id=None, details=None, ip=None):
    hold_chain_lock(db)
    with WRITE_LOCK:
        prev = db.scalar(select(m.AuditLog.hash).order_by(m.AuditLog.id.desc()).limit(1)) or "GENESIS"
        row = m.AuditLog(ts=utcnow(), user_id=user.id if user else None, username=user.username if user else "system",
                         action=action, entity=entity, entity_id=str(entity_id) if entity_id is not None else None,
                         details=canonical(details) if details is not None else None, ip=ip, prev_hash=prev)
        row.hash = chain_hash(prev, audit_material(row))
        db.add(row)
        db.flush()
    return row


def audit_material(row):
    return {"ts": row.ts.isoformat(), "user": row.username, "action": row.action, "entity": row.entity,
            "entity_id": row.entity_id, "details": row.details}


def event_material(ev):
    return {"device_uid": ev.device_uid, "seq": ev.seq, "type": ev.event_type, "cls": ev.classification,
            "ts": ev.device_ts.isoformat(), "lat": ev.lat, "lon": ev.lon, "sig_ok": ev.signature_valid,
            "raw": ev.payload_raw, "wagon": ev.wagon_id, "train": ev.train_id}


def next_code(db, model, prefix: str) -> str:
    n = (db.scalar(select(func.count(model.id))) or 0) + 1
    return f"{prefix}-{utcnow():%Y}-{n:06d}"


# Wagon status palette shared with the UI
STATUS_META = {
    "TAMPERED": ("RED", "Tampering detected"),
    "MISSING": ("PURPLE", "Seal missing"),
    "SUSPICIOUS": ("ORANGE", "Suspicious activity"),
    "AUTHORIZED_OPEN": ("BLUE", "Authorized opening"),
    "OFFLINE": ("GREY", "Device offline"),
    "LOW_BATTERY": ("YELLOW", "Low battery"),
    "INTACT": ("GREEN", "Seal intact"),
    "UNSEALED": ("GREY", "No seal installed"),
    "INSTALLED": ("GREEN", "Installed (not armed)"),
}


def wagon_status(db, seal, device):
    if seal is None:
        code = "UNSEALED"
    elif seal.status == "TAMPERED":
        code = "TAMPERED"
    elif seal.status == "MISSING":
        code = "MISSING"
    elif seal.status == "SUSPICIOUS":
        code = "SUSPICIOUS"
    elif seal.status == "AUTHORIZED_OPEN":
        code = "AUTHORIZED_OPEN"
    elif device is not None and not device.online:
        code = "OFFLINE"
    elif device is not None and device.battery_pct is not None and device.battery_pct < setting_int(db, "low_battery_pct"):
        code = "LOW_BATTERY"
    elif seal.status == "INSTALLED":
        code = "INSTALLED"
    else:
        code = "INTACT"
    color, label = STATUS_META[code]
    return {"code": code, "color": color, "label": label}
