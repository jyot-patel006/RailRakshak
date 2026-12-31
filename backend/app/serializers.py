from sqlalchemy import select

from . import models as m
from .db import iso


def _station(db, sid):
    if not sid:
        return None
    s = db.get(m.Station, sid)
    return {"id": s.id, "code": s.code, "name": s.name, "name_hi": s.name_hi} if s else None


def station_dict(s):
    return {"id": s.id, "code": s.code, "name": s.name, "name_hi": s.name_hi, "lat": s.lat, "lon": s.lon,
            "geofence_m": s.geofence_m, "division": s.division, "zone": s.zone, "is_checkpoint": s.is_checkpoint,
            "is_yard": s.is_yard}


def active_assignment(db, wagon_id):
    return db.scalars(select(m.SealAssignment).where(m.SealAssignment.wagon_id == wagon_id,
                                                      m.SealAssignment.active.is_(True))).first()


def device_dict(d):
    if d is None:
        return None
    return {"id": d.id, "device_uid": d.device_uid, "kind": d.kind, "hw_version": d.hw_version,
            "firmware_version": d.firmware_version, "status": d.status, "battery_pct": d.battery_pct,
            "battery_mv": d.battery_mv, "temp_c": d.temp_c, "rssi": d.rssi, "online": d.online,
            "last_seen": iso(d.last_seen), "last_seq": d.last_seq, "last_lat": d.last_lat, "last_lon": d.last_lon,
            "last_fix_at": iso(d.last_fix_at), "gps_accuracy_m": d.gps_accuracy_m, "simulated": d.simulated}


def seal_dict(db, s, with_wagon=True):
    from .common import wagon_status
    out = {"id": s.id, "serial": s.serial, "seal_uid": s.seal_uid, "status": s.status, "status_reason": s.status_reason,
           "tamper_latched": s.tamper_latched, "reuse_count": s.reuse_count, "max_reuse_cycles": s.max_reuse_cycles,
           "last_verified_at": iso(s.last_verified_at), "last_verified_station": _station(db, s.last_verified_station_id),
           "registered_at": iso(s.registered_at), "device": device_dict(s.device), "wagon": None}
    if with_wagon:
        a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == s.id,
                                                       m.SealAssignment.active.is_(True))).first()
        if a:
            w = db.get(m.Wagon, a.wagon_id)
            out["wagon"] = {"id": w.id, "number": w.number, "train_id": w.train_id}
            out["installed_at"] = iso(a.installed_at)
    out["display"] = wagon_status(db, s, s.device)
    return out


def wagon_dict(db, w, train=None):
    from .common import wagon_status
    a = active_assignment(db, w.id)
    seal = a.seal if a else None
    dev = seal.device if seal else None
    train = train or (db.get(m.Train, w.train_id) if w.train_id else None)
    return {"id": w.id, "number": w.number, "wagon_type": w.wagon_type, "position": w.position, "cargo": w.cargo,
            "consignor": w.consignor, "train_id": w.train_id, "train_number": train.number if train else None,
            "origin": _station(db, w.origin_station_id), "destination": _station(db, w.dest_station_id),
            "seal": {"id": seal.id, "serial": seal.serial, "seal_uid": seal.seal_uid, "status": seal.status,
                     "last_verified_at": iso(seal.last_verified_at),
                     "last_verified_station": _station(db, seal.last_verified_station_id)} if seal else None,
            "device": device_dict(dev), "status": wagon_status(db, seal, dev),
            "installed_at": iso(a.installed_at) if a else None}


def train_dict(db, t, wagons=True):
    gw = db.scalars(select(m.Gateway).where(m.Gateway.train_id == t.id)).first()
    out = {"id": t.id, "number": t.number, "name": t.name, "status": t.status,
           "route": {"id": t.route.id, "code": t.route.code, "name": t.route.name, "distance_km": t.route.distance_km} if t.route else None,
           "progress_km": round(t.progress_km or 0, 2), "lat": t.lat, "lon": t.lon, "speed_kmh": round(t.speed_kmh or 0, 1),
           "position_source": t.position_source, "position_at": iso(t.position_at),
           "last_station": _station(db, t.last_station_id), "next_station": _station(db, t.next_station_id),
           "origin": _station(db, t.origin_station_id), "destination": _station(db, t.dest_station_id),
           "started_at": iso(t.started_at), "completed_at": iso(t.completed_at), "simulated": t.simulated,
           "gateway": {"uid": gw.gateway_uid, "cellular_online": gw.cellular_online, "gps_fix": gw.gps_fix,
                       "last_seen": iso(gw.last_seen), "online": gw.device.online} if gw else None}
    if wagons:
        out["wagons"] = [wagon_dict(db, w, t) for w in t.wagons]
        counts = {}
        for w in out["wagons"]:
            counts[w["status"]["code"]] = counts.get(w["status"]["code"], 0) + 1
        out["status_counts"] = counts
    return out


