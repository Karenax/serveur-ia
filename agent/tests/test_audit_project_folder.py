"""Tests synthétiques du CLI d'audit de dossier projet (aucune donnée réelle)."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'audit_project_folder.py'
_spec = importlib.util.spec_from_file_location('audit_project_folder', SCRIPT)
audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit)


def _models(n_ctx=1048576, model='local-model'):
    return {'object': 'list', 'data': [{'id': model, 'meta': {'n_ctx': n_ctx}}]}


def _client(handler):
    return httpx.Client(base_url=audit.BASE_URL, trust_env=False,
                        transport=httpx.MockTransport(handler),
                        timeout=httpx.Timeout(audit.READ_TIMEOUT, connect=audit.CONNECT_TIMEOUT))


def _reply(content='Analyse', finish_reason='stop'):
    return {'choices': [{'message': {'role': 'assistant', 'content': content,
                                     'reasoning_content': 'raisonnement interne'},
                         'finish_reason': finish_reason}]}


def _args(tmp_path, **overrides):
    project = tmp_path / 'projet'
    project.mkdir(exist_ok=True)
    values = {'root': project, 'cache': tmp_path / 'cache',
              'output': tmp_path / 'rapport' / 'audit.json',
              'model': None, 'batch_bytes': None,
              'workers': audit.DEFAULT_WORKERS}
    values.update(overrides)
    return SimpleNamespace(**values)


def _fake_service(state, result=None):
    def audit_folder(root, cache, complete, *, model, batch_bytes, workers=1, progress=None):
        state.update(root=Path(root), cache=Path(cache), model=model,
                     batch_bytes=batch_bytes, workers=workers)
        state['answer'] = complete([{'role': 'user', 'content': 'analyse'}])
        if progress is not None:
            progress('analyse', 1, 1)
        return result or {'report': 'Synthèse du dossier', 'counts': {'read': 2},
                          'chars': 42, 'batches': 1, 'files_read': 2}

    return SimpleNamespace(audit_folder=audit_folder)


def test_model_choice_uses_meta_context_window():
    assert audit._model_choice(_models(524288)) == ('local-model', 524288)
    assert audit._model_choice(_models(), 'local-model') == ('local-model', 1048576)


def test_model_choice_refuses_missing_model_or_context():
    with pytest.raises(ValueError):
        audit._model_choice(_models(), 'absent')
    with pytest.raises(ValueError):
        audit._model_choice({'data': [{'id': 'local-model', 'meta': {}}]})
    with pytest.raises(ValueError):
        audit._model_choice({'data': []})
    with pytest.raises(ValueError):
        audit._model_choice({'data': [{'id': 'a', 'meta': {'n_ctx': 8}},
                                      {'id': 'b', 'meta': {'n_ctx': 8}}]})


def test_complete_sends_neutral_request_and_drops_reasoning():
    seen = {}

    def handler(request):
        seen['body'] = json.loads(request.content)
        return httpx.Response(200, json=_reply('Analyse utile'))

    client = _client(handler)
    try:
        answer = audit.local_complete(client, 'local-model')([{'role': 'user', 'content': 'x'}])
    finally:
        client.close()
    assert answer == 'Analyse utile'
    assert seen['body'] == {
        'model': 'local-model', 'messages': [{'role': 'user', 'content': 'x'}],
        'temperature': 0, 'stream': False}
    assert 'max_tokens' not in seen['body']
    assert 'reasoning_effort' not in seen['body']
    assert 'chat_template_kwargs' not in seen['body']


def test_complete_keeps_no_internal_thinking():
    reply = {'choices': [{'message': {'role': 'assistant', 'content': 'Réponse visible',
                                      'reasoning_content': 'pensée interne à ne pas garder'},
                          'finish_reason': 'stop'}]}
    client = _client(lambda request: httpx.Response(200, json=reply))
    try:
        answer = audit.local_complete(client, 'local-model')([{'role': 'user', 'content': 'x'}])
    finally:
        client.close()
    assert answer == 'Réponse visible'
    assert 'pensée interne' not in answer


def test_complete_refuses_thinking_only_answers():
    reply = {'choices': [{'message': {'role': 'assistant', 'content': None,
                                      'reasoning_content': 'pensée interne'},
                          'finish_reason': 'stop'}]}
    client = _client(lambda request: httpx.Response(200, json=reply))
    try:
        with pytest.raises(ValueError):
            audit.local_complete(client, 'local-model')([{'role': 'user', 'content': 'x'}])
    finally:
        client.close()


def test_complete_refuses_truncated_or_empty_answers():
    for reply, error in ((_reply(finish_reason='length'), RuntimeError),
                         (_reply('   '), ValueError),
                         ({'choices': []}, ValueError)):
        client = _client(lambda request, reply=reply: httpx.Response(200, json=reply))
        try:
            with pytest.raises(error):
                audit.local_complete(client, 'local-model')([{'role': 'user', 'content': 'x'}])
        finally:
            client.close()


def test_client_is_local_and_trusts_no_environment():
    client = audit._client()
    try:
        assert client.trust_env is False
        assert str(client.base_url) == 'http://127.0.0.1:8080'
        assert client.timeout.read == audit.READ_TIMEOUT == 3600
    finally:
        client.close()


def test_request_retries_a_local_connection_that_is_not_up_yet(monkeypatch):
    monkeypatch.setattr(audit, 'RETRY_DELAY', 0)
    attempts = []

    def handler(request):
        attempts.append(request.url.path)
        if len(attempts) < 3:
            raise httpx.ConnectError('connexion refusée', request=request)
        return httpx.Response(200, json={'object': 'list'})

    client = _client(handler)
    try:
        response = audit._request(client, 'GET', '/v1/models')
    finally:
        client.close()
    assert response.json() == {'object': 'list'}
    assert attempts == ['/v1/models'] * 3


def test_request_gives_up_after_bounded_retries(monkeypatch):
    monkeypatch.setattr(audit, 'RETRY_DELAY', 0)
    attempts = []

    def handler(request):
        attempts.append(request.url.path)
        raise httpx.ConnectTimeout('délai de connexion', request=request)

    client = _client(handler)
    try:
        with pytest.raises(httpx.ConnectTimeout):
            audit._request(client, 'GET', '/v1/models')
    finally:
        client.close()
    assert len(attempts) == audit.RETRY_ATTEMPTS == 3


def test_request_does_not_retry_a_service_answer(monkeypatch):
    monkeypatch.setattr(audit, 'RETRY_DELAY', 0)
    attempts = []

    def handler(request):
        attempts.append(request.url.path)
        return httpx.Response(500, json={'error': 'interne'})

    client = _client(handler)
    try:
        response = audit._request(client, 'POST', '/v1/chat/completions', json={})
    finally:
        client.close()
    assert response.status_code == 500
    assert len(attempts) == 1


def test_run_retries_a_local_connection_before_listing_models(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, 'RETRY_DELAY', 0)
    attempts = []

    def handler(request):
        attempts.append(request.url.path)
        if len(attempts) == 1:
            raise httpx.ConnectError('connexion refusée', request=request)
        if request.url.path == '/v1/models':
            return httpx.Response(200, json=_models())
        return httpx.Response(200, json=_reply())

    client = _client(handler)
    try:
        payload = audit.run(_args(tmp_path), client=client, service=_fake_service({}))
    finally:
        client.close()
    assert payload['model'] == 'local-model'
    assert attempts.count('/v1/models') == 2


def test_run_audits_and_writes_private_report(tmp_path):
    seen = {}

    def handler(request):
        if request.url.path == '/v1/models':
            return httpx.Response(200, json=_models())
        return httpx.Response(200, json=_reply('Analyse cachetée'))

    state = {}
    client = _client(handler)
    try:
        payload = audit.run(_args(tmp_path), client=client,
                            service=_fake_service(state, result={'report': 'Synthèse',
                                                                 'counts': {'read': 3},
                                                                 'chars': 120, 'batches': 2,
                                                                 'files_read': 3}))
    finally:
        client.close()

    output = tmp_path / 'rapport' / 'audit.json'
    assert json.loads(output.read_text(encoding='utf-8')) == {
        'root': str((tmp_path / 'projet').resolve()), 'model': 'local-model',
        'batch_bytes': 524288, 'workers': 3, 'report': 'Synthèse',
        'counts': {'read': 3}, 'chars': 120, 'batches': 2, 'files_read': 3}
    assert state == {'root': (tmp_path / 'projet').resolve(),
                     'cache': (tmp_path / 'cache').resolve(),
                     'model': 'local-model', 'batch_bytes': 524288, 'workers': 3,
                     'answer': 'Analyse cachetée'}
    assert not (tmp_path / 'projet' / 'audit.json').exists()


def test_run_honours_batch_override_and_workers(tmp_path):
    state = {}

    def handler(request):
        if request.url.path == '/v1/models':
            return httpx.Response(200, json=_models(131072))
        return httpx.Response(200, json=_reply())

    client = _client(handler)
    try:
        payload = audit.run(_args(tmp_path, batch_bytes=65536, workers=5),
                            client=client, service=_fake_service(state))
    finally:
        client.close()
    assert payload['batch_bytes'] == 65536
    assert payload['workers'] == 5
    assert state['batch_bytes'] == 65536 and state['workers'] == 5


def test_run_refuses_paths_inside_audited_folder(tmp_path):
    args = _args(tmp_path, output=tmp_path / 'projet' / 'audit.json')
    with pytest.raises(ValueError, match='hors du dossier'):
        audit.run(args, client=None, service=_fake_service({}))
    args = _args(tmp_path, cache=tmp_path / 'projet' / 'cache')
    with pytest.raises(ValueError, match='cache'):
        audit.run(args, client=None, service=_fake_service({}))
    args = _args(tmp_path, batch_bytes=0)
    with pytest.raises(ValueError, match='batch_bytes'):
        audit.run(args, client=None, service=_fake_service({}))


def test_run_refuses_missing_root_and_bad_workers(tmp_path):
    args = _args(tmp_path, root=tmp_path / 'absent')
    with pytest.raises(ValueError, match='introuvable'):
        audit.run(args, client=None, service=_fake_service({}))
    args = _args(tmp_path, workers=0)
    with pytest.raises(ValueError, match='workers'):
        audit.run(args, client=None, service=_fake_service({}))


def test_main_reports_path_error_without_calling_the_model(tmp_path):
    project = tmp_path / 'projet'
    project.mkdir()
    with pytest.raises(SystemExit) as caught:
        audit.main(['--root', str(project), '--cache', str(tmp_path / 'cache'),
                    '--output', str(project / 'audit.json')])
    assert caught.value.code == 2


def test_write_private_replaces_file_without_temporary_leftover(tmp_path):
    target = tmp_path / 'rapport' / 'audit.json'
    audit._write_private(target, {'report': 'ancien'})
    audit._write_private(target, {'report': 'nouveau'})
    assert json.loads(target.read_text(encoding='utf-8')) == {'report': 'nouveau'}
    assert [item.name for item in target.parent.iterdir()] == ['audit.json']


def test_progress_prints_initial_then_percent_or_phase_changes(capsys):
    progress = audit._Progress()
    progress('lecture', 1, 1000)
    progress('lecture', 2, 1000)
    progress('lecture', 500, 1000)
    progress('lecture', 1000, 1000)
    progress('analyse', 1, 2)
    progress('analyse', 2, 2)
    assert capsys.readouterr().out == (
        '\rlecture : 0 % (1/1000)'
        '\rlecture : 50 % (500/1000)'
        '\rlecture : 100 % (1000/1000)\n'
        '\ranalyse : 50 % (1/2)'
        '\ranalyse : 100 % (2/2)\n')


def test_progress_stays_bounded_on_a_long_reading_pass(capsys):
    progress = audit._Progress()
    for done in range(1, 5001):
        progress('lecture', done, 5000)
    out = capsys.readouterr().out
    assert out.count('\n') == 1
    assert out.count('\r') == 101
    assert out.endswith('lecture : 100 % (5000/5000)\n')


def test_progress_ignores_invalid_updates(capsys):
    progress = audit._Progress()
    progress('lecture', 1, 0)
    progress('lecture', True, 5)
    progress('lecture', 1, True)
    progress('lecture', 2.5, 5)
    assert capsys.readouterr().out == ''


def test_progress_clamps_a_count_above_the_total(capsys):
    progress = audit._Progress()
    progress('reduction', 9, 3)
    assert capsys.readouterr().out == '\rreduction : 100 % (3/3)\n'
