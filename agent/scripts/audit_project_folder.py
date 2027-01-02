"""Audit d'un dossier projet par le modèle local, sans écrire dans le dossier lu.

Le service ``backend.app.services.project_folder_audit.audit_folder`` lit les
textes du dossier, les regroupe par lots bornés et demande une analyse au modèle
local. Ce script fournit l'appel modèle (llama.cpp sur 127.0.0.1:8080), règle la
taille des lots sur la moitié de la fenêtre de contexte et n'écrit que le rapport
JSON, privé, hors du dossier audité. Le modèle règle lui-même son
raisonnement : aucun paramètre de guidage n'est envoyé et seule la réponse
visible est conservée. La progression tient sur une ligne par étape, actualisée
au changement de pourcentage, et une connexion locale encore froide est
réessayée brièvement.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASE_URL = 'http://127.0.0.1:8080'
READ_TIMEOUT = 3600.0
CONNECT_TIMEOUT = 10.0
DEFAULT_WORKERS = 3
RETRY_ATTEMPTS = 3
RETRY_DELAY = 0.5


def _client():
    """Local-only client: no proxy, no environment trust, long read timeout."""
    import httpx

    return httpx.Client(base_url=BASE_URL, trust_env=False,
                        timeout=httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT))


def _request(client, method, path, **kwargs):
    """Send one request, retrying a local connection that is not up yet.

    Only connection-level failures are retried: the request never reached the
    local service, so no model call can be duplicated. Read timeouts and
    service answers are reported as they are.
    """
    import httpx

    last_error = None
    for attempt in range(1, max(1, RETRY_ATTEMPTS) + 1):
        try:
            return client.request(method, path, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            last_error = error
            if attempt < RETRY_ATTEMPTS and RETRY_DELAY > 0:
                time.sleep(RETRY_DELAY)
    raise last_error


def _models(client):
    response = _request(client, 'GET', '/v1/models')
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError('Liste des modèles illisible')
    return payload


def _context_window(payload, entry):
    for source in (entry.get('meta'), payload.get('meta')):
        value = source.get('n_ctx') if isinstance(source, dict) else None
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _model_choice(payload, requested=None):
    """Return ``(model, n_ctx)`` for the requested model, or the only served one."""
    data = payload.get('data')
    entries = [entry for entry in data if isinstance(entry, dict) and isinstance(entry.get('id'), str)] \
        if isinstance(data, list) else []
    if not entries:
        raise ValueError('Aucun modèle local disponible')
    if requested:
        entry = next((item for item in entries if item['id'] == requested), None)
        if entry is None:
            raise ValueError(f'Modèle local introuvable : {requested}')
    elif len(entries) == 1:
        entry = entries[0]
    else:
        raise ValueError('Plusieurs modèles locaux servis : préciser --model')
    n_ctx = _context_window(payload, entry)
    if n_ctx is None:
        raise ValueError(f'Fenêtre de contexte (meta.n_ctx) absente pour {entry["id"]}')
    return entry['id'], n_ctx


def local_complete(client, model):
    """One model call: no guidance parameter, no output limit, no reasoning kept.

    The model decides its own reasoning settings. Only ``message.content`` is
    returned: any internal thinking is dropped, and an answer without visible
    content is refused instead of being replaced by it.
    """
    def complete(messages):
        response = _request(client, 'POST', '/v1/chat/completions', json={
            'model': model,
            'messages': messages,
            'temperature': 0,
            'stream': False,
        })
        response.raise_for_status()
        payload = response.json()
        choices = payload.get('choices') if isinstance(payload, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices else None
        if not isinstance(choice, dict):
            raise ValueError('Réponse du modèle sans choix')
        if choice.get('finish_reason') != 'stop':
            raise RuntimeError(f'Génération interrompue : {choice.get("finish_reason")!r}')
        message = choice.get('message')
        content = message.get('content') if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError('Réponse du modèle vide')
        return content
    return complete


def _within(child, parent):
    try:
        Path(child).resolve().relative_to(Path(parent).resolve())
    except ValueError:
        return False
    return True


class _Progress:
    """Compact progress: an initial line, then only on a percent or phase change.

    Each phase keeps one terminal line, overwritten while its percentage moves,
    so a long reading pass stays readable instead of printing one line per file.
    """

    def __init__(self, stream=None):
        self._stream = stream if stream is not None else sys.stdout
        self._phase = None
        self._percent = None
        self._open = False

    def __call__(self, phase, done, total):
        if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
            return
        if isinstance(done, bool) or not isinstance(done, int):
            return
        done = max(0, min(done, total))
        percent = done * 100 // total
        if phase != self._phase:
            if self._open:
                self._stream.write('\n')
                self._open = False
            self._phase = phase
            self._percent = None
        if percent != self._percent:
            self._percent = percent
            self._stream.write(f'\r{phase} : {percent} % ({done}/{total})')
            self._stream.flush()
            self._open = True
        if done >= total and self._open:
            self._stream.write('\n')
            self._stream.flush()
            self._open = False


def _write_private(path, payload):
    """Replace ``path`` atomically with a private JSON file, outside the audited folder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _service():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from backend.app.services import project_folder_audit

    return project_folder_audit


