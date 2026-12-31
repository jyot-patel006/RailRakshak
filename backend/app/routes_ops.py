import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from . import models as m
from .bus import bus
from .common import WRITE_LOCK, audit
from .db import get_db, iso, utcnow
from .security import require, sha256_hex
from .serializers import (active_assignment, alert_dict, device_dict, incident_dict, officer_dict, seal_dict)
from .services import (WorkflowError, approve_authorization, inspect_seal, install_seal, remove_seal,
                       request_authorization)

router = APIRouter(prefix="/api")


def _wf(fn):
    try:
        return fn()
    except WorkflowError as e:
        raise HTTPException(409, str(e))


# ------------------------------------------------------------------ seals
@router.get("/seals")
def list_seals(status: str = "", q: str = "", db: Session = Depends(get_db), _u=Depends(require("view"))):
    stmt = select(m.Seal).order_by(m.Seal.id)
    if status:
        stmt = stmt.where(m.Seal.status == status)
    rows = [seal_dict(db, s) for s in db.scalars(stmt).all()]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["serial"].lower() or ql in r["seal_uid"].lower()
                or (r["device"] and ql in r["device"]["device_uid"].lower()) or (r["wagon"] and ql in r["wagon"]["number"])]
    return rows


class SealIn(BaseModel):
    serial: str
    seal_uid: str
    hw_version: str = "A"
    max_reuse_cycles: int = 200


@router.post("/seals")
def register_seal(body: SealIn, db: Session = Depends(get_db), user=Depends(require("seals.manage"))):
    if db.scalars(select(m.Seal).where((m.Seal.serial == body.serial) | (m.Seal.seal_uid == body.seal_uid))).first():
        raise HTTPException(409, "Serial or tag UID already registered")
    with WRITE_LOCK:
        n = len(db.scalars(select(m.Device.id)).all()) + 1
        d = m.Device(device_uid=f"RRS-{body.hw_version}-N{n:04d}", kind="SEAL_NODE", hw_version=body.hw_version,
                     secret_hex=os.urandom(32).hex(), status="ACTIVE", simulated=False)
        db.add(d)
        db.flush()
        s = m.Seal(serial=body.serial, seal_uid=body.seal_uid.upper(), tag_key_hex=os.urandom(16).hex(), device_id=d.id,
                   status="AVAILABLE", max_reuse_cycles=body.max_reuse_cycles)
        db.add(s)
        db.flush()
        audit(db, "SEAL_REGISTERED", user, "seal", s.serial, {"device": d.device_uid})
        db.commit()
    # Provisioning secrets are shown once so they can be written to the device / secure element.
    return seal_dict(db, s) | {"provisioning": {"device_uid": d.device_uid, "device_key_hex": d.secret_hex,
                                                "tag_key_hex": s.tag_key_hex, "shown_once": True}}


@router.get("/seals/{seal_id}")
def get_seal(seal_id: int, db: Session = Depends(get_db), _u=Depends(require("view"))):
    s = db.get(m.Seal, seal_id)
    if not s:
        raise HTTPException(404)
    out = seal_dict(db, s)
    out["assignments"] = [{"wagon_id": a.wagon_id, "installed_at": iso(a.installed_at), "removed_at": iso(a.removed_at),
                           "reason": a.removal_reason, "active": a.active}
                          for a in db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == s.id).order_by(m.SealAssignment.id.desc())).all()]
    out["maintenance"] = [{"action": r.action, "result": r.result, "notes": r.notes, "created_at": iso(r.created_at)}
                          for r in db.scalars(select(m.MaintenanceRecord).where(m.MaintenanceRecord.seal_id == s.id).order_by(m.MaintenanceRecord.id.desc())).all()]
    out["tamper_history"] = db.scalar(select(m.TamperEvent.id).where(m.TamperEvent.seal_id == s.id, m.TamperEvent.classification == "TAMPER").limit(1)) is not None
    return out


class AssignIn(BaseModel):
    wagon_id: int


@router.post("/seals/{seal_id}/assign")
def assign_seal(seal_id: int, body: AssignIn, db: Session = Depends(get_db), user=Depends(require("seals.install"))):
    s, w = db.get(m.Seal, seal_id), db.get(m.Wagon, body.wagon_id)
    if not s or not w:
        raise HTTPException(404)
    with WRITE_LOCK:
        a = _wf(lambda: install_seal(db, s, w, user))
        db.commit()
    from .simulator import sim
    if w.train_id in sim.trains:
        with sim.lock:
            sim._sync_seals(db, sim.trains[w.train_id])
    bus.publish("wagon", {"wagon_id": w.id, "train_id": w.train_id})
    return {"assignment_id": a.id, "record_signature": a.record_signature}


