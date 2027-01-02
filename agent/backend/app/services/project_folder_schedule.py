"""Planificateur natif de la synchronisation des dossiers de projet.

Une affaire active est relue chaque jour, les autres tous les trois jours ; la
première passe est immédiate. L'état durable et le cache privé (un par compte et
par affaire) vivent sous ``settings.storage_dir``. Chaque affaire est protégée
par un verrou de fichier du système : deux processus ne peuvent pas la traiter
en même temps, et un processus interrompu libère son verrou sans état bloqué.

Le module ne bloque jamais le reste du service : le worker tourne dans son
propre fil et ``run_due`` reste une fonction synchrone testable avec une horloge
injectée. La synchronisation elle-même est importée tardivement depuis
``project_folder_index`` afin que ce planificateur démarre même sans elle.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import re
import threading
import uuid

from fastapi import HTTPException

from app.config import settings
from app.db import SessionLocal as Brain
from backend.app.models import BrainLink, NetworkLink, Project, ProjectOwnership

from ..db import SessionLocal as ERP
from .document_file_access import FilePolicy, _mapped, configured_policy, resolve_root
from .project_operator import Operator, configured_operator, operator_context

logger = logging.getLogger(__name__)

STATE_DIRECTORY = "project-folder-schedule"
ACTIVE_INTERVAL = timedelta(days=1)
IDLE_INTERVAL = timedelta(days=3)
RETRY_DELAY = timedelta(minutes=15)
TICK_SECONDS = 30
STATE_VERSION = 1
SCAN_ROOTS_VARIABLE = "AGENT_FOLDER_SCAN_ROOTS"

_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")

_thread = None
_stop = threading.Event()
_lifecycle = threading.Lock()


class LockBusy(RuntimeError):
    """Une autre exécution, locale ou non, tient déjà cette affaire."""


class Skip(RuntimeError):
    """Affaire refusée par la politique serveur, sans écriture de connaissance."""


class Archived(Skip):
    """Affaire archivée pendant un traitement : aucun travail ne se poursuit."""


ARCHIVED_STATUS = "archived"


def _real_now():
    """Horloge réelle d'un traitement ; remplacée dans les tests unitaires."""
    return datetime.now(timezone.utc)


def _utc(value=None):
    if value is None:
        return _real_now()
    if not isinstance(value, datetime):
        raise TypeError("Horloge de planification invalide")
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return _utc(parsed)


def _identifier(value):
    if not isinstance(value, str) or not _IDENTIFIER.match(value):
        raise Skip("identifiant_non_planifiable")
    return value


def _is_archived(project):
    """Affaire archivée côté ERP : aucun automatisme ne la traite."""
    return str(getattr(project, "status", "") or "").strip().lower() == ARCHIVED_STATUS


def _require_not_archived(project_id):
    """Contrôle léger et immédiat de l'archivage, sans relire le dossier.

    Sert de garde avant chaque nouvel appel de modèle : la seule lecture est
    l'état ERP de l'affaire, jamais son dossier ni son cache.
    """
    with ERP() as erp:
        project = erp.get(Project, project_id)
        if project is None or _is_archived(project):
            raise Archived("projet_archive")


def _state_root():
    return Path(settings.storage_dir) / STATE_DIRECTORY


def _state_file(project_id):
    return _state_root() / "affaires" / (_identifier(project_id) + ".json")


def _cache_dir(owner_id, project_id):
    return _state_root() / "cache" / _identifier(owner_id) / _identifier(project_id)


def _write_json(path, payload):
    """Remplacer ``path`` atomiquement, hors de tout dossier de projet."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _load_state(project_id):
    try:
        path = _state_file(project_id)
    except Skip:
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _lock(fd):
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise LockBusy(str(exc)) from exc
    else:
        import fcntl

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise LockBusy(str(exc)) from exc


def _unlock(fd):
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def _named_lock(name):
    """Verrou interprocess nommé, libéré par le système à la sortie."""
    path = _state_root() / "locks" / (_identifier(name) + ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    locked = False
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
            os.fsync(fd)
        _lock(fd)
        locked = True
        yield
    finally:
        try:
            if locked:
                _unlock(fd)
        finally:
            os.close(fd)


@contextmanager
def _affair_lock(project_id):
    """Verrou interprocess d'une affaire, libéré par le système à la sortie."""
    with _named_lock(project_id):
        yield


