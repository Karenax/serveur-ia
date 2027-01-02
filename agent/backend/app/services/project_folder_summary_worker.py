"""Synthèse automatique du dossier de projet, après chaque scan terminé.

Le planificateur des dossiers écrit un ``manifest.json`` complet à la fin de
chaque lecture. Ce module surveille ce manifeste dans le cache privé de
l'affaire et ne traite qu'une génération nouvelle : une même lecture n'est
jamais synthétisée deux fois, et aucun dossier n'est relu ici. Les textes
proviennent uniquement du cache du corpus (``_load_cached`` / ``_cache_path``) ;
un texte attendu mais absent interrompt la synthèse au lieu de rescanner.

La synthèse tourne dans son propre fil, distinct de celui des scans : elle ne
bloque jamais les lectures suivantes. Un verrou de fichier par affaire empêche
deux synthèses simultanées, et l'état durable reste privé à l'affaire. Un échec
est repris après quinze minutes, sans rescanner : seuls les textes déjà en
cache sont réutilisés et les appels réussis restent dans le cache de synthèse.

Avant toute lecture et avant toute publication, l'ownership, l'unicité du
mapping Brain, la racine autorisée et la génération du manifeste sont
revalidés exactement comme pour la synchronisation. Hors recette explicite,
une seule passerelle locale du service est utilisée : aucune donnée ne part
vers un tiers.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import logging
import os
from pathlib import Path
import threading
from datetime import datetime, timezone

from backend.app.models import BrainLink, Project, ProjectOwnership

from ..db import SessionLocal as ERP
from . import project_folder_corpus as corpus
from . import project_folder_schedule as schedule

logger = logging.getLogger(__name__)

STATE_DIRECTORY = "syntheses"
STATE_VERSION = 1
MANIFEST_NAME = "manifest.json"
SUMMARY_NAME = "summary.json"
TICK_SECONDS = 60
# Marge laissée à l'enveloppe JSON du transport autour des messages utiles.
JSON_MARGIN_BYTES = 512
NORMAL_MODEL = "fred-qwen"
CONTENT_STATUSES = frozenset({"read", "partial"})
READY_STATUSES = frozenset({"refreshed", "unchanged"})
RESULT_STATUSES = frozenset({"refreshed", "unchanged", "empty"})
FIELDS = ("path", "size", "kind", "sha256", "duplicate_of", "reason", "mtime_ns")
KNOWLEDGE_MODULE = "backend.app.services.project_folder_knowledge"

_thread = None
_stop = threading.Event()
_lifecycle = threading.Lock()


class Stale(RuntimeError):
    """Le manifeste ne correspond plus à l'état autorisé de l'affaire."""


class MissingText(RuntimeError):
    """Un texte lu par le scan manque au cache privé : synthèse refusée."""


def _state_file(project_id):
    return schedule._state_root() / STATE_DIRECTORY / (schedule._identifier(project_id) + ".json")


def _load_state(project_id):
    """État privé de l'affaire, ou un état vide s'il est absent ou illisible."""
    try:
        path = _state_file(project_id)
    except schedule.Skip:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or payload.get("version") != STATE_VERSION:
        return {}
    return payload


def _manifest(cache):
    try:
        payload = json.loads((Path(cache) / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _complete_manifest(cache):
    """Manifeste d'un scan terminé et complet, sinon ``None``.

    Un manifeste partiel (scan interrompu) ne prouve pas la couverture du
    dossier : il n'est jamais synthétisé.
    """
    manifest = _manifest(cache)
    if manifest is None:
        return None
    if manifest.get("version") != corpus.CACHE_VERSION:
        return None
    if manifest.get("phase") != "complete":
        return None
    entries = manifest.get("entries")
    total = manifest.get("total")
    if not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
        return None
    if isinstance(total, bool) or not isinstance(total, int) or total != len(entries):
        return None
    return manifest


def _entry_identity(entry):
    """Empreinte stable d'une entrée : chemin, empreinte, état et horodatage."""
    return [entry.get("path"), entry.get("sha256"), entry.get("status"),
            entry.get("size"), entry.get("mtime_ns"), entry.get("duplicate_of"),
            entry.get("reason"), entry.get("kind"), entry.get("pages")]