class RemoveIn(BaseModel):
    reason: str
    authorization_code: str | None = None


@router.post("/seals/{seal_id}/remove")
def remove(seal_id: int, body: RemoveIn, db: Session = Depends(get_db), user=Depends(require("seals.remove"))):
    s = db.get(m.Seal, seal_id)
    a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == seal_id, m.SealAssignment.active.is_(True))).first()
    if not s or not a:
        raise HTTPException(404, "Seal has no active assignment")
    au = None
    if body.authorization_code:
        au = db.scalars(select(m.Authorization).where(m.Authorization.code == body.authorization_code)).first()
        if not au or au.seal_id != s.id or au.status not in ("APPROVED", "USED"):
            raise HTTPException(409, "Authorization not valid for this seal")
        if au.valid_to is None or au.valid_to < utcnow():
            raise HTTPException(409, "Authorization has expired; request a new one")
        if db.scalars(select(m.SealAssignment).where(m.SealAssignment.authorization_id == au.id)).first():
            raise HTTPException(409, "Authorization was already used to remove a seal")
    else:
        raise HTTPException(403, "Removal requires an approved authorization code (journey completion de-seals automatically)")
    with WRITE_LOCK:
        remove_seal(db, a, user, body.reason, au)
        db.commit()
    bus.publish("wagon", {"wagon_id": a.wagon_id})
    return seal_dict(db, s)


class InspectIn(BaseModel):
    passed: bool
    notes: str = ""


@router.post("/seals/{seal_id}/inspect")
def inspect(seal_id: int, body: InspectIn, db: Session = Depends(get_db), user=Depends(require("seals.manage"))):
    s = db.get(m.Seal, seal_id)
    if not s:
        raise HTTPException(404)
    with WRITE_LOCK:
        _wf(lambda: inspect_seal(db, s, user, body.passed, body.notes))
        db.commit()
    return seal_dict(db, s)


class StatusIn(BaseModel):
    active: bool


@router.post("/seals/{seal_id}/status")
def set_seal_active(seal_id: int, body: StatusIn, db: Session = Depends(get_db), user=Depends(require("seals.manage"))):
    s = db.get(m.Seal, seal_id)
    if not s:
        raise HTTPException(404)
    if s.status not in ("AVAILABLE", "INACTIVE"):
        raise HTTPException(409, f"Seal is {s.status}; only unassigned seals can be (de)activated")
    with WRITE_LOCK:
        s.status = "AVAILABLE" if body.active else "INACTIVE"
        if s.device:
            s.device.status = "ACTIVE" if body.active else "INACTIVE"
        db.add(m.MaintenanceRecord(seal_id=s.id, device_id=s.device_id, user_id=user.id,
                                   action="ACTIVATE" if body.active else "DEACTIVATE", result="OK"))
        audit(db, "SEAL_ACTIVATED" if body.active else "SEAL_DEACTIVATED", user, "seal", s.serial)
        db.commit()
    return seal_dict(db, s)


# ------------------------------------------------------------------ authorizations
def _auth_dict(db, a):
    s = db.get(m.Seal, a.seal_id)
    users = {u.id: u.full_name for u in db.scalars(select(m.User)).all()}
    st = db.get(m.Station, a.station_id) if a.station_id else None
    w = db.get(m.Wagon, a.wagon_id) if a.wagon_id else None
    return {"id": a.id, "code": a.code, "seal_serial": s.serial if s else None, "seal_id": a.seal_id,
            "wagon_number": w.number if w else None, "station": st.name if st else None, "status": a.status,
            "reason": a.reason, "requested_by": users.get(a.requested_by_id), "approved_by": users.get(a.approved_by_id),
            "valid_from": iso(a.valid_from), "valid_to": iso(a.valid_to), "created_at": iso(a.created_at),
            "used_at": iso(a.used_at), "token_preview": (a.token or "")[:12]}


@router.get("/authorizations")
def list_auth(db: Session = Depends(get_db), _u=Depends(require("view"))):
    return [_auth_dict(db, a) for a in db.scalars(select(m.Authorization).order_by(m.Authorization.id.desc()).limit(200)).all()]


class AuthIn(BaseModel):
    seal_id: int
    station_id: int
    reason: str
    minutes: int = 30


