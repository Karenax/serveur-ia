"""Invoke the canonical API handlers inside the mono-server process."""
import asyncio
import inspect
import re
from functools import partial
from typing import get_type_hints
from urllib.parse import parse_qs, urlsplit

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, TypeAdapter, ValidationError
from starlette.routing import Match

from ..schemas import ChatQuery, ProjectCreate, ProposalDecision, ResolutionConfirm
from . import brain_knowledge, brain_mail, brain_projects


_READS = {
    "/v1/projects": brain_projects.list_projects,
    "/v1/resolution/pending": brain_projects.pending,
    "/v1/stats": brain_projects.knowledge_stats,
    "/v1/triage/stats": brain_mail.triage_stats,
    "/v1/triage/learning": brain_mail.triage_learning,
}
_MAIL_QUERIES = {
    ("GET", "/v1/sources"): (brain_mail.SourceList, brain_mail.list_sources),
    ("GET", "/v1/triage/queue"): (brain_mail.TriageQueue, brain_mail.triage_queue),
    ("POST", "/v1/triage/run"): (brain_mail.TriageRun, brain_mail.run_triage),
}
_MAIL_CONFIRM = re.compile(r"/v1/resolution/([^/]+)/confirm\Z")
_MAIL_DISCARD = re.compile(r"/v1/sources/([^/]+)/discard\Z")
_TRIAGE_DECISION = re.compile(r"/v1/triage/([^/]+)/(accept|assign|reject)\Z")
_MEMORY_STATUS = re.compile(r"/v1/projects/([^/]+)/memory/status\Z")
_KNOWLEDGE_READ = re.compile(r"/v1/projects/([^/]+)/(knowledge|timeline|open-actions|risks|sources)\Z")
_KNOWLEDGE_CHANGE = re.compile(r"/v1/projects/([^/]+)/knowledge/([^/]+)/([^/]+)\Z")
_KNOWLEDGE_VIEWS = {
    "timeline": brain_knowledge.timeline,
    "open-actions": partial(brain_knowledge.validated_by_kind, kind="action"),
    "risks": partial(brain_knowledge.validated_by_kind, kind="risk"),
    "sources": brain_knowledge.sources,
}


def _validate(schema, value, message):
    try:
        return schema.model_validate(value)
    except ValidationError as exc:
        raise HTTPException(422, message) from exc


def _triage_write(db, proposal_id, action, body):
    if action == "reject":
        return brain_mail.triage_reject(db, proposal_id)
    if action == "assign":
        payload = _validate(brain_mail.TriageAssign, body, "Corps de requête invalide")
        return brain_mail.validate_triage(db, proposal_id, payload.project_id, payload.actor, payload.comment)
    payload = _validate(brain_mail.TriageDecision, body, "Corps de requête invalide")
    return brain_mail.validate_triage(db, proposal_id, None, payload.actor, payload.comment)


async def projects_chat(body: ChatQuery):
    from ..db import SessionLocal
    from .brain_conversation import answer
    from .project_access import authorize

    authorize("POST", "/v1/projects/chat", body=body.model_dump())
    with SessionLocal() as db:
        return jsonable_encoder(await answer(body, db))


