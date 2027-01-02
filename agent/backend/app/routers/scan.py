"""Créer un projet à partir d'un dossier et de ses classeurs TDAO/TDSP."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path, PureWindowsPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CdcItem, NetworkLink, Project
from ..schemas import project_code
from ..services.client_directory import client_directory
from ..services.project_creation import initialize_knowledge, project_creation
from ..services.document_file_access import _handle_path, _mapped, configured_policy, resolve_root
from ..services.document_package_preview import MAX_SOURCE_BYTES, _Package
from ..services.project_operator import current_operator

router = APIRouter(prefix="/api/v1", tags=["scan"])

CODE_RE = re.compile(r"[A-Z0-9]*LT[A-Z0-9-]*", re.IGNORECASE)
EXCEL_EXTS = {".xlsm", ".xlsx", ".xls"}

# Cellules d'identité reprises de XPilot (document_filling.DocumentSpec)
TDAO_CELLS = {"offer_number": "E6", "project_code": "E8", "description": "E10",
              "client_name": "K6", "client_requester": "K8",
              "client_responsible": "K10", "trigram": "E15"}
TDSP_CELLS = {"offer_number": "L22", "project_code": "E6", "description": "E8",
              "client_name": "K6", "client_requester": "K8",
              "client_responsible": "K10", "trigram": "E15"}
HOUR_CELLS = [
    ("J138", "Chiffrage BE"), ("K138", "Suivi d'étude"), ("L138", "Qualité"),
    ("M138", "Suivi étude (HR)"), ("N138", "3D"), ("O138", "2D"),
    ("P138", "VR"), ("Q138", "Calcul"), ("R138", "Supply"),
    ("S138", "Suivi étude automatisme"), ("T138", "Élec"), ("U138", "Suivi automatisme"),
    ("V138", "Chantier"), ("W138", "Montage méca"), ("X138", "Câblage"), ("Y138", "Essais"),
]


def parse_folder_name(name: str) -> tuple[str, str]:
    """'00 - AIRB26LTx0000-A - Description' -> (code, titre)."""
    parts = [p.strip() for p in name.split(" - ") if p.strip()]
    code = ""
    for part in parts:
        match = CODE_RE.search(part)
        if match and len(match.group(0)) >= 6:
            code = match.group(0)
            break
    if not code and len(parts) > 1:
        code = parts[1]
    elif not code and parts:
        code = parts[0]
    title_parts = [p for p in parts if code not in p]
    title = " - ".join(title_parts[1:] if title_parts and title_parts[0].isdigit() else title_parts)
    return code, title or name


def _as_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


PLACEHOLDER_RE = re.compile(r"^(a remplir\b|xxxx|^-+$|^/$)", re.IGNORECASE)


def _is_real(value: str) -> bool:
    """Ignore les valeurs factices des modèles vierges ('-', 'XXXX…', 'A remplir…')."""
    if not value:
        return False
    return PLACEHOLDER_RE.search(value) is None


def _clean_identity(raw: dict[str, str]) -> dict[str, str]:
    return {key: value for key, value in raw.items() if _is_real(value)}


def _as_number(value: object) -> float:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        return 0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


def find_docs(folder: Path) -> dict[str, str | None]:
    """Retrouve le TDAO et le TDSP de référence, les plus proches puis les plus récents.

    Tout le dossier est parcouru, sans limite de profondeur ni arrêt au premier
    couple trouvé : chaque type garde un seul lien de référence stable.
    """
    found: dict[str, tuple[tuple, str]] = {}
    for root, dirs, files in os.walk(folder):
        directory = Path(root)
        if not _canonical(directory):
            dirs[:] = []
            continue
        depth = len(directory.relative_to(folder).parts)
        dirs[:] = [d for d in dirs if not d.startswith((".", "~"))
                   and _canonical(directory / d)]
        for filename in files:
            lowered = filename.lower()
            if Path(filename).suffix.lower() not in EXCEL_EXTS:
                continue
            file = directory / filename
            if not _canonical(file) or not file.is_file():
                continue
            kind = next((value for value in ("tdao", "tdsp") if value in lowered), None)
            if kind is None:
                continue
            try:
                modified = file.stat().st_mtime_ns
            except OSError:
                continue
            rank = (depth, -modified, filename.casefold(), filename)
            if kind not in found or rank < found[kind][0]:
                found[kind] = (rank, str(file))
    return {kind: found[kind][1] if kind in found else None for kind in ("tdao", "tdsp")}


def _canonical(path):
    try:
        return path.resolve(strict=True) == path
    except (OSError, RuntimeError):
        return False


def _scan_path(value, *, project_id=None, policy=None):
    """Résoudre un lien dans la politique documentaire ; ``policy`` reste interne.

    Les routes interactives n'apportent jamais de politique : seul le
    planificateur serveur des dossiers de projet en fournit une explicite.
    """
    policy = configured_policy(project_id) if policy is None else policy
    if not policy.roots:
        detail = ('Choisissez le dossier depuis votre poste.' if os.environ.get('AGENT_PROJECT_FILES_ON_CLIENT') == '1'
                  else 'Renseignez les racines documentaires autorisées sur le serveur')
        raise HTTPException(409, detail)
    candidate = _mapped(value, policy)
    roots = [Path(root) for root in policy.roots if candidate.is_relative_to(root)]
    if not roots:
        raise HTTPException(403, 'Chemin hors des racines documentaires autorisées')
    try:
        resolved = candidate.resolve(strict=True)
        if any(resolved.is_relative_to(resolve_root(root, policy)) for root in roots):
            return candidate, resolved
    except (OSError, RuntimeError) as exc:
        raise HTTPException(400, 'Dossier ou fichier indisponible') from exc
    raise HTTPException(403, 'Chemin hors des racines documentaires autorisées')


@contextmanager
def _open(path: str):
    from openpyxl import load_workbook

    expected = Path(path)
    with expected.open('rb') as stream:
        if _handle_path(stream) != expected:
            raise HTTPException(403, 'Emplacement du classeur modifié')
        workbook = load_workbook(stream, data_only=True, read_only=True)
        try:
            yield workbook
        finally:
            workbook.close()


def read_identity(path: str, kind: str, opener=_open) -> dict[str, str]:
    """Lit la page d'accueil TDAO ('Accueil') ou TDSP (\"Page d'Accueil\")."""
    cells = TDAO_CELLS if kind == "tdao" else TDSP_CELLS
    wanted = "page d'accueil" if kind == "tdsp" else "accueil"
    try:
        with opener(path) as workbook:
            sheet = next((ws for ws in workbook.worksheets if wanted in str(ws.title or '').lower()), None)
            if sheet is None:
                sheet = workbook.worksheets[0]
            return {key: _as_text(sheet[cell].value) for key, cell in cells.items()}
    except HTTPException:
        raise
    except Exception:
        return {}