def _generation(manifest):
    """Identité d'une génération de scan, sans chemin absolu.

    Les entrées sont hachées par leur chemin, leur empreinte, leur état et leur
    horodatage, avec la racine : un dossier remplacé à la même date de scan ne
    conserve donc jamais la génération précédente.
    """
    entries = [_entry_identity(entry) if isinstance(entry, dict) else entry
               for entry in manifest.get("entries") or []]
    body = {"version": manifest.get("version"), "phase": manifest.get("phase"),
            "generated_at": manifest.get("generated_at"), "total": manifest.get("total"),
            "counts": manifest.get("counts"), "root": manifest.get("root"),
            "entries": entries}
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _root_matches(manifest, root):
    written = manifest.get("root")
    if not isinstance(written, str) or not written.strip():
        return False
    return schedule._normalized(written) == schedule._normalized(root)


def _rows(cache, manifest, root):
    """Relire les textes du seul cache privé, dans l'ordre du manifeste."""
    if not _root_matches(manifest, root):
        raise Stale("manifeste_autre_racine")
    rows = []
    for entry in manifest.get("entries") or []:
        row = {field: entry.get(field) for field in FIELDS}
        status = entry.get("status")
        row["status"] = status
        row["text"] = ""
        if status in CONTENT_STATUSES:
            sha256 = entry.get("sha256")
            if not isinstance(sha256, str) or not sha256:
                raise MissingText("empreinte_absente")
            suffix = Path(str(entry.get("path") or "")).suffix
            cached = corpus._load_cached(corpus._cache_path(Path(cache), sha256, suffix),
                                         sha256)
            if cached is None:
                raise MissingText("texte_absent_du_cache")
            row["text"] = cached["text"]
        rows.append(row)
    return rows


