"""Explicit seven-table installation, validated before backup and additive DDL."""
from contextlib import nullcontext
import warnings
from sqlalchemy import CheckConstraint, UniqueConstraint, inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SAWarning

from ..project_planning_models import GANTT_TABLES, IMMUTABLE_TABLES, PLANNING_TABLES


REQUEST_INDEX_SQL = ("CREATE INDEX gantt_change_request ON project_planning_changes "
                     "(project_id, action, json_extract(value, '$.request_id'))")

GANTT_RECEIPT_INDEX = "uq_project_planning_gantt_request"
GANTT_RECEIPT_INDEX_DDL = (
    f"CREATE UNIQUE INDEX {GANTT_RECEIPT_INDEX} "
    "ON project_planning_changes (project_id, json_extract(value, '$.request_id')) "
    "WHERE action = 'gantt_applied'"
)


def _sql(value):
    return " ".join(str(value).strip().rstrip(";").split()).casefold()


def read_connection(bind):
    """Use the caller's locked connection for preflight, without closing it."""
    return nullcontext(bind) if isinstance(bind, Connection) else bind.connect()


def immutable_triggers():
    return {f"trg_{table}_{operation.lower()}_immutable":
            f"CREATE TRIGGER trg_{table}_{operation.lower()}_immutable BEFORE {operation} ON {table} "
            "BEGIN SELECT RAISE(ABORT, 'Published planning values are immutable'); END"
            for table in IMMUTABLE_TABLES for operation in ("UPDATE", "DELETE")}


def _installation_plan(engine, db):
    """Reflect constraints on one connection, including its current SQLite schema."""
    from .. import models, project_identity_models  # noqa: F401
    inspector = inspect(db)
    existing = set(inspector.get_table_names())
    if not {"projects", "milestones", "tasks", "project_references", "project_people"}.issubset(existing):
        raise ValueError("Une base ERP avec le socle L1 est requise")
    for table in PLANNING_TABLES:
        if table.name not in existing:
            continue
        actual = {column["name"]: column for column in inspector.get_columns(table.name)}
        if any(column.name not in actual
               or column.type.compile(engine.dialect) != actual[column.name]["type"].compile(engine.dialect)
               or column.nullable != actual[column.name]["nullable"] for column in table.columns):
            raise ValueError(f"Schéma de planning incompatible : {table.name}")
        primary = set(inspector.get_pk_constraint(table.name)["constrained_columns"])
        foreign = {(tuple(item["constrained_columns"]), item["referred_table"], tuple(item["referred_columns"]))
                   for item in inspector.get_foreign_keys(table.name)}
        expected_foreign = {(tuple(item.column_keys), item.referred_table.name,
                             tuple(element.column.name for element in item.elements)) for item in table.foreign_key_constraints}
        with warnings.catch_warnings():
            # SQLAlchemy cannot reflect SQLite expression indexes. Check this
            # specific index's full DDL independently in install_planning_schema.
            for name in ("gantt_change_request", GANTT_RECEIPT_INDEX):
                warnings.filterwarnings("ignore", category=SAWarning,
                                        message=rf"Skipped unsupported reflection of expression-based index {name}$")
            unique = {tuple(item["column_names"]) for item in inspector.get_unique_constraints(table.name)}
            indexes = {item["name"]: item for item in inspector.get_indexes(table.name)}
        expected_unique = {tuple(item.columns.keys()) for item in table.constraints if isinstance(item, UniqueConstraint)}
        checks = {_sql(item["sqltext"]) for item in inspector.get_check_constraints(table.name)}
        expected_checks = {_sql(item.sqltext) for item in table.constraints if isinstance(item, CheckConstraint)}
        indexes_valid = all(index.name in indexes and indexes[index.name]["column_names"] == [col.name for col in index.columns]
                            and bool(indexes[index.name]["unique"]) == bool(index.unique) for index in table.indexes)
        if (primary != {column.name for column in table.primary_key} or not expected_foreign.issubset(foreign)
                or not expected_unique.issubset(unique) or not expected_checks.issubset(checks) or not indexes_valid):
            raise ValueError(f"Contraintes de planning incomplètes : {table.name}")
    existing_triggers = {name: statement for name, statement in db.exec_driver_sql(
        "SELECT name, sql FROM sqlite_master WHERE type='trigger'")}
    triggers = immutable_triggers()
    for name, statement in triggers.items():
        if name in existing_triggers and _sql(existing_triggers[name]) != _sql(statement):
            raise ValueError(f"Protection de référence incompatible : {name}")
    missing_tables = [table.name for table in PLANNING_TABLES if table.name not in existing]
    missing_triggers = [name for name in triggers if name not in existing_triggers]
    receipt_index = db.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name=?",
        (GANTT_RECEIPT_INDEX,),
    ).first()
    if receipt_index is not None and _sql(receipt_index[0]) != _sql(GANTT_RECEIPT_INDEX_DDL):
        raise ValueError(f"Index des reçus Gantt incompatible : {GANTT_RECEIPT_INDEX}")
    return {"created_tables": missing_tables, "created_triggers": missing_triggers,
            "create_receipt_index": receipt_index is None}


