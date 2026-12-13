"""Import des CSV Achats et Pointages sélectionnés par le client Windows."""
from __future__ import annotations

import codecs
import csv
import hashlib
import io
import json
import os
import re
from datetime import datetime, timezone
from threading import Lock

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db_support import utc_iso
from app.operational_limits import DOCUMENT_IMPORT_BYTES

from ..db import get_db
from ..models import Project, SageAchat, SageBatch, SageConfig, SagePointage
from ..services.project_operator import can_manage_references, current_operator, require_reference_write
from ..services.xproji import notify_project_import
from ..services.xproji_csv import export_day
from ..services.xproji_schedule import PARIS

router = APIRouter(prefix="/api/v1", tags=["sage"])

# Audit : seules les sources affichées dans l'UI sont importées.
# Budget/Ventes Sage ne sont ni affichées ni agrégées (modèles conservés en base
# pour compatibilité, mais exclus de l'import pour ne pas exiger 4 dossiers).
SOURCES = (
    ("achats", "Achats", SageAchat),
    ("pointages", "Pointages", SagePointage),
)

DECIMAL_VALUE = re.compile(r"^[+-]?(?:\d+)?[,]\d+$")
IMPORT_LOCK = Lock()

LEGACY_IMPORT_MESSAGE = (
    "Mettez Kiara à jour, puis sélectionnez le dossier des exports Sage depuis Windows."
)


def _detect_encoding(stream) -> str:
    stream.seek(0)
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    try:
        while chunk := stream.read(1024 * 1024):
            decoder.decode(chunk)
        decoder.decode(b"", final=True)
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "cp1252"
    finally:
        stream.seek(0)


def _affaire(payload: dict) -> str | None:
    for key, value in payload.items():
        if key.casefold() == "affaire":
            return (value or "")[:128] or None
    return None


@router.get("/sage/config")
def get_config(db: Session = Depends(get_db)):
    require_reference_write()
    row = db.get(SageConfig, "default")
    return {"root_path": (row.root_path if row else os.environ.get("MINIPILOT_SAGE_ROOT", "")) or ""}


class SageConfigUpdate(BaseModel):
    root_path: str


@router.put("/sage/config")
def put_config(payload: SageConfigUpdate, db: Session = Depends(get_db)):
    require_reference_write()
    root = payload.root_path.strip()
    if not root:
        raise HTTPException(400, "Le chemin des exports Sage est obligatoire")
    row = db.get(SageConfig, "default")
    if row is None:
        row = SageConfig(id="default", root_path=root)
        db.add(row)
    else:
        row.root_path = root
    db.commit()
    return {"root_path": root}


@router.get("/sage/status")
def sage_status(db: Session = Depends(get_db)):
    if not can_manage_references(current_operator()):
        return {"can_import": False, "batch": None, "sources": []}
    batch = db.query(SageBatch).order_by(SageBatch.started_at.desc()).first()
    if batch is None:
        return {"can_import": True, "batch": None, "sources": []}
    try:
        sources = json.loads(batch.sources or "{}").get("items", [])
    except (TypeError, ValueError):
        sources = []
    return {
        "can_import": True,
        "batch": {"id": batch.id, "status": batch.status, "root_path": batch.root_path,
                  "started_at": utc_iso(batch.started_at),
                  "finished_at": utc_iso(batch.finished_at) if batch.finished_at else None,
                  "total_rows": batch.total_rows,
                  "error_message": batch.error_message or ""},
        "sources": sources,
    }


