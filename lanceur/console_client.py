"""Console credentials for local maintenance scripts, including rollback."""
from http.cookies import SimpleCookie
import re
import urllib.request


def console_headers(base):
    with urllib.request.urlopen(base, timeout=5) as response:
        cookie = SimpleCookie(response.headers.get('Set-Cookie', ''))
        if 'kiara_launcher' in cookie:
            return {'Cookie': 'kiara_launcher=' + cookie['kiara_launcher'].coded_value}
        legacy = re.search(rb'name="launcher-token" content="([^"]+)"', response.read())
    if not legacy:
        raise ValueError('Session de la console locale indisponible.')
    return {'X-Launcher-Token': legacy[1].decode('ascii')}
