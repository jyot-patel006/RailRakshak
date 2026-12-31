"""Single event-processing pipeline shared by real hardware (HTTP/MQTT) and the simulator.

Envelope format (identical for every transport):

    {
      "payload": "<exact JSON text produced and signed by the device>",
      "sig":     "<hex HMAC-SHA256(device_key, payload)>",
      "gw":      {"gateway_uid", "lat", "lon", "fix", "acc_m", "ts"}   # optional, added by train gateway
    }

The device signs the exact payload bytes, so no canonicalisation mismatch can
occur between C++ firmware and Python. The gateway annotation is outside the
signature: it is the gateway's attestation of where it was when it relayed.
"""
import hmac
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from . import models as m
from .alerting import raise_alert
from .bus import bus
from .common import WRITE_LOCK, audit, event_material, hold_chain_lock, setting_int
from .db import iso, utcnow
from .geo import nearest_station, point_on_route
from .rules import AlertSpec, evaluate
from .security import auth_message, chain_hash, hmac_hex, sha256_hex, verify_hmac
from .serializers import active_assignment, device_dict, event_dict, train_dict

_stations_cache = {"rows": None}


def stations(db):
    if _stations_cache["rows"] is None:
        _stations_cache["rows"] = db.scalars(select(m.Station)).all()
    return _stations_cache["rows"]


def parse_ts(v):
    if not v:
        return None
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v, timezone.utc).replace(tzinfo=None)
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


COMPACT_TYPES = {"HB": "HEARTBEAT", "CC": "CABLE_CUT", "DO": "DOOR_OPEN", "DC": "DOOR_CLOSED", "EO": "ENCLOSURE_OPEN",
                 "FR": "FORCED_REMOVAL", "VA": "VIBRATION_ANOMALY", "LB": "LOW_BATTERY", "BT": "BOOT", "AR": "ARMED",
                 "AU": "AUTH_UNLOCK", "SI": "SEAL_INSTALLED"}


def expand_compact(ev: dict) -> dict:
    """Expand the compact LoRa payload used by the seal firmware (keeps frames < 255 bytes).

    {"d":id,"s":seq,"t":epoch,"e":"CC","b":pct,"m":mV,"f":flags,"x":{...}}
    flags bit0 = cable open, bit1 = door open, bit2 = enclosure open, bit3 = tamper latched.
    Full-key payloads (simulator, HTTP devices) pass through unchanged.
    """
    if "d" not in ev or "device_id" in ev:
        return ev
    f = int(ev.get("f", 0))
    out = {"device_id": ev["d"], "seq": ev.get("s"), "ts": ev.get("t"), "type": COMPACT_TYPES.get(ev.get("e"), ev.get("e")),
           "battery_pct": ev.get("b"), "battery_mv": ev.get("m"), "cable_ok": not f & 1, "door_closed": not f & 2,
           "enclosure_closed": not f & 4, "tamper_latched": bool(f & 8), "gps_fix": False}
    x = ev.get("x") or {}
    if "v" in x:  # vibration features [rms_g, peak_g, dom_freq_hz, duration_s]
        r, p, fr, d = x["v"]
        out["features"] = {"rms_g": r, "peak_g": p, "dom_freq_hz": fr, "duration_s": d}
    for k_short, k_long in (("ac", "auth_code"), ("at", "auth_token"), ("rr", "reset_reason"), ("sg", "shock_g"), ("fw", "fw")):
        if k_short in x:
            out[k_long] = x[k_short]
    return out


def append_event(db, **f) -> m.TamperEvent:
    """Append one event to the hash chain. Must be called while holding WRITE_LOCK."""
    hold_chain_lock(db)
    prev = db.scalar(select(m.TamperEvent.hash).order_by(m.TamperEvent.id.desc()).limit(1)) or "GENESIS"
    f.setdefault("signature_valid", True)  # column defaults apply only at INSERT; hash needs final values
    f.setdefault("buffered", False)
    f.setdefault("simulated", True)
    ev = m.TamperEvent(prev_hash=prev, received_at=f.pop("received_at", None) or utcnow(), **f)
    ev.hash = chain_hash(prev, event_material(ev))
    db.add(ev)
    db.flush()
    return ev


