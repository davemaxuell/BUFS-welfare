"""Exercise the real chat API, storage and browser together. Only the research driver is scripted."""

import asyncio
import base64
import json
import os
import socket
import threading
import time
from contextlib import contextmanager

import pytest
import uvicorn
from pydantic_ai.usage import RequestUsage

import server
import test_web_tools
from evidence import CheckAssessment
from goals import Goal
from research_memory import Note, ResearchMemory, SearchAttempt, SourceRead
from research_progress import UNCONFIRMED, ResearchAnswer
from resources import RunLimits, RunMeter

chrome = test_web_tools.chrome


@contextmanager
def local_chat(database, driver, **options):
	app = server.build_app(database=database, driver=driver, scope_check=False, **options)
	app.state.keepers = ()
	with serve_app(app) as base:
		yield base


@contextmanager
def serve_app(app):
	with socket.socket() as sock:
		sock.bind(('127.0.0.1', 0))
		sock.listen()
		instance = uvicorn.Server(uvicorn.Config(app, log_level='error', log_config=None))
		thread = threading.Thread(target=instance.run, kwargs={'sockets': [sock]}, daemon=True)
		thread.start()
		try:
			yield f'http://127.0.0.1:{sock.getsockname()[1]}/'
		finally:
			instance.should_exit = True
			thread.join(10)


def submit(tab, text):
	tab.js(f"""(() => {{
		const input = document.querySelector('#ask-text');
		input.value = {json.dumps(text)};
		input.dispatchEvent(new Event('input', {{bubbles: true}}));
		document.querySelector('#ask').requestSubmit();
	}})()""")


def wait_for(tab, condition):
	deadline = time.monotonic() + 10
	while not tab.js(condition):
		assert time.monotonic() < deadline, (condition, tab.js('document.body.innerText.slice(-500)'))
		time.sleep(0.05)


def process_hidden(tab, selector):
	"""Whether the page has such elements and none of them is drawn."""
	return tab.js(f"""(() => {{
		const found = [...document.querySelectorAll({json.dumps(selector)})];
		return found.length > 0 && found.every(el => getComputedStyle(el).display === 'none');
	}})()""")


