"""Synthetic demonstration data. Every record is fictional and flagged simulated.

Station coordinates are approximate public locations; route geometry is a
straight-line approximation; train numbers, wagons, people and incidents are
invented for demonstration only.
"""
import json
import os
import random
from datetime import timedelta

from sqlalchemy import func, select

from . import models as m
from .common import WRITE_LOCK, audit
from .db import SessionLocal, utcnow
from .pipeline import append_event
from .security import ROLE_DEFS, hash_password

DEMO_PASSWORD = os.getenv("RR_DEMO_PASSWORD", "Rail@2026")

STATIONS = [
    # code, name, hindi, lat, lon, division, zone, checkpoint, yard
    ("TKD", "Tughlakabad ICD", "तुगलकाबाद आईसीडी", 28.5070, 77.2900, "Delhi", "NR", True, True),
    ("MTJ", "Mathura Jn", "मथुरा जंक्शन", 27.4800, 77.6730, "Agra", "NCR", True, False),
    ("KOTA", "Kota Jn", "कोटा जंक्शन", 25.2138, 75.8648, "Kota", "WCR", True, False),
    ("RTM", "Ratlam Jn", "रतलाम जंक्शन", 23.3315, 75.0367, "Ratlam", "WR", False, False),
    ("BRC", "Vadodara Jn", "वडोदरा जंक्शन", 22.3106, 73.1812, "Vadodara", "WR", True, False),
    ("ST", "Surat", "सूरत", 21.2049, 72.8406, "Mumbai", "WR", False, False),
    ("JNPT", "JNPT Nhava Sheva", "जेएनपीटी न्हावा शेवा", 18.9500, 72.9500, "Mumbai", "CR", True, True),
    ("HWH", "Howrah Jn", "हावड़ा जंक्शन", 22.5839, 88.3426, "Howrah", "ER", True, True),
    ("ASN", "Asansol Jn", "आसनसोल जंक्शन", 23.6833, 86.9833, "Asansol", "ER", False, False),
    ("DHN", "Dhanbad Jn", "धनबाद जंक्शन", 23.7920, 86.4290, "Dhanbad", "ECR", True, False),
    ("GAYA", "Gaya Jn", "गया जंक्शन", 24.8030, 85.0000, "DDU", "ECR", False, False),
    ("DDU", "Pt. DD Upadhyaya Jn", "पं. दीनदयाल उपाध्याय जंक्शन", 25.2780, 83.1210, "DDU", "ECR", True, True),
    ("PRYJ", "Prayagraj Jn", "प्रयागराज जंक्शन", 25.4466, 81.8256, "Prayagraj", "NCR", False, False),
    ("CNB", "Kanpur Central", "कानपुर सेंट्रल", 26.4540, 80.3510, "Prayagraj", "NCR", True, False),
    ("MAS", "Chennai Central", "चेन्नई सेंट्रल", 13.0827, 80.2750, "Chennai", "SR", True, True),
    ("AJJ", "Arakkonam Jn", "अरक्कोणम जंक्शन", 13.0840, 79.6700, "Chennai", "SR", False, False),
    ("KPD", "Katpadi Jn", "काटपाडी जंक्शन", 12.9720, 79.1380, "Chennai", "SR", True, False),
    ("JTJ", "Jolarpettai Jn", "जोलारपेट्टै जंक्शन", 12.5690, 78.5760, "Salem", "SR", False, False),
    ("SBC", "KSR Bengaluru", "केएसआर बेंगलुरु", 12.9780, 77.5700, "Bengaluru", "SWR", True, True),
]

ROUTES = [
    ("R-TKD-JNPT", "Tughlakabad – JNPT container corridor", [("TKD", 0), ("MTJ", 141), ("KOTA", 465), ("RTM", 731),
                                                               ("BRC", 992), ("ST", 1121), ("JNPT", 1395)]),
    ("R-HWH-CNB", "Howrah – Kanpur parcel route", [("HWH", 0), ("ASN", 200), ("DHN", 259), ("GAYA", 458),
                                                    ("DDU", 666), ("PRYJ", 818), ("CNB", 1011)]),
    ("R-MAS-SBC", "Chennai – Bengaluru freight route", [("MAS", 0), ("AJJ", 69), ("KPD", 129), ("JTJ", 213), ("SBC", 359)]),
]

