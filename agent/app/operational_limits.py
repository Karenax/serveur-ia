"""Shared operating capacity for long meetings and local inference."""
from kiara_shared.agent_http import (
    AUDIO_IMPORT_BYTES, CALENDAR_IMPORT_BYTES, DOCUMENT_IMPORT_BYTES, MIB,
    AgentUploadSlots, body_budget as _body_budget, UPLOAD_BUSY,
)

from .capture_limits import CAPTURE_BYTES, CAPTURE_DURATION_MS

__all__ = [
    "AUDIO_IMPORT_BYTES", "CALENDAR_IMPORT_BYTES", "DOCUMENT_IMPORT_BYTES", "MIB",
    "AgentUploadSlots", "UPLOAD_BUSY", "body_budget", "CAPTURE_BYTES", "CAPTURE_DURATION_MS",
    "INFERENCE_WAIT_SECONDS", "INFERENCE_MAX_WAITERS", "GENERATION_SECONDS",
    "TRANSCRIPTION_SECONDS", "MODEL_LOAD_SECONDS", "BACKLOG_CHUNKS", "BACKLOG_AUDIO_MS",
]


def body_budget(path):
    """Keep the public Agent transport budget and the shared one aligned."""
    if path.startswith('/internal/kiara/projects/') and path.endswith('/context'):
        return 10 * MIB  # Same transport budget as the incoming chat request.
    return _body_budget(path)


INFERENCE_WAIT_SECONDS = 15 * 60
INFERENCE_MAX_WAITERS = 256
GENERATION_SECONDS = 10 * 60
TRANSCRIPTION_SECONDS = 15 * 60
MODEL_LOAD_SECONDS = 10 * 60
BACKLOG_CHUNKS = 1440
BACKLOG_AUDIO_MS = 2 * 60 * 60 * 1000
