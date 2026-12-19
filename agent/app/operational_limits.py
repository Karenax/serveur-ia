"""Shared operating capacity for long meetings and local inference."""
import re
from threading import BoundedSemaphore

from .capture_limits import CAPTURE_BYTES, CAPTURE_DURATION_MS

try:  # Official budgets live in the shared package; keep the Agent bootable alone.
    from kiara_shared.agent_http import (
        AUDIO_IMPORT_BYTES, CALENDAR_IMPORT_BYTES, DOCUMENT_IMPORT_BYTES, MIB,
        AgentUploadSlots, body_budget as _shared_body_budget, UPLOAD_BUSY,
    )
    _BODY_BUDGET = _shared_body_budget
except ImportError:
    MIB = 1024**2
    DOCUMENT_IMPORT_BYTES = 50 * MIB
    AUDIO_IMPORT_BYTES = 256 * MIB
    PROJECT_ARCHIVE_BYTES = 150 * MIB
    GANTT_IMPORT_BYTES = 8 * MIB
    GANTT_MULTIPART_BODY_BYTES = GANTT_IMPORT_BYTES + MIB
    CALENDAR_IMPORT_BYTES = MIB
    CALENDAR_MULTIPART_BODY_BYTES = CALENDAR_IMPORT_BYTES + MIB
    NOTE_ATTACHMENT_BYTES = 25 * MIB
    NOTE_ATTACHMENT_BODY_BYTES = NOTE_ATTACHMENT_BYTES + MIB
    NOTE_PASTE_COMMAND_BYTES = 2_100_001
    NOTE_PASTE_MULTIPART_BODY_BYTES = NOTE_ATTACHMENT_BYTES + NOTE_PASTE_COMMAND_BYTES + 8 * 1024
    NOTE_IMPORT_PREVIEW_BODY_BYTES = DOCUMENT_IMPORT_BYTES + 4 * MIB
    RECORDING_CONTROL_BODY_BYTES = 1024
    MEETING_CONTROL_BODY_BYTES = 1024
    PROJECT_IMPORT_BODY_BYTES = (PROJECT_ARCHIVE_BYTES * 4 + 2) // 3 + 20 * MIB
    UPLOAD_BUSY = "Le serveur traite déjà des imports. Réessayez dans quelques instants."

    def _BODY_BUDGET(path):
        path = path.rstrip('/')
        if path.endswith('/import-json'):
            return PROJECT_IMPORT_BODY_BYTES
        if path.startswith('/api/v1/projects/') and path.endswith(
                ('/gantt/imports/preview', '/gantt/imports/format/preview')):
            return GANTT_MULTIPART_BODY_BYTES
        if (path == '/api/v1/workspace/sources/calendar/preview'
                or re.fullmatch(r'/api/v1/meeting-sessions/[^/]+/calendar-context', path)):
            return CALENDAR_MULTIPART_BODY_BYTES
        if re.fullmatch(r'/api/v1/projects/[^/]+/notes/imports/preview', path):
            return NOTE_IMPORT_PREVIEW_BODY_BYTES
        if (re.fullmatch(r'/api/v1/projects/[^/]+/notes(?:/[^/]+)?/paste-image', path)
                or re.fullmatch(r'/api/v1/notes/personal(?:/[^/]+)?/paste-image', path)):
            return NOTE_PASTE_MULTIPART_BODY_BYTES
        if re.fullmatch(r'/api/v1/projects/[^/]+/notes/[^/]+/attachments', path):
            return NOTE_ATTACHMENT_BODY_BYTES
        if re.fullmatch(r'/api/v1/projects/[^/]+/recordings/[^/]+/(?:cancel|transcribe|synthesize)', path):
            return RECORDING_CONTROL_BODY_BYTES
        if re.fullmatch(
            r'/api/v1/meeting-sessions/[^/]+/(?:resume|pause|finalize|cancel|'
            r'browser-capture/(?:reserve|release)|transcription/(?:retry|batch(?:/cancel)?))',
            path,
        ):
            return MEETING_CONTROL_BODY_BYTES
        audio = '/recordings' in path or ('/meeting-sessions/' in path and '/chunks/' in path)
        return (AUDIO_IMPORT_BYTES if audio else DOCUMENT_IMPORT_BYTES) + 16 * MIB

    class AgentUploadSlots:
        """Hold admission for the full import, including parsing and persistence."""

        def __init__(self):
            self._archive = BoundedSemaphore(1)
            self._sources = BoundedSemaphore(2)

        def for_request(self, method, path):
            if method != 'POST':
                return None
            path = path.rstrip('/')
            if path == '/api/v1/projects/import-json':
                return self._archive
            if path in {'/v1/sources', '/v1/sources/upload-eml',
                        '/v1/sources/upload-eml-bulk', '/v1/sources/upload-audio'}:
                return self._sources
            if path.startswith('/v1/projects/') and path.endswith('/import-eml'):
                return self._sources
            return None


def body_budget(path):
    """Keep the public Agent transport budget and the shared one aligned."""
    budget = _BODY_BUDGET(path)
    if path.startswith('/internal/kiara/projects/') and path.endswith('/context'):
        return 10 * MIB  # Same transport budget as the incoming chat request.
    return budget


INFERENCE_WAIT_SECONDS = 15 * 60
INFERENCE_MAX_WAITERS = 256
GENERATION_SECONDS = 10 * 60
TRANSCRIPTION_SECONDS = 15 * 60
MODEL_LOAD_SECONDS = 10 * 60
BACKLOG_CHUNKS = 1440
BACKLOG_AUDIO_MS = 2 * 60 * 60 * 1000
