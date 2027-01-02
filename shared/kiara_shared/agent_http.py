"""HTTP contract and import budgets shared by the Agent service, gateway and desktop relay."""

import re
from threading import BoundedSemaphore


MIB = 1024**2
DOCUMENT_IMPORT_BYTES = 50 * MIB
AUDIO_IMPORT_BYTES = 256 * MIB
PROJECT_ARCHIVE_BYTES = 150 * MIB
PORTFOLIO_IMPORT_PATH = '/api/v1/projects/import-json'
GANTT_IMPORT_BYTES = 8 * MIB
GANTT_MULTIPART_BODY_BYTES = GANTT_IMPORT_BYTES + MIB
CALENDAR_IMPORT_BYTES = MIB
CALENDAR_MULTIPART_BODY_BYTES = CALENDAR_IMPORT_BYTES + MIB
NOTE_ATTACHMENT_BYTES = 25 * MIB
NOTE_ATTACHMENT_BODY_BYTES = NOTE_ATTACHMENT_BYTES + MIB
NOTE_PASTE_COMMAND_BYTES = 2_100_001
# Two multipart parts, including their boundaries, headers and filename parameters.
NOTE_PASTE_MULTIPART_BODY_BYTES = NOTE_ATTACHMENT_BYTES + NOTE_PASTE_COMMAND_BYTES + 8 * 1024
# The preview accepts a 50 MiB selection and bounded multipart metadata.
NOTE_IMPORT_PREVIEW_BODY_BYTES = DOCUMENT_IMPORT_BYTES + 4 * MIB
RECORDING_CONTROL_BODY_BYTES = 1024
MEETING_CONTROL_BODY_BYTES = 1024
# Embedded files at the archive cap take 200 MiB in base64. Reserve 20 MiB for JSON metadata.
PROJECT_IMPORT_BODY_BYTES = (PROJECT_ARCHIVE_BYTES * 4 + 2) // 3 + 20 * MIB
UPLOAD_BUSY = "Le serveur traite déjà des imports. Réessayez dans quelques instants."


def body_budget(path):
    path = path.rstrip('/')
    if path == PORTFOLIO_IMPORT_PATH:
        return PROJECT_IMPORT_BODY_BYTES
    if path.startswith('/api/v1/projects/') and path.endswith(('/gantt/imports/preview', '/gantt/imports/format/preview')):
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
        if path == PORTFOLIO_IMPORT_PATH:
            return self._archive
        if path in {'/v1/sources', '/v1/sources/upload-eml',
                    '/v1/sources/upload-eml-bulk', '/v1/sources/upload-audio'}:
            return self._sources
        if path.startswith('/v1/projects/') and path.endswith('/import-eml'):
            return self._sources
        return None


PROJECT_PROGRESS_MAX_BYTES = 128 * 1024
# Successful extraction replies are read in full. Only HTTP error bodies are bounded.
PROJECT_PROGRESS_ERROR_BYTES = 64 * 1024
# Compatibilité uniquement (lanceur serveur 4.0.80-sans-hermes embarqué dans 4.0.81) :
# ne pas réintroduire de plafonds dans le nouveau code.
PROJECT_PROGRESS_REPLY_BYTES = 64 * 1024
PROJECT_PROGRESS_EXTRACTION_TOKENS = 1024

AGENT_RESPONSE_HEADERS = (
    'Content-Type', 'Content-Length', 'Content-Disposition', 'Cache-Control',
    'X-Content-Type-Options', 'Content-Security-Policy', 'Accept-Ranges',
    'Content-Range', 'ETag', 'Last-Modified',
    'X-Agent-Source-Sha256', 'X-Agent-Values-Sha256', 'X-Agent-Link-Sha256',
    'X-Agent-Network-Published',
)
