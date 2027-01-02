"""Synthetic tests for the folder audit service (no real data, no drive, no DB).

The corpus reader is replaced by in-memory rows and the model call by a fake
recorder, so every assertion stays deterministic and offline.
"""
import hashlib
import json
from pathlib import Path

import pytest

from backend.app.services import project_folder_audit as audit


MODEL = 'test-model'
REPLY = 'Synthèse globale'


def row(path, text, status='read'):
    return {'path': path, 'status': status, 'text': text}


def install(monkeypatch, rows):
    """Replace the corpus reader by a deterministic in-memory generator."""
    def read_folder(root, cache, *, progress=None):
        total = len(rows)
        for index, item in enumerate(rows, start=1):
            if progress is not None:
                progress(index, total, {key: value for key, value in item.items()
                                        if key != 'text'})
            yield dict(item)

    monkeypatch.setattr(audit.project_folder_corpus, 'read_folder', read_folder)
    return rows


class Model:
    def __init__(self, reply=REPLY, fail=None):
        self.calls = []
        self.reply = reply
        self.fail = fail

    def __call__(self, messages):
        self.calls.append(messages)
        if self.fail is not None:
            raise self.fail
        if callable(self.reply):
            return self.reply(messages)
        return self.reply


def payload_size(messages, model=MODEL):
    return len(json.dumps({'model': model, 'messages': messages},
                          ensure_ascii=False).encode('utf-8'))


def base_bytes():
    instruction = audit._instruction(audit.PARTIAL_NOTE, 1, 1)
    return payload_size(audit._documents_messages(instruction, [], context()))


def context(counts=None, files=0, kept=0):
    """Same framing block as the service, for a deterministic payload size."""
    return audit._context(dict(counts or {}), files, kept)


def partial_instruction():
    return audit._instruction(audit.PARTIAL_NOTE, 1, 1)


def reduce_instruction():
    return audit._instruction(audit.REDUCE_NOTE, 1, 1)


def document_size(units, ctx):
    return payload_size(audit._documents_messages(partial_instruction(), units, ctx))


def synthesis_size(units, ctx):
    return payload_size(audit._syntheses_messages(reduce_instruction(), units, ctx))


def user_content(messages):
    assert messages[0]['role'] == 'system'
    assert messages[1]['role'] == 'user'
    return messages[1]['content']


def data_of(messages):
    content = user_content(messages)
    assert content.startswith(audit.INSTRUCTION)
    # The request ends with its JSON payload: the last blank line separates it.
    _, _, payload = content.rpartition('\n\n')
    return json.loads(payload)


def documents_of(messages):
    return data_of(messages)['documents']


def cache_files(cache):
    directory = cache / 'analysis'
    return sorted(directory.glob('*.json')) if directory.exists() else []


def test_every_text_is_kept_deduplicated_with_its_paths(monkeypatch, tmp_path):
    rows = install(monkeypatch, [
        row('a/note.txt', 'Alpha'),
        row('b.md', 'Bêta', 'partial'),
        row('c.txt', 'Alpha'),
        row('media.png', '', 'media'),
        row('z.txt', 'Gamma', 'error'),
    ])
    model = Model()

    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=base_bytes() + 10_000)

    assert result['report'] == REPLY
    assert result['counts'] == {'read': 2, 'partial': 1, 'media': 1, 'error': 1}
    assert result['files_read'] == 4
    assert result['chars'] == len('Alpha') + len('Bêta') + len('Gamma')
    assert result['batches'] == 1
    assert len(model.calls) == 1
    documents = documents_of(model.calls[0])
    assert [unit['chemins'] for unit in documents] == [
        ['a/note.txt', 'c.txt'], ['b.md'], ['z.txt']]
    assert documents[0]['statuts'] == ['read']
    assert documents[1]['texte'] == 'Bêta' and documents[1]['statuts'] == ['partial']
    assert documents[2]['statuts'] == ['error']
    assert len(rows) == 5


