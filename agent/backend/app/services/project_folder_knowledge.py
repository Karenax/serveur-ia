"""Compléments de connaissance d'une affaire pour une synthèse générale.

``rows`` ne relit jamais le dossier : le manifeste fourni par l'appelant porte
les chemins relatifs, les empreintes binaires et les textes déjà extraits. Le
module y ajoute les seules sources Brain actuelles de l'affaire, ses
connaissances validées et le suivi ERP courant autorisé.

Le contexte d'opérateur est borné au propriétaire de l'affaire : l'ERP doit
déclarer cette propriété et un mapping Brain unique avant toute lecture. Les
sources Brain sont filtrées par les règles d'accès habituelles, puis écartées
si elles relèvent du dossier lui-même, d'une autre affaire, d'un état remplacé
ou d'une origine confidentielle. Une attribution explicitement incertaine est
refusée, jamais interprétée. Les connaissances ne retiennent que les éléments
validés du même Brain, sans proposition, brouillon ni version remplacée.

Le manifeste distingue toutes les occurrences d'une empreinte des occurrences
réellement lues : un statut partiel, CAD, vide, non pris en charge ou en erreur
ne prouve aucune lecture. Quand le contenu binaire d'une source ou d'une pièce
jointe est identiquement présent dans le dossier et y a été réellement lu, son
texte n'est pas répété ; le lien vers les chemins du manifeste, y compris les
doublons, reste dans tous les cas, et le texte déjà extrait est conservé dès que
la lecture du dossier est partielle ou absente. Les pages d'une même occurrence
de pièce jointe sont regroupées par indice, nom et empreinte, sans perdre une
page ni sa provenance. Deux textes identiques ne suffisent jamais à conclure à
deux fichiers identiques : seule l'empreinte binaire exacte autorise ce renvoi.
Aucune écriture n'est effectuée.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timezone
from urllib.parse import quote

from sqlalchemy import inspect as sa_inspect

from app.models import KnowledgeItem, ProvenanceLink, Source, SourceArtifact
from app.services.current_evidence import is_current_evidence
from app.services.project_access import filter_knowledge_origin, filter_sources

from ..models import BrainLink, Deliverable, Milestone, Project, ProjectOwnership, Task
from .project_operator import Operator, operator_context

PROJECT_FOLDER_ORIGIN = 'project_folder'
ERP_CONTEXT_SUFFIX = '/suivi'
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_ABSOLUTE = re.compile(r'^(?:[A-Za-z]:[\\/]|\\\\|//|/)')
_RESERVED_ARTIFACTS = frozenset({'ai_summary', 'metadata'})
_ATTACHMENT_KINDS = frozenset({'attachment_text', 'attachment_status'})
# Un statut de lecteur qui n'a pas livré le texte complet du fichier.
_UNREAD_STATUSES = frozenset({'partial', 'cad', 'empty', 'error', 'unsupported'})
_RESTRICTED_FLAGS = ('derived', 'ai_generated', 'superseded', 'private', 'personal')
_RESTRICTED_VISIBILITY = ('private', 'personal')
_RESTRICTED_ORIGINS = frozenset({
    'progress', 'progress_note', 'assistant_summary', 'personal_note', 'personal_file',
})
_UNCERTAIN_VALUES = frozenset({
    'uncertain', 'incertain', 'incertaine', 'ambiguous', 'ambigue', 'ambigu',
    'mixed', 'unknown', 'inconnu',
})
_RECONCILIATION_UNCERTAIN = frozenset({'conflict', 'no_decision', 'no_explicit_ref'})
_VALIDATED_VALUES = frozenset({'validated', 'validé', 'valide', 'confirmed', 'confirmé',
                               'confirme'})
_KIND_LABELS = {
    'body_text': 'Corps du message',
    'document_text': 'Document',
    'document_page': 'Page de document',
    'note_text': 'Note',
    'published_note_text': 'Note publiée',
    'sheet_row': 'Ligne de tableur',
    'transcription': 'Transcription de réunion',
    'web_page': 'Page web',
    'ocr': 'Texte reconnu',
}
_DIRECTIONS = {
    'inbound': 'entrant', 'in': 'entrant', 'entrant': 'entrant', 'received': 'entrant',
    'outbound': 'sortant', 'out': 'sortant', 'sortant': 'sortant', 'sent': 'sortant',
}


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def _relative(value):
    """Chemin relatif uniquement : jamais un lecteur, une racine ni un partage."""
    if not isinstance(value, str):
        return None
    text = value.strip().replace('\\', '/')
    if not text or _ABSOLUTE.match(text) or '..' in text.split('/'):
        return None
    return text


def _hash(value):
    return value.lower() if isinstance(value, str) and _HASH.fullmatch(value.lower()) else None


def _entries(manifest):
    if isinstance(manifest, dict):
        manifest = manifest.get('entries') or []
    return manifest if isinstance(manifest, (list, tuple)) else []


def _entry_read(entry):
    """L'occurrence a-t-elle réellement livré le texte du fichier ?

    Un statut partiel, CAD, vide, non pris en charge ou en erreur ne compte
    jamais comme une lecture, même s'il porte un fragment de texte. Hors statut
    explicite, seul un texte réellement présent atteste une lecture.
    """
    status = str(entry.get('status') or '').strip().casefold()
    if status in _UNREAD_STATUSES:
        return False
    if status == 'read':
        return True
    text = entry.get('text')
    return isinstance(text, str) and bool(text.strip())


def _manifest_index(entries):
    """Empreinte binaire -> toutes les occurrences, occurrences lues et textes.

    ``by_sha`` porte tous les chemins de l'empreinte, ``read`` les seules
    empreintes réellement lues et ``texts`` le texte déjà lu. ``duplicate_of``
    ne crée pas une seconde identité : la copie rejoint l'empreinte de la pièce
    d'origine, tout en conservant son propre chemin.
    """
    path_sha = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path = _relative(entry.get('path'))
        if path is None:
            continue
        path_sha[path] = _hash(entry.get('sha256'))
    by_sha = defaultdict(list)
    read = set()
    texts = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path = _relative(entry.get('path'))
        if path is None:
            continue
        digest = _hash(entry.get('sha256'))
        origin = _relative(entry.get('duplicate_of'))
        origin_digest = path_sha.get(origin) if origin is not None else None
        digests = {value for value in (digest, origin_digest) if value is not None}
        if not digests:
            continue
        for value in digests:
            by_sha[value].append(path)
        if not _entry_read(entry):
            continue
        for value in digests:
            read.add(value)
        text = entry.get('text')
        primary = digest or origin_digest
        if primary not in texts and isinstance(text, str) and text.strip():
            texts[primary] = text
    return ({digest: sorted(set(paths)) for digest, paths in by_sha.items()}, read, texts)


def _restricted(meta):
    return (any(meta.get(flag) for flag in _RESTRICTED_FLAGS)
            or meta.get('visibility') in _RESTRICTED_VISIBILITY
            or meta.get('origin_kind') in _RESTRICTED_ORIGINS)


def _attribution_validated(meta):
    """Attribution explicitement validée, seule à lever un rapprochement douteux."""
    for key in ('attribution_status', 'ownership_status', 'rattachement'):
        if str(meta.get(key) or '').strip().casefold() in _VALIDATED_VALUES:
            return True
    return any(meta.get(key) is True for key in
               ('attribution_validated', 'ownership_validated', 'attribution_confirmed'))


def _explicit_uncertain(meta):
    for key in ('attribution', 'attribution_status', 'ownership', 'ownership_status',
                'project_attribution', 'rattachement'):
        if str(meta.get(key) or '').strip().casefold() in _UNCERTAIN_VALUES:
            return True
    if any(meta.get(key) is True for key in
           ('attribution_uncertain', 'attribution_ambiguous', 'ownership_uncertain')):
        return True
    reconciliation = str(meta.get('reconciliation_status') or '').strip().casefold()
    return reconciliation in _RECONCILIATION_UNCERTAIN and not _attribution_validated(meta)


def _declared_origins(meta):
    return [meta['erp_project_id']] if 'erp_project_id' in meta else []


def _datetime(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _source_date(source, meta):
    """Date réelle déclarée par la source, jamais la date d'import.

    ``received_at`` est une date d'import et n'est jamais utilisée. La date
    capturée d'un courriel vient de son en-tête ``Date`` ; pour les autres
    sources, seule une date explicitement portée par les métadonnées compte.
    """
    values = [meta.get('sent_at'), meta.get('captured_at'), meta.get('date')]
    if str(source.source_type or '') == 'email':
        values.append(source.captured_at)
    for value in values:
        rendered = _datetime(value)
        if rendered:
            return rendered
    return None


def _direction(meta):
    """Direction déclarée, sinon indice de classement d'une provenance IMAP.

    Le champ ``direction`` fait toujours foi. À défaut, seul un chemin
    ``compte/compte://INBOX`` ou ``compte/compte://Sent`` est reconnu, avec le
    nom de boîte exact. La valeur rendue est alors un indice de classement,
    jamais une preuve de réception effective, et ne reprend pas l'identifiant
    de compte. Un chemin EML local ou une boîte inconnue n'apprend rien.
    """
    raw = str(meta.get('direction') or '').strip()
    if raw:
        return _DIRECTIONS.get(raw.casefold(), raw)
    origin = _relative(meta.get('origin_path'))
    match = re.fullmatch(r'([^/]+)/\1://(INBOX|Sent)', origin) if origin else None
    if match is None:
        return None
    return ('reçu (boîte de réception)' if match.group(2) == 'INBOX'
            else 'envoyé (éléments envoyés)')


def _filename(value):
    text = str(value or '').strip().replace('\\', '/')
    return text.rsplit('/', 1)[-1] if text else ''


def _declared_attachments(meta):
    names = []
    for item in meta.get('attachments') or []:
        if isinstance(item, dict):
            name = _filename(item.get('filename'))
        else:
            name = _filename(item)
        if name and name not in names:
            names.append(name)
    return names


def _source_label(source, meta):
    for value in (meta.get('subject'), meta.get('title'), meta.get('filename'),
                  _relative(meta.get('relative_path'))):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return 'Source ' + str(source.source_type or 'inconnue')


def _source_header(source, meta):
    lines = ['Source Brain : ' + str(source.source_type or 'inconnue')]
    label = _source_label(source, meta)
    if label:
        lines.append('Libellé : ' + label)
    for key, label_text in (
            ('subject', 'Objet'), ('message_id', 'Identifiant de message'),
            ('in_reply_to', 'Réponse au message'), ('references', 'Références de message'),
            ('note_id', 'Identifiant de note'), ('note_version_id', 'Version de note'),
            ('meeting_id', 'Identifiant de réunion'),
            ('recording_id', 'Identifiant d’enregistrement'),
            ('library_item_id', 'Identifiant de bibliothèque')):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            lines.append(f'{label_text} : {value.strip()}')
    if isinstance(source.author, str) and source.author.strip():
        lines.append('Expéditeur : ' + source.author.strip())
    sent = _source_date(source, meta)
    lines.append('Date réelle : ' + sent if sent else 'Date réelle : non précisée')
    direction = _direction(meta)
    if direction:
        if str(meta.get('direction') or '').strip():
            lines.append('Direction : ' + direction)
        elif str(source.source_type or '').strip().casefold() == 'email':
            lines.append('Indice de classement : ' + direction +
                         ' — provenance de boîte IMAP, pas une preuve de réception effective.')
    origin = _relative(meta.get('origin_path')) or _relative(meta.get('relative_path'))
    # Une URI IMAP (``compte/compte://INBOX``) révélerait l'identifiant du compte.
    if origin and '://' not in origin:
        lines.append("Chemin d'origine : " + origin)
    names = _declared_attachments(meta)
    if names:
        lines.append('Pièces jointes déclarées : ' + ', '.join(names))
    return lines


def _artifact_binary(source, artifact, details, meta):
    kind = str(artifact.kind or '')
    if kind in {'attachment_text', 'attachment_status'}:
        return _hash(details.get('attachment_sha256'))
    if kind in {'document_text', 'document_page', 'ocr', 'sheet_row', 'web_page'}:
        return _hash(details.get('sha256')) or _hash(meta.get('sha256'))
    return None


_ATTACHMENT_HEADER = re.compile(r'\s*Pièce jointe\s*:\s*[^\n]*\n?')


def _artifact_text(artifact, details):
    """Texte propre de la pièce, sans l'en-tête répété par chaque page.

    Les pages d'une même pièce jointe portent chacune le libellé injecté par
    l'extraction ; le regrouper une seule fois évite de le répéter par page.
    """
    text = artifact.content_text
    if not isinstance(text, str) or not text.strip():
        return ''
    body = text.lstrip('\n')
    if _ATTACHMENT_HEADER.match(body):
        body = _ATTACHMENT_HEADER.sub('', body, count=1)
    return body.strip('\n')


def _artifact_place(details):
    """Provenance lisible d'une page ou partie de pièce jointe."""
    places = []
    for key, label in (('physical_page', 'page'), ('printed_page', 'page imprimée'),
                       ('slide', 'diapositive')):
        value = details.get(key)
        if value not in (None, ''):
            places.append(f'{label} {value}')
    if details.get('sheet'):
        places.append('feuille ' + str(details['sheet']))
    if details.get('range'):
        places.append('plage ' + str(details['range']))
    if details.get('archive_member'):
        places.append('archive ' + str(details['archive_member']))
    return ' ; '.join(places)


