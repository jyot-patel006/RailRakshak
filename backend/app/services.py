"""Operational workflows shared by the REST API, the officer app and the simulator."""
from datetime import timedelta

from sqlalchemy import select

from . import models as m
from .bus import bus
from .common import WRITE_LOCK, audit, next_code
from .db import iso, utcnow
from .security import auth_message, epoch, hmac_hex, record_signature
from .serializers import active_assignment


class WorkflowError(Exception):
    pass


def signed_command(seal, cmd: str) -> str:
    """ARM / CLEAR downlink: <CMD>:<device>:<epoch>:<HMAC(device_key, CMD|seal_uid|epoch)>.
    The seal rejects stale epochs and bad MACs, so a forged radio frame cannot arm or clear it."""
    from .security import epoch as _epoch
    ts = _epoch(utcnow())
    return f"{cmd}:{seal.device.device_uid}:{ts}:{hmac_hex(seal.device.secret_hex, f'{cmd}|{seal.seal_uid}|{ts}')}"


def install_seal(db, seal, wagon, user, station=None):
    """Bind seal to wagon. Caller commits. Returns the assignment."""
    if seal.status not in ("AVAILABLE",):
        raise WorkflowError(f"Seal {seal.serial} is {seal.status}; only AVAILABLE seals can be installed")
    if active_assignment(db, wagon.id):
        raise WorkflowError(f"Wagon {wagon.number} already has an active seal")
    if seal.device and seal.device.status != "ACTIVE":
        raise WorkflowError(f"Seal electronics {seal.device.device_uid} is {seal.device.status}")
    station = station or (db.get(m.Station, wagon.origin_station_id) if wagon.origin_station_id else None)
    a = m.SealAssignment(seal_id=seal.id, wagon_id=wagon.id, train_id=wagon.train_id,
                         install_station_id=station.id if station else None,
                         installed_by_id=user.id if user else None, installed_at=utcnow(), active=True)
    a.record_signature = record_signature({"seal": seal.serial, "uid": seal.seal_uid, "wagon": wagon.number,
                                           "train": wagon.train_id, "by": user.username if user else "system",
                                           "at": iso(a.installed_at)})
    seal.status, seal.status_reason, seal.tamper_latched = "INSTALLED", f"Installed on {wagon.number}", False
    db.add(a)
    db.flush()
    audit(db, "SEAL_INSTALLED", user, "seal", seal.serial, {"wagon": wagon.number, "signature": a.record_signature[:16]})
    if seal.device:
        from .mqtt_bridge import send_downlink
        send_downlink(db, seal, signed_command(seal, "ARM"))  # seal arms once door and cable are closed
    return a


def request_authorization(db, seal, station, user, reason, minutes=30, approve_as=None):
    """Create an opening authorization; optionally approved immediately by an approver."""
    a = active_assignment(db, _wagon_of(db, seal).id) if _wagon_of(db, seal) else None
    au = m.Authorization(code=next_code(db, m.Authorization, "AUTH"), seal_id=seal.id,
                         wagon_id=a.wagon_id if a else None, station_id=station.id if station else None,
                         requested_by_id=user.id, status="PENDING", reason=reason, created_at=utcnow())
    db.add(au)
    db.flush()
    audit(db, "AUTHORIZATION_REQUESTED", user, "authorization", au.code, {"seal": seal.serial, "reason": reason})
    if approve_as is not None:
        approve_authorization(db, au, approve_as, minutes)
    return au


def approve_authorization(db, au, approver, minutes=30):
    if au.status != "PENDING":
        raise WorkflowError(f"Authorization is {au.status}")
    seal = db.get(m.Seal, au.seal_id)
    au.status, au.approved_by_id = "APPROVED", approver.id
    au.valid_from = utcnow()
    au.valid_to = (au.valid_from + timedelta(minutes=minutes)).replace(microsecond=0)
    # Token is verifiable offline by the seal (shared device key / secure element).
    au.token = hmac_hex(seal.device.secret_hex, auth_message(au.code, seal.seal_uid, au.valid_to)) if seal.device else None
    audit(db, "AUTHORIZATION_APPROVED", approver, "authorization", au.code, {"valid_to": iso(au.valid_to)})
    if au.token and seal.device:
        from .mqtt_bridge import send_downlink
        send_downlink(db, seal, f"AUTH:{seal.device.device_uid}:{au.code}:{epoch(au.valid_to)}:{au.token}")
    return au


def _wagon_of(db, seal):
    a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == seal.id,
                                                   m.SealAssignment.active.is_(True))).first()
    return db.get(m.Wagon, a.wagon_id) if a else None


def remove_seal(db, assignment, user, reason, authorization=None):
    """Close an assignment. History (events, alerts, assignment rows) is never deleted."""
    seal = db.get(m.Seal, assignment.seal_id)
    assignment.active = False
    assignment.removed_at, assignment.removed_by_id = utcnow(), user.id if user else None
    assignment.removal_reason = reason
    if authorization is not None:
        assignment.authorization_id = authorization.id
    seal.status = "INSPECTION"
    seal.status_reason = f"Removed: {reason}" + (" (tamper history on record)" if seal.tamper_latched else "")
    audit(db, "SEAL_REMOVED", user, "seal", seal.serial, {"reason": reason, "tamper_latched": seal.tamper_latched,
                                                          "authorization": authorization.code if authorization else None})
    return seal


def inspect_seal(db, seal, user, passed: bool, notes: str):
    """Maintenance inspection. Approving reuse clears the *current* state only; the
    tamper history stays in tamper_events/alerts and the record keeps a pointer."""
    if seal.status != "INSPECTION":
        raise WorkflowError(f"Seal is {seal.status}; must be in INSPECTION")
    if passed and seal.reuse_count + 1 > seal.max_reuse_cycles:
        raise WorkflowError("Seal exceeded its rated reuse cycles; retire it")
    rec = m.MaintenanceRecord(seal_id=seal.id, device_id=seal.device_id, user_id=user.id,
                              action="APPROVE_REUSE" if passed else "RETIRE", result="PASS" if passed else "FAIL",
                              notes=(notes or "") + (" | prior tamper latch cleared after inspection" if seal.tamper_latched else ""))
    db.add(rec)
    if passed:
        seal.reuse_count += 1
        seal.status, seal.status_reason, seal.tamper_latched = "AVAILABLE", "Inspected and approved for reuse", False
        if seal.device:  # clear the on-device latch (verified by the seal with its own key)
            from .mqtt_bridge import send_downlink
            send_downlink(db, seal, signed_command(seal, "CLEAR"))
    else:
        seal.status, seal.retired_at, seal.status_reason = "RETIRED", utcnow(), notes or "Failed inspection"
        if seal.device:
            seal.device.status = "RETIRED"
    audit(db, "SEAL_INSPECTED", user, "seal", seal.serial, {"passed": passed, "reuse_count": seal.reuse_count})
    return rec


def complete_journey(db, train, user):
    with WRITE_LOCK:
        train.status, train.completed_at, train.speed_kmh = "COMPLETED", utcnow(), 0
        n = 0
        for w in train.wagons:
            a = active_assignment(db, w.id)
            if a:
                remove_seal(db, a, user, "Journey completed — destination de-sealing")
                n += 1
        audit(db, "JOURNEY_COMPLETED", user, "train", train.number, {"seals_returned": n})
        db.commit()
    bus.publish("train", {"id": train.id, "status": train.status})  # after commit above
    return n
