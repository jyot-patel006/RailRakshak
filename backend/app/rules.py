"""Rule-based detection engine (MVP).

Design principles
- A physical-state change on an ARMED seal (cable continuity, reed switch,
  enclosure switch, mount switch) is a hard signal -> TAMPER.
- Vibration alone is a soft signal. While the train is moving, vibration is
  expected and is classified NORMAL. Only vibration that matches a
  manual-handling signature while the train is stationary *outside* a
  station geofence becomes SUSPICIOUS (orange), never TAMPER by itself.
- Openings inside a station geofence with a valid signed authorization are
  AUTHORIZED; anything else is escalated by location.
"""
from dataclasses import dataclass, field

from .db import utcnow

RECOMMENDED = {
    "SEAL_CABLE_CUT": "Dispatch nearest RPF escort/post. Inform Guard to inspect wagon at next stop. Preserve seal for forensic inspection.",
    "UNAUTHORIZED_OPENING": "Alert Guard/Train Manager immediately. Request controlled stop at next station; RPF to verify cargo against consignment.",
    "UNAUTHORIZED_OPENING_OUTSIDE_STATION": "CRITICAL: opening outside station limits. Contact section controller for location, dispatch nearest RPF mobile team, alert Guard.",
    "ENCLOSURE_TAMPER": "Seal electronics opened. Treat seal as compromised; RPF to inspect and replace seal under authorization.",
    "FORCED_REMOVAL": "Seal forcibly removed. Dispatch RPF; verify wagon door and cargo; record evidence photos.",
    "SEAL_AUTH_FAILURE": "Message failed cryptographic verification — possible counterfeit or replaced seal. Physically verify seal ID at next checkpoint.",
    "SEAL_REPLACED": "Seal on wagon does not match the assigned seal. Hold wagon at station, verify cargo, collect evidence.",
    "SEAL_MISSING": "Seal not detected and device silent. Physically inspect wagon; treat as potential theft until verified.",
    "SEAL_NOT_VERIFIED": "Checkpoint could not read seal while reader was healthy. Request handheld/mobile re-verification at next halt.",
    "SUSPICIOUS_ACTIVITY": "Handling-like vibration while train stationary outside station. Ask Guard to observe; consider RPF patrol at location.",
    "UNUSUAL_STOPPAGE": "Unscheduled stop outside station limits. Monitor seals on this rake; inform section controller.",
    "SEAL_COMM_LOST": "Seal stopped reporting while the train gateway is online. Verify seal physically at next halt.",
    "UNAUTHORIZED_UNLOCK_ATTEMPT": "Unlock attempted with invalid/expired authorization. Verify identity of staff at wagon.",
    "LOW_BATTERY": "Schedule battery replacement/charging at destination depot.",
    "READER_FAULT": "Checkpoint reader failed health checks. Raise maintenance ticket; verify seals by handheld reader.",
}

SEVERITY_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


@dataclass
class AlertSpec:
    alert_type: str
    severity: str
    title: str


@dataclass
class Decision:
    classification: str  # INFO | NORMAL | SUSPICIOUS | TAMPER | AUTHORIZED
    seal_status: str | None = None
    alert: AlertSpec | None = None
    detail: str = ""
    extra: dict = field(default_factory=dict)


def _armed(seal):
    return seal is not None and seal.status in ("ARMED", "SUSPICIOUS", "TAMPERED", "MISSING")


def manual_handling_signature(f: dict) -> bool:
    """Heuristic for 'someone is working on this door' vs. rolling-stock vibration.

    Transit vibration: broadband, typically higher dominant frequency, continuous.
    Manual handling (prying, cutting, levering): low-frequency bursts (1-15 Hz),
    moderate peaks (0.2-3 g), sustained for tens of seconds while stationary.
    Thresholds are placeholders to be calibrated with field data.
    """
    try:
        return (1.0 <= float(f.get("dom_freq_hz", 0)) <= 15.0 and 0.2 <= float(f.get("peak_g", 0)) <= 3.0
                and float(f.get("duration_s", 0)) >= 20)
    except (TypeError, ValueError):
        return False


