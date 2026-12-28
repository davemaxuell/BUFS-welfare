"""The profile window in a real headless browser. Only the research driver is scripted."""

import json

from starlette.responses import JSONResponse
from starlette.routing import Route

import server
import test_web_tools
from test_answer_integration import local_chat, serve_app, submit, tap, wait_for

FIELDS = '#profile-fields'
chrome = test_web_tools.chrome


def find(selector):
	return f'document.querySelector({json.dumps(selector)})'


def field(name):
	return f'[data-profile="{name}"]'


def box(name):
	return f'#profile [data-pick="{name}"] input'


def press(tab, key, code):
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key=key, code=key, windowsVirtualKeyCode=code)


def choose(tab, selector, text):
	"""Searches in a picker and takes the first match."""
	tab.js(f'{find(selector)}.focus(), {find(selector)}.select()')
	tab.send('Input.insertText', text=text)
	press(tab, 'Enter', 13)


def chip(name, value):
	return f'[data-chip="{name}"][value="{value}"]'


def stored(tab):
	return tab.js("fetch('/api/profile', {cache: 'no-store'}).then((r) => r.json())")


def type_into(tab, selector, value):
	"""What typing and then leaving the field does."""
	tab.js(f"""(() => {{
		const field = {find(selector)};
		field.value = {json.dumps(value)};
		field.dispatchEvent(new Event('input', {{bubbles: true}}));
		field.dispatchEvent(new Event('change', {{bubbles: true}}));
	}})()""")


def settle(tab):
	wait_for(
		tab,
		"document.getAnimations().every((a) => a.playState !== 'running' || a.effect.getComputedTiming().iterations === Infinity)",
	)


def tap_profile(tab):
	"""In the side menu on a wide screen, in the bar on a narrow one."""
	tap(tab, '#menu-profile' if tab.js('innerWidth >= 960') else '#profile-toggle')


def open_profile(tab):
	tap_profile(tab)
	wait_for(tab, f'{find("#profile")}.open && !{find(FIELDS)}.disabled')
	settle(tab)


def load(tab, base):
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, "document.documentElement.lang === 'en'")
	settle(tab)


async def idle_driver(question, steps, emit):
	return {'type': 'done', 'answer': 'Done.'}


