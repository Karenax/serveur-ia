"""Isolation des tests : base SQLite temporaire, JAMAIS la vraie base utilisateur."""
import os
import logging
import sys
import tempfile
from pathlib import Path
import pytest

_tmp = tempfile.TemporaryDirectory(prefix="minipilot-test-")
os.environ["MINIPILOT_HOME"] = _tmp.name
os.environ["PB_DATABASE_URL"] = "sqlite:///" + _tmp.name.replace("\\", "/") + "/brain.db"
os.environ["PB_STORAGE_DIR"] = _tmp.name + "/storage"
os.environ["PB_INFOMANIAK_DIR"] = ""
os.environ["PB_MEMORY_ENGINE"] = "fake"

os.environ["AGENT_TESTING"] = "1"

from app.security import SESSION_TOKEN  # noqa: E402 - initialize only after isolating storage

os.environ["AGENT_LOCAL_TOKEN"] = SESSION_TOKEN


def pytest_unconfigure():
    # SQLite's idle connections keep the database files open on Windows.
    for name in ("app.db", "backend.app.db"):
        module = sys.modules.get(name)
        if module is not None:
            module.engine.dispose()
    # TestClient's lifespan installs the same rotating file on the root and
    # Uvicorn loggers. Windows requires the test-owned handle closed before cleanup.
    log_path = Path(_tmp.name, "storage", "logs", "agent.log").resolve()
    owned = set()
    for logger in (logging.getLogger(), logging.getLogger("uvicorn"), logging.getLogger("uvicorn.access")):
        for handler in logger.handlers[:]:
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename) == log_path:
                logger.removeHandler(handler)
                owned.add(handler)
    for handler in owned:
        handler.close()
    _tmp.cleanup()


@pytest.fixture(scope="session", autouse=True)
def initialize_test_databases():
    from app.db import init_db
    from app.services.workspace_jobs import init_workspace_db
    from backend.app.db import init_db as init_erp
    init_workspace_db()
    init_db()
    init_erp()


@pytest.fixture(autouse=True)
def isolated_settings(initialize_test_databases):
    from app.db import SessionLocal
    from app.services.settings_service import DEFAULTS, save_section
    with SessionLocal() as db:
        for key, value in DEFAULTS.items():
            save_section(db, key, {**value, **({"clear_api_key": True} if key == "ai" else {})})
    yield


@pytest.fixture
def additional_xproji_exports():
    from backend.app.services.xproji_csv import FIELDS, FOLDERS, PREFIXES

    def write(root, day='2026-12-05', rows_by_kind=None):
        rows_by_kind = rows_by_kind or {}
        paths = {}
        for kind in set(FOLDERS) - {'achats', 'pointages'}:
            folder = root / FOLDERS[kind]
            folder.mkdir(parents=True, exist_ok=True)
            fields = FIELDS[kind]
            path = folder / f'{PREFIXES[kind][0]}_XPL_{day}.csv'
            rows = [';'.join(('Affaire', *fields))]
            rows.extend(';'.join((code, *(values.get(field, '') for field in fields)))
                        for code, values in rows_by_kind.get(kind, []))
            path.write_text('\n'.join(rows) + '\n', encoding='utf-8')
            paths[kind] = path
        return paths

    return write
