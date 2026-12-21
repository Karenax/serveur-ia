"""Authenticated local console reads used by the engine supervisors."""

import json
import urllib.request

try:
    from console_client import console_headers
except ModuleNotFoundError as error:
    if error.name != 'console_client':
        raise
    from lanceur.console_client import console_headers


def console_state(base):
    base = base.rstrip('/')
    try:
        request = urllib.request.Request(base + '/api/state', headers=console_headers(base))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=5) as response:
            return json.load(response)
    except (OSError, ValueError):
        return None
