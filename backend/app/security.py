"""Authentication, RBAC, device/message authentication and hash chaining."""
import hashlib
import hmac
import json
import os
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from . import config
from .db import get_db, utcnow

# ---------------------------------------------------------------- roles & permissions
ALL = "*"
ROLE_DEFS = {
    "admin": ("System Administrator", [ALL]),
    "dso": ("Divisional Security Officer", [
        "view", "alerts.ack", "alerts.assign", "incidents.manage", "authorizations.approve",
        "authorizations.request", "seals.manage", "seals.install", "seals.remove", "checkpoint.verify",
        "reports", "analytics", "users.view", "simulator", "devices.view", "audit.view"]),
    "rpf": ("RPF Officer", [
        "view", "alerts.ack", "incidents.manage", "seals.install", "seals.remove", "checkpoint.verify",
        "authorizations.request", "devices.view"]),
    "station_master": ("Station Master", [
        "view", "authorizations.request", "authorizations.approve", "checkpoint.verify", "seals.install",
        "seals.remove", "devices.view"]),
    "guard": ("Guard / Train Manager", ["view", "alerts.ack", "checkpoint.verify"]),
    "maintenance": ("Maintenance Engineer", [
        "view", "devices.view", "devices.manage", "seals.manage", "seals.inspect", "firmware", "reports"]),
    "control_room": ("Control Room Operator", [
        "view", "alerts.ack", "alerts.assign", "incidents.manage", "reports", "analytics", "simulator",
        "devices.view", "checkpoint.verify"]),
}


def has_perm(user, perm: str) -> bool:
    perms = user.role.permissions or []
    return ALL in perms or perm in perms


# ---------------------------------------------------------------- passwords (PBKDF2, stdlib)
_ITER = 210_000  # OWASP 2023+ guidance for PBKDF2-HMAC-SHA512


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, _ITER)
    return f"pbkdf2_sha512${_ITER}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, it, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha512", password.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(dk.hex(), digest)
    except Exception:
        return False


# ---------------------------------------------------------------- JWT
def create_token(user) -> str:
    payload = {"sub": str(user.id), "role": user.role.name, "exp": utcnow() + timedelta(minutes=config.JWT_TTL_MIN)}
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])


def current_user(request: Request, db: Session = Depends(get_db)):
    from .models import User
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else request.query_params.get("token")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        data = decode_token(token)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, int(data["sub"]))
    if not user or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive")
    return user


def require(perm: str):
    def dep(user=Depends(current_user)):
        if not has_perm(user, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Permission '{perm}' required")
        return user
    return dep


# ---------------------------------------------------------------- message authentication
def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def hmac_hex(key_hex: str, message: str) -> str:
    return hmac.new(bytes.fromhex(key_hex), message.encode(), hashlib.sha256).hexdigest()


def verify_hmac(key_hex: str, message: str, sig: str) -> bool:
    try:
        return hmac.compare_digest(hmac_hex(key_hex, message), (sig or "").lower())
    except ValueError:
        return False


def tag_cmac(tag_key_hex: str, seal_uid: str, counter: int) -> str:
    """Emulates an NTAG 424 DNA style SUN message authentication code (truncated MAC over UID+counter)."""
    return hmac_hex(tag_key_hex, f"{seal_uid}|{counter}")[:16]


def record_signature(obj) -> str:
    return hmac.new(config.RECORD_SIGNING_KEY.encode(), canonical(obj).encode(), hashlib.sha256).hexdigest()


def chain_hash(prev_hash: str, material) -> str:
    return hashlib.sha256((prev_hash + canonical(material)).encode()).hexdigest()


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def epoch(dt) -> int:
    """UTC epoch seconds for a naive-UTC datetime (never interpreted as local time)."""
    import calendar
    return calendar.timegm(dt.utctimetuple())


def auth_message(code: str, seal_uid: str, valid_to) -> str:
    """Message the seal verifies offline before honouring an authorized unlock."""
    return f"{code}|{seal_uid}|{epoch(valid_to)}"
