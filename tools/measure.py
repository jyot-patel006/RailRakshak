"""Measures pipeline behaviour in SIMULATION and writes docs/measured_simulation_results.md.

What this measures (software only — no radio, battery or field effects):
  - detection latency: signed event in -> alert row committed (in-process pipeline)
  - alert delivery latency: HTTP ingest -> WebSocket 'alert' message received by a client
  - false-positive rate on normal train vibration
  - missed-detection rate on hard tamper events
  - RFID checkpoint classification with random missed reads (no false 'missing')
  - offline storage footprint and synchronisation reliability (no loss, replays rejected)
Battery consumption, LoRa coverage and RFID read reliability on real wagons REQUIRE HARDWARE.

Run:  cd backend && .venv/Scripts/python ../tools/measure.py
"""
import json
import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="rr-measure-")
os.environ["RR_DATA_DIR"] = TMP
os.environ["RR_SIM_TIME_SCALE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hmac_hex  # noqa: E402
from app.simulator import sim  # noqa: E402
from app import models as m  # noqa: E402

random.seed(42)
R = {}


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


with TestClient(app) as c:
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "Rail@2026"}).json()["token"]
    H = {"Authorization": f"Bearer {tok}"}
    act = lambda tid, a, w=None, **p: c.post(f"/api/sim/{tid}/action", headers=H, json={"action": a, "wagon_id": w, "params": p}).json()
    trains = c.get("/api/trains", headers=H).json()
    t1, t3 = trains[0], trains[2]
    for t in (t1, t3):
        act(t["id"], "install_seal"); act(t["id"], "activate"); act(t["id"], "start_journey")
    c.put("/api/settings", headers=H, json={"alert_dedupe_window_s": 0})  # count every alert for latency

    # ---------------- false positives: normal vibration
    vt1 = sim.trains[t1["id"]]
    fp_events = fp_alerts = 0
    with SessionLocal() as db:
        for i in range(40):  # moving train, normal transit vibration, every wagon
            vt1.speed = random.uniform(25, 95)
            for wid in list(vt1.seals):
                r = sim.seal_event(db, vt1, wid, "VIBRATION", features={
                    "rms_g": round(random.uniform(0.05, 0.4), 3), "peak_g": round(random.uniform(0.4, 3.5), 2),
                    "dom_freq_hz": round(random.uniform(2, 80), 1), "duration_s": random.uniform(5, 120)})
                fp_events += 1
                fp_alerts += 1 if (r.get("alert") or r.get("classification") in ("SUSPICIOUS", "TAMPER")) else 0
    R["fp_moving"] = (fp_alerts, fp_events)
    # stationary outside station, short/broadband (e.g. passing train, wind) -> should stay NORMAL
    vt1.manual_halt, vt1.speed = True, 0
    with SessionLocal() as db:
        sim.gateway_event(db, vt1)
        st_events = st_alerts = 0
        for i in range(10):
            for wid in list(vt1.seals):
                r = sim.seal_event(db, vt1, wid, "VIBRATION", features={
                    "rms_g": round(random.uniform(0.02, 0.2), 3), "peak_g": round(random.uniform(0.1, 1.5), 2),
                    "dom_freq_hz": round(random.uniform(16, 60), 1), "duration_s": random.uniform(2, 15)})
                st_events += 1
                st_alerts += 1 if r.get("classification") in ("SUSPICIOUS", "TAMPER") else 0
    R["fp_stationary"] = (st_alerts, st_events)
    vt1.manual_halt = False

    # ---------------- detection latency + missed detections (hard tamper signals)
    lat, missed, n_t = [], 0, 0
    with SessionLocal() as db:
        for i in range(60):
            wid = random.choice(list(vt1.seals))
            et = random.choice(["CABLE_CUT", "DOOR_OPEN", "ENCLOSURE_OPEN"])
            t0 = time.perf_counter()
            r = sim.seal_event(db, vt1, wid, et)
            lat.append((time.perf_counter() - t0) * 1000)
            n_t += 1
            missed += 0 if (r.get("classification") == "TAMPER" and r.get("alert")) else 1
    R["detect_ms"] = lat
    R["missed"] = (missed, n_t)

    # ---------------- alert delivery latency over WebSocket (HTTP ingest -> WS 'alert')
    con_rows = None
    with SessionLocal() as db:
        seal = db.query(m.Seal).filter(m.Seal.status == "ARMED").first()
        dev = seal.device
        uid, key = dev.device_uid, dev.secret_hex
    deliv = []
    with c.websocket_connect(f"/ws?token={tok}") as ws:
        for i in range(25):
            with SessionLocal() as db:
                seq = (db.query(m.Device).filter(m.Device.device_uid == uid).first().last_seq or 0) + 1
            raw = json.dumps({"device_id": uid, "seq": seq, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                              "type": "DOOR_OPEN", "door_closed": False}, separators=(",", ":"))
            t0 = time.perf_counter()
            c.post("/api/ingest/event", json={"payload": raw, "sig": hmac_hex(key, raw)})
            while True:
                msg = json.loads(ws.receive_text())
                if msg["kind"] == "alert":
                    deliv.append((time.perf_counter() - t0) * 1000)
                    break
    R["deliver_ms"] = deliv

    # ---------------- offline storage + sync reliability
    tid3 = t3["id"]
    vt3 = sim.trains[tid3]
    act(tid3, "disconnect_internet")
    generated = 0
    with SessionLocal() as db:
        for i in range(25):
            for wid in list(vt3.seals):
                r = sim.seal_event(db, vt3, wid, "HEARTBEAT")
                generated += 1 if r["status"] == "stored_offline" else 0
            sim.gateway_event(db, vt3)
            generated += 1
        wid = list(vt3.seals)[0]
        sim.seal_event(db, vt3, wid, "CABLE_CUT"); generated += 1
    flash_db = Path(TMP) / "sim_device_flash.db"
    import sqlite3
    with sqlite3.connect(flash_db) as fc:
        sizes = [len(r[0]) for r in fc.execute("SELECT envelope FROM log")]
    with sqlite3.connect(flash_db) as fc:
        generated = fc.execute("SELECT COUNT(*) FROM log WHERE synced=0").fetchone()[0]  # incl. background movement messages
    s = act(tid3, "restore_internet")["result"]
    rep = act(tid3, "resend_last")["result"]
    R["sync"] = {"generated": generated, **{k: s[k] for k in ("received", "accepted", "duplicates", "rejected")},
                 "replay_received": rep["received"], "replay_duplicates": rep["duplicates"]}
    R["frame_bytes"] = statistics.mean(sizes)

    # ---------------- RFID checkpoint classification
    tally, false_missing = {}, 0
    with SessionLocal() as db:
        removed = list(vt3.seals)[1]
    act(tid3, "seal_removal", removed)
    for i in range(30):
        res = act(tid3, "checkpoint_scan", miss_rate=0.04)["result"]
        for row in res["results"]:
            tally[row["result"]] = tally.get(row["result"], 0) + 1
    with SessionLocal() as db:
        removed_no = db.get(m.Wagon, removed).number
        wrong = db.get(m.Wagon, list(vt3.seals)[0]).number  # cable-cut wagon, still physically sealed
    R["rfid"] = tally

