"""The actions under a finished answer: Copy puts readable text on the clipboard, Research again asks the latest question once more."""

import asyncio
import json
import threading

import pytest

from app import main
from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, local_chat, submit, tap, wait_for

pytestmark = pytest.mark.browser

ANSWER = '\n'.join(
	[
		'## Shuttle fares',
		'- **Fare**: 1,000 won *per ride*',
		'- Details: [the notice](https://www.bufs.ac.kr/notice/7)',
		'',
		'Source: https://www.bufs.ac.kr/notice/7',
	]
)
COPIED = '\n'.join(
	[
		'Shuttle fares',
		'• Fare: 1,000 won per ride',
		'• Details: the notice',
		'',
		'Source: https://www.bufs.ac.kr/notice/7',
		'',
		'Links',
		'• the notice: https://www.bufs.ac.kr/notice/7',
	]
)

COPY = '.answer-copy'
AGAIN = '.answer-again'
OPEN_AGAIN = '.answer-again:not([hidden])'
WATCH_ERRORS = """window.pageErrors = [];
['error', 'unhandledrejection'].forEach((kind) => window.addEventListener(kind, (event) => {
	const message = String(event.message ?? event.reason);
	// A view transition that a newer one replaces rejects its `ready` promise. The page already lives with that.
	if (!message.includes('Transition was skipped')) window.pageErrors.push(message);
}));
true"""
visible = "(el) => !!el && !el.hidden && getComputedStyle(el).display !== 'none'"


def shown(selector):
	"""Which of the elements matching the selector are drawn, turn by turn."""
	return f'[...document.querySelectorAll({json.dumps(selector)})].map({visible})'


def settled(tab):
	"""A finished card with its arrival played out, so its buttons can be tapped."""
	wait_for(
		tab, "document.querySelectorAll('.answer .answer-actions').length > 0 && !document.querySelector('.answer[aria-busy]')"
	)


def test_copy_puts_the_answer_on_the_clipboard_as_plain_text(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})

	async def driver(question, steps, emit):
		return {'type': 'done', 'answer': ANSWER}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.send(
			'Browser.grantPermissions', permissions=['clipboardReadWrite', 'clipboardSanitizedWrite'], origin=base.rstrip('/')
		)
		tab.send('Emulation.setFocusEmulationEnabled', enabled=True)
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js(WATCH_ERRORS)
		tab.js("document.querySelector('[data-lang=en]').click()")
		submit(tab, 'Shuttle fares?')
		settled(tab)

		assert tab.js(shown(COPY)) == [True]
		assert tab.js(shown(AGAIN)) == [True]
		assert tab.js(f"document.querySelector('{COPY}').getAttribute('aria-label')") == 'Copy answer'
		assert tab.js(f"document.querySelector('{AGAIN}').innerText") == 'Research again'
		assert tab.js(f"document.querySelector('{COPY}').dataset.state") == 'idle'

		tap(tab, COPY)
		wait_for(tab, f"document.querySelector('{COPY}').dataset.state === 'copied'")
		assert tab.js(f"document.querySelector('{COPY}').getAttribute('aria-label')") == 'Copied'
		assert tab.js(f"document.querySelector('{COPY} use').getAttribute('href')") == '#i-check'
		assert tab.js(f"getComputedStyle(document.querySelector('{COPY}'), '::before').content") == '"Copied"'
		assert tab.js(f"document.querySelector('{COPY}').parentElement.querySelector('[role=status]').textContent") == 'Copied'
		text = tab.js('navigator.clipboard.readText()').replace('\r\n', '\n')
		assert text == COPIED
		assert '**' not in text and '](' not in text and text.count('https://www.bufs.ac.kr/notice/7') == 2

		wait_for(tab, f"document.querySelector('{COPY}').dataset.state === 'idle'")
		assert tab.js(f"document.querySelector('{COPY}').getAttribute('aria-label')") == 'Copy answer'
		assert tab.js(f"document.querySelector('{COPY} use').getAttribute('href')") == '#i-copy'

		# A page that is not secure has no clipboard API; a selected hidden field copies instead and focus stays on the button.
		tab.js("Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true}); true")
		tap(tab, COPY)
		wait_for(tab, f"document.querySelector('{COPY}').dataset.state === 'copied'")
		assert tab.js(
			"document.activeElement.classList.contains('answer-copy') && !document.querySelector('textarea.visually-hidden')"
		)
		tab.js('delete navigator.clipboard; true')
		assert tab.js('navigator.clipboard.readText()').replace('\r\n', '\n') == COPIED
		wait_for(tab, f"document.querySelector('{COPY}').dataset.state === 'idle'")

		tab.js(
			"navigator.clipboard.writeText = () => Promise.reject(new DOMException('blocked', 'NotAllowedError'));"
			' document.execCommand = () => false; true'
		)
		tap(tab, COPY)
		wait_for(tab, f"document.querySelector('{COPY}').dataset.state === 'failed'")
		assert tab.js(f"document.querySelector('{COPY}').getAttribute('aria-label')") == 'Couldn’t copy'
		assert tab.js(f"getComputedStyle(document.querySelector('{COPY}'), '::before').content") == '"Couldn’t copy"'
		wait_for(tab, f"document.querySelector('{COPY}').dataset.state === 'idle'")

		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"document.querySelector('{COPY}').getAttribute('aria-label') === '답변 복사'")
		assert tab.js(f"document.querySelector('{AGAIN}').innerText") == '다시 찾아보기'
		assert tab.js('window.pageErrors') == []
		tab.send('Emulation.setFocusEmulationEnabled', enabled=False)


