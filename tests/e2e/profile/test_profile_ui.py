"""The profile window in a real headless browser. Only the research driver is scripted."""

import json

import pytest
from starlette.responses import JSONResponse
from starlette.routing import Route

from app import main
from app.features.notices import routes as notices_routes
from tests.support.chat_page import idle_driver, local_chat, serve_app, submit, tap, wait_for
from tests.support.profile import box, chip, choose, find, load, open_profile, settle, stored, tap_profile

pytestmark = pytest.mark.browser


def field(name):
	return f'[data-profile="{name}"]'


def type_into(tab, selector, value):
	"""What typing and then leaving the field does."""
	tab.js(f"""(() => {{
		const field = {find(selector)};
		field.value = {json.dumps(value)};
		field.dispatchEvent(new Event('input', {{bubbles: true}}));
		field.dispatchEvent(new Event('change', {{bubbles: true}}));
	}})()""")


def test_a_profile_saves_itself_greets_by_name_and_rides_with_the_next_question(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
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
			'avatar_color': None,
			'avatar_icon': None,
			'department': '영어전공',
			'second_major': None,
			'entry_year': 2024,
			'expected_graduation': None,
			'year_of_study': '3',
			'enrollment_status': None,
			'academic_track': [],
			'student_group': 'international',
			'nationality': None,
			'visa_type': None,
			'housing': None,
			'commute_mode': None,
			'current_focus': [],
			'interests': [],
			'target_countries': [],
			'languages_spoken': [],
			'languages_to_learn': [],
			'language_tests': [],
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
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	shown = f'{find(box("nationality"))}.checkVisibility({{visibilityProperty: true}})'
	visa_shown = f'{find(box("visa_type"))}.checkVisibility({{visibilityProperty: true}})'
	face_flag = find('.profile-face .profile-flag')
	menu_flag = find('.menu-face .profile-flag')
	saved = "fetch('/api/profile', {cache: 'no-store'}).then((r) => r.json()).then((p) => p.student_group === %s && p.nationality === %s && p.visa_type === %s)"
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		assert not tab.js(shown) and not tab.js(visa_shown)
		assert tab.js(f'{face_flag}.hidden && {menu_flag}.hidden')
		tap(tab, chip('student_group', 'international'))
		wait_for(tab, f'{shown} && {visa_shown}')
		settle(tab)
		# Nationality and visa open directly above year of study, not below it.
		assert tab.js(
			'document.querySelector("#profile-nationality").getBoundingClientRect().bottom'
			' <= document.querySelector("#profile-year-label").getBoundingClientRect().top'
		)
		choose(tab, box('nationality'), 'viet')
		choose(tab, box('visa_type'), 'D-2')
		wait_for(tab, saved % ("'international'", "'Vietnam'", "'D-2'"))
		place = tab.js("PROFILE_CHOICES.countries.findIndex(([code]) => code === 'VN')")
		assert tab.js(f'!{face_flag}.hidden && !{menu_flag}.hidden')
		assert tab.js(f'getComputedStyle({face_flag}).backgroundPosition') == f'{place % 14 * -24}px {place // 14 * -16}px'

		tap(tab, chip('student_group', 'domestic'))
		wait_for(tab, f'!{shown} && !{visa_shown}')
		wait_for(tab, saved % ("'domestic'", 'null', 'null'))
		assert tab.js(f'{face_flag}.hidden && {menu_flag}.hidden')
		tap(tab, chip('student_group', 'international'))
		wait_for(tab, saved % ("'international'", "'Vietnam'", "'D-2'"))
		assert tab.js(f'!{face_flag}.hidden && !{menu_flag}.hidden')

		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"{find(box('nationality'))}.value === '베트남'")


