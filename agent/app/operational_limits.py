"""Shared operating capacity for long meetings and local inference."""
from kiara_shared.agent_http import AUDIO_IMPORT_BYTES, DOCUMENT_IMPORT_BYTES, MIB

from app.capture_limits import CAPTURE_BYTES, CAPTURE_DURATION_MS

INFERENCE_WAIT_SECONDS = 15 * 60
INFERENCE_MAX_WAITERS = 256
GENERATION_SECONDS = 10 * 60
TRANSCRIPTION_SECONDS = 15 * 60
MODEL_LOAD_SECONDS = 10 * 60
BACKLOG_CHUNKS = 1440
BACKLOG_AUDIO_MS = 2 * 60 * 60 * 1000
