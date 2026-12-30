"""Verify no manual DeepSeek checkbox appears on the home composer when DeepSeek is configured."""

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, local_chat, submit, wait_for


@pytest.mark.browser
def test_deepseek_routing_adds_no_checkbox_to_the_composer(chrome, tmp_path, monkeypatch):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'local-test')
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	calls = []

	async def driver(question, steps, emit):
		calls.append(question.text)
		return {'type': 'done', 'answer': 'The bus leaves at ten.'}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, "!!document.querySelector('#ask-text')")
		assert not tab.js("document.documentElement.hasAttribute('data-deepseek')")
		assert not tab.js("!!document.querySelector('.public-choice')")
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(tab, "!!document.querySelector('button[data-example]')")
		tab.js("document.querySelector('button[data-example]').click()")
		assert tab.js("document.querySelector('#ask-text').value.trim().length > 0")
		submit(tab, 'Shuttle hours?')
		answers(tab, 1)
		submit(tab, 'And on weekends?')
		answers(tab, 2)
		assert calls == ['Shuttle hours?', 'And on weekends?']
