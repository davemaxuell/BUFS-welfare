"""One way to write a day and an hour, on every screen and in both languages."""

import json
from datetime import date

import pytest

from tests.support.chat_page import idle_driver, local_chat, open_home
from tests.support.notices import freeze

pytestmark = pytest.mark.browser


def test_a_day_and_an_hour_have_one_form_and_the_year_shows_only_when_it_is_another_one(chrome, tmp_path):
	written = {
		"plain('2027-01-05')": ('1월 5일', 'Jan 5'),
		"plain('2026-12-31')": ('2026년 12월 31일', 'Dec 31, 2026'),
		"day('2027-01-05')": ('1월 5일 (화)', 'Tue, Jan 5'),
		"day('2028-02-29')": ('2028년 2월 29일 (화)', 'Tue, Feb 29, 2028'),
		"hour('00:05')": ('오전 12:05', '12:05 AM'),
		"hour('09:00')": ('오전 9:00', '9:00 AM'),
		"hour('12:00')": ('오후 12:00', '12:00 PM'),
		"hour('23:59')": ('오후 11:59', '11:59 PM'),
		"hour('24:00')": ('밤 12:00', 'midnight'),
		"moment('2027-01-05', '17:00')": ('1월 5일 (화) 오후 5:00', 'Tue, Jan 5 at 5:00 PM'),
		"moment('2027-01-05', null)": ('1월 5일 (화)', 'Tue, Jan 5'),
		"span('2027-01-11', '2027-01-15')": ('1월 11일 ~ 15일', 'Jan 11 – 15'),
		"span('2026-12-28', '2027-01-15')": ('12월 28일 ~ 1월 15일', 'Dec 28 – Jan 15'),
	}
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		freeze(tab, date(2027, 1, 2), 9)
		for place, lang in enumerate(('ko', 'en')):
			tab.js(f'state.lang = {json.dumps(lang)}; true')
			assert {call: tab.js(f'dateWords.{call}') for call in written} == {
				call: words[place] for call, words in written.items()
			}