def _attachment_rank(details):
    """Ordre naturel d'une page ou partie de pièce jointe."""
    for key in ('ordinal', 'physical_page', 'printed_page', 'slide'):
        value = details.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return 0


def _attachment_group(key, name, digest, paths):
    return {'key': key, 'name': name, 'digest': digest, 'paths': list(paths),
            'places': [], 'pages': [], 'states': [], 'reused': False}


def _merge_attachment(group, artifact, details, reused):
    if reused:
        group['reused'] = True
    rank = _attachment_rank(details)
    place = _artifact_place(details)
    if place and all(place != known for _rank, known in group['places']):
        group['places'].append((rank, place))
    text = _artifact_text(artifact, details)
    if text:
        group['pages'].append((rank, place, text))
    state = str(details.get('extraction_status') or '').strip()
    if state and state not in group['states']:
        group['states'].append(state)


def _render_attachment(group):
    """Une seule rubrique par occurrence de pièce jointe, toutes pages incluses."""
    lines = ['Pièce jointe : ' + group['name']]
    if group['digest']:
        lines.append('attachment_sha256 : ' + group['digest'])
    places = [place for _rank, place in sorted(group['places'], key=lambda item: item[0])]
    if places:
        lines.append('Provenance : ' + ', '.join(places))
    if group['paths']:
        lines.append('Fichier(s) du dossier de même contenu : ' + ', '.join(group['paths']))
    else:
        lines.append('Aucun fichier du dossier de même contenu.')
    if group['reused']:
        lines.append('Texte déjà lu dans le dossier, non répété ici.')
    elif group['pages']:
        for _rank, place, text in sorted(group['pages'], key=lambda item: item[0]):
            lines.append((place + ' :\n' if place else '') + text)
    else:
        state = ', '.join(group['states']) or 'inconnu'
        lines.append('Texte non extrait (état : ' + state + ') ; pièce jointe non lue ici.')
    return '\n'.join(lines)


