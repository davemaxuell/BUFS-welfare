"""Exercise the public option against a local chat with an offline driver."""

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, local_chat, submit, tap, wait_for


@pytest.mark.browser
def test_only_an_unedited_example_or_a_deliberate_choice_uses_the_public_route(chrome, tmp_path, monkeypatch):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'local-test')
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	calls = []

	async def driver(question, steps, emit):
		calls.append(question.public_only)
		return {'type': 'done', 'answer': 'The bus leaves at ten.'}

	tab, _ = chrome
	checked = "document.querySelector('.public-choice input').checked"
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, "!!document.querySelector('.public-choice input')")
		assert not tab.js(checked)
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(tab, "!!document.querySelector('button[data-example]')")
		tab.js("document.querySelector('button[data-example]').click()")
		assert tab.js(checked)
		tab.js("document.querySelector('#ask-text').dispatchEvent(new Event('input', {bubbles:true}))")
		assert not tab.js(checked)
		tap(tab, '.public-choice input')
		submit(tab, 'Shuttle hours?')
		answers(tab, 1)
		assert tab.js("document.querySelector('.public-choice').hidden")
		submit(tab, 'And on weekends?')
		answers(tab, 2)
		assert calls == [True, False]