def call(method: str, path: str, body=None):
    from ..db import SessionLocal
    url = urlsplit(path)
    scope = {"type": "http", "method": method, "path": url.path, "root_path": ""}
    query = {k: v[-1] for k, v in parse_qs(url.query).items()}
    from .project_access import authorize
    authorize(method, url.path, query=query, body=body)
    read = _READS.get(url.path)
    if method == "GET" and read is not None:
        with SessionLocal() as db:
            return jsonable_encoder(read(db))
    mail_query = _MAIL_QUERIES.get((method, url.path))
    if mail_query:
        schema, command = mail_query
        filters = _validate(schema, query, "Paramètre de requête invalide")
        with SessionLocal() as db:
            return jsonable_encoder(command(db, filters))
    if method == "POST":
        confirmation = _MAIL_CONFIRM.fullmatch(url.path)
        if confirmation:
            payload = _validate(ResolutionConfirm, body or {}, "Corps de requête invalide")
            with SessionLocal() as db:
                return jsonable_encoder(brain_mail.confirm_source(db, confirmation[1], payload))
        discard = _MAIL_DISCARD.fullmatch(url.path)
        if discard:
            with SessionLocal() as db:
                return jsonable_encoder(brain_mail.discard_source(db, discard[1]))
        triage = _TRIAGE_DECISION.fullmatch(url.path)
        if triage:
            with SessionLocal() as db:
                return jsonable_encoder(_triage_write(db, *triage.groups(), body or {}))
    if (method, url.path) == ("GET", "/v1/proposals"):
        try:
            filters = brain_projects.ProposalList.model_validate(query)
        except ValidationError as exc:
            raise HTTPException(422, "Paramètre de requête invalide") from exc
        with SessionLocal() as db:
            return jsonable_encoder(brain_projects.list_proposals(db, filters))
    memory_status = _MEMORY_STATUS.fullmatch(url.path)
    if method == "GET" and memory_status:
        with SessionLocal() as db:
            return jsonable_encoder(brain_projects.mem_status(db, memory_status[1]))
    knowledge_read = _KNOWLEDGE_READ.fullmatch(url.path)
    if method == "GET" and knowledge_read:
        project_id, view = knowledge_read.groups()
        if view == "knowledge":
            try:
                filters = brain_knowledge.KnowledgeList.model_validate(query)
            except ValidationError as exc:
                raise HTTPException(422, "Paramètre de requête invalide") from exc
            with SessionLocal() as db:
                return jsonable_encoder(brain_knowledge.list_knowledge(db, project_id, filters))
        with SessionLocal() as db:
            return jsonable_encoder(_KNOWLEDGE_VIEWS[view](db, project_id))
    knowledge_change = _KNOWLEDGE_CHANGE.fullmatch(url.path)
    if method == "POST" and knowledge_change:
        from .knowledge_defaults import change_status

        try:
            payload = ProposalDecision.model_validate(body or {})
        except ValidationError as exc:
            raise HTTPException(422, "Corps de requête invalide") from exc
        with SessionLocal() as db:
            return change_status(db, *knowledge_change.groups(), payload.actor, payload.comment)
    if (method, url.path) == ("POST", "/v1/projects"):
        try:
            payload = ProjectCreate.model_validate(body or {})
        except ValidationError as exc:
            raise HTTPException(422, "Corps de requête invalide") from exc
        with SessionLocal() as db:
            return brain_projects.create_project(db, payload)
    if (method, url.path) == ("PUT", "/v1/settings/mail"):
        from backend.app.services.project_operator import current_operator
        from ..schemas import MailSettings
        from .settings_service import update_mail

        try:
            payload = MailSettings.model_validate(body or {})
        except ValidationError as exc:
            raise HTTPException(422, "Corps de requête invalide") from exc
        with SessionLocal() as db:
            return update_mail(db, current_operator(), payload)

    from ..main import app

    def routes(router):
        for route in router.routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                yield from routes(included)
            else:
                yield route

    for route in routes(app):
        if not hasattr(route, "endpoint"):
            continue
        match, child = route.matches(scope)
        if match != Match.FULL:
            continue
        endpoint = route.endpoint
        hints = get_type_hints(endpoint)
        with SessionLocal() as db:
            args = {}
            for name, param in inspect.signature(endpoint).parameters.items():
                annotation = hints.get(name, param.annotation)
                if name == "db":
                    args[name] = db
                elif name in child.get("path_params", {}):
                    args[name] = child["path_params"][name]
                elif name in query:
                    try:
                        args[name] = TypeAdapter(annotation).validate_python(query[name])
                    except ValidationError as exc:
                        raise HTTPException(422, "Paramètre de requête invalide") from exc
                elif inspect.isclass(annotation) and issubclass(annotation, BaseModel):
                    try:
                        args[name] = annotation.model_validate(body or {})
                    except ValidationError as exc:
                        raise HTTPException(422, "Corps de requête invalide") from exc
                elif annotation is dict and body is not None:
                    args[name] = body
                elif param.default is inspect.Parameter.empty:
                    raise HTTPException(422, f"Paramètre manquant : {name}")
            result = endpoint(**args)
            if inspect.isawaitable(result):
                result = asyncio.run(result)
            from starlette.responses import Response
            if isinstance(result, Response):
                import json
                content = json.loads(result.body)
                if result.status_code >= 400:
                    raise HTTPException(result.status_code, content)
                return content
            return jsonable_encoder(result)
    raise HTTPException(404, "Route interne inconnue")