def _server_roots(policy):
    """Racines serveur autorisées, sans le dossier client d'un seul compte."""
    private = policy.project_directory
    return tuple(dict.fromkeys(
        root for root in policy.roots
        if private is None or os.path.normcase(str(root)) != os.path.normcase(str(private))))


def _physical_path(path):
    """Chemin réel d'une entrée : jonctions, liens et lecteurs mappés résolus."""
    for resolve in (lambda: path.resolve(strict=True),
                    lambda: Path(os.path.realpath(path)),
                    lambda: path.resolve(strict=False)):
        try:
            return resolve()
        except (OSError, RuntimeError, ValueError):
            continue
    return path


def _client_scan_policy():
    """Racines de scan explicitement autorisées côté serveur, ou ``None``.

    En mode client seul, l'absence de ``AGENT_FOLDER_SCAN_ROOTS`` ne change rien :
    aucun partage n'est accordé au planificateur. Sa présence déclare les seules
    racines lisibles, avec les mappings contrôlés, hors du dossier client protégé.

    Le contrôle porte aussi sur les chemins résolus : une jonction ou un lien
    symbolique qui redirige une racine déclarée vers le dossier client protégé
    est refusé, même si son chemin écrit n'en dépend pas.
    """
    if os.environ.get("AGENT_PROJECT_FILES_ON_CLIENT") != "1":
        return None
    if SCAN_ROOTS_VARIABLE not in os.environ:
        return None
    try:
        roots = json.loads(os.environ[SCAN_ROOTS_VARIABLE])
        mappings = json.loads(os.environ.get("AGENT_DOCUMENT_DRIVE_MAPPINGS", "{}"))
        base = json.loads(os.environ.get("AGENT_DOCUMENT_PROJECT_ROOT", '""'))
        if not isinstance(roots, list) or not isinstance(mappings, dict) or not isinstance(base, str):
            raise ValueError
        protected = Path(base) if base else None
        protected_physical = _physical_path(protected) if protected is not None else None
        for value in list(roots) + list(mappings.values()):
            if not isinstance(value, str) or not value or not Path(value).is_absolute():
                raise ValueError
            candidate = Path(value)
            physical = _physical_path(candidate)
            for written, other in ((candidate, protected), (candidate, protected_physical),
                                   (physical, protected), (physical, protected_physical)):
                if other is not None and (written.is_relative_to(other)
                                          or other.is_relative_to(written)):
                    raise ValueError
        return FilePolicy(tuple(roots), tuple(mappings.items()), None)
    except (AttributeError, TypeError, ValueError) as exc:
        raise HTTPException(409, "Autorisation de scan des dossiers de projet invalide") from exc


def _scan_settings(project_id=None):
    """Politique documentaire du planificateur et mode strict éventuel.

    Hors autorisation explicite, la politique reste celle du service : en mode
    client seul, elle est vide et le planificateur ne lit rien.
    """
    policy = configured_policy(project_id)
    explicit = _client_scan_policy()
    if explicit is None:
        return policy, False
    return explicit, True


def _folder_name(root):
    try:
        return str(Path(root).name).strip().casefold()
    except (AttributeError, TypeError, ValueError):
        return ""


def _dedicated(root, project, link=None):
    """Dossier propre à l'affaire : code seul, identifiant, ou « code - libellé ».

    Seul un nom de dossier *égal* à l'une de ces formes est accepté : un dossier
    dont le nom commence seulement par le code (``A1000`` pour ``A100``) reste
    refusé, de même qu'un libellé qui n'est pas celui de l'affaire.
    """
    name = _folder_name(root)
    if not name:
        return False
    identifier = (project.id or "").strip().casefold()
    if identifier and name == identifier:
        return True
    code = (project.code or "").strip().casefold()
    if not code:
        return False
    if name == code:
        return True
    for label in (getattr(link, "libelle", None), project.title):
        text = (label or "").strip().casefold()
        if text and name == f"{code} - {text}":
            return True
    return False


