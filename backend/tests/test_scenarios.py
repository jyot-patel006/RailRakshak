"""End-to-end validation of the 18 required scenarios, through the public API.

Run:  cd backend && .venv/Scripts/python -m pytest -q
Uses a throw-away data directory; nothing touches the demo database.
Every result asserted here is produced by the real pipeline / rule engine —
nothing is hard-coded to succeed.
"""
import json
import os
import shutil
import sqlite3
import tempfile
import time

import pytest

TMP = os.environ["RR_DATA_DIR"]  # set by tests/conftest.py before the app is imported

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.security import hmac_hex  # noqa: E402

PW = "Rail@2026"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    shutil.rmtree(TMP, ignore_errors=True)


def login(c, user="admin"):
    r = c.post("/api/auth/login", json={"username": user, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def act(c, h, tid, action, wagon_id=None, **params):
    r = c.post(f"/api/sim/{tid}/action", headers=h, json={"action": action, "wagon_id": wagon_id, "params": params})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def wagon(c, h, wid):
    return c.get(f"/api/wagons/{wid}", headers=h).json()


def alerts(c, h, **q):
    return c.get("/api/alerts", headers=h, params=q).json()


def test_full_scenarios(client):
    c = client
    h = login(c)
    trains = c.get("/api/trains", headers=h).json()
    t1, t2 = trains[0], trains[1]
    w = [x["id"] for x in t1["wagons"]]

    # S6 — Authorized opening (train 2 halted at origin station, inside geofence)
    act(c, h, t2["id"], "install_seal")
    act(c, h, t2["id"], "activate")
    w2 = t2["wagons"][0]["id"]
    r = act(c, h, t2["id"], "authorized_unlock", w2)
    assert r["unlock"]["classification"] == "AUTHORIZED" and r["unlock"]["alert"] is None
    assert r["door"]["classification"] == "AUTHORIZED"
    assert wagon(c, h, w2)["status"]["color"] == "BLUE"

    # S1 / S12 — normal journey and normal vibration: no alerts
    act(c, h, t1["id"], "install_seal")
    act(c, h, t1["id"], "activate")
    assert all(x["status"]["code"] == "INTACT" for x in c.get(f"/api/trains/{t1['id']}", headers=h).json()["wagons"])
    act(c, h, t1["id"], "start_journey")
    res = act(c, h, t1["id"], "normal_movement")
    assert all(x["classification"] == "NORMAL" and x["alert"] is None for x in res["results"])
    assert alerts(c, h, train_id=t1["id"]) == []

    # S2 — unauthorized opening while moving outside station
    r = act(c, h, t1["id"], "unauthorized_open", w[0])
    assert r["classification"] == "TAMPER" and r["alert"]
    assert wagon(c, h, w[0])["status"]["color"] == "RED"

    # S3 — seal cable damage
    r = act(c, h, t1["id"], "tamper", w[1])
    a = c.get(f"/api/alerts", headers=h, params={"q": r["alert"]}).json()[0]
    assert a["alert_type"] == "SEAL_CABLE_CUT" and a["severity"] == "CRITICAL" and a["incident"]
    assert a["assigned_officer"] is not None and a["recommended_response"]

    # S15 — multiple simultaneous alerts are all recorded
    assert len(alerts(c, h, train_id=t1["id"], status="OPEN")) >= 2

    # S7/S8/S9 — tamper during network failure, local alert, then sync
    act(c, h, t1["id"], "disconnect_internet")
    r = act(c, h, t1["id"], "tamper", w[2])
    assert r["status"] == "stored_offline"
    st = c.get(f"/api/sim/{t1['id']}", headers=h).json()
    assert st["guard_alerts"] and st["flash"]["pending"] >= 1
    assert wagon(c, h, w[2])["status"]["code"] != "TAMPERED"  # server cannot know yet
    s = act(c, h, t1["id"], "restore_internet")
    assert s["accepted"] >= 1 and s["rejected"] == 0
    tl = wagon(c, h, w[2])
    assert tl["status"]["code"] == "TAMPERED"
    cut = [e for e in tl["timeline"] if e["event_type"] == "CABLE_CUT"][0]
    assert cut["buffered"] is True

    # Replay protection: re-sending stored messages yields duplicates only
    s = act(c, h, t1["id"], "resend_last")
    assert s["duplicates"] == s["received"] and s["accepted"] == 0

    # S10 — GPS loss: location falls back and is labelled
    act(c, h, t1["id"], "gps_off")
    r = act(c, h, t1["id"], "unauthorized_open", w[3])
    assert r["location_source"] in ("LAST_KNOWN", "GATEWAY_GPS")
    act(c, h, t1["id"], "gps_on")

    # S11 — low battery
    act(c, h, t1["id"], "low_battery", w[4], pct=12)
    lb = alerts(c, h, train_id=t1["id"], severity="LOW")
    assert any(x["alert_type"] == "LOW_BATTERY" for x in lb)
    assert wagon(c, h, w[4])["status"]["color"] == "YELLOW"

    # S4 + S14 — forced removal, then checkpoint finds the seal missing
    act(c, h, t1["id"], "seal_removal", w[5])
    # S5 — seal replacement (counterfeit): message authentication fails
    r = act(c, h, t1["id"], "seal_replacement", w[6])
    assert r["status"] == "flagged"
    # S13 — RFID checkpoint verification (no random misses)
    res = act(c, h, t1["id"], "checkpoint_scan", miss_rate=0)
    by = {x["wagon"]: x["result"] for x in res["results"]}
    nums = {x["id"]: x["number"] for x in t1["wagons"]}
    assert by[nums[w[5]]] == "MISSING"
    assert by[nums[w[6]]] == "SEAL_MISMATCH"
    assert by[nums[w[7]]] == "VERIFIED"
    assert wagon(c, h, w[5])["status"]["color"] == "PURPLE"

    # Missed read vs missing: intact seal not read while device alive -> MISSED_READ, never MISSING
    res = act(c, h, t1["id"], "checkpoint_scan", miss_rate=1.0)
    by = {x["wagon"]: x["result"] for x in res["results"]}
    assert res["reader_fault"] is True  # 0% read rate: reader fault, not mass theft
    assert by[nums[w[7]]] == "READER_FAULT"          # healthy seal: reader blamed, no alert
    assert by[nums[w[5]]] == "NOT_VERIFIED"          # removed seal: still escalated despite reader fault

    # Suspicious handling while stationary outside station -> ORANGE, not RED
    r = act(c, h, t1["id"], "suspicious_stop", w[8])
    assert r["classification"] in ("SUSPICIOUS", "INFO")  # INFO only if the train happens to be in a station
    act(c, h, t1["id"], "resume")

    # S17 — device restart keeps sequence and tamper latch
    r = act(c, h, t1["id"], "device_restart", w[1])
    assert r["classification"] == "TAMPER"

    # S16 — escalation of unacknowledged alerts
    c.put("/api/settings", headers=h, json={"escalation_l1_s": 0, "escalation_l2_s": 9999})
    from app.db import SessionLocal
    from app.workers import escalate
    with SessionLocal() as db:
        escalate(db)
        db.commit()
    esc = [x for x in alerts(c, h, status="OPEN") if x["escalation_level"] >= 1]
    assert esc

    # Incident workflow
    inc = c.get("/api/incidents", headers=h).json()[0]
    aid = inc["alert"]["id"]
    assert c.post(f"/api/alerts/{aid}/ack", headers=h).status_code == 200
    for stt in ("INVESTIGATING",):
        assert c.post(f"/api/incidents/{inc['id']}/transition", headers=h, json={"status": stt, "note": "on site"}).status_code == 200
    up = c.post(f"/api/incidents/{inc['id']}/evidence", headers=h, data={"note": "door photo"},
                files={"file": ("photo.jpg", b"\xff\xd8fakejpeg", "image/jpeg")})
    assert up.status_code == 200 and len(up.json()["sha256"]) == 64
    r = c.post(f"/api/incidents/{inc['id']}/transition", headers=h,
               json={"status": "RESOLVED", "note": "cargo verified", "outcome": "ATTEMPT_PREVENTED", "protected_value_inr": 500000})
    assert r.json()["status"] == "RESOLVED"
    assert c.post(f"/api/incidents/{inc['id']}/transition", headers=h, json={"status": "INVESTIGATING"}).status_code == 409
    pdf = c.get(f"/api/incidents/{inc['id']}/report.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    # S18 — journey completion and seal reuse after inspection; history preserved
    tampered_seal = wagon(c, h, w[1])["seal"]["id"]
    act(c, h, t1["id"], "complete_journey")
    s = c.get(f"/api/seals/{tampered_seal}", headers=h).json()
    assert s["status"] == "INSPECTION" and s["tamper_latched"] is True
    s = c.post(f"/api/seals/{tampered_seal}/inspect", headers=h, json={"passed": True, "notes": "loop replaced"}).json()
    assert s["status"] == "AVAILABLE"
    s = c.get(f"/api/seals/{tampered_seal}", headers=h).json()
    assert s["tamper_history"] is True  # prior tampering still on record

    # Integrity: chains intact, and the DB refuses to rewrite history
    v = c.get("/api/integrity/verify", headers=h).json()

    assert v["tamper_events"]["intact"] and v["audit_logs"]["intact"]
    con = sqlite3.connect(os.path.join(TMP, "railrakshak.db"))
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE tamper_events SET classification='INFO' WHERE id=1")
    con.close()

    # Reports
    for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        rr = c.get("/api/reports/weekly_theft", headers=h, params={"fmt": fmt})
        assert rr.status_code == 200 and rr.content[:len(magic)] == magic


def test_http_ingestion_and_auth(client):
    """External device path: signed HTTP envelope, replay, forgery, RBAC."""
    c = client
    h = login(c)
    con = sqlite3.connect(os.path.join(TMP, "railrakshak.db"))
    uid, key, last = con.execute("SELECT device_uid, secret_hex, last_seq FROM devices WHERE kind='SEAL_NODE' ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    seq = (last if last is not None else -1) + 1
    raw = json.dumps({"device_id": uid, "seq": seq, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      "type": "HEARTBEAT", "battery_pct": 88}, separators=(",", ":"))
    env = {"payload": raw, "sig": hmac_hex(key, raw)}
    assert c.post("/api/ingest/event", json=env).json()["status"] == "accepted"
    assert c.post("/api/ingest/event", json=env).json()["status"] == "duplicate"
    forged = {"payload": raw.replace('"seq":%d' % seq, '"seq":%d' % (seq + 1)), "sig": env["sig"]}
    assert c.post("/api/ingest/event", json=forged).json()["status"] == "flagged"
    # RBAC: a guard cannot run the simulator or manage users
    g = login(c, "guard.cont")
    assert c.post("/api/sim/1/action", headers=g, json={"action": "tamper", "wagon_id": 1}).status_code == 403
    assert c.post("/api/users", headers=g, json={}).status_code in (403, 422)
    assert c.get("/api/dashboard/summary").status_code == 401


def test_authorization_rules(client):
    """Four-eyes approval, single-use and code-required removal."""
    c = client
    h_sm = login(c, "sm.kota")
    h_dso = login(c, "dso.delhi")
    seal = next(s for s in c.get("/api/seals", headers=h_dso).json() if s["wagon"])
    st = c.get("/api/stations", headers=h_dso).json()[0]
    au = c.post("/api/authorizations", headers=h_sm, json={"seal_id": seal["id"], "station_id": st["id"], "reason": "test"}).json()
    # requester cannot approve own request
    assert c.post(f"/api/authorizations/{au['id']}/decide", headers=h_sm, json={"approve": True}).status_code == 403
    # removal without a code is refused even for an approver
    assert c.post(f"/api/seals/{seal['id']}/remove", headers=h_dso, json={"reason": "x"}).status_code == 403
    # removal with a pending (unapproved) code is refused
    assert c.post(f"/api/seals/{seal['id']}/remove", headers=h_dso, json={"reason": "x", "authorization_code": au["code"]}).status_code == 409
    assert c.post(f"/api/authorizations/{au['id']}/decide", headers=h_dso, json={"approve": True}).status_code == 200
    # an approved request can no longer be rejected
    assert c.post(f"/api/authorizations/{au['id']}/decide", headers=h_dso, json={"approve": False}).status_code == 409
    assert c.post(f"/api/seals/{seal['id']}/remove", headers=h_dso, json={"reason": "x", "authorization_code": au["code"]}).status_code == 200