TRAINS = [  # number, name, route, wagon type, count, cargo list
    ("CONT-58701", "TKD–JNPT Container Rake", "R-TKD-JNPT", "BLCS", 16, ["Electronics", "Auto parts", "Textiles", "Pharma"]),
    ("PCL-13009", "HWH–CNB Parcel Van Rake", "R-HWH-CNB", "VPU", 10, ["E-commerce parcels", "Garments", "Mobile phones"]),
    ("FRT-62011", "MAS–SBC Covered Wagon Rake", "R-MAS-SBC", "BCN", 12, ["Tyres", "FMCG", "Copper coils", "Cement bags"]),
]

USERS = [  # username, name, role, division, phone
    ("admin", "Sys. Admin (Demo)", "admin", "HQ", "+91-90000-00001"),
    ("dso.delhi", "R. Mehta (DSO Delhi, demo)", "dso", "Delhi", "+91-90000-00002"),
    ("dso.howrah", "S. Banerjee (DSO Howrah, demo)", "dso", "Howrah", "+91-90000-00003"),
    ("rpf.sharma", "Insp. A. Sharma (demo)", "rpf", "Delhi", "+91-90000-00011"),
    ("rpf.meena", "SI K. Meena (demo)", "rpf", "Kota", "+91-90000-00012"),
    ("rpf.patel", "SI D. Patel (demo)", "rpf", "Vadodara", "+91-90000-00013"),
    ("rpf.das", "Insp. P. Das (demo)", "rpf", "Howrah", "+91-90000-00014"),
    ("rpf.singh", "SI V. Singh (demo)", "rpf", "DDU", "+91-90000-00015"),
    ("rpf.iyer", "Insp. L. Iyer (demo)", "rpf", "Chennai", "+91-90000-00016"),
    ("sm.kota", "Station Master Kota (demo)", "station_master", "Kota", "+91-90000-00021"),
    ("guard.cont", "Train Manager CONT-58701 (demo)", "guard", "Delhi", "+91-90000-00031"),
    ("guard.pcl", "Train Manager PCL-13009 (demo)", "guard", "Howrah", "+91-90000-00032"),
    ("maint.eng", "Maintenance Engineer (demo)", "maintenance", "Delhi", "+91-90000-00041"),
    ("control.op", "Control Room Operator (demo)", "control_room", "Delhi", "+91-90000-00051"),
]


def rid(n=16):
    return os.urandom(n).hex()


def seal_uid():
    return "04" + os.urandom(6).hex().upper()


