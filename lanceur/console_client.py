"""Local console sessions for maintenance scripts."""
from http.cookies import SimpleCookie
import json
import re
import urllib.request


def console_headers(base):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(base, timeout=5) as response:
        cookie = SimpleCookie(response.headers.get('Set-Cookie', ''))
        if 'kiara_launcher' in cookie:
            return {'Cookie': 'kiara_launcher=' + cookie['kiara_launcher'].coded_value}
        legacy = re.search(rb'name="launcher-token" content="([^"]+)"', response.read())
    if not legacy:
        raise ValueError('Session de la console locale indisponible.')
    return {'X-Launcher-Token': legacy[1].decode('ascii')}


def console_json(base, path='/api/state', timeout=5):
    """Lit du JSON sur la console locale avec une session fraîche et authentifiée.

    ``base`` est l'adresse de la console (par exemple ``http://127.0.0.1:8765``)
    et ``path`` une route protégée commençant par ``/api/``. Un cookie ou un
    jeton est obtenu à chaque appel via :func:`console_headers`, sans proxy.
    Les erreurs HTTP, l'absence de session et les réponses illisibles sont
    remontées à l'appelant ; aucun en-tête ni secret n'est inclus dans le
    message d'erreur.
    """
    base = str(base).rstrip('/')
    if not path.startswith('/'):
        path = '/' + path
    headers = console_headers(base)
    headers['Accept'] = 'application/json'
    request = urllib.request.Request(base + path, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout) as response:
        return json.load(response)
