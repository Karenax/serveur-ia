"""Vérification de la disponibilité et de l’intégrité des bases du serveur."""
from sqlalchemy import text


def server_health() -> tuple[int, dict]:
    from ..db import engine
    from backend.app.db import engine as erp_engine
    states = {}
    for name, target in (("brain", engine), ("erp", erp_engine)):
        try:
            with target.connect() as conn:
                conn.execute(text("SELECT 1 FROM projects LIMIT 1"))
                invalid = conn.execute(text("PRAGMA foreign_key_check")).first()
            if invalid:
                states[name] = "integrity_error"
                continue
            states[name] = "ok"
        except Exception:
            states[name] = "unavailable"
    ready = all(v == "ok" for v in states.values())
    return (200 if ready else 503), {
        "status": "ok" if ready else "degraded", "service": "agent",
        "app": "agent", "databases": states,
    }
