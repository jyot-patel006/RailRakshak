"""Background workers: device offline detection, alert escalation, authorization expiry."""
import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import select

from . import models as m
from .alerting import notify, raise_alert
from .bus import bus
from .common import WRITE_LOCK, audit, publish, setting_int
from .db import SessionLocal, utcnow
from .pipeline import append_event, context_for_device
from .rules import AlertSpec
from .serializers import alert_dict, device_dict, event_dict

log = logging.getLogger("railrakshak.workers")


def check_offline(db):
    timeout = setting_int(db, "offline_timeout_s")
    cutoff = utcnow() - timedelta(seconds=timeout)
    devs = db.scalars(select(m.Device).where(m.Device.online.is_(True), m.Device.last_seen < cutoff)).all()
    for dev in devs:
        dev.online = False
        if dev.kind == "GATEWAY":
            gw = db.scalars(select(m.Gateway).where(m.Gateway.device_id == dev.id)).first()
            if gw:
                gw.cellular_online = False
            publish(db, "device", device_dict(dev))
            continue
        seal, _a, wagon, train = context_for_device(db, dev)
        gw = db.scalars(select(m.Gateway).where(m.Gateway.train_id == train.id)).first() if train else None
        gateway_alive = gw is not None and gw.device.online and gw.last_seen and gw.last_seen >= cutoff
        armed = seal is not None and seal.status in ("ARMED", "SUSPICIOUS")
        # Distinguish network outage (whole train silent) from a single silent seal.
        if armed and gateway_alive and train and train.status == "RUNNING":
            cls, detail = "SUSPICIOUS", "Seal silent while train gateway online — possible removal or device failure"
        else:
            cls, detail = "INFO", ("Device offline — train gateway also silent (probable network outage)"
                                   if train else "Device offline")
        loc = {"lat": dev.last_lat, "lon": dev.last_lon, "source": "LAST_KNOWN"}
        te = append_event(db, device_id=dev.id, device_uid=dev.device_uid, seal_id=seal.id if seal else None,
                          wagon_id=wagon.id if wagon else None, train_id=train.id if train else None, seq=None,
                          event_type="DEVICE_OFFLINE", classification=cls, device_ts=utcnow(), lat=dev.last_lat,
                          lon=dev.last_lon, location_source="LAST_KNOWN", via="SERVER", simulated=dev.simulated,
                          detail=detail, payload_raw="{}")
        if cls == "SUSPICIOUS":
            raise_alert(db, AlertSpec("SEAL_COMM_LOST", "MEDIUM", f"Seal {seal.serial} stopped reporting"), event=te,
                        train=train, wagon=wagon, seal=seal, device=dev, loc=loc, simulated=dev.simulated)
        publish(db, "event", event_dict(db, te))
        publish(db, "device", device_dict(dev))
        if wagon:
            publish(db, "wagon", {"wagon_id": wagon.id, "train_id": wagon.train_id})


def escalate(db):
    l1, l2 = setting_int(db, "escalation_l1_s"), setting_int(db, "escalation_l2_s")
    now = utcnow()
    open_alerts = db.scalars(select(m.Alert).where(m.Alert.status == "OPEN",
                                                   m.Alert.severity.in_(["MEDIUM", "HIGH", "CRITICAL"]))).all()
    for a in open_alerts:
        age = (now - a.created_at).total_seconds()
        target = 2 if age >= l2 else 1 if age >= l1 else 0
        for level in range(a.escalation_level + 1, target + 1):  # never skip L1 notifications
            a.escalation_level = level
            who = "Divisional Security Officer" if level == 1 else "Sr. Divisional Security Commissioner / Admin"
            role = "dso" if level == 1 else "admin"
            for u in db.scalars(select(m.User).join(m.Role).where(m.Role.name == role, m.User.active.is_(True))).all():
                notify(db, a, "SMS", u.phone or u.username, f"ESCALATION L{level}: {a.code} {a.title} unacknowledged for {int(age)}s")
                notify(db, a, "EMAIL", u.email or u.username, f"ESCALATION L{level}: {a.code} {a.title}")
            audit(db, "ALERT_ESCALATED", None, "alert", a.code, {"level": level, "to": who, "age_s": int(age)})
            publish(db, "alert_update", alert_dict(db, a))


def expire_authorizations(db):
    now = utcnow()
    for au in db.scalars(select(m.Authorization).where(m.Authorization.status == "APPROVED", m.Authorization.valid_to < now)).all():
        au.status = "EXPIRED"
        audit(db, "AUTHORIZATION_EXPIRED", None, "authorization", au.code)


class Worker(threading.Thread):
    def __init__(self, interval=5):
        super().__init__(daemon=True, name="rr-worker")
        self.interval = interval
        self.stop_flag = threading.Event()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                with SessionLocal() as db, WRITE_LOCK:
                    check_offline(db)
                    escalate(db)
                    expire_authorizations(db)
                    db.commit()
            except Exception:  # keep the worker alive
                log.exception("worker cycle failed")
            self.stop_flag.wait(self.interval)
