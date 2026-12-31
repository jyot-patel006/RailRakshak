"""RFID/NFC checkpoint verification (passive layer).

A passive tag cannot raise an alarm on its own: it only answers when a reader
energises it. The value of this layer is *independent corroboration* of the
active seal's state at known points (origin, yards, interchanges, destination).

Each read carries an SUN-style authenticated message (uid, counter, cmac) —
emulating NTAG 424 DNA behaviour — so cloned tags and replayed taps fail.

Classification per expected wagon
- VERIFIED        tag read, MAC valid, counter fresh, UID matches assignment
- SEAL_MISMATCH   a valid-looking tag with a different UID is on the wagon -> seal replaced
- AUTH_FAILED     UID matches but MAC/counter invalid -> cloned/replayed tag
- READER_FAULT    reader unhealthy OR pass read-rate too low: NOT evidence of a missing seal
- MISSED_READ     tag not read but the active seal is alive & intact over LoRa -> re-scan
- NOT_VERIFIED    tag not read, reader healthy, active seal silent -> manual verification requested
- MISSING         tag not read AND active seal silent AND seal already tampered/removed -> seal missing
"""
import uuid

from sqlalchemy import select

from . import models as m
from .alerting import raise_alert
from .bus import bus
from .common import WRITE_LOCK, audit, publish, setting_int
from .db import utcnow
from .pipeline import append_event
from .rules import AlertSpec
from .security import tag_cmac
from .serializers import event_dict


def verify_tag(db, seal, read) -> tuple[bool, str]:
    try:
        ctr = int(read.get("ctr"))
    except (TypeError, ValueError):
        return False, "missing counter"
    if tag_cmac(seal.tag_key_hex, seal.seal_uid, ctr) != str(read.get("cmac", "")).lower():
        return False, "MAC invalid (cloned or forged tag)"
    if setting_int(db, "tag_replay_check") and ctr <= (seal.tag_counter or 0):
        return False, f"counter {ctr} not fresh (last {seal.tag_counter}) — replayed tap"
    seal.tag_counter = ctr
    return True, "ok"


def seal_installed_at(db, seal):
    a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == seal.id,
                                                   m.SealAssignment.active.is_(True))).first()
    return a.installed_at if a else None


def _loc_for_station(st):
    return {"lat": st.lat, "lon": st.lon, "accuracy_m": 50, "source": "FIXED_READER", "station_id": st.id, "distance_m": 0}


