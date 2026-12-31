"""Virtual IoT hardware (clearly labelled SIMULATED).

Each virtual seal behaves like the firmware in /firmware/seal_node:
- holds its own HMAC key and monotonic sequence counter,
- writes every event to its 'flash' (a separate SQLite file) BEFORE sending,
- sends through the train gateway when cellular is available, otherwise keeps
  the event in flash and raises a LOCAL alert on the Guard unit,
- flushes the backlog on reconnection (idempotent: duplicates are ignored).

Messages enter backend/app/pipeline.ingest — the exact function real hardware
reaches via HTTP or MQTT. Nothing here writes alerts or seal states directly.
"""
import json
import logging
import os
import random
import sqlite3
import threading
from dataclasses import dataclass, field

from sqlalchemy import select

from . import config
from . import models as m
from .bus import bus
from .checkpoint import process_pass
from .common import WRITE_LOCK, audit
from .db import SessionLocal, iso, utcnow
from .geo import haversine_m, nearest_station, point_on_route
from .pipeline import ingest, ingest_batch, stations
from .security import hmac_hex, tag_cmac
from .serializers import active_assignment
from .services import WorkflowError, complete_journey, install_seal, request_authorization

log = logging.getLogger("railrakshak.sim")
FLASH_PATH = config.DATA_DIR / "sim_device_flash.db"
TAMPER_TYPES = {"CABLE_CUT", "DOOR_OPEN", "ENCLOSURE_OPEN", "FORCED_REMOVAL", "VIBRATION_ANOMALY"}


class Flash:
    """Emulated on-device flash (append log + persistent sequence counters)."""

    def __init__(self, path=FLASH_PATH):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, device_uid TEXT, seq INTEGER, "
                              "envelope TEXT, synced INTEGER DEFAULT 0, created_at TEXT)")
            self.conn.execute("CREATE TABLE IF NOT EXISTS counters (device_uid TEXT PRIMARY KEY, seq INTEGER)")
            self.conn.commit()

    def next_seq(self, uid, floor=-1):
        with self.lock:
            row = self.conn.execute("SELECT seq FROM counters WHERE device_uid=?", (uid,)).fetchone()
            seq = max((row[0] if row else -1), floor) + 1
            self.conn.execute("INSERT INTO counters(device_uid, seq) VALUES(?,?) ON CONFLICT(device_uid) DO UPDATE SET seq=?",
                              (uid, seq, seq))
            self.conn.commit()
            return seq

    def write(self, uid, seq, envelope):
        with self.lock:
            cur = self.conn.execute("INSERT INTO log(device_uid, seq, envelope, created_at) VALUES(?,?,?,?)",
                                    (uid, seq, json.dumps(envelope), iso(utcnow())))
            self.conn.commit()
            return cur.lastrowid

    def mark(self, row_ids):
        if not row_ids:
            return
        with self.lock:
            self.conn.executemany("UPDATE log SET synced=1 WHERE id=?", [(i,) for i in row_ids])
            self.conn.commit()

    def pending(self, uids):
        if not uids:
            return []
        with self.lock:
            q = f"SELECT id, envelope FROM log WHERE synced=0 AND device_uid IN ({','.join('?' * len(uids))}) ORDER BY id"
            return self.conn.execute(q, list(uids)).fetchall()

    def stats(self, uids):
        if not uids:
            return {"stored": 0, "pending": 0}
        with self.lock:
            ph = ",".join("?" * len(uids))
            total = self.conn.execute(f"SELECT COUNT(*) FROM log WHERE device_uid IN ({ph})", list(uids)).fetchone()[0]
            pend = self.conn.execute(f"SELECT COUNT(*) FROM log WHERE synced=0 AND device_uid IN ({ph})", list(uids)).fetchone()[0]
        return {"stored": total, "pending": pend}


@dataclass
class VSeal:
    device_uid: str
    secret_hex: str
    seal_id: int
    seal_uid: str
    tag_key_hex: str
    battery: float = 96.0
    door_closed: bool = True
    cable_ok: bool = True
    enclosure_closed: bool = True
    removed: bool = False
    counterfeit: bool = False
    tag_ctr: int = 0
    hb_offset: int = 0


