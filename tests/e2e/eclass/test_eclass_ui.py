"""The e-Class card in the real chat page, with a made-up student and a scripted model. No network and no paid calls."""

import json
from datetime import datetime, timedelta

import pytest

from app import main
from app.core.clock import KST
from app.features.eclass import demo
from app.features.eclass.bridge import DemoEclass
from app.features.eclass.container.inside import Inside
from app.features.eclass.container.shapes import Course, Notice, Snapshot, Task
from app.features.eclass.flow import Eclass
from app.features.notices import routes as notices_routes
from tests.support.calendar import written_day, written_moment
from tests.support.chat_page import assert_absent_from_disk, click, serve_app, submit, visible, wait_for

pytestmark = pytest.mark.browser

QUESTION = {'ko': '이번 주에 뭐부터 해야 해?', 'en': 'What should I do first this week?'}


class Model:
	"""Cites the first line that is due tomorrow. Judges only the notices about classes and training."""

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		if schema.__name__ == 'Notes':
			verdicts = {
				'보강': ('Act', '보강에 가야 해요.', []),
				'이수': ('Act', '영상을 끝까지 봐 주세요.', []),
				'기말': ('Know', '', [{'day': on(9).date().isoformat(), 'time': '10:00', 'what': '기말시험'}]),
			}
			found = [
				(key, verdict) for key, text in data['notices'].items() for word, verdict in verdicts.items() if word in text
			]
			return schema(
				notices=[
					{'notice': int(key), 'matters': matters, 'gist': gist, 'dates': dates}
					for key, (matters, gist, dates) in found
				]
			)
		if schema.__name__ == 'PlannedDays':
			day = {'day': demo.presentation().isoformat(), 'time': '13:00', 'what': '발표회, 모두 참석'}
			return schema(plans=[{'plan': int(key), 'dates': [day]} for key in data['plans']])
		if schema.__name__ == 'Faults':
			return schema(gists=[], dates=[])
		if schema.__name__ == 'Plan':
			return schema(request='Coursework' if '써 줘' in data['question'] else 'Look', places=[{'number': 0, 'room': 'todo'}])
		if schema.__name__ == 'Reading':
			line = next((key for key, text in data['lines'].items() if '내일까지' in text or 'due tomorrow' in text), None)
			if line is None:
				return schema(result='Missing', evidence=[], reply='', places=[], open=[])
			return schema(result='Answer', evidence=[int(line)], reply='**섬마을의 노래**부터 보세요.', places=[], open=[])
		return schema(result='Supported', fault='')


class Browser(DemoEclass):
	"""The demonstration, with replies of e-Class that can go missing."""

	opened, closed, silent, unread, holds = 0, 0, False, '', None

	def __init__(self):
		super().__init__()

		async def get(path):
			return (500, None) if self.unread and self.unread in path else await demo.get(path)

		self.site = Inside(get, demo.fetch)

	async def open(self):
		self.opened += 1

	async def overview(self):
		return None if self.silent else self.holds or await super().overview()

	async def close(self):
		self.closed += 1


