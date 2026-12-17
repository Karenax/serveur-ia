"""Create an ERP project and its private knowledge space in one transaction."""
from contextlib import ExitStack, contextmanager
from uuid import uuid4

from app.models import Project as BrainProject
from sqlalchemy import select

from ..models import BrainLink
from .project_archive_transaction import coordinated


@contextmanager
def project_creation(db):
    from app.db import SessionLocal

    with SessionLocal() as owner:
        brain_engine = owner.get_bind()
    # Keep directory cleanup active until the two databases have committed.
    with ExitStack() as directories, coordinated(db, brain_engine) as (erp, brain):
        yield erp, brain, directories


def initialize_knowledge(erp, brain, project):
    """Provision only new knowledge; an existing code never grants access to it."""
    existing = erp.get(BrainLink, project.id)
    if existing is not None:
        return
    occupied = {code.strip().casefold() for code in brain.scalars(select(BrainProject.code))}
    code = (project.code or '').strip()
    if not code or code.casefold() in occupied:
        code = f'ERP-{project.id}'
        while code.casefold() in occupied:
            code = f'ERP-{uuid4()}'
    identifier = str(uuid4())
    brain.execute(BrainProject.__table__.insert().values(
        id=identifier, code=code, name=project.title, status=project.status))
    erp.add(BrainLink(project_id=project.id, brain_project_id=identifier, brain_code=code))