def test_avatar_customization_and_academic_fields_save_cleanly(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		tap(tab, '#avatar-toggle')
		settle(tab)
		tap(tab, '[data-avatar-color="navy"]')
		tap(tab, '[data-avatar-icon="cap"]')
		wait_for(
			tab, "fetch('/api/profile').then((r) => r.json()).then((p) => p.avatar_color === 'navy' && p.avatar_icon === 'cap')"
		)
		badge_box = tab.js(
			'(() => { const r = document.querySelector(".profile-face .profile-badge").getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })()'
		)
		assert badge_box == [64, 64]
		assert tab.js('document.querySelector(".menu-face .profile-badge").dataset.color') == 'navy'
		tap(tab, '#avatar-toggle')
		settle(tab)
		choose(tab, box('second_major'), 'ai big')
		choose(tab, box('expected_graduation'), 'Feb 2028')
		tab.js('document.querySelector("#profile-status-label").scrollIntoView({block: "center"})')
		settle(tab)
		tap(tab, chip('enrollment_status', 'graduating'))
		tap(tab, chip('academic_track', 'teaching'))
		tab.js('document.querySelector("#profile-housing-label").scrollIntoView({block: "center"})')
		settle(tab)
		commute_shown = f'{find(chip("commute_mode", "shuttle"))}.checkVisibility({{visibilityProperty: true}})'
		assert not tab.js(commute_shown)
		tap(tab, chip('housing', 'commuting'))
		wait_for(tab, commute_shown)
		settle(tab)
		tap(tab, chip('commute_mode', 'shuttle'))
		tab.js('document.querySelector("#profile-focus-label").scrollIntoView({block: "center"})')
		settle(tab)
		tap(tab, chip('current_focus', 'graduation'))
		targets_shown = f'{find(box("target_countries"))}.checkVisibility({{visibilityProperty: true}})'
		assert not tab.js(targets_shown)
		tab.js('document.querySelector("#profile-interests-label").scrollIntoView({block: "start"})')
		settle(tab)
		tap(tab, chip('interests', 'study_abroad'))
		wait_for(tab, targets_shown)
		settle(tab)
		tab.js('document.querySelector("[data-pick=target_countries]").scrollIntoView({block: "center"})')
		settle(tab)
		choose(tab, box('target_countries'), 'japan')
		tab.js('document.querySelector("#profile-title").focus()')
		settle(tab)
		tab.js('document.querySelector("#profile-note-quick").scrollIntoView({block: "center"})')
		settle(tab)
		tap(tab, '[data-note-chip="0"]')
		wait_for(
			tab,
			"fetch('/api/profile').then((r) => r.json()).then((p) => p.second_major === 'AI빅데이터전공'"
			" && p.expected_graduation === '2028-02' && p.enrollment_status === 'graduating'"
			" && p.academic_track.includes('teaching') && p.commute_mode === 'shuttle'"
			" && p.current_focus.includes('graduation') && p.target_countries.includes('Japan')"
			" && p.note === 'Checking scholarship criteria')",
		)
		assert not tab.js(find('#profile-summary') + '.hasAttribute("data-empty")')
		assert 'Graduating' in tab.js(find('#profile-summary-text') + '.textContent')
		assert tab.js(find('#profile-note-count') + '.textContent').endswith('/ 200')
		# Switching off commuting clears commute_mode and folds it back.
		tab.js('document.querySelector("#profile-housing-label").scrollIntoView({block: "center"})')
		settle(tab)
		tap(tab, chip('housing', 'dormitory'))
		wait_for(tab, f'!{commute_shown}')
		wait_for(
			tab, "fetch('/api/profile').then((r) => r.json()).then((p) => p.housing === 'dormitory' && p.commute_mode === null)"
		)
		load(tab, base)
		wait_for(tab, 'document.querySelector(".menu-face .profile-badge").dataset.color === "navy"')
		open_profile(tab)
		assert tab.js(find(box('second_major')) + '.value') == 'AI Big Data'
		assert tab.js(find(box('expected_graduation')) + '.value') == 'Feb 2028'
		assert tab.js(find(chip('enrollment_status', 'graduating')) + '.getAttribute("aria-pressed")') == 'true'
		assert tab.js(find(chip('academic_track', 'teaching')) + '.getAttribute("aria-pressed")') == 'true'
		assert tab.js(find(chip('housing', 'dormitory')) + '.getAttribute("aria-pressed")') == 'true'
		assert tab.js(find(chip('current_focus', 'graduation')) + '.getAttribute("aria-pressed")') == 'true'


def test_interests_form_an_even_grid_and_count_selected_items(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		assert tab.js('document.querySelector(".profile-hint") === null')
		assert tab.js('document.querySelector("label[for=profile-note]").textContent') == 'Anything else the AI should know'
		assert tab.js(find('#profile-interests-count') + '.hidden')
		widths = tab.js(
			"[...document.querySelectorAll('#profile .profile-many button')].map((b) => Math.round(b.getBoundingClientRect().width))"
		)
		assert len(widths) == 12 and max(widths) - min(widths) <= 1
		tab.js('document.querySelector("#profile-interests-label").scrollIntoView({block: "start"})')
		settle(tab)
		tap(tab, chip('interests', 'scholarships'))
		tap(tab, chip('interests', 'ai_and_digital'))
		wait_for(tab, f"{find('#profile-interests-count')}.textContent === '2 selected'")
		assert not tab.js(find('#profile-interests-count') + '.hidden')
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"{find('#profile-interests-count')}.textContent === '2개 선택'")
		assert tab.js('document.querySelector("label[for=profile-note]").textContent') == 'AI가 알아 두면 좋은 점'


def test_clearing_takes_two_taps(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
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
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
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
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})

	async def older(request):
		return JSONResponse({'name': 'Haneul', 'department': '영어학부', 'entry_year': 2024})

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver, scope_check=False)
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
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	writes = []

	async def refuse(request):
		if request.method == 'PATCH':
			writes.append(await request.body())
		return JSONResponse({}, status_code=500)

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver, scope_check=False)
	app.state.keepers = ()
	app.router.routes.insert(0, Route('/api/profile', refuse, methods=['GET', 'PATCH']))
	tab, _ = chrome
	with serve_app(app) as base:
		load(tab, base)
		tap_profile(tab)
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Couldn’t load your profile.'")
		assert tab.js(find(field('name')) + ".matches(':disabled')")
		assert tab.js(find(chip('year_of_study', '1')) + ".matches(':disabled')")
		tab.js(f'{find("#profile")}.close()')
		settle(tab)
		assert writes == []


