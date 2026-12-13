"""Atelier : Achats + Pointage alimentés par Sage, BOM manuelle, saisie d'heures."""
from __future__ import annotations
from app.operational_limits import DOCUMENT_IMPORT_BYTES

import csv
import io
import math
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import Field
from ..schemas import DomainInput as BaseModel, IsoDate, TaskStatus
from sqlalchemy.orm import Session
from sqlalchemy import func, text

from ..db import get_db
from ..models import BomLine, CdcItem, NetworkLink, Project, TimeEntry
from ..services.gantt.access import peut, require_couts, require_ecriture, require_lecture
from ..services.project_erp_read import ProjectImports, time_observation, time_source
from ..services.work_hours import column_key, day_value
from ..services.xproji import ProjectForecast, configured_root

router = APIRouter(prefix="/api/v1", tags=["workshop"])

def _for_project(db: Session, model, code: str) -> list:
    code = (code or "").strip().casefold()
    if not code:
        return []
    return db.query(model).filter(func.lower(func.trim(model.affaire)) == code).all()


def _project(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Projet introuvable")
    return project


# ── Achats ──────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/purchases")
def purchases(project_id: str, db: Session = Depends(get_db)):
    require_lecture(project_id)
    return _purchases(db, _project(db, project_id))


# Restrict the legacy Sage payload as well; column labels are not access control.
_SAFE_PURCHASE_KEYS = {
    'affaire', 'fournisseur', 'nomfournisseur', 'raisonsociale', 'designation',
    'designationarticle', 'libelle', 'objet', 'article', 'description', 'statut', 'statutligne',
    'etat', 'date', 'datecommande', 'numerocommande', 'lignecommande',
    'datereccontractuelle', 'daterecrevisee', 'daterecprevue',
    'quantitecommandee', 'quantiterestantarec', 'quantitereceptionnee', 'quantitefacturee', 'quantiteavoir',
}
_PURCHASE_MONEY_KEYS = {
    'montantlignecommandedevisesociete', 'montant', 'montantreceptionne',
    'montantfacture', 'montantavoir', 'devise', 'devisecommande', 'devisesociete',
}


def _purchases(db: Session, project: Project, *, include_costs: bool = False, imports=None) -> dict:
    imports = imports or ProjectImports(db, [project.id], ('achats',))
    health = imports.health[project.id]['achats']
    raw = imports.xproji_records(project.id, 'achats')
    if raw is not None:
        rows = raw if include_costs else [
            {key: row.get(key, '') for key in ('supplier', 'label', 'status', 'date')} for row in raw
        ]
        return {"rows": rows, "columns": [], "count": len(rows), "source": "xproji",
                "source_date": health['source_date'], "source_health": health}
    rows, columns = [], []
    for payload in imports.sage_payloads(project.id, 'achats'):
        selected = {k: v for k, v in payload.items() if column_key(k) in _SAFE_PURCHASE_KEYS}
        if not columns:
            columns = list(selected)[:12]
        visible = {k: selected.get(k, "") for k in columns}
        if include_costs:
            visible.update({k: v for k, v in payload.items() if column_key(k) in
                            _SAFE_PURCHASE_KEYS | _PURCHASE_MONEY_KEYS})
        normalized = {column_key(k): v for k, v in selected.items()}

        def picked(*keys):
            return next((str(normalized[k]) for k in keys if normalized.get(k)), "")

        rows.append({"supplier": picked('nomfournisseur', 'fournisseur', 'raisonsociale'),
                     "label": picked('designationarticle', 'designation', 'libelle', 'objet', 'article', 'description'),
                     "status": picked('statutligne', 'statut', 'etat'),
                     "date": day_value(picked('datecommande', 'date')) or "", "payload": visible})
    return {"rows": rows, "columns": columns, "count": len(rows), "source_health": health,
            **({"source": health['source'], "source_date": health['source_date']} if health['available'] else {})}


# ── Pointage ────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/time-tracking")
def time_tracking(project_id: str, db: Session = Depends(get_db)):
    require_lecture(project_id)
    return _tracking(db, _project(db, project_id))


def _tracking(db: Session, project: Project, *, include_costs: bool = False, imports=None) -> dict:
    imports = imports or ProjectImports(db, [project.id], ('pointages',))
    entries = time_source(db, imports)[project.id]
    observed = time_observation(imports.health[project.id]['pointages'], entries)
    status = observed['source_health']
    by_person: dict[str, list[float]] = {}
    for entry in entries:
        entry.pop('planned', None)
        if not include_costs:
            entry.pop('value', None)
        if entry['hours'] is not None:
            person = entry["person"] or "Non renseigné"
            by_person.setdefault(person, []).append(entry['hours'])
    total = observed['booked_hours']
    return {"entries": entries, "source_health": status,
            **({"source": status['source'], "source_date": status['source_date']} if status['available'] else {}),
            "by_person": [{"person": person, "hours": round(math.fsum(hours), 2)} for person, hours in sorted(by_person.items())],
            "total_hours": None if total is None else round(total, 2)}


class TimeEntryCreate(BaseModel):
    person: str = Field(min_length=1)
    date: IsoDate = ""
    hours: float = Field(ge=0)
    label: str = ""


@router.post("/projects/{project_id}/time-entries", status_code=201)
def add_time_entry(project_id: str, payload: TimeEntryCreate, db: Session = Depends(get_db)):
    _project(db, project_id)
    entry = TimeEntry(project_id=project_id, person=payload.person.strip(),
                      date=payload.date, hours=payload.hours, label=payload.label.strip())
    db.add(entry)
    db.commit()
    return {"id": entry.id}


# ── Pilotage des données XProji ──────────────────────────────────────

TDAO_LOTS = dict(zip((
    'Chiffrage BE', "Suivi d'étude", 'Qualité', 'Suivi étude (HR)', '3D', '2D', 'VR',
    'Calcul', 'Supply', 'Suivi étude automatisme', 'Élec', 'Suivi automatisme', 'Chantier',
    'Montage méca', 'Câblage', 'Essais',
), (
    'chiffrage', 'management', 'qualite', 'suivi_etudes_meca', '3d', '2d', 'vr',
    'calcul', 'supply_meca', 'suivi_etudes_autom', 'elec_prog', 'supply_autom', 'chantier',
    'montage_meca', 'cablage', 'essais',
)))
ForecastAmount = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class ForecastUpdate(BaseModel):
    revision: int = Field(ge=0)


class PurchaseRemainingLine(BaseModel):
    id: str | None = Field(default=None, max_length=36)
    supplier: str = Field(min_length=1, max_length=255)
    label: str = Field(default='', max_length=255)
    remaining_amount: ForecastAmount
    note: str = Field(default='', max_length=500)


class PurchaseRemainingUpdate(ForecastUpdate):
    lines: list[PurchaseRemainingLine] = Field(max_length=1000)


class TimeRemainingUpdate(ForecastUpdate):
    lots: dict[str, ForecastAmount] = Field(max_length=len(TDAO_LOTS))


class ProjectReferenceUpdate(ForecastUpdate):
    sales_price: ForecastAmount | None = None
    purchase_budget: ForecastAmount | None = None
    hours_by_lot: dict[str, ForecastAmount] = Field(max_length=len(TDAO_LOTS))


def _xproji_project(db: Session, project_id: str) -> Project:
    require_lecture(project_id)
    if configured_root() is None:
        raise HTTPException(404, 'Import XProji indisponible sur ce serveur.')
    return _project(db, project_id)


def _tdao_hours(db: Session, project: Project, forecast: ProjectForecast | None) -> dict:
    if forecast is not None and forecast.hours_budget_by_lot:
        return forecast.hours_budget_by_lot
    prefix = 'Budget TDAO – '
    rows = db.query(CdcItem).filter(CdcItem.project_id == project.id,
                                    CdcItem.normalized_wording.startswith(prefix),
                                    CdcItem.knowledge_status.notin_(['rejected', 'superseded']))
    return {TDAO_LOTS[label]: row.estimated_hours for row in rows
            if (label := row.normalized_wording.removeprefix(prefix)) in TDAO_LOTS}


def _tdao_link(db: Session, project_id: str) -> NetworkLink | None:
    return (db.query(NetworkLink).filter_by(project_id=project_id, code='dernier_tdao')
            .filter(func.trim(NetworkLink.chemin) != '').order_by(NetworkLink.ordre, NetworkLink.id).first())


def _views(db: Session, project: Project, *, summary=False) -> dict:
    from ..services.xproji_project_views import financial_view, purchases_view, sales_view, time_view

    imports = ProjectImports(db, [project.id])
    forecast = db.get(ProjectForecast, project.id) if configured_root() is not None else None
    can_view_costs = peut('couts', project_id=project.id)
    can_edit_hours = configured_root() is not None and peut('ecriture', project_id=project.id)
    conditions = {key: dict(value) for key, value in imports.health[project.id].items()}
    hours = _tracking(db, project, include_costs=can_view_costs, imports=imports)
    conditions['pointages'] = hours['source_health']
    hours_by_lot = _tdao_hours(db, project, forecast)
    estimated = forecast.time_remaining if forecast and (forecast.time_remaining_known or forecast.time_remaining) else None
    time = time_view(hours['entries'], hours_by_lot, estimated, hours_budget=project.tdao_budget_h or None,
                     observed_empty=hours['total_hours'] == 0 and hours['source_health']['available'],
                     explicit_remaining_hours=project.remaining_hours if estimated is None else None)
    if hours['source_health']['status'] == 'partial':
        time['total']['booked_value'] = None
    if summary:
        time.pop('collaborators', None)
        time.pop('entries', None)
    result = {
        'source_dates': {key: value['source_date'] for key, value in conditions.items() if value['source_date']},
        'source_health': conditions, 'revision': forecast.revision if forecast else 0,
        'can_view_costs': can_view_costs, 'can_edit_hours': can_edit_hours, 'time': time,
        'sales': None, 'financial': None, 'purchases': None, 'details': {},
        'reference': {'hours_by_lot': hours_by_lot, 'has_tdao': _tdao_link(db, project.id) is not None},
    }
    if not can_view_costs:
        time.pop('cost_coverage', None)
        for row in (*time['lots'], *time.get('collaborators', []), time['total']):
            for key in ('booked_value', 'remaining_cost', 'average_hourly_rate'):
                row.pop(key, None)
        for entry in time.get('entries', []):
            entry.pop('value', None)
        if summary:
            time.pop('lots', None)
        return result

    sales_price = forecast.sales_price if forecast and forecast.sales_price is not None else project.tdao_prix_vente or None
    purchase_budget = forecast.purchase_budget if forecast else None
    purchase_rows = _purchases(db, project, include_costs=True, imports=imports)['rows']
    purchase_remaining = (forecast.purchase_remaining if forecast and
                          (forecast.purchase_remaining_known or forecast.purchase_remaining) else None)
    purchase_data = purchases_view(purchase_rows, purchase_budget, purchase_remaining,
                                   observed=conditions['achats']['available'])
    sales_data = sales_view(imports.xproji_records(project.id, 'ventes') or [], sales_price,
                           observed=conditions['ventes']['available'])
    if purchase_rows and purchase_data['purchase_actual'] is None:
        conditions['achats'].update(status='partial', reason='unknown_purchase_amounts', complete=False)
    if sales_data['coverage']['rows'] and any(sales_data[key] is None for key in
                                              ('ordered_amount', 'delivered_amount', 'net_invoiced_amount')):
        conditions['ventes'].update(status='partial', reason='unknown_sales_amounts', complete=False)
    pointages, achats = conditions['pointages'], conditions['achats']
    coherent = (achats['complete'] and pointages['complete'] and achats['source'] == pointages['source'] and
                bool(achats['source_date']) and achats['source_date'] == pointages['source_date'])
    financial = financial_view(sales_price, purchase_data, time, coherent=coherent)
    result.update(sales=sales_data, financial=financial, purchases=purchase_data)
    if summary:
        time.pop('lots', None)
        for key in ('supplier_totals', 'purchase_lines', 'remaining_lines'):
            purchase_data.pop(key, None)
        for key in ('status_totals', 'sales_lines'):
            sales_data.pop(key, None)
    else:
        result['details'] = {key: rows for key in conditions if key not in ('achats', 'pointages')
                             if (rows := imports.xproji_records(project.id, key)) is not None}
    result['reference'].update(sales_price=sales_price, purchase_budget=purchase_budget)
    return result


def read_project_metrics(db: Session, project_id: str, *, summary=False) -> dict:
    """Shared, read-only view. Scope and financial masking also apply internally."""
    require_lecture(project_id)
    return _views(db, _project(db, project_id), summary=summary)


@router.get('/projects/{project_id}/xproji-views')
def xproji_views(project_id: str, db: Session = Depends(get_db)):
    return _views(db, _xproji_project(db, project_id))


def _forecast_for_update(db: Session, project_id: str, revision: int) -> tuple[Project, ProjectForecast]:
    db.execute(text('BEGIN IMMEDIATE'))
    project = _xproji_project(db, project_id)
    forecast = db.get(ProjectForecast, project_id)
    actual_revision = forecast.revision if forecast else 0
    if revision != actual_revision:
        raise HTTPException(409, 'La prévision a changé. Actualisez le projet avant d’enregistrer.')
    if forecast is None:
        forecast = ProjectForecast(project_id=project_id)
        db.add(forecast)
    forecast.revision = actual_revision + 1
    return project, forecast


@router.put('/projects/{project_id}/xproji-views/purchase-remaining')
def xproji_purchase_remaining(project_id: str, payload: PurchaseRemainingUpdate, db: Session = Depends(get_db)):
    require_couts(project_id)
    project, forecast = _forecast_for_update(db, project_id, payload.revision)
    existing = {row['id'] for row in forecast.purchase_remaining or []}
    ids = [row.id for row in payload.lines if row.id]
    if len(ids) != len(set(ids)) or not set(ids) <= existing:
        raise HTTPException(422, 'Chaque ligne existante doit appartenir une seule fois à ce projet.')
    forecast.purchase_remaining = [line.model_dump(mode='json') | {'id': line.id or str(uuid4())}
                                   for line in payload.lines]
    forecast.purchase_remaining_known = True
    db.commit()
    return _views(db, project)


@router.put('/projects/{project_id}/xproji-views/time-remaining')
def xproji_time_remaining(project_id: str, payload: TimeRemainingUpdate, db: Session = Depends(get_db)):
    require_ecriture(project_id)
    if not payload.lots.keys() <= set(TDAO_LOTS.values()):
        raise HTTPException(422, 'Un lot du reste à faire est inconnu.')
    project, forecast = _forecast_for_update(db, project_id, payload.revision)
    forecast.time_remaining = payload.model_dump(mode='json')['lots']
    forecast.time_remaining_known = bool(payload.lots)
    project.remaining_hours = float(sum(payload.lots.values(), Decimal(0))) if payload.lots else None
    db.commit()
    return _views(db, project)


def _set_project_reference(project: Project, forecast: ProjectForecast, payload: ProjectReferenceUpdate):
    values = payload.model_dump(mode='json')
    forecast.purchase_budget = values['purchase_budget']
    forecast.sales_price = values['sales_price']
    forecast.hours_budget_by_lot = values['hours_by_lot']
    project.tdao_prix_vente = float(payload.sales_price or 0)
    project.tdao_budget_h = float(sum(payload.hours_by_lot.values(), Decimal(0)))


@router.put('/projects/{project_id}/xproji-views/reference')
def xproji_update_reference(project_id: str, payload: ProjectReferenceUpdate, db: Session = Depends(get_db)):
    require_couts(project_id)
    if not payload.hours_by_lot.keys() <= set(TDAO_LOTS.values()):
        raise HTTPException(422, 'Un lot du budget est inconnu.')
    project, forecast = _forecast_for_update(db, project_id, payload.revision)
    _set_project_reference(project, forecast, payload)
    db.commit()
    return _views(db, project)


def _tdao_reference_number(value: object, cell: str, *, rounded: bool = False) -> Decimal:
    raw = ''.join(str(value).upper().replace('EUR', '').replace('€', '').split())
    if ',' in raw and '.' in raw:
        thousands = '.' if raw.rindex(',') > raw.rindex('.') else ','
        raw = raw.replace(thousands, '')
    try:
        number = Decimal(raw.replace(',', '.'))
        if not number.is_finite() or not 0 <= number < 10**12:
            raise InvalidOperation
        if rounded:
            return number.quantize(Decimal(1), rounding=ROUND_HALF_UP)
        if number == number.to_integral_value():
            return number
    except InvalidOperation:
        pass
    raise HTTPException(422, f'Valeur TDAO invalide dans la cellule {cell}.')


@router.get('/projects/{project_id}/xproji-views/reference/tdao')
def xproji_tdao_reference(project_id: str, db: Session = Depends(get_db)):
    from .scan import HOUR_CELLS, TDAO_CELLS, _is_real, _open, linked_tdao

    require_couts(project_id)
    project = _xproji_project(db, project_id)
    link = _tdao_link(db, project_id)
    if link is None:
        raise HTTPException(422, 'Associez le dernier TDAO au projet dans Documents.')
    filename, path = linked_tdao(db, project_id, link.chemin)
    try:
        with _open(str(path)) as workbook:
            identity = next((ws for ws in workbook.worksheets if 'accueil' in ws.title.casefold()), None)
            if identity is not None:
                code = str(identity[TDAO_CELLS['project_code']].value or '').strip()
                if _is_real(code) and code.casefold() != project.code.strip().casefold():
                    raise HTTPException(422, 'Le code d’affaire du TDAO diffère du code du projet.')
            sheet = next((ws for ws in workbook.worksheets
                          if str(ws['J135'].value or '').strip() == 'TOTAL HEURES PREVUES'), None)
            if sheet is None:
                raise HTTPException(422, 'Le tableau des heures prévues est introuvable dans le TDAO.')
            hours_by_lot = {TDAO_LOTS[label]: str(_tdao_reference_number(sheet[cell].value or 0, cell))
                            for cell, label in HOUR_CELLS}
            prices = {field: str(_tdao_reference_number(value, cell, rounded=True)) if value not in (None, '') else None
                      for field, cell in (('sales_price', 'N123'), ('purchase_budget', 'N124'))
                      if (value := sheet[cell].value) is not None}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(422, 'Le classeur TDAO est illisible. Vérifiez le lien et le format du fichier.') from error
    return {'filename': filename, 'hours_by_lot': hours_by_lot,
            'sales_price': prices.get('sales_price'), 'purchase_budget': prices.get('purchase_budget')}


# ── BOM ─────────────────────────────────────────────────────────────

def _bom_read(db: Session, project_id: str) -> dict:
    lines = db.query(BomLine).filter_by(project_id=project_id).order_by(BomLine.position, BomLine.id).all()
    rows = [{"id": line.id, "reference": line.reference, "designation": line.designation,
             "quantity": line.quantity,
             "supplier": line.supplier, "status": line.status} for line in lines]
    return {"lines": rows, "count": len(rows)}


def _bom_append_position(db: Session, project_id: str) -> int:
    db.execute(text("BEGIN IMMEDIATE"))
    return db.query(func.coalesce(func.max(BomLine.position), -1) + 1).filter(
        BomLine.project_id == project_id).scalar()


class BomLineCreate(BaseModel):
    reference: str = ""
    designation: str = Field(min_length=1)
    quantity: float = Field(ge=0, default=1)
    supplier: str = ""
    status: TaskStatus = "todo"


class BomLinePatch(BaseModel):
    reference: str | None = None
    designation: str | None = None
    quantity: float | None = Field(default=None, ge=0)
    supplier: str | None = None
    status: TaskStatus | None = None


@router.get("/projects/{project_id}/bom")
def get_bom(project_id: str, db: Session = Depends(get_db)):
    _project(db, project_id)
    return _bom_read(db, project_id)


@router.post("/projects/{project_id}/bom", status_code=201)
def add_bom_line(project_id: str, payload: BomLineCreate, db: Session = Depends(get_db)):
    _project(db, project_id)
    position = _bom_append_position(db, project_id)
    line = BomLine(project_id=project_id, reference=payload.reference.strip(),
                   designation=payload.designation.strip(), quantity=payload.quantity, supplier=payload.supplier.strip(),
                   status=payload.status, position=position)
    db.add(line)
    db.commit()
    return {"id": line.id}


@router.patch("/projects/{project_id}/bom/{line_id}")
def patch_bom_line(project_id: str, line_id: str, payload: BomLinePatch,
                   db: Session = Depends(get_db)):
    line = db.query(BomLine).filter_by(id=line_id, project_id=project_id).first()
    if not line:
        raise HTTPException(404, "Ligne introuvable")
    for field in ("reference", "designation", "quantity", "supplier", "status"):
        value = getattr(payload, field)
        if value is not None:
            setattr(line, field, value.strip() if isinstance(value, str) else value)
    db.commit()
    return {"id": line.id}


@router.post("/projects/{project_id}/bom/import")
def import_bom_csv(project_id: str, file: UploadFile = File(...),
                   db: Session = Depends(get_db)):
    _project(db, project_id)
    raw = file.file.read(DOCUMENT_IMPORT_BYTES + 1)
    if len(raw) > DOCUMENT_IMPORT_BYTES:
        raise HTTPException(413, "CSV limité à 50 MiB")
    content = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            content = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if content is None:
        raise HTTPException(400, "Encodage CSV non pris en charge")
    rows = _bom_csv_rows(content)
    _, headers = next(rows, (1, []))
    if not any(header.strip() for header in headers):
        raise HTTPException(400, "CSV sans en-tête")
    names = ["".join(c for c in unicodedata.normalize("NFKD", name.casefold().strip())
                     if not unicodedata.combining(c)) for name in headers]
    named_headers = [name for name in names if name]
    if len(set(named_headers)) != len(named_headers):
        raise HTTPException(422, "Noms de colonnes en double à la ligne 1")
    aliases = {
        "reference": ("reference", "repere", "ref"),
        "designation": ("designation", "libelle", "article"),
        "quantity": ("quantite", "qte", "qty"),
        "supplier": ("fournisseur",),
    }
    columns = {}
    for field, tokens in aliases.items():
        exact = next((i for i, name in enumerate(names) if name in tokens), None)
        columns[field] = exact if exact is not None else next(
            (i for i, name in enumerate(names) if any(token in name for token in tokens)), None)
    if columns["designation"] is None:
        raise HTTPException(422, "Colonne Désignation manquante à la ligne 1. Séparez les colonnes avec un point-virgule.")
    mapped = [index for index in columns.values() if index is not None]
    if len(set(mapped)) != len(mapped):
        raise HTTPException(422, "Colonnes ambiguës à la ligne 1. Séparez les colonnes avec un point-virgule.")

    lines = []
    for row_index, (line_number, row) in enumerate(rows, start=1):
        if row_index > 100000:
            raise HTTPException(413, "CSV limité à 100000 lignes")
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(headers):
            raise HTTPException(422, f"{len(row)} colonnes à la ligne {line_number}, {len(headers)} attendues")
        values = {field: row[index].strip() if index is not None else "" for field, index in columns.items()}
        if not values["designation"]:
            raise HTTPException(422, f"Désignation manquante à la ligne {line_number}")
        try:
            quantity = float((values["quantity"] or "1").replace(" ", "").replace(",", "."))
        except ValueError as exc:
            raise HTTPException(422, f"Quantité invalide à la ligne {line_number}") from exc
        if not math.isfinite(quantity) or quantity < 0:
            raise HTTPException(422, f"Quantité invalide à la ligne {line_number}")
        lines.append(BomLine(project_id=project_id, reference=values["reference"],
                             designation=values["designation"], quantity=quantity,
                             supplier=values["supplier"], status="todo"))

    if not lines:
        return {"created": 0}
    position = _bom_append_position(db, project_id)
    for index, line in enumerate(lines, start=position):
        line.position = index
    db.add_all(lines)
    db.commit()
    return {"created": len(lines)}


def _bom_csv_rows(content: str):
    reader = csv.reader(io.StringIO(content, newline=""), delimiter=";", strict=True)
    while True:
        line_number = reader.line_num + 1
        try:
            row = next(reader, None)
        except csv.Error as exc:
            raise HTTPException(422, f"Format CSV invalide à la ligne {line_number}") from exc
        if row is None:
            return
        if row:
            yield line_number, row
