"""Under an answer: the profile details it used, and the missing ones with their choices. In a real headless browser."""

import pytest

from app.features.notices import routes as notices_routes
from app.research.agents.goals import Goal
from tests.support.chat_page import answers, local_chat, submit, tap, wait_for
from tests.support.profile import box, find, load, press, settle, stored
from tests.support.profile import choose as pick

pytestmark = pytest.mark.browser

LAST = '.turn:last-child '


def text(tab, selector):
	return tab.js(find(selector) + '.innerText')


def visible(selector):
	return f'!!{find(selector)}?.checkVisibility()'


def choose(tab, word):
	tab.js(f"[...document.querySelectorAll('{LAST}.answer-tell button')].find((b) => b.textContent === '{word}').click()")


def chat(tmp_path, monkeypatch, missing, unknowns=()):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'standby': [], 'checking': False})
	asked = []

	async def driver(question, steps, emit):
		facts = question.profile.facts()
		asked.append((question.text, facts, question.retry))
		goal = Goal(objective='x', checks=['Credits?'], constraints=[], unknowns=list(unknowns), plan=[])
		emit(goal.model_copy(update={'profile_used': list(facts), 'profile_missing': missing}))
		return {'type': 'done', 'status': 'completed', 'completion': 'complete', 'success': True, 'answer': 'It depends.'}

	return local_chat(tmp_path / 'chat.sqlite', driver), asked


def test_one_tap_fills_the_missing_detail_and_asks_again(chrome, tmp_path, monkeypatch):
	server_, asked = chat(tmp_path, monkeypatch, ['entry_year'])
	tab, _ = chrome
	with server_ as base:
		load(tab, base)
		assert tab.js("document.documentElement.dataset.mode === 'student'")
		submit(tab, 'Credits to graduate?')
		answers(tab, 1)
		assert not tab.js(visible('.answer-basis'))
		assert 'Add your entry year' in text(tab, '.answer-tell')
		choose(tab, '2023')
		answers(tab, 2)
		assert asked == [('Credits to graduate?', {}, False), ('Credits to graduate?', {'entry_year': 2023}, True)]
		assert stored(tab)['entry_year'] == 2023
		assert text(tab, LAST + '.answer-basis') == 'Based on entered 2023'
		assert not tab.js("[...document.querySelectorAll('.answer-tell')].some((n) => n.checkVisibility())")


def test_two_missing_details_are_both_saved_before_it_asks_again(chrome, tmp_path, monkeypatch):
	server_, asked = chat(tmp_path, monkeypatch, ['student_group', 'department'], ['Which scholarship?'])
	tab, _ = chrome
	with server_ as base:
		load(tab, base)
		submit(tab, 'Scholarships?')
		answers(tab, 1)
		assert 'Which scholarship?' in text(tab, '.answer-tell')
		choose(tab, 'Domestic')
		wait_for(tab, "fetch('/api/profile').then((r) => r.json()).then((p) => p.student_group === 'domestic')")
		wait_for(tab, f'!{visible(LAST + ".tell-chips")}')
		assert len(asked) == 1
		pick(tab, LAST + '.answer-tell .pick input', 'english lang')
		answers(tab, 2)
		assert asked[1] == ('Scholarships?', {'department': '영어전공', 'student_group': 'domestic'}, True)
		assert text(tab, LAST + '.answer-basis') == 'Based on English Language · Domestic'