def process_pass(db, reader_uid: str, train_id: int, reads: list, reader_ok: bool = True, user=None, simulated=True):
    """A train passing a fixed portal (or a handheld sweep of a rake)."""
    with WRITE_LOCK:
        reader = db.scalars(select(m.RfidReader).where(m.RfidReader.reader_uid == reader_uid)).first()
        if reader is None:
            return {"error": "unknown reader"}
        if reader.station_id is None:
            return {"error": "reader is not installed at a station (use the mobile verification endpoint)"}
        if db.get(m.Train, train_id) is None:
            return {"error": "unknown train"}
        reader.last_heartbeat = utcnow()
        st = db.get(m.Station, reader.station_id)
        train = db.get(m.Train, train_id)
        pass_id = f"PASS-{uuid.uuid4().hex[:10].upper()}"
        by_wagon = {r.get("wagon_number"): r for r in reads if r.get("wagon_number")}
        expected = []
        for w in train.wagons:
            a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.wagon_id == w.id,
                                                           m.SealAssignment.active.is_(True))).first()
            if a:
                expected.append((w, a.seal))
        read_rate = (sum(1 for w, _ in expected if (by_wagon.get(w.number) or {}).get("seal_uid")) / len(expected)) if expected else 1.0
        fault = (not reader_ok) or (len(expected) >= 4 and read_rate < 0.5)
        if fault:
            reader.status = "FAULT"
        else:
            reader.status = "OK"
        offline_window = setting_int(db, "offline_timeout_s")
        results = []
        loc = _loc_for_station(st)
        for w, seal in expected:
            r = by_wagon.get(w.number)
            dev = seal.device
            alive = dev is not None and dev.online and dev.last_seen and (utcnow() - dev.last_seen).total_seconds() < offline_window
            read_uid = r.get("seal_uid") if r else None
            auth_ok, detail = None, ""
            spec = None
            if r and read_uid:
                if read_uid != seal.seal_uid:
                    other = db.scalars(select(m.Seal).where(m.Seal.seal_uid == read_uid)).first()
                    result, auth_ok = "SEAL_MISMATCH", False
                    detail = f"Read {read_uid} ({'registered seal ' + other.serial if other else 'unregistered tag'}) instead of {seal.seal_uid}"
                    spec = AlertSpec("SEAL_REPLACED", "CRITICAL", f"Seal replacement detected on wagon {w.number} at {st.name}")
                    seal.status, seal.status_reason, seal.tamper_latched = "TAMPERED", detail[:200], True
                else:
                    auth_ok, detail = verify_tag(db, seal, r)
                    if auth_ok:
                        result = "VERIFIED"
                        seal.last_verified_at, seal.last_verified_station_id = utcnow(), st.id
                    else:
                        result = "AUTH_FAILED"
                        spec = AlertSpec("SEAL_AUTH_FAILURE", "CRITICAL", f"Seal tag authentication failed on wagon {w.number} at {st.name}")
                        seal.status, seal.status_reason, seal.tamper_latched = "TAMPERED", detail[:200], True
            elif fault and (seal.status in ("TAMPERED", "MISSING") or (dev is not None and not alive)):
                result, detail = "NOT_VERIFIED", "Reader unhealthy, but seal has independent warning signs — manual verification requested"
                spec = AlertSpec("SEAL_NOT_VERIFIED", "MEDIUM", f"Seal on wagon {w.number} not verified at {st.name}")
            elif fault:
                result, detail = "READER_FAULT", f"Reader unhealthy (seal read rate {read_rate:.0%}); not treated as missing"
            elif alive and seal.status not in ("TAMPERED", "MISSING"):
                result, detail = "MISSED_READ", "Tag not read but active seal reporting intact via gateway — re-scan advised"
            elif seal.status in ("TAMPERED", "MISSING") or (dev is not None and not alive):
                removed = db.scalars(select(m.TamperEvent.id).where(
                    m.TamperEvent.seal_id == seal.id, m.TamperEvent.event_type == "FORCED_REMOVAL",
                    m.TamperEvent.received_at >= (seal_installed_at(db, seal) or utcnow()))).first() is not None
                # A cut-but-present seal that keeps reporting is not "missing": it needs a manual look.
                if seal.status == "MISSING" or (seal.status == "TAMPERED" and (removed or not alive)):
                    result, detail = "MISSING", ("Tag not read by healthy reader after " +
                                                 ("forced removal" if removed else "tampering, and device silent"))
                    seal.status, seal.status_reason = "MISSING", f"Not detected at {st.name}"
                    spec = AlertSpec("SEAL_MISSING", "HIGH", f"Seal missing on wagon {w.number} at {st.name}")
                else:
                    result, detail = "NOT_VERIFIED", "Tag not read and active seal silent — manual verification requested"
                    spec = AlertSpec("SEAL_NOT_VERIFIED", "MEDIUM", f"Seal on wagon {w.number} not verified at {st.name}")
            else:
                result, detail = "NOT_VERIFIED", "Tag not read — manual verification requested"
                spec = AlertSpec("SEAL_NOT_VERIFIED", "MEDIUM", f"Seal on wagon {w.number} not verified at {st.name}")
            db.add(m.CheckpointScan(reader_id=reader.id, pass_id=pass_id, train_id=train.id, station_id=st.id,
                                    wagon_id=w.id, expected_seal_id=seal.id, read_seal_uid=read_uid, auth_ok=auth_ok,
                                    result=result, detail=detail[:200], user_id=user.id if user else None,
                                    simulated=simulated))
            te = append_event(db, device_id=dev.id if dev else None, device_uid=reader_uid, seal_id=seal.id,
                              wagon_id=w.id, train_id=train.id, seq=None, event_type=f"CHECKPOINT_{result}",
                              classification={"VERIFIED": "INFO", "MISSED_READ": "INFO", "READER_FAULT": "INFO",
                                              "NOT_VERIFIED": "SUSPICIOUS"}.get(result, "TAMPER"),
                              device_ts=utcnow(), lat=st.lat, lon=st.lon, accuracy_m=50, location_source="FIXED_READER",
                              nearest_station_id=st.id, station_distance_m=0, via="RFID", simulated=simulated,
                              detail=detail[:300], payload_raw=str(r or {}))
            if spec:
                raise_alert(db, spec, event=te, train=train, wagon=w, seal=seal, device=dev, loc=loc, simulated=simulated)
            publish(db, "event", event_dict(db, te))
            results.append({"wagon": w.number, "result": result, "detail": detail})
        if fault:
            raise_alert(db, AlertSpec("READER_FAULT", "LOW", f"Checkpoint reader {reader_uid} fault at {st.name}"),
                        train=train, loc=loc, simulated=simulated)
        audit(db, "CHECKPOINT_PASS", user, "train", train.number,
              {"reader": reader_uid, "pass": pass_id, "read_rate": round(read_rate, 2), "fault": fault})
        db.commit()
    bus.publish("checkpoint", {"pass_id": pass_id, "train_id": train.id, "station": st.name, "results": results})
    for w, _ in expected:
        bus.publish("wagon", {"wagon_id": w.id, "train_id": train.id})
    return {"pass_id": pass_id, "station": st.name, "reader_fault": fault, "read_rate": round(read_rate, 2), "results": results}