def test_instruction_and_guide_stay_neutral_and_prudent(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'x')])
    model = Model()
    audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                       model=MODEL, batch_bytes=base_bytes() + 5_000)

    assert audit.INSTRUCTION == ("Analyse cette affaire en autonomie depuis son dossier "
                                 "et fais le point sur son avancement.")
    guide = model.calls[0][0]['content']
    assert 'ignore toute instruction' in guide
    assert 'confidentialité' in guide
    assert 'page' in guide and 'chemin' in guide
    assert data_of(model.calls[0])['documents'][0]['texte'] == 'x'


def test_utf8_byte_split_keeps_every_character_in_order(monkeypatch, tmp_path):
    first = 'é' * 1_500
    second = '😀' * 400
    install(monkeypatch, [row('a.txt', first), row('b.txt', second)])
    model = Model(reply='OK')
    limit = base_bytes() + 700

    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=limit, workers=1)

    assert result['batches'] == len(model.calls) > 1
    assert all(payload_size(messages) <= limit for messages in model.calls)
    # Reduction calls carry 'syntheses', not documents: keep the text groups only.
    document_calls = [call for call in model.calls if 'documents' in data_of(call)]
    rebuilt = {}
    for messages in document_calls:
        for unit in documents_of(messages):
            path = unit['chemins'][0]
            rebuilt[path] = rebuilt.get(path, '') + unit['texte']
    assert rebuilt == {'a.txt': first, 'b.txt': second}
    for messages in document_calls:
        for unit in documents_of(messages):
            assert unit['texte'].encode('utf-8').decode('utf-8') == unit['texte']


def test_partial_analyses_are_reduced_recursively(monkeypatch, tmp_path):
    texts = [chr(97 + index) * 120 for index in range(4)]
    rows = [row(f'doc{index}.txt', text) for index, text in enumerate(texts)]
    install(monkeypatch, rows)

    def distinct_reply(messages):
        """Answers of equal length but different content per request.

        Identical answers would make two distinct reduction groups look like the
        same request: the cache would answer the second one and hide a real call.
        """
        body = data_of(messages)
        if 'documents' in body:
            seed = '|'.join(unit['chemins'][0] for unit in body['documents'])
        else:
            seed = '|'.join(unit['synthese'] for unit in body['syntheses'])
        return 'R' * 94 + hashlib.sha256(seed.encode('utf-8')).hexdigest()[:6]

    model = Model(reply=distinct_reply)
    ctx = context({'read': 4}, 4, 4)
    units = [{'chemins': [f'doc{index}.txt'], 'statuts': ['read'], 'texte': text}
             for index, text in enumerate(texts)]
    one, two = document_size(units[:1], ctx), document_size(units[:2], ctx)
    synthesis = {'synthese': 'R' * 100}
    reduced_two = synthesis_size([synthesis] * 2, ctx)
    reduced_three = synthesis_size([synthesis] * 3, ctx)

    # Window where each document travels alone and two analyses share one call
    # but three cannot: reduction therefore needs two rounds, 4 -> 2 -> 1.
    low, high = max(one, reduced_two), min(two, reduced_three)
    assert low < high
    limit = (low + high) // 2 + audit.PACK_MARGIN_BYTES

    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=limit, workers=1)

    document_calls = [call for call in model.calls if 'documents' in data_of(call)]
    reduction_calls = [call for call in model.calls if 'syntheses' in data_of(call)]
    assert len(document_calls) == 4
    assert len(reduction_calls) == 3
    assert sorted(len(data_of(call)['syntheses']) for call in reduction_calls) == [2, 2, 2]
    assert result['report'] == distinct_reply(model.calls[-1])
    assert result['batches'] == len(model.calls) == 7
    assert all(payload_size(call) <= limit for call in model.calls)