@pytest.fixture
def card(chrome, tmp_path, monkeypatch):
	"""Asks on the chat page and stops where the card asks for consent."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})

	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'eclass', 'portal_only': True, 'answer': 'e-Class.'}

	tab, _ = chrome
	browser = Browser()
	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Model(), portal_demo=True)
	app.state.keepers, app.state.eclass_factory = (), lambda: browser

	def ask(language='ko'):
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, f'[data-lang={language}]')
		wait_for(tab, f'document.documentElement.lang === "{language}"')
		submit(tab, QUESTION[language])
		wait_for(tab, '!!document.querySelector("#record-connect")')
		return tab, browser

	with serve_app(app) as base:
		yield ask
		tab.goto('about:blank')


def answered(tab):
	wait_for(tab, '!!document.querySelector(".eclass-reply #record-answer")')
	return tab.js('document.querySelector(".eclass-reply").innerText')


def titles(tab, selector):
	return tab.js(
		f'[...document.querySelectorAll({json.dumps(selector + " .eclass-what strong")})].map(item => item.textContent)'
	)


@pytest.mark.parametrize(
	'language, consent, board, source',
	[
		('ko', '최근 공지와 수업계획서를 읽고', 'e-Class 한눈에 보기', 'e-Class에서 확인한 내용'),
		('en', 'reads your recent notices and course plans', 'Your e-Class at a glance', 'From e-Class'),
	],
)
def test_after_consent_and_sign_in_the_list_and_the_answer_appear(card, tmp_path, language, consent, board, source):
	tab, browser = card(language)
	visible(tab, consent)
	assert not browser.opened
	tab.js('document.querySelector("#ask-text").focus()')
	click(tab, '#record-connect')
	visible(tab, board)
	assert '섬마을의 노래' in answered(tab)
	visible(tab, source)
	assert tab.js('document.activeElement.id') == 'ask-text'
	assert '섬마을의 노래 2' in titles(tab, '.eclass-board')
	# Every row and source leads to e-Class or to the school's course plan, in a tab of its own.
	wait_for(tab, 'document.querySelector("#eclass-weekly")?.hidden === false')
	links = tab.js('[...document.querySelectorAll("#portal-session a")].map(link => [link.origin, link.target, link.rel])')
	assert {tuple(link) for link in links} == {
		(origin, '_blank', 'noopener noreferrer') for origin in ('https://canvas.bufs.ac.kr', 'https://sugang.bufs.ac.kr')
	}
	click(tab, '#my-close')
	wait_for(tab, '!!document.querySelector(".portal-reopen") && !document.querySelector(".eclass-board")')
	assert browser.closed == 1
	assert_absent_from_disk(tmp_path, '섬마을'.encode())


def test_notices_that_need_something_come_first_and_unjudged_ones_say_so(card):
	tab, _ = card()
	click(tab, '#record-connect')
	wait_for(tab, '!!document.querySelector(".eclass-gist")')
	labels = tab.js(
		'[...document.querySelectorAll("#eclass-notices .eclass-notice summary")].map(row => row.innerText.split("\\n")[0])'
	)
	assert labels == ['할 일', '할 일', '알아두기', '미확인', '미확인']
	visible(tab, '확인하지 않은 공지가 2개')


def fits(tab):
	return tab.js('(card => card.scrollWidth <= card.clientWidth)(document.querySelector("#portal-session"))')


def test_classes_and_the_days_that_a_notice_or_a_plan_names_stand_in_one_list(card):
	tab, _ = card()
	tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
	click(tab, '#record-connect')
	wait_for(tab, '[...document.querySelectorAll("#eclass-agenda strong")].some(item => item.textContent.includes("발표회"))')
	days = tab.js("""[...document.querySelectorAll('#eclass-agenda .eclass-day:not(#eclass-anytime)')].map(day => [
		day.querySelector('.eclass-date').textContent, [...day.querySelectorAll('.eclass-row')].map(row => row.textContent)])""")
	shown = {date.split(' · ')[1]: rows for date, rows in days}
	assert [date for date, _ in days][0].split(' · ')[0] in ('오늘', '내일', *(f'D-{n}' for n in range(2, 7)))
	(moved,) = [row for row in shown[written(demo.MAKEUP, 'ko')] if '보강' in row]
	assert moved.startswith('18:00') and f'보강 · 원래 {written(2, "ko")}' in moved
	assert any(row.startswith('10:00') and '기말시험' in row and '공지 · 바다와 문화' in row for row in shown[written(9, 'ko')])
	# The online lesson of this week stands beside its class, or alone when that class is moved to the next week or over.
	assert '온라인 강좌 1' in tab.js('document.querySelector("#eclass-agenda").textContent')
	planned = written((demo.presentation() - TODAY.date()).days, 'ko')
	assert any('발표회, 모두 참석' in row and '수업계획서 · 바다와 문화' in row for row in shown[planned])
	# The nearest two days are open, and the others unfold.
	assert tab.js('document.querySelectorAll("#eclass-agenda > .eclass-day:not(#eclass-anytime)").length') == 2
	assert tab.js('!document.querySelector("#eclass-far").open') and fits(tab)
	tab.send('Emulation.clearDeviceMetricsOverride')


def test_the_plan_of_this_and_the_next_week_unfolds_and_an_exam_period_stays_in_sight(card):
	tab, _ = card()
	click(tab, '#record-connect')
	wait_for(tab, 'document.querySelector("#eclass-weekly")?.hidden === false')
	assert tab.js('document.querySelector(".eclass-event").innerText').endswith('(금) 기말고사')
	heads = tab.js('[...document.querySelectorAll("#eclass-weekly > details > summary")].map(item => item.innerText.trim())')
	assert heads == ['이번 주 수업 계획 1', '다음 주 수업 계획 1']
	click(tab, '#eclass-next-week > summary')
	click(tab, '#eclass-next-week .eclass-notice > summary')
	visible(tab, '비고: 발표회')
	assert tab.js('document.querySelector("#eclass-next-week .eclass-body a").host') == 'sugang.bufs.ac.kr' and fits(tab)


def test_a_course_plan_that_was_not_read_or_not_checked_is_named(card, monkeypatch):
	given = Model.structured

	async def silent(self, messages, schema, **options):
		return None if schema.__name__ == 'PlannedDays' else await given(self, messages, schema, **options)

	monkeypatch.setattr(Model, 'structured', silent)
	tab, _ = card()
	click(tab, '#record-connect')
	visible(tab, '확인하지 못했어요. 직접 봐 주세요: 바다와 문화')
	assert '발표회' not in tab.js('document.querySelector("#eclass-agenda").innerText')


def test_a_class_without_class_days_is_named_under_the_coming_ones(card, monkeypatch):
	given = demo._timetable

	def without():
		found = given()
		for week in found[demo.HARBOR]:
			for lesson in week['lessons']:
				lesson.update(class_date=None, class_start_time=None, class_end_time=None)
		return found

	monkeypatch.setattr(demo, '_timetable', without)
	tab, _ = card()
	click(tab, '#record-connect')
	visible(tab, 'e-Class에 수업 날짜가 없어서 여기에 나오지 않는 과목이에요: ')


def test_a_notice_with_a_day_that_could_not_be_confirmed_says_so(card, monkeypatch):
	given = Model.structured

	async def wrong(self, messages, schema, **options):
		found = await given(self, messages, schema, **options)
		if schema.__name__ != 'Notes':
			return found
		day = {'day': '2031-01-01', 'time': '', 'what': '시험'}
		return schema(notices=[{**note.model_dump(), 'dates': [day]} for note in found.notices])

	monkeypatch.setattr(Model, 'structured', wrong)
	tab, _ = card()
	click(tab, '#record-connect')
	visible(tab, '확인하지 못한 날짜가 있어요. 공지를 직접 읽어 주세요.')


def test_unread_messages_are_listed_and_a_silent_inbox_says_so(card):
	tab, browser = card()
	click(tab, '#record-connect')
	visible(tab, '읽지 않은 메시지')
	assert titles(tab, '#eclass-messages') == ['과제 마감 알림', '현장 답사 준비 안내']
	wait_for(tab, '!document.querySelector("#eclass-refresh").disabled')
	browser.unread = '/conversations'
	click(tab, '#eclass-refresh')
	visible(tab, '받은 메시지를 다 읽지 못했어요')


def test_a_part_that_could_not_be_read_is_said_on_the_list_and_under_the_answer(card):
	tab, browser = card()
	browser.unread = '/courses/102/assignments'
	click(tab, '#record-connect')
	assert '생활 글쓰기 02분반 · 과제' in answered(tab)
	warning = tab.js('document.querySelector(".eclass-board .record-warning").innerText')
	assert '생활 글쓰기 02분반 과제' in warning


def test_when_eclass_does_not_answer_a_refresh_the_earlier_list_stays(card):
	tab, browser = card()
	click(tab, '#record-connect')
	answered(tab)
	before = titles(tab, '.eclass-board')
	browser.silent = True
	click(tab, '#eclass-refresh')
	visible(tab, '아까 확인한 내용을 그대로')
	assert titles(tab, '.eclass-board') == before
	browser.silent = False
	wait_for(tab, '!document.querySelector("#eclass-refresh").disabled')
	click(tab, '#eclass-refresh')
	wait_for(tab, '!document.querySelector(".eclass-stale")')


PLAN = 'https://sugang.bufs.ac.kr/MRD/EnrollTotalLectureSchedule_RD.aspx?year=2000&gyogwamokCd=DEMO0000'
# A table row of a file and a very long word, neither of which may push the card wider.
LINES = '평가 방법 | 중간시험 30 | 기말시험 30 | 과제 25 | 출석 15\n가상교재' + 'abcdefghij' * 20


def test_a_source_outside_eclass_is_not_called_eclass_and_keeps_its_lines(card, monkeypatch):
	given = Eclass._reply

	def reply(said, library):
		found = given(said, library)
		found['sources'].append({'text': LINES, 'source': '수업계획서', 'link': PLAN})
		return found

	monkeypatch.setattr(Eclass, '_reply', staticmethod(reply))
	tab, _ = card()
	tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
	click(tab, '#record-connect')
	answered(tab)
	click(tab, '.eclass-reply .record-sources summary')
	visible(tab, '원문 보기')
	links = tab.js("""[...document.querySelectorAll('.eclass-reply .record-fact a')].map(link =>
		[link.host, link.innerText, link.querySelector('use').getAttribute('href')])""")
	assert links == [['canvas.bufs.ac.kr', 'e-Class에서 보기', '#i-external'], ['sugang.bufs.ac.kr', '원문 보기', '#i-external']]
	assert tab.js('document.querySelector(".eclass-reply .record-sources summary").innerText') == '확인한 내용 · 2'
	shown = tab.js('[...document.querySelectorAll(".eclass-reply .record-fact p")].at(-1).innerText')
	assert shown == LINES
	assert fits(tab)
	tab.send('Emulation.clearDeviceMetricsOverride')


def test_coursework_is_refused_and_the_earlier_answer_stays_above(card):
	tab, _ = card()
	click(tab, '#record-connect')
	answered(tab)
	submit(tab, '보고서 대신 써 줘')
	visible(tab, '과제나 퀴즈를 대신 풀거나')
	assert tab.js('document.querySelector(".portal-history").innerText').strip() == '섬마을의 노래부터 보세요.'


TODAY = datetime.now(KST).replace(hour=23, minute=59, second=0, microsecond=0)


def on(days, hour=23, minute=59):
	return (TODAY + timedelta(days=days)).replace(hour=hour, minute=minute)


def written(days, language, clock=''):
	"""A day as the page writes it, such as 3월 11일 (수) or Wed, Mar 11, and its hour."""
	return written_moment(on(days), clock, language) if clock else written_day(on(days), language)


def holding(*tasks, notices=(), closed=0):
	return Snapshot(
		taken=TODAY, courses=(Course(id=101, name='바다와 문화', term='연습'),), tasks=tasks, notices=notices, closed=closed
	)


def work(number, title, **facts):
	return Task(course=101, id=number, kind='assignment', title=title, how=('online_upload',), **facts)


def lecture(number, title, **facts):
	return Task(course=101, id=number, kind='video', title=title, place=f'{number}주차', attendance=True, **facts)


@pytest.mark.parametrize('language', ['ko', 'en'])
def test_every_section_shows_its_items_with_the_date_that_matters(card, language):
	tab, browser = card(language)
	browser.holds = holding(
		work(1, '늦은 과제', due=on(-2), closes=on(3)),
		lecture(2, '늦은 강의', due=on(-1), late=on(4), closes=on(9)),
		work(3, '이번 과제', due=on(5)),
		work(4, '놓친 과제', due=on(-4), closes=on(-4)),
		lecture(5, '끝난 강의', due=on(-3), closes=on(9)),
		work(6, '잠깐 열리는 퀴즈', opens=on(2, 10, 0), due=on(2, 11, 0)),
		work(7, '마감 없는 과제'),
		work(8, '오래된 과제', due=on(-40), closes=on(-40)),
	)
	click(tab, '#record-connect')
	wait_for(tab, '!!document.querySelector("#eclass-old")')
	rows = tab.js("""[...document.querySelectorAll('.eclass-board .eclass-row:has(.eclass-when)')].map(row => [
		row.closest('.eclass-part').querySelector('h4, summary').textContent, row.querySelector('strong').textContent,
		row.querySelector('.eclass-when').textContent])""")

	def at(days, clock='23:59'):
		return written(days, language, clock)

	def day(days):
		return written(days, language)

	expected = {
		'ko': [
			['늦었지만 아직 할 수 있어요 2', '늦은 과제', f'{at(3)}까지 낼 수 있어요'],
			['늦었지만 아직 할 수 있어요 2', '늦은 강의', f'{at(4)}까지 보면 지각'],
			['지금 할 일 1', '이번 과제', f'{at(5)}까지'],
			['최근 30일 동안 놓친 일 2', '끝난 강의', f'{day(-3)} 마감 · 지금 봐도 출석은 안 돼요'],
			['최근 30일 동안 놓친 일 2', '놓친 과제', f'{day(-4)} 마감'],
			['곧 열려요 1', '잠깐 열리는 퀴즈', f'{at(2, "10:00")} 열림 · {at(2, "11:00")} 마감'],
			['마감일 없이 열려 있어요 1', '마감 없는 과제', '마감일 없음'],
			['30일이 지난 항목 1', '오래된 과제', f'{day(-40)} 마감'],
		],
		'en': [
			['Late, but still possible 2', '늦은 과제', f'Accepted until {at(3)}'],
			['Late, but still possible 2', '늦은 강의', f'Counts as late until {at(4)}'],
			['To do now 1', '이번 과제', f'Due {at(5)}'],
			['Missed in the last 30 days 2', '끝난 강의', f'Was due {day(-3)}. Watching no longer counts'],
			['Missed in the last 30 days 2', '놓친 과제', f'Was due {day(-4)}'],
			['Opening soon 1', '잠깐 열리는 퀴즈', f'Opens {at(2, "10:00")} · Due {at(2, "11:00")}'],
			['Open without a deadline 1', '마감 없는 과제', 'No deadline'],
			['More than 30 days ago 1', '오래된 과제', f'Was due {day(-40)}'],
		],
	}
	assert rows == expected[language]


@pytest.mark.parametrize(
	'tasks',
	[(), (work(1, '마감 없는 과제'),), (work(1, '아직 받는 과제', due=on(-33)),)],
	ids=['nothing', 'undated', 'late-for-long'],
)
def test_no_deadline_ahead_is_not_called_nothing_to_do(card, tasks):
	tab, browser = card()
	browser.holds = holding(*tasks, closed=1)
	click(tab, '#record-connect')
	visible(tab, '지금 열려 있는 과제나 강의 중에 마감이 남은 것은 없어요. 수업 1개를 확인했어요.')
	visible(tab, '닫아 둔 수업 1개는 볼 수 없었어요')


def test_notices_that_gemini_never_read_are_not_called_unimportant(card, monkeypatch):
	tab, browser = card()
	told = [
		Notice(course=101, id=number, title=f'인사 {number}', text='반갑습니다.', posted=on(-number)) for number in range(1, 25)
	]
	told.append(Notice(course=101, id=25, title='시험 장소', text='A동 201호', posted=on(-26)))
	browser.holds = holding(notices=told)

	async def skipped(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		if schema.__name__ == 'Notes':
			return schema(notices=[{'notice': int(key), 'matters': 'Skip', 'gist': '', 'dates': []} for key in data['notices']])

	monkeypatch.setattr(Model, 'structured', skipped)
	click(tab, '#record-connect')
	visible(tab, '확인하지 않은 공지가 1개')
	assert '지금 챙겨야 할 공지는 없어요' not in tab.js('document.querySelector("#eclass-notices").innerText')
	assert tab.js('document.querySelector("#eclass-notices > ul").innerText').split('\n')[:2] == ['미확인', '시험 장소']


def test_denying_eclass_access_keeps_the_private_browser_closed(card):
	tab, browser = card('en')
	visible(tab, 'Allow access to e-Class?')
	assert 'Google Gemini' in tab.js("document.querySelector('bufs-permission [data-slot=scope]').innerText")
	assert 'never hand in work' in tab.js("document.querySelector('bufs-permission [data-slot=restrictions]').innerText")
	tab.js("document.querySelector('bufs-permission [data-action=deny]').focus()")
	assert tab.js('document.activeElement.dataset.action') == 'deny'
	tab.send('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
	tab.send('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
	wait_for(tab, "document.querySelector('#portal-session').hidden")
	assert not browser.opened