def read_tdao_hours(path: str, opener=_open) -> dict[str, float]:
    """Lit les heures prévues TDAO, sans extraction financière."""
    lines: dict[str, float] = {}
    try:
        with opener(path) as workbook:
            for sheet in workbook.worksheets:
                try:
                    if _as_text(sheet["J135"].value) != "TOTAL HEURES PREVUES":
                        continue
                except Exception:
                    continue
                for cell, label in HOUR_CELLS:
                    try:
                        value = _as_number(sheet[cell].value)
                    except Exception:
                        continue
                    if value:
                        lines[label] = value
                break
    except HTTPException:
        raise
    except Exception:
        lines.clear()
    return {"budget_h": sum(lines.values(), 0.0), "lines": lines}


def scan_folder(folder: str) -> dict:
    configured, root = _scan_path(folder)
    if not root.exists() or not root.is_dir():
        raise HTTPException(400, f"Dossier introuvable ou inaccessible : {folder}")
    docs = find_docs(root)
    labels = {kind: str(configured / Path(path).relative_to(root)) if path else None
              for kind, path in docs.items()}
    return _preview(configured.name, str(configured), docs, labels)


def _preview(folder_name, folder, docs, labels, opener=_open, *, confirmed_code=""):
    code, title = parse_folder_name(folder_name)
    identity: dict[str, str] = {}
    hours: dict[str, float] = {"budget_h": 0.0}
    folder_code = confirmed_code or (code if CODE_RE.fullmatch(code) else "")
    warnings = []
    tdao_compatible = True

    def compatible(values, kind):
        document_code = values.get("project_code", "")
        if folder_code and document_code and document_code.casefold() != folder_code.casefold():
            warnings.append(f"{kind.upper()} : code {document_code} différent du dossier {folder_code}. "
                            "Son identité et ses heures ne sont pas reprises automatiquement.")
            return False
        return True

    if docs.get("tdao"):
        raw = _clean_identity(read_identity(docs["tdao"], "tdao", opener))
        tdao_compatible = compatible(raw, "tdao")
        if tdao_compatible:
            identity = raw
            hours = read_tdao_hours(docs["tdao"], opener)
    if docs.get("tdsp"):
        tdsp_identity = _clean_identity(read_identity(docs["tdsp"], "tdsp", opener))
        if compatible(tdsp_identity, "tdsp"):
            for key, value in tdsp_identity.items():
                if not identity.get(key):
                    identity[key] = value
    return {
        "folder": folder,
        "code": folder_code or identity.get("project_code") or code,
        "title": title if folder_code else identity.get("description") or title,
        "client_name": identity.get("client_name", ""),
        "offer_number": identity.get("offer_number", ""),
        "trigram": identity.get("trigram", ""),
        "tdao_file": labels.get("tdao"),
        "tdsp_file": labels.get("tdsp"),
        "warnings": warnings,
        "tdao_compatible": tdao_compatible,
        **hours,
    }


