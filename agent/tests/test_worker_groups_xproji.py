import asyncio
from unittest.mock import Mock

import pytest
from app.main import workspace_workers
from backend.app.services import xproji, xproji_schedule


@pytest.mark.parametrize(('master', 'groups', 'count'), [
    ('0', '["xproji"]', 0), ('1', '[]', 0), ('1', '["xproji"]', 1)])
def test_xproji_respects_start_and_stop(monkeypatch, master, groups, count):
    monkeypatch.setenv('AGENT_START_WORKERS', master)
    monkeypatch.setenv('AGENT_WORKER_GROUPS', groups)
    monkeypatch.setattr(xproji, 'worker_enabled', lambda: True)
    start, stop, mail = Mock(), Mock(), Mock()
    monkeypatch.setattr(xproji_schedule, 'start_worker', start)
    monkeypatch.setattr(xproji_schedule, 'stop_worker', stop)
    async def exercise():
        async with workspace_workers(mail, mail):
            assert start.call_count == count
            stop.assert_not_called()
    asyncio.run(exercise())
    assert stop.call_count == count
    mail.assert_not_called()