def _validated_file_name(upload: UploadFile, key: str) -> str:
    name = upload.filename or ""
    if (not 1 <= len(name) <= 255 or any(ch in name for ch in ("/", "\\", ":"))
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
        raise HTTPException(422, f"Nom de fichier {key} invalide")
    if name.casefold() == ".csv" or not name.casefold().endswith(".csv"):
        raise HTTPException(422, f"Le fichier {key} doit être un CSV")
    return name


def _stream_size(stream) -> int:
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    return size


def recover_interrupted(db):
    with IMPORT_LOCK:
        db.execute(update(SageBatch).where(SageBatch.status == "running").values(
            status="interrupted", finished_at=datetime.now(timezone.utc),
            error_message="L’import a été interrompu. Relancez-le avec les deux exports."))
        db.commit()


@router.post("/sage/run")
def run_import(request: Request,
               achats: UploadFile | None = File(default=None),
               pointages: UploadFile | None = File(default=None),
               confirmation: str | None = Form(default=None, max_length=64),
               db: Session = Depends(get_db)):
    require_reference_write()
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(410, LEGACY_IMPORT_MESSAGE)
    uploads = {"achats": achats, "pointages": pointages}
    for key, _folder_name, _model in SOURCES:
        if uploads[key] is None:
            raise HTTPException(422, f"Fichier {key} manquant : sélectionnez les deux exports Sage")
    names = {key: _validated_file_name(upload, key) for key, upload in uploads.items()}
    total_bytes = sum(_stream_size(upload.file) for upload in uploads.values())
    if total_bytes > DOCUMENT_IMPORT_BYTES:
        raise HTTPException(413, "Fichiers Sage trop volumineux (50 Mio maximum au total)")

    if not IMPORT_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Un import Sage est déjà en cours. Réessayez une fois terminé.")
    try:
        return _import_files(db, uploads, names, confirmation)
    finally:
        IMPORT_LOCK.release()


def _import_files(db: Session, uploads: dict[str, UploadFile], names: dict[str, str], confirmation=None):
    require_reference_write()
    actor = current_operator()
    today = datetime.now(PARIS).date().isoformat()
    dates = {key: export_day(key, names[key]) for key, _, _ in SOURCES}
    if any(day is not None and day > today for day in dates.values()):
        raise HTTPException(422, "Un export Sage porte une date dans le futur.")
    batch = SageBatch(status="running")
    db.add(batch)
    db.commit()
    db.refresh(batch)
    items: list[dict] = []
    total = 0
    identity = []
    try:
        # Acquire the SQLite writer before reading the pair of previous snapshots.
        db.execute(update(SageBatch).where(SageBatch.id == batch.id).values(status="running"))
        previous = db.scalar(select(SageBatch).where(SageBatch.status == "success")
                             .order_by(SageBatch.finished_at.desc(), SageBatch.id.desc()).limit(1))
        previous_meta = _meta(previous)
        earlier = {item["source"]: item for item in previous_meta.get("items", [])
                   if isinstance(item, dict) and "source" in item}
        digests = {}
        for key, _, _ in SOURCES:
            stream = uploads[key].file
            stream.seek(0)
            digests[key] = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            old_day = earlier.get(key, {}).get("source_date")
            if old_day and dates[key] and dates[key] < old_day:
                raise HTTPException(409, "Un export Sage est antérieur au dernier lot validé.")
        if previous is not None and all(
            old.get("sha256") == digests[key] and old.get("source_date") == dates[key]
            for key, old in ((key, earlier.get(key, {})) for key, _, _ in SOURCES)
        ):
            batch.status, batch.total_rows = "success", previous.total_rows
            batch.finished_at = datetime.now(timezone.utc)
            batch.sources = json.dumps({**previous_meta, "actor": actor.id,
                                        "published_batch_id": previous_meta.get("published_batch_id") or previous.id,
                                        "observed_at": previous_meta.get("observed_at") or utc_iso(previous.finished_at)})
            db.commit()
            return {"id": batch.id, "status": "success", "unchanged": True, "total_rows": batch.total_rows,
                    "sources": previous_meta["items"]}
        project_codes = set(db.scalars(select(func.lower(func.trim(Project.code)))
                                       .where(Project.status == "active")))
        project_codes.discard("")
        for key, folder_name, model in SOURCES:
            before = db.query(model).count()
            previously_covered = _covered_codes(db, model, project_codes)
            rows = _replace_source(db, batch.id, model, uploads[key].file, names[key])
            lost = sorted(previously_covered - _covered_codes(db, model, project_codes))
            total += rows
            loses_date = bool(earlier.get(key, {}).get("source_date") and dates[key] is None)
            items.append({"source": key, "folder": folder_name, "file_name": names[key], "rows": rows,
                          "sha256": digests[key], "source_date": dates[key], "previous_rows": before,
                          "missing_projects": len(lost), "loses_source_date": loses_date})
            identity.append([key, names[key], digests[key], previous.id if previous else None, before, rows, lost, loses_date])
        token = hashlib.sha256(json.dumps(identity, separators=(',', ':')).encode()).hexdigest()
        empty = any(item["previous_rows"] and not item["rows"] for item in items)
        reduced = any(item["missing_projects"] or item["loses_source_date"] for item in items)
        if (empty or reduced) and confirmation != token:
            db.rollback()
            batch = db.get(SageBatch, batch.id)
            batch.status = "confirmation_required"
            batch.sources = json.dumps({"items": items})
            batch.finished_at = datetime.now(timezone.utc)
            db.commit()
            message = ("Confirmez le remplacement par un export vide." if empty else
                       "Le nouveau lot retire des affaires ou une date de source. Confirmez le remplacement.")
            raise HTTPException(409, {"message": message,
                                      "confirmation": token, "sources": items})
        batch.status = "success"
        batch.total_rows = total
    except HTTPException as exc:
        if isinstance(exc.detail, dict) and 'confirmation' in exc.detail:
            raise
        db.rollback()
        batch = db.get(SageBatch, batch.id)
        batch.status = "failed"
        batch.error_message = str(exc.detail)[:2000]
        batch.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise
    except Exception as exc:
        db.rollback()
        batch = db.get(SageBatch, batch.id)
        batch.status = "failed"
        batch.error_message = f"Échec de l'import Sage : {exc}"[:2000]
        batch.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(503, batch.error_message)
    batch.finished_at = datetime.now(timezone.utc)
    batch.sources = json.dumps({"items": items, "actor": actor.id, "published_batch_id": batch.id,
                                "observed_at": utc_iso(batch.finished_at)})
    db.commit()
    notify_project_import()
    return {"id": batch.id, "status": batch.status, "total_rows": total, "sources": items}


def _meta(batch):
    try:
        data = json.loads(batch.sources or "{}") if batch else {}
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _covered_codes(db, model, project_codes):
    return {code for code in db.scalars(select(func.lower(func.trim(model.affaire))).distinct())
            if code in project_codes}


def _replace_source(db: Session, batch_id: str, model, stream, file_name: str) -> int:
    count = 0
    stream.seek(0)
    encoding = _detect_encoding(stream)
    with io.TextIOWrapper(stream, encoding=encoding, newline="") as text:
        reader = csv.reader(text, delimiter=";", strict=True)
        raw_headers = _read_row(reader, file_name, 1)
        if not raw_headers:
            raise HTTPException(422, f"{file_name}, ligne 1 : en-tête CSV manquant")
        headers = [h.strip() or f"colonne_{i}" for i, h in enumerate(raw_headers, start=1)]
        names = [header.casefold() for header in headers]
        if "affaire" not in names:
            raise HTTPException(422, f"{file_name}, ligne 1 : colonne Affaire manquante (séparateur attendu : ;)")
        if len(set(names)) != len(headers):
            raise HTTPException(422, f"{file_name}, ligne 1 : noms de colonnes en double")

        db.query(model).delete()
        while True:
            row_number = reader.line_num + 1
            values = _read_row(reader, file_name, row_number)
            if values is None:
                break
            if not values or not any(v.strip() for v in values):
                continue
            if len(values) != len(headers):
                raise HTTPException(422, f"{file_name}, ligne {row_number} : {len(values)} colonnes "
                                    f"au lieu de {len(headers)}")
            payload = {}
            for header, value in zip(headers, values):
                cleaned = value.strip()
                if DECIMAL_VALUE.fullmatch(cleaned):
                    cleaned = cleaned.replace(",", ".")
                payload[header] = cleaned
            db.add(model(batch_id=batch_id, row_number=row_number,
                         affaire=_affaire(payload), payload=json.dumps(payload, ensure_ascii=False)))
            count += 1
    db.flush()
    return count


def _read_row(reader, file_name: str, row_number: int) -> list[str] | None:
    try:
        return next(reader, None)
    except csv.Error as exc:
        raise HTTPException(422, f"{file_name}, ligne {row_number} : format CSV invalide ({exc})") from exc
    except UnicodeError as exc:
        raise HTTPException(422, f"{file_name} : encodage illisible (UTF-8 ou Windows-1252 attendu)") from exc
