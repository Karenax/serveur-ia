"""Build and refresh a project folder summary incrementally from extracted texts.

The caller hands over the rows already produced by
``project_folder_corpus.read_folder``: nothing is re-read from the folder here.
Each distinct text becomes a stable unit carrying every path that holds it.
Units are grouped by path, and those groups persist under the private cache:
a modified document only invalidates the group that owns it, a new document
opens its own group without shifting the existing ones, and a removed document
simply leaves its group. A group too large for one request is split by UTF-8
bytes - never truncated - and its pieces are reduced back into one synthesis.

Hierarchical reductions reuse their cached branches: every request is keyed by
the model and the exact messages, and the local group and reduction requests
carry neither a date nor a global count, so an unchanged branch is never asked
again. The date is added only to the final synthesis, and only when the global
fingerprint changed: an unchanged folder costs no model call, even on a later
day. The group syntheses run concurrently under one shared request budget: the
groups have their own pool while the model calls stay bounded by ``workers``,
so a group waiting for a request never holds the slot it waits for and a single
worker still progresses. The final report is validated and written atomically to
``cache/summary.json`` with its fingerprint and the paths and text fingerprints
that prove what it was built from, plus the coverage counts it was built with;
a failed refresh leaves no servable report behind, and the successful calls
already cached let the next attempt resume. When a large folder had to reduce
its file groups while carrying several complementary knowledge groups, the
dated report is finally reread contradictorily by the same model against the
direct complementary analyses, one extra cacheable pass split without
truncation when needed.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import posixpath
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import project_folder_audit as audit

CACHE_VERSION = 1
PARTS_DIRECTORY = 'summary-parts'
STATE_FILE = 'groups.json'
SUMMARY_FILE = 'summary.json'
EXCLUDED_STATUSES = frozenset({'cad', 'duplicate'})
EXCLUDED_KINDS = frozenset({'cad', 'duplicate'})
OUTSIDE_KIND = 'outside'
# Une réponse intermédiaire du cache est un fichier nommé par sa clé SHA-256.
PART_NAME = re.compile(r'^[0-9a-f]{64}\.json$')

# Neutral instructions: the model chooses its own axes, length and plan. None
# of the local requests below carries a date or a global count, so their keys
# stay stable while other groups change.
GROUP_NOTE = (
    "Les textes ci-dessous forment un groupe stable du dossier. Retiens-en les faits, les preuves "
    "et les repères utiles à la synthèse du dossier, en citant le chemin du fichier et, quand elle "
    "est connue, la page. Évite les répétitions et la reprise intégrale des textes ; garde la "
    "liberté de la longueur, sans rien omettre d’utile pour la suite."
)

REDUCE_NOTE = (
    "Voici des analyses partielles du même dossier, dans l’ordre. Rapproche-les sans rien perdre, "
    "arbitre les versions et les contradictions, puis rends l’analyse correspondante avec la même "
    "liberté d’axes, de longueur, de citations et de signalement des incertitudes."
)

FINAL_NOTE = (
    "Voici les analyses des groupes du dossier, dans l’ordre. Rapproche-les sans rien perdre. "
    "Reconstitue librement la chronologie par objet : pour chaque sujet, distingue les demandes, "
    "les confirmations et les réalisations, conserve les dernières évolutions datées et la preuve "
    "qui les établit, et arbitre les versions et les contradictions sans confondre des identifiants "
    "différents. Rends la synthèse globale du dossier avec la même liberté d’axes, de longueur, de "
    "citations et de signalement des incertitudes."
)

REVIEW_NOTE = (
    "Voici un bilan du dossier et, séparément, des analyses directes de sources complémentaires. "
    "Relis le bilan de façon contradictoire à partir de ces analyses : vérifie les affirmations de "
    "statut ou d’attente contre les dates, cherche activement les confirmations ou événements "
    "tardifs omis et les contradictions, et distingue la demande, la transmission, la réalisation "
    "et la preuve manquante. Ne présume de la fiabilité d’aucune source et ne privilégie aucune "
    "provenance ; n’ajoute aucune règle métier. Corrige directement la synthèse complète sans "
    "perdre ses axes, ses nuances, ses chiffres, ses références ni les faits non contestés, et "
    "conserve la liberté de la longueur."
)


class SummaryReductionError(RuntimeError):
    """Réduction interrompue : les parties ne tiennent pas dans une synthèse."""


class _Stats:
    """Thread-safe count of real model calls, of answers served from cache and
    of the exact cache keys the current refresh needed."""

    def __init__(self):
        self._lock = threading.Lock()
        self.calls = 0
        self.reused = 0
        self._keys = set()

    def called(self):
        with self._lock:
            self.calls += 1

    def hit(self):
        with self._lock:
            self.reused += 1

    def used(self, key):
        with self._lock:
            self._keys.add(key)

    def keys(self):
        with self._lock:
            return set(self._keys)


def _prompt_signature():
    """Fingerprint of the exact instructions, independent of any date."""
    body = json.dumps({
        'version': CACHE_VERSION,
        'guide': audit.GUIDE,
        'instruction': audit.INSTRUCTION,
        'groupe': GROUP_NOTE,
        'reduction': REDUCE_NOTE,
        'finale': FINAL_NOTE,
        'revue': REVIEW_NOTE,
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def _text_digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _messages(note, payload, dated=None):
    user = note
    if dated is not None:
        user += f'\n\nDate du jour : {dated}.'
    user += '\n\n' + json.dumps(payload, ensure_ascii=False)
    return [{'role': 'system', 'content': audit.GUIDE},
            {'role': 'user', 'content': user}]


def _documents_messages(note, documents, lecture):
    return _messages(note, {'lecture': lecture, 'documents': documents})


def _syntheses_messages(note, syntheses):
    return _messages(note, {'syntheses': syntheses})


def _final_messages(note, syntheses, lecture, dated):
    return _messages(note, {'lecture': lecture, 'syntheses': syntheses}, dated=dated)


def _review_messages(note, report, analyses):
    return _messages(note, {'bilan': report, 'analyses': analyses})


def _now():
    return audit._now()


def _read_state(store):
    """Persisted groups, or an empty state when absent or unreadable."""
    try:
        payload = json.loads((store / STATE_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or payload.get('version') != CACHE_VERSION:
        return {}
    return payload


def _read_summary(cache):
    """The previously published report, only when it is complete and usable."""
    try:
        payload = json.loads((cache / SUMMARY_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get('version') != CACHE_VERSION:
        return None
    if payload.get('status') != 'ready':
        return None
    report = payload.get('report')
    fingerprint = payload.get('fingerprint')
    if not isinstance(report, str) or not report.strip():
        return None
    if not isinstance(fingerprint, str) or not fingerprint:
        return None
    return payload


def _invalidate(cache):
    """Remove any servable report as soon as the folder changed."""
    audit._write_json(Path(cache) / SUMMARY_FILE, {
        'version': CACHE_VERSION,
        'status': 'stale',
        'fingerprint': '',
        'generated_at': _now(),
    })


def _valid_rows(rows):
    """Rows with a usable relative path, sorted, whatever the rest holds."""
    kept = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        path = row.get('path')
        if not isinstance(path, str) or not path.strip() or path != path.strip():
            continue
        kept.append(row)
    kept.sort(key=lambda item: item['path'])
    return kept


def _outside_marker(row):
    """Whether the row is the synthetic boundary marker of a folder outside.

    The inventory reports a folder left out of the envelope with an ``outside``
    kind and no extension: it is a marker, not a file, so it stays out of the
    status counts and of the folder frame. A real file outside the perimeter
    keeps its suffix and stays counted.
    """
    if str(row.get('kind') or '') != OUTSIDE_KIND:
        return False
    return not posixpath.splitext(row['path'])[1]


def _documents(rows, extras=()):
    """Collect every distinct text once, with all its paths and statuses.

    Texts are never truncated and never selected by status: partial readings
    are kept like complete ones. CAD drawings and duplicates are excluded, the
    duplicates being any row already flagged as one. The ``outside`` boundary
    marker of a folder is not a file: it is excluded from the counts and from
    the inventoried files, so it neither invalidates nor unbalances anything.

    ``extras`` are the complementary rows already split by source (for instance
    the knowledge documents): they are read after the scan rows and appended
    after them, so an existing group is never shifted and a text shared with a
    scan document only adds its path to the existing unit.

    The scan rows and the complementary rows are collected separately so the
    first scan already opens distinct batches: a changed complement never
    invalidates the group that owns a folder document. A text shared by both
    still keeps a single unit, whose path list grows: the existing group is
    therefore never shifted and no text is sent twice.

    Returns ``(units, complements_units, counts, files, kept, complements)``.
    ``counts``, ``files`` and ``kept`` only describe the inventoried folder
    rows; ``complements`` counts the complementary rows (mail, knowledge,
    virtual paths) without turning them into folder files.
    """
    counts = {}
    units = []
    by_text = {}
    kept = 0
    files = 0
    for row in _valid_rows(rows):
        if _outside_marker(row):
            continue
        files += 1
        status = str(row.get('status') or '')
        counts[status] = counts.get(status, 0) + 1
        kind = str(row.get('kind') or 'document')
        duplicate = str(row.get('duplicate_of') or '')
        text = row.get('text')
        path = row['path']
        if status in EXCLUDED_STATUSES or kind in EXCLUDED_KINDS or duplicate:
            continue
        if not isinstance(text, str) or not text:
            continue
        kept += 1
        unit = by_text.get(text)
        if unit is not None:
            if path not in unit['chemins']:
                unit['chemins'].append(path)
            if status and status not in unit['statuts']:
                unit['statuts'].append(status)
            continue
        unit = {'chemins': [path], 'statuts': [status] if status else [], 'texte': text}
        by_text[text] = unit
        units.append(unit)
    complements_units = []
    complements = 0
    for row in _valid_rows(extras):
        if _outside_marker(row):
            continue
        complements += 1
        status = str(row.get('status') or '')
        kind = str(row.get('kind') or 'document')
        duplicate = str(row.get('duplicate_of') or '')
        text = row.get('text')
        path = row['path']
        if status in EXCLUDED_STATUSES or kind in EXCLUDED_KINDS or duplicate:
            continue
        if not isinstance(text, str) or not text:
            continue
        unit = by_text.get(text)
        if unit is not None:
            if path not in unit['chemins']:
                unit['chemins'].append(path)
            if status and status not in unit['statuts']:
                unit['statuts'].append(status)
            continue
        unit = {'chemins': [path], 'statuts': [status] if status else [], 'texte': text}
        by_text[text] = unit
        complements_units.append(unit)
    return units, complements_units, counts, files, kept, complements


def _fingerprint(units, complements_units, model, counts, files, kept, complements):
    """Global identity of the included content, its coverage, model and prompts.

    Exact duplicates share one unit by construction (one unit per distinct
    text), but every path of that unit is part of the identity: a text reached
    under one more path changes what the report attests and how the folder is
    counted, even though the model is never sent that text twice. The coverage
    figures are exactly the ones the final synthesis reads, so a change of
    perimeter publishes the new counts instead of leaving the previous ones
    behind. ``outside`` markers and excluded rows never reach ``units`` and are
    already left out of ``files``, ``kept`` and ``counts``.
    """
    sources = [[sorted(unit['chemins']), _text_digest(unit['texte']),
                sorted(unit['statuts'])]
               for unit in list(units) + list(complements_units)]
    coverage = {'fichiers': files, 'textes_retenus': kept, 'statuts': counts}
    if complements:
        coverage['complements'] = complements
    body = json.dumps({'version': CACHE_VERSION, 'model': model,
                       'prompt': _prompt_signature(), 'sources': sources,
                       'couverture': coverage},
                      ensure_ascii=False, sort_keys=True).encode('utf-8')
    return hashlib.sha256(body).hexdigest()


def _group_lecture(gid, units):
    """Local, non-volatile framing of one group: its own paths and statuses."""
    statuses = {}
    paths = []
    for unit in units:
        paths.extend(unit['chemins'])
        for status in unit['statuts']:
            statuses[status] = statuses.get(status, 0) + 1
    return {'groupe': gid or '', 'chemins': sorted(paths),
            'statuts': statuses, 'textes': len(units)}


def _initial_groups(units, model, batch_bytes):
    """First grouping: reading order, packed like ``audit_folder``."""
    def build(batch):
        return _documents_messages(GROUP_NOTE, batch, _group_lecture('', batch))
    return audit._pack(units, build, model, batch_bytes)


def _next_identifier(state):
    highest = 0
    for group in state.get('groups') or []:
        if not isinstance(group, dict):
            continue
        gid = group.get('id')
        if isinstance(gid, str) and gid[:1] == 'g' and gid[1:].isdigit():
            highest = max(highest, int(gid[1:]))
    stored = state.get('next')
    if isinstance(stored, int) and not isinstance(stored, bool) and stored > highest:
        return stored
    return highest + 1


def _assign_groups(units, complements_units, state, model, batch_bytes):
    """Keep existing groups, batch the new documents, never shift old ids.

    A unit whose path already belongs to a group keeps it; every remaining unit
    is packed with ``_initial_groups`` so several new texts still share one
    request instead of opening one call per document. Scan units and
    complementary units are packed separately, even on the first scan: a
    changed mail never invalidates the group that owns a folder document.
    """
    previous = [group for group in state.get('groups') or []
                if isinstance(group, dict) and isinstance(group.get('id'), str)
                and isinstance(group.get('paths'), list)]
    if not previous:
        groups = {}
        next_identifier = 1
        for collection in (units, complements_units):
            for batch in _initial_groups(collection, model, batch_bytes):
                groups[f'g{next_identifier:04d}'] = list(batch)
                next_identifier += 1
        return groups, next_identifier

    by_path = {}
    for group in previous:
        for path in group['paths']:
            if isinstance(path, str):
                by_path[path] = group['id']
    next_identifier = _next_identifier(state)
    groups = {}
    fresh = ([], [])
    for index, collection in enumerate((units, complements_units)):
        for unit in collection:
            gid = next((by_path[path] for path in unit['chemins'] if path in by_path),
                       None)
            if gid is None:
                fresh[index].append(unit)
            else:
                groups.setdefault(gid, []).append(unit)
    for collection in fresh:
        for batch in _initial_groups(collection, model, batch_bytes):
            groups[f'g{next_identifier:04d}'] = list(batch)
            next_identifier += 1
    return {gid: members for gid, members in groups.items() if members}, next_identifier


def _state_payload(groups, next_identifier):
    return {
        'version': CACHE_VERSION,
        'next': next_identifier,
        'groups': [{'id': gid,
                    'paths': sorted(path for unit in groups[gid]
                                    for path in unit['chemins'])}
                   for gid in sorted(groups)],
    }


def _ask(messages, complete, model, store, stats):
    """One answer, from the cache when this exact request was already answered."""
    key = audit._cache_key(messages, model)
    stats.used(key)
    cached = audit._read_cached(store, key, model)
    if cached is not None:
        stats.hit()
        return cached
    stats.called()
    answer = complete(messages)
    if not isinstance(answer, str):
        raise ValueError('Réponse du modèle invalide : texte attendu')
    if not answer.strip():
        raise ValueError('Réponse du modèle vide')
    audit._write_cached(store, key, model, answer)
    return answer


def _run(executor, batches, build, complete, model, store, batch_bytes, stats):
    """Ask one answer per batch, concurrently, keeping the batch order."""
    results = [None] * len(batches)
    futures = {}
    for index, batch in enumerate(batches):
        messages = build(batch)
        if audit._payload_size(messages, model) > batch_bytes:
            raise ValueError(f'Groupe trop volumineux pour la limite de {batch_bytes} octets')
        futures[executor.submit(_ask, messages, complete, model, store, stats)] = index
    for future in as_completed(futures):
        results[futures[future]] = future.result()
    return results


def _reduce(parts, executor, complete, model, store, batch_bytes, stats):
    """Reduce ordered analyses until one remains, reusing cached branches."""
    if len(parts) == 1:
        return parts[0]

    def build(batch):
        return _syntheses_messages(REDUCE_NOTE, batch)

    while len(parts) > 1:
        units = []
        for part in parts:
            units.extend(audit._fit_unit({'synthese': part}, 'synthese', build,
                                         model, batch_bytes))
        if audit._payload_size(build(units), model) <= batch_bytes:
            batches = [units]
        else:
            batches = audit._pack(units, build, model, batch_bytes)
        if len(batches) >= len(parts):
            raise SummaryReductionError(
                f'Réduction interrompue : {len(parts)} analyse(s) ne peuvent pas tenir dans '
                f'{len(batches)} appel(s) de {batch_bytes} octets. Aucune synthèse globale n’a '
                'été produite ; augmenter la limite.')
        parts = _run(executor, batches, build, complete, model, store, batch_bytes, stats)
    return parts[0]


def _group_synthesis(gid, units, executor, complete, model, store, batch_bytes, stats):
    """One synthesis for a stable group, split and reduced when too large."""
    lecture = _group_lecture(gid, units)

    def build(batch):
        return _documents_messages(GROUP_NOTE, batch, lecture)

    prepared = []
    for unit in units:
        prepared.extend(audit._fit_unit(unit, 'texte', build, model, batch_bytes))
    batches = audit._pack(prepared, build, model, batch_bytes)
    answers = _run(executor, batches, build, complete, model, store, batch_bytes, stats)
    return _reduce(answers, executor, complete, model, store, batch_bytes, stats)


def _group_syntheses(order, groups, requests, complete, model, store, batch_bytes,
                     stats, workers):
    """Synthesise every stable group, concurrently, in the sorted group order.

    The groups run in their own pool while their requests go to the shared
    ``requests`` pool: a group waiting for a model call therefore never holds
    the request slot it waits for, so a single worker runs one call at a time
    instead of deadlocking, and the concurrent calls never exceed ``workers``.
    """
    parts = [None] * len(order)
    if workers <= 1 or len(order) <= 1:
        for index, gid in enumerate(order):
            parts[index] = _group_synthesis(gid, groups[gid], requests, complete,
                                            model, store, batch_bytes, stats)
        return parts

    pool = ThreadPoolExecutor(max_workers=min(workers, len(order)),
                              thread_name_prefix='folder-summary-groups')
    try:
        futures = {pool.submit(_group_synthesis, gid, groups[gid], requests, complete,
                               model, store, batch_bytes, stats): index
                   for index, gid in enumerate(order)}
        for future in as_completed(futures):
            parts[futures[future]] = future.result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return parts


def _accepts_report(validate):
    """Whether ``validate`` takes the report, read from its own signature.

    A zero-argument validator follows the worker contract, a validator that
    accepts a positional argument receives the report. A ``*args``/``**kwargs``
    validator is treated as accepting it.
    """
    try:
        parameters = inspect.signature(validate).parameters.values()
    except (TypeError, ValueError):
        return True
    for parameter in parameters:
        if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD,
                              parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD):
            return True
    return False


def _validate_report(validate, report):
    """Check the generated report before publication, under both contracts.

    A validator that receives the report refuses it by returning a false value.
    A zero-argument validator raises when the report must not be published and
    returns ``None`` on success.
    """
    if validate is None:
        return
    if not _accepts_report(validate):
        validate()
        return
    verdict = validate(report)
    if verdict is not None and not verdict:
        raise ValueError('Synthèse refusée par la validation')


def _final(parts, complements, executor, complete, model, store, batch_bytes, stats,
           lecture):
    """Final dated synthesis of the group analyses, reducing first if needed.

    ``complements`` flags, in the same order as ``parts``, the analyses whose
    group only holds complementary sources (mail, knowledge, virtual paths).
    When the whole set does not fit the final request and both kinds are
    present, only the folder-file analyses go through a single reduction pass,
    packed and asked exactly like the usual loop. Every answer of that pass is
    kept, followed by the raw complementary analyses: that layout is used
    directly when it fits, which preserves their chronology, and otherwise the
    usual reduction resumes over those results and complements. Nothing is lost
    nor duplicated. If the folder-file analyses cannot be reduced, the
    complementary analyses are never asked alone: the usual reduction resumes
    over every part.

    Returns ``(report, review_analyses)``. ``review_analyses`` carries the raw
    direct complementary analyses, in their original order, when the file
    groups really had to be reduced and at least two complementary groups
    remain: that is exactly the case the contradictory rereading targets.
    Otherwise it is ``None`` and no review is asked.
    """
    def dated(batch):
        return _final_messages(FINAL_NOTE, batch, lecture, audit._today())

    def reducing(batch):
        return _syntheses_messages(REDUCE_NOTE, batch)

    units = [{'synthese': part} for part in parts]
    flags = [bool(flag) for flag in complements]
    review_analyses = None
    if audit._payload_size(dated(units), model) > batch_bytes:
        files = [unit for unit, complement in zip(units, flags) if not complement]
        complements_units = [unit for unit, complement in zip(units, flags) if complement]
        if files and complements_units:
            reduced = None
            batches = None
            try:
                fitted = []
                for unit in files:
                    fitted.extend(audit._fit_unit(unit, 'synthese', reducing, model,
                                                  batch_bytes))
                batches = audit._pack(fitted, reducing, model, batch_bytes)
            except (SummaryReductionError, ValueError):
                batches = None
            if batches is not None and len(batches) < len(files):
                answers = _run(executor, batches, reducing, complete, model, store,
                               batch_bytes, stats)
                reduced = [{'synthese': answer} for answer in answers]
            if reduced is not None:
                if len(complements_units) >= 2:
                    review_analyses = [unit['synthese'] for unit in complements_units]
                candidate = []
                placed = False
                for unit, complement in zip(units, flags):
                    if complement:
                        candidate.append(unit)
                    elif not placed:
                        candidate.extend(reduced)
                        placed = True
                units = candidate
    rounds = 0
    while audit._payload_size(dated(units), model) > batch_bytes:
        rounds += 1
        if rounds > 256:
            raise SummaryReductionError('Réduction interrompue : aucune convergence')
        if len(units) < 2:
            split = audit._fit_unit(units[0], 'synthese', reducing, model, batch_bytes)
            if len(split) < 2:
                raise SummaryReductionError(
                    'Réduction interrompue : une synthèse ne tient pas dans la limite demandée')
            units = split
            continue
        fitted = []
        for unit in units:
            fitted.extend(audit._fit_unit(unit, 'synthese', reducing, model,
                                          batch_bytes))
        batches = audit._pack(fitted, reducing, model, batch_bytes)
        if len(batches) >= len(units):
            raise SummaryReductionError(
                'Réduction interrompue : les analyses ne peuvent pas tenir dans la limite')
        answers = _run(executor, batches, reducing, complete, model, store,
                       batch_bytes, stats)
        units = [{'synthese': answer} for answer in answers]
    report = _run(executor, [units], dated, complete, model, store, batch_bytes, stats)[0]
    return report, review_analyses


def _review(report, analyses, complete, model, store, batch_bytes, stats):
    """Contradictory rereading of the report against the direct analyses.

    The report and the raw complementary analyses are sent together; a request
    too large for the transport is split: the analyses are fitted with
    ``_fit_unit`` and packed with ``_pack``, and the report is then reread
    successively, one batch at a time, each pass receiving the full report
    returned by the previous one. No analysis is truncated, and the report is
    never cut: when the report alone does not fit, the integral report is kept
    unchanged and the review is reported incomplete. The instruction carries
    no date, so an identical review is served by the cache and counted in
    ``stats``; every existing cache key is left untouched.

    Returns ``(report, status)`` where ``status`` is ``complete``, ``partial``
    (the report alone could not be sent without truncating it) or ``skipped``
    when there is nothing to review.
    """
    if not analyses:
        return report, 'skipped'

    def build(batch):
        return _review_messages(REVIEW_NOTE, report, batch)

    if audit._payload_size(build([]), model) > batch_bytes:
        return report, 'partial'
    try:
        prepared = []
        for part in analyses:
            prepared.extend(audit._fit_unit({'synthese': part}, 'synthese', build,
                                            model, batch_bytes))
        batches = audit._pack(prepared, build, model, batch_bytes)
    except (SummaryReductionError, ValueError):
        return report, 'partial'
    current = report
    for batch in batches:
        messages = _review_messages(REVIEW_NOTE, current, batch)
        if audit._payload_size(messages, model) > batch_bytes:
            # Le bilan complet courant ne tient plus avec ce lot : le garder
            # entier plutôt que de l'amputer, et signaler la relecture partielle.
            return current, 'partial'
        current = _ask(messages, complete, model, store, stats)
    return current, 'complete'


def _publish(cache, fingerprint, report, groups, units, complements_units, counts,
             complements, model, review='skipped'):
    """Atomic publication of the validated report and its proof."""
    sources = []
    for unit in list(units) + list(complements_units):
        digest = _text_digest(unit['texte'])
        for path in unit['chemins']:
            sources.append({'path': path, 'digest': digest})
    sources.sort(key=lambda item: item['path'])
    audit._write_json(Path(cache) / SUMMARY_FILE, {
        'version': CACHE_VERSION,
        'status': 'ready',
        'fingerprint': fingerprint,
        'report': report,
        'generated_at': _now(),
        'model': model,
        'review': review,
        'prompt': _prompt_signature(),
        'counts': counts,
        'complements': complements,
        'groups': [{'id': gid,
                    'paths': sorted(path for unit in groups[gid]
                                    for path in unit['chemins'])}
                   for gid in sorted(groups)],
        'sources': sources,
    })


def _group_count(state):
    return len([group for group in state.get('groups') or []
                if isinstance(group, dict) and group.get('paths')])


def _is_link(entry):
    """Symlink or Windows junction: never unlinked nor followed by cleanup."""
    try:
        if entry.is_symlink():
            return True
    except OSError:
        return True
    try:
        junction = entry.is_junction
    except AttributeError:
        return False
    try:
        return bool(junction())
    except OSError:
        return True


def _valid_part(entry):
    """A real cached answer whose stored key matches its own file name.

    A foreign file, a partial write, a truncated JSON document or a payload
    written for another key is never removed: only a complete cache answer in
    the expected format is considered obsolete.
    """
    if _is_link(entry) or not entry.is_file():
        return False
    if not PART_NAME.match(entry.name):
        return False
    try:
        payload = json.loads(entry.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict) or payload.get('version') != audit.CACHE_VERSION:
        return False
    if payload.get('key') != entry.stem:
        return False
    answer = payload.get('response')
    return isinstance(answer, str) and bool(answer.strip())


def _cleanup_parts(store, keep):
    """Remove obsolete intermediate answers after a validated publication.

    Only complete cached answers named by their own SHA-256 key are considered:
    the group state (``groups.json``), documents, OCR files, source files,
    symlinks, directory junctions and any foreign or malformed file are left
    untouched. A file whose key was actually used by the refresh that just
    succeeded is kept, so the next resume still finds every branch it needs.
    The caller runs this under the per-affair synthesis lock, after
    ``_publish``: a failed run or a concurrent refresh never reaches it.
    """
    keep = set(keep)
    directory = Path(store)
    if _is_link(directory):
        return 0
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return 0
    removed = 0
    for entry in entries:
        if entry.stem in keep or not _valid_part(entry):
            continue
        try:
            entry.unlink()
        except OSError:
            continue
        removed += 1
    return removed


def refresh_summary(*, cache, rows, complete, model, batch_bytes, validate=None, workers=3,
                    knowledge_rows=(), cleanup=False):
    """Refresh the folder summary from already extracted rows.

    ``cache`` is the private folder cache; ``rows`` are the entries emitted by
    ``read_folder``; ``knowledge_rows`` are the complementary rows already split
    by source (knowledge documents, mail, virtual paths), read after the scan
    rows, packed in their own batches and never truncated; ``complete(messages)``
    runs one model call. ``workers`` bounds the concurrent model calls, whatever
    the number of groups. The group syntheses run concurrently, each in its own
    pool task, and the requests are shared and bounded, so ``workers=1`` still
    progresses.

    ``validate``, when given, checks the generated report before publication:
    either it receives the report and returns a false value to refuse it, or it
    takes no argument, raises to refuse it and returns ``None`` on success.
    When the final synthesis had to reduce the folder-file groups while several
    complementary groups are present, the report is reread contradictorily
    against their direct analyses, in one extra cacheable pass, before that
    validation; the published summary records whether that review was complete,
    partial or skipped.
    After a validated publication, ``cleanup`` (requested by the worker, which
    holds the per-affair lock) removes the obsolete cached answers of
    ``summary-parts`` that this refresh did not use, keeping the group state and
    every used branch.

    Returns ``{'changed', 'calls', 'reused', 'groups', 'status'}`` where
    ``status`` is ``unchanged`` (no call at all), ``refreshed`` (report
    published) or ``empty`` (no analysable text, nothing published). An empty
    or failed answer is never published; the previous report is invalidated as
    soon as the folder changed, and the successful calls stay cached.
    """
    if not callable(complete):
        raise TypeError('complete doit être appelable')
    if validate is not None and not callable(validate):
        raise TypeError('validate doit être appelable ou None')
    if not isinstance(model, str) or not model.strip():
        raise ValueError('model doit être une chaîne non vide')
    if isinstance(batch_bytes, bool) or not isinstance(batch_bytes, int) or batch_bytes <= 0:
        raise ValueError('batch_bytes doit être un entier strictement positif')
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError('workers doit être un entier supérieur ou égal à 1')

    cache = Path(cache)
    store = cache / PARTS_DIRECTORY
    rows = list(rows)
    units, complements_units, counts, files, kept, complements = _documents(
        rows, knowledge_rows)
    fingerprint = _fingerprint(units, complements_units, model, counts, files, kept,
                               complements)

    previous = _read_summary(cache)
    if previous is not None and previous.get('fingerprint') == fingerprint:
        state = _read_state(store)
        groups, _next = _assign_groups(units, complements_units, state, model,
                                       batch_bytes)
        groups = groups if groups else {}
        count = len(groups) if groups else _group_count(state)
        return {'changed': False, 'calls': 0, 'reused': count,
                'groups': count, 'status': 'unchanged'}

    # The folder changed, or nothing valid was published: the old report must
    # stop being served immediately, before any model call is attempted.
    _invalidate(cache)
    if not units and not complements_units:
        # Plus aucune unité analysable : l'état vide est l'issue validée, et les
        # anciennes réponses intermédiaires n'ont plus de branche à servir.
        if cleanup:
            _cleanup_parts(store, ())
        return {'changed': True, 'calls': 0, 'reused': 0, 'groups': 0,
                'status': 'empty'}

    state = _read_state(store)
    groups, next_identifier = _assign_groups(units, complements_units, state, model,
                                             batch_bytes)
    audit._write_json(store / STATE_FILE, _state_payload(groups, next_identifier))

    stats = _Stats()
    requests = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='folder-summary')
    try:
        order = sorted(groups)
        parts = _group_syntheses(order, groups, requests, complete, model,
                                 store, batch_bytes, stats, workers)
        complement_ids = {id(unit) for unit in complements_units}
        flags = [bool(groups[gid]) and all(id(unit) in complement_ids
                                           for unit in groups[gid])
                 for gid in order]
        lecture = audit._context(counts, files, kept, complements=complements)
        report, review_analyses = _final(parts, flags, requests, complete, model, store,
                                         batch_bytes, stats, lecture)
        review = 'skipped'
        if review_analyses is not None:
            report, review = _review(report, review_analyses, complete, model, store,
                                     batch_bytes, stats)
    finally:
        requests.shutdown(wait=True, cancel_futures=True)

    if not isinstance(report, str) or not report.strip():
        raise ValueError('Réponse du modèle vide')
    _validate_report(validate, report)

    _publish(cache, fingerprint, report, groups, units, complements_units, counts,
             complements, model, review=review)
    if cleanup:
        _cleanup_parts(store, stats.keys())
    return {'changed': True, 'calls': stats.calls, 'reused': stats.reused,
            'groups': len(groups), 'status': 'refreshed'}
