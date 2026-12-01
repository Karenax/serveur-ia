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

from ..schemas import ProjectCreate, ProposalDecision
from . import brain_knowledge, brain_projects


_PROJECT_READS = {
    "/v1/projects": brain_projects.list_projects,
    "/v1/resolution/pending": brain_projects.pending,
    "/v1/stats": brain_projects.knowledge_stats,
}
_MEMORY_STATUS = re.compile(r"/v1/projects/([^/]+)/memory/status\Z")
_KNOWLEDGE_READ = re.compile(r"/v1/projects/([^/]+)/(knowledge|timeline|open-actions|risks|sources)\Z")
_KNOWLEDGE_CHANGE = re.compile(r"/v1/projects/([^/]+)/knowledge/([^/]+)/([^/]+)\Z")
_KNOWLEDGE_VIEWS = {
    "timeline": brain_knowledge.timeline,
    "open-actions": partial(brain_knowledge.validated_by_kind, kind="action"),
    "risks": partial(brain_knowledge.validated_by_kind, kind="risk"),
    "sources": brain_knowledge.sources,
}


def call(method: str, path: str, body=None):
    from ..db import SessionLocal
    url = urlsplit(path)
    scope = {"type": "http", "method": method, "path": url.path, "root_path": ""}
    query = {k: v[-1] for k, v in parse_qs(url.query).items()}
    from .project_access import authorize
    authorize(method, url.path, query=query, body=body)
    read = _PROJECT_READS.get(url.path)
    if method == "GET" and read is not None:
        with SessionLocal() as db:
            return jsonable_encoder(read(db))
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
