"""Stand-alone external device emulator.

Proves the hardware path end-to-end without the in-process simulator: it signs
messages exactly like firmware/seal_node does and posts them to the public
ingestion endpoint (or prints the LoRa frame).

Usage:
  python tools/device_emulator.py --device RRS-A-0040 --key <hex> --type HEARTBEAT --seq 1
  python tools/device_emulator.py --device RRS-A-0040 --key <hex> --type CABLE_CUT --seq 2 --replay
Get a device key from "Register seal" in the console (shown once).
"""
import argparse
import hashlib
import hmac
import json
import time
import urllib.request


def frame(device, key, seq, etype, extra):
    body = {"device_id": device, "seq": seq, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "type": etype,
            "battery_pct": 88, "cable_ok": etype != "CABLE_CUT", "door_closed": etype != "DOOR_OPEN",
            "enclosure_closed": True, "fw": "emulator", **extra}
    payload = json.dumps(body, separators=(",", ":"))
    sig = hmac.new(bytes.fromhex(key), payload.encode(), hashlib.sha256).hexdigest()
    return payload, sig


def post(url, env):
    req = urllib.request.Request(url, data=json.dumps(env).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req).read())
    except urllib.error.HTTPError as e:
        return {"http": e.code, "body": e.read().decode()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000/api/ingest/event")
    ap.add_argument("--device", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--seq", type=int, required=True)
    ap.add_argument("--type", default="HEARTBEAT")
    ap.add_argument("--replay", action="store_true", help="send the same signed message twice")
    ap.add_argument("--lora", action="store_true", help="print the on-air LoRa frame instead of posting")
    a = ap.parse_args()
    payload, sig = frame(a.device, a.key, a.seq, a.type, {})
    if a.lora:
        print(f"{payload}|{sig}  ({len(payload) + 65} bytes; LoRa max 255)")
    else:
        env = {"payload": payload, "sig": sig}
        print("first :", post(a.api, env))
        if a.replay:
            print("replay:", post(a.api, env))
