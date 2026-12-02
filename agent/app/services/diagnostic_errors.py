"""Correlate a user-facing error with a credential-free server diagnostic."""

import logging
from uuid import uuid4


logger = logging.getLogger(__name__)


def diagnostic_message(action: str, error: Exception, message: str) -> str:
    reference = uuid4().hex[:12]
    logger.warning("%s [%s] (%s)", action, reference, type(error).__name__)
    return f"{message} Référence {reference}."
