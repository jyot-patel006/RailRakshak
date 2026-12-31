"""Compact LoRa payload produced by firmware/seal_node is expanded after signature check."""
from app.pipeline import expand_compact


def test_expand_compact_cable_cut():
    ev = expand_compact({"d": "RRS-A-0001", "s": 42, "t": 1767182400, "e": "CC", "b": 87, "m": 3950, "f": 9})
    assert ev["device_id"] == "RRS-A-0001" and ev["type"] == "CABLE_CUT" and ev["seq"] == 42
    assert ev["cable_ok"] is False and ev["door_closed"] is True and ev["tamper_latched"] is True


def test_expand_compact_vibration_and_auth():
    ev = expand_compact({"d": "X", "s": 1, "t": 1, "e": "VA", "f": 0, "x": {"v": [0.35, 1.4, 4.5, 45]}})
    assert ev["features"] == {"rms_g": 0.35, "peak_g": 1.4, "dom_freq_hz": 4.5, "duration_s": 45}
    ev = expand_compact({"d": "X", "s": 2, "t": 1, "e": "AU", "f": 2, "x": {"ac": "AUTH-1", "at": "ab"}})
    assert ev["type"] == "AUTH_UNLOCK" and ev["auth_code"] == "AUTH-1" and ev["auth_token"] == "ab"


def test_full_payload_passes_through():
    ev = {"device_id": "X", "seq": 1, "type": "HEARTBEAT"}
    assert expand_compact(ev) is ev