def install_planning_schema(engine, *, backup):
    """No project seeding, no existing columns changed, caller owns offline backup."""
    with read_connection(engine) as db:
        plan = _installation_plan(engine, db)
        request_index = db.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type='index' "
                                           "AND name='gantt_change_request'").scalar()
        if request_index and _sql(request_index) != _sql(REQUEST_INDEX_SQL):
            raise ValueError("Index du journal Gantt incompatible : gantt_change_request")
    missing_tables, missing_triggers = plan['created_tables'], plan['created_triggers']
    if not missing_tables and not missing_triggers and request_index and not plan["create_receipt_index"]:
        return {"created_tables": [], "created_triggers": []}
    backup()
    with engine.begin() as db:
        PLANNING_TABLES[0].metadata.create_all(db, tables=list(PLANNING_TABLES))
        if not request_index:
            db.exec_driver_sql(REQUEST_INDEX_SQL.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS", 1))
        if plan["create_receipt_index"]:
            db.exec_driver_sql(GANTT_RECEIPT_INDEX_DDL)
        for name in missing_triggers:
            db.exec_driver_sql(immutable_triggers()[name])
    return {"created_tables": missing_tables, "created_triggers": missing_triggers}


def _gantt_plan(engine, db):
    """Reflète les tables Gantt et ne rend que celles qui manquent.

    Une table déjà présente est comparée aux colonnes, clés, contraintes et
    index attendus : mieux vaut refuser que réparer en silence un schéma qui a
    divergé.
    """
    from .. import models  # noqa: F401  (enregistre projects et tasks)
    inspector = inspect(db)
    existing = set(inspector.get_table_names())
    if not {"projects", "tasks"}.issubset(existing):
        raise ValueError("Une base ERP avec Project et Task est requise")
    for table in GANTT_TABLES:
        if table.name not in existing:
            continue
        actual = {column["name"]: column for column in inspector.get_columns(table.name)}
        if table.name == "project_planning_resources" and "rates" not in actual:
            # Seul ce champ manque dans le schéma Gantt antérieur. L'installateur
            # l'ajoute après sauvegarde si les autres vérifications réussissent.
            actual["rates"] = {"type": table.c.rates.type, "nullable": False}
        if any(column.name not in actual
               or column.type.compile(engine.dialect) != actual[column.name]["type"].compile(engine.dialect)
               or column.nullable != actual[column.name]["nullable"] for column in table.columns):
            raise ValueError(f"Schéma Gantt incompatible : {table.name}")
        primary = set(inspector.get_pk_constraint(table.name)["constrained_columns"])
        foreign = {(tuple(item["constrained_columns"]), item["referred_table"],
                    tuple(item["referred_columns"]))
                   for item in inspector.get_foreign_keys(table.name)}
        expected_foreign = {(tuple(item.column_keys), item.referred_table.name,
                             tuple(element.column.name for element in item.elements))
                            for item in table.foreign_key_constraints}
        unique = {tuple(item["column_names"])
                  for item in inspector.get_unique_constraints(table.name)}
        expected_unique = {tuple(item.columns.keys()) for item in table.constraints
                           if isinstance(item, UniqueConstraint)}
        checks = {_sql(item["sqltext"]) for item in inspector.get_check_constraints(table.name)}
        expected_checks = {_sql(item.sqltext) for item in table.constraints
                           if isinstance(item, CheckConstraint)}
        indexes = {item["name"]: item for item in inspector.get_indexes(table.name)}
        indexes_valid = all(index.name in indexes
                            and indexes[index.name]["column_names"] == [column.name for column in index.columns]
                            and bool(indexes[index.name]["unique"]) == bool(index.unique)
                            for index in table.indexes)
        if (primary != {column.name for column in table.primary_key}
                or not expected_foreign.issubset(foreign)
                or not expected_unique.issubset(unique)
                or not expected_checks.issubset(checks)
                or not indexes_valid):
            raise ValueError(f"Contraintes Gantt incomplètes : {table.name}")
    return [table.name for table in GANTT_TABLES if table.name not in existing]


def install_gantt_schema(engine, *, backup):
    """Installe les tables Gantt (GAN-B03) après sauvegarde, sans rien semer.

    Aucune table métier n'est modifiée, aucune ligne n'est écrite. Une base déjà
    installée ne déclenche ni sauvegarde ni DDL : l'appel est rejouable.
    """
    resources = "project_planning_resources"

    def ajouter_taux(db):
        inspector = inspect(db)
        return inspector.has_table(resources) and not any(
            column["name"] == "rates" for column in inspector.get_columns(resources)
        )

    with read_connection(engine) as db:
        missing = _gantt_plan(engine, db)
        upgrade = ajouter_taux(db)
    if not missing and not upgrade:
        return {"created_tables": []}
    backup()
    with engine.begin() as db:
        # SQLite doit ouvrir la transaction avant les DDL, table et index ensemble.
        db.exec_driver_sql("BEGIN IMMEDIATE")
        missing = _gantt_plan(engine, db)
        if ajouter_taux(db):
            db.execute(text("ALTER TABLE project_planning_resources "
                            "ADD COLUMN rates JSON NOT NULL DEFAULT '{}'"))
        GANTT_TABLES[0].metadata.create_all(
            db, tables=[table for table in GANTT_TABLES if table.name in missing])
    return {"created_tables": missing}
