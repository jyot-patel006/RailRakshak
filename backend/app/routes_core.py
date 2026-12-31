from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .common import audit, setting_int, wagon_status
from .db import get_db, iso, utcnow
from .security import create_token, current_user, require, verify_password
from .serializers import (alert_dict, event_dict, station_dict, train_dict, user_dict, wagon_dict)

router = APIRouter(prefix="/api")


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    u = db.scalars(select(m.User).where(m.User.username == body.username)).first()
    if not u or not u.active or not verify_password(body.password, u.password_hash):
        audit(db, "LOGIN_FAILED", None, "user", body.username, ip=request.client.host if request.client else None)
        db.commit()
        raise HTTPException(401, "Invalid username or password")
    u.last_login = utcnow()
    audit(db, "LOGIN", u, "user", u.username, ip=request.client.host if request.client else None)
    db.commit()
    return {"token": create_token(u), "user": user_dict(u)}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return user_dict(user)


@router.get("/dashboard/summary")
def summary(db: Session = Depends(get_db), _u=Depends(require("view"))):
    trains = db.scalars(select(m.Train)).all()
    seals = db.scalars(select(m.Seal)).all()
    active_seals = [s for s in seals if s.status not in ("AVAILABLE", "RETIRED", "INSPECTION", "INACTIVE")]
    counts = {}
    for s in active_seals:
        c = wagon_status(db, s, s.device)["code"]
        counts[c] = counts.get(c, 0) + 1
    devices = db.scalars(select(m.Device).where(m.Device.kind == "SEAL_NODE", m.Device.status == "ACTIVE")).all()
    in_service_devs = [s.device for s in active_seals if s.device]
    since = utcnow() - timedelta(hours=24)
    open_alerts = db.scalars(select(m.Alert).where(m.Alert.status.in_(["OPEN", "ACKNOWLEDGED"])).order_by(m.Alert.id.desc())).all()
    by_hour = {}
    for a in db.scalars(select(m.Alert).where(m.Alert.created_at >= since)).all():
        h = a.created_at.strftime("%H:00")
        by_hour[h] = by_hour.get(h, 0) + 1
    active_wagons = sum(len(t.wagons) for t in trains if t.status in ("RUNNING", "HALTED"))
    return {
        "total_trains": len(trains), "running_trains": sum(1 for t in trains if t.status == "RUNNING"),
        "total_wagons": db.scalar(select(func.count(m.Wagon.id))), "active_wagons": active_wagons,
        "total_seals": len(seals), "seals_in_service": len(active_seals),
        "intact": counts.get("INTACT", 0) + counts.get("INSTALLED", 0), "tampered": counts.get("TAMPERED", 0),
        "suspicious": counts.get("SUSPICIOUS", 0), "missing": counts.get("MISSING", 0),
        "authorized_open": counts.get("AUTHORIZED_OPEN", 0),
        "low_battery": sum(1 for d in devices if d.battery_pct is not None and d.battery_pct < setting_int(db, "low_battery_pct")),
        "offline": sum(1 for d in in_service_devs if not d.online),
        "unauthorized_access_24h": db.scalar(select(func.count(m.Alert.id)).where(
            m.Alert.created_at >= since, m.Alert.alert_type.in_(["UNAUTHORIZED_OPENING", "UNAUTHORIZED_OPENING_OUTSIDE_STATION",
                                                                 "SEAL_CABLE_CUT", "FORCED_REMOVAL", "ENCLOSURE_TAMPER",
                                                                 "SEAL_REPLACED", "SEAL_AUTH_FAILURE"]))),
        "open_alerts": len(open_alerts), "critical_open": sum(1 for a in open_alerts if a.severity == "CRITICAL"),
        "open_incidents": db.scalar(select(func.count(m.Incident.id)).where(m.Incident.status.notin_(["RESOLVED", "REPORTED"]))),
        "alerts_by_hour": [{"hour": k, "count": v} for k, v in sorted(by_hour.items())],
        "recent_alerts": [alert_dict(db, a) for a in open_alerts[:8]],
        "status_counts": counts,
    }


@router.get("/stations")
def list_stations(db: Session = Depends(get_db), _u=Depends(require("view"))):
    return [station_dict(s) for s in db.scalars(select(m.Station).order_by(m.Station.code)).all()]


@router.get("/routes")
def list_routes(db: Session = Depends(get_db), _u=Depends(require("view"))):
    out = []
    for r in db.scalars(select(m.Route)).all():
        out.append({"id": r.id, "code": r.code, "name": r.name, "distance_km": r.distance_km,
                    "stops": [{"seq": s.seq, "km": s.km, **station_dict(s.station)} for s in r.stops]})
    return out


@router.get("/trains")
def list_trains(db: Session = Depends(get_db), _u=Depends(require("view"))):
    return [train_dict(db, t) for t in db.scalars(select(m.Train).order_by(m.Train.id)).all()]


@router.get("/trains/{train_id}")
def get_train(train_id: int, db: Session = Depends(get_db), _u=Depends(require("view"))):
    t = db.get(m.Train, train_id)
    if not t:
        raise HTTPException(404, "Train not found")
    out = train_dict(db, t)
    track = db.scalars(select(m.GpsLocation).where(m.GpsLocation.train_id == t.id).order_by(m.GpsLocation.id.desc()).limit(400)).all()
    out["track"] = [[g.lat, g.lon] for g in reversed(track) if g.lat is not None]
    return out


