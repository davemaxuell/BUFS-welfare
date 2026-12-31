"""Students can edit a suggestion, type their own reply or skip the question."""

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, click, local_chat, open_home, submit, wait_for

pytestmark = pytest.mark.browser


@pytest.mark.parametrize('skip', [True, False])
def test_a_clarification_survives_reload_and_can_be_skipped_or_answered(chrome, tmp_path, monkeypatch, skip):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	requests = []

	async def driver(question, max_steps, emit):
		requests.append(question)
		if len(requests) > 1:
			return {'type': 'done', 'answer': 'Shuttle details.'}
		return {
			'type': 'done',
			'status': 'completed',
			'completion': 'clarify',
			'success': False,
			'answer': 'Which route?',
			'clarification': {'choices': ['Campus', 'Station']},
		}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		open_home(tab, base)
		submit(tab, 'Shuttle?')
		answers(tab, 1)
		tab.goto(tab.js('location.href'))
		wait_for(tab, "document.querySelector('.clarify-choices button')?.textContent === 'Campus'")
		if skip:
			assert tab.js("document.querySelector('.answer-again').innerText") == 'Search without this detail'
			click(tab, '.answer-again')
		else:
			click(tab, '.clarify-choices button')
			assert tab.js("document.querySelector('#ask-text').value") == 'Campus' and len(requests) == 1
			tab.js("document.querySelector('#ask-text').value = 'Campus today'")
			click(tab, '.clarify-choices button:last-of-type')
			assert tab.js("document.querySelector('#ask-text').value") == 'Campus today'
			submit(tab, 'Campus today')
		answers(tab, 2)
		assert tab.js("document.querySelector('.clarify-choices').hidden")
		assert requests[-1].after_clarification and requests[-1].retry == skip
		assert requests[-1].text == ('Shuttle?' if skip else 'Campus today')
