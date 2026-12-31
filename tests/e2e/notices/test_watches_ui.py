"""A topic watch is opt-in, reaches standby notices and can be stopped from the menu."""

import pytest

from app.features.notices import routes as notices_routes
from app.features.notices.watches import Watches
from tests.support.chat_page import click, idle_driver, local_chat, open_home, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser


def test_a_student_can_watch_a_topic_and_read_a_match_in_the_other_language(chrome, tmp_path, monkeypatch):
	standby = [notice(1, 'Exchange')]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'standby': standby, 'checking': False})
	add = Watches.add

	def matched(self, owner, topic):
		add(self, owner, topic)
		with self.db:
			self.db.execute(
				"UPDATE notice_watches SET status = 'ready', reviewed = ? WHERE owner = ?",
				('{"www.notice_uni:1":{"version":"a","match":true,"unread":true}}', owner),
			)

	monkeypatch.setattr(Watches, 'add', matched)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		click(tab, '#tasks-disclosure summary')
		assert tab.js("document.querySelector('#watch-count').hidden")
		tab.js("document.querySelector('#watch-topic').value = 'Study overseas <img>'; true")
		click(tab, '#watch-start')
		wait_for(tab, "document.querySelector('#watch-count').textContent === 'New 1'")
		assert tab.js("!document.querySelector('.watch-row img')")
		assert tab.js("document.querySelector('.watch-row a').href") == standby[0]['url']
		click(tab, '.watch-save')
		wait_for(tab, "!!document.querySelector('#saved-list .notice-save[aria-pressed=true]')")
		click(tab, '[data-lang=ko]')
		wait_for(tab, "document.querySelector('.watch-row a').textContent.includes('Exchange (ko)')")
		click(tab, '.watch-read')
		wait_for(tab, "document.querySelector('#watch-count').hidden")
		tab.goto(base)
		wait_for(tab, "!!document.querySelector('.watch-row') && !document.querySelector('.watch-read')")
		click(tab, '.watch-stop')
		wait_for(tab, "!document.querySelector('.watch-row')")
		assert tab.js("document.querySelector('#saved-list .notice-link').textContent.includes('Exchange')")