def test_a_profile_saves_itself_greets_by_name_and_rides_with_the_next_question(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	asked = []

	async def driver(question, steps, emit):
		asked.append(question.profile)
		return {'type': 'done', 'answer': 'Done.'}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		load(tab, base)
		plain = tab.js(find('.hero .intro') + '.textContent')
		open_profile(tab)
		assert tab.js(find('#clear-profile') + '.hidden')
		type_into(tab, field('name'), 'haneul <b>')
		choose(tab, box('department'), 'english lang')
		choose(tab, box('entry_year'), '2024')
		tap(tab, chip('year_of_study', '3'))
		tap(tab, chip('student_group', 'international'))
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Saved'")
		expected = {
			'name': 'haneul <b>',
			'department': '영어전공',
			'entry_year': 2024,
			'year_of_study': '3',
			'student_group': 'international',
			'nationality': None,
			'interests': [],
			'languages_spoken': [],
			'languages_to_learn': [],
			'note': None,
		}
		wait_for(tab, "fetch('/api/profile').then((r) => r.json()).then((p) => p.student_group === 'international')")
		assert stored(tab) == expected
		assert tab.js(find('.hero .intro') + '.textContent') == f'Hi haneul <b>! {plain}'
		assert tab.js(find('.profile-badge') + '.textContent') == 'H'

		load(tab, base)
		wait_for(tab, f'!{find(".profile-badge")}.hidden')
		open_profile(tab)
		assert tab.js(find(field('name')) + '.value') == 'haneul <b>'
		assert tab.js(find(box('department')) + '.value') == 'English Language'
		assert tab.js(find(box('entry_year')) + '.value') == '2024'
		assert tab.js(find(chip('year_of_study', '3')) + '.getAttribute("aria-pressed")') == 'true'

		tap(tab, chip('year_of_study', '3'))
		wait_for(tab, f"{find(chip('year_of_study', '3'))}.getAttribute('aria-pressed') === 'false'")
		wait_for(tab, "fetch('/api/profile').then((r) => r.json()).then((p) => p.year_of_study === null)")

		tab.js(
			f"window.named = {find(field('name'))}; window.named.value = '하늘'; window.named.dispatchEvent(new Event('input', {{bubbles: true}})); true"
		)
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(
			tab, "document.documentElement.lang === 'ko' && document.querySelector('#profile-title').textContent === '프로필'"
		)
		assert tab.js(f"window.named === {find(field('name'))} && window.named.value === '하늘'"), 'the field was redrawn'

		# Closing with text that never fired a change still saves it.
		tab.js(f'{find("#profile")}.close()')
		wait_for(tab, f"{find('.hero .intro')}.textContent.startsWith('하늘님, ')")
		assert tab.js(find('.profile-badge') + '.textContent') == '하'

		submit(tab, 'Scholarships?')
		wait_for(tab, "document.querySelectorAll('.feed > .answer').length === 1")
		assert asked[0].name == '하늘' and asked[0].department == '영어전공' and asked[0].year_of_study is None


def test_nationality_is_asked_only_of_an_international_student(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	shown = f'{find(box("nationality"))}.checkVisibility({{visibilityProperty: true}})'
	saved = "fetch('/api/profile', {cache: 'no-store'}).then((r) => r.json()).then((p) => p.student_group === %s && p.nationality === %s)"
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		assert not tab.js(shown)
		tap(tab, chip('student_group', 'international'))
		wait_for(tab, shown)
		choose(tab, box('nationality'), 'viet')
		wait_for(tab, saved % ("'international'", "'Vietnam'"))

		tap(tab, chip('student_group', 'domestic'))
		wait_for(tab, f'!{shown}')
		wait_for(tab, saved % ("'domestic'", 'null'))
		tap(tab, chip('student_group', 'international'))
		wait_for(tab, saved % ("'international'", "'Vietnam'"))

		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"{find(box('nationality'))}.value === '베트남'")


def test_clearing_takes_two_taps(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		tab.js(
			"fetch('/api/profile', {method: 'PATCH', headers: {'content-type': 'application/json'}, body: JSON.stringify({entry_year: 1995})}).then((r) => r.status)"
		)
		open_profile(tab)
		wait_for(tab, f"{find(box('entry_year'))}.value === '1995'")
		type_into(tab, field('name'), '😀 smile')
		wait_for(tab, f"{find('.profile-badge')}.textContent === '😀'")
		tab.js(find('#clear-profile') + '.scrollIntoView()')
		tap(tab, '#clear-profile')
		assert tab.js(find('#clear-profile') + '.hasAttribute("data-armed")')
		assert tab.js(find('#clear-profile') + '.innerText.trim()') == 'Clear your profile?'
		assert stored(tab)['name'] == '😀 smile'
		tap(tab, '#clear-profile')
		wait_for(tab, f'{find("#clear-profile")}.hidden && {find(".profile-badge")}.hidden')
		wait_for(tab, "fetch('/api/profile').then((r) => r.json()).then((p) => p.name === null)")
		assert tab.js(find(field('name')) + '.value') == ''
		assert tab.js(find('#profile') + '.open')


def test_a_page_open_for_long_leaves_what_another_one_saved(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	other = {'department': '경영전공', 'interests': ['careers'], 'languages_spoken': ['Korean'], 'note': 'TOPIK 4'}
	elsewhere = f"fetch('/api/profile', {{method: 'PATCH', headers: {{'content-type': 'application/json'}}, body: {json.dumps(json.dumps(other))}}}).then((r) => r.status)"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		assert tab.js(elsewhere) == 200
		tap(tab, chip('year_of_study', '2'))
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Saved'")
		saved = stored(tab)
		assert {field: saved[field] for field in other} == other and saved['year_of_study'] == '2'
		assert tab.js(find(box('department')) + '.value') == 'Management'
		assert tab.js(find('#profile-note') + '.value') == 'TOPIK 4'

		assert tab.js(elsewhere.replace('careers', 'contests')) == 200
		tap(tab, chip('year_of_study', '2'))
		tab.js(find('#clear-profile') + '.scrollIntoView()')
		tap(tab, '#clear-profile')
		tap(tab, '#clear-profile')
		wait_for(tab, "fetch('/api/profile').then((r) => r.json()).then((p) => !p.note && !p.interests.length && !p.department)")


def test_the_page_opens_on_a_server_that_does_not_know_the_newer_fields(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})

	async def older(request):
		return JSONResponse({'name': 'Haneul', 'department': '영어학부', 'entry_year': 2024})

	app = server.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver, scope_check=False)
	app.state.keepers = ()
	app.router.routes.insert(0, Route('/api/profile', older))
	tab, _ = chrome
	with serve_app(app) as base:
		load(tab, base)
		open_profile(tab)
		assert tab.js(find(field('name')) + '.value') == 'Haneul'
		assert tab.js(find(box('department')) + '.value') == 'Division of English'
		assert tab.js("document.querySelectorAll('#profile .pick-token').length") == 0


def test_a_failed_load_disables_the_fields_and_sends_nothing(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	writes = []

	async def refuse(request):
		if request.method == 'PATCH':
			writes.append(await request.body())
		return JSONResponse({}, status_code=500)

	app = server.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver, scope_check=False)
	app.state.keepers = ()
	app.router.routes.insert(0, Route('/api/profile', refuse, methods=['GET', 'PATCH']))
	tab, _ = chrome
	with serve_app(app) as base:
		load(tab, base)
		tap_profile(tab)
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Could not load your profile.'")
		assert tab.js(find(field('name')) + ".matches(':disabled')")
		assert tab.js(find(chip('year_of_study', '1')) + ".matches(':disabled')")
		tab.js(f'{find("#profile")}.close()')
		settle(tab)
		assert writes == []


def test_a_failed_save_keeps_what_was_typed_and_the_next_close_sends_it(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		tab.js(
			"window.real = window.fetch; window.fetch = (url, options) => options?.method === 'PATCH' ? Promise.reject(new Error('offline')) : window.real(url, options); true"
		)
		type_into(tab, field('name'), 'Haneul')
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Could not save. Please try again shortly.'")
		assert tab.js(find(field('name')) + '.value') == 'Haneul'
		tab.js('window.fetch = window.real; true')
		tab.js(f'{find("#profile")}.close()')
		wait_for(tab, f'!{find(".profile-badge")}.hidden')
		assert stored(tab)['name'] == 'Haneul'
		assert tab.js(find('#menu-profile') + '.textContent') == 'HHaneul'
		assert tab.js(find('#menu-profile') + '.ariaLabel') == 'Profile, Haneul'


def test_the_window_fits_narrow_and_short_windows(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			for width, height in ((320, 480), (360, 740), (740, 360)):
				tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
				load(tab, base)
				submit(tab, 'Scholarships?')
				wait_for(
					tab,
					"!document.querySelector('#new-question').hidden && document.querySelectorAll('.feed > .answer').length === 1",
				)
				settle(tab)
				assert tab.js(
					"[...document.querySelectorAll('.bar button')].filter((b) => b.offsetWidth).every((b) => b.getBoundingClientRect().left >= 0 && b.getBoundingClientRect().right <= innerWidth)"
				), width
				open_profile(tab)
				box = tab.js(
					f'(() => {{ const r = {find("#profile")}.getBoundingClientRect(); return [r.left, r.right, r.bottom]; }})()'
				)
				assert box[0] >= 0 and box[1] <= width and box[2] <= height, (width, height, box)
				assert tab.js(f'{find("#profile")}.scrollWidth <= {find("#profile")}.clientWidth'), width
				small = tab.js(
					"[...document.querySelectorAll('#profile :is(.pick-box, [data-profile], [data-chip])')].filter((n) => n.getBoundingClientRect().height < 40).length"
				)
				assert small == 0
				type_into(tab, field('name'), 'W' * 27 + str(width))
				wait_for(tab, f"{find('#profile-status')}.textContent === 'Saved'")
				tab.js(f'{find("#profile")}.close()')
				tab.js("document.querySelector('#new-question').click()")
				wait_for(
					tab,
					"location.pathname === '/' && document.readyState === 'complete' && !!document.querySelector('.hero .intro')?.textContent.startsWith('Hi W')",
				)
				assert tab.js('document.documentElement.scrollWidth <= innerWidth'), width
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
