"""Runtime configuration. Every value can be overridden with an environment variable.

Defaults are tuned for a live demo (short timeouts). Field values belong in
system_settings (editable from the Settings page) or environment variables.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("RR_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = DATA_DIR / "evidence"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("RR_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'railrakshak.db').as_posix()}")
IS_SQLITE = DATABASE_URL.startswith("sqlite")

# Secrets: the defaults are for local development ONLY.
JWT_SECRET = os.getenv("RR_JWT_SECRET", "dev-only-jwt-secret-change-me-0123456789abcdef")
RECORD_SIGNING_KEY = os.getenv("RR_RECORD_KEY", "dev-only-record-signing-key-change-me")
JWT_TTL_MIN = int(os.getenv("RR_JWT_TTL_MIN", "720"))

CORS_ORIGINS = os.getenv("RR_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")

# Optional MQTT bridge (TLS recommended in deployment)
MQTT_ENABLED = os.getenv("RR_MQTT_ENABLED", "0") == "1"
MQTT_HOST = os.getenv("RR_MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("RR_MQTT_PORT", "1883"))
MQTT_TOPIC = os.getenv("RR_MQTT_TOPIC", "railrakshak/+/events")
MQTT_USER = os.getenv("RR_MQTT_USER")
MQTT_PASS = os.getenv("RR_MQTT_PASS")
MQTT_TLS = os.getenv("RR_MQTT_TLS", "0") == "1"

# Defaults for editable system settings (seconds unless noted)
DEFAULT_SETTINGS = {
    "offline_timeout_s": "90",          # demo value; field suggestion 900-1800
    "escalation_l1_s": "120",           # unacknowledged alert -> Divisional Security Officer
    "escalation_l2_s": "300",           # still unacknowledged -> System Administrator / Sr. DSC
    "low_battery_pct": "20",
    "critical_battery_pct": "10",
    "alert_dedupe_window_s": "600",
    "stationary_speed_kmh": "5",
    "unscheduled_stop_s": "120",        # demo value; field suggestion 600
    "tag_replay_check": "1",
    "notify_sms": "1",
    "notify_email": "1",
    "notify_guard": "1",
    "notify_tablet": "1",
    "live_sms_gateway": "0",            # 0 = simulated delivery only
}
