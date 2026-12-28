"""Chrome integration with a real loopback application, fake students and scripted public research."""

import asyncio
import json
import threading
from pathlib import Path

import pytest

import server
import test_web_tools
from student_portal.calendars import public_question
from student_portal.timetable import Term
from test_answer_integration import local_chat, serve_app, submit, wait_for
from test_private_api import Decisions
from test_private_records import Local

chrome = test_web_tools.chrome


@pytest.fixture
def private_page(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	public = []

	async def driver(question, steps, emit):
		if question.text == 'Where is my next class?':
			return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Portal lookup.'}
		public.append(question)
		return {'type': 'done', 'success': True, 'answer': 'Public calendar checked. <img src=x onerror=alert(1)>'}

	interpreter = Decisions('tomorrow', 'wednesday', 'repeat', 'exam', 'guide', 'clarify', None, 'tomorrow')
	model = Local()
	model.source = 'timetable'
	interpreter.structured = model.structured
	with local_chat(tmp_path / 'private.db', driver, private_interpreter=interpreter) as base:
		tab.send('Emulation.setDeviceMetricsOverride', width=1150, height=820, deviceScaleFactor=1, mobile=False)
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js('document.querySelector("[data-lang=en]").click()')
		wait_for(tab, 'document.documentElement.lang === "en"')
		yield tab, public
		tab.goto('about:blank')
		tab.send('Emulation.clearDeviceMetricsOverride')
	assert_absent_from_disk(tmp_path, b'course-canary', b'room-canary', b'private-turn-canary')


def assert_absent_from_disk(folder: Path, *signals: bytes):
	for path in folder.rglob('*'):
		if path.is_file():
			data = path.read_bytes()
			assert all(value not in data for value in signals), path.name


def click(tab, selector):
	tab.js(f'document.querySelector({json.dumps(selector)}).click()')


def visible(tab, text):
	wait_for(
		tab,
		f'document.querySelector("#portal-session").checkVisibility() && document.querySelector("#portal-session").innerText.includes({json.dumps(text)})',
	)


def schedule(tab, *, sample=True):
	if not tab.js("!!document.querySelector('.portal-reopen')"):
		submit(tab, 'Where is my next class?')
	else:
		click(tab, '.portal-reopen')
	wait_for(tab, '!!document.querySelector("#schedule-options")')
	click(tab, '#schedule-options')
	assert tab.js('!!document.querySelector(".my-manual")')
	if sample:
		click(tab, '#my-sample')


def manual(tab, year=2029):
	schedule(tab, sample=False)
	tab.js(f"""(()=>{{
		const field=name=>document.querySelector('#portal-session [name='+name+']');
		field('title').value = 'course-canary <b>text</b>';
		field('room').value = 'room-canary';
		field('weekday').value = '2';
		field('year').value = '{year}';
		field('season').value = 'spring';
		field('start').value = '10:37';
	}})()""")
	click(tab, '#my-confirm')


@pytest.fixture
def web_records(tmp_path, monkeypatch):
	# Exercise the single web application, including its actual message and
	# history APIs. Only model responses and notice polling are replaced.
	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Report.'}

	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	app = server.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Local())
	app.state.keepers = ()
	return app


def test_gemini_can_be_skipped_without_any_second_lookup(chrome, web_records):
	started, stopped = threading.Event(), threading.Event()

	class SlowModel(Local):
		async def decide(self, text, previous):
			started.set()
			try:
				await asyncio.sleep(30)
			finally:
				stopped.set()
			return 'tomorrow'

	tab, _ = chrome
	app = web_records
	app.state.private_interpreter = SlowModel()
	app.state.private_interpreter.source = 'timetable'
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		schedule(tab)
		tab.js('document.querySelector("#my-text").value="Tomorrow?"')
		click(tab, '#my-confirm')
		assert started.wait(5)
		click(tab, '#my-next')
		visible(tab, 'B204')
		assert stopped.wait(3)
		assert tab.js("document.querySelectorAll('.my-card').length === 1")
		assert 'Tomorrow?' not in tab.js("document.querySelector('.my-log').innerText")
		click(tab, '#my-close')
		tab.goto('about:blank')