class ScanRequest(BaseModel):
    folder: str = Field(min_length=1)


class ImportRequest(BaseModel):
    folder: str = Field(min_length=1)
    code: str | None = None
    title: str | None = None


def _valid_name(name: str) -> bool:
    return (0 < len(name) <= 255 and name == name.rstrip(" .")
            and all(ord(char) >= 32 and char not in '<>:"/\\|?*' for char in name))


def folder_reference_path(folder_name: str, folder_reference: str) -> str:
    if not _valid_name(folder_name):
        raise HTTPException(400, "Le nom du dossier sélectionné est invalide.")
    reference = folder_reference.strip()
    if reference:
        path = PureWindowsPath(reference)
        if (str(path).startswith(("\\\\?\\", "\\\\.\\")) or not path.is_absolute()
                or not all(_valid_name(part) for part in path.parts[1:])
                or path.name.casefold() != folder_name.casefold()):
            raise HTTPException(400, "Saisissez le chemin du dossier sélectionné ou laissez le champ vide.")
        reference = str(path)
    if len(reference) > 1024:
        raise HTTPException(400, "Le chemin du dossier est trop long.")
    return reference


def _selected_preview(folder_name: str, folder_reference: str, tdao: UploadFile | None, tdsp: UploadFile | None,
                      *, confirmed_code="", allow_unreadable=False):
    reference = folder_reference_path(folder_name, folder_reference)

    documents, labels, data = {}, {}, {}
    warnings = []

    def unreadable(kind):
        message = f"Le classeur {kind.upper()} est illisible. Son lien reste disponible."
        if message not in warnings:
            warnings.append(message)
    for kind, upload in (("tdao", tdao), ("tdsp", tdsp)):
        if upload is None:
            continue
        parts = (upload.filename or "").split("/")
        if (not all(_valid_name(part) for part in parts)
                or kind not in parts[-1].casefold()
                or PureWindowsPath(parts[-1]).suffix.casefold() not in {".xlsx", ".xlsm"}):
            raise HTTPException(400, f"Le classeur {kind.upper()} sélectionné est invalide.")
        content = upload.file.read(MAX_SOURCE_BYTES + 1)
        if len(content) > MAX_SOURCE_BYTES:
            if allow_unreadable:
                warnings.append(f"Le classeur {kind.upper()} dépasse 50 Mio. Son lien reste disponible.")
                continue
            raise HTTPException(413, f"Le classeur {kind.upper()} dépasse 50 Mio.")
        try:
            package = _Package(content)
            try:
                for name in package.names:
                    if name.lower().endswith((".xml", ".rels")):
                        package.xml(name)
            finally:
                package.archive.close()
        except ValueError as exc:
            if allow_unreadable:
                unreadable(kind)
                continue
            raise HTTPException(400, f"Le classeur {kind.upper()} est illisible ou non pris en charge.") from exc
        documents[kind] = kind
        labels[kind] = str(PureWindowsPath(reference, *parts)) if reference else "/".join(parts)
        data[kind] = content

    @contextmanager
    def open_selection(kind):
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(BytesIO(data[kind]), data_only=True, read_only=True, keep_links=False)
        except (ValueError, KeyError, IndexError, OSError, TypeError) as exc:
            if allow_unreadable:
                unreadable(kind)
                raise ValueError("Classeur illisible.") from exc
            raise HTTPException(400, f"Le classeur {kind.upper()} est illisible ou non pris en charge.") from exc
        try:
            yield workbook
        finally:
            workbook.close()

    preview = _preview(folder_name, reference, documents, labels, open_selection, confirmed_code=confirmed_code)
    preview["warnings"].extend(warnings)
    return preview


