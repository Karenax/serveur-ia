"""Tests synthétiques de la direction des mails (aucune donnée réelle).

Les sources sont de simples objets en mémoire : aucun fichier EML, aucun
accès réseau et aucune base ne sont nécessaires.
"""
from types import SimpleNamespace

import pytest

from backend.app.services import project_folder_knowledge as knowledge


def _source(source_type='email'):
    return SimpleNamespace(source_type=source_type, author=None, captured_at=None)


def _header(meta, source_type='email'):
    return knowledge._source_header(_source(source_type), meta)


def _imap(account, folder):
    return {'origin_path': f'{account}/{account}://{folder}'}


@pytest.mark.parametrize('raw, expected', [
    ('inbound', 'entrant'),
    ('outbound', 'sortant'),
    ('custom', 'custom'),
])
def test_explicit_direction_always_prevails(raw, expected):
    meta = {'direction': raw, 'origin_path': 'compte-secret/compte-secret://Sent'}
    assert knowledge._direction(meta) == expected
    lines = _header(meta)
    assert 'Direction : ' + expected in lines
    assert not any(line.startswith('Indice de classement') for line in lines)


@pytest.mark.parametrize('folder, expected', [
    ('INBOX', 'reçu (boîte de réception)'),
    ('Sent', 'envoyé (éléments envoyés)'),
])
def test_exact_imap_mailbox_gives_a_sorting_hint(folder, expected):
    meta = _imap('compte-secret', folder)
    assert knowledge._direction(meta) == expected
    lines = _header(meta)
    hint = [line for line in lines if line.startswith('Indice de classement')]
    assert len(hint) == 1
    assert expected in hint[0]
    assert 'pas une preuve de réception effective' in hint[0]
    assert 'compte-secret' not in hint[0]
    assert 'Direction :' not in '\n'.join(lines)


def test_imap_hint_is_reserved_for_email_sources():
    meta = _imap('compte-secret', 'INBOX')
    lines = _header(meta, source_type='document')
    assert not any(line.startswith('Indice de classement') for line in lines)
    assert 'reçu (boîte de réception)' not in '\n'.join(lines)


@pytest.mark.parametrize('origin', [
    'Boîte/Plan A.eml',
    'compte/Boîte/Plan A.eml',
    'C:/temp/plan-a.eml',
])
def test_local_eml_path_infers_nothing(origin):
    meta = {'origin_path': origin}
    assert knowledge._direction(meta) is None
    assert not any(line.startswith('Indice de classement') for line in _header(meta))


@pytest.mark.parametrize('origin', [
    'compte/compte://Drafts',
    'compte/compte://INBOX/Sub',
    'compte/compte://INBOX 2',
    'compte/compte://Sent Items',
    'compte/compte://inbox',
    'compte/compte://sent',
    'compte/autre://INBOX',
    'compte//INBOX',
    'compte-compte://INBOX',
])
def test_unknown_or_non_exact_mailbox_infers_nothing(origin):
    assert knowledge._direction({'origin_path': origin}) is None
    assert not any(line.startswith('Indice de classement')
                   for line in _header({'origin_path': origin}))


def test_missing_origin_and_empty_meta_show_no_direction():
    for meta in ({}, {'origin_path': None}, {'direction': '  '}):
        lines = _header(meta)
        assert not any(line.startswith(('Direction :', 'Indice de classement'))
                       for line in lines)


def test_imap_uri_never_reveals_account_as_origin():
    for meta in (_imap('compte-secret', 'INBOX'), _imap('compte-secret', 'Sent'),
                 {**_imap('compte-secret', 'INBOX'), 'direction': 'inbound'},
                 {'origin_path': 'compte-secret/compte-secret://Drafts'}):
        rendered = '\n'.join(_header(meta))
        assert 'Chemin d\'origine' not in rendered
        assert 'compte-secret' not in rendered
        assert '://' not in rendered


def _index(entries):
    return knowledge._manifest_index(entries)


def _document(digest, text='Texte conservé de la source'):
    return SimpleNamespace(kind='document_text', id='art-1', created_at=None,
                           content_json={'sha256': digest}, content_text=text)


def _blocks(entries, digest, source_type='document'):
    source = SimpleNamespace(source_type=source_type, source_metadata={})
    return knowledge._artifact_blocks(source, [_document(digest)],
                                      _index(entries), 'projet-1')


def test_read_status_without_text_still_allows_reuse():
    digest = knowledge._hash('a' * 64)
    entries = [{'path': 'Dossier/note.pdf', 'sha256': 'a' * 64, 'status': 'read'}]
    by_sha, read, texts = _index(entries)
    assert read == {digest} and digest not in texts
    blocks = _blocks(entries, digest)
    assert blocks and 'fichier du dossier de même contenu (Dossier/note.pdf)' in blocks[0]
    assert 'Texte conservé de la source' not in blocks[0]


def test_read_status_without_text_is_reused_for_email_sources():
    digest = knowledge._hash('b' * 64)
    entries = [{'path': 'Dossier/pj.pdf', 'sha256': 'b' * 64, 'status': 'read'}]
    blocks = _blocks(entries, digest, source_type='email')
    assert blocks and 'Dossier/pj.pdf' in blocks[0]
    assert 'Texte conservé de la source' not in blocks[0]


@pytest.mark.parametrize('status', ['partial', 'cad', 'empty', 'error', 'unsupported'])
def test_other_statuses_never_allow_reuse_without_a_read(status):
    digest = knowledge._hash('c' * 64)
    entries = [{'path': 'Dossier/note.pdf', 'sha256': 'c' * 64, 'status': status}]
    blocks = _blocks(entries, digest)
    assert blocks == ['Document :\nTexte conservé de la source']
