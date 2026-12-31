"""MQTT -> pipeline bridge. Train gateways publish envelopes to railrakshak/<gateway_uid>/events.

Enable with RR_MQTT_ENABLED=1. In deployment use TLS (port 8883), per-gateway
credentials/ACLs on the broker (Mosquitto/EMQX), and keep message-level HMAC
as defence in depth (the pipeline verifies every message regardless of transport).
"""
import json
import logging
import ssl

import paho.mqtt.client as mqtt

from . import config
from .db import SessionLocal
from .pipeline import ingest, ingest_batch

log = logging.getLogger("railrakshak.mqtt")
_client = None


def _on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode())
        with SessionLocal() as db:
            if isinstance(data, dict) and "events" in data:
                ingest_batch(db, data["events"], source_uid=data.get("source_uid", msg.topic), via="MQTT", simulated=False)
            else:
                r = ingest(db, data, via="MQTT")
                if r["status"] not in ("accepted", "duplicate"):
                    log.warning("MQTT message %s: %s", msg.topic, r)
    except Exception:
        log.exception("bad MQTT message on %s", msg.topic)


def start_mqtt():
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="railrakshak-backend")
    if config.MQTT_USER:
        c.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    if config.MQTT_TLS:
        c.tls_set(cert_reqs=ssl.CERT_REQUIRED)
    c.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe(config.MQTT_TOPIC, qos=1)
    c.on_message = _on_message
    c.connect_async(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
    c.loop_start()
    global _client
    _client = c
    log.info("MQTT bridge connecting to %s:%s topic %s", config.MQTT_HOST, config.MQTT_PORT, config.MQTT_TOPIC)
    return c


def send_downlink(db, seal, frame: str) -> bool:
    """Queue a downlink (ARM:/AUTH:) for the gateway of the train this seal is on.

    No-op when MQTT is disabled (development / simulator). QoS 1 so the broker keeps it
    until the gateway's persistent session picks it up after an outage.
    """
    if _client is None or seal is None:
        return False
    from sqlalchemy import select
    from . import models as m
    a = db.scalars(select(m.SealAssignment).where(m.SealAssignment.seal_id == seal.id, m.SealAssignment.active.is_(True))).first()
    wagon = db.get(m.Wagon, a.wagon_id) if a else None
    gw = db.scalars(select(m.Gateway).where(m.Gateway.train_id == wagon.train_id)).first() if wagon and wagon.train_id else None
    if gw is None:
        log.warning("no gateway for seal %s; downlink not sent", seal.serial)
        return False
    from .common import after_commit
    topic = f"railrakshak/{gw.gateway_uid}/downlink"
    after_commit(db, lambda: _client.publish(topic, frame, qos=1))  # never for a rolled-back approval
    return True