def _artifact_blocks(source, artifacts, index, project_id):
    """Texte des pièces, ou renvoi au dossier pour un binaire déjà lu.

    Le renvoi n'est possible que si le dossier a réellement lu cette empreinte :
    un statut ``read`` suffit, même sans texte conservé dans le manifeste (le
    worker relit les lignes par empreinte). Une correspondance binaire partielle,
    vide, CAD ou en erreur laisse le texte déjà extrait de la source intact, tout
    en conservant le lien vers le dossier.
    Les pages d'une même occurrence de pièce jointe (indice, nom, empreinte) sont
    regroupées, avec leur provenance et leur état d'extraction.
    """
    by_sha, read, _texts = index
    meta = _as_dict(source.source_metadata)
    blocks = []
    groups = {}
    for artifact in sorted(artifacts, key=lambda row: (str(row.created_at or ''), row.id)):
        kind = str(artifact.kind or '')
        if kind in _RESERVED_ARTIFACTS:
            continue
        details = _as_dict(artifact.content_json)
        if details.get('superseded') or _restricted(details):
            continue
        if any(origin != project_id for origin in _declared_origins(details)):
            continue
        text = artifact.content_text
        digest = _artifact_binary(source, artifact, details, meta)
        paths = by_sha.get(digest) or [] if digest else []
        reused = bool(paths) and digest in read
        if kind in _ATTACHMENT_KINDS:
            name = _filename(details.get('filename')) or 'Pièce jointe'
            key = (details.get('attachment_index'), name, digest)
            group = groups.get(key)
            if group is None:
                group = groups[key] = _attachment_group(key, name, digest, paths)
                blocks.append(('attachment', group))
            _merge_attachment(group, artifact, details, reused)
            continue
        if reused:
            blocks.append(('text', '\n'.join([
                f'{_KIND_LABELS.get(kind, kind or "Document")} : fichier du dossier de même '
                f'contenu ({", ".join(paths)}).',
                'Texte déjà lu dans le dossier, non répété ici.',
            ])))
            continue
        if isinstance(text, str) and text.strip():
            blocks.append(('text', f'{_KIND_LABELS.get(kind, kind or "Document")} :\n{text}'))
    return [_render_attachment(payload) if kind == 'attachment' else payload
            for kind, payload in blocks]


