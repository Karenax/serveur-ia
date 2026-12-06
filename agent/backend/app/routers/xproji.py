"""Administration of the optional XProji import on Kiara Bureau Pilote."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..services import xproji
from ..services.project_operator import can_manage_references, current_operator


def require_admin() -> None:
    if not can_manage_references(current_operator()):
        raise HTTPException(403, 'Import XProji réservé à l’administrateur du portefeuille.')


router = APIRouter(prefix='/api/v1/xproji', tags=['xproji'], dependencies=[Depends(require_admin)])


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    project_id: str = Field(min_length=1, max_length=128)
    affair_code: str = Field(min_length=1, max_length=128, pattern=r'^[^\x00-\x1f\x7f]+$')


class SelectionUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)
    selections: list[Selection] = Field(max_length=250)
    root_path: str | None = Field(default=None, min_length=1, max_length=1024)
    excluded_project_ids: list[str] | None = Field(default=None, max_length=250)


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    root_path: str = Field(min_length=1, max_length=1024)


def require_source() -> None:
    if not xproji.configured_root():
        raise HTTPException(503, 'Le dossier des exports XProji est à configurer sur le serveur de recette.')


@router.get('')
def configuration(db: Session = Depends(get_db)):
    return xproji.view(db)


@router.put('')
def select_projects(payload: SelectionUpdate, db: Session = Depends(get_db)):
    require_source()
    return xproji.replace_selection(db, payload.revision,
                                    [(row.project_id, row.affair_code) for row in payload.selections],
                                    payload.root_path, payload.excluded_project_ids)


@router.post('/preview')
def preview(payload: PreviewRequest, db: Session = Depends(get_db)):
    require_source()
    return xproji.preview(db, payload.root_path)


@router.post('/run')
def run_import():
    require_source()
    return xproji.run_import()