def test_live_cost_is_developer_only_and_queue_rejection_keeps_the_draft(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	calls = []

	async def driver(question, steps, emit):
		calls.append(question.text)
		meter = RunMeter(RunLimits(max_tokens=10000, max_usd=0.5), steps, emit)
		meter.stages['goal'].update(input=100, cache_read=5, output=30, requests=1)
		meter.pending = 1
		meter.emit()
		await asyncio.Event().wait()

	with local_chat(tmp_path / 'queue.db', driver, workers=1, queue_size=1) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=390, height=780, deviceScaleFactor=1, mobile=False)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js("document.querySelector('[data-lang=en]').click()")
			submit(tab, 'Original')
			wait_for(tab, "location.pathname.startsWith('/t/') && !document.querySelector('#wait').hidden")
			first = tab.js('location.href')
			assert '$' not in tab.js("document.querySelector('#wait').innerText")
			tab.js("document.querySelector('#developer-switch').click()")
			usage = "document.querySelector('#work-detail').innerText.includes('130/10,000 tokens')"
			wait_for(tab, usage)
			assert '$0.0004/$0.5' in tab.js("document.querySelector('#work-detail').innerText")
			assert '/' in tab.js("document.querySelector('#clock').innerText")
			assert tab.js("document.documentElement.scrollWidth <= innerWidth && document.querySelector('#stop').getBoundingClientRect().right <= innerWidth")
			tab.goto(first + '?reload=1', usage)
			assert calls == ['Original']
			tab.goto(base, '!!document.querySelector("#ask-text")')
			submit(tab, 'Queued')
			wait_for(tab, "document.querySelector('#work-label').innerText.includes('Queue position 1')")
			queued = tab.js('state.turns.at(-1).runId')
			tab.goto(base, '!!document.querySelector("#ask-text")')
			submit(tab, 'Preserve this draft')
			wait_for(tab, "document.querySelector('#message-status').innerText.includes('queue is full')")
			assert tab.js("document.querySelector('#ask-text').value") == 'Preserve this draft'
			assert calls == ['Original']
			assert tab.js(f"fetch('/api/runs/{queued}/stop', {{method:'POST',headers:{{'content-type':'application/json'}},body:'{{}}'}}).then(r=>r.status)") == 204
			submit(tab, 'Preserve this draft')
			wait_for(tab, "document.querySelector('#work-label').innerText.includes('Queue position 1')")
			tab.js("document.querySelector('[data-lang=ko]').click()")
			wait_for(tab, "document.querySelector('#work-label').innerText.includes('1번째')")
			tab.js("document.querySelector('#stop').click()")
			wait_for(tab, "!!document.querySelector('.answer .run-note')")
			tab.goto(first, "document.querySelector('#work-detail')?.innerText.includes('토큰')")
			tab.js("document.querySelector('#stop').click()")
			wait_for(tab, "document.querySelector('.run-stats')?.innerText.includes('확인된 사용량만 표시')")
			tab.js("document.querySelector('#developer-switch').click()")
			wait_for(tab, "document.documentElement.dataset.mode === 'student'")
			assert process_hidden(tab, '.run-stats') and calls == ['Original']
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_chat_delivery_stream_follow_up_and_reopen(chrome, tmp_path, monkeypatch, request):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	url = 'https://campus.test/bus/17'
	release = threading.Event()

	async def driver(question, steps, emit):
		if question.text == 'Legacy':
			return {'type': 'done', 'answer': 'Previously saved.'}
		goal = Goal(
			objective=question.text,
			checks=['Shuttle stop?'],
			constraints=[],
			unknowns=[],
			plan=[],
			optional_context=['Shelter at the stop'] if question.text == 'Spring' else [],
		)
		emit(goal)
		memory = ResearchMemory(goal.checks)
		if question.text == 'Which stop?':
			emit('Checking the term')
			await asyncio.to_thread(release.wait, 15)
			answer, verdict, ids = 'Which semester?', 'needs_input', []
		elif question.text == 'Spring':
			read = SourceRead.model_validate(dict(id=1, kind='page', outcome='read', source_url=url, detail='Notice'))
			emit(read)
			memory.reads.append(read)
			answer, verdict, ids = f'**ST-82**\n`{url}`', 'supported', [1]
		else:
			# A fabricated read must never allow the unchecked draft into chat.
			answer, verdict, ids = 'Unchecked draft', 'supported', [99]
		check = CheckAssessment(check_id=1, verdict=verdict, read_ids=ids, basis='Private assessment')
		fields = ResearchAnswer(answer=answer, evidence=[check]).delivery(memory, True, question.language)
		return {'type': 'done', 'status': 'completed', 'steps': 1, **server.stats(1.0, RequestUsage()), **fields}

	# The process assertions below look at developer mode, so the page starts there until the student pass.
	tab.send('Page.enable')
	pins = [
		tab.send(
			'Page.addScriptToEvaluateOnNewDocument', source="try { localStorage.setItem('playground.mode', 'developer'); } catch {}"
		)['identifier']
	]

	def unpin():
		while pins:
			tab.send('Page.removeScriptToEvaluateOnNewDocument', identifier=pins.pop())

	request.addfinalizer(unpin)
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js("document.querySelector('[data-lang=en]').click()")
		submit(tab, 'Which stop?')
		try:
			wait_for(tab, "document.querySelector('.live-text')?.textContent === 'Checking the term'")
			assert tab.js("document.querySelector('#developer-switch').getAttribute('aria-checked')") == 'true'
			assert tab.js("document.querySelector('#work-label').textContent") == 'Working in the browser'
			# A student watching the same run sees the wait card and nothing of its steps.
			tab.js("document.querySelector('#developer-switch').click()")
			wait_for(tab, "document.documentElement.dataset.mode === 'student'")
			assert process_hidden(tab, '.progress.live, .goal-brief, #wait .wait-hint')
			assert tab.js("document.querySelector('#work-label').textContent") == 'Your question is sorted out'
			assert tab.js("document.querySelector('#work-detail').textContent") == 'Working out where to look'
			assert tab.js("!document.querySelector('#wait').hidden && !!document.querySelector('#stop') && !!document.querySelector('#clock')")
			tab.js("document.querySelector('#developer-switch').click()")
			wait_for(tab, "document.querySelector('.live-text')?.textContent === 'Checking the term' && getComputedStyle(document.querySelector('.progress.live')).display !== 'none'")
		finally:
			release.set()
		wait_for(tab, "document.querySelector('.answer .answer-status.asks')?.textContent.includes('A question for you')")
		submit(tab, 'Spring')
		wait_for(tab, "!!document.querySelector('.answer .answer-status.confirmed')")
		assert tab.js("document.querySelector('.answer-body a')?.getAttribute('href')") == url
		submit(tab, 'Autumn')
		wait_for(tab, "!!document.querySelector('.answer .answer-status.conflicts')")
		submit(tab, 'Legacy')
		wait_for(tab, "document.querySelectorAll('.answer-body').length === 4 && !document.querySelector('.answer[aria-busy]')")
		thread = tab.js('location.href')
		for saved in (False, True):
			if saved:
				tab.goto(base)
				tab.goto(thread, "document.querySelectorAll('.answer-body').length === 4")
				tab.js("document.querySelector('[data-lang=ko]').click()")
				wait_for(tab, "document.body.innerText.includes('추가로 확인할 내용이 있어요')")
			assert tab.js("document.querySelector('#developer-switch').getAttribute('aria-checked')") == 'true'
			assert tab.js("document.querySelectorAll('.answer .run-stats').length") == 3
			assert tab.js("document.querySelector('.run-note') === null")
			assert tab.js("document.querySelectorAll('.answer .answer-status.confirmed').length") == 1
			goals = tab.js("Array.from(document.querySelectorAll('.goal-brief'), el => el.textContent)")
			assert len(goals) == 3 and 'Shelter at the stop' in goals[1]
			label = '함께 확인되면 유용한 정보' if saved else 'Helpful if already available'
			assert [label in goal for goal in goals] == [False, True, False]
			assert tab.js("document.querySelector('.answer-body strong').textContent") == 'ST-82'
			assert tab.js("document.querySelector('.answer-body a').getAttribute('href')") == url
			text = tab.js("document.querySelector('#turns').innerText")
			assert 'Previously saved.' in text and 'Which semester?' in text and UNCONFIRMED['en'] in text
			assert all(word not in text for word in ('Unchecked draft', 'Private assessment', 'NaN'))

		# Switching audience rebuilds the turns but keeps the reader's place on the second question.
		tab.js("document.querySelectorAll('.student')[1].scrollIntoView({block: 'start'}); window.scrollBy(0, -140)")
		before = tab.js("document.querySelectorAll('.student')[1].getBoundingClientRect().top")
		tab.js("document.querySelector('#developer-switch').click()")
		wait_for(tab, "document.documentElement.dataset.mode === 'student'")
		time.sleep(0.8)
		after = tab.js("document.querySelectorAll('.student')[1].getBoundingClientRect().top")
		assert abs(after - before) <= 2, (before, after)
		tab.js("document.querySelector('#developer-switch').click()")
		wait_for(tab, "document.documentElement.dataset.mode === 'developer'")

		# A student opening the same saved thread reads the questions and answers and none of the process.
		unpin()
		tab.js("localStorage.removeItem('playground.mode')")
		tab.goto(base)
		tab.goto(thread, "document.querySelectorAll('.answer-body').length === 4")
		assert tab.js("document.documentElement.dataset.mode") == 'student'
		assert tab.js("document.querySelector('#developer-switch').getAttribute('aria-checked')") == 'false'
		assert tab.js("localStorage.getItem('playground.mode')") is None
		for process in ('.goal-brief', '.steps', '.run-stats'):
			assert process_hidden(tab, process), process
		assert tab.js("document.querySelectorAll('.student').length") == 4
		text = tab.js("document.querySelector('#turns').innerText")
		assert 'Previously saved.' in text and 'Which semester?' in text and UNCONFIRMED['en'] in text
		assert not any(word in text.lower() for word in ('token', 'cost', '토큰', '비용', 'steps'))

		# A missing optional script must not leave a saved conversation blank.
		tab.send('Network.enable')
		tab.send('Network.setCacheDisabled', cacheDisabled=True)
		tab.send('Network.setBlockedURLs', urls=['*/static/answer-view.js*'])
		try:
			tab.goto(base)
			tab.goto(thread, "document.querySelectorAll('.answer-text').length === 4")
			assert url in tab.js("document.querySelector('#turns').innerText")
		finally:
			tab.send('Network.disable')


