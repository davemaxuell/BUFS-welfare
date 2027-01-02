"""Whom the student can ask when an answer stayed incomplete. The offices and their numbers are invented."""

from datetime import date

import pytest

from app.config import FRONTEND
from app.research.limits import RunLimits
from app.tools.public_sites import offices
from tests.support.research_world import World, answer, page

CONTACTS = (
	offices.Contact('학생처', '장학팀', '장학 업무', '', '본관 1층 F100', '051-000-1000', 'https://www.bufs.ac.kr/guide#wr_7'),
	offices.Contact(
		'학생처', '장학팀', '장학 업무', '교외장학금', '본관 1층 F100', '051-000-1002', 'https://www.bufs.ac.kr/guide#wr_7'
	),
)
MESSAGE = '안녕하세요. [이름]입니다. 접수 마감일을 알고 싶습니다.'


@pytest.fixture(autouse=True)
def guide(monkeypatch):
	monkeypatch.setattr(offices, '_guide', offices.Guide(date(2031, 1, 5), CONTACTS))


def referral(contact=2, message=MESSAGE, meaning='Hello. When does it close?'):
	return {'open_point': 'The closing date', 'contact': contact, 'message': message, 'meaning': meaning}


def world(monkeypatch, *, verdict='open', says=None):
	made = World(monkeypatch, {'notice': page('notice', 'Applications are open.')}, start={'open': [], 'searches': []})
	made.lead = lambda text, may_ask: answer('I could not confirm the date.', verdict=verdict, read_ids=[])
	made.others['Referral'] = lambda text: says if says is not None else referral()
	return made


def test_an_incomplete_answer_names_the_office_from_the_guide_of_the_university(monkeypatch):
	made = world(monkeypatch)
	result = made.drive()
	assert result['completion'] == 'partial'
	assert result['answer'] == 'I could not confirm the date.'
	assert result['ask'] == {
		'point': 'The closing date',
		'office': '장학팀',
		'task': '교외장학금',
		'place': '본관 1층 F100',
		'phone': '051-000-1002',
		'url': 'https://www.bufs.ac.kr/guide#wr_7',
		'checked': '2031-01-05',
		'message': MESSAGE,
		'meaning': 'Hello. When does it close?',
	}
	[asked] = made.agents('Referral')
	assert '2. 교외장학금' in asked.instructions and 'I could not confirm the date.' in asked.text
	assert '051-000' not in asked.instructions + asked.text


def test_a_complete_answer_asks_nobody(monkeypatch):
	made = World(monkeypatch, {'notice': page('notice', 'Open until 19 June.')}, start={'open': [], 'searches': []})
	made.hits = ['notice']
	made.start = {'open': [], 'searches': [{'check_id': 1, 'query': 'deadline', 'source': 'BUFS'}]}
	made.others['Referral'] = lambda text: pytest.fail('nothing was open')
	result = made.drive()
	assert result['completion'] == 'complete' and 'ask' not in result


def test_a_question_that_only_the_student_can_answer_names_no_office(monkeypatch):
	result = world(monkeypatch, verdict='needs_input').drive()
	assert result['completion'] == 'clarify' and 'ask' not in result


def test_no_office_is_shown_when_the_university_is_the_wrong_place_to_ask(monkeypatch):
	result = world(monkeypatch, says=referral(contact=None, message='', meaning='')).drive()
	assert result['completion'] == 'partial' and 'ask' not in result


@pytest.mark.parametrize('says', [referral(contact=9), {'contact': 1}, 'no JSON'])
def test_the_finished_answer_still_goes_out_with_a_link_to_the_guide_when_the_choice_fails(monkeypatch, says):
	result = world(monkeypatch, says=says).drive()
	assert result['answer'] == 'I could not confirm the date.'
	assert result['ask'] == {'guide': offices.GUIDE}


def test_nothing_is_asked_before_the_guide_was_read(monkeypatch):
	monkeypatch.setattr(offices, '_guide', None)
	made = world(monkeypatch)
	assert made.drive()['ask'] == {'guide': offices.GUIDE}
	assert not made.agents('Referral')


def test_an_answer_cut_short_by_time_still_shows_where_the_offices_are(monkeypatch):
	made = world(monkeypatch)
	made.delays['Step'] = made.delays['Reply'] = 5
	result = made.drive(limits=RunLimits(max_seconds=1))
	assert result['limit_reason'] == 'time'
	assert result['ask'] == {'guide': offices.GUIDE}


def test_a_number_or_an_address_of_a_person_is_taken_out_of_the_message(monkeypatch):
	said = '안녕하세요. 학번 20311234이고 메일은 someone@example.org입니다.'
	message = world(monkeypatch, says=referral(message=said)).drive()['ask']['message']
	assert '20311234' not in message and 'someone@example.org' not in message


def test_what_it_costs_to_choose_an_office_counts_for_the_question(monkeypatch):
	with_office = world(monkeypatch).drive()
	monkeypatch.setattr(offices, '_guide', None)
	without = world(monkeypatch).drive()
	assert with_office['tokens']['input'] == without['tokens']['input'] + 100
	assert with_office['cost_usd'] > without['cost_usd']


def test_the_page_knows_the_step_that_looks_for_an_office(monkeypatch):
	made = world(monkeypatch)
	made.drive()
	[step] = [line for line in made.events if isinstance(line, str) and line.startswith('Office: ')]
	assert f"'{step}'" in (FRONTEND / 'features/chat/wait-progress.js').read_text(encoding='utf-8')
