from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from . import models as m
from .common import WRITE_LOCK, audit, audit_material, event_material
from .db import get_db, iso
from .security import chain_hash, hash_password, require
from .serializers import user_dict

router = APIRouter(prefix="/api")


@router.get("/users")
def users(db: Session = Depends(get_db), _u=Depends(require("users.view"))):
    return [user_dict(u) for u in db.scalars(select(m.User).order_by(m.User.id)).all()]


@router.get("/roles")
def roles(db: Session = Depends(get_db), _u=Depends(require("view"))):
    return [{"id": r.id, "name": r.name, "label": r.label, "permissions": r.permissions} for r in db.scalars(select(m.Role)).all()]


class UserIn(BaseModel):
    username: str
    full_name: str
    role: str
    password: str
    email: str | None = None
    phone: str | None = None
    division: str | None = None
    badge_no: str | None = None


def _check_password(pw: str):
    if len(pw) < 10 or pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw):
        raise HTTPException(400, "Password must be ≥10 chars with upper, lower case and a digit")


@router.post("/users")
def create_user(body: UserIn, db: Session = Depends(get_db), admin=Depends(require("users.manage"))):
    role = db.scalars(select(m.Role).where(m.Role.name == body.role)).first()
    if not role:
        raise HTTPException(400, "Unknown role")
    if db.scalars(select(m.User).where(m.User.username == body.username)).first():
        raise HTTPException(409, "Username exists")
    _check_password(body.password)
    with WRITE_LOCK:
        u = m.User(username=body.username, full_name=body.full_name, role_id=role.id, password_hash=hash_password(body.password),
                   email=body.email, phone=body.phone, division=body.division, active=True)
        db.add(u)
        db.flush()
        if body.role in ("rpf", "dso"):
            db.add(m.SecurityOfficer(user_id=u.id, badge_no=body.badge_no or f"RPF-{u.id:05d}", division=body.division,
                                     on_duty=True, phone=body.phone, rank="Officer"))
        audit(db, "USER_CREATED", admin, "user", u.username, {"role": body.role})
        db.commit()
    return user_dict(u)


class UserPatch(BaseModel):
    role: str | None = None
    active: bool | None = None
    division: str | None = None
    password: str | None = None
    on_duty: bool | None = None


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, db: Session = Depends(get_db), admin=Depends(require("users.manage"))):
    u = db.get(m.User, user_id)
    if not u:
        raise HTTPException(404)
    if u.id == admin.id and body.active is False:
        raise HTTPException(409, "You cannot deactivate yourself")
    with WRITE_LOCK:
        changes = {}
        if body.role:
            r = db.scalars(select(m.Role).where(m.Role.name == body.role)).first()
            if not r:
                raise HTTPException(400, "Unknown role")
            u.role_id, changes["role"] = r.id, body.role
        if body.active is not None:
            u.active, changes["active"] = body.active, body.active
        if body.division is not None:
            u.division, changes["division"] = body.division, body.division
        if body.password:
            _check_password(body.password)
            u.password_hash, changes["password"] = hash_password(body.password), "reset"
        if body.on_duty is not None:
            o = db.scalars(select(m.SecurityOfficer).where(m.SecurityOfficer.user_id == u.id)).first()
            if o:
                o.on_duty, changes["on_duty"] = body.on_duty, body.on_duty
        audit(db, "USER_UPDATED", admin, "user", u.username, changes)
        db.commit()
        db.refresh(u)
    return user_dict(u)


@router.get("/audit")
def audit_logs(limit: int = 200, q: str = "", db: Session = Depends(get_db), _u=Depends(require("audit.view"))):
    stmt = select(m.AuditLog).order_by(m.AuditLog.id.desc()).limit(min(limit, 1000))
    rows = db.scalars(stmt).all()
    out = [{"id": r.id, "ts": iso(r.ts), "username": r.username, "action": r.action, "entity": r.entity,
            "entity_id": r.entity_id, "details": r.details, "ip": r.ip, "hash": r.hash[:16], "prev_hash": r.prev_hash[:16]}
           for r in rows]
    if q:
        ql = q.lower()
        out = [r for r in out if ql in r["action"].lower() or ql in (r["username"] or "").lower() or ql in (r["entity_id"] or "").lower()]
    return out


@router.get("/integrity/verify")
def verify_chains(db: Session = Depends(get_db), user=Depends(require("audit.view"))):
    """Recompute both hash chains end-to-end. Any edit of a historical row breaks the chain at that row."""
    def walk(rows, material):
        prev, broken = "GENESIS", None
        for r in rows:
            if r.prev_hash != prev or chain_hash(prev, material(r)) != r.hash:
                broken = r.id
                break
            prev = r.hash
        return {"records": len(rows), "intact": broken is None, "first_broken_id": broken, "head": prev[:16]}
    ev = walk(db.scalars(select(m.TamperEvent).order_by(m.TamperEvent.id)).all(), event_material)
    au = walk(db.scalars(select(m.AuditLog).order_by(m.AuditLog.id)).all(), audit_material)
    audit(db, "INTEGRITY_VERIFIED", user, "system", "chains", {"events_intact": ev["intact"], "audit_intact": au["intact"]})
    db.commit()
    return {"tamper_events": ev, "audit_logs": au}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _u=Depends(require("view"))):
    stored = {s.key: s.value for s in db.scalars(select(m.SystemSetting)).all()}
    return {k: stored.get(k, v) for k, v in config.DEFAULT_SETTINGS.items()}


@router.put("/settings")
def put_settings(body: dict, db: Session = Depends(get_db), admin=Depends(require("settings.manage"))):
    with WRITE_LOCK:
        for k, v in body.items():
            if k not in config.DEFAULT_SETTINGS:
                raise HTTPException(400, f"Unknown setting {k}")
            try:
                float(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{k} must be numeric")
            row = db.get(m.SystemSetting, k)
            if row:
                row.value = str(v)
            else:
                db.add(m.SystemSetting(key=k, value=str(v)))
        audit(db, "SETTINGS_UPDATED", admin, "settings", "system", body)
        db.commit()
    return get_settings(db)