def _normalized(value):
    try:
        return os.path.normcase(os.path.normpath(str(value)))
    except (TypeError, ValueError):
        return ""


def _physical_root(chemin, project_id, policy=None):
    """Racine physique d'un lien, mappage de lecteur et jonctions résolus."""
    from backend.app.routers.scan import _scan_path

    return _scan_path(chemin, project_id=project_id, policy=policy)[1]


def _overlapping_other_project(erp, project_id, root):
    """Vrai si une autre affaire désigne ce dossier, un ancêtre ou un descendant.

    Seuls les liens physiquement autorisés de l'autre affaire sont comparés : un
    lien hors de ses racines, absent ou illisible ne crée pas de chevauchement.
    """
    for other in erp.query(NetworkLink).filter(
            NetworkLink.code == "affaire", NetworkLink.project_id != project_id).all():
        if not (other.chemin or "").strip():
            continue
        try:
            policy, _strict = _scan_settings(other.project_id)
            physical = _physical_root(other.chemin, other.project_id, policy)
        except Skip:
            raise
        except HTTPException:
            continue
        except (OSError, RuntimeError, ValueError):
            continue
        if physical == root or physical.is_relative_to(root) or root.is_relative_to(physical):
            return True
    return False


def _authorized_location(project, link, configured, root, server_roots, policy, strict=False):
    """Lien autorisé : racine serveur autorisée et, en mode client, dossier dédié.

    Sans autorisation explicite (``strict``), un lien plus profond qu'une racine
    acceptée reste valable. En mode client, seul un lien *égal* à une racine de
    scan dédiée à l'affaire est accepté : ni une racine partagée, ni un
    sous-dossier d'une affaire voisine.
    """
    for raw in server_roots:
        value = Path(raw)
        if strict:
            if _normalized(configured) != _normalized(value):
                continue
            if _normalized(root) != _normalized(resolve_root(value, policy)):
                continue
            if _dedicated(value, project, link) or _dedicated(root, project, link):
                return True
            continue
        if not configured.is_relative_to(value):
            continue
        resolved = resolve_root(value, policy)
        if root == resolved:
            if _dedicated(value, project, link) or _dedicated(resolved, project, link):
                return True
            continue
        if root.is_relative_to(resolved):
            return True
    return False


def _shared_with_other_owner(erp, project_id, owner_id, configured):
    expected = _normalized(configured)
    for other in erp.query(NetworkLink).filter(
            NetworkLink.code == "affaire", NetworkLink.project_id != project_id).all():
        if not (other.chemin or "").strip():
            continue
        ownership = erp.get(ProjectOwnership, other.project_id)
        if ownership is not None and ownership.owner_id == owner_id:
            continue
        try:
            other_policy, _strict = _scan_settings(other.project_id)
            other_configured = _mapped(other.chemin, other_policy)
        except Skip:
            raise
        except Exception:
            continue
        if _normalized(other_configured) == expected:
            return True
    return False


def _check_brain_unique(erp, project_id, brain_id):
    if not brain_id:
        raise Skip("mapping_brain_absent")
    shared = erp.query(BrainLink).filter(
        BrainLink.brain_project_id == brain_id, BrainLink.project_id != project_id).first()
    if shared is not None:
        raise Skip("mapping_brain_partage")


def _authorized_root(erp, project, owner_id):
    """Lien d'affaire unique, racine serveur autorisée, sans partage ni chevauchement."""
    links = [link for link in erp.query(NetworkLink).filter_by(
        project_id=project.id, code="affaire").all() if (link.chemin or "").strip()]
    if not links:
        raise Skip("lien_affaire_absent")
    if len(links) > 1:
        raise Skip("lien_affaire_ambigu")
    link = links[0]
    try:
        policy, strict = _scan_settings(project.id)
    except HTTPException as exc:
        raise Skip("politique_indisponible") from exc
    server_roots = _server_roots(policy)
    if not server_roots:
        raise Skip("racine_serveur_absente")
    try:
        from backend.app.routers.scan import _scan_path

        configured, root = _scan_path(link.chemin, project_id=project.id, policy=policy)
    except Skip:
        raise
    except HTTPException as exc:
        raise Skip("lien_non_autorise") from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise Skip("lien_non_autorise") from exc
    try:
        if not _authorized_location(project, link, configured, root, server_roots, policy, strict):
            raise Skip("racine_non_autorisee")
    except Skip:
        raise
    except HTTPException as exc:
        raise Skip("racine_indisponible") from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise Skip("racine_indisponible") from exc
    if _shared_with_other_owner(erp, project.id, owner_id, configured):
        raise Skip("lien_partage_entre_comptes")
    try:
        overlap = _overlapping_other_project(erp, project.id, root)
    except Skip:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise Skip("racine_indisponible") from exc
    if overlap:
        raise Skip("lien_chevauchant_entre_projets")
    if not root.is_dir():
        raise Skip("dossier_indisponible")
    return link, configured, root