def test_editor_keeps_the_current_rows_only_until_disconnect(private_page):
	tab, public = private_page
	manual(tab)
	visible(tab, 'room-canary')
	click(tab, '#my-switch')
	click(tab, '#my-manual')
	assert tab.js('document.querySelector("[name=year]").value') == '2029'
	assert tab.js('document.querySelector("[name=room]").value') == 'room-canary'
	tab.js('document.querySelector("[name=room]").value="New room"')
	click(tab, '#my-confirm')
	visible(tab, 'New room')
	assert 'room-canary' not in tab.js('document.body.innerText')
	click(tab, '#my-close')
	schedule(tab)
	click(tab, '#my-manual')
	assert tab.js('document.querySelector("[name=room]").value') == ''
	click(tab, '#my-close')
	assert not public


def test_saved_chat_shows_reopen_without_starting_a_private_session(private_page):
	tab, public = private_page
	submit(tab, 'Where is my next class?')
	wait_for(tab, '!!document.querySelector("#record-connect")')
	assert tab.js('!!document.querySelector(".turn #portal-session:not([hidden])")')
	visible(tab, '개인시간표 조회')
	click(tab, '#schedule-options')
	click(tab, '#my-sample')
	click(tab, '#my-confirm')
	visible(tab, 'B204')
	click(tab, '#my-close')
	assert 'B204' not in tab.js('document.body.innerText')
	assert not public
	tab.js('location.reload()')
	wait_for(tab, '!!document.querySelector(".portal-reopen")')
	assert tab.js('document.querySelector("#portal-session").hidden')
	assert 'B204' not in tab.js('document.body.innerText')
	click(tab, '.portal-reopen')
	wait_for(tab, '!!document.querySelector("#record-connect")')
	click(tab, '#my-close')


def test_sample_sections_and_ordinary_chat_remain_separate(private_page):
	tab, public = private_page
	schedule(tab)
	click(tab, '#my-close')
	tab.js(
		"document.querySelector('#ask-text').value='existing public draft'; document.querySelector('#ask-text').dispatchEvent(new Event('input'))"
	)
	schedule(tab)
	click(tab, '#my-confirm')
	visible(tab, 'B204')
	assert tab.js('document.querySelector(".my-card").innerText.includes("2026-09-15")')
	click(tab, '#my-tomorrow')
	visible(tab, 'Online')
	click(tab, '#my-week')
	visible(tab, 'Room unconfirmed')
	assert tab.js("""(() => {
		const log = document.querySelector('.my-log');
		return log.lastElementChild.querySelector('h3').getBoundingClientRect().top >= log.getBoundingClientRect().top;
	})()""")
	click(tab, '#my-switch')
	tab.js("document.querySelector('#portal-session [name=source]').value='sea'")
	click(tab, '#my-confirm')
	visible(tab, 'D301')
	assert not tab.js('document.querySelector("#portal-session").innerText.includes("B204")')
	click(tab, '#my-close')
	assert tab.js('document.querySelector("#ask-text").value') == 'existing public draft'
	assert tab.js('document.querySelector("#portal-session").childElementCount') == 0
	assert 'B204' not in tab.js("fetch('/api/conversations').then(r=>r.text())")
	assert not public


def test_missing_dates_require_an_explicit_fresh_public_search(private_page):
	tab, public = private_page
	manual(tab)
	visible(tab, 'room-canary')
	assert not tab.js("document.querySelector('.my-card b') !== null")
	assert 'canary' not in tab.js('JSON.stringify([localStorage,sessionStorage,history.state,location.href])')
	assert not public
	click(tab, '.my-calendar summary')
	assert tab.js("document.querySelector('.my-calendar blockquote').textContent") == public_question(Term(2029, 'spring'), False)
	assert not public
	click(tab, '.my-calendar button')
	visible(tab, 'Public calendar checked.')
	assert len(public) == 1
	q = public[0]
	assert q.text == public_question(Term(2029, 'spring'), False)
	assert not q.history and not q.approved_history and not q.notices
	assert not tab.js("document.querySelector('.my-calendar img') !== null")
	click(tab, '#my-close')
	assert 'canary' not in tab.js('document.body.innerText')
	assert 'canary' not in tab.js("fetch('/api/conversations').then(r=>r.text())")