def test_research_again_asks_the_latest_question_with_its_notices_and_leaves_older_answers_alone(chrome, tmp_path, monkeypatch):
	first = {
		'key': 'www.notice_uni:7',
		'url': 'https://www.bufs.ac.kr/notice/7',
		'board': {'ko': '학사공지', 'en': 'Academic'},
		'title': {'ko': '장학금 신청 안내', 'en': 'Scholarship applications'},
		'posted': '2026-12-10',
		'deadline': None,
	}
	second = {
		'key': 'www.notice_uni:9',
		'url': 'https://www.bufs.ac.kr/notice/9',
		'board': {'ko': '학생지원', 'en': 'Student support'},
		'title': {'ko': '기숙사 입사 신청', 'en': 'Dormitory applications'},
		'posted': '2026-12-12',
		'deadline': None,
	}
	listed = {notice['key']: notice for notice in (first, second)}
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': list(listed.values()), 'checking': False})

	async def background(key):
		notice = listed.get(key)
		return notice and {
			'key': key,
			'title': notice['title']['ko'],
			'title_en': notice['title']['en'],
			'url': notice['url'],
			'board': notice['board']['ko'],
			'board_en': notice['board']['en'],
			'posted': notice['posted'],
			'deadline': None,
			'text': f'{notice["title"]["en"]} details.',
			'files': ['form.hwp'],
		}

	monkeypatch.setattr(main, 'notice_background', background)
	received = []
	gate = threading.Event()

	async def driver(question, steps, emit):
		received.append(question)
		if len(received) == 2:
			await asyncio.to_thread(gate.wait, 15)
		return {'type': 'done', 'answer': f'Answer {len(received)}.'}

	tab, _ = chrome
	one, two = first['key'], second['key']
	captions = "[...document.querySelectorAll('.turn')].map((turn) => [...turn.querySelectorAll('.turn-notice')].map((link) => link.textContent))"
	asked_again = "[...document.querySelectorAll('.turn')].map((turn) => turn.querySelector('.turn-again')?.textContent ?? null)"
	bubbles = "[...document.querySelectorAll('.student')].map((bubble) => bubble.textContent)"
	notices = ['Student support · Dormitory applications', 'Academic · Scholarship applications']

	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js(WATCH_ERRORS)
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(tab, "document.querySelectorAll('.notice-ask').length === 2")
		tab.js(f'document.querySelector(\'.notice-ask[data-notice-key="{two}"]\').click()')
		tab.js(f'document.querySelector(\'.notice-ask[data-notice-key="{one}"]\').click()')
		wait_for(tab, "document.querySelectorAll('#ask-notices .ask-notice').length === 2")
		submit(tab, 'Am I eligible?')
		answers(tab, 1)
		assert tab.js(shown(COPY)) == [True]
		assert tab.js(shown(AGAIN)) == [True]
		assert tab.js(asked_again) == [None]
		assert [notice['key'] for notice in received[0].notices] == [two, one]
		assert received[0].retry is False

		first_thread = tab.js('location.pathname')
		submit_draft = "const input = document.querySelector('#ask-text'); input.value = 'half a thought'; input.dispatchEvent(new Event('input', {bubbles: true}));"
		tab.js(f'(() => {{ {submit_draft} }})()')
		tap(tab, OPEN_AGAIN)
		wait_for(tab, "document.querySelectorAll('.turn-again').length === 1 && !!document.querySelector('#wait:not([hidden])')")
		wait_for(tab, f"location.pathname !== '{first_thread}'")  # the question stands there before the server has answered
		assert tab.js(bubbles) == ['Am I eligible?', 'Am I eligible?']
		assert tab.js(asked_again) == [None, 'Asked again']
		assert tab.js(captions) == [notices, notices]
		assert tab.js('location.pathname') not in (first_thread, '/') and tab.js('location.pathname').startswith('/t/')
		assert tab.js("document.querySelector('#ask-text').value") == 'half a thought', 'the draft being typed stays'
		assert tab.js(shown('.answer .answer-again')) == [False], (
			'the older answer cannot be researched again while the newer one runs'
		)
		assert tab.js(shown('.answer-copy')) == [True]
		assert tab.js("document.querySelectorAll('.turn:last-child .answer-actions').length") == 0, (
			'a running turn has no actions'
		)
		gate.set()
		answers(tab, 2)

		assert [(question.text, question.retry, [n['key'] for n in question.notices]) for question in received] == [
			('Am I eligible?', False, [two, one]),
			('Am I eligible?', True, [two, one]),
		]
		assert tab.js(shown(AGAIN)) == [False, True], 'only the newest answer can be researched again'
		assert tab.js(shown(COPY)) == [True, True], 'every answer can be copied'
		assert tab.js(asked_again) == [None, 'Asked again']
		assert tab.js(captions) == [notices, notices]
		assert tab.js("document.querySelector('#ask-text').value") == 'half a thought'

		tab.js(f"document.querySelectorAll('{AGAIN}')[1].focus()")
		for kind in ('keyDown', 'keyUp'):
			tab.send(
				'Input.dispatchKeyEvent',
				type=kind,
				key='Enter',
				code='Enter',
				windowsVirtualKeyCode=13,
				text='\r' if kind == 'keyDown' else '',
			)
		answers(tab, 3)
		assert [question.retry for question in received] == [False, True, True]
		assert received[2].text == 'Am I eligible?'
		assert tab.js(shown(AGAIN)) == [False, False, True]
		assert tab.js(asked_again) == [None, 'Asked again', 'Asked again']

		assert tab.js('window.pageErrors') == []

		thread = tab.js('location.href')
		tab.goto(base)
		tab.goto(thread, "document.querySelectorAll('.feed > .answer').length === 3")
		assert tab.js(asked_again) == [None, 'Asked again', 'Asked again']
		assert tab.js(captions) == [notices, notices, notices]
		assert tab.js(shown(AGAIN)) == [False, False, True]
		assert tab.js(shown(COPY)) == [True, True, True]
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, "document.querySelector('.turn-again')?.textContent === '다시 찾아본 질문'")
		assert len(received) == 3, 'nothing ran again by itself'