def seed(force=False):
    with SessionLocal() as db, WRITE_LOCK:
        if db.scalar(select(func.count(m.User.id))) and not force:
            return False
        rnd = random.Random(2026)
        roles = {}
        for name, (label, perms) in ROLE_DEFS.items():
            r = m.Role(name=name, label=label, permissions=perms)
            db.add(r)
            roles[name] = r
        db.flush()
        st = {}
        for code, name, hi, lat, lon, div, zone, cp, yard in STATIONS:
            s = m.Station(code=code, name=name, name_hi=hi, lat=lat, lon=lon, geofence_m=2500 if yard else 1500,
                          division=div, zone=zone, is_checkpoint=cp, is_yard=yard)
            db.add(s)
            st[code] = s
        db.flush()
        routes = {}
        for code, name, stops in ROUTES:
            r = m.Route(code=code, name=name, distance_km=stops[-1][1])
            db.add(r)
            db.flush()
            for i, (sc, km) in enumerate(stops, 1):
                db.add(m.RouteStop(route_id=r.id, station_id=st[sc].id, seq=i, km=km, is_scheduled_stop=True))
            routes[code] = (r, stops)
        users = {}
        for un, name, role, div, phone in USERS:
            u = m.User(username=un, full_name=name, email=f"{un}@railrakshak.demo", phone=phone,
                       password_hash=hash_password(DEMO_PASSWORD), role_id=roles[role].id, division=div, active=True)
            db.add(u)
            users[un] = u
        db.flush()
        div_station = {s.division: s for s in st.values()}
        for i, (un, u) in enumerate([(k, v) for k, v in users.items() if k.startswith(("rpf.", "dso."))], 1):
            db.add(m.SecurityOfficer(user_id=u.id, badge_no=f"RPF-DEMO-{i:04d}", rank="Inspector" if "Insp" in u.full_name else
                                     ("DSO" if un.startswith("dso") else "Sub-Inspector"), division=u.division,
                                     post_station_id=div_station.get(u.division).id if div_station.get(u.division) else None,
                                     on_duty=True, phone=u.phone))
        # Readers
        for s in st.values():
            if s.is_checkpoint:
                db.add(m.RfidReader(reader_uid=f"PORTAL-{s.code}", station_id=s.id, kind="FIXED_PORTAL",
                                    last_heartbeat=utcnow()))
        for code in ("KOTA", "DDU", "KPD"):
            db.add(m.RfidReader(reader_uid=f"HH-{code}-01", station_id=st[code].id, kind="HANDHELD"))
        db.add(m.RfidReader(reader_uid="MOBILE-APP", kind="MOBILE_APP"))
        db.add(m.FirmwareRelease(version="1.0.0", hw_version="A", sha256=rid(32), signature="ed25519:" + rid(32),
                                 notes="Student prototype baseline (simulated release record)"))
        db.add(m.FirmwareRelease(version="1.1.0", hw_version="B", sha256=rid(32), signature="ed25519:" + rid(32),
                                 notes="Industrial variant: secure-element signing, adaptive heartbeat (simulated release record)"))
        # Seal inventory (with electronics)
        seals = []
        for i in range(1, 61):
            hw = "A" if i <= 40 else "B"
            d = m.Device(device_uid=f"RRS-{hw}-{i:04d}", kind="SEAL_NODE", hw_version=hw,
                         firmware_version="1.0.0" if hw == "A" else "1.1.0", secret_hex=rid(32), status="ACTIVE",
                         battery_pct=round(rnd.uniform(70, 99), 1), online=False, simulated=True)
            db.add(d)
            db.flush()
            s = m.Seal(serial=f"RR-ES-{i:05d}", seal_uid=seal_uid(), tag_key_hex=rid(16), device_id=d.id,
                       status="AVAILABLE", reuse_count=rnd.randint(0, 25))
            db.add(s)
            seals.append(s)
        db.flush()
        # Trains, gateways, wagons
        trains = []
        for n, (num, name, rcode, wtype, count, cargos) in enumerate(TRAINS, 1):
            r, stops = routes[rcode]
            o, dst = st[stops[0][0]], st[stops[-1][0]]
            guard = users.get("guard.cont" if n == 1 else "guard.pcl" if n == 2 else "guard.cont")
            t = m.Train(number=num, name=name, route_id=r.id, status="SCHEDULED", progress_km=0, lat=o.lat, lon=o.lon,
                        origin_station_id=o.id, dest_station_id=dst.id, guard_user_id=guard.id, simulated=True,
                        position_source="SCHEDULE", position_at=utcnow())
            db.add(t)
            db.flush()
            gd = m.Device(device_uid=f"RRG-{n:04d}", kind="GATEWAY", hw_version="B", firmware_version="1.1.0",
                          secret_hex=rid(32), status="ACTIVE", battery_pct=100, simulated=True)
            db.add(gd)
            db.flush()
            db.add(m.Gateway(gateway_uid=gd.device_uid, device_id=gd.id, train_id=t.id))
            for p in range(1, count + 1):
                serial = f"{rnd.randint(10, 39)}{rnd.randint(1, 17):02d}{rnd.randint(15, 25)}{rnd.randint(1000, 9999)}{rnd.randint(0, 9)}"
                if wtype == "VPU" and p == count:
                    wt, cargo = "SLR", "Guard + parcel compartment"
                else:
                    wt, cargo = wtype, rnd.choice(cargos)
                db.add(m.Wagon(number=serial, wagon_type=wt, train_id=t.id, position=p, cargo=cargo,
                               consignor=rnd.choice(["Demo Logistics Pvt Ltd", "Sample Exports", "Test Traders", "Mock Carriers"]),
                               origin_station_id=o.id, dest_station_id=dst.id, rfid_wagon_tag=f"WTAG-{serial}"))
            trains.append(t)
        db.flush()
        audit(db, "SEED", None, "system", "demo", {"note": "synthetic demonstration data loaded"})
        _history(db, rnd, st, seals, trains, users)
        db.commit()
        return True