STREAM_URL = 'https://campus.test/bus/17'
STREAM_ANSWER = '\n'.join(
	[
		'## Shuttle bus timetable',
		'',
		f'The shuttle runs every weekday during the term. The stop is described in the [campus notice]({STREAM_URL}), '
		'which students should read before their first ride, because the pick-up point moves during exam weeks.',
		'',
		*[f'- Route {n} leaves the main gate at {7 + n}:30 and reaches the station about twenty minutes later.' for n in range(1, 6)],
		'',
		'| Route | Departs | Arrives | Note |',
		'|---|---|---|---|',
		*[f'| Route {n} | {7 + n}:30 | {7 + n}:50 | Runs on weekdays only |' for n in range(1, 7)],
		'',
		'If a route is cancelled, a notice is posted at the main gate and on the student portal the evening before. '
		'Ask the student support office if the notice is unclear, and bring your student card to board the bus. '
		'Seats are first come, first served, and the last bus of the evening does not wait for late classes.',
	]
)

RECORDER = """
window.__record = (count) => {
	const rec = window.__rec = {frames: [], arrivals: [], stop: false};
	new MutationObserver((records) => {
		const cards = new Set(records.flatMap((record) => [...record.addedNodes]).map((added) => (added.matches?.('.answer') ? added : added.querySelector?.('.answer'))));
		for (const card of cards) {
			if (card?.querySelector('.answer-body')) {
				rec.arrivals.push({busy: card.hasAttribute('aria-busy'), pending: card.querySelectorAll('[data-pending]').length, len: card.querySelector('.answer-body').innerText.length});
			}
		}
	}).observe(document.querySelector('#turns'), {childList: true, subtree: true});
	const bar = document.querySelector('.bar');
	const loop = () => {
		const bodies = document.querySelectorAll('.answer-body');
		const card = bodies.length === count ? bodies[count - 1].closest('.answer') : null;
		if (card) {
			const r = card.getBoundingClientRect();
			rec.frames.push({t: performance.now(), len: bodies[count - 1].innerText.length, busy: card.getAttribute('aria-busy') === 'true',
				pending: card.querySelectorAll('[data-pending]').length, top: r.top, bottom: r.bottom, y: scrollY, bar: bar.getBoundingClientRect().bottom});
		}
		if (!rec.stop) requestAnimationFrame(loop);
	};
	loop();
};
"""

STREAM_BUSY = "!!document.querySelector('.answer[aria-busy]')"
STREAM_DONE = "!document.querySelector('.answer[aria-busy], .answer [data-pending]')"


async def stream_driver(question, steps, emit):
	goal = Goal(objective=question.text, checks=['Shuttle stop?'], constraints=[], unknowns=[], plan=[], optional_context=[])
	emit(goal)
	memory = ResearchMemory(goal.checks)
	read = SourceRead.model_validate(dict(id=1, kind='page', outcome='read', source_url=STREAM_URL, detail='Notice'))
	emit(read)
	memory.reads.append(read)
	check = CheckAssessment(check_id=1, verdict='supported', read_ids=[1], basis='Private assessment')
	fields = ResearchAnswer(answer=STREAM_ANSWER, evidence=[check]).delivery(memory, True, question.language)
	return {'type': 'done', 'status': 'completed', 'steps': 1, **server.stats(1.0, RequestUsage()), **fields}


