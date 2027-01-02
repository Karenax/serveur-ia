"""Synthèse incrémentale d'un dossier : groupes stables, cache et preuves."""
import hashlib
import json
import threading
import time
from pathlib import Path

import pytest

from backend.app.services import project_folder_audit as audit
from backend.app.services import project_folder_summary as summary


class Model:
    """Réponse déterministe dérivée de la requête, pour compter les appels réels."""

    def __init__(self, fail=False):
        self.fail = fail
        self.lock = threading.Lock()
        self.calls = 0
        self.messages = []

    def __call__(self, messages):
        with self.lock:
            self.calls += 1
            self.messages.append(messages)
        if self.fail:
            raise RuntimeError('panne simulée')
        body = messages[-1]['content']
        return 'S-' + hashlib.sha256(body.encode('utf-8')).hexdigest()[:16]


class Overlap:
    """Modèle instrumenté : compte les appels simultanés et retient le pic."""

    def __init__(self, delay=0.06):
        self.delay = delay
        self.lock = threading.Lock()
        self.active = 0
        self.peak = 0
        self.calls = 0

    def __call__(self, messages):
        with self.lock:
            self.calls += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.delay)
            return 'S-' + hashlib.sha256(
                messages[-1]['content'].encode('utf-8')).hexdigest()[:16]
        finally:
            with self.lock:
                self.active -= 1


class Lengthy:
    """Réponses longues et étiquetées : sature la requête finale selon la provenance."""

    def __init__(self, size=450):
        self.size = size
        self.lock = threading.Lock()
        self.calls = 0
        self.messages = []

    def _answer(self, label):
        return (label + 'x' * self.size)[:self.size]

    def __call__(self, messages):
        with self.lock:
            self.calls += 1
            self.messages.append(messages)
        payload = _payload(messages)
        documents = payload.get('documents')
        if documents:
            path = documents[0]['chemins'][0]
            return self._answer(('C:' if path.startswith('mail/') else 'F:') + path)
        return self._answer('R:')


def _row(path, text, status='read', kind='document', duplicate_of=''):
    return {'path': path, 'status': status, 'kind': kind, 'text': text,
            'duplicate_of': duplicate_of}


def _marker(path='hors-perimetre'):
    return {'path': path, 'status': 'outside', 'kind': 'outside', 'text': ''}


def _knowledge_row(path, text):
    """Ligne complémentaire déjà scindée par source, telle que la rend le module voisin."""
    return {'path': path, 'kind': 'document', 'status': 'read', 'text': text}


def _summary_file(cache):
    return Path(cache) / 'summary.json'


def _published(cache):
    return json.loads(_summary_file(cache).read_text(encoding='utf-8'))


def _payload(messages):
    return json.loads(messages[-1]['content'].rsplit('\n\n', 1)[-1])


def _synthesis_texts(payload, key):
    """Textes des unités ``{'synthese': ...}`` d'une requête, dans l'ordre."""
    return [item['synthese'] if isinstance(item, dict) else item
            for item in payload.get(key) or []]


def _cache_part(store, key, response='S-obsolete', model='m1'):
    """Réponse intermédiaire écrite par le cache réel du module voisin."""
    audit._write_cached(Path(store), key, model, response)
    return Path(store) / (key + '.json')


def _documents_texts(model):
    texts = []
    for messages in model.messages:
        for document in _payload(messages).get('documents') or []:
            texts.append(document['texte'])
    return texts


def _refresh(cache, rows, model, *, batch_bytes=200000, validate=None, model_name='m1',
             workers=3, knowledge_rows=(), cleanup=True):
    return summary.refresh_summary(cache=Path(cache), rows=rows, complete=model,
                                   model=model_name, batch_bytes=batch_bytes,
                                   validate=validate, workers=workers,
                                   knowledge_rows=knowledge_rows, cleanup=cleanup)


def _bounded(function, timeout=30):
    """Exécute la synthèse hors du fil de test : un blocage échoue au lieu d'attendre."""
    outcome = {}

    def target():
        try:
            outcome['result'] = function()
        except BaseException as exc:  # noqa: BLE001 - l'erreur est rendue au test
            outcome['error'] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    assert not thread.is_alive(), 'blocage : la synthèse ne rend pas la main'
    if 'error' in outcome:
        raise outcome['error']
    return outcome['result']