def test_details_that_did_not_come_can_be_asked_for_again(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	broken = [True]

	async def sometimes(request):
		return JSONResponse({}, status_code=500) if broken else JSONResponse({'name': 'Haneul'})

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver, scope_check=False)
	app.state.keepers = ()
	app.router.routes.insert(0, Route('/api/profile', sometimes, methods=['GET']))
	tab, _ = chrome
	with serve_app(app) as base:
		load(tab, base)
		tap_profile(tab)
		wait_for(tab, f'{find("#profile-lost")}.checkVisibility()')
		broken.clear()
		tab.js(f'{find("#profile-lost button")}.click()')
		wait_for(tab, f"{find(field('name'))}.value === 'Haneul'")
		assert not tab.js(find(field('name')) + ".matches(':disabled')")
		assert not tab.js(f'{find("#profile-lost")}.checkVisibility()')


def test_a_failed_save_keeps_what_was_typed_and_the_next_close_sends_it(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		open_profile(tab)
		tab.js(
			"window.real = window.fetch; window.fetch = (url, options) => options?.method === 'PATCH' ? Promise.reject(new Error('offline')) : window.real(url, options); true"
		)
		type_into(tab, field('name'), 'Haneul')
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Couldn’t save. Please try again in a moment.'")
		assert tab.js(find(field('name')) + '.value') == 'Haneul'
		tab.js('window.fetch = window.real; true')
		tab.js(f'{find("#profile")}.close()')
		wait_for(tab, f'!{find(".profile-badge")}.hidden')
		assert stored(tab)['name'] == 'Haneul'
		assert tab.js(find('#menu-profile') + '.textContent') == 'HHaneul'
		assert tab.js(find('#menu-profile') + '.ariaLabel') == 'Profile, Haneul'


def test_the_window_fits_narrow_and_short_windows(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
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