def _history(db, rnd, st, seals, trains, users):
    """~90 days of synthetic, resolved history so analytics have data. Flagged simulated."""
    now = utcnow()
    officers = db.scalars(select(m.SecurityOfficer)).all()
    stations = list(st.values())
    # Weighted hot-spots (purely synthetic) so route-risk analytics are visibly non-uniform
    weights = {s.code: 1 for s in stations}
    weights.update({"MTJ": 5, "DDU": 6, "GAYA": 4, "JTJ": 3, "RTM": 2})
    pool = [s for s in stations for _ in range(weights[s.code])]
    types = [("SEAL_CABLE_CUT", "CRITICAL", "CABLE_CUT"), ("UNAUTHORIZED_OPENING", "HIGH", "DOOR_OPEN"),
             ("UNAUTHORIZED_OPENING_OUTSIDE_STATION", "CRITICAL", "DOOR_OPEN"), ("SUSPICIOUS_ACTIVITY", "MEDIUM", "VIBRATION_ANOMALY"),
             ("FORCED_REMOVAL", "CRITICAL", "FORCED_REMOVAL"), ("LOW_BATTERY", "LOW", "LOW_BATTERY"),
             ("SEAL_NOT_VERIFIED", "MEDIUM", "CHECKPOINT_NOT_VERIFIED"), ("UNUSUAL_STOPPAGE", "LOW", "UNSCHEDULED_STOP"),
             ("ENCLOSURE_TAMPER", "CRITICAL", "ENCLOSURE_OPEN")]
    tw = [8, 6, 4, 10, 3, 9, 5, 7, 2]
    n_alert = 0
    for _ in range(150):
        s = rnd.choice(pool)
        atype, sev, etype = rnd.choices(types, tw)[0]
        ts = now - timedelta(days=rnd.uniform(1, 90), minutes=rnd.uniform(0, 600))
        lat, lon = s.lat + rnd.uniform(-0.15, 0.15), s.lon + rnd.uniform(-0.15, 0.15)
        seal = rnd.choice(seals)
        train = rnd.choice(trains)
        cls = {"CRITICAL": "TAMPER", "HIGH": "TAMPER", "MEDIUM": "SUSPICIOUS", "LOW": "INFO"}[sev]
        te = append_event(db, device_id=seal.device_id, device_uid=f"RRS-HIST-{seal.id:04d}", seal_id=seal.id,
                          train_id=train.id, seq=None, event_type=etype, classification=cls, device_ts=ts,
                          received_at=ts + timedelta(seconds=rnd.randint(2, 40)), lat=lat, lon=lon,
                          accuracy_m=rnd.choice([12, 35, 80, 400]), location_source=rnd.choice(["GATEWAY_GPS", "GATEWAY_GPS", "LAST_KNOWN"]),
                          nearest_station_id=s.id, station_distance_m=rnd.uniform(200, 15000), via="LORA_GATEWAY",
                          simulated=True, detail="Synthetic historical record", payload_raw="{}")
        n_alert += 1
        off = rnd.choice(officers)
        ack = ts + timedelta(minutes=rnd.uniform(0.5, 18))
        res = ack + timedelta(minutes=rnd.uniform(15, 300))
        a = m.Alert(code=f"ALT-H-{n_alert:06d}", event_id=te.id, train_id=train.id, seal_id=seal.id, alert_type=atype,
                    title=f"{atype.replace('_', ' ').title()} near {s.name} (synthetic history)", severity=sev, lat=lat,
                    lon=lon, accuracy_m=te.accuracy_m, location_source=te.location_source, nearest_station_id=s.id,
                    assigned_officer_id=off.id if sev != "LOW" else None, status=rnd.choices(["RESOLVED", "FALSE_ALARM"], [8, 2])[0],
                    created_at=ts, acknowledged_at=ack, resolved_at=res, simulated=True,
                    recommended_response="(historical)")
        db.add(a)
        db.flush()
        if sev in ("HIGH", "CRITICAL"):
            outcome = rnd.choices(["ATTEMPT_PREVENTED", "FALSE_ALARM", "THEFT_CONFIRMED", "DEVICE_FAULT"], [6, 2, 1.5, 1])[0]
            inc = m.Incident(code=f"INC-H-{n_alert:06d}", alert_id=a.id, title=a.title, severity=sev, status="REPORTED",
                             train_id=train.id, seal_id=seal.id, station_id=s.id, assigned_officer_id=off.id,
                             created_at=ts, acknowledged_at=ack, investigation_started_at=ack + timedelta(minutes=5),
                             resolved_at=res, reported_at=res + timedelta(hours=2), outcome=outcome,
                             resolution=f"Synthetic historical outcome: {outcome.replace('_', ' ').lower()}",
                             loss_inr=round(rnd.uniform(20000, 400000), -3) if outcome == "THEFT_CONFIRMED" else 0,
                             protected_value_inr=round(rnd.uniform(100000, 2500000), -3) if outcome == "ATTEMPT_PREVENTED" else 0,
                             simulated=True)
            db.add(inc)
    # Vibration feature history for the experimental anomaly model (synthetic distributions)
    for _ in range(320):
        moving = rnd.random() < 0.8
        f = ({"rms_g": rnd.gauss(0.18, 0.05), "peak_g": rnd.gauss(1.1, 0.3), "dom_freq_hz": rnd.gauss(35, 10), "duration_s": rnd.uniform(30, 90), "speed_kmh": rnd.uniform(30, 90)}
             if moving else
             {"rms_g": rnd.gauss(0.05, 0.02), "peak_g": rnd.gauss(0.3, 0.1), "dom_freq_hz": rnd.gauss(20, 8), "duration_s": rnd.uniform(5, 30), "speed_kmh": 0})
        _vib(db, rnd, seals, trains, stations, now, f, "NORMAL")
    for _ in range(14):
        f = {"rms_g": rnd.gauss(0.4, 0.08), "peak_g": rnd.gauss(1.6, 0.4), "dom_freq_hz": rnd.uniform(2, 9), "duration_s": rnd.uniform(30, 120), "speed_kmh": 0}
        _vib(db, rnd, seals, trains, stations, now, f, "SUSPICIOUS")
    # Maintenance history
    maint = users["maint.eng"]
    for s in rnd.sample(seals, 18):
        db.add(m.MaintenanceRecord(seal_id=s.id, device_id=s.device_id, user_id=maint.id,
                                   action=rnd.choice(["INSPECT", "APPROVE_REUSE", "BATTERY_REPLACE", "FIRMWARE_UPDATE"]),
                                   result="PASS", notes="Synthetic maintenance history",
                                   created_at=now - timedelta(days=rnd.uniform(1, 60))))


def _vib(db, rnd, seals, trains, stations, now, f, cls):
    f = {k: round(max(0.0, v), 3) for k, v in f.items()}
    s = rnd.choice(stations)
    seal = rnd.choice(seals)
    ts = now - timedelta(days=rnd.uniform(1, 90))
    append_event(db, device_id=seal.device_id, device_uid=f"RRS-HIST-{seal.id:04d}", seal_id=seal.id,
                 train_id=rnd.choice(trains).id, seq=None, event_type="VIBRATION", classification=cls, device_ts=ts,
                 received_at=ts, lat=s.lat, lon=s.lon, location_source="GATEWAY_GPS", nearest_station_id=s.id,
                 via="LORA_GATEWAY", simulated=True, detail="Synthetic vibration feature record",
                 payload_raw=json.dumps({"features": f}))
