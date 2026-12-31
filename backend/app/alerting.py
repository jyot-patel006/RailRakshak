"""Alert creation, officer assignment, notification fan-out and incident opening."""
from datetime import timedelta

from sqlalchemy import func, select

from . import models as m
from .bus import bus
from .common import get_setting, next_code, publish, setting_int
from .db import utcnow
from .rules import RECOMMENDED, SEVERITY_RANK
from .serializers import alert_dict


def pick_officer(db, station):
    q = select(m.SecurityOfficer).where(m.SecurityOfficer.on_duty.is_(True))
    officers = db.scalars(q).all()
    if not officers:
        return None
    if station is not None:
        local = [o for o in officers if o.division == station.division]
        officers = local or officers
    load = dict(db.execute(select(m.Alert.assigned_officer_id, func.count(m.Alert.id))
                           .where(m.Alert.status.in_(["OPEN", "ACKNOWLEDGED"])).group_by(m.Alert.assigned_officer_id)).all())
    return min(officers, key=lambda o: (load.get(o.id, 0), o.id))


def notify(db, alert, channel, recipient, message):
    n = m.Notification(alert_id=alert.id, channel=channel, recipient=recipient, message=message,
                       status="SIMULATED" if channel in ("SMS", "EMAIL", "PUSH") and get_setting(db, "live_sms_gateway") != "1" else "DELIVERED")
    db.add(n)
    return n


def high_risk(db, station_id) -> bool:
    if not station_id:
        return False
    since = utcnow() - timedelta(days=30)
    n = db.scalar(select(func.count(m.TamperEvent.id)).where(
        m.TamperEvent.nearest_station_id == station_id, m.TamperEvent.classification == "TAMPER",
        m.TamperEvent.device_ts >= since))
    return (n or 0) >= 3


def raise_alert(db, spec, *, event=None, train=None, wagon=None, seal=None, device=None, loc=None, simulated=True):
    """Create (or de-duplicate into) an alert. Caller commits."""
    loc = loc or {}
    window = setting_int(db, "alert_dedupe_window_s")
    if seal is not None or device is not None:
        q = select(m.Alert).where(m.Alert.alert_type == spec.alert_type, m.Alert.status.in_(["OPEN", "ACKNOWLEDGED"]),
                                  m.Alert.created_at >= utcnow() - timedelta(seconds=window))
        q = q.where(m.Alert.seal_id == seal.id) if seal is not None else q.where(m.Alert.device_id == device.id)
        existing = db.scalars(q).first()
        if existing:
            existing.occurrences += 1
            db.flush()
            publish(db, "alert_update", alert_dict(db, existing))
            return existing, False

    station = db.get(m.Station, loc.get("station_id")) if loc.get("station_id") else None
    risky = high_risk(db, station.id if station else None)
    severity = spec.severity
    if risky and SEVERITY_RANK[severity] < SEVERITY_RANK["CRITICAL"] and SEVERITY_RANK[severity] >= 2:
        severity = {2: "HIGH", 3: "CRITICAL"}[SEVERITY_RANK[severity]]
    officer = pick_officer(db, station) if SEVERITY_RANK[severity] >= 2 else None
    rec = RECOMMENDED.get(spec.alert_type, "Verify and respond as per divisional SOP.")
    if risky:
        rec += " NOTE: repeated tampering recorded near this location in the last 30 days (high-risk zone)."
    a = m.Alert(code=next_code(db, m.Alert, "ALT"), event_id=event.id if event else None,
                train_id=train.id if train else None, wagon_id=wagon.id if wagon else None,
                seal_id=seal.id if seal else None, device_id=device.id if device else None,
                alert_type=spec.alert_type, title=spec.title, severity=severity,
                lat=loc.get("lat"), lon=loc.get("lon"), accuracy_m=loc.get("accuracy_m"),
                location_source=loc.get("source"), nearest_station_id=station.id if station else None,
                station_distance_m=loc.get("distance_m"), assigned_officer_id=officer.id if officer else None,
                recommended_response=rec, high_risk_zone=risky, simulated=simulated, created_at=utcnow())
    db.add(a)
    db.flush()

    loc_txt = f"{a.lat:.5f},{a.lon:.5f} (±{a.accuracy_m or 0:.0f} m, {a.location_source})" if a.lat is not None else "location unavailable"
    msg = (f"[RailRakshak {severity}] {spec.title}. Train {train.number if train else '-'} "
           f"Wagon {wagon.number if wagon else '-'} Seal {seal.serial if seal else '-'} at {loc_txt}. Alert {a.code}")
    notify(db, a, "WEB", "control-room", msg)
    if get_setting(db, "notify_tablet") == "1" and SEVERITY_RANK[severity] >= 3:
        notify(db, a, "TABLET", f"divisional-control-{station.division if station else 'HQ'}", msg)
    if officer is not None:
        if get_setting(db, "notify_sms") == "1":
            notify(db, a, "SMS", officer.phone or officer.user.phone or "officer", msg)
        if get_setting(db, "notify_email") == "1" and officer.user.email:
            notify(db, a, "EMAIL", officer.user.email, msg)
        notify(db, a, "PUSH", f"rpf-app:{officer.user.username}", msg)
    if train is not None and train.guard_user_id and get_setting(db, "notify_guard") == "1" and SEVERITY_RANK[severity] >= 2:
        notify(db, a, "GUARD", f"guard-unit:{train.number}", msg)

    if SEVERITY_RANK[severity] >= 3:
        inc = m.Incident(code=next_code(db, m.Incident, "INC"), alert_id=a.id, title=spec.title, severity=severity,
                         status="ASSIGNED" if officer else "ALERTED", train_id=a.train_id, wagon_id=a.wagon_id,
                         seal_id=a.seal_id, station_id=a.nearest_station_id, assigned_officer_id=a.assigned_officer_id,
                         simulated=simulated, created_at=utcnow())
        db.add(inc)
        db.flush()
        db.add(m.InvestigationRecord(incident_id=inc.id, action="DETECTED", note=f"Auto-opened from alert {a.code}"))
    db.flush()
    publish(db, "alert", alert_dict(db, a))
    return a, True