def selected_preview(
    folder_name: str = Form(min_length=1, max_length=255),
    folder_reference: str = Form(default="", max_length=2048),
    tdao: UploadFile | None = File(default=None),
    tdsp: UploadFile | None = File(default=None),
):
    return _selected_preview(folder_name, folder_reference, tdao, tdsp)


def _seed_budget_values(db: Session, project_id: str, tdao_file: str | None, lines) -> int:
    """Crée les lignes de charge de travail depuis les heures TDAO.

    Idempotent : les lignes 'Budget TDAO – …' existantes ne sont pas dupliquées.
    """
    if not tdao_file or not lines:
        return 0
    existing = {item.normalized_wording for item in db.query(CdcItem).filter_by(project_id=project_id).all()}
    created = 0
    short = Path(tdao_file).name
    for label, value in lines.items():
        wording = f"Budget TDAO – {label}"
        if wording in existing:
            continue
        db.add(CdcItem(
            project_id=project_id, kind="data", title=wording,
            normalized_wording=wording,
            source_quote=f"TDAO {short} : {value} h ({label})",
            physical_page=1, modality="information", priority="p2",
            confidence=0.9, estimated_hours=float(value),
        ))
        created += 1
    return created


@router.get("/project-import/roots")
def project_import_roots(response: Response):
    operator = current_operator()
    if operator.role == "reader" or operator.project_ids is not None:
        raise HTTPException(403, "Création de projet indisponible pour cet accès")
    response.headers["Cache-Control"] = "no-store"
    return {"roots": list(dict.fromkeys(configured_policy().roots))}


@router.post("/projects/scan")
def scan(payload: ScanRequest):
    return scan_folder(payload.folder.strip())


@router.post("/projects/import", status_code=201)
def import_project(payload: ImportRequest, db: Session = Depends(get_db)):
    preview = scan_folder(payload.folder.strip())
    return _create_project(db, preview, payload.code, payload.title)


@router.post("/projects/scan-selection")
def scan_selection(preview: dict = Depends(selected_preview)):
    return preview