def _source_eligible(source, project_id):
    if source.project_id is None or source.status != 'resolved':
        return False
    meta = _as_dict(source.source_metadata)
    if meta.get('origin_kind') == PROJECT_FOLDER_ORIGIN:
        return False
    if _restricted(meta) or _explicit_uncertain(meta):
        return False
    if any(origin != project_id for origin in _declared_origins(meta)):
        return False
    return is_current_evidence(source)


def _brain_sources(brain, project_id, brain_id, index):
    query = filter_sources(brain.query(Source)).filter(
        Source.project_id == brain_id, Source.status == 'resolved')
    sources = [source for source in query.order_by(Source.id).all()
               if _source_eligible(source, project_id)]
    if not sources:
        return []
    artifacts = defaultdict(list)
    for artifact in brain.query(SourceArtifact).filter(
            SourceArtifact.source_id.in_([source.id for source in sources])
    ).order_by(SourceArtifact.id).all():
        artifacts[artifact.source_id].append(artifact)
    documents = []
    for source in sources:
        meta = _as_dict(source.source_metadata)
        blocks = _artifact_blocks(source, artifacts.get(source.id, ()), index, project_id)
        text = '\n'.join(_source_header(source, meta) + ([''] + blocks if blocks else [
            'Aucun texte extrait disponible.']))
        documents.append(_row('brain-source://' + quote(str(source.id), safe=''), text))
    return documents