def test_publication_complete_avec_preuves(tmp_path):
    rows = [_row('a.txt', 'Alpha'), _row('b.txt', 'Bêta')]
    model = Model()
    result = _refresh(tmp_path, rows, model)
    assert result == {'changed': True, 'calls': 2, 'reused': 0, 'groups': 1,
                      'status': 'refreshed'}
    published = _published(tmp_path)
    assert published['status'] == 'ready'
    assert published['report']
    assert published['fingerprint']
    assert published['generated_at']
    assert published['model'] == 'm1'
    assert sorted(item['path'] for item in published['sources']) == ['a.txt', 'b.txt']
    assert all(len(item['digest']) == 64 for item in published['sources'])
    assert [group['paths'] for group in published['groups']] == [['a.txt', 'b.txt']]


def test_date_uniquement_dans_la_synthese_finale(tmp_path):
    _refresh(tmp_path, [_row('a.txt', 'Alpha'), _row('b.txt', 'Bêta')], Model())
    captured = Model()
    _refresh(tmp_path, [_row('a.txt', 'Alpha'), _row('b.txt', 'Bêta')], captured,
             model_name='m2')
    dated = [messages for messages in captured.messages
             if 'Date du jour' in messages[-1]['content']]
    assert len(dated) == 1


def test_empreinte_inchangee_aucun_appel_le_lendemain(tmp_path, monkeypatch):
    rows = [_row('a.txt', 'Alpha')]
    first = Model()
    _refresh(tmp_path, rows, first)
    generated = _published(tmp_path)['generated_at']
    monkeypatch.setattr(audit, '_today', lambda: '2027-01-02')
    second = Model()
    result = _refresh(tmp_path, rows, second)
    assert result['changed'] is False
    assert result['calls'] == 0
    assert result['status'] == 'unchanged'
    assert second.calls == 0
    assert _published(tmp_path)['generated_at'] == generated


def test_modification_n_invalide_que_son_groupe(tmp_path):
    rows = [_row('a.txt', 'A' * 1500), _row('b.txt', 'B' * 1500),
            _row('c.txt', 'C' * 1500)]
    first = Model()
    assert _refresh(tmp_path, rows, first, batch_bytes=3500)['groups'] == 3
    groups_before = _published(tmp_path)['groups']
    changed = [_row('a.txt', 'A' * 1500 + ' corrigé'), rows[1], rows[2]]
    second = Model()
    result = _refresh(tmp_path, changed, second, batch_bytes=3500)
    assert result['changed'] is True
    assert result['calls'] == 2  # le groupe modifié et la synthèse finale
    assert result['reused'] == 2  # les deux groupes intacts
    assert _published(tmp_path)['groups'] == groups_before


def test_document_ajoute_ouvre_un_groupe_sans_decaler(tmp_path):
    rows = [_row('a.txt', 'A' * 1500), _row('b.txt', 'B' * 1500)]
    _refresh(tmp_path, rows, Model(), batch_bytes=3500)
    before = {group['id']: group['paths'] for group in _published(tmp_path)['groups']}
    added = rows + [_row('z.txt', 'Z' * 1500)]
    result = _refresh(tmp_path, added, Model(), batch_bytes=3500)
    after = {group['id']: group['paths'] for group in _published(tmp_path)['groups']}
    assert result['groups'] == len(before) + 1
    for gid, paths in before.items():
        assert after[gid] == paths


def test_suppression_retire_le_chemin_et_recalcule(tmp_path):
    rows = [_row('a.txt', 'A' * 1500), _row('b.txt', 'B' * 1500)]
    _refresh(tmp_path, rows, Model(), batch_bytes=3500)
    result = _refresh(tmp_path, rows[:1], Model(), batch_bytes=3500)
    assert result['changed'] is True
    published = _published(tmp_path)
    assert [item['path'] for item in published['sources']] == ['a.txt']
    assert sum(len(group['paths']) for group in published['groups']) == 1


