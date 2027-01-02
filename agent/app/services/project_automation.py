"""Garde-fous des automatismes mail : aucune action automatique sur une affaire archivée.

Une affaire est archivée dès que son projet Brain (`Project.status`) ou l'affaire
ERP liée par `BrainLink` porte le statut `archived`. L'archive d'un document,
d'une conversation ou d'une pièce n'est jamais confondue avec l'archive de l'affaire.

`archived_brain_ids` lit les deux sources en une requête chacune (aucun N+1).
`safe_archived_brain_ids` est la variante exigée par les automatismes : elle
renvoie `None` si l'état ERP ne peut pas être établi, et l'appelant s'arrête
alors (échec fermé). Les décisions humaines restent possibles, y compris le
rattachement manuel à une affaire archivée.

Le statut est relu à chaque vérification : réactiver une affaire (statut
`active`) rétablit immédiatement les automatismes, sans cache à invalider.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from ..models import Project

logger = logging.getLogger(__name__)

ARCHIVED_STATUS = "archived"


def _erp_archived_brain_ids() -> set[str]:
    """Affaires Brain dont l'affaire ERP liée est archivée (via BrainLink)."""
    from backend.app.db import SessionLocal
    from backend.app.models import BrainLink, Project as ErpProject

    with SessionLocal() as erp:
        rows = erp.query(BrainLink.brain_project_id).join(
            ErpProject, ErpProject.id == BrainLink.project_id
        ).filter(ErpProject.status == ARCHIVED_STATUS).distinct().all()
    return {row[0] for row in rows}


def _archive_state(db: Session) -> tuple[set[str], bool]:
    """Identifiants archivés côté Brain et indicateur de lecture ERP complète."""
    ids = {row[0] for row in db.query(Project.id).filter(
        Project.status == ARCHIVED_STATUS).all()}
    try:
        ids |= _erp_archived_brain_ids()
    except Exception:  # ERP absent, verrouillé ou en erreur
        logger.warning("État d'archive ERP indisponible", exc_info=True)
        return ids, False
    return ids, True


def archived_brain_ids(db: Session) -> set[str]:
    """Identifiants Brain archivés côté Brain ou côté affaire ERP liée.

    `db` est la session Brain de l'appelant. La lecture ERP est tolérante ;
    les automatismes qui exigent une preuve utilisent `safe_archived_brain_ids`.
    """
    return _archive_state(db)[0]


def safe_archived_brain_ids(db: Session) -> set[str] | None:
    """Variante échec fermé : `None` quand l'état d'archive est indéterminé."""
    ids, complete = _archive_state(db)
    return ids if complete else None