def test_the_line_opens_the_profile_and_a_correction_offers_a_new_search(chrome, tmp_path, monkeypatch):
	server_, asked = chat(tmp_path, monkeypatch, [])
	tab, _ = chrome
	with server_ as base:
		load(tab, base)
		tab.js(
			"fetch('/api/profile', {method: 'PATCH', headers: {'content-type': 'application/json'}, body: '{\"entry_year\": 2023}'})"
		)
		load(tab, base)
		submit(tab, 'Credits?')
		answers(tab, 1)
		assert not tab.js(visible('.answer-tell'))
		tap(tab, '.answer-basis')
		wait_for(tab, f'{find("#profile")}.open && !{find("#profile-fields")}.disabled')
		pick(tab, box('entry_year'), '2022')
		tab.js(f'{find("#profile")}.close()')
		wait_for(tab, visible('.tell-again'))
		assert len(asked) == 1 and text(tab, '.answer-basis') == 'Based on entered 2023'
		tab.js(f'{find(".tell-again")}.click()')
		answers(tab, 2)
		assert asked[1] == ('Credits?', {'entry_year': 2022}, True)
		assert text(tab, LAST + '.answer-basis') == 'Based on entered 2022'


def test_several_missing_interests_and_languages_are_saved_together(chrome, tmp_path, monkeypatch):
	server_, asked = chat(tmp_path, monkeypatch, ['interests', 'languages_to_learn'])
	tab, _ = chrome
	with server_ as base:
		load(tab, base)
		submit(tab, 'What could I join?')
		answers(tab, 1)
		choose(tab, 'Save')  # nothing chosen yet, so nothing happens
		choose(tab, 'Study abroad')
		choose(tab, 'Volunteering')
		choose(tab, 'Save')
		wait_for(tab, f'!{visible(LAST + ".tell-many")}')
		assert stored(tab)['interests'] == ['study_abroad', 'volunteering'] and len(asked) == 1
		for word in ('japan', 'viet'):
			pick(tab, LAST + '.answer-tell .pick input', word)
		assert (
			tab.js(f"[...document.querySelectorAll('{LAST}.pick-token')].map((n) => n.textContent).join()")
			== 'Japanese,Vietnamese'
		)
		assert stored(tab)['languages_to_learn'] == [] and len(asked) == 1
		tab.js(f"[...document.querySelectorAll('{LAST}.answer-tell .tell-save')].find((b) => b.checkVisibility()).click()")
		answers(tab, 2)
		assert asked[1][1] == {'interests': ['study_abroad', 'volunteering'], 'languages_to_learn': ['Japanese', 'Vietnamese']}
		assert text(tab, LAST + '.answer-basis') == 'Based on Study abroad, Volunteering · Japanese, Vietnamese'
		assert not tab.js(visible(LAST + '.tell-again'))


def test_a_major_left_half_written_waits_for_the_button(chrome, tmp_path, monkeypatch):
	server_, asked = chat(tmp_path, monkeypatch, ['department'])
	tab, _ = chrome
	field = LAST + '.answer-tell .pick input'
	with server_ as base:
		load(tab, base)
		submit(tab, 'Scholarships?')
		answers(tab, 1)
		assert not tab.js(visible(LAST + '.tell-save'))
		tab.js(f'{find(field)}.focus()')
		tab.send('Input.insertText', text='Law')
		tab.js("document.querySelector('#ask-text').focus()")
		wait_for(tab, visible(LAST + '.tell-save'))
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"document.documentElement.lang === 'ko' && {find(field)}.value === 'Law'")
		settle(tab)
		assert stored(tab)['department'] is None and len(asked) == 1
		tab.js(f'{find(LAST + ".tell-save")}.click()')
		answers(tab, 2)
		assert asked[1][1] == {'department': 'Law'}


def test_giving_up_a_major_under_an_answer_leaves_nothing_behind(chrome, tmp_path, monkeypatch):
	server_, asked = chat(tmp_path, monkeypatch, ['department'])
	tab, _ = chrome
	field = LAST + '.answer-tell .pick input'
	with server_ as base:
		load(tab, base)
		submit(tab, 'Scholarships?')
		answers(tab, 1)
		tab.js(f'{find(field)}.focus(); {find(LAST + ".pick-own")}.click()')
		tab.send('Input.insertText', text='Glob')
		press(tab, 'Escape', 27)
		assert tab.js(f'{find(field)}.value') == '' and not tab.js(visible(LAST + '.tell-save'))
		assert stored(tab)['department'] is None and len(asked) == 1