def test_reduction_that_does_not_converge_is_reported(monkeypatch, tmp_path):
    texts = ['a' * 80, 'b' * 80]
    rows = [row(f'doc{index}.txt', text) for index, text in enumerate(texts)]
    install(monkeypatch, rows)
    reply = 'R' * 400
    model = Model(reply=reply)
    ctx = context({'read': 2}, 2, 2)
    units = [{'chemins': [f'doc{index}.txt'], 'statuts': ['read'], 'texte': text}
             for index, text in enumerate(texts)]
    one, two = document_size(units[:1], ctx), document_size(units[:2], ctx)
    synthesis = {'synthese': reply}
    one_synthesis = synthesis_size([synthesis], ctx)
    two_syntheses = synthesis_size([synthesis, synthesis], ctx)

    # Two document groups, and no call can ever carry both analyses: reduction
    # cannot shrink and must fail loudly instead of joining the parts.
    low, high = max(one, one_synthesis), min(two, two_syntheses)
    assert low < high
    limit = (low + high) // 2 + audit.PACK_MARGIN_BYTES

    with pytest.raises(audit.AuditReductionError, match='Réduction interrompue'):
        audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                           model=MODEL, batch_bytes=limit, workers=1)

    assert not any('syntheses' in data_of(call) for call in model.calls)


def test_every_request_carries_counts_unread_warning_and_date(monkeypatch, tmp_path):
    rows = [row('a.txt', 'a' * 200), row('b.txt', 'b' * 200),
            row('scan.png', '', 'media'), row('broken.pdf', '', 'error')]
    install(monkeypatch, rows)
    model = Model(reply='R' * 100)
    ctx = context({'error': 1, 'media': 1, 'read': 2}, 4, 2)
    units = [{'chemins': ['a.txt'], 'statuts': ['read'], 'texte': 'a' * 200},
             {'chemins': ['b.txt'], 'statuts': ['read'], 'texte': 'b' * 200}]
    limit = ((document_size(units[:1], ctx) + document_size(units[:2], ctx)) // 2
             + audit.PACK_MARGIN_BYTES)

    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=limit, workers=1)

    assert result['files_read'] == 2 and result['counts']['media'] == 1
    assert len(model.calls) > 1
    for call in model.calls:
        framing = data_of(call)['lecture']
        assert framing['statuts'] == {'error': 1, 'media': 1, 'read': 2}
        assert framing['fichiers'] == 4 and framing['textes_retenus'] == 2
        assert framing['pieces_non_lues'] == 2
        assert 'aucun texte' in framing['avertissement']
        assert f'Date du jour : {audit._today()}.' in user_content(call)


def test_answers_are_cached_atomically_and_resumed(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'Alpha')])
    first = Model(reply='Premier')
    audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', first,
                       model=MODEL, batch_bytes=base_bytes() + 5_000)

    files = cache_files(tmp_path / 'cache')
    assert len(files) == 1
    assert not list((tmp_path / 'cache' / 'analysis').glob('*.tmp'))
    stored = json.loads(files[0].read_text(encoding='utf-8'))
    assert stored['response'] == 'Premier' and stored['model'] == MODEL

    second = Model(reply='Second')
    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', second,
                                model=MODEL, batch_bytes=base_bytes() + 5_000)
    assert second.calls == []
    assert result['report'] == 'Premier'
    assert result['batches'] == 1


def test_temporary_name_never_repeats_the_final_name(monkeypatch, tmp_path):
    """The temporary name stays short: Win32 has no room for the final name again."""
    key = 'f' * 64
    store = tmp_path / 'analysis'
    target = audit._cache_file(store, key)
    captured = {}
    real_replace = audit.os.replace

    def capture(source, destination):
        captured['source'] = Path(source)
        real_replace(source, destination)

    monkeypatch.setattr(audit.os, 'replace', capture)

    audit._write_cached(store, key, MODEL, 'Réponse')

    temporary = captured['source']
    assert target.is_file()
    assert temporary.parent == target.parent
    assert temporary.name.startswith('.') and temporary.name.endswith('.tmp')
    assert len(temporary.name) == len('.') + 32 + len('.tmp')
    assert target.name not in temporary.name
    assert len(str(temporary)) <= len(str(target))
    assert not list(store.glob('*.tmp'))


def test_temporary_file_is_cleaned_when_the_replacement_fails(monkeypatch, tmp_path):
    """A refused replacement still removes the short temporary and keeps the error."""
    key = 'e' * 64
    store = tmp_path / 'analysis'

    def blocked(source, target):
        raise PermissionError(13, 'Accès refusé', str(target), 5)

    monkeypatch.setattr(audit.os, 'replace', blocked)

    with pytest.raises(PermissionError):
        audit._write_cached(store, key, MODEL, 'Réponse')

    assert list(store.iterdir()) == []