def run(args, *, client=None, service=None):
    """Validate paths, size the batches, run the audit and write the private report."""
    root = Path(args.root).resolve()
    cache = Path(args.cache).resolve()
    output = Path(args.output).resolve()
    if not root.is_dir():
        raise ValueError(f'Dossier à auditer introuvable : {root}')
    if _within(cache, root):
        raise ValueError('Le cache doit rester hors du dossier audité')
    if _within(output, root):
        raise ValueError('Le rapport doit rester hors du dossier audité')
    if _within(output, cache):
        raise ValueError('Le rapport doit rester hors du cache')

    model_requested = getattr(args, 'model', None)
    workers = getattr(args, 'workers', DEFAULT_WORKERS)
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError('workers doit être un entier supérieur ou égal à 1')
    override = getattr(args, 'batch_bytes', None)
    if override is not None and (isinstance(override, bool) or not isinstance(override, int)
                                 or override <= 0):
        raise ValueError('batch_bytes doit être un entier strictement positif')

    owned = client is None
    client = client or _client()
    try:
        model, n_ctx = _model_choice(_models(client), model_requested)
        batch_bytes = override if override is not None else n_ctx // 2
        if isinstance(batch_bytes, bool) or not isinstance(batch_bytes, int) or batch_bytes <= 0:
            raise ValueError('batch_bytes doit être un entier strictement positif')
        if batch_bytes > n_ctx:
            raise ValueError(f'batch_bytes ({batch_bytes}) dépasse la fenêtre de contexte ({n_ctx})')
        audit_folder = (service or _service()).audit_folder
        result = audit_folder(root, cache, local_complete(client, model), model=model,
                              batch_bytes=batch_bytes, workers=workers,
                              progress=_Progress())
    finally:
        if owned:
            client.close()

    payload = {'root': str(root), 'model': model, 'batch_bytes': batch_bytes,
               'workers': workers, **result}
    _write_private(output, payload)
    print(f'Rapport écrit : {output}')
    print(f"Fichiers lus : {payload.get('files_read', 0)} · "
          f"groupes analysés : {payload.get('batches', 0)}")
    return payload


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True, help='Dossier projet à auditer')
    parser.add_argument('--cache', type=Path, required=True, help='Cache de lecture et des réponses, hors du dossier')
    parser.add_argument('--output', type=Path, required=True, help='Rapport JSON privé, hors du dossier')
    parser.add_argument('--model', default=None, help='Modèle local servi (défaut : l’unique modèle)')
    parser.add_argument('--batch-bytes', type=int, default=None,
                        help='Taille d’un lot en octets (défaut : moitié de meta.n_ctx)')
    parser.add_argument('--workers', type=int, default=DEFAULT_WORKERS,
                        help=f'Appels simultanés (défaut : {DEFAULT_WORKERS})')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run(args)
    except ValueError as error:
        parser.error(str(error))
    return 0


if __name__ == '__main__':
    main()