@router.post("/authorizations")
def create_auth(body: AuthIn, db: Session = Depends(get_db), user=Depends(require("authorizations.request"))):
    s, st = db.get(m.Seal, body.seal_id), db.get(m.Station, body.station_id)
    if not s or not st:
        raise HTTPException(404)
    with WRITE_LOCK:
        a = request_authorization(db, s, st, user, body.reason, body.minutes)
        db.commit()
    bus.publish("authorization", _auth_dict(db, a))
    return _auth_dict(db, a)


class DecisionIn(BaseModel):
    approve: bool
    minutes: int = 30


@router.post("/authorizations/{auth_id}/decide")
def decide(auth_id: int, body: DecisionIn, db: Session = Depends(get_db), user=Depends(require("authorizations.approve"))):
    a = db.get(m.Authorization, auth_id)
    if not a:
        raise HTTPException(404)
    if a.requested_by_id == user.id:
        raise HTTPException(403, "Four-eyes rule: requester cannot approve their own request")
    with WRITE_LOCK:
        if body.approve:
            _wf(lambda: approve_authorization(db, a, user, body.minutes))
        else:
            if a.status != "PENDING":
                raise HTTPException(409, f"Authorization is {a.status}")
            a.status = "REJECTED"
            audit(db, "AUTHORIZATION_REJECTED", user, "authorization", a.code)
        db.commit()
    bus.publish("authorization", _auth_dict(db, a))
    return _auth_dict(db, a)


# ------------------------------------------------------------------ devices & maintenance
@router.get("/devices")
def list_devices(kind: str = "", db: Session = Depends(get_db), _u=Depends(require("devices.view"))):
    stmt = select(m.Device).order_by(m.Device.id)
    if kind:
        stmt = stmt.where(m.Device.kind == kind)
    seals = {s.device_id: s for s in db.scalars(select(m.Seal)).all()}
    out = []
    for d in db.scalars(stmt).all():
        row = device_dict(d)
        s = seals.get(d.id)
        row["seal"] = {"id": s.id, "serial": s.serial, "status": s.status} if s else None
        out.append(row)
    return out


@router.get("/gateways")
def list_gateways(db: Session = Depends(get_db), _u=Depends(require("devices.view"))):
    out = []
    for g in db.scalars(select(m.Gateway)).all():
        t = db.get(m.Train, g.train_id) if g.train_id else None
        out.append({"gateway_uid": g.gateway_uid, "train": t.number if t else None, "cellular_online": g.cellular_online,
                    "gps_fix": g.gps_fix, "last_seen": iso(g.last_seen), "online": g.device.online, "lat": g.lat, "lon": g.lon})
    return out


@router.get("/readers")
def list_readers(db: Session = Depends(get_db), _u=Depends(require("devices.view"))):
    stn = {s.id: s.name for s in db.scalars(select(m.Station)).all()}
    return [{"reader_uid": r.reader_uid, "kind": r.kind, "station": stn.get(r.station_id), "status": r.status,
             "last_heartbeat": iso(r.last_heartbeat), "simulated": r.simulated} for r in db.scalars(select(m.RfidReader)).all()]


class MaintIn(BaseModel):
    device_id: int
    action: str
    result: str = "OK"
    notes: str = ""
    firmware_version: str | None = None


@router.post("/maintenance")
def add_maintenance(body: MaintIn, db: Session = Depends(get_db), user=Depends(require("devices.manage"))):
    d = db.get(m.Device, body.device_id)
    if not d:
        raise HTTPException(404)
    with WRITE_LOCK:
        seal = db.scalars(select(m.Seal).where(m.Seal.device_id == d.id)).first()
        if body.action == "BATTERY_REPLACE":
            d.battery_pct, d.low_battery_flag = 100.0, False
        if body.action == "FIRMWARE_UPDATE" and body.firmware_version:
            rel = db.scalars(select(m.FirmwareRelease).where(m.FirmwareRelease.version == body.firmware_version,
                                                             m.FirmwareRelease.hw_version == d.hw_version)).first()
            if not rel:
                raise HTTPException(409, "No signed release for this hardware version")
            d.firmware_version = rel.version
        if body.action == "RETIRE":
            d.status = "RETIRED"
            if seal and seal.status in ("AVAILABLE", "INSPECTION", "INACTIVE"):
                seal.status, seal.retired_at = "RETIRED", utcnow()
            elif seal:
                raise HTTPException(409, f"Seal is {seal.status}; remove it from the wagon before retiring")
        if body.action == "MAINTENANCE_MODE":
            d.status = "MAINTENANCE"
        if body.action == "ACTIVATE":
            d.status = "ACTIVE"
        db.add(m.MaintenanceRecord(device_id=d.id, seal_id=seal.id if seal else None, user_id=user.id, action=body.action,
                                   result=body.result, notes=body.notes))
        audit(db, "MAINTENANCE", user, "device", d.device_uid, {"action": body.action})
        db.commit()
    return device_dict(d)


