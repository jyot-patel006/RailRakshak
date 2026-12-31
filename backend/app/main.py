import asyncio
import logging
from contextlib import asynccontextmanager

import jwt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .bus import bus
from .db_init import init_db
from .routes_admin import router as admin_router
from .routes_analytics import router as analytics_router
from .routes_core import router as core_router
from .routes_device import router as device_router
from .routes_ops import router as ops_router
from .security import decode_token
from .seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("railrakshak")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if seed():
        log.info("Seeded synthetic demonstration data")
    bus.attach(asyncio.get_running_loop())
    from .workers import Worker
    from .simulator import sim
    worker = Worker()
    worker.start()
    sim.start()
    mqtt = None
    if config.MQTT_ENABLED:
        from .mqtt_bridge import start_mqtt
        mqtt = start_mqtt()
    yield
    worker.stop_flag.set()
    sim.stop()
    if mqtt:
        mqtt.loop_stop()


app = FastAPI(title="RailRakshak API", version="1.0.0",
              description="Smart Electronic Seal & Railway Cargo Theft Detection — prototype API (synthetic data).",
              lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True, allow_methods=["*"],
                   allow_headers=["*"])
for r in (core_router, ops_router, analytics_router, admin_router, device_router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "railrakshak", "mqtt": config.MQTT_ENABLED, "db": "sqlite" if config.IS_SQLITE else "postgresql"}


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    token = websocket.query_params.get("token")
    try:
        data = decode_token(token or "")
    except jwt.PyJWTError:
        await websocket.close(code=4401)
        return
    from .db import SessionLocal
    from .models import User
    with SessionLocal() as db:
        u = db.get(User, int(data["sub"]))
        if u is None or not u.active or not ("*" in u.role.permissions or "view" in u.role.permissions):
            await websocket.close(code=4403)
            return
    await websocket.accept()
    bus.clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()  # keepalive pings from client
    except WebSocketDisconnect:
        pass
    finally:
        bus.clients.discard(websocket)