def context_for_device(db, dev):
    seal = db.scalars(select(m.Seal).where(m.Seal.device_id == dev.id)).first()
    assignment = wagon = train = None
    if seal:
        assignment = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == seal.id,
                                                                m.SealAssignment.active.is_(True))).first()
        if assignment:
            wagon = db.get(m.Wagon, assignment.wagon_id)
            train = db.get(m.Train, wagon.train_id) if wagon and wagon.train_id else None
    return seal, assignment, wagon, train


def resolve_location(db, dev, ev, gw, train, wagon, buffered, now):
    """Location priority: device GPS > gateway annotation > fresh train position > last known."""
    loc = {}
    if ev.get("gps_fix") and ev.get("lat") is not None:
        loc = {"lat": ev["lat"], "lon": ev["lon"], "accuracy_m": ev.get("acc_m") or round((ev.get("hdop") or 1.2) * 5, 1),
               "source": "GPS"}
    elif gw and gw.get("fix") and gw.get("lat") is not None:
        spread = 20 * (wagon.position or 1) if wagon else 50  # wagon offset from loco-mounted gateway
        loc = {"lat": gw["lat"], "lon": gw["lon"], "accuracy_m": round((gw.get("acc_m") or 8) + spread, 1),
               "source": "GATEWAY_GPS"}
    elif (not buffered and train is not None and train.lat is not None and train.position_at
          and (now - train.position_at).total_seconds() < 120 and train.position_source in ("GPS", "GATEWAY_GPS")):
        loc = {"lat": train.lat, "lon": train.lon, "accuracy_m": 750.0, "source": "GATEWAY_GPS"}
    elif dev.last_lat is not None:
        age = int((now - dev.last_fix_at).total_seconds()) if dev.last_fix_at else None
        loc = {"lat": dev.last_lat, "lon": dev.last_lon, "accuracy_m": None, "source": "LAST_KNOWN", "age_s": age}
    elif train is not None and train.lat is not None:
        loc = {"lat": train.lat, "lon": train.lon, "accuracy_m": None, "source": "LAST_KNOWN"}
    if loc.get("lat") is not None:
        st, dist = nearest_station(stations(db), loc["lat"], loc["lon"])
        loc["station_id"], loc["distance_m"] = (st.id if st else None), dist
        loc["in_station"] = bool(st and dist is not None and dist <= st.geofence_m)
        loc["station_name"] = st.name if st else None
        if loc["source"] in ("GPS", "GATEWAY_GPS"):
            dev.last_lat, dev.last_lon, dev.last_fix_at, dev.gps_accuracy_m = loc["lat"], loc["lon"], now, loc["accuracy_m"]
    return loc


def ingest(db, envelope: dict, via: str = "HTTP") -> dict:
    with WRITE_LOCK:
        try:
            result = _ingest(db, envelope, via)
            db.commit()
        except Exception:
            db.rollback()
            raise
    for kind, data in result.pop("_publish", []):
        bus.publish(kind, data)
    return result


def ingest_batch(db, envelopes: list, source_uid: str, via: str = "HTTP", simulated=False) -> dict:
    rec = m.OfflineSyncRecord(source_uid=source_uid, started_at=utcnow(), received=len(envelopes), simulated=simulated)
    results = []
    for env in envelopes:
        r = ingest(db, env, via=via)
        results.append(r)
        ts = parse_ts(r.get("device_ts"))
        if ts:
            rec.oldest_event_ts = min(filter(None, [rec.oldest_event_ts, ts]))
            rec.newest_event_ts = max(filter(None, [rec.newest_event_ts, ts]))
    rec.accepted = sum(1 for r in results if r["status"] == "accepted")
    rec.duplicates = sum(1 for r in results if r["status"] == "duplicate")
    rec.rejected = len(results) - rec.accepted - rec.duplicates
    rec.completed_at = utcnow()
    with WRITE_LOCK:
        db.add(rec)
        audit(db, "OFFLINE_SYNC", entity="sync", entity_id=source_uid,
              details={"received": rec.received, "accepted": rec.accepted, "duplicates": rec.duplicates,
                       "rejected": rec.rejected})
        db.commit()
    summary = {"source": source_uid, "received": rec.received, "accepted": rec.accepted,
               "duplicates": rec.duplicates, "rejected": rec.rejected, "oldest": iso(rec.oldest_event_ts),
               "newest": iso(rec.newest_event_ts)}
    bus.publish("sync", summary)
    return {"summary": summary, "results": results}