def _due(state, status, owner_id, now):
    cadence = "daily" if status == "active" else "every_3_days"
    if not state or state.get("owner_id") != owner_id:
        return True, cadence
    retry = _parse(state.get("retry_after"))
    if retry is not None:
        return now >= retry, cadence
    last = _parse(state.get("last_success"))
    if last is None:
        return True, cadence
    interval = ACTIVE_INTERVAL if status == "active" else IDLE_INTERVAL
    return now >= last + interval, cadence


def _save_state(project_id, owner_id, brain_id, cadence, status, now, reason="", root=None,
                started=None, finished=None):
    previous = _load_state(project_id) or {}
    if previous.get("owner_id") != owner_id:
        previous = {}
    failures = int(previous.get("failures") or 0)
    if status == "synced":
        failures = 0
        last_success, retry_after = _iso(now), None
    else:
        last_success = previous.get("last_success")
        retry_after = _iso(now + RETRY_DELAY)
        if status == "failed":
            failures += 1
    payload = {
        "version": STATE_VERSION,
        "project_id": project_id,
        "owner_id": owner_id,
        "brain_project_id": brain_id,
        "cadence": cadence,
        "last_attempt": _iso(now),
        "last_success": last_success,
        "retry_after": retry_after,
        "failures": failures,
        "reason": reason,
        "root": str(root) if root is not None else previous.get("root"),
        "scan_started_at": (_iso(started) if started is not None
                            else previous.get("scan_started_at")),
        "scan_finished_at": (_iso(finished) if finished is not None
                             else previous.get("scan_finished_at")),
        "updated_at": _iso(datetime.now(timezone.utc)),
    }
    _write_json(_state_file(project_id), payload)
    return payload


def _sync_folder():
    """Import différé : le planificateur démarre sans le moteur de synchronisation."""
    from .project_folder_index import sync_folder

    return sync_folder


def _validator(project_id, owner_id, brain_id, link_id, configured, root):
    """``validate`` fourni à la synchronisation : lève si lien ou droits changés."""
    expected_configured = _normalized(configured)
    expected_root = _normalized(root)

    def validate():
        with ERP() as erp:
            ownership = erp.get(ProjectOwnership, project_id)
            if ownership is None or ownership.owner_id != owner_id:
                raise RuntimeError("Propriétaire du projet modifié")
            mapping = erp.get(BrainLink, project_id)
            if mapping is None or mapping.brain_project_id != brain_id:
                raise RuntimeError("Mapping Brain du projet modifié")
            _check_brain_unique(erp, project_id, brain_id)
            project = erp.get(Project, project_id)
            if project is None:
                raise RuntimeError("Projet supprimé")
            if _is_archived(project):
                raise Archived("projet_archive")
            link, current_configured, current_root = _authorized_root(erp, project, owner_id)
            if link.id != link_id:
                raise RuntimeError("Lien d'affaire modifié")
            if _normalized(current_configured) != expected_configured:
                raise RuntimeError("Chemin d'affaire modifié")
            if _normalized(current_root) != expected_root:
                raise RuntimeError("Racine d'affaire modifiée")
        if not Path(root).is_dir():
            raise RuntimeError("Dossier de projet indisponible")

    return validate


def _summary(project_id, brain_id, owner_id, cadence, status, reason="", sync=None,
             started=None, finished=None):
    summary = {"project_id": project_id, "brain_project_id": brain_id, "owner_id": owner_id,
               "cadence": cadence, "status": status, "reason": reason}
    if isinstance(sync, dict):
        summary["sync"] = sync
    if started is not None:
        summary["scan_started_at"] = _iso(started)
    if finished is not None:
        summary["scan_finished_at"] = _iso(finished)
    return summary


