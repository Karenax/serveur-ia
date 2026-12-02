"""Run the EG2 connectivity probe from the Brain and ERP facades."""
from starlette.concurrency import run_in_threadpool

from ..db import SessionLocal
from .diagnostic_errors import diagnostic_message
from .memory_factory import resolve_engine
from .project_access import authorize


def _probe_adapter():
    if resolve_engine(SessionLocal) == "fake":
        return None
    from .eg2_memory import EG2MemoryAdapter

    return EG2MemoryAdapter(SessionLocal)


async def probe_memory():
    authorize("POST", "/v1/settings/memory/test")
    try:
        adapter = await run_in_threadpool(_probe_adapter)
        if adapter is None:
            return {"status": "skipped", "reason": "Adaptateur SQL réservé aux tests isolés"}
        return await adapter.probe()
    except Exception as exc:
        message = diagnostic_message("Test de la recherche", exc,
                                     "Test de la recherche impossible. Vérifiez le service de recherche et réessayez.")
        return {"status": "failed", "error": message}
