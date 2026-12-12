"""Mermaid flowcharts produced by the Hermes tool and owned by the requesting access."""
import base64
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import unicodedata
from uuid import uuid4

from kiara_shared.http import json_body

DIAGRAM_SCHEMA = """CREATE TABLE IF NOT EXISTS diagrams (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, alt TEXT NOT NULL, svg BLOB NOT NULL
            )"""

ROUTE = '/v1/conversation-diagrams'
MARKER = re.compile(r'\n{0,2}~~~kiara-diagram\n[a-f0-9]{32}\n~~~(?=\n|$)')
ARTIFACT_ID = re.compile(r'[a-f0-9]{32}\Z')
RENDERER = Path(__file__).with_name('mermaid_render.cjs')


def without_diagram(value):
    return MARKER.sub('', value) if isinstance(value, str) else value


def reference(artifact):
    return '\n\n~~~kiara-diagram\n' + artifact + '\n~~~'


def plain_label(value, limit):
    if not isinstance(value, str):
        raise ValueError('Un libellé de schéma est invalide.')
    value = unicodedata.normalize('NFC', ' '.join(value.split()))
    if (not 1 <= len(value) <= limit or any(
            not ch.isalnum() and unicodedata.category(ch)[0] != 'M'
            and ch not in " -–—.’'?!:,+/%()°→←«»" for ch in value)):
        raise ValueError('Utilise des libellés courts en texte simple pour le schéma.')
    return value


def flowchart(title, links):
    title = plain_label(title, 100)
    if not isinstance(links, list) or not 1 <= len(links) <= 24:
        raise ValueError('Le schéma accepte 1 à 24 liens.')
    nodes = {}
    outgoing = Counter()
    incoming = set()
    arrows = []
    descriptions = []
    for link in links:
        if not isinstance(link, dict) or set(link) - {'from', 'to', 'label'} or not {'from', 'to'} <= set(link):
            raise ValueError('Chaque lien doit contenir les libellés de départ et d’arrivée.')
        start = plain_label(link['from'], 72)
        end = plain_label(link['to'], 72)
        caption = link.get('label') or ''
        if isinstance(caption, str) and '→' in caption:
            prefix = caption.split('→', 1)[0].strip()
            if prefix.casefold() in ('oui', 'non', 'yes', 'no'):
                caption = prefix
            elif prefix.casefold() == start.casefold():
                caption = ''
        label = plain_label(caption, 32) if caption else ''
        start_id = nodes.setdefault(start, f'n{len(nodes)}')
        end_id = nodes.setdefault(end, f'n{len(nodes)}')
        outgoing[start] += 1
        incoming.add(end)
        edge = f'|{label}|' if label else ''
        arrows.append(f'  {start_id} -->{edge} {end_id}')
        descriptions.append(f'{start} → {end}' + (f' ({label})' if label else ''))
    if len(nodes) > 16:
        raise ValueError('Le schéma accepte au plus 16 étapes.')
    definitions = []
    for label, identity in nodes.items():
        if outgoing[label] > 1:
            left, right = '{', '}'
        elif not outgoing[label] or label not in incoming:
            left, right = '([', '])'
        else:
            left, right = '[', ']'
        definitions.append(f'  {identity}{left}"{label}"{right}')
    return title, '\n'.join(['flowchart TD', *definitions, *arrows]), '. '.join(descriptions)


class ConversationDiagrams:
    @classmethod
    def configured(cls, home):
        path = Path(home) / 'conversation-diagrams.json'
        try:
            config = json.loads(path.read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            return None
        return cls(home, config)

    def __init__(self, home, config):
        self.home = Path(home)
        self.path = self.home / 'conversation-diagrams.sqlite3'
        self.runtime = {}
        for key in ('node', 'chromium', 'modules'):
            value = config.get(key) if isinstance(config, dict) else None
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise ValueError('Runtime Mermaid de recette incomplet.')
            self.runtime[key] = value
        self.slots = threading.BoundedSemaphore(2)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(DIAGRAM_SCHEMA)
            db.commit()

    def create(self, owner, title, source, alt):
        if not self.slots.acquire(timeout=10):
            raise RuntimeError('Le moteur Mermaid est occupé.')
        try:
            run = subprocess.run(
                [self.runtime['node'], str(RENDERER), self.runtime['chromium'], self.runtime['modules']],
                input=json.dumps({'source': source, 'temp': str(self.home)}).encode('utf-8'),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, cwd=self.home,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired as failure:
            raise RuntimeError('Le rendu Mermaid dépasse le délai.') from failure
        finally:
            self.slots.release()
        if run.returncode or not 0 < len(run.stdout) <= 256 * 1024 or not run.stdout.startswith(b'<svg '):
            raise RuntimeError('Le rendu Mermaid a échoué.')
        identity = uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT INTO diagrams VALUES (?,?,?,?,?)', (identity, owner, title, alt, run.stdout))
        return identity

    def read(self, owner, identity):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute('SELECT title,alt,svg FROM diagrams WHERE owner=? AND id=?', (owner, identity)).fetchone()
        if row:
            return {'title': row[0], 'alt': row[1], 'svg': base64.b64encode(row[2]).decode('ascii')}
        return None


def lookup(handler, store):
    if not handler.authorized():
        return
    try:
        body = json_body(handler, 256)
        identity = body.get('id')
        if set(body) != {'id'} or not isinstance(identity, str) or not ARTIFACT_ID.fullmatch(identity):
            raise ValueError('Demande de schéma invalide.')
        with store.lock:
            if not handler.access_valid():
                return handler.respond(403, {'error': {'message': 'Accès désactivé.'}})
            diagram = store.diagrams.read(handler.identity, identity) if store.diagrams else None
    except ValueError as failure:
        return handler.respond(400, {'error': {'message': str(failure)}})
    except sqlite3.Error:
        return handler.respond(503, {'error': {'message': 'Le schéma est temporairement indisponible.'}})
    if diagram is None:
        return handler.respond(404, {'error': {'message': 'Ce schéma est indisponible.'}})
    return handler.respond(200, diagram)
