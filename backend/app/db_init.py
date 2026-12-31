"""Schema creation + append-only enforcement triggers."""
from sqlalchemy import text

from . import config
from .db import Base, engine

SQLITE_TRIGGERS = [
    "CREATE TRIGGER IF NOT EXISTS tamper_events_no_update BEFORE UPDATE ON tamper_events "
    "BEGIN SELECT RAISE(ABORT, 'tamper_events is append-only'); END;",
    "CREATE TRIGGER IF NOT EXISTS tamper_events_no_delete BEFORE DELETE ON tamper_events "
    "BEGIN SELECT RAISE(ABORT, 'tamper_events is append-only'); END;",
    "CREATE TRIGGER IF NOT EXISTS audit_logs_no_update BEFORE UPDATE ON audit_logs "
    "BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;",
    "CREATE TRIGGER IF NOT EXISTS audit_logs_no_delete BEFORE DELETE ON audit_logs "
    "BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;",
]

PG_TRIGGERS = [
    """CREATE OR REPLACE FUNCTION rr_append_only() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END; $$ LANGUAGE plpgsql;""",
    "DROP TRIGGER IF EXISTS tamper_events_append_only ON tamper_events;",
    "CREATE TRIGGER tamper_events_append_only BEFORE UPDATE OR DELETE ON tamper_events FOR EACH ROW EXECUTE FUNCTION rr_append_only();",
    "DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs;",
    "CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION rr_append_only();",
]


def init_db():
    from . import models  # noqa: F401  (register tables)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for stmt in (SQLITE_TRIGGERS if config.IS_SQLITE else PG_TRIGGERS):
            conn.execute(text(stmt))