def _ingest(db, envelope, via):
    pub = []
    now = utcnow()
    raw, sig, gw = envelope.get("payload"), envelope.get("sig", ""), envelope.get("gw") or {}
    if not isinstance(raw, str):
        return {"status": "rejected", "reason": "payload must be the signed JSON text"}
    try:
        ev = json.loads(raw)
    except json.JSONDecodeError:
        return {"status": "rejected", "reason": "malformed payload"}
    if not isinstance(ev, dict):
        return {"status": "rejected", "reason": "payload must be a JSON object"}
    ev = expand_compact(ev)  # signature is still checked over the original bytes in `raw`
    uid = ev.get("device_id")
    dev = db.scalars(select(m.Device).where(m.Device.device_uid == uid)).first()
    if dev is None:
        audit(db, "INGEST_REJECTED", entity="device", entity_id=uid, details={"reason": "unknown device"})
        return {"status": "rejected", "reason": "unknown device"}
    if dev.status in ("RETIRED", "INACTIVE"):
        return {"status": "rejected", "reason": f"device {dev.status.lower()}"}
    seal, assignment, wagon, train = context_for_device(db, dev)
    etype = str(ev.get("type", "UNKNOWN")).upper()
    dts = parse_ts(ev.get("ts")) or now
    buffered = bool(ev.get("buffered") or envelope.get("buffered"))  # envelope flag set by gateway on delayed delivery
    simulated = bool(ev.get("simulated", dev.simulated))

    # 1. Authenticity ------------------------------------------------------
    if not verify_hmac(dev.secret_hex, raw, sig):
        # Rate-limit: a flood of forged frames must not grow the append-only chain without bound.
        recent = db.scalars(select(m.TamperEvent).where(
            m.TamperEvent.device_id == dev.id, m.TamperEvent.event_type == "AUTH_FAILURE",
            m.TamperEvent.received_at >= now - timedelta(seconds=60))).first()
        if recent is not None:
            a = db.scalars(select(m.Alert).where(m.Alert.event_id == recent.id)).first()
            if a:
                a.occurrences += 1
            return {"status": "flagged", "reason": "bad signature (repeat within 60 s, counted on existing alert)"}
        if seal is not None and seal.status in ("ARMED", "INSTALLED", "AUTHORIZED_OPEN"):
            seal.status, seal.status_reason = "SUSPICIOUS", "Message with invalid signature received for this seal"
        loc = resolve_location(db, dev, {}, gw, train, wagon, buffered, now)
        te = append_event(db, device_id=dev.id, device_uid=uid, seal_id=seal.id if seal else None,
                          wagon_id=wagon.id if wagon else None, train_id=train.id if train else None, seq=None,
                          event_type="AUTH_FAILURE", classification="TAMPER", device_ts=now, lat=loc.get("lat"),
                          lon=loc.get("lon"), accuracy_m=loc.get("accuracy_m"), location_source=loc.get("source"),
                          nearest_station_id=loc.get("station_id"), station_distance_m=loc.get("distance_m"),
                          via=via, buffered=buffered, simulated=simulated, signature_valid=False,
                          detail=f"Signature verification failed for claimed {etype}", payload_raw=raw[:2000])
        a, _ = raise_alert(db, AlertSpec("SEAL_AUTH_FAILURE", "CRITICAL", "Seal message failed authentication (possible counterfeit/replaced seal)"),
                           event=te, train=train, wagon=wagon, seal=seal, device=dev, loc=loc, simulated=simulated)
        pub.append(("event", event_dict(db, te)))
        return {"status": "flagged", "reason": "bad signature", "alert": a.code, "_publish": pub}

    # 2. Replay / duplicate protection ------------------------------------
    try:
        seq = int(ev.get("seq"))
    except (TypeError, ValueError):
        return {"status": "rejected", "reason": "missing seq"}
    if db.scalars(select(m.IngestLedger.id).where(m.IngestLedger.device_id == dev.id, m.IngestLedger.seq == seq)).first():
        return {"status": "duplicate", "seq": seq, "device_ts": iso(dts)}
    if seq <= (dev.last_seq if dev.last_seq is not None else -1) and not buffered:
        audit(db, "REPLAY_SUSPECTED", entity="device", entity_id=uid, details={"seq": seq, "last_seq": dev.last_seq})
        return {"status": "rejected", "reason": "stale sequence (possible replay)", "seq": seq}
    if not buffered and abs((now - dts).total_seconds()) > 900:
        audit(db, "CLOCK_SKEW", entity="device", entity_id=uid, details={"device_ts": iso(dts)})
    db.add(m.IngestLedger(device_id=dev.id, seq=seq, received_at=now, payload_sha256=sha256_hex(raw)))

    # 3. Device health ----------------------------------------------------
    was_online = dev.online
    dev.last_seen = now
    dev.online = True
    dev.last_seq = max(seq, dev.last_seq if dev.last_seq is not None else -1)
    for k_ev, k_dev in (("battery_pct", "battery_pct"), ("battery_mv", "battery_mv"), ("temp_c", "temp_c"), ("rssi", "rssi")):
        if ev.get(k_ev) is not None:
            setattr(dev, k_dev, ev[k_ev])
    if ev.get("fw"):
        dev.firmware_version = ev["fw"]

    # 4. Gateway messages update train position -------------------------
    if dev.kind == "GATEWAY":
        gwrow = db.scalars(select(m.Gateway).where(m.Gateway.device_id == dev.id)).first()
        t = db.get(m.Train, gwrow.train_id) if gwrow and gwrow.train_id else None
        fix = bool(ev.get("gps_fix")) and ev.get("lat") is not None
        if gwrow:
            gwrow.last_seen, gwrow.gps_fix = now, fix
            gwrow.cellular_online = not buffered
            if fix:
                gwrow.lat, gwrow.lon, gwrow.accuracy_m = ev["lat"], ev["lon"], ev.get("acc_m", 8)
        if t is not None and (t.position_at is None or dts >= t.position_at):
            if fix:
                t.lat, t.lon, t.position_source = ev["lat"], ev["lon"], "GPS"
                dev.last_lat, dev.last_lon, dev.last_fix_at = ev["lat"], ev["lon"], now
            else:
                t.position_source = "LAST_KNOWN"
            t.position_at = dts
            t.speed_kmh = float(ev.get("speed_kmh") or 0)
            if ev.get("progress_km") is not None:
                t.progress_km = ev["progress_km"]
                if t.route:
                    _lat, _lon, a_stop, b_stop = point_on_route(t.route.stops, t.progress_km)
                    t.last_station_id = a_stop.station_id if a_stop else t.last_station_id
                    t.next_station_id = b_stop.station_id if b_stop else None
            db.add(m.GpsLocation(device_id=dev.id, train_id=t.id, ts=dts, lat=ev.get("lat") if fix else t.lat,
                                 lon=ev.get("lon") if fix else t.lon, fix=fix, accuracy_m=ev.get("acc_m") if fix else None,
                                 speed_kmh=t.speed_kmh, source="GPS" if fix else "LAST_KNOWN", simulated=simulated))
            _check_stoppage(db, t, dev, ev, dts, simulated, pub)
            pub.append(("train", train_dict(db, t, wagons=False)))
        if etype not in ("HEARTBEAT", "POSITION"):
            te = append_event(db, device_id=dev.id, device_uid=uid, train_id=t.id if t else None, seq=seq,
                              event_type=etype, classification="INFO", device_ts=dts, lat=ev.get("lat"), lon=ev.get("lon"),
                              location_source="GPS" if fix else "LAST_KNOWN", via=via, buffered=buffered,
                              simulated=simulated, detail=ev.get("detail") or f"Gateway {etype}", payload_raw=raw)
            pub.append(("event", event_dict(db, te)))
        pub.append(("device", device_dict(dev)))
        return {"status": "accepted", "seq": seq, "device_ts": iso(dts), "_publish": pub}

    # 5. Seal node --------------------------------------------------------
    loc = resolve_location(db, dev, ev, gw, train, wagon, buffered, now)
    if not was_online and not buffered and dev.last_seen:
        pub.append(("device", device_dict(dev)))

    if etype == "HEARTBEAT":
        db.add(m.SensorReading(device_id=dev.id, seq=seq, ts=dts, received_at=now, battery_pct=ev.get("battery_pct"),
                               battery_mv=ev.get("battery_mv"), temp_c=ev.get("temp_c"), rssi=ev.get("rssi"),
                               cable_ok=ev.get("cable_ok"), door_closed=ev.get("door_closed"),
                               enclosure_closed=ev.get("enclosure_closed"), vib_rms_g=ev.get("vib_rms_g"),
                               buffered=buffered, simulated=simulated))
        low = setting_int(db, "low_battery_pct")
        bp = ev.get("battery_pct")
        if bp is not None and bp < low and not dev.low_battery_flag:
            dev.low_battery_flag = True
            te = append_event(db, device_id=dev.id, device_uid=uid, seal_id=seal.id if seal else None,
                              wagon_id=wagon.id if wagon else None, train_id=train.id if train else None, seq=None,
                              event_type="LOW_BATTERY", classification="INFO", device_ts=dts, lat=loc.get("lat"),
                              lon=loc.get("lon"), accuracy_m=loc.get("accuracy_m"), location_source=loc.get("source"),
                              nearest_station_id=loc.get("station_id"), station_distance_m=loc.get("distance_m"),
                              via="SERVER", buffered=buffered, simulated=simulated,
                              detail=f"Battery {bp}% below {low}% threshold", payload_raw=raw)
            raise_alert(db, AlertSpec("LOW_BATTERY", "LOW", f"Seal battery low ({bp}%)"), event=te, train=train,
                        wagon=wagon, seal=seal, device=dev, loc=loc, simulated=simulated)
            pub.append(("event", event_dict(db, te)))
        elif bp is not None and bp >= low + 5:
            dev.low_battery_flag = False
        pub.append(("device", device_dict(dev)))
        if wagon:
            pub.append(("wagon", {"wagon_id": wagon.id, "train_id": wagon.train_id}))
        return {"status": "accepted", "seq": seq, "device_ts": iso(dts), "_publish": pub}

    # Authorization check for unlocks
    auth_ok = False
    auth = None
    if etype == "AUTH_UNLOCK":
        auth = db.scalars(select(m.Authorization).where(m.Authorization.code == ev.get("auth_code"))).first()
        if auth and seal and auth.seal_id == seal.id and auth.status == "APPROVED" and auth.valid_to and auth.valid_to >= dts:
            expected = hmac_hex(dev.secret_hex, auth_message(auth.code, seal.seal_uid, auth.valid_to))
            auth_ok = hmac.compare_digest(expected, str(ev.get("auth_token") or ""))
            if auth_ok and auth.station_id and loc.get("station_id") and loc["station_id"] != auth.station_id:
                auth_ok = False  # authorized for a different station

    if etype == "LOW_BATTERY" and dev.low_battery_flag:
        decision = evaluate("INFO_LOW_BATTERY_REPEAT", ev, seal, 0, False, None, False, 5)
        decision.alert = None
    else:
        speed = gw.get("speed_kmh") if gw.get("speed_kmh") is not None else (train.speed_kmh if train else ev.get("speed_kmh"))
        decision = evaluate(etype, ev, seal, speed, loc.get("in_station", False), loc.get("station_name"), auth_ok,
                            setting_int(db, "stationary_speed_kmh"))
    if etype == "LOW_BATTERY":
        dev.low_battery_flag = True
    te = append_event(db, device_id=dev.id, device_uid=uid, seal_id=seal.id if seal else None,
                      wagon_id=wagon.id if wagon else None, train_id=train.id if train else None, seq=seq,
                      event_type=etype, classification=decision.classification, device_ts=dts, lat=loc.get("lat"),
                      lon=loc.get("lon"), accuracy_m=loc.get("accuracy_m"), location_source=loc.get("source"),
                      nearest_station_id=loc.get("station_id"), station_distance_m=loc.get("distance_m"),
                      via=via, buffered=buffered, simulated=simulated, detail=decision.detail[:300], payload_raw=raw)
    if seal is not None and decision.seal_status and seal.status not in ("RETIRED", "INSPECTION"):
        # Tampered/missing states are sticky: only an inspection can clear them
        if not (seal.status in ("TAMPERED", "MISSING") and decision.seal_status in ("ARMED", "SUSPICIOUS", "INSTALLED")):
            seal.status = decision.seal_status
            seal.status_reason = decision.detail[:200]
    if seal is not None and decision.classification == "TAMPER":
        seal.tamper_latched = True
    if auth_ok and auth is not None:
        auth.status, auth.used_at = "USED", now
    alert_code = None
    if decision.alert:
        a, _ = raise_alert(db, decision.alert, event=te, train=train, wagon=wagon, seal=seal, device=dev, loc=loc,
                           simulated=simulated)
        alert_code = a.code
    pub.append(("event", event_dict(db, te)))
    pub.append(("device", device_dict(dev)))
    if wagon:
        pub.append(("wagon", {"wagon_id": wagon.id, "train_id": wagon.train_id}))
    return {"status": "accepted", "seq": seq, "device_ts": iso(dts), "classification": decision.classification,
            "detail": decision.detail, "alert": alert_code, "location_source": loc.get("source"), "_publish": pub}