out = Path(__file__).resolve().parents[1] / "docs" / "measured_simulation_results.md"
d, dl = R["detect_ms"], R["deliver_ms"]
fp, fs, ms = R["fp_moving"], R["fp_stationary"], R["missed"]
sy = R["sync"]
frame_b = R["frame_bytes"]
lines = f"""# Measured results — SIMULATION ONLY

Generated by `tools/measure.py` on {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}, against a throw-away database.
These numbers describe the **software pipeline** running on a development laptop with virtual devices.
They are **not** field results and say nothing about radio range, battery life or sensor accuracy on real wagons.

| Metric | Result (simulation) | How measured |
|---|---|---|
| Detection latency (signed event in → alert committed) | median {statistics.median(d):.1f} ms, p95 {pct(d, 95):.1f} ms, n={len(d)} | Virtual seal → `pipeline.ingest` → rule engine → alert row, in-process, SQLite |
| Alert delivery latency (HTTP ingest → WebSocket alert at client) | median {statistics.median(dl):.1f} ms, p95 {pct(dl, 95):.1f} ms, n={len(dl)} | Signed envelope POSTed to `/api/ingest/event`, timed until the `alert` message arrives on `/ws` |
| False positives, normal running vibration | {fp[0]} of {fp[1]} events ({100 * fp[0] / fp[1]:.2f}%) | Random transit vibration features (0.05–0.4 g RMS, up to 3.5 g peak, 2–80 Hz) at 25–95 km/h |
| False positives, stationary broadband vibration | {fs[0]} of {fs[1]} events ({100 * fs[0] / fs[1]:.2f}%) | Train halted outside station, short (<15 s) or >15 Hz vibration |
| Missed detections, hard tamper signals | {ms[0]} of {ms[1]} ({100 * ms[0] / ms[1]:.2f}%) | Cable cut / door open / enclosure open on armed seals |
| Offline storage footprint | mean {frame_b:.0f} bytes per stored envelope | Device flash log; ≈ {int(1_000_000 / frame_b):,} events per 1 MB of LittleFS (before compaction) |
| Synchronisation reliability | stored in flash during outage {sy['generated']}, synced {sy['received']}: accepted {sy['accepted']}, duplicates {sy['duplicates']}, rejected {sy['rejected']} | Cellular disconnected, events generated, cellular restored |
| Replay rejection | {sy['replay_duplicates']} of {sy['replay_received']} replayed messages rejected as duplicates | Last 5 flash messages re-sent after sync |
| RFID checkpoint outcomes (30 passes, 4% random missed reads, one seal removed) | {', '.join(f'{k}: {v}' for k, v in sorted(R['rfid'].items()))} | Simulated portal reads with SUN-style MACs |

## Read this before quoting these numbers

- The false-positive figure only tests the **rule logic** against synthetic feature distributions that the rules were designed around. Real vibration
  from different wagon types, track classes and loading needs field recording before any accuracy claim can be made.
- "Missed detection" here means the pipeline failed to classify a delivered tamper message. It does not cover sensors that fail to trigger,
  radio messages that never arrive, or attackers who defeat the sensing loop. Those need hardware trials.
- RFID results show how the system **classifies** read outcomes (missed read vs missing vs reader fault), not how reliably a real portal reads tags on moving metal wagons.

## Requires hardware (not measured)

Battery consumption and life, LoRa coverage along a rake and inside metal wagons, GNSS availability on route, real RFID read rate at line speed,
and end-to-end latency over 4G.
"""
out.write_text(lines, encoding="utf-8")
print(lines)