@router.get("/maintenance")
def list_maintenance(db: Session = Depends(get_db), _u=Depends(require("devices.view"))):
    users = {u.id: u.full_name for u in db.scalars(select(m.User)).all()}
    devs = {d.id: d.device_uid for d in db.scalars(select(m.Device)).all()}
    seals = {s.id: s.serial for s in db.scalars(select(m.Seal)).all()}
    return [{"id": r.id, "device": devs.get(r.device_id), "seal": seals.get(r.seal_id), "action": r.action, "result": r.result,
             "notes": r.notes, "user": users.get(r.user_id), "created_at": iso(r.created_at)}
            for r in db.scalars(select(m.MaintenanceRecord).order_by(m.MaintenanceRecord.id.desc()).limit(200)).all()]


@router.get("/firmware")
def list_firmware(db: Session = Depends(get_db), _u=Depends(require("devices.view"))):
    return [{"version": f.version, "hw_version": f.hw_version, "sha256": f.sha256, "signature": (f.signature or "")[:24] + "…",
             "notes": f.notes, "created_at": iso(f.created_at)} for f in db.scalars(select(m.FirmwareRelease)).all()]


@router.get("/sync-records")
def sync_records(db: Session = Depends(get_db), _u=Depends(require("devices.view"))):
    return [{"source": r.source_uid, "started_at": iso(r.started_at), "received": r.received, "accepted": r.accepted,
             "duplicates": r.duplicates, "rejected": r.rejected, "oldest": iso(r.oldest_event_ts), "newest": iso(r.newest_event_ts),
             "simulated": r.simulated}
            for r in db.scalars(select(m.OfflineSyncRecord).order_by(m.OfflineSyncRecord.id.desc()).limit(50)).all()]


# ------------------------------------------------------------------ alerts
@router.get("/alerts")
def list_alerts(status: str = "", severity: str = "", train_id: int | None = None, q: str = "", limit: int = 200,
                include_history: bool = False, db: Session = Depends(get_db), _u=Depends(require("view"))):
    stmt = select(m.Alert).order_by(m.Alert.id.desc())
    if status:
        stmt = stmt.where(m.Alert.status.in_(status.split(",")))
    if severity:
        stmt = stmt.where(m.Alert.severity.in_(severity.split(",")))
    if train_id:
        stmt = stmt.where(m.Alert.train_id == train_id)
    if not include_history:
        stmt = stmt.where(~m.Alert.code.like("ALT-H-%"))
    rows = [alert_dict(db, a) for a in db.scalars(stmt.limit(min(limit, 1000))).all()]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r["title"] or "").lower() or ql in r["code"].lower()
                or ql in (r["train_number"] or "").lower() or ql in (r["wagon_number"] or "")]
    return rows


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: int, db: Session = Depends(get_db), _u=Depends(require("view"))):
    a = db.get(m.Alert, alert_id)
    if not a:
        raise HTTPException(404)
    out = alert_dict(db, a)
    out["notifications"] = [{"channel": n.channel, "recipient": n.recipient, "status": n.status, "created_at": iso(n.created_at),
                             "message": n.message} for n in db.scalars(select(m.Notification).where(m.Notification.alert_id == a.id)).all()]
    return out


def _incident_for(db, a):
    return db.scalars(select(m.Incident).where(m.Incident.alert_id == a.id)).first()


@router.post("/alerts/{alert_id}/ack")
def ack(alert_id: int, db: Session = Depends(get_db), user=Depends(require("alerts.ack"))):
    a = db.get(m.Alert, alert_id)
    if not a:
        raise HTTPException(404)
    if a.status != "OPEN":
        raise HTTPException(409, f"Alert already {a.status}")
    with WRITE_LOCK:
        a.status, a.acknowledged_at, a.acknowledged_by_id = "ACKNOWLEDGED", utcnow(), user.id
        inc = _incident_for(db, a)
        if inc and inc.status in ("DETECTED", "ALERTED", "ASSIGNED"):
            inc.status, inc.acknowledged_at = "ACKNOWLEDGED", utcnow()
            db.add(m.InvestigationRecord(incident_id=inc.id, user_id=user.id, action="ACKNOWLEDGED", note=f"Alert acknowledged by {user.full_name}"))
        audit(db, "ALERT_ACKNOWLEDGED", user, "alert", a.code)
        db.commit()
    bus.publish("alert_update", alert_dict(db, a))
    return alert_dict(db, a)


