"""Controle le Bureau partage embarque dans un relais Windows.

Le Bureau commun (``desktop-pilot``) est servi par le relais depuis son
archive PyInstaller. Une distribution Windows ne doit pas partir si
``desktop-pilot/index.html`` est vide ou si l'un des scripts modules JS ou
feuilles CSS locaux qu'il reference sous ``/bureau-pilote/assets/`` manque
dans l'archive exacte fournie.

Usage :
    python -B maintenance/check_relay_bureau.py --relay <kiara-relay.exe>

Le code de sortie vaut 0 si le Bureau est complet, 1 sinon.
"""

from __future__ import annotations

import argparse
import posixpath
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

BUREAU = 'desktop-pilot'
INDEX = f'{BUREAU}/index.html'
MOUNT = '/bureau-pilote/'
ASSETS = f'{BUREAU}/assets/'


def normalize(name: str) -> str:
    """Normalise les separateurs et la casse d'un nom d'archive."""
    return name.replace('\\', '/').lstrip('/').lower()


class EntryParser(HTMLParser):
    """Releve les scripts modules et les feuilles CSS de l'index."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.modules: list[str] = []
        self.stylesheets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or '') for name, value in attrs}
        if tag == 'script' and values.get('type', '').strip().lower() == 'module':
            src = values.get('src', '').strip()
            if src:
                self.modules.append(src)
        elif tag == 'link' and 'stylesheet' in values.get('rel', '').lower().split():
            href = values.get('href', '').strip()
            if href:
                self.stylesheets.append(href)


def local_asset(url: str) -> str | None:
    """Retourne le chemin d'archive d'un point d'entree local sous le mount."""
    url = url.strip()
    if not url or url.startswith(('#', '//')):
        return None
    parts = urlsplit(url)
    if parts.scheme or parts.netloc or not parts.path:
        return None
    path = parts.path
    if path.startswith(MOUNT):
        path = BUREAU + '/' + path[len(MOUNT):]
    elif path.startswith('/'):
        path = BUREAU + '/' + path.lstrip('/')
    else:
        path = posixpath.join(BUREAU, path)
    path = posixpath.normpath(path)
    return path if path.startswith(ASSETS) else None


def check(relay: str) -> list[str]:
    """Liste les problemes du Bureau dans l'archive du relais."""
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except ImportError as error:  # pragma: no cover - depend de l'environnement
        raise SystemExit(
            "PyInstaller est requis : utiliser le Python de build.\n" + str(error)
        ) from error

    reader = CArchiveReader(relay)
    names = {normalize(name): name for name in reader.toc}
    real_index = names.get(normalize(INDEX))
    if real_index is None:
        return [f"Le relais ne contient pas {INDEX}."]
    data = reader.extract(real_index)
    if isinstance(data, str):
        data = data.encode('utf-8')
    if not data.strip():
        return [f"L'entree {INDEX} du relais est vide."]

    parser = EntryParser()
    parser.feed(data.decode('utf-8', 'replace'))
    parser.close()

    modules = [local_asset(url) for url in parser.modules]
    stylesheets = [local_asset(url) for url in parser.stylesheets]
    modules = [path for path in modules if path and path.endswith('.js')]
    stylesheets = [path for path in stylesheets if path and path.endswith('.css')]

    problems: list[str] = []
    if not modules:
        problems.append(
            "L'index du Bureau ne reference aucun script module JS local."
        )
    if not stylesheets:
        problems.append(
            "L'index du Bureau ne reference aucune feuille CSS locale."
        )
    for path in dict.fromkeys(modules + stylesheets):
        if normalize(path) not in names:
            problems.append(f'Fichier local absent du relais : {path}')
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--relay', required=True, help='kiara-relay.exe exact a livrer')
    args = parser.parse_args(argv)

    problems = check(args.relay)
    if problems:
        print('Bureau partage incomplet dans le relais :', file=sys.stderr)
        for problem in problems:
            print(f'  - {problem}', file=sys.stderr)
        return 1
    print(
        'Bureau partage verifie : index non vide, scripts modules JS et '
        'feuilles CSS locaux presents.'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