def test_changement_de_modele_invalide(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    _refresh(tmp_path, rows, Model())
    first = _published(tmp_path)['fingerprint']
    model = Model()
    _refresh(tmp_path, rows, model, model_name='m2')
    assert model.calls == 2
    assert _published(tmp_path)['fingerprint'] != first


def test_changement_de_prompt_invalide(tmp_path, monkeypatch):
    rows = [_row('a.txt', 'Alpha')]
    _refresh(tmp_path, rows, Model())
    first = _published(tmp_path)['fingerprint']
    changed_note = summary.FINAL_NOTE + ' Autre consigne.'
    monkeypatch.setattr(summary, 'FINAL_NOTE', changed_note)
    model = Model()
    result = _refresh(tmp_path, rows, model)
    assert _published(tmp_path)['fingerprint'] != first
    # Seule la synthèse finale dépend de la consigne changée : le groupe est
    # servi par le cache et n'est jamais redemandé au modèle.
    assert result['calls'] == 1
    assert result['reused'] == 1
    assert model.calls == 1
    messages = model.messages[0]
    assert changed_note in messages[-1]['content']
    payload = _payload(messages)
    assert payload['syntheses'] and not payload.get('documents')


def test_erreur_invalide_ancien_bilan_puis_reprise(tmp_path):
    rows = [_row('a.txt', 'A' * 1500), _row('b.txt', 'B' * 1500),
            _row('c.txt', 'C' * 1500)]
    _refresh(tmp_path, rows, Model(), batch_bytes=3500)
    changed = [_row('a.txt', 'A' * 1500 + '!'), rows[1], rows[2]]
    with pytest.raises(RuntimeError):
        _refresh(tmp_path, changed, Model(fail=True), batch_bytes=3500)
    stale = _published(tmp_path)
    assert stale['status'] == 'stale'
    assert not stale.get('report')

    retry = Model()
    result = _refresh(tmp_path, changed, retry, batch_bytes=3500)
    assert result['status'] == 'refreshed'
    assert result['calls'] == 2
    assert result['reused'] == 2
    assert _published(tmp_path)['report']


def test_reponse_vide_refusee(tmp_path):
    class Empty(Model):
        def __call__(self, messages):
            super().__call__(messages)
            return '   '

    with pytest.raises(ValueError):
        _refresh(tmp_path, [_row('a.txt', 'Alpha')], Empty())
    assert _published(tmp_path)['status'] == 'stale'


def test_validation_avant_publication(tmp_path):
    with pytest.raises(ValueError):
        _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(),
                 validate=lambda report: False)
    assert _published(tmp_path)['status'] == 'stale'


def test_validation_sans_argument_du_contrat_worker(tmp_path):
    seen = []

    def validate():
        seen.append(_published(tmp_path)['status'])

    result = _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(), validate=validate)
    assert result['status'] == 'refreshed'
    assert seen == ['stale']  # généré, pas encore publié
    assert _published(tmp_path)['status'] == 'ready'


def test_validation_sans_argument_refuse_avant_publication(tmp_path):
    def validate():
        raise RuntimeError('génération obsolète')

    with pytest.raises(RuntimeError, match='génération obsolète'):
        _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(), validate=validate)
    assert _published(tmp_path)['status'] == 'stale'


def test_validation_recueille_le_rapport_genere(tmp_path):
    seen = {}

    def validate(report):
        seen['report'] = report
        seen['status'] = _published(tmp_path)['status']
        return True

    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(), validate=validate)
    assert seen['status'] == 'stale'
    assert seen['report'] == _published(tmp_path)['report']


def test_partiels_inclus_cad_et_doublons_exclus(tmp_path):
    rows = [
        _row('a.txt', 'Alpha'),
        _row('b.txt', 'Bêta partielle', status='partial'),
        _row('plan.dwg', 'plan', status='cad', kind='cad'),
        _row('copie.txt', 'Alpha', kind='duplicate', duplicate_of='a.txt'),
    ]
    model = Model()
    _refresh(tmp_path, rows, model)
    assert sorted(item['path'] for item in _published(tmp_path)['sources']) == \
        ['a.txt', 'b.txt']
    assert 'partial' in _published(tmp_path)['counts']


def test_marqueur_outside_hors_des_decomptes(tmp_path):
    rows = [_row('a.txt', 'Alpha'), _marker()]
    _refresh(tmp_path, rows, Model())
    published = _published(tmp_path)
    assert published['counts'] == {'read': 1}
    assert [item['path'] for item in published['sources']] == ['a.txt']


def test_marqueur_outside_seul_ne_declenche_rien(tmp_path):
    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model())
    before = _published(tmp_path)['fingerprint']
    model = Model()
    result = _refresh(tmp_path, [_row('a.txt', 'Alpha'), _marker()], model)
    assert result == {'changed': False, 'calls': 0, 'reused': 1, 'groups': 1,
                      'status': 'unchanged'}
    assert model.calls == 0
    assert _published(tmp_path)['fingerprint'] == before