@router.get("/wagons")
def list_wagons(q: str = "", status: str = "", train_id: int | None = None, db: Session = Depends(get_db),
                _u=Depends(require("view"))):
    stmt = select(m.Wagon).order_by(m.Wagon.train_id, m.Wagon.position)
    if train_id:
        stmt = stmt.where(m.Wagon.train_id == train_id)
    rows = [wagon_dict(db, w) for w in db.scalars(stmt).all()]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["number"].lower() or ql in (r["cargo"] or "").lower()
                or ql in (r["train_number"] or "").lower() or (r["seal"] and ql in r["seal"]["serial"].lower())]
    if status:
        rows = [r for r in rows if r["status"]["code"] == status]
    return rows


@router.get("/wagons/{wagon_id}")
def get_wagon(wagon_id: int, db: Session = Depends(get_db), _u=Depends(require("view"))):
    w = db.get(m.Wagon, wagon_id)
    if not w:
        raise HTTPException(404, "Wagon not found")
    out = wagon_dict(db, w)
    evs = db.scalars(select(m.TamperEvent).where(m.TamperEvent.wagon_id == w.id).order_by(m.TamperEvent.id.desc()).limit(150)).all()
    out["timeline"] = [event_dict(db, e) for e in evs]
    out["alerts"] = [alert_dict(db, a) for a in db.scalars(select(m.Alert).where(m.Alert.wagon_id == w.id).order_by(m.Alert.id.desc()).limit(30)).all()]
    out["assignments"] = [{"seal_serial": a.seal.serial, "installed_at": iso(a.installed_at), "removed_at": iso(a.removed_at),
                           "removal_reason": a.removal_reason, "active": a.active, "record_signature": (a.record_signature or "")[:16]}
                          for a in db.scalars(select(m.SealAssignment).where(m.SealAssignment.wagon_id == w.id).order_by(m.SealAssignment.id.desc())).all()]
    scans = db.scalars(select(m.CheckpointScan).where(m.CheckpointScan.wagon_id == w.id).order_by(m.CheckpointScan.id.desc()).limit(20)).all()
    out["scans"] = [{"result": s.result, "detail": s.detail, "station_id": s.station_id, "created_at": iso(s.created_at)} for s in scans]
    if out["device"]:
        rd = db.scalars(select(m.SensorReading).where(m.SensorReading.device_id == out["device"]["id"]).order_by(m.SensorReading.id.desc()).limit(60)).all()
        out["battery_history"] = [{"ts": iso(r.ts), "battery_pct": r.battery_pct} for r in reversed(rd)]
    return out


@router.get("/events")
def list_events(train_id: int | None = None, limit: int = 100, classification: str = "", db: Session = Depends(get_db),
                _u=Depends(require("view"))):
    stmt = select(m.TamperEvent).order_by(m.TamperEvent.id.desc()).limit(min(limit, 500))
    if train_id:
        stmt = stmt.where(m.TamperEvent.train_id == train_id)
    if classification:
        stmt = stmt.where(m.TamperEvent.classification == classification)
    return [event_dict(db, e) for e in db.scalars(stmt).all()]


@router.get("/map")
def map_data(train_id: int | None = None, station_id: int | None = None, days: int = 30, incident_type: str = "",
             db: Session = Depends(get_db), _u=Depends(require("view"))):
    since = utcnow() - timedelta(days=days)
    q = select(m.Alert).where(m.Alert.created_at >= since, m.Alert.lat.is_not(None))
    if train_id:
        q = q.where(m.Alert.train_id == train_id)
    if station_id:
        q = q.where(m.Alert.nearest_station_id == station_id)
    if incident_type:
        q = q.where(m.Alert.alert_type == incident_type)
    alerts = db.scalars(q.order_by(m.Alert.id.desc()).limit(500)).all()
    risk = dict(db.execute(select(m.TamperEvent.nearest_station_id, func.count(m.TamperEvent.id)).where(
        m.TamperEvent.classification == "TAMPER", m.TamperEvent.device_ts >= utcnow() - timedelta(days=90))
        .group_by(m.TamperEvent.nearest_station_id)).all())
    trains = db.scalars(select(m.Train)).all()
    if train_id:
        trains = [t for t in trains if t.id == train_id]
    devices = db.scalars(select(m.Device).where(m.Device.kind == "SEAL_NODE", m.Device.online.is_(False),
                                                m.Device.last_lat.is_not(None))).all()
    return {
        "trains": [train_dict(db, t, wagons=False) | {"status_counts": train_dict(db, t)["status_counts"]} for t in trains],
        "alerts": [{"id": a.id, "code": a.code, "type": a.alert_type, "severity": a.severity, "title": a.title, "lat": a.lat,
                    "lon": a.lon, "accuracy_m": a.accuracy_m, "source": a.location_source, "status": a.status,
                    "created_at": iso(a.created_at), "simulated": a.simulated} for a in alerts],
        "risk": [{"station_id": sid, "count": n} for sid, n in risk.items() if sid and n >= 3],
        "last_known": [{"device_uid": d.device_uid, "lat": d.last_lat, "lon": d.last_lon, "at": iso(d.last_fix_at)} for d in devices],
        "checkpoints": [station_dict(s) for s in db.scalars(select(m.Station).where(m.Station.is_checkpoint.is_(True))).all()],
    }


@router.get("/checkpoints/scans")
def scans(limit: int = 100, db: Session = Depends(get_db), _u=Depends(require("view"))):
    rows = db.scalars(select(m.CheckpointScan).order_by(m.CheckpointScan.id.desc()).limit(min(limit, 500))).all()
    stn = {s.id: s.name for s in db.scalars(select(m.Station)).all()}
    wag = {w.id: w.number for w in db.scalars(select(m.Wagon)).all()}
    return [{"id": r.id, "pass_id": r.pass_id, "station": stn.get(r.station_id), "wagon": wag.get(r.wagon_id),
             "result": r.result, "detail": r.detail, "auth_ok": r.auth_ok, "created_at": iso(r.created_at),
             "simulated": r.simulated} for r in rows]