@router.post("/projects/import-selection", status_code=201)
def import_selection(preview: dict = Depends(selected_preview), code: str | None = Form(default=None),
                     title: str | None = Form(default=None), db: Session = Depends(get_db)):
    return _create_project(db, preview, code, title)


def _create_project(db, preview, code, title, *, identifier=None, status="active"):
    with project_creation(db) as (erp, brain, directories):
        return _create_folder_project(erp, brain, directories, preview, code, title,
                                      identifier=identifier, status=status)


def _create_folder_project(db, brain, directories, preview, code, title, *, identifier=None, status="active"):
    from ..services.sage_project_fields import project_fields

    code = (code or preview["code"]).strip()
    try:
        project_code(code)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    sage = project_fields(db, code)
    detected_title = preview["title"].strip()
    if detected_title.casefold() == code.casefold():
        detected_title = sage.get("title", "") or detected_title
    title = (title or detected_title or sage.get("title", "")).strip()
    if len(title) > 255:
        raise HTTPException(400, "Le titre du projet dépasse 255 caractères.")
    if not code or not title:
        raise HTTPException(400, "Code et titre requis (non détectés dans le dossier)")
    exists = db.query(Project).filter(func.lower(func.trim(Project.code)) == code.lower()).first()
    if exists:
        raise HTTPException(409, f"Un projet '{code}' existe déjà")
    if identifier is not None and db.get(Project, identifier) is not None:
        raise HTTPException(409, "Ce projet existe déjà")
    project = Project(
        id=identifier, code=code, title=title, status=status,
        client_name=preview["client_name"] or sage.get("client_name", ""),
        offer_number=preview["offer_number"] or sage.get("offer_number", ""),
        tdao_budget_h=preview["budget_h"],
    )
    db.add(project)
    db.flush()
    folder = preview["folder"]
    links = [("affaire", "Dossier Affaire", folder)] if folder else []
    if folder and preview["tdao_file"]:
        links.append(("dernier_tdao", "TDAO", preview["tdao_file"]))
    if folder and preview["tdsp_file"]:
        links.append(("dernier_tdsp", "TDSP", preview["tdsp_file"]))
    for order, (link_code, libelle, chemin) in enumerate(links):
        db.add(NetworkLink(project_id=project.id, code=link_code, libelle=libelle,
                           chemin=chemin, ordre=order))
    budget_lines = _seed_budget_values(db, project.id, preview["tdao_file"], preview.get("lines", {}))
    from .network_links import _ensure_required
    _ensure_required(db, project.id)
    from ..services.project_autonomy import initialize_policy
    initialize_policy(db, project.id, project.status)
    initialize_knowledge(db, brain, project)
    directories.enter_context(client_directory(db, project.id))
    return {"id": project.id, "code": project.code, "title": project.title,
            "client_name": project.client_name, "offer_number": project.offer_number, "budget_lines": budget_lines,
            "preview": preview}


def _folder_project(db, project_id):
    from ..services.project_operator import require_project_access

    require_project_access(project_id, write=True)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Projet introuvable")
    link = db.query(NetworkLink).filter_by(project_id=project_id, code="affaire").first()
    return project, (link.chemin or "") if link else ""


@router.get("/projects/{project_id}/folder-analysis")
def project_folder(project_id: str, db: Session = Depends(get_db)):
    _, folder = _folder_project(db, project_id)
    return {"folder": folder}