def _knowledge_module():
    """Module voisin des connaissances, ou ``None`` quand il n'est pas livré.

    Son absence laisse les synthèses de scan inchangées : les tests sans Brain
    et un déploiement sans connaissances continuent de fonctionner.
    """
    try:
        return importlib.import_module(KNOWLEDGE_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name == KNOWLEDGE_MODULE:
            return None
        raise


def _knowledge(project_id, brain_id, owner_id, manifest):
    """Lignes complémentaires du module voisin et leur empreinte stable.

    Le module rend déjà des lignes scindées par source, avec un chemin virtuel
    stable, ``kind='document'``, ``status='read'`` et le texte complet. Elles
    sont lues après les documents du scan, sans troncature. Retourne
    ``(rows, digest)`` ; sans module, ``(None, None)``. Une révocation de droits
    se traduit par un digest différent (ou par une exception, traitée par
    l'appelant) : aucun rapport ancien n'est alors servi.
    """
    module = _knowledge_module()
    if module is None:
        return None, None
    produced = module.rows(project_id, brain_id, owner_id, manifest)
    rows = []
    for row in produced or ():
        if not isinstance(row, dict):
            continue
        path = row.get("path")
        text = row.get("text")
        if not isinstance(path, str) or not path.strip() or path != path.strip():
            continue
        if not isinstance(text, str) or not text:
            continue
        rows.append({"path": path, "kind": "document", "status": "read", "text": text})
    rows.sort(key=lambda item: item["path"])
    body = json.dumps([[row["path"], hashlib.sha256(row["text"].encode("utf-8")).hexdigest()]
                       for row in rows], ensure_ascii=False, sort_keys=True).encode("utf-8")
    return rows, hashlib.sha256(body).hexdigest()


def _validate(project_id, owner_id, brain_id, link_id, configured, root, cache, generation,
              knowledge=None):
    """``validate`` de la synthèse : droits, racine, génération et connaissances."""
    rights = schedule._validator(project_id, owner_id, brain_id, link_id, configured, root)

    def validate(*_args, **_kwargs):
        rights()
        manifest = _complete_manifest(cache)
        if manifest is None or _generation(manifest) != generation:
            raise Stale("scan_modifie")
        if not _root_matches(manifest, root):
            raise Stale("manifeste_autre_racine")
        if knowledge is not None:
            try:
                _rows_now, digest = _knowledge(project_id, brain_id, owner_id, manifest)
            except Exception:
                raise Stale("connaissances_modifiees")
            if digest != knowledge:
                raise Stale("connaissances_modifiees")
        return True

    return validate


def _recette():
    """Synthèse de recette : uniquement sous double autorisation explicite."""
    return os.environ.get("AGENT_TESTING") == "1" and os.environ.get("AGENT_TEST_FOLDER_LLM") == "1"


def _service_provider():
    """Service normal : passerelle locale du serveur, un fil, aucun tiers."""
    from kiara_shared.agent_http import PROJECT_PROGRESS_MAX_BYTES

    from . import project_autonomy
    from .project_autonomy import inputs

    gateway = inputs.local_gateway()
    if not gateway:
        raise RuntimeError("passerelle_locale_indisponible")
    budget = PROJECT_PROGRESS_MAX_BYTES - JSON_MARGIN_BYTES
    if budget < 1024:
        raise RuntimeError("budget_de_synthese_indisponible")

    def complete(messages):
        body = json.dumps({"model": NORMAL_MODEL, "messages": messages},
                          ensure_ascii=False).encode("utf-8")
        if len(body) > PROJECT_PROGRESS_MAX_BYTES:
            raise ValueError("Requête de synthèse trop volumineuse")
        return project_autonomy._completion(gateway, messages, deep=True)

    return complete, NORMAL_MODEL, budget, 1


def _test_provider():
    """Recette seulement : script local sur 127.0.0.1, trois fils, texte borné."""
    from scripts.audit_project_folder import (
        _client, _model_choice, _models, local_complete,
    )

    client = _client()
    model, n_ctx = _model_choice(_models(client))
    if isinstance(n_ctx, bool) or not isinstance(n_ctx, int) or n_ctx < 2:
        raise RuntimeError("fenetre_de_contexte_invalide")
    return local_complete(client, model), model, n_ctx // 2, 3


def _provider():
    return _test_provider() if _recette() else _service_provider()


def _refresh():
    """Import différé : la surveillance démarre sans le moteur de synthèse."""
    from .project_folder_summary import refresh_summary

    return refresh_summary


def _save_state(project_id, owner_id, brain_id, generation, status, now, reason="", result=None,
                publication=None, knowledge=None):
    previous = _load_state(project_id)
    if previous.get("owner_id") != owner_id or previous.get("brain_project_id") != brain_id:
        previous = {}
    failures = int(previous.get("failures") or 0)
    if status in ("ready", "empty"):
        last_success, retry_after, failures = schedule._iso(now), None, 0
    else:
        last_success = previous.get("last_success")
        retry_after = schedule._iso(now + schedule.RETRY_DELAY)
        if status == "failed":
            failures += 1
    payload = {
        "version": STATE_VERSION,
        "project_id": project_id,
        "owner_id": owner_id,
        "brain_project_id": brain_id,
        "generation": generation,
        "status": status,
        "reason": reason,
        "last_attempt": schedule._iso(now),
        "last_success": last_success,
        "retry_after": retry_after,
        "failures": failures,
        "summary": result if isinstance(result, dict) else None,
        "publication": publication if isinstance(publication, dict) else None,
        "knowledge": knowledge,
        "updated_at": schedule._iso(datetime.now(timezone.utc)),
    }
    schedule._write_json(_state_file(project_id), payload)
    return payload


def _due(state, generation, now, *, brain_id=None, published_ok=True, knowledge=None):
    """Une génération n'est traitée qu'une fois ; un échec attend sa reprise.

    Une génération déjà aboutie n'est reprise que si son rapport publié manque,
    a été corrompu ou appartient à un autre mapping Brain : le cache de synthèse
    est alors réutilisé au tour suivant au lieu de servir un ancien rapport. Les
    textes complémentaires comptent aussi : un changement de connaissance, même
    sans nouveau scan, rend la synthèse due, et une révocation de droits change
    l'empreinte ou fait échouer la lecture.
    """
    if state.get("generation") != generation:
        return True
    if brain_id is not None and state.get("brain_project_id") != brain_id:
        return True
    if knowledge is not None and state.get("knowledge") != knowledge:
        return True
    status = state.get("status")
    if status == "empty":
        return False
    if status == "ready":
        return not published_ok
    retry = schedule._parse(state.get("retry_after"))
    return retry is None or now >= retry


def _result_status(result):
    if not isinstance(result, dict):
        raise ValueError("resultat_de_synthese_invalide")
    status = result.get("status")
    if status not in RESULT_STATUSES:
        raise ValueError("statut_de_synthese_inconnu")
    return "ready" if status in READY_STATUSES else "empty"


def _summary(project_id, brain_id, owner_id, status, reason="", generation=None, result=None):
    summary = {"project_id": project_id, "brain_project_id": brain_id, "owner_id": owner_id,
               "status": status, "reason": reason, "generation": generation}
    if isinstance(result, dict):
        summary["summary"] = result
    return summary


def _process(project_id, now, *, real=False):
    """Traiter une affaire sous verrou déjà tenu ; ``None`` si rien de nouveau.

    ``now`` est l'instant de référence de l'affaire, calculé après son verrou.
    En conditions réelles (``real``), un échec fixe sa reprise depuis l'heure
    réelle de l'échec ; avec une horloge injectée, ``now`` reste la référence.
    """
    state = _load_state(project_id)
    with ERP() as erp:
        project = erp.get(Project, project_id)
        ownership = erp.get(ProjectOwnership, project_id)
        mapping = erp.get(BrainLink, project_id)
        if project is None or ownership is None or mapping is None:
            return None
        if schedule._is_archived(project):
            # Aucun automatisme pour une affaire archivée : ni connaissance,
            # ni reprise, ni synthèse, même si une génération semble due.
            return None
        owner_id = ownership.owner_id
        brain_id = mapping.brain_project_id
        if not isinstance(owner_id, str) or not schedule._IDENTIFIER.match(owner_id):
            return None
        if state.get("owner_id") != owner_id:
            state = {}
        cache = schedule._cache_dir(owner_id, project_id)
        manifest = _complete_manifest(cache)
        if manifest is None:
            return None
        generation = _generation(manifest)
        try:
            knowledge_rows, knowledge = _knowledge(project_id, brain_id, owner_id, manifest)
        except Exception:
            _invalidate_summary(cache)
            _save_state(project_id, owner_id, brain_id, None, "skipped", now,
                        "connaissances_indisponibles")
            return _summary(project_id, brain_id, owner_id, "skipped",
                            "connaissances_indisponibles")
        published = _published_ok(cache, state)
        if not _due(state, generation, now, brain_id=brain_id,
                    published_ok=published is not None, knowledge=knowledge):
            return None
        try:
            schedule._check_brain_unique(erp, project_id, brain_id)
            link, configured, root = schedule._authorized_root(erp, project, owner_id)
        except schedule.Skip as exc:
            reason = str(exc)
            _save_state(project_id, owner_id, brain_id, None, "skipped", now, reason)
            return _summary(project_id, brain_id, owner_id, "skipped", reason)

    if not _root_matches(manifest, root):
        _save_state(project_id, owner_id, brain_id, None, "skipped", now,
                    "manifeste_autre_racine")
        return _summary(project_id, brain_id, owner_id, "skipped", "manifeste_autre_racine")

    validate = _validate(project_id, owner_id, brain_id, link.id, configured, root,
                         cache, generation, knowledge)
    result = None
    reason = ""
    status = "failed"
    try:
        validate()
        rows = _rows(cache, manifest, root)
        complete, model, batch_bytes, workers = _provider()

        def guarded(messages):
            # Garde légère avant chaque nouvel appel : seul l'état ERP est relu,
            # jamais le dossier ni son cache.
            schedule._require_not_archived(project_id)
            return complete(messages)

        result = _refresh()(cache=cache, rows=rows, complete=guarded, model=model,
                            batch_bytes=batch_bytes, validate=validate, workers=workers,
                            knowledge_rows=knowledge_rows or (), cleanup=True)
        validate()
        status = _result_status(result)
    except schedule.Archived:
        # Archivage pendant la synthèse : rien n'est publié ni replanifié, le
        # rapport précédent reste accessible en lecture manuelle autorisée.
        return _summary(project_id, brain_id, owner_id, "skipped", "projet_archive",
                        generation)
    except schedule.Skip as exc:
        reason = str(exc)
        _save_state(project_id, owner_id, brain_id, None, "skipped", now, reason)
        return _summary(project_id, brain_id, owner_id, "skipped", reason)
    except Exception as exc:
        reason = reason or type(exc).__name__
    failed_at = schedule._real_now() if real else now
    if status == "ready":
        published = _published(cache)
        if published is None:
            status, reason = "failed", "rapport_absent"
    if status in ("ready", "empty"):
        publication = None
        if status == "ready":
            publication = {"fingerprint": published.get("fingerprint"),
                           "generated_at": published.get("generated_at")}
        _save_state(project_id, owner_id, brain_id, generation, status, now, "", result,
                    publication=publication, knowledge=knowledge)
        logger.info("Synthèse du dossier de projet %s : %s", project_id, result.get("status"))
        return _summary(project_id, brain_id, owner_id, status, "", generation, result)
    logger.warning("Synthèse du dossier de projet en échec (%s)", reason)
    _save_state(project_id, owner_id, brain_id, generation, "failed", failed_at, reason,
                knowledge=knowledge)
    return _summary(project_id, brain_id, owner_id, "failed", reason, generation)


def run_due(now=None, stop=None):
    """Synthétiser les dossiers dont le scan a livré une nouvelle génération.

    ``now`` est une horloge UTC injectable ; ``stop`` est le signal d'arrêt du
    fil dédié. Seules les générations complètes et non encore traitées sont
    proposées : aucune lecture de dossier n'est déclenchée ici. Sans ``now``,
    l'instant de référence est relu pour chaque affaire après son verrou.
    """
    summaries = []
    for project_id, _owner_id in schedule._candidates():
        if stop is not None and stop.is_set():
            break
        try:
            schedule._identifier(project_id)
            with schedule._named_lock("synthese-" + project_id):
                reference = schedule._real_now() if now is None else schedule._utc(now)
                summary = _process(project_id, reference, real=now is None)
        except (schedule.LockBusy, schedule.Skip):
            continue
        except Exception as exc:
            logger.warning("Surveillance des synthèses en échec (%s)", type(exc).__name__)
            continue
        if summary is not None:
            summaries.append(summary)
    return summaries


def _next_due(state, status, now):
    """Prochaine lecture prévue : reprise imminente, sinon 1 jour ou 3 jours.

    Une reprise échue est due à l'instant même : l'échéance annoncée ne peut pas
    être repoussée par un délai normal déjà dépassé.
    """
    retry = schedule._parse(state.get("retry_after"))
    if retry is not None:
        return retry if retry > now else now
    last = schedule._parse(state.get("last_success"))
    if last is None:
        return now
    interval = schedule.ACTIVE_INTERVAL if status == "active" else schedule.IDLE_INTERVAL
    return last + interval


def _invalidate_summary(cache):
    """Retirer immédiatement tout rapport servable après une révocation."""
    from .project_folder_summary import _invalidate

    _invalidate(cache)


def _published(cache):
    """Rapport publié et servant, seulement s'il est complet et lisible."""
    try:
        payload = json.loads((Path(cache) / SUMMARY_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get("status") != "ready":
        return None
    report = payload.get("report")
    if not isinstance(report, str) or not report.strip():
        return None
    fingerprint = payload.get("fingerprint")
    if not isinstance(fingerprint, str) or not fingerprint:
        return None
    return payload


def _published_ok(cache, state):
    """Rapport publié rattaché à cette génération, ce propriétaire et ce Brain.

    Un fichier absent, corrompu ou écrit pour une autre génération n'est jamais
    servi : la synthèse est reprise au tour suivant en réutilisant son cache.
    """
    published = _published(cache)
    if published is None:
        return None
    record = state.get("publication")
    if not isinstance(record, dict):
        return None
    if record.get("fingerprint") != published.get("fingerprint"):
        return None
    return published


def report(project_id, now=None, *, expected_owner=None):
    """Vue servie par l'API : statut, dates de scan, échéance et rapport.

    Un rapport n'est servi que pour la génération courante du manifeste, avec
    des droits, un mapping et une racine encore autorisés : ni un scan, ni un
    changement de droits, ni un échec ne laisse un rapport périmé. Aucun chemin
    absolu n'est renvoyé. ``expected_owner``, fourni par la route, recontrôle
    le droit dans la même lecture pour fermer la course avec un changement de
    propriétaire ; les dates d'un ancien propriétaire ne sont jamais exposées.
    """
    instant = schedule._utc(now)
    state = _load_state(project_id)
    scan = schedule._load_state(project_id) or {}
    view = {"status": "pending", "reason": None, "cadence": None,
            "scan_started_at": None, "scan_finished_at": None, "last_scan_at": None,
            "next_due_at": None, "report": None, "report_at": None, "retry_at": None,
            "groups": None}
    with ERP() as erp:
        project = erp.get(Project, project_id)
        ownership = erp.get(ProjectOwnership, project_id)
        if project is None or ownership is None:
            view.update(status="unavailable", reason="affaire_inconnue")
            return view
        owner_id = ownership.owner_id
        if expected_owner is not None and owner_id != expected_owner:
            view.update(status="unavailable", reason="affaire_inconnue")
            return view
        mapping = erp.get(BrainLink, project_id)
        brain_id = mapping.brain_project_id if mapping is not None else ""
        # Les dates de scan ne sont lisibles que pour le propriétaire et le
        # mapping encore en vigueur : celles d'un ancien compte ou d'un autre
        # Brain ne sont jamais exposées.
        if scan.get("owner_id") != owner_id or scan.get("brain_project_id") != brain_id:
            scan = {}
        view["scan_started_at"] = scan.get("scan_started_at")
        view["scan_finished_at"] = scan.get("scan_finished_at")
        archived = schedule._is_archived(project)
        # Une affaire archivée n'a ni cadence, ni échéance, ni reprise : sa vue
        # reste une lecture manuelle des données encore autorisées.
        view["cadence"] = None if archived else (
            "daily" if project.status == "active" else "every_3_days")
        if not archived:
            view["next_due_at"] = schedule._iso(_next_due(scan, project.status, instant))
        if (state.get("owner_id") == owner_id
                and state.get("brain_project_id") == brain_id
                and isinstance(state.get("summary"), dict)):
            view["groups"] = state["summary"].get("groups")
        cache = schedule._cache_dir(owner_id, project_id)
        manifest = _complete_manifest(cache)
        if manifest is not None:
            view["last_scan_at"] = manifest.get("generated_at")
        if view["scan_finished_at"]:
            view["last_scan_at"] = view["scan_finished_at"]
        try:
            schedule._check_brain_unique(erp, project_id, brain_id)
            _link, _configured, root = schedule._authorized_root(erp, project, owner_id)
        except schedule.Skip as exc:
            view.update(status="unavailable", reason=str(exc))
            return view
        except Exception:
            view.update(status="unavailable", reason="dossier_indisponible")
            return view

    if manifest is None:
        return view
    if not _root_matches(manifest, root):
        view.update(status="unavailable", reason="manifeste_autre_racine")
        return view
    generation = _generation(manifest)
    if (state.get("owner_id") != owner_id
            or state.get("brain_project_id") != brain_id
            or state.get("generation") != generation):
        return view
    status = state.get("status")
    if status == "failed":
        view.update(status="failed", reason=state.get("reason") or None,
                    retry_at=None if archived else state.get("retry_after"))
        return view
    if status == "empty":
        view.update(status="empty")
        return view
    if status != "ready":
        return view
    # Les textes complémentaires sont relus ici même sans nouveau scan : un
    # texte changé ou des droits révoqués rendent le rapport publié périmé et
    # il n'est jamais exposé.
    try:
        _rows_now, knowledge = _knowledge(project_id, brain_id, owner_id, manifest)
    except Exception:
        view.update(status="unavailable", reason="connaissances_indisponibles")
        return view
    if knowledge is not None and state.get("knowledge") != knowledge:
        return view
    published = _published_ok(cache, state)
    if published is None:
        return view
    view.update(status="ready", report=published.get("report"),
                report_at=published.get("generated_at"))
    return view


def _loop():
    while not _stop.is_set():
        try:
            run_due(stop=_stop)
        except Exception as exc:
            logger.warning("Worker des synthèses de dossier indisponible (%s)",
                           type(exc).__name__)
        _stop.wait(TICK_SECONDS)


def start_worker():
    """Démarrer le fil de synthèse, distinct de celui des scans.

    Comme le planificateur, il ne démarre ni en mode test, ni sans le suivi
    automatique des projets. Le moteur de synthèse est importé à ce moment :
    son absence laisse les scans intacts.
    """
    global _thread
    with _lifecycle:
        if os.environ.get("AGENT_TESTING") == "1":
            return False
        from . import project_autonomy

        if not project_autonomy.available():
            return False
        if _thread is not None and _thread.is_alive():
            return False
        try:
            _refresh()
        except Exception as exc:
            logger.warning("Moteur de synthèse des dossiers indisponible (%s)",
                           type(exc).__name__)
            return False
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="project-folder-summary", daemon=True)
        _thread.start()
        return True


def stop_worker():
    """Arrêter le fil de synthèse ; une synthèse en cours finit seule."""
    _stop.set()
    thread = _thread
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=5)


__all__ = ["run_due", "report", "start_worker", "stop_worker", "Stale", "MissingText"]
