"""What a question leaves in the log of the server."""

import io
import logging

from app.research import run


def test_the_log_gets_the_problems_of_the_browser_agent_and_never_its_task(monkeypatch):
	written = io.StringIO()
	(handler,) = [handler for handler in logging.getLogger('browser_use').handlers if not isinstance(handler, run.StepHandler)]
	monkeypatch.setattr(handler, 'stream', written)
	log = logging.getLogger('browser_use.agent.service')
	log.info('Task: 진단서로 휴학할 수 있는지 확인')
	log.warning('Chrome did not exit')
	assert written.getvalue().split() == ['WARNING', '[browser_use.agent.service]', 'Chrome', 'did', 'not', 'exit']