def test_a_lost_acknowledgement_never_runs_the_same_research_twice(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	received = []

	async def driver(question, steps, emit):
		received.append((question.text, question.retry))
		return {'type': 'done', 'answer': f'Answer {len(received)}.'}

	tab, _ = chrome
	watch_posts = """(() => {
		const real = window.fetch;
		window.posts = [];
		window.losing = false;
		window.fetch = async (url, options) => {
			const response = await real(url, options);
			if (options?.method === 'POST' && String(url) === '/api/messages') {
				window.posts.push(JSON.parse(options.body));
				if (window.losing) {
					window.losing = false;
					throw new TypeError('the acknowledgement never arrived');
				}
			}
			return response;
		};
		return true;
	})()"""
	lose_next_answer = 'window.losing = true'
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js("document.querySelector('[data-lang=en]').click()")
		submit(tab, 'Library hours?')
		answers(tab, 1)

		tab.js(watch_posts)
		tab.js(lose_next_answer)
		tap(tab, OPEN_AGAIN)
		wait_for(tab, "document.querySelector('#message-status')?.innerText.includes('wasn’t confirmed')")
		assert tab.js(shown(AGAIN)) == [True], 'the button is back for another try'
		assert tab.js('document.querySelectorAll(".turn").length') == 1
		saved = tab.js("JSON.parse(sessionStorage.getItem('playground.send.' + location.pathname))")
		assert 'retry_of' in saved and 'task' not in saved and 'notice_keys' not in saved
		assert saved['retry_of'] == saved['parent_id']

		tap(tab, OPEN_AGAIN)
		answers(tab, 2)
		posts = tab.js('window.posts')
		assert [post['retry_of'] for post in posts] == [saved['retry_of']] * 2
		assert posts[0]['message_id'] == posts[1]['message_id'], 'the retry reuses the message it already sent'
		assert received == [('Library hours?', False), ('Library hours?', True)], 'one run, not two'
		assert tab.js("Object.keys(sessionStorage).filter((key) => key.startsWith('playground.send.')).length") == 0

		tab.js(lose_next_answer)
		tap(tab, OPEN_AGAIN)
		wait_for(tab, "document.querySelector('#message-status')?.innerText.includes('wasn’t confirmed')")
		before = tab.js('location.href')
		tab.send('Page.reload')
		wait_for(
			tab, "document.querySelectorAll('.feed > .answer').length === 3 && !document.querySelector('#wait:not([hidden])')"
		)
		assert tab.js('location.href') != before, 'a reload follows the retry the server already holds'
		assert tab.js("document.querySelectorAll('.turn-again').length") == 2
		assert received == [('Library hours?', False), ('Library hours?', True), ('Library hours?', True)]


def test_a_stopped_answer_can_be_researched_again_but_has_nothing_to_copy(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	received = []
	started = threading.Event()

	async def driver(question, steps, emit):
		received.append((question.text, question.retry))
		started.set()
		await asyncio.Event().wait()

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js("document.querySelector('[data-lang=en]').click()")
		submit(tab, 'Dorm curfew?')
		wait_for(tab, "!!document.querySelector('#stop') && !document.querySelector('#wait').hidden")
		assert tab.js("document.querySelectorAll('.answer-actions').length") == 0
		# Stop appears as soon as the student sends the question. The server may still be waiting for it.
		assert started.wait(timeout=10)
		tab.js("document.querySelector('#stop').click()")
		# The card plays in, so its buttons wait their turn before they are drawn.
		wait_for(tab, "!!document.querySelector('.answer .run-note') && !document.querySelector('.answer [data-pending]')")
		assert tab.js(shown(COPY)) == [False]
		assert tab.js(shown(AGAIN)) == [True]
		started.clear()
		tap(tab, OPEN_AGAIN)
		wait_for(tab, "document.querySelectorAll('.turn').length === 2 && !!document.querySelector('#stop')")
		assert started.wait(timeout=10)
		assert received == [('Dorm curfew?', False), ('Dorm curfew?', True)]
		assert tab.js(shown('.answer-again')) == [False]
		tab.js("document.querySelector('#stop').click()")
		wait_for(
			tab,
			"document.querySelectorAll('.answer .run-note').length === 2 && !document.querySelector('.answer [data-pending]')",
		)
		assert tab.js(shown(AGAIN)) == [False, True]