def snapshot(tab, name):
	"""Save a screenshot when STREAM_SHOTS names a folder; otherwise do nothing."""
	folder = os.environ.get('STREAM_SHOTS')
	if folder:
		os.makedirs(folder, exist_ok=True)
		with open(os.path.join(folder, f'{name}.png'), 'wb') as file:
			file.write(base64.b64decode(tab.send('Page.captureScreenshot', format='png')['data']))


def ask(tab, count, text):
	"""Send a question and wait for its card to be the `count`th, recording every frame from before it arrives."""
	tab.js(f'window.__record({count})')
	submit(tab, text)
	wait_for(tab, f"document.querySelectorAll('.answer-body').length === {count}")


def finished(tab):
	wait_for(tab, STREAM_DONE)
	tab.js('new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))')
	frames = tab.js('window.__rec.stop = true, window.__rec.frames')
	assert frames and frames[-1]['pending'] == 0 and not frames[-1]['busy'], 'the recorder saw the end'
	return frames


def last_answer_text(tab):
	return tab.js("(() => { const all = document.querySelectorAll('.answer-body'); return all[all.length - 1].innerText; })()")


def click_card(tab):
	x, y = tab.js("(() => { const r = [...document.querySelectorAll('.answer')].at(-1).getBoundingClientRect(); return [r.left + 12, r.top + 12]; })()")
	for kind in ('mousePressed', 'mouseReleased'):
		tab.send('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)


def open_fresh_chat(tab, base, width, height):
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	tab.js(RECORDER)


def test_live_answer_plays_in_and_history_reduced_motion_and_gestures_show_it_whole(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	assert 1300 < len(STREAM_ANSWER) < 1700
	with local_chat(tmp_path / 'chat.sqlite', stream_driver) as base:
		open_fresh_chat(tab, base, 1280, 720)
		try:
			ask(tab, 1, 'Which shuttle?')
			wait_for(tab, STREAM_BUSY)
			snapshot(tab, 'stream-1280-early')
			time.sleep(0.5)
			snapshot(tab, 'stream-1280-mid')
			frames = finished(tab)
			snapshot(tab, 'stream-1280-end')
			live = last_answer_text(tab)
			assert len({f['len'] for f in frames}) >= 8, 'the text grows over several frames'
			assert frames[0]['len'] < len(live) * 0.3, 'it starts from almost nothing'
			assert [f['len'] for f in frames] == sorted(f['len'] for f in frames), 'the visible text never shrinks'
			shown_in = next(f['t'] for f in frames if f['len'] == len(live)) - frames[0]['t']
			assert 400 < shown_in < 1800, f'the answer plays in over about 1.2 s, not at once and not slowly ({shown_in:.0f} ms)'
			assert all(f['busy'] for f in frames if f['pending']), 'aria-busy is on for as long as anything waits'

			thread = tab.js('location.href')
			tab.goto(base)
			tab.goto(thread, "document.querySelectorAll('.answer-body').length === 1")
			assert tab.js("document.querySelectorAll('.answer[aria-busy], [data-pending]').length") == 0, 'a reopened chat is drawn whole at once'
			assert last_answer_text(tab) == live, 'the reopened answer reads the same as the one that played'
			assert tab.js("document.querySelector('.answer-body a').getAttribute('href')") == STREAM_URL

			tab.js(RECORDER)
			ask(tab, 2, 'Which shuttle again?')
			wait_for(tab, STREAM_BUSY)
			click_card(tab)
			wait_for(tab, STREAM_DONE)
			assert last_answer_text(tab) == live, 'a click shows the whole answer'
			tab.js('window.__rec.stop = true')

			ask(tab, 3, 'A third time?')
			wait_for(tab, STREAM_BUSY)
			tab.js("(() => { const all = document.querySelectorAll('.answer-body'); getSelection().selectAllChildren(all[all.length - 1]); })()")
			wait_for(tab, STREAM_DONE)
			assert last_answer_text(tab) == live, 'a text selection shows the whole answer'
			tab.js('window.__rec.stop = true; getSelection().removeAllRanges()')

			tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
			ask(tab, 4, 'Reduced motion?')
			wait_for(tab, 'window.__rec.arrivals.length === 1')
			assert tab.js('window.__rec.arrivals') == [{'busy': False, 'pending': 0, 'len': len(live)}], 'the card is whole the moment it arrives'
			assert last_answer_text(tab) == live
		finally:
			tab.send('Emulation.setEmulatedMedia', features=[])
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_live_answer_scrolls_with_the_text_but_never_past_the_bar_and_stops_for_the_student(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', stream_driver) as base:
		try:
			for width, height in ((1440, 900), (390, 780), (1280, 560)):
				open_fresh_chat(tab, base, width, height)
				ask(tab, 1, 'Which shuttle?')
				wait_for(tab, STREAM_BUSY)
				snapshot(tab, f'stream-{width}-early')
				time.sleep(0.4)
				snapshot(tab, f'stream-{width}-mid')
				frames = finished(tab)
				snapshot(tab, f'stream-{width}-end')
				assert min(f['top'] - f['bar'] for f in frames) >= -1, f'{width}: the card top never goes above the sticky bar'
				limit = height - 120
				grows_past = frames[-1]['bottom'] > limit and frames[0]['top'] < limit
				assert not grows_past or frames[-1]['y'] > 0, f'{width}: the page followed the text down'
				end = frames[-1]
				assert end['bottom'] <= limit + 1 or end['top'] <= 73, f'{width}: it followed until the text met the dock or the card top met the page padding ({end})'

				open_fresh_chat(tab, base, width, height)
				ask(tab, 1, 'Which shuttle?')
				wait_for(tab, STREAM_BUSY)
				tab.js('window.__rec.mark = window.__rec.frames.length')
				tab.send('Input.dispatchMouseEvent', type='mouseWheel', x=width / 2, y=height / 2, deltaX=0, deltaY=1)
				frames = finished(tab)
				marked = tab.js('window.__rec.mark')
				assert frames[-1]['y'] - frames[marked]['y'] <= 2, f'{width}: after a wheel the page no longer follows ({frames[marked]["y"]} to {frames[-1]["y"]})'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


PROGRESS_PAUSE = 3.0
PROGRESS_NOTICE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=82'
PROGRESS_POSTER = 'https://www.bufs.ac.kr/data/file/notice_aca/poster.png'
RAW_STEP = 'RAW-TOOL-STEP search_public record_research C:\\Users\\run\\browser'


async def progress_driver(question, steps, emit):
	"""Records a search, a page read, an image read and two findings through the research memory, pausing between them."""
	goal = Goal(objective=question.text, checks=['Which office takes the appeal?', 'What is the deadline?'], constraints=[], unknowns=[], plan=[])
	emit(goal)
	memory = ResearchMemory(goal.checks)

	async def pause(step):
		emit(f'{RAW_STEP} {step}')
		await asyncio.sleep(PROGRESS_PAUSE)

	await asyncio.sleep(PROGRESS_PAUSE)
	attempt = SearchAttempt(id=1, check_id=1, origin='tool', query='성적 이의신청', source='학사공지', page=1, outcome='results', hit_count=3)
	memory.save_search(attempt, emit)
	await pause('search')
	page = SourceRead(id=1, check_id=1, kind='page', outcome='read', source_url=PROGRESS_NOTICE, title='성적 이의신청 안내', detail='html')
	memory.save_read(page, emit)
	await pause('page')
	image = SourceRead(id=2, check_id=2, kind='image', outcome='read', source_url=PROGRESS_POSTER, title='이의신청 포스터', detail='ocr')
	memory.save_read(image, emit)
	await pause('image')
	memory.record([Note(check_id=1, kind='finding', content='교무처 A307호에서 접수한다.', read_id=1, coverage='supported')], emit)
	await pause('first finding')
	memory.record([Note(check_id=2, kind='finding', content='마감은 12월 30일이다.', read_id=2, coverage='supported')], emit)
	await asyncio.sleep(PROGRESS_PAUSE * 1.5)
	checks = [CheckAssessment(check_id=i, verdict='supported', read_ids=[i], basis='Private assessment') for i in (1, 2)]
	fields = ResearchAnswer(answer='교무처 A307호, 12월 30일까지예요.', evidence=checks).delivery(memory, True, question.language)
	return {'type': 'done', 'status': 'completed', 'steps': 1, **server.stats(1.0, RequestUsage()), **fields}


WAIT_RECORDER = """
window.__wait = [];
(() => {
	const wait = document.querySelector('#wait');
	const detail = document.querySelector('#work-detail');
	let last = '';
	const note = () => {
		const seen = {t: performance.now(), hidden: wait.hidden, label: document.querySelector('#work-label').textContent, detail: detail.hidden ? '' : detail.textContent};
		const key = JSON.stringify([seen.hidden, seen.label, seen.detail]);
		if (key !== last) { last = key; window.__wait.push(seen); }
	};
	new MutationObserver(note).observe(wait, {subtree: true, childList: true, characterData: true, attributes: true});
	note();
})();
"""

PROGRESS_EXPECTED = [
	('질문을 정리했어요', '어디서 찾을지 살펴보고 있어요'),
	('관련 내용을 찾아보고 있어요', '학사공지 · ‘성적 이의신청’'),
	('찾은 페이지를 읽고 있어요', '‘성적 이의신청 안내’'),
	('이미지 속 글자를 읽고 있어요', '‘이의신청 포스터’'),
	('확인할 내용 2개 중 1개를 찾았어요', '이미지 속 글자를 읽고 있어요'),
	('필요한 내용을 모두 찾았어요', '확인한 내용으로 답변을 정리하고 있어요'),
]


def progress_snapshot(tab, name):
	"""Save a screenshot when PROGRESS_SHOTS names a folder; otherwise do nothing."""
	folder = os.environ.get('PROGRESS_SHOTS')
	if folder:
		os.makedirs(folder, exist_ok=True)
		time.sleep(0.3)  # past the 220 ms crossfade, so the shot shows the settled message
		with open(os.path.join(folder, f'{name}.png'), 'wb') as file:
			file.write(base64.b64decode(tab.send('Page.captureScreenshot', format='png')['data']))


@pytest.mark.parametrize(('width', 'height'), [(1440, 900), (390, 780)])
def test_student_wait_card_moves_through_friendly_messages_while_the_run_researches(chrome, tmp_path, monkeypatch, width, height):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', progress_driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js("localStorage.removeItem('playground.mode'); document.querySelector('[data-lang=ko]').click()")
			assert tab.js('document.documentElement.dataset.mode') == 'student'
			tab.js(WAIT_RECORDER)
			submit(tab, '성적 이의신청은 어디에서 하나요?')
			shot = set()
			deadline = time.monotonic() + 60
			while not tab.js("!!document.querySelector('.answer-body')"):
				assert time.monotonic() < deadline, tab.js('document.body.innerText.slice(-500)')
				label = tab.js("document.querySelector('#wait').hidden ? '' : document.querySelector('#work-label').textContent")
				if label and label not in shot:
					shot.add(label)
					progress_snapshot(tab, f'progress-ko-{width}-{len(shot)}')
				time.sleep(0.15)
			seen = [s for s in tab.js('window.__wait') if not s['hidden']]
			ended = next(s['t'] for s in tab.js('window.__wait') if s['hidden'] and s['t'] > seen[-1]['t'])

			assert tab.js("document.querySelector('#wait').getAttribute('role')") == 'status'
			assert tab.js("document.querySelector('#work-detail').getAttribute('aria-live')") == 'off'
			messages = [s for s in seen if '기다리' not in s['label']]
			texts = ' '.join(f"{s['label']} {s['detail']}" for s in messages)
			assert not any(word in texts for word in ('RAW-TOOL-STEP', 'search_public', 'record_research', 'C:', 'http', 'bufs.ac.kr', '브라우저에서'))

			shown = [(s['label'], s['detail']) for s in messages]
			positions = [shown.index(expected) for expected in PROGRESS_EXPECTED if expected in shown]
			assert len(positions) == len(PROGRESS_EXPECTED), f'every stage was shown: {shown}'
			assert positions == sorted(positions), f'the messages came in the order the run went: {shown}'
			extra = [m for m in shown if m not in PROGRESS_EXPECTED]
			assert extra in ([], [('질문을 꼼꼼히 읽고 있어요', '')]), f'nothing else was shown: {extra}'

			for current, following in zip(messages, [*messages[1:], {'t': ended}], strict=True):
				held = (following['t'] - current['t']) / 1000
				assert held >= 2.4, f"{current['label']} stayed {held:.2f} s"
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_panel_notices_ride_with_the_next_question_and_stay_labelled(chrome, tmp_path, monkeypatch):
	first = {
		'key': 'www.notice_uni:7', 'url': 'https://www.bufs.ac.kr/notice/7', 'board': {'ko': '학사공지', 'en': 'Academic'},
		'title': {'ko': '장학금 신청 안내', 'en': 'Scholarship applications'}, 'posted': '2026-12-10', 'deadline': None,
	}
	second = {
		'key': 'www.notice_uni:9', 'url': 'https://www.bufs.ac.kr/notice/9', 'board': {'ko': '학생지원', 'en': 'Student support'},
		'title': {'ko': '기숙사 입사 신청', 'en': 'Dormitory applications'}, 'posted': '2026-12-12', 'deadline': None,
	}
	listed = {notice['key']: notice for notice in (first, second)}
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': list(listed.values()), 'checking': False})

	async def background(key):
		notice = listed.get(key)
		return notice and {
			'key': key, 'title': notice['title']['ko'], 'title_en': notice['title']['en'], 'url': notice['url'],
			'board': notice['board']['ko'], 'board_en': notice['board']['en'], 'posted': notice['posted'], 'deadline': None,
			'text': f"{notice['title']['en']} details.", 'files': ['form.hwp'],
		}

	monkeypatch.setattr(server, 'notice_background', background)
	received = []

	async def driver(question, steps, emit):
		received.append(question)
		return {'type': 'done', 'answer': f'Answer {len(received)}.'}

	tab, _ = chrome
	one, two = first['key'], second['key']
	cards = "[...document.querySelectorAll('#ask-notices .ask-notice')].map((card) => card.dataset.cardKey)"
	titles = "[...document.querySelectorAll('#ask-notices .ask-notice-title')].map((title) => title.textContent)"
	pressed = "[...document.querySelectorAll('.notice-ask')].map((ask) => ask.getAttribute('aria-pressed'))"
	captions = "[...document.querySelectorAll('.turn-notices .turn-notice')].map((link) => link.textContent)"
	placeholder = "document.querySelector('#ask-text').placeholder"

	def find(selector):
		return f'document.querySelector({json.dumps(selector)})'

	def press(selector):
		return f'{find(selector)}.click();'

	def attach(key):
		return press(f'.notice-ask[data-notice-key="{key}"]')

	def detach(key):
		return press(f'[data-remove-notice="{key}"]')

	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(tab, "document.querySelectorAll('.notice-ask').length === 2 && document.querySelector('.notice-ask').textContent === 'Ask about this'")
		assert tab.js("document.querySelector('#ask-notices').hasAttribute('data-empty')")

		tab.js(attach(one))
		tab.js(attach(two))
		wait_for(tab, f'{cards}.length === 2')
		assert tab.js(cards) == [one, two]
		assert tab.js(titles) == ['Scholarship applications', 'Dormitory applications']
		assert tab.js(pressed) == ['true', 'true']
		assert tab.js(placeholder) == 'Ask anything about these notices'
		assert not tab.js("document.querySelector('#ask-notices').hasAttribute('data-empty')")
		assert tab.js(find(f'[data-remove-notice="{one}"]') + '.getAttribute("aria-label")') == 'Remove the notice: Scholarship applications'

		tab.js(detach(one))
		wait_for(tab, f'{cards}.length === 1')
		assert tab.js(cards) == [two]
		assert tab.js(pressed) == ['false', 'true']
		assert tab.js(placeholder) == 'Ask anything about this notice'

		tab.js(attach(one))
		wait_for(tab, f'{cards}.length === 2')
		assert tab.js(cards) == [two, one]
		tab.js('window.kept = ' + find(f'[data-card-key="{two}"]') + '; true')
		tab.js(f'(() => {{ {detach(one)} {attach(one)} }})()')
		wait_for(tab, f'{cards}.length === 2 && !document.querySelector("#ask-notices [data-leaving]")')
		assert tab.js(cards) == [two, one]
		assert tab.js('window.kept.isConnected'), 'the card that stayed was never redrawn'
		assert tab.js(pressed) == ['true', 'true']

		submit(tab, 'Am I eligible?')
		wait_for(tab, "document.querySelectorAll('.feed > .answer').length === 1")
		assert [notice['key'] for notice in received[0].notices] == [two, one]
		assert [notice['text'] for notice in received[0].notices] == ['Dormitory applications details.', 'Scholarship applications details.']
		wait_for(tab, f'{cards}.length === 0')
		assert tab.js("document.querySelector('#ask-notices').hasAttribute('data-empty')")
		assert tab.js(pressed) == ['false', 'false']
		assert tab.js(captions) == ['Student support · Dormitory applications', 'Academic · Scholarship applications']
		assert tab.js("document.querySelector('.turn-notices').nextElementSibling.classList.contains('student')")

		submit(tab, 'And the deadline?')
		wait_for(tab, "document.querySelectorAll('.feed > .answer').length === 2")
		assert not received[1].notices
		assert [notice['key'] for notice in received[1].history[0]['notices']] == [two, one]

		thread = tab.js('location.href')
		tab.goto(base)
		tab.goto(thread, "document.querySelectorAll('.feed > .answer').length === 2")
		assert tab.js(captions) == ['Student support · Dormitory applications', 'Academic · Scholarship applications']
		assert tab.js("document.querySelectorAll('.turn-notice').length") == 2


def tap(tab, selector):
	"""A real pointer tap in the middle of the element, once the element is what sits there: a running view transition would take the tap."""
	point = f"""(() => {{
		const el = document.querySelector({json.dumps(selector)});
		const r = el.getBoundingClientRect();
		const x = r.left + r.width / 2, y = r.top + r.height / 2;
		return el.contains(document.elementFromPoint(x, y)) ? [x, y] : null;
	}})()"""
	wait_for(tab, f'{point} !== null')
	x, y = tab.js(point)
	tab.send('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y)
	for kind in ('mousePressed', 'mouseReleased'):
		tab.send('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)


def press_escape(tab):
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)


def answered_chat(tab, base, text, at_home):
	if not at_home:
		tab.js("document.querySelector('#new-question').click()")
		# New chat loads the page afresh: until its scripts have run, a submit is the browser's own and reloads the page.
		wait_for(tab, "location.pathname === '/' && document.readyState === 'complete' && !!document.querySelector('#ask-text')")
	submit(tab, text)
	wait_for(tab, "location.pathname.startsWith('/t/') && document.querySelectorAll('.feed > .answer').length === 1 && !document.querySelector('#wait:not([hidden])')")


def recent_menu(tab, more):
	"""Opens a chat's ⋯ menu with a real tap and waits until the menu has stopped moving, so the next tap lands on its item."""
	tap(tab, more)
	wait_for(tab, "document.querySelector('#recent-menu').matches(':popover-open')")
	wait_for(tab, "document.getAnimations().every((animation) => animation.playState !== 'running' || animation.effect.getComputedTiming().iterations === Infinity)")


def test_a_recent_chat_deletes_in_two_taps_and_its_neighbours_stay(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})

	async def driver(question, steps, emit):
		return {'type': 'done', 'answer': f'Answer to {question.text}.'}

	tab, _ = chrome
	rows = "[...document.querySelectorAll('#recent-list li')]"
	more = '#recent-list li:last-child .recent-more'
	delete = '#recent-menu [data-recent-act=delete]'
	titles = "fetch('/api/conversations').then((r) => r.json()).then((chats) => chats.map((chat) => chat.title))"

	def find(selector):
		return f'document.querySelector({json.dumps(selector)})'

	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=800, deviceScaleFactor=1, mobile=False)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js("document.querySelector('[data-lang=en]').click()")
			answered_chat(tab, base, 'First chat', at_home=True)
			answered_chat(tab, base, 'Second chat', at_home=False)
			tab.js("document.querySelector('#recent-disclosure').open = true")
			wait_for(tab, f'{rows}.length === 2')
			wait_for(tab, "document.getAnimations().every((animation) => animation.playState !== 'running' || animation.effect.getComputedTiming().iterations === Infinity)")
			assert tab.js(f"{rows}.map((li) => li.querySelector('.recent-text').textContent)") == ['Second chat', 'First chat']
			assert tab.js(f"{rows}.map((li) => li.querySelector('.recent-more').getAttribute('aria-label'))") == ['Chat options · Second chat', 'Chat options · First chat']
			tab.js(f'window.kept = {rows}[0]; window.doomed = {rows}[1]; true')
			doomed_link = tab.js("window.doomed.querySelector('a').getAttribute('href')")
			kept_link = tab.js("window.kept.querySelector('a').getAttribute('href')")

			recent_menu(tab, more)
			tap(tab, delete)
			assert tab.js(f"{find(delete)}.hasAttribute('data-armed')")
			assert tab.js(f"{find(delete)}.innerText") == 'Delete this chat?'
			assert tab.js(f"document.activeElement === {find(delete)}"), 'the armed item keeps the focus'
			wait_for(tab, f"getComputedStyle({find(delete)}).backgroundColor === 'rgb(198, 40, 40)'")
			assert tab.js(f"{rows}.length") == 2 and tab.js(titles) == ['Second chat', 'First chat'], 'one tap deletes nothing'

			press_escape(tab)
			wait_for(tab, f"!{find('#recent-menu')}.matches(':popover-open')")
			assert not tab.js(f"{find(delete)}.hasAttribute('data-armed')"), 'closing the menu disarms'
			assert tab.js(f"{find(delete)}.innerText") == 'Delete'
			recent_menu(tab, more)
			tap(tab, delete)
			assert tab.js(f"{find(delete)}.hasAttribute('data-armed')")
			tap(tab, '#recent-search')
			wait_for(tab, f"!{find(delete)}.hasAttribute('data-armed')")
			assert tab.js(f"{rows}.length") == 2, 'a tap elsewhere disarms and deletes nothing'

			tab.js("""(() => {
				const ul = document.querySelector('#recent-list ul');
				window.heights = [];
				const frame = () => {
					window.heights.push(ul.getBoundingClientRect().height);
					if (window.doomed.isConnected) requestAnimationFrame(frame);
				};
				frame();
			})()""")
			recent_menu(tab, more)
			tap(tab, delete)
			tap(tab, delete)
			wait_for(tab, f'{rows}.length === 1')
			heights = tab.js('window.heights')
			remaining = tab.js('window.kept.getBoundingClientRect().height')
			assert len(set(heights)) >= 4, f'the row folded away in steps: {heights}'
			assert abs(heights[-1] - remaining) < 1 and abs(heights[-2] - heights[-1]) < 1 and min(heights) > remaining - 1, f'nothing jumped when the row left: {heights}'
			assert tab.js(f"{rows}[0] === window.kept"), 'the other row is the same node'
			assert tab.js(titles) == ['Second chat']
			assert tab.js(f"fetch('/api/messages/' + {json.dumps(doomed_link.rsplit('/', 1)[1])}).then((r) => r.status)") == 404
			tab.goto(base + doomed_link[1:], "document.body.innerText.includes('isn’t available in this browser')")

			tab.goto(base + kept_link[1:], "document.querySelectorAll('.feed > .answer').length === 1")
			wait_for(tab, f"{find('#recent-list li a[aria-current]')} !== null")
			wait_for(tab, "document.getAnimations().every((animation) => animation.playState !== 'running' || animation.effect.getComputedTiming().iterations === Infinity)")
			recent_menu(tab, '#recent-list li .recent-more')
			tap(tab, delete)
			tap(tab, delete)
			wait_for(tab, "location.pathname === '/' && document.querySelector('#recent-list')?.textContent === 'No conversations yet.'")
			assert tab.js(titles) == []
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_failed_delete_puts_the_row_back_and_says_so(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})

	async def driver(question, steps, emit):
		return {'type': 'done', 'answer': 'Done.'}

	tab, _ = chrome
	delete = '#recent-menu [data-recent-act=delete]'
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=800, deviceScaleFactor=1, mobile=False)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js("document.querySelector('[data-lang=en]').click()")
			answered_chat(tab, base, 'Keep me', at_home=True)
			tab.js("document.querySelector('#recent-disclosure').open = true")
			wait_for(tab, "document.querySelectorAll('#recent-list li').length === 1")
			wait_for(tab, "document.getAnimations().every((animation) => animation.playState !== 'running' || animation.effect.getComputedTiming().iterations === Infinity)")
			tab.js("""window.kept = document.querySelector('#recent-list li');
				const real = window.fetch;
				window.fetch = (url, init) => init?.method === 'DELETE' ? Promise.resolve(new Response(null, {status: 500})) : real(url, init);
				true""")
			recent_menu(tab, '#recent-list li .recent-more')
			tap(tab, delete)
			tap(tab, delete)
			wait_for(tab, "document.querySelector('#recent-status').textContent === 'Couldn’t delete the chat. Try again.'")
			wait_for(tab, "!window.kept.hasAttribute('data-leaving') && window.kept.getBoundingClientRect().height > 30")
			assert tab.js("document.querySelector('#recent-list li') === window.kept && !window.kept.inert")
			assert tab.js("fetch('/api/conversations').then((r) => r.json()).then((chats) => chats.length)") == 1
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