class AssignOfficerIn(BaseModel):
    officer_id: int


@router.post("/alerts/{alert_id}/assign")
def assign(alert_id: int, body: AssignOfficerIn, db: Session = Depends(get_db), user=Depends(require("alerts.assign"))):
    a, o = db.get(m.Alert, alert_id), db.get(m.SecurityOfficer, body.officer_id)
    if not a or not o:
        raise HTTPException(404)
    with WRITE_LOCK:
        a.assigned_officer_id = o.id
        inc = _incident_for(db, a)
        if inc:
            inc.assigned_officer_id = o.id
            if inc.status in ("DETECTED", "ALERTED"):
                inc.status = "ASSIGNED"
            db.add(m.InvestigationRecord(incident_id=inc.id, user_id=user.id, action="ASSIGNED", note=f"Assigned to {o.user.full_name}"))
        db.add(m.Notification(alert_id=a.id, channel="SMS", recipient=o.phone, status="SIMULATED",
                              message=f"You have been assigned {a.code}: {a.title}"))
        audit(db, "ALERT_ASSIGNED", user, "alert", a.code, {"officer": o.badge_no})
        db.commit()
    bus.publish("alert_update", alert_dict(db, a))
    return alert_dict(db, a)


class ResolveIn(BaseModel):
    false_alarm: bool = False
    note: str = ""


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, body: ResolveIn, db: Session = Depends(get_db), user=Depends(require("alerts.ack"))):
    a = db.get(m.Alert, alert_id)
    if not a:
        raise HTTPException(404)
    if a.status in ("RESOLVED", "FALSE_ALARM"):
        raise HTTPException(409, f"Alert already {a.status}")
    with WRITE_LOCK:
        a.status, a.resolved_at = ("FALSE_ALARM" if body.false_alarm else "RESOLVED"), utcnow()
        if not a.acknowledged_at:
            a.acknowledged_at, a.acknowledged_by_id = utcnow(), user.id
        audit(db, "ALERT_RESOLVED", user, "alert", a.code, {"false_alarm": body.false_alarm, "note": body.note})
        db.commit()
    bus.publish("alert_update", alert_dict(db, a))
    return alert_dict(db, a)


@router.get("/officers")
def officers(db: Session = Depends(get_db), _u=Depends(require("view"))):
    return [officer_dict(o) for o in db.scalars(select(m.SecurityOfficer)).all()]


@router.get("/notifications")
def notifications(limit: int = 100, db: Session = Depends(get_db), _u=Depends(require("view"))):
    alerts = {a.id: a.code for a in db.scalars(select(m.Alert)).all()}
    return [{"id": n.id, "alert": alerts.get(n.alert_id), "channel": n.channel, "recipient": n.recipient, "status": n.status,
             "message": n.message, "created_at": iso(n.created_at)}
            for n in db.scalars(select(m.Notification).order_by(m.Notification.id.desc()).limit(min(limit, 500))).all()]


# ------------------------------------------------------------------ incidents
FLOW = ["DETECTED", "ALERTED", "ASSIGNED", "ACKNOWLEDGED", "INVESTIGATING", "EVIDENCE_COLLECTED", "RESOLVED", "REPORTED"]


@router.get("/incidents")
def list_incidents(status: str = "", include_history: bool = False, db: Session = Depends(get_db), _u=Depends(require("view"))):
    stmt = select(m.Incident).order_by(m.Incident.id.desc())
    if status:
        stmt = stmt.where(m.Incident.status.in_(status.split(",")))
    if not include_history:
        stmt = stmt.where(~m.Incident.code.like("INC-H-%"))
    return [incident_dict(db, i) for i in db.scalars(stmt.limit(300)).all()]


@router.get("/incidents/{inc_id}")
def get_incident(inc_id: int, db: Session = Depends(get_db), _u=Depends(require("view"))):
    i = db.get(m.Incident, inc_id)
    if not i:
        raise HTTPException(404)
    return incident_dict(db, i, full=True)


class TransitionIn(BaseModel):
    status: str
    note: str = ""
    outcome: str | None = None
    loss_inr: float | None = None
    protected_value_inr: float | None = None


