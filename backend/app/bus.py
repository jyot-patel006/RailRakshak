"""Thread-safe broadcast bus: sync code publishes, the asyncio WebSocket hub fans out."""
import asyncio
import json
import threading

from .db import iso, utcnow


class Bus:
    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set = set()
        self._lock = threading.Lock()

    def attach(self, loop):
        self.loop = loop

    def publish(self, kind: str, data):
        if not self.loop:
            return
        msg = json.dumps({"kind": kind, "ts": iso(utcnow()), "data": data}, default=str)
        try:
            self.loop.call_soon_threadsafe(asyncio.ensure_future, self._fanout(msg))
        except RuntimeError:
            pass  # loop closed (shutdown/tests)

    async def _fanout(self, msg: str):
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


bus = Bus()