def _check_stoppage(db, t, dev, ev, dts, simulated, pub):
    threshold = setting_int(db, "stationary_speed_kmh")
    if t.status != "RUNNING":
        t.stopped_since = None
        return
    if (t.speed_kmh or 0) >= threshold:
        t.stopped_since = None
        return
    if t.stopped_since is None:
        t.stopped_since = dts
        return
    if t.lat is None:
        return
    st, dist = nearest_station(stations(db), t.lat, t.lon)
    in_station = st is not None and dist <= st.geofence_m
    if not in_station and (dts - t.stopped_since).total_seconds() >= setting_int(db, "unscheduled_stop_s"):
        loc = {"lat": t.lat, "lon": t.lon, "accuracy_m": 15, "source": "GATEWAY_GPS", "station_id": st.id if st else None,
               "distance_m": dist}
        recent = db.scalars(select(m.Alert).where(m.Alert.train_id == t.id, m.Alert.alert_type == "UNUSUAL_STOPPAGE",
                                                  m.Alert.created_at >= utcnow() - timedelta(minutes=30))).first()
        if not recent:
            te = append_event(db, device_id=dev.id, device_uid=dev.device_uid, train_id=t.id, seq=None,
                              event_type="UNSCHEDULED_STOP", classification="SUSPICIOUS", device_ts=dts, lat=t.lat,
                              lon=t.lon, accuracy_m=15, location_source="GATEWAY_GPS",
                              nearest_station_id=loc["station_id"], station_distance_m=dist, via="SERVER",
                              simulated=simulated, detail=f"Stationary {int((dts - t.stopped_since).total_seconds())}s, "
                                                          f"{(dist or 0) / 1000:.1f} km from {st.name if st else '?'}",
                              payload_raw="{}")
            raise_alert(db, AlertSpec("UNUSUAL_STOPPAGE", "LOW", f"Unscheduled stop of {t.number} outside station limits"),
                        event=te, train=t, loc=loc, simulated=simulated)
            pub.append(("event", event_dict(db, te)))