def test_empreinte_couvre_le_chemin_secondaire_d_un_texte_dedouble(tmp_path):
    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model())
    first = _published(tmp_path)['fingerprint']
    model = Model()
    rows = [_row('a.txt', 'Alpha'), _row('copie.txt', 'Alpha')]
    result = _refresh(tmp_path, rows, model)
    assert result['changed'] is True
    assert _published(tmp_path)['fingerprint'] != first
    published = _published(tmp_path)
    assert [item['path'] for item in published['sources']] == ['a.txt', 'copie.txt']
    # Le groupe existant est conservé et garde son identifiant.
    assert [group['paths'] for group in published['groups']] == [['a.txt', 'copie.txt']]
    # Le texte dédoublonné n'est envoyé qu'une fois : la copie n'ajoute aucun texte.
    assert _documents_texts(model).count('Alpha') == 1


def test_empreinte_couvre_le_decompte_de_couverture(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    _refresh(tmp_path, rows, Model())
    first = _published(tmp_path)['fingerprint']
    model = Model()
    perimeter = rows + [_row('plan.dwg', 'plan', status='cad', kind='cad')]
    result = _refresh(tmp_path, perimeter, model)
    assert result['changed'] is True
    assert _published(tmp_path)['fingerprint'] != first
    published = _published(tmp_path)
    assert published['counts'] == {'read': 1, 'cad': 1}
    assert [item['path'] for item in published['sources']] == ['a.txt']
    # Aucun texte nouveau : le groupe est réutilisé, seule la finale est refaite.
    assert result['calls'] == 1
    assert result['reused'] == 1
    assert _documents_texts(model) == []


def test_doublon_signale_naffecte_pas_les_textes_envoyes(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    _refresh(tmp_path, rows, Model())
    model = Model()
    with_copy = rows + [_row('copie.txt', 'Alpha', kind='duplicate',
                             duplicate_of='a.txt')]
    result = _refresh(tmp_path, with_copy, model)
    # La copie est inventoriée dans les décomptes, mais son texte n'est pas
    # renvoyé : le groupe reste servi par le cache.
    assert result['reused'] == 1
    assert result['calls'] == 1
    assert _documents_texts(model) == []
    assert [item['path'] for item in _published(tmp_path)['sources']] == ['a.txt']
    assert _published(tmp_path)['counts'] == {'read': 2}


def test_texte_volumineux_scinde_sans_perte(tmp_path):
    text = 'z' * 4000
    model = Model()
    result = _refresh(tmp_path, [_row('long.txt', text)], model, batch_bytes=2000)
    assert result['status'] == 'refreshed'
    assert ''.join(_documents_texts(model)) == text
    assert len(_documents_texts(model)) > 1


def test_aucun_texte_invalide_et_ne_publie_rien(tmp_path):
    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model())
    model = Model()
    result = _refresh(tmp_path, [_row('plan.dwg', 'plan', status='cad', kind='cad')],
                      model)
    assert result == {'changed': True, 'calls': 0, 'reused': 0, 'groups': 0,
                      'status': 'empty'}
    assert model.calls == 0
    assert _published(tmp_path)['status'] == 'stale'


def test_lignes_non_fiables_ignorees(tmp_path):
    rows = ['pas un objet', {'path': '', 'text': 'x'},
            {'path': ' ok.txt ', 'text': 'x'}, {'text': 'sans chemin'},
            _row('a.txt', 'Alpha')]
    result = _refresh(tmp_path, rows, Model())
    assert result['status'] == 'refreshed'
    assert [item['path'] for item in _published(tmp_path)['sources']] == ['a.txt']


def test_groupes_synthetises_en_parallele(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(4)]
    model = Overlap()
    result = _bounded(lambda: _refresh(tmp_path, rows, model, batch_bytes=3500, workers=3))
    assert result['groups'] == 4
    assert result['status'] == 'refreshed'
    assert 2 <= model.peak <= 3


def test_workers_un_avance_sans_interblocage(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(3)]
    model = Overlap(delay=0.01)
    result = _bounded(lambda: _refresh(tmp_path, rows, model, batch_bytes=3500, workers=1))
    assert result['status'] == 'refreshed'
    assert result['groups'] == 3
    assert model.peak == 1


def test_workers_borne_les_appels_simultanes(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(6)]
    model = Overlap(delay=0.1)
    result = _bounded(lambda: _refresh(tmp_path, rows, model, batch_bytes=3500, workers=2))
    assert result['groups'] == 6
    assert model.peak == 2


def test_textes_complementaires_ajoutes_apres_les_documents_sans_troncature(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    extras = [_knowledge_row('mail/msg-1', 'M' * 2000),
              _knowledge_row('mail/msg-2', 'N' * 2000)]
    model = Model()
    result = _refresh(tmp_path, rows, model, batch_bytes=20000, knowledge_rows=extras)
    assert result['status'] == 'refreshed'
    published = _published(tmp_path)
    assert [item['path'] for item in published['sources']] == [
        'a.txt', 'mail/msg-1', 'mail/msg-2']
    # Les compléments ne sont pas des fichiers du dossier : le scan garde son
    # propre décompte, les compléments sont comptés à part.
    assert published['counts'] == {'read': 1}
    assert published['complements'] == 2
    assert sorted(_documents_texts(model)) == sorted(
        ['Alpha', 'M' * 2000, 'N' * 2000])
    assert result['groups'] == 2


def test_contexte_final_distingue_fichiers_et_complements(tmp_path):
    rows = [_row('a.txt', 'Alpha'), _row('b.txt', 'Bêta')]
    extras = [_knowledge_row('mail/msg-1', 'Message de synthèse')]
    model = Model()
    result = _refresh(tmp_path, rows, model, knowledge_rows=extras)
    assert result['groups'] == 2
    final = [messages for messages in model.messages
             if 'Date du jour' in messages[-1]['content']]
    assert len(final) == 1
    lecture = _payload(final[0])['lecture']
    # Le contexte final compte les vrais fichiers du dossier et les
    # compléments séparément ; un chemin virtuel n'est jamais un fichier.
    assert lecture['fichiers'] == 2
    assert lecture['textes_retenus'] == 2
    assert lecture['complements'] == 1
    assert lecture['pieces_non_lues'] == 0
    published = _published(tmp_path)
    assert published['counts'] == {'read': 2}
    assert published['complements'] == 1
    assert 'mail/msg-1' in [item['path'] for item in published['sources']]


def test_nouveaux_textes_complementaires_regroupes_en_lots(tmp_path):
    rows = [_row('a.txt', 'A' * 1500)]
    assert _refresh(tmp_path, rows, Model(), batch_bytes=20000)['groups'] == 1
    extras = [_knowledge_row(f'mail/{rank}', chr(88 + rank) * 3000) for rank in range(3)]
    model = Model()
    result = _refresh(tmp_path, rows, model, batch_bytes=20000, knowledge_rows=extras)
    # Le groupe du scan est servi par le cache ; les trois nouveaux textes
    # partagent un seul lot au lieu d'ouvrir un appel par pièce.
    assert result['groups'] == 2
    assert result['reused'] == 1
    assert result['calls'] == 2
    fresh = [messages for messages in model.messages
             if len(_payload(messages).get('documents') or []) == 3]
    assert len(fresh) == 1
    assert sorted(item['texte'] for item in _payload(fresh[0])['documents']) == [
        'X' * 3000, 'Y' * 3000, 'Z' * 3000]


def test_suppression_d_un_texte_complementaire_recalcule(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    extras = [_knowledge_row('mail/msg-1', 'Bonjour')]
    _refresh(tmp_path, rows, Model(), knowledge_rows=extras)
    assert 'mail/msg-1' in [item['path'] for item in _published(tmp_path)['sources']]

    _refresh(tmp_path, rows, Model(), knowledge_rows=[])
    published = _published(tmp_path)
    assert [item['path'] for item in published['sources']] == ['a.txt']
    assert published['counts'] == {'read': 1}


def test_cache_des_textes_complementaires_reutilise(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    extras = [_knowledge_row('mail/msg-1', 'Bonjour')]
    _refresh(tmp_path, rows, Model(), knowledge_rows=extras)
    model = Model()
    result = _refresh(tmp_path, rows, model, knowledge_rows=extras)
    # Le scan et le complément occupent deux lots distincts dès le premier
    # passage : les deux réponses sont réutilisées sans aucun appel.
    assert result == {'changed': False, 'calls': 0, 'reused': 2, 'groups': 2,
                      'status': 'unchanged'}
    assert model.calls == 0

    changed = [_knowledge_row('mail/msg-1', 'Bonjour corrigé')]
    model = Model()
    result = _refresh(tmp_path, rows, model, knowledge_rows=changed)
    assert result['calls'] == 2  # le groupe du texte changé et la finale
    assert result['reused'] == 1  # le groupe du scan reste servi
    assert _published(tmp_path)['report']


def test_nettoyage_apres_succes_conserve_les_cles_utilisees(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    extras = [_knowledge_row('mail/msg-1', 'Bonjour')]
    _refresh(tmp_path, rows, Model(), knowledge_rows=extras, cleanup=False)
    store = tmp_path / summary.PARTS_DIRECTORY
    assert (store / summary.STATE_FILE).exists()
    foreign = store / 'notes.txt'
    foreign.write_text('à conserver', encoding='utf-8')
    documents = tmp_path / 'documents'
    documents.mkdir()
    (documents / 'keep.json').write_text('{}', encoding='utf-8')
    obsolete = _cache_part(store, '0' * 64)
    invalid = store / ('9' * 64 + '.json')
    invalid.write_text('{}', encoding='utf-8')
    used_before = {path.name for path in store.glob('*.json')
                   if summary.PART_NAME.match(path.name)}

    changed = [_knowledge_row('mail/msg-1', 'Bonjour corrigé')]
    model = Model()
    _refresh(tmp_path, rows, model, knowledge_rows=changed)
    remaining = {path.name for path in store.glob('*.json')
                 if summary.PART_NAME.match(path.name)}
    used_now = {audit._cache_key(messages, 'm1') + '.json' for messages in model.messages}
    assert obsolete.name not in remaining
    assert invalid.name in remaining  # format invalide : jamais supprimé
    assert used_now <= remaining
    assert used_before  # les réponses réutilisées restent disponibles
    assert (store / summary.STATE_FILE).exists()
    assert foreign.read_text(encoding='utf-8') == 'à conserver'
    assert (documents / 'keep.json').exists()


def test_nettoyage_protege_liens_et_jonctions(tmp_path):
    class Junction:
        def is_symlink(self):
            return False

        def is_junction(self):
            return True

    assert summary._is_link(Junction())

    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(), cleanup=False)
    store = tmp_path / summary.PARTS_DIRECTORY
    target = tmp_path / 'external.json'
    target.write_text('{}', encoding='utf-8')
    link = store / ('4' * 64 + '.json')
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip('liens symboliques indisponibles')
    _refresh(tmp_path, [_row('a.txt', 'Alpha corrigé')], Model())
    assert link.is_symlink()
    assert target.exists()


def test_aucun_nettoyage_quand_la_synthese_echoue(tmp_path):
    rows = [_row('a.txt', 'Alpha')]
    _refresh(tmp_path, rows, Model(), cleanup=False)
    store = tmp_path / summary.PARTS_DIRECTORY
    obsolete = store / ('1' * 64 + '.json')
    obsolete.write_text('{}', encoding='utf-8')
    with pytest.raises(RuntimeError):
        _refresh(tmp_path, [_row('a.txt', 'Alpha corrigé')], Model(fail=True))
    assert obsolete.exists()


def test_purge_des_vraies_reponses_apres_modification(tmp_path):
    rows = [_row('a.txt', 'A' * 1500), _row('b.txt', 'B' * 1500)]
    _refresh(tmp_path, rows, Model(), batch_bytes=3500, cleanup=False)
    store = tmp_path / summary.PARTS_DIRECTORY
    obsolete = store / ('0' * 64 + '.json')
    audit._write_cached(store, '0' * 64, 'm1', 'S-obsolete')
    # La réponse réelle du cache voisin est reconnue, donc purgeable.
    assert summary._valid_part(obsolete)

    model = Model()
    result = _refresh(tmp_path, [_row('a.txt', 'A' * 1500 + '!'), rows[1]], model,
                      batch_bytes=3500)
    assert result['status'] == 'refreshed'
    assert not obsolete.exists()
    remaining = {path.name for path in store.glob('*.json')
                 if summary.PART_NAME.match(path.name)}
    used_now = {audit._cache_key(messages, 'm1') + '.json' for messages in model.messages}
    assert used_now <= remaining


def test_reponse_cache_d_un_autre_format_n_est_pas_purgee(tmp_path):
    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(), cleanup=False)
    store = tmp_path / summary.PARTS_DIRECTORY
    foreign = store / ('2' * 64 + '.json')
    foreign.write_text(json.dumps({'version': audit.CACHE_VERSION + 1, 'key': '2' * 64,
                                   'model': 'm1', 'response': 'S-ancien'}),
                       encoding='utf-8')
    assert not summary._valid_part(foreign)
    _refresh(tmp_path, [_row('a.txt', 'Alpha corrigé')], Model())
    assert foreign.exists()


def test_dossier_sans_plus_aucune_unite_nettoie_apres_validation(tmp_path):
    _refresh(tmp_path, [_row('a.txt', 'Alpha')], Model(), cleanup=False)
    store = tmp_path / summary.PARTS_DIRECTORY
    assert [path for path in store.glob('*.json')
            if summary.PART_NAME.match(path.name)]
    result = _refresh(tmp_path, [_row('plan.dwg', 'plan', status='cad', kind='cad')],
                      Model(), cleanup=True)
    assert result == {'changed': True, 'calls': 0, 'reused': 0, 'groups': 0,
                      'status': 'empty'}
    assert not [path for path in store.glob('*.json')
                if summary.PART_NAME.match(path.name)]
    assert (store / summary.STATE_FILE).exists()


def test_finale_garde_les_complements_directs_et_reduit_les_fichiers(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(3)]
    extras = [_knowledge_row('mail/msg-1', 'M' * 1700),
              _knowledge_row('mail/msg-2', 'N' * 1700)]
    model = Lengthy()
    result = _refresh(tmp_path, rows, model, batch_bytes=3500, knowledge_rows=extras)
    assert result['groups'] == 5
    finals = [messages for messages in model.messages
              if 'Date du jour' in messages[-1]['content']]
    assert len(finals) == 1
    syntheses = _payload(finals[0])['syntheses']
    # Seuls les groupes fichiers passent par une réduction ; les deux
    # compléments restent analysés directement, dans l'ordre, sans doublon.
    assert all(isinstance(item['synthese'], str) for item in syntheses)
    values = [item['synthese'] for item in syntheses]
    reduced = [value for value in values if value.startswith('R:')]
    direct = [value for value in values if not value.startswith('R:')]
    assert reduced and all(value == model._answer('R:') for value in reduced)
    assert direct == [model._answer('C:mail/msg-1'), model._answer('C:mail/msg-2')]
    assert len(values) == len(set(values))
    assert result['calls'] == 8  # 5 groupes, 1 réduction des fichiers, 1 finale, 1 relecture
    assert _published(tmp_path)['review'] == 'complete'


def test_finale_sans_complement_reduit_comme_avant(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(5)]
    model = Lengthy()
    result = _refresh(tmp_path, rows, model, batch_bytes=3500)
    assert result['groups'] == 5
    finals = [messages for messages in model.messages
              if 'Date du jour' in messages[-1]['content']]
    assert len(finals) == 1
    syntheses = _payload(finals[0])['syntheses']
    # Sans complément, la réduction habituelle s'applique à toutes les analyses.
    assert 1 <= len(syntheses) < 5
    assert all(isinstance(item['synthese'], str) and item['synthese'].startswith('R:')
               for item in syntheses)


class Reviwer(Lengthy):
    """Corrige le bilan à partir des analyses directes qu'il reçoit.

    Sa réponse reste courte : elle nomme le bilan et les analyses réellement
    reçus, ce qui permet de vérifier la contradiction sans faire grossir le
    rapport d'une passe à l'autre.
    """

    def __call__(self, messages):
        payload = _payload(messages)
        if 'bilan' in payload:
            with self.lock:
                self.calls += 1
                self.messages.append(messages)
            analyses = _synthesis_texts(payload, 'analyses')
            body = payload['bilan'] + '|' + '|'.join(analyses)
            return 'CORRIGÉ:' + hashlib.sha256(body.encode('utf-8')).hexdigest()
        return super().__call__(messages)


class Short:
    """Réponse courte et stable, pour éprouver la relecture successive."""

    def __init__(self):
        self.calls = 0
        self.messages = []

    def __call__(self, messages):
        self.calls += 1
        self.messages.append(messages)
        return 'S' * 80


def test_relecture_contradictoire_contre_les_analyses_directes(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(3)]
    extras = [_knowledge_row('mail/msg-1', 'M' * 1700),
              _knowledge_row('mail/msg-2', 'N' * 1700)]
    model = Reviwer()
    result = _refresh(tmp_path, rows, model, batch_bytes=3500, knowledge_rows=extras)
    assert result['status'] == 'refreshed'
    assert result['calls'] == 8  # 5 groupes, 1 réduction, 1 finale, 1 relecture
    reviews = [messages for messages in model.messages if 'bilan' in _payload(messages)]
    assert len(reviews) == 1
    review = _payload(reviews[0])
    # La relecture reçoit le bilan complet et les analyses directes des deux
    # compléments, jamais les analyses réduites des fichiers.
    assert review['bilan'] == model._answer('R:')
    direct = _synthesis_texts(review, 'analyses')
    assert direct == [model._answer('C:mail/msg-1'), model._answer('C:mail/msg-2')]
    expected = 'CORRIGÉ:' + hashlib.sha256(
        (review['bilan'] + '|' + '|'.join(direct)).encode('utf-8')).hexdigest()
    published = _published(tmp_path)
    assert published['report'] == expected
    assert published['review'] == 'complete'


def test_aucune_relecture_sans_reduction_ou_sans_plusieurs_complements(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(5)]
    extras = [_knowledge_row('mail/msg-1', 'M' * 1700)]
    model = Reviwer()
    result = _refresh(tmp_path, rows, model, batch_bytes=3500, knowledge_rows=extras)
    assert result['status'] == 'refreshed'
    assert not [messages for messages in model.messages if 'bilan' in _payload(messages)]
    assert _published(tmp_path)['review'] == 'skipped'


def test_relecture_jamais_relancee_sur_dossier_inchange(tmp_path):
    rows = [_row(f'{rank}.txt', chr(65 + rank) * 1500) for rank in range(3)]
    extras = [_knowledge_row('mail/msg-1', 'M' * 1700),
              _knowledge_row('mail/msg-2', 'N' * 1700)]
    first = Reviwer()
    _refresh(tmp_path, rows, first, batch_bytes=3500, knowledge_rows=extras)
    assert first.messages
    second = Reviwer()
    result = _refresh(tmp_path, rows, second, batch_bytes=3500, knowledge_rows=extras)
    assert result == {'changed': False, 'calls': 0, 'reused': 5, 'groups': 5,
                      'status': 'unchanged'}
    assert second.calls == 0
    assert _published(tmp_path)['report']


def test_relecture_repartie_sans_troncature_et_cachee(tmp_path):
    store = tmp_path / summary.PARTS_DIRECTORY
    store.mkdir(parents=True)
    report = 'B' * 400
    analyses = ['A' * 2000, 'C' * 2000]
    first_model = Short()
    stats = summary._Stats()
    reviewed, status = summary._review(report, analyses, first_model, 'm1',
                                       store, 2500, stats)
    assert status == 'complete'
    assert reviewed == 'S' * 80
    # Les analyses complémentaires sont réparties par _fit_unit/_pack : le
    # rapport est relu successivement, sans qu'aucun texte ne soit tronqué.
    assert len(first_model.messages) > 2
    seen = ''.join(text for messages in first_model.messages
                   for text in _synthesis_texts(_payload(messages), 'analyses'))
    assert seen == ''.join(analyses)
    assert all(_payload(messages)['bilan'] == 'S' * 80
               for messages in first_model.messages[1:])
    assert stats.calls == len(first_model.messages) and stats.reused == 0

    # Une relecture identique est entièrement servie par le cache : aucune
    # relance réelle du modèle.
    second_model = Short()
    second_stats = summary._Stats()
    again, status = summary._review(report, analyses, second_model, 'm1',
                                    store, 2500, second_stats)
    assert again == reviewed and status == 'complete'
    assert second_model.calls == 0
    assert second_stats.reused == len(first_model.messages)
    assert second_stats.calls == 0


def test_relecture_incomplete_garde_le_bilan_integral(tmp_path):
    store = tmp_path / summary.PARTS_DIRECTORY
    store.mkdir(parents=True)
    report = 'B' * 4000
    model = Short()
    reviewed, status = summary._review(report, ['A' * 100], model, 'm1', store, 2500,
                                       summary._Stats())
    # Le bilan seul ne tient pas : il est conservé entier, jamais amputé, et la
    # relecture est signalée incomplète sans aucun appel.
    assert reviewed == report
    assert status == 'partial'
    assert model.calls == 0


def test_empreinte_couvre_le_prompt_de_revue(tmp_path, monkeypatch):
    rows = [_row('a.txt', 'Alpha')]
    _refresh(tmp_path, rows, Model())
    first = _published(tmp_path)['fingerprint']
    monkeypatch.setattr(summary, 'REVIEW_NOTE', summary.REVIEW_NOTE + ' Autre consigne.')
    result = _refresh(tmp_path, rows, Model())
    assert result['changed'] is True
    assert _published(tmp_path)['fingerprint'] != first