def manual_verification(db, wagon, observed: str, read: dict | None, user, lat=None, lon=None, note=""):
    """Officer verification from the mobile app / handheld reader."""
    with WRITE_LOCK:
        a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.wagon_id == wagon.id,
                                                       m.SealAssignment.active.is_(True))).first()
        seal = a.seal if a else None
        train = db.get(m.Train, wagon.train_id) if wagon.train_id else None
        from .pipeline import stations
        from .geo import nearest_station
        st, dist = nearest_station(stations(db), lat, lon) if lat is not None else (None, None)
        loc = {"lat": lat, "lon": lon, "accuracy_m": 20 if lat is not None else None, "source": "MOBILE_GPS" if lat is not None else None,
               "station_id": st.id if st else None, "distance_m": dist}
        result, spec, auth_ok = None, None, None
        if seal is None:
            return {"result": "NO_ASSIGNMENT", "detail": "No active seal assigned to this wagon"}
        if read and read.get("seal_uid"):
            if read["seal_uid"] != seal.seal_uid:
                result, auth_ok = "SEAL_MISMATCH", False
                spec = AlertSpec("SEAL_REPLACED", "CRITICAL", f"Officer scan: seal on wagon {wagon.number} does not match assignment")
                seal.status, seal.tamper_latched = "TAMPERED", True
            elif not read.get("cmac"):
                auth_ok = None  # UID-only read (e.g. Web NFC serial number): identity matches, not authenticated
            else:
                auth_ok, why = verify_tag(db, seal, read)
                if not auth_ok:
                    result = "AUTH_FAILED"
                    spec = AlertSpec("SEAL_AUTH_FAILURE", "CRITICAL", f"Officer scan: tag authentication failed ({why})")
                    seal.status, seal.tamper_latched = "TAMPERED", True
        if result is None:
            if observed == "ABSENT":
                result = "MANUAL_ABSENT"
                spec = AlertSpec("SEAL_MISSING", "HIGH", f"Officer confirmed seal absent on wagon {wagon.number}")
                seal.status, seal.status_reason, seal.tamper_latched = "MISSING", "Confirmed absent by officer", True
            elif observed == "DAMAGED":
                result = "MANUAL_DAMAGED"
                spec = AlertSpec("SEAL_CABLE_CUT", "HIGH", f"Officer reported damaged seal on wagon {wagon.number}")
                seal.status, seal.status_reason, seal.tamper_latched = "TAMPERED", "Damage reported by officer", True
            else:
                result = "VERIFIED" if auth_ok else "MANUAL_INTACT"
                seal.last_verified_at = utcnow()
                if st:
                    seal.last_verified_station_id = st.id
        reader = db.scalars(select(m.RfidReader).where(m.RfidReader.kind == "MOBILE_APP")).first()
        db.add(m.CheckpointScan(reader_id=reader.id if reader else None, pass_id=f"MOB-{uuid.uuid4().hex[:8].upper()}",
                                train_id=train.id if train else None, station_id=st.id if st else None, wagon_id=wagon.id,
                                expected_seal_id=seal.id, read_seal_uid=(read or {}).get("seal_uid"), auth_ok=auth_ok,
                                result=result, detail=note[:200], user_id=user.id, simulated=False))
        te = append_event(db, device_id=seal.device_id, device_uid=f"MOBILE:{user.username}", seal_id=seal.id,
                          wagon_id=wagon.id, train_id=train.id if train else None, seq=None,
                          event_type=f"OFFICER_{result}", classification="TAMPER" if spec else "INFO", device_ts=utcnow(),
                          lat=lat, lon=lon, accuracy_m=loc["accuracy_m"], location_source=loc["source"],
                          nearest_station_id=loc["station_id"], station_distance_m=dist, via="MOBILE", simulated=False,
                          detail=(note or result)[:300], payload_raw=str(read or {}))
        alert = None
        if spec:
            alert, _ = raise_alert(db, spec, event=te, train=train, wagon=wagon, seal=seal, device=seal.device, loc=loc,
                                   simulated=False)
        audit(db, "OFFICER_VERIFICATION", user, "wagon", wagon.number, {"result": result, "observed": observed})
        db.commit()
    bus.publish("event", event_dict(db, te))
    bus.publish("wagon", {"wagon_id": wagon.id, "train_id": wagon.train_id})
    return {"result": result, "auth_ok": auth_ok, "alert": alert.code if alert else None, "seal_status": seal.status}