@router.post("/incidents/{inc_id}/transition")
def transition(inc_id: int, body: TransitionIn, db: Session = Depends(get_db), user=Depends(require("incidents.manage"))):
    i = db.get(m.Incident, inc_id)
    if not i:
        raise HTTPException(404)
    if body.status not in FLOW:
        raise HTTPException(400, "Unknown status")
    if FLOW.index(body.status) < FLOW.index(i.status):
        raise HTTPException(409, "Incident workflow cannot move backwards")
    if body.status == "RESOLVED" and not body.outcome:
        raise HTTPException(400, "Outcome is required to resolve")
    with WRITE_LOCK:
        now = utcnow()
        i.status = body.status
        if body.status == "ACKNOWLEDGED" and not i.acknowledged_at:
            i.acknowledged_at = now
        if body.status == "INVESTIGATING":
            i.investigation_started_at = i.investigation_started_at or now
            i.acknowledged_at = i.acknowledged_at or now
        if body.status == "RESOLVED":
            i.resolved_at, i.outcome, i.resolution = now, body.outcome, body.note
            i.loss_inr, i.protected_value_inr = body.loss_inr, body.protected_value_inr
            a = db.get(m.Alert, i.alert_id) if i.alert_id else None
            if a and a.status in ("OPEN", "ACKNOWLEDGED"):
                a.status = "FALSE_ALARM" if body.outcome == "FALSE_ALARM" else "RESOLVED"
                a.resolved_at = now
                a.acknowledged_at = a.acknowledged_at or now
        if body.status == "REPORTED":
            i.reported_at = now
        db.add(m.InvestigationRecord(incident_id=i.id, user_id=user.id, action=body.status, note=body.note))
        audit(db, "INCIDENT_" + body.status, user, "incident", i.code, {"note": body.note, "outcome": body.outcome})
        db.commit()
    bus.publish("incident", incident_dict(db, i))
    return incident_dict(db, i, full=True)


ALLOWED_EVIDENCE = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".mp4"}


@router.post("/incidents/{inc_id}/evidence")
async def upload_evidence(inc_id: int, note: str = Form(""), lat: float | None = Form(None), lon: float | None = Form(None),
                          file: UploadFile = File(...), db: Session = Depends(get_db), user=Depends(require("incidents.manage"))):
    i = db.get(m.Incident, inc_id)
    if not i:
        raise HTTPException(404)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EVIDENCE:
        raise HTTPException(400, "Unsupported evidence type")
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "Evidence file too large (15 MB max)")
    digest = sha256_hex(data)
    path = config.UPLOAD_DIR / f"{i.code}-{digest[:16]}{ext}"
    path.write_bytes(data)
    with WRITE_LOCK:
        r = m.InvestigationRecord(incident_id=i.id, user_id=user.id, action="EVIDENCE", note=note, evidence_path=str(path),
                                  evidence_sha256=digest, lat=lat, lon=lon)
        db.add(r)
        if FLOW.index(i.status) < FLOW.index("EVIDENCE_COLLECTED"):
            i.status = "EVIDENCE_COLLECTED"
        audit(db, "EVIDENCE_UPLOADED", user, "incident", i.code, {"sha256": digest})
        db.commit()
    bus.publish("incident", incident_dict(db, i))
    return {"sha256": digest, "record_id": r.id}


@router.get("/incidents/{inc_id}/evidence/{rec_id}")
def get_evidence(inc_id: int, rec_id: int, db: Session = Depends(get_db), _u=Depends(require("view"))):
    r = db.get(m.InvestigationRecord, rec_id)
    if not r or r.incident_id != inc_id or not r.evidence_path:
        raise HTTPException(404)
    p = Path(r.evidence_path).resolve()
    if config.UPLOAD_DIR.resolve() not in p.parents:
        raise HTTPException(403)
    return FileResponse(p)


class NoteIn(BaseModel):
    note: str


@router.post("/incidents/{inc_id}/notes")
def add_note(inc_id: int, body: NoteIn, db: Session = Depends(get_db), user=Depends(require("incidents.manage"))):
    i = db.get(m.Incident, inc_id)
    if not i:
        raise HTTPException(404)
    with WRITE_LOCK:
        db.add(m.InvestigationRecord(incident_id=i.id, user_id=user.id, action="NOTE", note=body.note))
        audit(db, "INCIDENT_NOTE", user, "incident", i.code)
        db.commit()
    return incident_dict(db, i, full=True)