def _date_only(value):
    if isinstance(value, datetime):
        return value.date() if value.tzinfo is None else value.astimezone(timezone.utc).date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _valid_now(item):
    """Fenêtre de validité respectée : ni à venir, ni expirée à la date du jour."""
    today = datetime.now(timezone.utc).date()
    start = _date_only(item.valid_from)
    if start is not None and start > today:
        return False
    end = _date_only(item.valid_to)
    if end is not None and end < today:
        return False
    return True


def _link_sources(brain, links):
    """Sources autorisées des liens : les autres sont invalides, inaccessibles ou privées."""
    identifiers = {link.source_id for link in links if link.source_id is not None}
    if not identifiers:
        return {}
    return {source.id: source for source in filter_sources(
        brain.query(Source).filter(Source.id.in_(identifiers))).all()}


def _knowledge_eligible(item, links, project_id, sources):
    if item.status != 'validated' or not item.validated_by:
        return False
    if not _valid_now(item):
        return False
    for link in links:
        locator = _as_dict(link.locator)
        if _explicit_uncertain(locator):
            return False
        if 'erp_project_id' in locator and locator['erp_project_id'] != project_id:
            return False
        source = sources.get(link.source_id)
        if source is None or source.status != 'resolved':
            return False
        if _restricted(_as_dict(source.source_metadata)) or not is_current_evidence(source):
            return False
    return True


