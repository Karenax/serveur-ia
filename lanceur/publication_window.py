"""Admission des requêtes pendant le redémarrage du lanceur."""

import json
import time


PROBE_PATHS = ('/v1/publication-status', '/v1/business/api/v1/publication-status',
               '/api/v1/publication-status', '/kiara/api/v1/publication-status',
               '/agent/api/v1/publication-status')
WAIT_HEADER = 'X-Kiara-Publication'
WAIT_MESSAGE = 'Kiara se met à jour. Réessayez dans quelques instants.'


class PublicationWindow:
    def __init__(self, path, lock):
        self.path = path
        self.lock = lock
        self.active = 0
        self.model_switch = False

    def pending(self):
        if self.model_switch:
            return True
        try:
            with self.path.open(encoding='utf-8-sig') as file:
                expires = json.loads(file.read(1024))['expires']
            return type(expires) is int and 0 < expires - time.time() <= 300
        except (OSError, ValueError, TypeError, KeyError):
            return False

    def admit(self, *, continuation=False):
        with self.lock:
            if self.pending() and not (continuation and self.active):
                return False
            self.active += 1
            return True

    def finish(self):
        with self.lock:
            self.active -= 1

    def status(self):
        with self.lock:
            return {'active': self.active, 'pending': self.pending()}