def _sync_problem(report, project_id, brain_id, owner_id):
    """Motif d'échec du rapport de synchronisation, chaîne vide si complet.

    Un rapport absent ou non dictionnaire n'est pas jugé ici : le planificateur
    ne peut alors vérifier ni le mapping ni l'achèvement de la lecture.
    """
    if not isinstance(report, dict):
        return ""
    expected = {"erp_project_id": project_id, "brain_project_id": brain_id,
                "owner_id": owner_id}
    for key, value in expected.items():
        if report.get(key) != value:
            return "mapping_modifie"
    projections = report.get("projections")
    if isinstance(projections, dict) and projections.get("failed"):
        return "projections_en_echec"
    if report.get("skipped_error"):
        return "fichiers_en_echec"
    if report.get("complete") is not True:
        return "lecture_incomplete"
    return ""


def _process(project_id, now, *, real=False):
    """Traiter une affaire sous verrou déjà tenu ; ``None`` si elle n'est plus due.

    ``now`` est l'instant de référence de l'affaire, calculé après l'obtention
    de son verrou. En conditions réelles (``real``), la fin d'analyse relit
    l'horloge : un échec réel fixe sa reprise depuis cet instant, alors qu'une
    analyse de plusieurs heures ne doit pas antidater la reprise. Avec une
    horloge injectée, ``now`` reste la référence de toute la décision.
    """
    skip = None
    with ERP() as erp:
        project = erp.get(Project, project_id)
        ownership = erp.get(ProjectOwnership, project_id)
        mapping = erp.get(BrainLink, project_id)
        if project is None or ownership is None or mapping is None:
            return None
        if _is_archived(project):
            # Recontrôle sous verrou : un candidat listé avant l'archivage ne
            # déclenche ni scan, ni reprise, ni écriture d'état.
            return None
        owner_id = ownership.owner_id
        brain_id = mapping.brain_project_id
        due, cadence = _due(_load_state(project_id), project.status, owner_id, now)
        if not due:
            return None
        if not isinstance(owner_id, str) or not _IDENTIFIER.match(owner_id):
            return None
        try:
            _check_brain_unique(erp, project_id, brain_id)
            link, configured, root = _authorized_root(erp, project, owner_id)
        except Skip as exc:
            skip = str(exc)
    if skip is not None:
        _save_state(project_id, owner_id, brain_id, cadence, "skipped", now, skip)
        return _summary(project_id, brain_id, owner_id, cadence, "skipped", skip)

    cache = _cache_dir(owner_id, project_id)
    cache.mkdir(parents=True, exist_ok=True)
    validate = _validator(project_id, owner_id, brain_id, link.id, configured, root)
    report = None
    reason = ""
    # Le début du scan est l'instant de référence de l'affaire, pris juste
    # après son verrou ; la cadence 24/72 h repart de ce début réussi.
    started = now
    try:
        from app.services.memory_factory import get_memory_adapter

        memory = get_memory_adapter(Brain)
        sync = _sync_folder()
        with operator_context(Operator(owner_id, "owner", frozenset({project_id}))):
            validate()
            report = sync(erp_id=project_id, brain_id=brain_id, owner_id=owner_id, root=root,
                          cache=cache, brain_factory=Brain, memory=memory, validate=validate)
        reason = _sync_problem(report, project_id, brain_id, owner_id)
        if not reason:
            validate()
    except Archived:
        # Archivage pendant le scan : aucun travail ne continue et aucune
        # reprise n'est planifiée pour cette affaire.
        return _summary(project_id, brain_id, owner_id, cadence, "skipped", "projet_archive")
    except Exception as exc:
        reason = reason or type(exc).__name__
    finished = _real_now() if real else now
    if not reason:
        _save_state(project_id, owner_id, brain_id, cadence, "synced", started, "", root,
                    started=started, finished=finished)
        logger.info("Dossier de projet %s : scan terminé (%s)", project_id, cadence)
        return _summary(project_id, brain_id, owner_id, cadence, "synced", sync=report,
                        started=started, finished=finished)
    logger.warning("Synchronisation du dossier de projet en échec (%s)", reason)
    # La reprise patiente quinze minutes depuis l'échec réel, jamais depuis le
    # début d'une analyse qui a pu durer des heures.
    _save_state(project_id, owner_id, brain_id, cadence, "failed", finished, reason, root,
                started=started, finished=finished)
    return _summary(project_id, brain_id, owner_id, cadence, "failed", reason, report,
                    started=started, finished=finished)


