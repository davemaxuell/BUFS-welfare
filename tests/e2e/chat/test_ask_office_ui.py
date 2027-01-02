"""Below an incomplete answer: whom to ask and what to say. The office, the room and the number are invented."""

import json

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, language, local_chat, submit, tap, wait_for

pytestmark = pytest.mark.browser

MESSAGE = '안녕하세요. 일본어융합학부 2학년 [이름]입니다.\n교외장학금 접수 마감일을 <b>알고</b> 싶습니다.'
ASK = {
	'point': 'The closing date',
	'office': '장학팀',
	'task': '근로장학금, 교외장학금',
	'place': '본관 1층 F100',
	'phone': '051-000-1002',
	'url': 'https://www.bufs.ac.kr/bbs/board.php?bo_table=tmp_info_webzine#wr_7',
	'checked': '2031-01-05',
	'message': MESSAGE,
	'meaning': 'Hello. I would like to know when applications close.',
}
CARD = '.ask-office'
text = f'document.querySelector("{CARD}").innerText'


def driver_with(ask):
	async def driver(question, steps, emit):
		done = {
			'type': 'done',
			'status': 'completed',
			'answer': 'I could not confirm the date.',
			'completion': 'partial',
			'success': False,
		}
		return done | ({'ask': ask} if ask else {})

	return driver


@pytest.fixture
def no_notices(monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})


def test_a_student_sees_the_number_and_can_copy_the_message(chrome, tmp_path, no_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver_with(ASK)) as base:
		tab.send(
			'Browser.grantPermissions', permissions=['clipboardReadWrite', 'clipboardSanitizedWrite'], origin=base.rstrip('/')
		)
		tab.send('Emulation.setFocusEmulationEnabled', enabled=True)
		tab.goto(base, '!!document.querySelector("#ask-text")')
		language(tab, 'en')
		submit(tab, 'When does it close?')
		answers(tab, 1)
		shown = tab.js(text)
		for part in (
			'Ask the office in charge',
			'The closing date',
			'장학팀',
			'교외장학금',
			'본관 1층 F100',
			'Jan 5, 2031',
			ASK['meaning'],
		):
			assert part in shown
		assert tab.js('document.querySelector(".office-call").getAttribute("href")') == 'tel:0510001002'
		# What the model wrote is text, never markup.
		assert '<b>알고</b>' in shown and tab.js(f'!document.querySelector("{CARD} blockquote b")')

		tap(tab, '.office-copy')
		wait_for(tab, 'document.querySelector(".office-copy").innerText.includes("Copied")')
		assert tab.js('navigator.clipboard.readText()').replace('\r\n', '\n') == MESSAGE

		language(tab, 'ko')
		answers(tab, 1)
		assert '담당 부서에 물어보세요' in tab.js(text) and '[학번]은 직접' in tab.js(text)


def test_the_card_fits_a_narrow_phone_and_comes_back_with_the_saved_chat(chrome, tmp_path, no_notices):
	tab, _ = chrome
	tab.send('Emulation.setDeviceMetricsOverride', width=320, height=640, deviceScaleFactor=1, mobile=True)
	with local_chat(tmp_path / 'chat.sqlite', driver_with(ASK)) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		submit(tab, 'When does it close?')
		answers(tab, 1)
		tab.js('location.reload(); true')
		wait_for(tab, f'!!document.querySelector("{CARD}")')
		assert tab.js('document.documentElement.scrollWidth <= innerWidth')
		assert tab.js(f'document.querySelector("{CARD}").getBoundingClientRect().right <= innerWidth')
		low = tab.js(
			f'[...document.querySelectorAll("{CARD} .office-call, {CARD} button")].filter((el) => el.getBoundingClientRect().height < 44).length'
		)
		assert low == 0


def test_without_a_contact_only_the_guide_is_offered(chrome, tmp_path, no_notices):
	tab, _ = chrome
	guide = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=tmp_info_webzine'
	with local_chat(tmp_path / 'chat.sqlite', driver_with({'guide': guide})) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		language(tab, 'en')
		submit(tab, 'When does it close?')
		answers(tab, 1)
		assert tab.js(f'document.querySelector("{CARD} a").href') == guide
		assert tab.js(f'!document.querySelector("{CARD} button") && !document.querySelector(".office-call")')


@pytest.mark.parametrize('address', ['javascript:alert(1)', ''])
def test_an_address_that_is_no_link_is_never_one(chrome, tmp_path, no_notices, address):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver_with(ASK | {'url': address})) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		submit(tab, json.dumps('When?'))
		answers(tab, 1)
		assert tab.js(f'[...document.querySelectorAll("{CARD} a")].map((link) => link.protocol)') == ['tel:']
