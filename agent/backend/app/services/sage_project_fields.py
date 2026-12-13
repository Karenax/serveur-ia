"""Champs métier d'un projet lus dans les snapshots Sage, sans invention."""
import json
import re
import unicodedata

from sqlalchemy import func

from ..models import Project, SageAchat, SagePointage

FIELDS = {
    "offer_number": (64, {"numerooffre", "numerodoffre", "noffre", "ndoffre", "nooffre", "referenceoffre"}),
    "client_name": (255, {"client", "nomclient", "raisonsocialeclient"}),
    "title": (255, {"intituleaffaire", "titreaffaire", "titreprojet", "libelleaffaire", "libelleprojet"}),
}


def _key(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in text if not unicodedata.combining(c)).casefold())


def _payload(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, (str, bytes, bytearray)):
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError, UnicodeDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def project_fields(db, code: str) -> dict[str, str]:
    wanted = code.strip().casefold()
    if not wanted:
        return {}
    # Older local records may share a code. Do not copy business identity
    # fields to either until this mapping is resolved.
    if db.query(Project.id).filter(func.lower(func.trim(Project.code)) == wanted).limit(2).count() > 1:
        return {}
    aliases = {alias: key for key, (_, names) in FIELDS.items() for alias in names}
    candidates: dict[str, dict[str, str]] = {key: {} for key in FIELDS}
    for model in (SageAchat, SagePointage):
        rows = db.query(model.payload).filter(func.lower(func.trim(model.affaire)) == wanted).yield_per(256)
        for raw, in rows:
            for name, value in _payload(raw).items():
                key = aliases.get(_key(name))
                if key is None or not isinstance(value, str):
                    continue
                text = " ".join(value.split())
                if 0 < len(text) <= FIELDS[key][0] and text not in {"-", "/"}:
                    candidates[key].setdefault(text.casefold(), text)
    return {key: next(iter(values.values())) for key, values in candidates.items() if len(values) == 1}
