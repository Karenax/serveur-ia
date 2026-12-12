"""Closed scope requests and human decisions on versioned suggestions."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.meeting_session_schemas import Closed
from app.services import meeting_sessions as sessions
from app.services import session_enhancements as enhancements

router = APIRouter(prefix='/api/v1/meeting-sessions', tags=['session-assistant'])


class Revision(Closed):
    expected_revision: int = Field(ge=1)


class Decision(Revision):
    decision: Literal['accept', 'reject']


def context(db, sid, expected=None, write=False):
    sessions.require_enabled(db)
    row = sessions.get_session(db, sid, write=write)
    if expected is not None and row.revision != expected:
        raise HTTPException(409, 'La séance a évolué ; actualiser avant cette action')
    return row


@router.get('/{sid}/enhancements')
def proposals(sid: str, db: Session = Depends(get_db)):
    return enhancements.list_proposals(db, context(db, sid))


@router.post('/{sid}/enhancements')
async def enhance(sid: str, body: Revision, db: Session = Depends(get_db)):
    return await enhancements.propose(db, context(db, sid, body.expected_revision, True))


@router.post('/{sid}/enhancements/{proposal_id}/decision')
def decide(sid: str, proposal_id: str, body: Decision, db: Session = Depends(get_db)):
    return enhancements.decide(db, context(db, sid, write=True), proposal_id, body.decision, body.expected_revision)
