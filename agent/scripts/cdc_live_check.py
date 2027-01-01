"""Isolated real-CDC recipe: upload, automatic task, real worker pass with AI verification."""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

SECRET_WORDS = ('key', 'token', 'secret', 'password')


def _secret_values(value):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if any(word in str(key).lower() for word in SECRET_WORDS) and isinstance(item, str):
                found.append(item)
            else:
                found.extend(_secret_values(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_secret_values(item))
    return [item for item in found if item]


def _scrub(value, secrets=()):
    """Shorten an error and remove credentials before writing it to the report."""
    text = ' '.join(str(value).split())
    for secret in secrets:
        if secret:
            text = text.replace(secret, '[masqué]')
    text = re.sub(r'(?i)(api[_-]?key|token|password|secret)\s*[=:]\s*\S+', r'\1=[masqué]', text)
    text = re.sub(r'sk-[A-Za-z0-9_\-]{8,}', '[masqué]', text)
    text = re.sub(r'(?i)bearer\s+[A-Za-z0-9._\-]+', 'Bearer [masqué]', text)
    return text[:400]


def _normalize(text):
    return ' '.join((text or '').split()).casefold()


def _anchor_report(client, project_id, source_id, items):
    """Check that every evidence quote is anchored in the uploaded source text."""
    pages = client.get(f'/api/v1/projects/{project_id}/cdc/sources/{source_id}/pages').json()
    texts = {page['physical_page']: _normalize(page.get('text')) for page in pages}
    counters = Counter()
    details = []
    for item in items:
        evidence_rows = []
        for evidence in item.get('evidence') or []:
            counters['evidence_total'] += 1
            source_ok = evidence.get('source_id') == source_id
            page_text = texts.get(evidence.get('page'))
            quote_found = (bool(evidence.get('quote')) and page_text is not None
                           and _normalize(evidence.get('quote')) in page_text)
            page_matches = evidence.get('page') == item.get('physical_page')
            anchored = source_ok and quote_found and page_matches
            counters['anchored'] += int(anchored)
            counters['wrong_source'] += int(not source_ok)
            counters['quote_not_found'] += int(not quote_found)
            counters['page_mismatch'] += int(not page_matches)
            evidence_rows.append({'page': evidence.get('page'), 'quote': evidence.get('quote'),
                                  'locator': evidence.get('locator'), 'source_ok': source_ok,
                                  'quote_in_text': quote_found, 'page_matches_item': page_matches,
                                  'anchored': anchored})
        counters['items_total'] += 1
        counters['items_with_evidence'] += int(bool(evidence_rows))
        details.append({'human_id': item.get('human_id'), 'kind': item.get('kind'),
                        'title': item.get('title'), 'knowledge_status': item.get('knowledge_status'),
                        'validation': item.get('validation'), 'modality': item.get('modality'),
                        'page': item.get('physical_page'), 'quote': item.get('source_quote'),
                        'evidence': evidence_rows})
    summary = {'items_total': counters['items_total'],
               'items_with_evidence': counters['items_with_evidence'],
               'evidence_total': counters['evidence_total'],
               'evidence_anchored': counters['anchored'],
               'wrong_source': counters['wrong_source'],
               'quote_not_found': counters['quote_not_found'],
               'page_mismatch': counters['page_mismatch'],
               'pages_checked': len(texts)}
    return summary, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ai-settings', type=Path, required=True, help='JSON IA explicitement fourni pour cet essai')
    parser.add_argument('--fixture', type=Path, default=None,
                        help='CDC synthétique court à importer (défaut : tests/fixtures/cdc_demo.txt)')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    if output.exists() or output.is_relative_to(repo):
        parser.error('Dossier neuf et extérieur au dépôt requis')
    fixture = (args.fixture or repo / 'tests' / 'fixtures' / 'cdc_demo.txt').resolve()
    if not fixture.is_file():
        parser.error(f'CDC synthétique introuvable : {fixture}')
    configuration = json.loads(args.ai_settings.read_text(encoding='utf-8'))
    if not configuration.get('enabled'):
        parser.error('Le profil de cet essai doit activer explicitement l’IA')
    secrets = _secret_values(configuration)
    output.mkdir(parents=True)
    os.environ.update(PB_DATABASE_URL='sqlite:///' + (output / 'brain.db').as_posix(),
                      PB_STORAGE_DIR=str(output / 'storage'), MINIPILOT_HOME=str(output / 'erp'),
                      PB_MEMORY_ENGINE='fake', AGENT_TESTING='1', AGENT_START_WORKERS='0')
    sys.path.insert(0, str(repo))
    from fastapi.testclient import TestClient
    from app.db import init_db, SessionLocal
    from backend.app.db import init_db as init_erp
    from app.main import app
    from app.routers.settings import AISettings
    from app.services.settings_service import save_section
    from backend.app.services import cdc_jobs
    configuration = AISettings.model_validate(configuration).model_dump()
    init_db()
    init_erp()
    with SessionLocal() as db:
        save_section(db, 'ai', configuration)
        save_section(db, 'mail', {'folder': str(output / 'empty-mail'), 'auto_scan': False})
    client = TestClient(app)
    result = {'scope': 'Synthetic short CDC only; does not qualify EG2, OCR or production documents',
              'fixture': fixture.name, 'worker': 'disabled in AGENT_TESTING; cdc_jobs.process_next called directly',
              'task_flow': 'upload (tâche automatique) -> GET /cdc/jobs -> cdc_jobs.process_next() -> GET /cdc/jobs',
              'jobs_post_endpoint_used': False, 'analyze_endpoint_used': False,
              'model': configuration['model'],
              'provider': configuration['provider'], 'errors': [], 'passed': False}
    try:
        project = client.post('/api/v1/projects', json={'code': 'CDC-LIVE', 'title': 'Corpus CDC isolé'}).json()
        base = f"/api/v1/projects/{project['id']}/cdc"
        upload = client.post(f"{base}/sources/upload",
                             files={'file': (fixture.name, fixture.read_bytes(), 'text/plain')})
        result['upload_status_code'] = upload.status_code
        if upload.status_code != 200:
            raise RuntimeError(
                f"Import CDC refusé ({upload.status_code}) : {upload.text[:200]}")
        upload_data = upload.json()
        source_id = upload_data['source_id']
        result['upload'] = {'status': upload_data.get('status'), 'source_id': source_id,
                            'pages': upload_data.get('pages'),
                            'message': _scrub(upload_data.get('message'), secrets)}
        # L'import planifie déjà la tâche automatique complète (vérification IA incluse) :
        # la recette ne planifie rien, ne remplace pas cette tâche et n'appelle jamais
        # l'analyse synchrone /cdc/analyze. Le worker reste désactivé.
        automatic = upload_data.get('analysis') or {}
        if not automatic.get('id'):
            raise RuntimeError("Aucune tâche automatique planifiée par l'import")
        if automatic.get('source_id') != source_id:
            raise RuntimeError("Tâche automatique liée à une autre source")
        jobs = client.get(f'{base}/jobs').json()
        task = next((row for row in jobs if row['id'] == automatic['id']), None)
        if not task or task.get('source_id') != source_id:
            raise RuntimeError("Tâche automatique introuvable dans GET /cdc/jobs")
        result['task'] = {'id': task.get('id'), 'status': task.get('status'),
                          'source_id': task.get('source_id'),
                          'total_batches': task.get('total_batches')}
        result['task_created_after_upload'] = (task.get('status') == 'queued'
                                               and task.get('source_id') == source_id)
        cdc_jobs.stop_worker()
        started = time.perf_counter()
        result['processed'] = cdc_jobs.process_next()
        result['duration_seconds'] = time.perf_counter() - started
        jobs = client.get(f'{base}/jobs').json()
        job = next((row for row in jobs if row['id'] == task.get('id')), None)
        result['job'] = ({'status': job.get('status'), 'progress': job.get('progress'),
                          'completed_batches': job.get('completed_batches'),
                          'total_batches': job.get('total_batches'),
                          'error': _scrub(job.get('error'), secrets) if job.get('error') else None,
                          'result': job.get('result')} if job else None)
        result['jobs_by_status'] = dict(Counter(row['status'] for row in jobs))
        items = client.get(f'{base}/items').json()
        result['items_by_status'] = dict(Counter(item['knowledge_status'] for item in items))
        result['items_by_validation'] = dict(Counter(
            item.get('validation') or 'inconnue' for item in items))
        anchor_summary, item_details = _anchor_report(client, project['id'], source_id, items)
        result['anchoring'] = anchor_summary
        result['items'] = item_details
        checks = client.get(f'{base}/checks').json()
        result['checks'] = checks
        result['checks_by_severity'] = dict(Counter(check['severity'] for check in checks))
        runs = client.get(f'{base}/runs').json()
        result['runs'] = [{'model': run.get('model'), 'status': run.get('status'),
                           'returned': run.get('returned'), 'accepted': run.get('accepted'),
                           'rejected': run.get('rejected'),
                           'error': _scrub(run.get('error'), secrets) if run.get('error') else None}
                          for run in runs]
        if job and job.get('error'):
            result['errors'].append(_scrub(job['error'], secrets))
        result['errors'].extend(_scrub(run['error'], secrets) for run in result['runs'] if run.get('error'))
        job_ok = bool(job) and job.get('status') == 'completed' and job.get('progress') == 100
        analysis = (job or {}).get('result') or {}
        verification = analysis.get('verification') or {}
        result['verification'] = ({key: verification.get(key) for key in
                                   ('run_id', 'checks', 'confirmed', 'contradicted',
                                    'auto_confirmed', 'unresolved', 'created', 'rejected',
                                    'duration_ms')} if isinstance(verification, dict) else None)
        result['verification_passed'] = bool(
            isinstance(verification, dict) and verification.get('run_id')
            and verification.get('checks', 0) > 0)
        grounded = (anchor_summary['evidence_total'] > 0
                    and anchor_summary['evidence_anchored'] == anchor_summary['evidence_total']
                    and anchor_summary['items_with_evidence'] == anchor_summary['items_total'])
        result['passed'] = (result['upload_status_code'] == 200
                            and result['task_created_after_upload'] and result['processed'] and job_ok
                            and result['verification_passed']
                            and analysis.get('created', 0) > 0 and grounded and not result['errors'])
    except Exception as exc:
        result['errors'].append(_scrub(f'{type(exc).__name__}: {exc}', secrets))
    (output / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = {key: result[key] for key in ('passed', 'upload', 'task', 'task_created_after_upload',
                                            'processed', 'job', 'verification', 'verification_passed',
                                            'jobs_by_status', 'items_by_status', 'items_by_validation',
                                            'anchoring', 'checks_by_severity', 'duration_seconds',
                                            'model', 'provider', 'errors') if key in result}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
