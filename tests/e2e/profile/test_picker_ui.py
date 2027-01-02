"""The searchable fields of the profile window in a real headless browser."""

import json
import re

import pytest

from app import config
from app.features.notices import routes as notices_routes
from tests.support.chat_page import idle_driver, local_chat, tap, wait_for
from tests.support.chrome import slow_motion
from tests.support.profile import box, chip, choose, find, open_profile, press, settle, stored

pytestmark = pytest.mark.browser


@pytest.fixture
def window(chrome, tmp_path, monkeypatch):
	"""The profile window, open and in Korean."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		settle(tab)
		open_profile(tab)
		yield tab
		tab.send('Emulation.clearDeviceMetricsOverride')


def shown(name):
	"""The names in an open list, in order."""
	return f'[...document.querySelectorAll(\'#profile [data-pick="{name}"][data-pick] .pick-name\')].map((n) => n.textContent)'


def panel(name):
	return f'#profile [data-pick="{name}"] .pick-panel'


def is_open(name):
	return f'{find(panel(name))}.checkVisibility()'


def kept(tab, name, value):
	want = json.dumps(value, ensure_ascii=False)
	wait_for(tab, f"fetch('/api/profile').then((r) => r.json()).then((p) => JSON.stringify(p.{name}) === JSON.stringify({want}))")


def type_text(tab, name, text):
	tab.js(f'{find(box(name))}.focus(), {find(box(name))}.select()')
	tab.send('Input.insertText', text=text)


def test_a_country_is_found_while_it_is_being_typed_and_shows_its_flag(window):
	tab = window
	tap(tab, chip('student_group', 'international'))
	settle(tab)
	tap(tab, box('nationality'))
	wait_for(tab, f'{shown("nationality")}.length === 198')
	assert tab.js(shown('nationality'))[0] == '가나', 'in the order of the page language'
	for typed in ('인도네', '인도넷', 'indon'):
		tab.js(f'{find(box("nationality"))}.select()')
		tab.send('Input.insertText', text=typed)
		assert tab.js(shown('nationality')) == ['인도네시아'], typed
	press(tab, 'Enter', 13)
	kept(tab, 'nationality', 'Indonesia')
	assert tab.js(find(box('nationality')) + '.value') == '인도네시아'
	wait_for(tab, f'!{is_open("nationality")}')
	flag = find('#profile [data-pick="nationality"] .pick-box .pick-flag')
	place = tab.js("PROFILE_CHOICES.countries.findIndex(([code]) => code === 'ID')")
	assert tab.js(f'getComputedStyle({flag}).backgroundPosition') == f'{place % 14 * -24}px {place // 14 * -16}px'
	assert tab.js("fetch('/static/assets/flags.webp').then((r) => r.status)") == 200


def test_a_major_is_listed_by_college_and_one_that_is_not_listed_can_be_written(window):
	tab = window
	tap(tab, box('department'))
	wait_for(tab, is_open('department'))
	groups = tab.js("[...document.querySelectorAll('#profile .pick-group')].map((n) => n.textContent)")
	assert groups[:2] == ['유럽미주대학', '아시아대학'] and len(groups) == 7
	type_text(tab, 'department', '컴공')
	assert tab.js(shown('department')) == ['컴퓨터공학전공']
	press(tab, 'Enter', 13)
	kept(tab, 'department', '컴퓨터공학전공')

	type_text(tab, 'department', '법학과')
	assert tab.js(shown('department')) == []
	press(tab, 'Enter', 13)
	kept(tab, 'department', '법학과')

	tap(tab, box('department'))
	settle(tab)
	tap(tab, '#profile [data-pick="department"] .pick-own')
	wait_for(tab, f'document.activeElement === {find(box("department"))} && !{is_open("department")}')
	tab.js(f'{find(box("department"))}.select()')
	tab.send('Input.insertText', text='  예전 학과 ')
	assert stored(tab)['department'] == '법학과', 'it is not saved letter by letter'
	tab.js(f'{find("#profile-note")}.focus()')
	kept(tab, 'department', '예전 학과')


def test_leaving_half_a_search_keeps_the_choice_and_an_emptied_box_clears_it(window):
	tab = window
	choose(tab, box('department'), '경영')
	kept(tab, 'department', '경영전공')
	tab.js(f'{find(box("department"))}.select()')
	tab.send('Input.insertText', text='회')
	tab.js(f'{find("#profile-note")}.focus()')
	assert tab.js(find(box('department')) + '.value') == '경영전공' and stored(tab)['department'] == '경영전공'
	tab.js(f'{find(box("department"))}.focus(); {find(box("department"))}.select()')
	press(tab, 'Backspace', 8)
	tab.js(f'{find("#profile-note")}.focus()')
	kept(tab, 'department', None)


def test_escape_closes_the_list_and_then_the_window(window):
	tab = window
	tap(tab, box('department'))
	wait_for(tab, is_open('department'))
	press(tab, 'Escape', 27)
	wait_for(tab, f'!{is_open("department")}')
	assert tab.js(find('#profile') + '.open')
	press(tab, 'Escape', 27)
	wait_for(tab, f'!{find("#profile")}.open')


def test_languages_are_collected_and_taken_out_again(window):
	tab = window
	for word in ('한국', '일본', '베트남'):
		choose(tab, box('languages_to_learn'), word)
	kept(tab, 'languages_to_learn', ['Korean', 'Japanese', 'Vietnamese'])
	tokens = "[...document.querySelectorAll('#profile .pick-token')].map((n) => n.textContent)"
	assert tab.js(tokens) == ['한국어', '일본어', '베트남어'] and tab.js(is_open('languages_to_learn'))
	# Both the dropdown rows and the selected language pills carry their country flags (including KR after the 198 countries).
	assert tab.js("document.querySelectorAll('#profile [data-pick=languages_to_learn] .pick-token .pick-flag').length") == 3
	kr_place = tab.js('PROFILE_CHOICES.countries.length')
	assert (
		tab.js(
			"getComputedStyle(document.querySelector('#profile [data-pick=languages_to_learn] .pick-token .pick-flag')).backgroundPosition"
		)
		== f'{kr_place % 14 * -18}px {kr_place // 14 * -12}px'
	)
	assert tab.js(
		"document.querySelectorAll('#profile [data-pick=languages_to_learn] .pick-option .pick-flag').length"
	) == tab.js("document.querySelectorAll('#profile [data-pick=languages_to_learn] .pick-option').length")
	tab.js("document.querySelector('#profile .pick-token').click()")
	kept(tab, 'languages_to_learn', ['Japanese', 'Vietnamese'])
	press(tab, 'Backspace', 8)
	kept(tab, 'languages_to_learn', ['Japanese'])
	press(tab, 'Backspace', 8)
	kept(tab, 'languages_to_learn', [])
	assert tab.js(tokens) == []


@pytest.mark.parametrize(('width', 'height'), [(1280, 720), (360, 640)])
def test_the_whole_list_can_be_seen_when_it_opens_low_in_the_window(window, width, height):
	tab = window
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
	tab.js(f'{find(box("languages_to_learn"))}.scrollIntoView({{ block: "end" }})')
	settle(tab)
	tap(tab, box('languages_to_learn'))
	inside = f"""(() => {{
		const list = {find(panel('languages_to_learn'))}.getBoundingClientRect(), body = document.querySelector('.profile-body').getBoundingClientRect();
		return list.height > 200 && list.top >= body.top && list.bottom <= body.bottom + 1 && list.left >= 0 && list.right <= innerWidth;
	}})()"""
	wait_for(tab, inside)
	tab.send('Input.insertText', text='일본')
	press(tab, 'Enter', 13)
	wait_for(tab, f'{shown("languages_to_learn")}.length > 50 && {inside}')


def test_the_pick_glides_between_the_years_and_sits_still_when_the_window_opens(window):
	tab = window
	place = "document.querySelector('.profile-years .chip-pick').getBoundingClientRect().left"
	year = 'document.querySelector(\'.profile-years [value="{}"]\').getBoundingClientRect().left'
	tap(tab, chip('year_of_study', '1'))
	settle(tab)
	assert abs(tab.js(place) - tab.js(year.format(1))) < 1
	tab.js(
		f"""window.places = []; (function look() {{ places.push({place}); if (places.length < 60) requestAnimationFrame(look); }})()"""
	)
	with slow_motion(tab):
		tap(tab, chip('year_of_study', '4'))
		wait_for(tab, 'places.length === 60')
	places = tab.js('places')
	assert len({round(at) for at in places}) > 6 and places == sorted(places), 'it moves in steps one way'
	settle(tab)
	assert abs(tab.js(place) - tab.js(year.format(4))) < 1
	tab.js(f'{find("#profile")}.close()')
	settle(tab)
	tab.js("document.querySelector('#menu-profile').click()")
	assert tab.js("document.querySelector('.profile-years .chip-pick').getAnimations().length") == 0


def test_language_tests_accept_presets_with_flags_and_custom_scores(window):
	tab = window
	tab.js(f'{find(box("language_tests"))}.scrollIntoView({{ block: "center" }})')
	settle(tab)
	choose(tab, box('language_tests'), 'TOPIK 4')
	choose(tab, box('language_tests'), 'TOEIC 865')
	kept(tab, 'language_tests', ['TOPIK 4', 'TOEIC 865'])
	tokens = "[...document.querySelectorAll('#profile [data-pick=language_tests] .pick-token')].map((n) => n.textContent)"
	assert tab.js(tokens) == ['TOPIK 4급', 'TOEIC 865']
	assert tab.js("document.querySelectorAll('#profile [data-pick=language_tests] .pick-token .pick-flag').length") == 1


def test_every_choice_is_offered_once_and_can_be_stored():
	source = (config.FRONTEND / 'features/profile/profile-choices.js').read_text('utf-8')
	choices = json.loads(re.search(r'PROFILE_CHOICES = (\{.*\});', source, re.S)[1])
	majors = [major for college in choices['majors'] for major in college['majors']]
	languages = choices['languages']['taught'] + choices['languages']['other']
	tests = [item for group in choices['tests'] for item in group['items']]
	for names in (
		[major['ko'] for major in majors],
		[row[0] for row in choices['countries']],
		[row[2] for row in choices['countries']],
		[row[0] for row in languages],
		[row[1] for row in languages],
		[row[0] for row in tests],
	):
		assert len(names) == len(set(names)) and max(map(len, names)) <= 40
	valid_flags = {row[0] for row in choices['countries']} | {'KR'}
	assert all(not row[2] or row[2] in valid_flags for row in languages)
	assert all(not row[3] or row[3] in valid_flags for row in tests)


def keys(tab, text):
	"""Types letter by letter, as a keyboard does."""
	for letter in text:
		tab.send('Input.dispatchKeyEvent', type='keyDown', key=letter, text=letter)
		tab.send('Input.dispatchKeyEvent', type='keyUp', key=letter)


def test_every_letter_counts_from_the_first_one_and_after_a_choice(window):
	tab = window
	tap(tab, chip('student_group', 'international'))
	settle(tab)
	tab.js(f'{find(box("nationality"))}.focus()')
	keys(tab, 'indo')
	assert tab.js(find(box('nationality')) + '.value') == 'indo'
	press(tab, 'Enter', 13)
	kept(tab, 'nationality', 'Indonesia')
	keys(tab, 'viet')
	assert tab.js(find(box('nationality')) + '.value') == 'viet'
	press(tab, 'Enter', 13)
	kept(tab, 'nationality', 'Vietnam')

	choose(tab, box('department'), '경영전공')
	tab.send('Input.insertText', text='회계')
	press(tab, 'Enter', 13)
	kept(tab, 'department', '회계전공')


@pytest.mark.parametrize(
	('name', 'text', 'value'),
	[
		('department', '컴퓨터공학전공', '컴퓨터공학전공'),
		('department', '컴퓨터공학', '컴퓨터공학전공'),
		('department', '법학과', '법학과'),
		('department', '영어', None),
		('entry_year', '2024', 2024),
		('entry_year', '1980', None),
		('languages_spoken', '일본어', ['Japanese']),
	],
)
def test_leaving_without_enter_keeps_what_can_only_mean_one_thing(window, name, text, value):
	tab = window
	type_text(tab, name, text)
	tab.js(f'{find("#profile-note")}.focus()')
	settle(tab)
	kept(tab, name, value)
	assert not tab.js(is_open(name))


def test_escape_gives_back_the_major_that_was_being_replaced(window):
	tab = window
	choose(tab, box('department'), '영어전공')
	kept(tab, 'department', '영어전공')
	tap(tab, box('department'))
	settle(tab)
	tap(tab, '#profile [data-pick="department"] .pick-own')
	tab.send('Input.insertText', text='x')
	press(tab, 'Escape', 27)
	assert tab.js(find(box('department')) + '.value') == '영어전공' and tab.js(find('#profile') + '.open')
	tab.js(f'{find("#profile")}.close()')
	settle(tab)
	kept(tab, 'department', '영어전공')


def test_the_arrow_closes_an_open_list(window):
	tab = window
	arrow = '#profile [data-pick="department"] .pick-box > .icon'
	tap(tab, arrow)
	wait_for(tab, is_open('department'))
	settle(tab)
	tap(tab, arrow)
	wait_for(tab, f'!{is_open("department")}')
	settle(tab)
	assert not tab.js(is_open('department'))


def test_the_chosen_languages_stand_still_while_other_fields_change(window):
	tab = window
	for word in ('일본', '베트남'):
		choose(tab, box('languages_to_learn'), word)
	kept(tab, 'languages_to_learn', ['Japanese', 'Vietnamese'])
	press(tab, 'Escape', 27)
	settle(tab)
	tab.js("""window.started = 0; document.addEventListener('animationstart', (event) => event.target.matches('.pick-token, .pick-flag') && started++);
		document.querySelector('#profile .pick-token').focus();""")
	tab.js("document.querySelector('[data-chip=interests][value=careers]').click()")
	kept(tab, 'interests', ['careers'])
	assert tab.js("document.activeElement.matches('.pick-token')"), 'the focus stays where it was'
	tab.js(f'{find("#profile")}.close(); document.querySelector("#menu-profile").click()')
	settle(tab)
	assert tab.js('started') == 0


def test_the_ninth_language_is_refused_in_words_and_a_held_backspace_spares_the_rest(window):
	tab = window
	words = ('한국', '영어', '일본', '중국', '베트남', '프랑스', '독일', '스페인')
	for word in words:
		choose(tab, box('languages_spoken'), word)
	wait_for(tab, f'{find(box("languages_spoken"))}.placeholder === "8개까지 골랐어요"')
	assert (
		tab.js("document.querySelectorAll('#profile [data-pick=languages_spoken] .pick-option[aria-disabled=true]').length") > 50
	)
	type_text(tab, 'languages_spoken', '아랍')
	for _ in range(6):
		tab.send(
			'Input.dispatchKeyEvent', type='keyDown', key='Backspace', code='Backspace', windowsVirtualKeyCode=8, autoRepeat=True
		)
	assert tab.js("document.querySelectorAll('#profile .pick-token').length") == 8


def compose(tab, text):
	"""A syllable as a Korean keyboard shows it before it is finished."""
	tab.send('Input.imeSetComposition', text=text, selectionStart=len(text), selectionEnd=len(text))


def test_a_syllable_still_being_made_does_not_overwrite_the_pick(window):
	tab = window
	tap(tab, chip('student_group', 'international'))
	settle(tab)
	tap(tab, box('nationality'))
	settle(tab)
	tab.send('Input.insertText', text='인도')
	for part in ('ㄴ', '네'):
		compose(tab, part)
	tap(tab, '#profile [data-pick="nationality"] .pick-option')
	tab.send('Input.insertText', text='네')
	tab.js(f'{find("#profile-note")}.focus()')
	settle(tab)
	kept(tab, 'nationality', 'Indonesia')
	assert tab.js(find(box('nationality')) + '.value') == '인도네시아'

	type_text(tab, 'department', '경')
	compose(tab, '영')
	tap(tab, '#profile [data-pick="department"] .pick-option')
	tab.send('Input.insertText', text='회계')
	press(tab, 'Enter', 13)
	kept(tab, 'department', '회계전공')


@pytest.mark.parametrize('height', [360, 900])
def test_the_list_opens_with_the_chosen_row_in_view(window, height):
	tab = window
	choose(tab, box('department'), '경영전공')
	kept(tab, 'department', '경영전공')
	tab.js(f'{find("#profile-note")}.focus()')
	tab.send('Emulation.setDeviceMetricsOverride', width=740, height=height, deviceScaleFactor=1, mobile=False)
	settle(tab)
	tab.js(f'{find(box("department"))}.click()')
	settle(tab)
	seen = """(() => {
		const row = document.querySelector('#profile .pick-option[aria-selected="true"]').getBoundingClientRect(), list = document.querySelector('#profile [data-open] .pick-scroll').getBoundingClientRect();
		return row.top >= list.top && row.bottom <= list.bottom;
	})()"""
	assert tab.js(seen)


def test_major_and_second_major_lists_keep_details_readable_in_english_and_korean(window):
	tab = window
	tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=850, deviceScaleFactor=1, mobile=False)
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, "document.documentElement.lang === 'en'")
	settle(tab)

	# On desktop, Major and Double major / minor keep their 2-column inputs while their open lists span both columns.
	for field in ('department', 'second_major'):
		tap(tab, box(field))
		wait_for(tab, is_open(field))
		settle(tab)
		panel_fits = tab.js(f"""(() => {{
			const panel = document.querySelector('#profile [data-pick="{field}"] .pick-panel').getBoundingClientRect();
			const left = document.querySelector('#profile [data-pick="department"] .pick-box').getBoundingClientRect().left;
			const right = document.querySelector('#profile [data-pick="second_major"] .pick-box').getBoundingClientRect().right;
			return Math.abs(panel.left - left) <= 1 && Math.abs(panel.right - right) <= 1;
		}})()""")
		assert panel_fits, field
		press(tab, 'Escape', 27)
		wait_for(tab, f'!{is_open(field)}')
		settle(tab)

	def check_rows(field, max_height):
		problems = tab.js(f"""(() => {{
			const scroll = document.querySelector('#profile [data-pick="{field}"] .pick-scroll');
			const bad = [];
			if (scroll.scrollWidth > scroll.clientWidth + 1) bad.push(['overflow', scroll.scrollWidth, scroll.clientWidth]);
			for (const row of scroll.querySelectorAll('.pick-option')) {{
				const rect = row.getBoundingClientRect();
				if (rect.height > {max_height}) bad.push(['tall', row.querySelector('.pick-name').textContent, Math.round(rect.height)]);
				const small = row.querySelector('small');
				if (small.textContent) {{
					const name = row.querySelector('.pick-name').getBoundingClientRect();
					const sub = small.getBoundingClientRect();
					if (sub.top < name.bottom - 1) bad.push(['beside', row.querySelector('.pick-name').textContent, sub.top, name.bottom]);
					if (sub.width < rect.width * 0.5) bad.push(['narrow', small.textContent, Math.round(sub.width), Math.round(rect.width)]);
				}}
			}}
			return bad;
		}})()""")
		assert problems == [], (field, problems)

	for field in ('department', 'second_major'):
		tap(tab, box(field))
		wait_for(tab, is_open(field))
		check_rows(field, 96)
		# Keyboard navigation highlights the full stacked row.
		press(tab, 'ArrowDown', 40)
		press(tab, 'ArrowDown', 40)
		glow_matches = tab.js(f"""(() => {{
			const activeId = document.querySelector('#profile [data-pick="{field}"] input').getAttribute('aria-activedescendant');
			const row = document.getElementById(activeId);
			const glow = document.querySelector('#profile [data-pick="{field}"] .pick-glow');
			return glow.hasAttribute('data-on') && parseFloat(glow.style.getPropertyValue('--height')) === row.offsetHeight;
		}})()""")
		assert glow_matches, field
		# Search results show both college and division without squeezing either into a narrow column.
		type_text(tab, field, 'english')
		assert 'English Interpretation & Translation' in tab.js(shown(field))
		check_rows(field, 100)
		press(tab, 'Escape', 27)
		wait_for(tab, f'!{is_open(field)}')

	# Dark theme keeps subtitle contrast updated.
	tap(tab, box('department'))
	wait_for(tab, is_open('department'))
	light_sub = tab.js(
		"getComputedStyle(document.querySelector('#profile [data-pick=department] .pick-option small:not(:empty)')).color"
	)
	tab.js("document.querySelector('#theme-switch').click()")
	wait_for(tab, "document.documentElement.dataset.theme === 'dark'")
	dark_sub = tab.js(
		"getComputedStyle(document.querySelector('#profile [data-pick=department] .pick-option small:not(:empty)')).color"
	)
	assert dark_sub != light_sub
	tab.js("document.querySelector('#theme-switch').click()")
	wait_for(tab, "document.documentElement.dataset.theme === 'light'")
	press(tab, 'Escape', 27)

	# Korean browsing also stays compact and stacked.
	tab.js("document.querySelector('[data-lang=ko]').click()")
	wait_for(tab, "document.documentElement.lang === 'ko'")
	tap(tab, box('department'))
	wait_for(tab, is_open('department'))
	check_rows('department', 96)
	press(tab, 'Escape', 27)

	# Narrow mobile screen in English keeps every browse and search row readable without overflow.
	tab.send('Emulation.setDeviceMetricsOverride', width=320, height=568, deviceScaleFactor=1, mobile=True)
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, "document.documentElement.lang === 'en'")
	settle(tab)
	tap(tab, box('department'))
	wait_for(tab, is_open('department'))
	check_rows('department', 120)
	type_text(tab, 'department', 'english')
	check_rows('department', 130)
	press(tab, 'Escape', 27)