def _candidates():
    operator = configured_operator()
    with ERP() as erp:
        query = (erp.query(ProjectOwnership.project_id, ProjectOwnership.owner_id)
                 .join(Project, Project.id == ProjectOwnership.project_id)
                 .join(BrainLink, BrainLink.project_id == Project.id)
                 .join(NetworkLink, NetworkLink.project_id == Project.id)
                 .filter(BrainLink.brain_project_id != "",
                         Project.status != ARCHIVED_STATUS,
                         NetworkLink.code == "affaire", NetworkLink.chemin.isnot(None))
                 .distinct())
        if operator.project_ids is not None:
            query = query.filter(ProjectOwnership.project_id.in_(operator.project_ids))
        return sorted(query.all(), key=lambda row: (row[0], row[1]))


def run_due(now=None, stop=None):
    """Traiter les affaires dues et renvoyer un résumé par affaire traitée.

    ``now`` est une horloge UTC injectable. Une affaire traitée en échec est
    reprise après un délai court, sans perdre la dernière réussite. ``stop`` est
    le signal d'arrêt du fil dédié : une fois posé pendant une affaire, aucune
    autre affaire n'est démarrée dans ce fil. Sans ``now``, l'heure réelle est
    relue pour chaque affaire après son verrou : un gros dossier traité pendant
    une heure ne décale ni l'échéance ni la reprise des affaires suivantes.
    """
    summaries = []
    for project_id, _owner_id in _candidates():
        if stop is not None and stop.is_set():
            break
        try:
            _identifier(project_id)
            with _affair_lock(project_id):
                # L'instant de référence appartient à l'affaire : il est pris
                # une fois son verrou obtenu, pas au début de la boucle commune.
                reference = _real_now() if now is None else _utc(now)
                summary = _process(project_id, reference, real=now is None)
        except (LockBusy, Skip):
            continue
        except Exception as exc:
            logger.warning("Planification du dossier de projet en échec (%s)", type(exc).__name__)
            continue
        if summary is not None:
            summaries.append(summary)
    return summaries


def _loop():
    while not _stop.is_set():
        try:
            run_due(stop=_stop)
        except Exception as exc:
            logger.warning("Planificateur des dossiers de projet indisponible (%s)",
                           type(exc).__name__)
        _stop.wait(TICK_SECONDS)


def start_worker():
    """Démarrer le fil dédié (première passe immédiate), sans boucle bloquante.

    Le planificateur suit le suivi automatique des projets : il ne démarre ni en
    mode test, ni sans les traitements de connaissance, ni lorsque
    ``AGENT_START_WORKERS=0`` ou ``AGENT_PROJECT_AUTONOMY_ENABLED=0``. La
    synthèse automatique du dossier démarre avec lui, dans un second fil
    distinct : une lecture ne bloque jamais les scans suivants.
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
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="project-folder-schedule", daemon=True)
        _thread.start()
        _start_summaries()
        return True


def _start_summaries():
    """Démarrer la synthèse du dossier, sans jamais empêcher les scans."""
    try:
        from . import project_folder_summary_worker

        return project_folder_summary_worker.start_worker()
    except Exception as exc:
        logger.warning("Synthèse automatique des dossiers indisponible (%s)",
                       type(exc).__name__)
        return False


def stop_worker():
    _stop.set()
    try:
        from . import project_folder_summary_worker

        project_folder_summary_worker.stop_worker()
    except Exception as exc:
        logger.warning("Arrêt de la synthèse des dossiers incomplet (%s)",
                       type(exc).__name__)
    thread = _thread
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=TICK_SECONDS + 5)


__all__ = ["run_due", "start_worker", "stop_worker", "LockBusy", "Skip", "Archived"]