def _knowledge_documents(brain, project_id, brain_id):
    items = filter_knowledge_origin(brain.query(KnowledgeItem).filter(
        KnowledgeItem.project_id == brain_id, KnowledgeItem.status == 'validated'
    )).order_by(KnowledgeItem.id).all()
    if not items:
        return []
    links = defaultdict(list)
    for link in brain.query(ProvenanceLink).filter(
            ProvenanceLink.knowledge_item_id.in_([item.id for item in items])
    ).order_by(ProvenanceLink.id).all():
        links[link.knowledge_item_id].append(link)
    sources = _link_sources(brain, [link for rows in links.values() for link in rows])
    documents = []
    for item in items:
        if not _knowledge_eligible(item, links.get(item.id, ()), project_id, sources):
            continue
        lines = ['Connaissance validée du Brain', 'Sujet : ' + str(item.subject or '')]
        kind = str(item.kind or '')
        if kind:
            lines.append('Nature : ' + kind)
        lines.append('Valeur : ' + str(item.value or ''))
        if item.unit:
            lines.append('Unité : ' + str(item.unit))
        if item.version:
            lines.append('Version : ' + str(item.version))
        valid_from = _datetime(item.valid_from)
        valid_to = _datetime(item.valid_to)
        if valid_from:
            lines.append('Valide depuis : ' + valid_from)
        if valid_to:
            lines.append('Valide jusqu’au : ' + valid_to)
        documents.append(_row('brain-knowledge://' + quote(str(item.id), safe=''),
                              '\n'.join(lines)))
    return documents


def _today():
    return datetime.now(timezone.utc).date().isoformat()


def _deliverables(erp, project_id):
    """Livrables ERP courants ; une base locale sans cette table n'en invente aucun."""
    try:
        if not sa_inspect(erp.get_bind()).has_table(Deliverable.__tablename__):
            return []
    except Exception:
        return []
    return erp.query(Deliverable).filter(Deliverable.project_id == project_id).order_by(
        Deliverable.title, Deliverable.id).all()