@dataclass
class VTrain:
    train_id: int
    number: str
    gw_uid: str
    gw_secret: str
    internet: bool = True
    gps_ok: bool = True
    running: bool = False
    halted_ticks: int = 0
    manual_halt: bool = False
    cruise_kmh: float = 62.0
    speed: float = 0.0
    progress: float = 0.0
    last_stop_seq: int = 0
    tick: int = 0
    seals: dict = field(default_factory=dict)  # wagon_id -> VSeal
    guard_alerts: list = field(default_factory=list)
    log: list = field(default_factory=list)


class Simulator:
    def __init__(self):
        self.flash = Flash()
        self.trains: dict[int, VTrain] = {}
        self.time_scale = float(os.getenv("RR_SIM_TIME_SCALE", "90"))  # 1 real second = 90 simulated seconds of travel
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None

    # ---------------------------------------------------------------- setup
    def load(self):
        with SessionLocal() as db, self.lock:
            for t in db.scalars(select(m.Train).where(m.Train.simulated.is_(True))).all():
                gw = db.scalars(select(m.Gateway).where(m.Gateway.train_id == t.id)).first()
                if not gw:
                    continue
                vt = self.trains.get(t.id) or VTrain(t.id, t.number, gw.device.device_uid, gw.device.secret_hex)
                vt.progress = t.progress_km or 0
                vt.running = t.status == "RUNNING"
                self.trains[t.id] = vt
                self._sync_seals(db, vt)

    def _sync_seals(self, db, vt):
        t = db.get(m.Train, vt.train_id)
        current = {}
        for w in t.wagons:
            a = active_assignment(db, w.id)
            if a and a.seal.device:
                s = a.seal
                prev = vt.seals.get(w.id)
                if prev and prev.seal_id == s.id:
                    current[w.id] = prev
                else:
                    current[w.id] = VSeal(s.device.device_uid, s.device.secret_hex, s.id, s.seal_uid, s.tag_key_hex,
                                          battery=s.device.battery_pct or random.uniform(78, 99),
                                          tag_ctr=s.tag_counter or 0, hb_offset=random.randint(0, 14))
        vt.seals = current

    def start(self):
        self.load()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="rr-sim")
        self._thread.start()

    def stop(self):
        self._stop.set()

    # ---------------------------------------------------------------- messaging
    def _log(self, vt, text, level="info"):
        entry = {"ts": iso(utcnow()), "train": vt.number, "text": text, "level": level}
        vt.log.append(entry)
        vt.log = vt.log[-200:]
        bus.publish("sim_log", entry)

    def _gw_annotation(self, vt, db):
        """The gateway stamps its OWN GNSS position onto relayed seal messages."""
        t = db.get(m.Train, vt.train_id)
        lat, lon, _a, _b = point_on_route(t.route.stops, vt.progress)
        if vt.gps_ok and lat is not None:
            return {"gateway_uid": vt.gw_uid, "lat": round(lat, 6), "lon": round(lon, 6), "fix": True, "acc_m": round(random.uniform(4, 12), 1),
                    "speed_kmh": round(vt.speed, 1), "ts": iso(utcnow())}
        return {"gateway_uid": vt.gw_uid, "fix": False, "speed_kmh": round(vt.speed, 1), "ts": iso(utcnow())}

    def _send(self, db, vt, uid, secret, payload: dict, gw=None, sign_key=None):
        floor = db.scalar(select(m.Device.last_seq).where(m.Device.device_uid == uid))
        seq = self.flash.next_seq(uid, floor if floor is not None else -1)
        body = {"device_id": uid, "seq": seq, "ts": iso(utcnow()), "simulated": True, "fw": "1.0.0-sim", **payload}
        raw = json.dumps(body, separators=(",", ":"))
        env = {"payload": raw, "sig": hmac_hex(sign_key or secret, raw)}
        if gw:
            env["gw"] = gw
        row = self.flash.write(uid, seq, env)
        if not vt.internet:
            if payload.get("type") in TAMPER_TYPES:
                ga = {"ts": iso(utcnow()), "type": payload["type"], "device": uid,
                      "text": f"LOCAL ALARM on guard unit: {payload['type']} from {uid} (stored, awaiting network)"}
                vt.guard_alerts.append(ga)
                vt.guard_alerts = vt.guard_alerts[-50:]
                bus.publish("guard_local", {"train_id": vt.train_id, **ga})
            return {"status": "stored_offline", "seq": seq}
        res = ingest(db, env, via="SIMULATOR")
        if res["status"] in ("accepted", "duplicate", "flagged"):
            self.flash.mark([row])
        return res

    def seal_event(self, db, vt, wagon_id, etype, **extra):
        vs = vt.seals.get(wagon_id)
        if vs is None:
            raise WorkflowError("No active seal on this wagon")
        if vs.removed and etype not in ("BOOT",):
            return {"status": "silent", "reason": "seal physically removed — device no longer reporting"}
        payload = {"type": etype, "battery_pct": round(vs.battery, 1), "battery_mv": int(3300 + vs.battery * 9),
                   "rssi": random.randint(-108, -82), "temp_c": round(random.uniform(31, 47), 1),
                   "cable_ok": vs.cable_ok, "door_closed": vs.door_closed, "enclosure_closed": vs.enclosure_closed,
                   "gps_fix": False, **extra}
        bad_key = os.urandom(32).hex() if vs.counterfeit else None
        return self._send(db, vt, vs.device_uid, vs.secret_hex, payload, gw=self._gw_annotation(vt, db), sign_key=bad_key)

    def gateway_event(self, db, vt, etype="POSITION", **extra):
        t = db.get(m.Train, vt.train_id)
        lat, lon, _a, _b = point_on_route(t.route.stops, vt.progress)
        payload = {"type": etype, "gps_fix": vt.gps_ok, "speed_kmh": round(vt.speed, 1),
                   "progress_km": round(vt.progress, 2), "battery_pct": 100, "rssi": random.randint(-95, -70), **extra}
        if vt.gps_ok:
            payload.update({"lat": round(lat, 6), "lon": round(lon, 6), "acc_m": round(random.uniform(3, 10), 1)})
        return self._send(db, vt, vt.gw_uid, vt.gw_secret, payload)

    # ---------------------------------------------------------------- movement loop
    def _loop(self):
        while not self._stop.is_set():
            try:
                with self.lock:
                    for vt in list(self.trains.values()):
                        if vt.running:
                            self._tick(vt)
            except Exception:
                log.exception("simulator tick failed")
            self._stop.wait(1.0)

    def _tick(self, vt):
        with SessionLocal() as db:
            t = db.get(m.Train, vt.train_id)
            if t is None or t.status not in ("RUNNING",):
                vt.running = False
                return
            stops = t.route.stops
            total = stops[-1].km
            vt.tick += 1
            if vt.manual_halt:
                vt.speed = 0
            elif vt.halted_ticks > 0:
                vt.halted_ticks -= 1
                vt.speed = 0
            elif vt.progress >= total:
                vt.speed = 0
            else:
                vt.speed = vt.cruise_kmh + random.uniform(-6, 6)
                new_progress = min(total, vt.progress + vt.speed / 3600.0 * self.time_scale)
                for s in stops:
                    if s.seq > vt.last_stop_seq and vt.progress < s.km <= new_progress:
                        new_progress = s.km
                        vt.last_stop_seq = s.seq
                        vt.halted_ticks = 4 if s.is_scheduled_stop else 0
                        vt.speed = 0
                        self._log(vt, f"Arrived {s.station.name} ({s.station.code}) at km {s.km:.0f}")
                        if s.station.is_checkpoint:
                            self._portal_scan(db, vt, s.station)
                        break
                vt.progress = new_progress
            # Train position reaches the server ONLY through the gateway's signed
            # messages; while cellular is down the server keeps the last known position.
            if vt.tick % 2 == 0 or vt.speed == 0:
                self.gateway_event(db, vt)
            for wid, vs in list(vt.seals.items()):
                vs.battery = max(0.0, vs.battery - 0.004)
                if not vs.removed and (vt.tick + vs.hb_offset) % 15 == 0:
                    self.seal_event(db, vt, wid, "HEARTBEAT")

    def _portal_scan(self, db, vt, station):
        reader = db.scalars(select(m.RfidReader).where(m.RfidReader.station_id == station.id,
                                                        m.RfidReader.kind == "FIXED_PORTAL")).first()
        if reader is None:
            return None
        return self.checkpoint_scan(db, vt, reader.reader_uid)

    def checkpoint_scan(self, db, vt, reader_uid, miss_rate=0.04):
        t = db.get(m.Train, vt.train_id)
        reads = []
        for w in t.wagons:
            vs = vt.seals.get(w.id)
            r = {"wagon_number": w.number}  # rolling-stock tag (wagon identity)
            if vs and not vs.removed and random.random() > miss_rate:
                vs.tag_ctr += 1
                if vs.counterfeit:
                    fake_uid = "04" + os.urandom(6).hex().upper()
                    r.update({"seal_uid": fake_uid, "ctr": vs.tag_ctr, "cmac": tag_cmac(os.urandom(16).hex(), fake_uid, vs.tag_ctr)})
                else:
                    r.update({"seal_uid": vs.seal_uid, "ctr": vs.tag_ctr, "cmac": tag_cmac(vs.tag_key_hex, vs.seal_uid, vs.tag_ctr)})
            reads.append(r)
        res = process_pass(db, reader_uid, vt.train_id, reads, reader_ok=True, simulated=True)
        counts = {}
        for r in res.get("results", []):
            counts[r["result"]] = counts.get(r["result"], 0) + 1
        self._log(vt, f"RFID portal {reader_uid} @ {res.get('station')}: {counts}", "warn" if set(counts) - {"VERIFIED"} else "info")
        return res

    def tag_tap(self, wagon_id):
        """Fresh SUN message as an NFC phone would read it (for the officer app demo)."""
        for vt in self.trains.values():
            vs = vt.seals.get(wagon_id)
            if vs and not vs.removed:
                vs.tag_ctr += 1
                if vs.counterfeit:
                    uid = "04" + os.urandom(6).hex().upper()
                    return {"seal_uid": uid, "ctr": vs.tag_ctr, "cmac": tag_cmac(os.urandom(16).hex(), uid, vs.tag_ctr), "simulated": True}
                return {"seal_uid": vs.seal_uid, "ctr": vs.tag_ctr,
                        "cmac": tag_cmac(vs.tag_key_hex, vs.seal_uid, vs.tag_ctr), "simulated": True}
        return None

    # ---------------------------------------------------------------- actions
    def state(self, train_id):
        vt = self.trains.get(train_id)
        if not vt:
            return None
        uids = [vt.gw_uid] + [s.device_uid for s in vt.seals.values()]
        return {"train_id": vt.train_id, "number": vt.number, "running": vt.running, "internet": vt.internet,
                "gps_ok": vt.gps_ok, "speed_kmh": round(vt.speed, 1), "progress_km": round(vt.progress, 1),
                "manual_halt": vt.manual_halt, "time_scale": self.time_scale, "flash": self.flash.stats(uids),
                "seals": {str(w): {"device_uid": s.device_uid, "battery": round(s.battery, 1), "door_closed": s.door_closed,
                                   "cable_ok": s.cable_ok, "removed": s.removed, "counterfeit": s.counterfeit}
                          for w, s in vt.seals.items()},
                "guard_alerts": vt.guard_alerts[-15:][::-1], "log": vt.log[-60:][::-1]}

    def action(self, db, train_id, action, user, wagon_id=None, params=None):
        params = params or {}
        with self.lock:
            vt = self.trains.get(train_id)
            if vt is None:
                self.load()
                vt = self.trains.get(train_id)
            if vt is None:
                raise WorkflowError("Train is not simulator-enabled")
            t = db.get(m.Train, train_id)
            res = self._do(db, vt, t, action, user, wagon_id, params)
            audit(db, f"SIM_{action.upper()}", user, "train", t.number, {"wagon_id": wagon_id, "result": str(res)[:180]})
            db.commit()
            return res

    def _wname(self, db, wagon_id):
        w = db.get(m.Wagon, wagon_id)
        return f"{w.position} ({w.number})" if w else str(wagon_id)

    def _need(self, wagon_id):
        if not wagon_id:
            raise WorkflowError("Select a wagon first")

    def _targets(self, vt, wagon_id):
        return [wagon_id] if wagon_id else list(vt.seals.keys())

    def _do(self, db, vt, t, action, user, wagon_id, params):
        if action == "install_seal":
            wagons = [db.get(m.Wagon, wagon_id)] if wagon_id else [w for w in t.wagons if not active_assignment(db, w.id)]
            done = []
            for w in wagons:
                seal = db.scalars(select(m.Seal).where(m.Seal.status == "AVAILABLE", m.Seal.device_id.is_not(None))
                                  .order_by(m.Seal.id)).first()
                if seal is None:
                    raise WorkflowError("No AVAILABLE seals in inventory — register or inspect seals first")
                with WRITE_LOCK:
                    install_seal(db, seal, w, user)
                    db.commit()
                self._sync_seals(db, vt)
                vt.seals[w.id].removed = False
                self.seal_event(db, vt, w.id, "SEAL_INSTALLED", wagon=w.number)
                done.append(f"{seal.serial}->{w.number}")
            self._log(vt, f"Installed {len(done)} seal(s): {', '.join(done[:4])}{'…' if len(done) > 4 else ''}")
            return {"installed": done}
        if action == "activate":
            out = [self.seal_event(db, vt, w, "ARMED") for w in self._targets(vt, wagon_id)]
            self._log(vt, f"Armed {len(out)} seal(s)")
            return {"armed": len(out)}
        if action == "start_journey":
            if not vt.seals:
                raise WorkflowError("Install and activate seals before starting the journey")
            t.status, t.started_at, t.completed_at = "RUNNING", utcnow(), None
            first = t.route.stops[0].station
            t.lat, t.lon, t.position_source, t.position_at = first.lat, first.lon, "GPS", utcnow()
            vt.running, vt.manual_halt = True, False
            db.commit()
            self.gateway_event(db, vt, "JOURNEY_START", detail=f"Departed {first.name}")
            self._log(vt, f"Journey started from {first.name}")
            return {"status": "RUNNING"}
        if action == "normal_movement":
            if vt.speed < 5 and not vt.running:
                raise WorkflowError("Start the journey first — normal movement means the train is running")
            vt.manual_halt, vt.halted_ticks = False, 0
            vt.speed = vt.cruise_kmh
            self.gateway_event(db, vt)
            res = [self.seal_event(db, vt, w, "VIBRATION", features={"rms_g": round(random.uniform(0.08, 0.3), 2),
                   "peak_g": round(random.uniform(0.6, 1.8), 2), "dom_freq_hz": round(random.uniform(18, 60), 1),
                   "duration_s": 60}) for w in self._targets(vt, wagon_id)]
            self._log(vt, "Normal transit vibration sent — expected classification NORMAL (no alert)")
            return {"results": res}
        if action == "tamper":
            self._need(wagon_id)
            vt.seals[wagon_id].cable_ok = False
            r = self.seal_event(db, vt, wagon_id, "CABLE_CUT", loop_ohms=None)
            self._log(vt, f"Seal cable cut on wagon {self._wname(db, wagon_id)}", "alert")
            return r
        if action == "unauthorized_open":
            self._need(wagon_id)
            vt.seals[wagon_id].door_closed = False
            r = self.seal_event(db, vt, wagon_id, "DOOR_OPEN")
            self._log(vt, f"Door opened without authorization on wagon {self._wname(db, wagon_id)}", "alert")
            return r
        if action == "seal_removal":
            self._need(wagon_id)
            r = self.seal_event(db, vt, wagon_id, "FORCED_REMOVAL", shock_g=round(random.uniform(5, 12), 1))
            vt.seals[wagon_id].removed = True
            self._log(vt, f"Seal forcibly removed from wagon {self._wname(db, wagon_id)}; device will go silent", "alert")
            return r
        if action == "seal_replacement":
            self._need(wagon_id)
            vs = vt.seals[wagon_id]
            vs.counterfeit, vs.removed = True, False
            r = self.seal_event(db, vt, wagon_id, "HEARTBEAT")
            self._log(vt, f"Counterfeit seal fitted on wagon {self._wname(db, wagon_id)} (wrong key / wrong tag UID)", "alert")
            return r
        if action == "suspicious_stop":
            self._need(wagon_id)
            vt.manual_halt, vt.speed = True, 0
            self.gateway_event(db, vt)
            r = self.seal_event(db, vt, wagon_id, "VIBRATION_ANOMALY", features={"rms_g": 0.35, "peak_g": 1.4,
                                "dom_freq_hz": 4.5, "duration_s": 45})
            self._log(vt, f"Train halted; handling-like vibration on wagon {self._wname(db, wagon_id)}", "warn")
            return r
        if action == "resume":
            vt.manual_halt = False
            self._log(vt, "Train resumed")
            return {"ok": True}
        if action == "low_battery":
            self._need(wagon_id)
            vt.seals[wagon_id].battery = float(params.get("pct", 14))
            r = self.seal_event(db, vt, wagon_id, "HEARTBEAT")
            self._log(vt, f"Battery dropped to {vt.seals[wagon_id].battery}% on wagon {self._wname(db, wagon_id)}", "warn")
            return r
        if action == "disconnect_internet":
            vt.internet = False
            self._log(vt, "Cellular link DOWN (tunnel/remote section) — events stored in flash, guard unit alarms locally", "warn")
            return {"internet": False}
        if action == "restore_internet":
            vt.internet = True
            uids = [vt.gw_uid] + [s.device_uid for s in vt.seals.values()]
            rows = self.flash.pending(uids)
            envs = []
            for _id, e in rows:
                env = json.loads(e)
                env["buffered"] = True
                envs.append(env)
            out = ingest_batch(db, envs, source_uid=vt.gw_uid, via="LORA_GATEWAY", simulated=True) if envs else {"summary": {"received": 0}}
            ok_ids = [rows[i][0] for i, r in enumerate(out.get("results", [])) if r["status"] in ("accepted", "duplicate", "flagged")]
            self.flash.mark(ok_ids)
            s = out["summary"]
            self._log(vt, f"Cellular restored — synced {s.get('received', 0)} stored events "
                          f"(accepted {s.get('accepted', 0)}, duplicates {s.get('duplicates', 0)}, rejected {s.get('rejected', 0)})")
            return s
        if action == "resend_last":
            uids = [vt.gw_uid] + [s.device_uid for s in vt.seals.values()]
            with self.flash.lock:
                rows = self.flash.conn.execute(
                    f"SELECT envelope FROM log WHERE device_uid IN ({','.join('?' * len(uids))}) ORDER BY id DESC LIMIT 5", uids).fetchall()
            envs = [dict(json.loads(r[0]), buffered=True) for r in rows][::-1]
            out = ingest_batch(db, envs, source_uid=vt.gw_uid, via="LORA_GATEWAY", simulated=True)
            self._log(vt, f"Replayed last {len(envs)} messages: duplicates={out['summary']['duplicates']} (expected all)")
            return out["summary"]
        if action == "gps_off":
            vt.gps_ok = False
            self.gateway_event(db, vt, "GPS_LOST")
            self._log(vt, "GNSS unavailable — server will use last-known location with accuracy flag", "warn")
            return {"gps": False}
        if action == "gps_on":
            vt.gps_ok = True
            self.gateway_event(db, vt, "GPS_RESTORED")
            self._log(vt, "GNSS fix restored")
            return {"gps": True}
        if action == "authorized_unlock":
            self._need(wagon_id)
            vs = vt.seals[wagon_id]
            seal = db.get(m.Seal, vs.seal_id)
            lat, lon = (t.lat, t.lon)
            st, dist = nearest_station(stations(db), lat, lon)
            if st is None or dist > st.geofence_m:
                raise WorkflowError(f"Authorized opening is only permitted inside a station geofence "
                                    f"(nearest {st.name if st else '?'} is {dist / 1000:.1f} km away). "
                                    f"Run the journey to a halt or complete it at destination.")
            # Four-eyes: the requester never approves their own opening. In the simulator a different
            # approver (Station Master / DSO) is picked automatically and named in the audit log.
            from .security import has_perm
            approver = next((u for u in db.scalars(select(m.User).where(m.User.active.is_(True), m.User.id != user.id)).all()
                             if has_perm(u, "authorizations.approve") and u.role.name != "admin"), None)
            with WRITE_LOCK:
                au = request_authorization(db, seal, st, user, params.get("reason", "Commercial inspection"),
                                           minutes=30, approve_as=approver)
                db.commit()
            if au.status != "APPROVED":
                self._log(vt, f"Authorization {au.code} pending approval (requires Station Master/DSO)", "warn")
                return {"authorization": au.code, "status": au.status}
            r = self.seal_event(db, vt, wagon_id, "AUTH_UNLOCK", auth_code=au.code, auth_token=au.token)
            vs.door_closed = False
            r2 = self.seal_event(db, vt, wagon_id, "DOOR_OPEN")
            self._log(vt, f"Authorized unlock {au.code} at {st.name}: door opened (BLUE)")
            return {"authorization": au.code, "unlock": r, "door": r2}
        if action == "close_door":
            self._need(wagon_id)
            vs = vt.seals[wagon_id]
            vs.door_closed, vs.cable_ok = True, True
            return self.seal_event(db, vt, wagon_id, "DOOR_CLOSED")
        if action == "checkpoint_scan":
            st, _ = nearest_station(stations(db), t.lat or t.route.stops[0].station.lat, t.lon or t.route.stops[0].station.lon)
            reader = db.scalars(select(m.RfidReader).where(m.RfidReader.station_id == st.id)).first() if st else None
            if reader is None:
                reader = db.scalars(select(m.RfidReader).where(m.RfidReader.kind == "HANDHELD")).first()
            return self.checkpoint_scan(db, vt, reader.reader_uid, miss_rate=float(params.get("miss_rate", 0.04)))
        if action == "device_restart":
            self._need(wagon_id)
            seal = db.get(m.Seal, vt.seals[wagon_id].seal_id)
            r = self.seal_event(db, vt, wagon_id, "BOOT", reset_reason=params.get("reason", "WATCHDOG"),
                                tamper_latched=bool(seal.tamper_latched))
            self._log(vt, f"Seal on wagon {self._wname(db, wagon_id)} restarted — sequence continued from flash, tamper latch preserved")
            return r
        if action == "complete_journey":
            n = complete_journey(db, t, user)
            vt.running, vt.speed = False, 0
            vt.seals = {}
            self._log(vt, f"Journey completed. {n} seals returned for inspection (history preserved)")
            return {"seals_returned": n}
        if action == "reset_train":
            if any(active_assignment(db, w.id) for w in t.wagons):
                complete_journey(db, t, user)
            t.status, t.progress_km, t.speed_kmh, t.started_at, t.completed_at = "SCHEDULED", 0, 0, None, None
            first = t.route.stops[0].station
            t.lat, t.lon, t.stopped_since = first.lat, first.lon, None
            vt.running, vt.progress, vt.last_stop_seq, vt.manual_halt, vt.speed = False, 0, 0, False, 0
            vt.internet, vt.gps_ok, vt.seals, vt.guard_alerts = True, True, {}, []
            db.commit()
            self._log(vt, "Train reset to origin (all history preserved)")
            return {"status": "SCHEDULED"}
        if action == "set_time_scale":
            self.time_scale = max(1.0, min(600.0, float(params.get("value", 90))))
            return {"time_scale": self.time_scale}
        raise WorkflowError(f"Unknown action {action}")


sim = Simulator()
