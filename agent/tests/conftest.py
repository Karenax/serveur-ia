"""Isolation des tests : base SQLite temporaire, JAMAIS la vraie base utilisateur."""
import os
import tempfile
import pytest

_tmp = tempfile.mkdtemp(prefix="minipilot-test-")
os.environ["MINIPILOT_HOME"] = _tmp
os.environ["PB_DATABASE_URL"] = "sqlite:///" + _tmp.replace("\\", "/") + "/brain.db"
os.environ["PB_STORAGE_DIR"] = _tmp + "/storage"
os.environ["PB_INFOMANIAK_DIR"] = ""
os.environ["PB_MEMORY_ENGINE"] = "fake"

os.environ["AGENT_TESTING"] = "1"

from app.security import SESSION_TOKEN

os.environ["AGENT_LOCAL_TOKEN"] = SESSION_TOKEN


@pytest.fixture(scope="session", autouse=True)
def initialize_test_databases():
    from app.db import init_db
    from backend.app.db import init_db as init_erp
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
