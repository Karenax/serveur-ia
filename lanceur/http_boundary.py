"""Canonical bounded HTTP ingress shared with the desktop client."""
from kiara_shared.http import BoundedHTTPServer, json_body


class PortalHTTPServer(BoundedHTTPServer):
    # Browser startup opens many short-lived connections at once.  Bound the
    # kernel accept queue separately from the existing 32 active workers.
    request_queue_size = 128
    worker_wait = 0.25
