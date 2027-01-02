"""Made-up notices and the notice panel."""

from datetime import date, datetime
from datetime import time as clock_time

from app.features.notices import _state
from app.features.notices._state import KST, Digest, Pick, Post, State

from .chat_page import wait_for


def freeze(tab, day, hour, minute=0):
	"""The page's clock stands at this moment in Korea, and the page is looked at again."""
	stamp = int(datetime.combine(day, clock_time(hour, minute), _state.KST).timestamp() * 1000)
	tab.js(f"""(() => {{
		window.Real ??= Date;
		window.Date = class extends Real {{ constructor(...given) {{ given.length ? super(...given) : super({stamp}); }} }};
		document.dispatchEvent(new Event('visibilitychange'));
	}})()""")


def notice(number, title, board='Academic', posted='2026-12-10', deadline=None):
	return {
		'key': f'www.notice_uni:{number}',
		'url': f'https://www.bufs.ac.kr/notice/{number}',
		'board': {'ko': board, 'en': board},
		'title': {'ko': f'{title} (ko)', 'en': title},
		'posted': posted,
		'deadline': deadline,
	}


def open_panel(tab, base, cards):
	"""Loads the page in English and waits until the top list is drawn and its cards have finished arriving."""
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, f"document.querySelectorAll('#notice-list > li').length === {cards}")
	wait_for(
		tab,
		"document.documentElement.lang === 'en' && document.querySelector('#notice-list .notice-ask-label').textContent === 'Ask about this'",
	)
	wait_for(tab, "document.getAnimations().every((a) => a.animationName !== 'arrive')")


NOW = datetime(2026, 12, 22, 12, tzinfo=KST)


def pick(n, audience, *, title=None, deadline=None):
	return Pick(
		post=Post(key=f'fake.a:{n}', board='fake.a', native_id=str(n), title=title or f'공지 {n}', posted=date(2026, 12, 20)),
		digest=Digest(for_students=True, importance=5, audience=audience, title_en=f'Notice {n}', deadline=deadline),
		fingerprint='f',
		seen_at=NOW,
		placed=True,
	)


def keep(home, *picks):
	"""These are the notices that the service has saved, and nothing else."""
	home.mkdir(parents=True, exist_ok=True)
	(home / 'state.json').write_text(State(lineup=list(picks)).model_dump_json(), encoding='utf-8')