def _erp_context(erp, project_id):
    project = erp.get(Project, project_id)
    if project is None:
        return None
    tasks = erp.query(Task).filter(Task.project_id == project_id).order_by(
        Task.due_date, Task.title, Task.id).all()
    active = [task for task in tasks if str(task.status or '') != 'cancelled']
    done = sum(str(task.status or '') == 'done' for task in active)
    blocked = sum(str(task.status or '') == 'blocked' for task in active)
    opened = [task for task in active if str(task.status or '') not in {'done', 'cancelled'}]
    today = _today()
    overdue = sum(bool(task.due_date) and str(task.due_date) < today for task in opened)
    milestones = erp.query(Milestone).filter(
        Milestone.project_id == project_id).order_by(Milestone.due_date, Milestone.title,
                                                    Milestone.id).all()
    lines = ['Contexte et suivi ERP courant',
             'Affaire : ' + ' — '.join(part for part in (str(project.code or '').strip(),
                                                          str(project.title or '').strip()) if part)]
    if project.status:
        lines.append('Statut : ' + str(project.status))
    lines.append('Avancement : ' + (f'{round(100 * done / len(active))} %' if active else 'non établi'))
    lines.append('Indicateurs établis : ' + ', '.join([
        f'tâches={len(active)}', f'terminées={done}', f'ouvertes={len(opened)}',
        f'bloquées={blocked}', f'en retard={overdue}']))
    if active:
        lines.append('Tâches :')
        for task in active:
            label = str(task.title or '')
            state = str(task.status or '')
            due = str(task.due_date or '')
            lines.append('- ' + label + (f' [{state}]' if state else '') +
                         (f' — échéance {due}' if due else ''))
    established = [row for row in milestones if any(
        str(getattr(row, field) or '').strip()
        for field in ('contractual_date', 'forecast_date', 'actual_date'))]
    if established:
        lines.append('Jalons :')
        for row in established:
            dates = [f'{label} {value}' for label, value in (
                ('contractuel', row.contractual_date), ('prévisionnel', row.forecast_date),
                ('réel', row.actual_date)) if str(value or '').strip()]
            lines.append('- ' + str(row.title or '') + ' — ' + ', '.join(dates))
    deliverables = _deliverables(erp, project_id)
    if deliverables:
        lines.append('Livrables :')
        for row in deliverables:
            state = str(row.status or '')
            lines.append('- ' + str(row.title or '') + (f' [{state}]' if state else ''))
    return '\n'.join(lines)


def _row(path, text):
    return {'path': path, 'kind': 'document', 'status': 'read', 'text': text}


def _require_scope(erp, project_id, brain_id, owner_id):
    project = erp.get(Project, project_id)
    ownership = erp.get(ProjectOwnership, project_id)
    mapping = erp.get(BrainLink, project_id)
    if project is None or ownership is None or ownership.owner_id != owner_id:
        raise PermissionError("Affaire ou propriétaire non autorisé")
    if mapping is None or mapping.brain_project_id != brain_id:
        raise PermissionError("Mapping Brain absent ou différent")
    shared = erp.query(BrainLink).filter(
        BrainLink.brain_project_id == brain_id, BrainLink.project_id != project_id).first()
    if shared is not None:
        raise PermissionError("Mapping Brain partagé par une autre affaire")


def rows(project_id, brain_id, owner_id, manifest, *, erp_factory=None, brain_factory=None):
    """Textes complémentaires de l'affaire, compatibles avec ``_documents``.

    ``manifest`` porte les entrées du dossier (``path``, ``sha256``, ``status``,
    ``text``, ``duplicate_of``). Seul un statut réellement lu autorise le renvoi
    sans texte ; une lecture partielle, vide, CAD ou en erreur conserve le texte
    extrait. Le retour ne contient que des lignes
    ``{path, kind: 'document', status: 'read', text}`` triées par chemin, sans
    plafond ni texte tronqué. Aucune base n'est modifiée.
    """
    for name, value in (('project_id', project_id), ('brain_id', brain_id),
                        ('owner_id', owner_id)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'Identifiant invalide : {name}')
    index = _manifest_index(_entries(manifest))
    operator = Operator(owner_id, 'owner', frozenset({project_id}))
    if erp_factory is None:
        from ..db import SessionLocal as erp_factory
    if brain_factory is None:
        from app.db import SessionLocal as brain_factory
    with operator_context(operator):
        with erp_factory() as erp:
            _require_scope(erp, project_id, brain_id, owner_id)
            documents = []
            context = _erp_context(erp, project_id)
            if context:
                documents.append(_row(
                    'erp-context://' + quote(project_id, safe='') + ERP_CONTEXT_SUFFIX,
                    context))
        with brain_factory() as brain:
            documents.extend(_brain_sources(brain, project_id, brain_id, index))
            documents.extend(_knowledge_documents(brain, project_id, brain_id))
    documents.sort(key=lambda row: row['path'])
    return documents


__all__ = ['rows']