@router.post("/projects/{project_id}/folder-analysis")
def complete_folder_analysis(
    project_id: str,
    folder_name: str = Form(min_length=1, max_length=255),
    folder_reference: str = Form(default="", max_length=1024),
    tdao_path: str = Form(default="", max_length=1024),
    tdsp_path: str = Form(default="", max_length=1024),
    offer_path: str = Form(default="", max_length=1024),
    tdao: UploadFile | None = File(default=None),
    tdsp: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
):
    project, saved_folder = _folder_project(db, project_id)
    folder = folder_reference_path(folder_name, folder_reference)
    if folder.casefold() != saved_folder.casefold():
        raise HTTPException(409, "Le dossier du projet a changé.")
    preview = _selected_preview(folder_name, folder, tdao, tdsp, confirmed_code=project.code,
                                allow_unreadable=True)
    discovered = {
        "offre": (offer_path, None, re.compile(r"\b(?:offre|devis)\b", re.I), {".pdf", ".docx", *EXCEL_EXTS}),
        "dernier_tdao": (tdao_path, tdao, re.compile("tdao", re.I), EXCEL_EXTS),
        "dernier_tdsp": (tdsp_path, tdsp, re.compile("tdsp", re.I), EXCEL_EXTS),
    }
    recorded = []
    for code, (relative, upload, pattern, extensions) in discovered.items():
        relative = relative or ((upload.filename or "") if upload else "")
        if not relative:
            continue
        parts = relative.split("/")
        if (not all(_valid_name(part) for part in parts)
                or not pattern.search(PureWindowsPath(parts[-1]).stem.replace("_", " "))
                or PureWindowsPath(parts[-1]).suffix.lower() not in extensions
                or (upload and upload.filename != relative)):
            raise HTTPException(400, "Un fichier détecté ne correspond pas au dossier du projet.")
        if folder:
            link = db.query(NetworkLink).filter_by(project_id=project_id, code=code).first()
            path = str(PureWindowsPath(folder, *parts))
            if len(path) > 1024:
                preview["warnings"].append(f"Le chemin de {parts[-1]} est trop long pour être enregistré.")
                continue
            if link and not link.chemin:
                link.chemin = path
            if link and link.chemin == path:
                recorded.append(code)

    from ..services.sage_project_fields import project_fields

    sage = project_fields(db, project.code)
    for key in ("client_name", "offer_number"):
        if not getattr(project, key):
            setattr(project, key, sage.get(key) or preview[key])
    if not project.tdao_budget_h:
        project.tdao_budget_h = preview["budget_h"]
    _seed_budget_values(db, project.id, preview["tdao_file"], preview.get("lines", {}))
    db.commit()
    return {"links": recorded, "warnings": preview["warnings"],
            "client_name": project.client_name, "offer_number": project.offer_number}


@router.post("/projects/{project_id}/budgets-from-tdao")
def budgets_from_tdao(project_id: str, db: Session = Depends(get_db)):
    """(Re)charge les heures prévues depuis le TDAO lié."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Projet introuvable")
    link = db.query(NetworkLink).filter_by(project_id=project_id, code="dernier_tdao").first()
    if not link or not (link.chemin or "").strip():
        raise HTTPException(400, "Aucun lien 'dernier_tdao' renseigné (onglet Documents)")
    name, path = linked_tdao(db, project_id, link.chemin)
    created = _seed_budget_values(db, project_id, name, read_tdao_hours(str(path))["lines"])
    if not created:
        raise HTTPException(400, "Aucune ligne budgétaire trouvée dans le TDAO (ou déjà chargées)")
    db.commit()
    return {"created": created}


def linked_tdao(db, project_id, value):
    if os.environ.get('AGENT_PROJECT_FILES_ON_CLIENT') != '1':
        _, path = _scan_path(value.strip(), project_id=project_id)
        return path.name, path
    from sqlalchemy import func
    from ..models import CdcSource
    from .cdc import cdc_storage_root, stored_original

    name = PureWindowsPath(value.strip()).name
    sources = db.query(CdcSource).filter(CdcSource.project_id == project_id,
        func.lower(CdcSource.filename) == name.lower())
    root = cdc_storage_root(create=False).resolve()
    for source in sources.order_by(CdcSource.created_at.desc()):
        if stored_original(source, root):
            return source.filename, Path(source.storage_path)
    raise HTTPException(409, 'Le TDAO n’a pas encore été transmis. Reprenez l’analyse depuis Kiara Windows.')
