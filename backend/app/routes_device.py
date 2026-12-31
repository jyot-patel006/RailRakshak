"""Device-facing and field-facing endpoints.

/api/ingest/*      — seal nodes and train gateways (authenticated per message by HMAC, no user session)
/api/checkpoints/* — RFID portals / handheld readers
/api/mobile/*      — RPF officer application
/api/sim/*         — virtual IoT simulator (SIMULATED hardware)
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .checkpoint import manual_verification, process_pass
from .db import get_db
from .pipeline import ingest, ingest_batch
from .security import require
from .services import WorkflowError

router = APIRouter(prefix="/api")


class Envelope(BaseModel):
    payload: str
    sig: str
    gw: dict | None = None
    buffered: bool | None = None


@router.post("/ingest/event")
def ingest_one(env: Envelope, db: Session = Depends(get_db)):
    r = ingest(db, env.model_dump(exclude_none=True), via="HTTP")
    if r["status"] == "rejected":
        raise HTTPException(422, r)
    return r


class Batch(BaseModel):
    source_uid: str
    events: list[Envelope]


@router.post("/ingest/batch")
def ingest_many(b: Batch, db: Session = Depends(get_db)):
    if len(b.events) > 5000:
        raise HTTPException(413, "Batch too large")
    return ingest_batch(db, [e.model_dump(exclude_none=True) for e in b.events], source_uid=b.source_uid, via="HTTP",
                        simulated=False)["summary"]


class PassIn(BaseModel):
    reader_uid: str
    train_id: int
    reader_ok: bool = True
    reads: list[dict]


@router.post("/checkpoints/pass")
def checkpoint_pass(body: PassIn, db: Session = Depends(get_db), user=Depends(require("checkpoint.verify"))):
    r = process_pass(db, body.reader_uid, body.train_id, body.reads, body.reader_ok, user, simulated=False)
    if "error" in r:
        raise HTTPException(404, r["error"])
    return r


class VerifyIn(BaseModel):
    wagon_number: str
    observed: str = "INTACT"  # INTACT | DAMAGED | ABSENT
    read: dict | None = None  # {seal_uid, ctr, cmac} from NFC tap
    lat: float | None = None
    lon: float | None = None
    note: str = ""
    client_ref: str | None = None  # offline queue idempotency key


@router.post("/mobile/verify")
def mobile_verify(body: VerifyIn, db: Session = Depends(get_db), user=Depends(require("checkpoint.verify"))):
    if body.client_ref:
        exists = db.scalars(select(m.AuditLog).where(m.AuditLog.action == "MOBILE_REF", m.AuditLog.entity_id == body.client_ref)).first()
        if exists:
            return {"result": "DUPLICATE", "detail": "Already synchronised"}
    w = db.scalars(select(m.Wagon).where(m.Wagon.number == body.wagon_number)).first()
    if not w:
        raise HTTPException(404, "Unknown wagon number")
    if body.observed not in ("INTACT", "DAMAGED", "ABSENT"):
        raise HTTPException(400, "observed must be INTACT, DAMAGED or ABSENT")
    r = manual_verification(db, w, body.observed, body.read, user, body.lat, body.lon, body.note)
    if body.client_ref:
        from .common import audit
        audit(db, "MOBILE_REF", user, "mobile", body.client_ref)
        db.commit()
    return r


@router.get("/mobile/lookup")
def lookup(code: str, db: Session = Depends(get_db), _u=Depends(require("view"))):
    """Resolve a scanned QR (seal serial), NFC UID or wagon number to a wagon."""
    from .serializers import wagon_dict
    code = code.strip()
    s = db.scalars(select(m.Seal).where((m.Seal.serial == code) | (m.Seal.seal_uid == code.upper()))).first()
    if s:
        a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == s.id, m.SealAssignment.active.is_(True))).first()
        if a:
            return wagon_dict(db, db.get(m.Wagon, a.wagon_id)) | {"matched_by": "seal"}
        return {"matched_by": "seal", "seal_only": {"serial": s.serial, "status": s.status}}
    w = db.scalars(select(m.Wagon).where(m.Wagon.number == code)).first()
    if w:
        return wagon_dict(db, w) | {"matched_by": "wagon"}
    raise HTTPException(404, "No seal or wagon matches this code")


# ------------------------------------------------------------------ simulator
@router.get("/sim/trains")
def sim_trains(_u=Depends(require("view"))):
    from .simulator import sim
    return [sim.state(tid) for tid in sim.trains]


@router.get("/sim/{train_id}")
def sim_state(train_id: int, _u=Depends(require("view"))):
    from .simulator import sim
    s = sim.state(train_id)
    if s is None:
        raise HTTPException(404, "Train not simulator-enabled")
    return s


class SimAction(BaseModel):
    action: str
    wagon_id: int | None = None
    params: dict | None = None


@router.post("/sim/{train_id}/action")
def sim_action(train_id: int, body: SimAction, db: Session = Depends(get_db), user=Depends(require("simulator"))):
    from .simulator import sim
    try:
        res = sim.action(db, train_id, body.action, user, body.wagon_id, body.params)
    except WorkflowError as e:
        raise HTTPException(409, str(e))
    return {"result": res, "state": sim.state(train_id)}


@router.get("/sim/tag-tap/{wagon_id}")
def sim_tag(wagon_id: int, _u=Depends(require("checkpoint.verify"))):
    """SIMULATED NFC tap: returns the SUN message a phone would read from this wagon's seal tag."""
    from .simulator import sim
    r = sim.tag_tap(wagon_id)
    if r is None:
        raise HTTPException(404, "No simulated seal tag present on this wagon (removed or not installed)")
    return r