def event_dict(db, e):
    return {"id": e.id, "device_uid": e.device_uid, "seq": e.seq, "event_type": e.event_type,
            "classification": e.classification, "device_ts": iso(e.device_ts), "received_at": iso(e.received_at),
            "lat": e.lat, "lon": e.lon, "accuracy_m": e.accuracy_m, "location_source": e.location_source,
            "nearest_station": _station(db, e.nearest_station_id), "station_distance_m": e.station_distance_m,
            "via": e.via, "buffered": e.buffered, "simulated": e.simulated, "signature_valid": e.signature_valid,
            "detail": e.detail, "train_id": e.train_id, "wagon_id": e.wagon_id, "seal_id": e.seal_id,
            "hash": e.hash[:16]}


def officer_dict(o):
    if o is None:
        return None
    return {"id": o.id, "badge_no": o.badge_no, "rank": o.rank, "division": o.division, "on_duty": o.on_duty,
            "name": o.user.full_name, "username": o.user.username, "phone": o.phone}


def alert_dict(db, a):
    t = db.get(m.Train, a.train_id) if a.train_id else None
    w = db.get(m.Wagon, a.wagon_id) if a.wagon_id else None
    s = db.get(m.Seal, a.seal_id) if a.seal_id else None
    o = db.get(m.SecurityOfficer, a.assigned_officer_id) if a.assigned_officer_id else None
    inc = db.scalars(select(m.Incident).where(m.Incident.alert_id == a.id)).first()
    return {"id": a.id, "code": a.code, "alert_type": a.alert_type, "title": a.title, "severity": a.severity,
            "status": a.status, "train_number": t.number if t else None, "train_id": a.train_id,
            "wagon_number": w.number if w else None, "wagon_id": a.wagon_id,
            "seal_serial": s.serial if s else None, "seal_id": a.seal_id,
            "lat": a.lat, "lon": a.lon, "accuracy_m": a.accuracy_m, "location_source": a.location_source,
            "nearest_station": _station(db, a.nearest_station_id), "station_distance_m": a.station_distance_m,
            "assigned_officer": officer_dict(o), "recommended_response": a.recommended_response,
            "escalation_level": a.escalation_level, "occurrences": a.occurrences, "high_risk_zone": a.high_risk_zone,
            "created_at": iso(a.created_at), "acknowledged_at": iso(a.acknowledged_at), "resolved_at": iso(a.resolved_at),
            "simulated": a.simulated, "incident": {"id": inc.id, "code": inc.code, "status": inc.status} if inc else None}


def incident_dict(db, i, full=False):
    a = db.get(m.Alert, i.alert_id) if i.alert_id else None
    o = db.get(m.SecurityOfficer, i.assigned_officer_id) if i.assigned_officer_id else None
    t = db.get(m.Train, i.train_id) if i.train_id else None
    w = db.get(m.Wagon, i.wagon_id) if i.wagon_id else None
    out = {"id": i.id, "code": i.code, "title": i.title, "severity": i.severity, "status": i.status,
           "train_number": t.number if t else None, "wagon_number": w.number if w else None,
           "station": _station(db, i.station_id), "assigned_officer": officer_dict(o),
           "alert": {"id": a.id, "code": a.code, "alert_type": a.alert_type, "lat": a.lat, "lon": a.lon} if a else None,
           "created_at": iso(i.created_at), "acknowledged_at": iso(i.acknowledged_at),
           "investigation_started_at": iso(i.investigation_started_at), "resolved_at": iso(i.resolved_at),
           "reported_at": iso(i.reported_at), "resolution": i.resolution, "outcome": i.outcome,
           "loss_inr": i.loss_inr, "protected_value_inr": i.protected_value_inr, "simulated": i.simulated}
    if full:
        recs = db.scalars(select(m.InvestigationRecord).where(m.InvestigationRecord.incident_id == i.id)
                          .order_by(m.InvestigationRecord.id)).all()
        users = {u.id: u.full_name for u in db.scalars(select(m.User)).all()}
        out["records"] = [{"id": r.id, "action": r.action, "note": r.note, "user": users.get(r.user_id, "system"),
                           "evidence": f"/api/incidents/{i.id}/evidence/{r.id}" if r.evidence_path else None,
                           "evidence_sha256": r.evidence_sha256, "lat": r.lat, "lon": r.lon,
                           "created_at": iso(r.created_at)} for r in recs]
    return out


def user_dict(u):
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "email": u.email, "phone": u.phone,
            "role": u.role.name, "role_label": u.role.label, "permissions": u.role.permissions,
            "division": u.division, "active": u.active, "language": u.language,
            "created_at": iso(u.created_at), "last_login": iso(u.last_login)}