def evaluate(etype: str, ev: dict, seal, speed_kmh: float, in_station: bool, station_name: str | None,
             auth_ok: bool, stationary_kmh: float) -> Decision:
    speed = float(speed_kmh or 0)
    moving = speed >= stationary_kmh
    where = f"inside {station_name} limits" if in_station else (f"near {station_name}" if station_name else "location unknown")
    authorized_open = seal is not None and seal.status == "AUTHORIZED_OPEN"

    if etype == "SEAL_INSTALLED":
        return Decision("INFO", "INSTALLED", detail="Seal installed and bound to wagon")
    if etype == "ARMED":
        if ev.get("cable_ok") is False or ev.get("door_closed") is False:
            return Decision("INFO", None, detail="Arming refused: cable open or door not closed")
        return Decision("INFO", "ARMED", detail="Seal armed — monitoring active")
    if etype == "AUTH_UNLOCK":
        if auth_ok:
            return Decision("AUTHORIZED", "AUTHORIZED_OPEN", detail=f"Authorized unlock {ev.get('auth_code')} {where}")
        return Decision("TAMPER", None, AlertSpec("UNAUTHORIZED_UNLOCK_ATTEMPT", "HIGH",
                        "Unlock attempt with invalid authorization"), detail="Authorization token rejected")
    if etype in ("DOOR_OPEN", "CABLE_CUT"):
        if authorized_open:
            return Decision("AUTHORIZED", None, detail=f"{etype} during authorized opening {where}")
        if not _armed(seal):
            return Decision("INFO", None, detail=f"{etype} while seal not armed")
        if etype == "CABLE_CUT":
            return Decision("TAMPER", "TAMPERED", AlertSpec("SEAL_CABLE_CUT", "CRITICAL",
                            f"Seal cable cut — continuity lost {where}"), detail="Conductive loop open")
        if in_station:
            return Decision("TAMPER", "TAMPERED", AlertSpec("UNAUTHORIZED_OPENING", "HIGH",
                            f"Unauthorized door opening {where}"), detail="Reed switch open without authorization")
        return Decision("TAMPER", "TAMPERED", AlertSpec("UNAUTHORIZED_OPENING_OUTSIDE_STATION", "CRITICAL",
                        f"Door opened outside station limits ({where})"), detail="Reed switch open outside geofence")
    if etype == "DOOR_CLOSED":
        return Decision("AUTHORIZED" if authorized_open else "INFO", None, detail="Door closed")
    if etype == "ENCLOSURE_OPEN":
        return Decision("TAMPER", "TAMPERED", AlertSpec("ENCLOSURE_TAMPER", "CRITICAL",
                        f"Seal enclosure opened {where}"), detail="Enclosure tamper switch released")
    if etype == "FORCED_REMOVAL":
        if authorized_open:
            return Decision("AUTHORIZED", None, detail="Seal removed during authorized opening")
        return Decision("TAMPER", "TAMPERED", AlertSpec("FORCED_REMOVAL", "CRITICAL",
                        f"Seal forcibly removed {where}"), detail="Mount switch released with shock signature")
    if etype in ("VIBRATION", "VIBRATION_ANOMALY"):
        f = ev.get("features") or {}
        if moving:
            return Decision("NORMAL", None, detail=f"Vibration while moving at {speed:.0f} km/h — classified as normal transit")
        if in_station:
            return Decision("INFO", None, detail="Vibration while halted at station (loading/shunting) — no alert")
        if manual_handling_signature(f):
            new = None if (seal and seal.status in ("TAMPERED", "MISSING")) else "SUSPICIOUS"
            return Decision("SUSPICIOUS", new, AlertSpec("SUSPICIOUS_ACTIVITY", "MEDIUM",
                            f"Handling-like vibration while stationary {where}"),
                            detail=f"Manual-handling signature: {f}")
        return Decision("NORMAL", None, detail="Short/broadband vibration while stationary — below suspicion threshold")
    if etype == "LOW_BATTERY":
        return Decision("INFO", None, AlertSpec("LOW_BATTERY", "LOW", f"Seal battery low ({ev.get('battery_pct')}%)"),
                        detail="Battery below threshold")
    if etype == "BOOT":
        latched = bool(ev.get("tamper_latched"))
        return Decision("TAMPER" if latched else "INFO", None,
                        detail=f"Device restart (reason={ev.get('reset_reason', 'unknown')}); tamper latch={'SET' if latched else 'clear'}")
    if etype in ("GPS_LOST", "GPS_RESTORED"):
        return Decision("INFO", None, detail=etype.replace("_", " ").title())
    return Decision("INFO", None, detail=f"Event {etype}")


def is_moving(train, threshold):
    return train is not None and (train.speed_kmh or 0) >= threshold


def now():
    return utcnow()