def test_private_question_followups_and_fallback_without_public_history(private_page):
	tab, public = private_page
	schedule(tab)

	def send(text):
		tab.js(f"""(() => {{
			const input = document.querySelector('#my-text');
			input.value = {json.dumps(text)};
			input.dispatchEvent(new Event('input', {{bubbles: true}}));
			input.form.requestSubmit();
		}})()""")
		wait_for(tab, "!document.querySelector('#my-text').readOnly && !!document.querySelector('.my-card')")

	send('What about tomorrow? private-turn-canary')
	visible(tab, '2026-09-16')
	send('수요일 수업이요')
	visible(tab, 'Wed')
	send('Where are they?')
	wait_for(tab, "document.querySelectorAll('.my-card').length === 3")
	assert tab.js("document.querySelectorAll('.my-card')[2].innerText") == tab.js(
		"document.querySelectorAll('.my-card')[1].innerText"
	)
	send('Do I take the final there too?')
	visible(tab, 'Exam rooms can differ')
	send('Where is the timetable in the portal?')
	visible(tab, 'Sign in to the student portal')
	send('Could you tell me about that?')
	visible(tab, 'Which day')
	send('내일은?')
	visible(tab, 'Gemini is unavailable')
	click(tab, '#my-retry-local')
	wait_for(tab, "document.querySelector('.my-card:last-child')?.innerText.includes('2026-09-16')")
	assert tab.js("document.querySelectorAll('.my-question').length === 7 && !document.querySelector('#my-retry-local')")
	click(tab, '#my-next')
	visible(tab, 'B204')
	assert 'canary' not in tab.js('JSON.stringify([localStorage,sessionStorage,history.state,location.href])')
	assert not public
	tab.send('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
	wait_for(tab, "document.querySelector('#portal-session').hidden")
	assert 'canary' not in tab.js('document.body.innerText')


@pytest.mark.parametrize('width,height', [(320, 650), (390, 780), (1024, 720)])
def test_local_entry_in_korean_and_dark_mode(private_page, width, height):
	tab, public = private_page
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
	click(tab, '[data-lang=ko]')
	wait_for(tab, 'document.documentElement.lang === "ko"')
	click(tab, '#theme-switch')
	schedule(tab)
	click(tab, '#my-manual')
	click(tab, '#my-add')
	assert tab.js("document.querySelectorAll('.my-row').length") == 2
	assert tab.js(
		"document.querySelector('#portal-session').scrollWidth <= document.querySelector('#portal-session').clientWidth + 1"
	)
	click(tab, '.my-remove')
	assert tab.js("document.querySelectorAll('.my-row').length") == 1
	click(tab, '#my-close')
	schedule(tab)
	click(tab, '#my-confirm')
	visible(tab, 'B204')
	assert tab.js('document.documentElement.scrollWidth <= innerWidth')
	assert tab.js(
		"document.querySelector('#portal-session').scrollWidth <= document.querySelector('#portal-session').clientWidth + 1"
	)
	click(tab, '#my-close')
	assert not public


def test_manual_entry_and_weekday_selector_do_not_invoke_inference(private_page):
	tab, public = private_page
	manual(tab, year=2026)
	visible(tab, 'No further classes in this term')
	tab.js("""(() => {
		const select = document.querySelector('.my-controls [name=day]');
		select.value = 'wednesday';
		select.dispatchEvent(new Event('change'));
	})()""")
	visible(tab, 'Wednesday · Weekly timetable')
	visible(tab, 'course-canary')
	assert 'canary' not in tab.js('JSON.stringify([localStorage,sessionStorage])')
	tab.js("new BroadcastChannel('portal-reset').postMessage('changed')")
	visible(tab, 'Session ended')
	assert 'canary' not in tab.js("document.querySelector('#portal-session').innerText")
	click(tab, '#my-close')
	assert not public
