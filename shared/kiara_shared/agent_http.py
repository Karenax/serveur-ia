"""HTTP contract shared by the Agent service, gateway and desktop relay."""

PROJECT_PROGRESS_MAX_BYTES = 128 * 1024
PROJECT_PROGRESS_REPLY_BYTES = 64 * 1024
PROJECT_PROGRESS_EXTRACTION_TOKENS = 1024

AGENT_RESPONSE_HEADERS = (
    'Content-Type', 'Content-Length', 'Content-Disposition', 'Cache-Control',
    'X-Content-Type-Options', 'Content-Security-Policy', 'Accept-Ranges',
    'Content-Range', 'ETag', 'Last-Modified',
    'X-Agent-Source-Sha256', 'X-Agent-Values-Sha256', 'X-Agent-Link-Sha256',
    'X-Agent-Network-Published',
)