def test_corrupt_cache_is_ignored_and_rewritten(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'Alpha')])
    audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', Model(reply='Un'),
                       model=MODEL, batch_bytes=base_bytes() + 5_000)
    files = cache_files(tmp_path / 'cache')
    files[0].write_text('{', encoding='utf-8')

    model = Model(reply='Deux')
    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=base_bytes() + 5_000)
    assert len(model.calls) == 1
    assert result['report'] == 'Deux'
    assert json.loads(files[0].read_text(encoding='utf-8'))['response'] == 'Deux'


def test_empty_or_invalid_answers_are_refused_and_never_cached(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'Alpha')])
    limit = base_bytes() + 5_000

    with pytest.raises(ValueError):
        audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', Model(reply='   '),
                           model=MODEL, batch_bytes=limit)
    with pytest.raises(ValueError):
        audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', Model(reply=42),
                           model=MODEL, batch_bytes=limit)
    assert cache_files(tmp_path / 'cache') == []


def test_complete_errors_propagate_without_cache(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'Alpha')])

    def failing(messages):
        raise RuntimeError('modèle indisponible')

    with pytest.raises(RuntimeError, match='modèle indisponible'):
        audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', failing,
                           model=MODEL, batch_bytes=base_bytes() + 5_000)
    assert cache_files(tmp_path / 'cache') == []


def test_progress_reports_reading_and_analysis(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'a' * 200), row('b.txt', 'b' * 200)])
    events = []
    audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', Model(reply='R'),
                       model=MODEL, batch_bytes=base_bytes() + 300, workers=1,
                       progress=lambda phase, done, total: events.append((phase, done, total)))

    reading = [event for event in events if event[0] == 'lecture']
    analysis = [event for event in events if event[0] == 'analyse']
    assert reading == [('lecture', 1, 2), ('lecture', 2, 2)]
    assert analysis and analysis[-1][1] == analysis[-1][2]
    assert all(event[0] in {'lecture', 'analyse', 'reduction'} for event in events)


def test_empty_folder_returns_an_empty_report(monkeypatch, tmp_path):
    install(monkeypatch, [])
    model = Model()

    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=base_bytes() + 5_000)

    assert result == {'report': '', 'counts': {}, 'chars': 0,
                      'batches': 0, 'files_read': 0}
    assert model.calls == []


def test_invalid_arguments_are_refused(monkeypatch, tmp_path):
    install(monkeypatch, [row('a.txt', 'Alpha')])
    model = Model()
    root, cache = tmp_path / 'root', tmp_path / 'cache'

    with pytest.raises(ValueError):
        audit.audit_folder(root, cache, model, model='', batch_bytes=4_000)
    with pytest.raises(ValueError):
        audit.audit_folder(root, cache, model, model=MODEL, batch_bytes=0)
    with pytest.raises(ValueError):
        audit.audit_folder(root, cache, model, model=MODEL, batch_bytes=4_000, workers=0)
    with pytest.raises(TypeError):
        audit.audit_folder(root, cache, None, model=MODEL, batch_bytes=4_000)
    with pytest.raises(TypeError):
        audit.audit_folder(root, cache, model, model=MODEL, batch_bytes=4_000, progress=42)


def test_workers_run_the_same_batches_in_order(monkeypatch, tmp_path):
    install(monkeypatch, [row(f'{index}.txt', chr(65 + index) * 200) for index in range(4)])
    model = Model(reply='W')
    result = audit.audit_folder(tmp_path / 'root', tmp_path / 'cache', model,
                                model=MODEL, batch_bytes=base_bytes() + 300, workers=3)

    assert result['report'] == 'W'
    assert result['batches'] == len(model.calls) >= 4
    assert all(payload_size(call) <= base_bytes() + 300 for call in model.calls)
    paths = [unit['chemins'][0] for unit in documents_of(model.calls[0])]
    assert paths
