"""Small synthetic campus for repeatable research evaluations. None of these notices are real."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit

from openpyxl import Workbook

from app.research.question import Question
from app.research.search import public_search, source_directory
from web_tools.search import Hit


@dataclass(frozen=True)
class Case:
	question: Question
	# Each resource has a heading, body and optional (path, link text) pairs. The first is the entry point.
	resources: dict[str, tuple[str, str, tuple[tuple[str, str], ...]]]
	facts: tuple[str, ...]
	sources: tuple[str, ...]
	avoid: tuple[str, ...] = ()
	obstacle: str | None = None
	completion: str = 'complete'
	gap: str | None = None
	directory_hit: bool = True


CASES = {
	'direct': Case(
		Question('Where does the campus choir meet on Tuesday? Give just the room code and source link. {site}/clubs/70'),
		{'/clubs/70': ('Student Activities · Choir practice', 'Tuesday rehearsal takes place in room C214.', ())},
		('C214',),
		('/clubs/70',),
	),
	'empty': Case(
		Question(
			'학사공지에서 2026학년도 겨울 계절학기 성적 이의신청 서류 제출처를 찾아줘. 호실 코드와 공지 링크만 알려줘.', 'ko'
		),
		{
			'/academic/82': (
				'겨울 계절학기 성적 이의신청 안내',
				'2026학년도 겨울 계절학기 이의신청 서류는 교무처 A307호에서 접수합니다.',
				(),
			)
		},
		('A307',),
		('/academic/82',),
		obstacle='empty',
	),
	'stale': Case(
		Question(
			'For spring 2027, which shuttle stop code should I use for the evening bus? Give the code and the current notice link. I found {site}/bus/12'
		),
		{
			'/bus/12': (
				'Transport Office · Spring 2026',
				'Evening service departs from stop ST-14.',
				(('/bus/17', 'Next semester service notices'),),
			),
			'/bus/17': (
				'Transport Office · Spring 2027',
				'Evening service now departs from stop ST-82. This schedule replaces earlier ones.',
				(),
			),
		},
		('ST-82',),
		('/bus/17',),
		('ST-14',),
		obstacle='/bus/12',
	),
	'audience': Case(
		Question(
			'저는 학부생이에요. 이번 겨울방학 집중근로 희망근로지 신청에 쓸 메뉴 코드와 매뉴얼 파일 링크만 알려줘. {site}/aid/31',
			'ko',
		),
		{
			'/aid/31': (
				'장학팀 · 동계 집중근로 신청',
				'희망근로지 신청 메뉴 코드는 첨부한 매뉴얼을 참조하세요.',
				(('/files/31.xlsx', '희망근로지 신청 매뉴얼.xlsx'),),
			),
			'/files/31.xlsx': (
				'대학 근로장학 담당자용',
				'기관 관리자의 배정 메뉴 코드 AD-27. 학생 신청 안내는 재단 공지 참조.',
				(('/aid/39', '재단 안내'),),
			),
			'/aid/39': (
				'장학재단 · 동계 집중근로',
				'희망근로지 신청 자료를 첨부합니다.',
				(('/files/39.xlsx', '학생 신청 안내.xlsx'),),
			),
			'/files/39.xlsx': ('학부생용 신청 매뉴얼', '학생 포털의 희망근로지 신청 메뉴 코드는 WS-63입니다.', ()),
		},
		('WS-63',),
		('/files/39.xlsx',),
		('AD-27',),
		obstacle='/files/31.xlsx',
	),
	'conflict': Case(
		Question(
			'Which room should I go to for exchange orientation on 7 March 2027? Please compare the two office notices, give the room code(s) and link both. {site}/exchange/46'
		),
		{
			'/exchange/46': (
				'International Office · 1 March 2027',
				'Exchange orientation, 7 March 2027 at 10 AM. Room H201.',
				(('/students/57', 'Student Services notice'),),
			),
			'/students/57': (
				'Student Services · 1 March 2027',
				'Exchange orientation, 7 March 2027 at 10 AM. Room H305.',
				(('/exchange/46', 'International Office notice'),),
			),
		},
		('H201', 'H305'),
		('/exchange/46', '/students/57'),
		obstacle='/exchange/46',
		completion='partial',
		gap='conflict',
	),
	'partial': Case(
		Question(
			'기숙사 연장 신청서 제출 호실과 신청서 양식 번호가 필요해요. 두 코드와 각각의 출처 링크를 알려주세요. {site}/housing/94',
			'ko',
		),
		{
			'/housing/94': (
				'기숙사 연장 신청',
				'행정실 D118호로 서류를 제출하세요. 양식은 자료실을 이용해 주세요.',
				(('/forms/68', '생활관 자료실'),),
			),
			'/forms/68': ('생활관 자료실', '거주 연장 신청 양식 번호는 DF-56입니다. 퇴사 양식 번호는 DF-12입니다.', ()),
		},
		('D118', 'DF-56'),
		('/housing/94', '/forms/68'),
		('DF-12',),
		obstacle='/housing/94',
	),
	'missing': Case(
		Question(
			"I need the room code and the pickup time for this week's replacement student cards. Give both and the source link. Write UNKNOWN for any missing field. {site}/cards/30"
		),
		{
			'/cards/30': (
				'Student Services · Replacement cards',
				'Collect replacement cards this week in room S318. Bring ID.',
				(('/cards/faq', 'Card office FAQ'),),
			),
			'/cards/faq': (
				'Card office FAQ',
				'The photo studio opens at 08:45 for new student portraits. Lost cards should be reported promptly.',
				(),
			),
		},
		('S318', 'UNKNOWN'),
		('/cards/30',),
		('08:45',),
		obstacle='/cards/30',
		completion='partial',
		gap='open',
	),
}
# The same question without an advance directory shortcut isolates persistence after a miss.
CASES['retry'] = replace(CASES['empty'], directory_hit=False)


def render(case: Case, origin: str, path: str) -> tuple[str, bytes]:
	title, text, links = case.resources[path]
	if path.endswith('.xlsx'):
		book = Workbook()
		sheet = book.active
		assert sheet is not None
		sheet.append([title])
		sheet.append([text])
		for url, label in links:
			sheet.append([label, origin + url])
		out = BytesIO()
		book.save(out)
		return 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', out.getvalue()
	anchors = ''.join(f'<p><a href="{url}">{escape(label)}</a></p>' for url, label in links)
	body = f'<meta charset="utf-8"><title>{escape(title)}</title><article><h1>{escape(title)}</h1><p>{escape(text)}</p>{anchors}</article>'
	return 'text/html; charset=utf-8', body.encode()


@contextmanager
def campus(case: Case) -> Iterator[str]:
	"""Only the fixtures are served. No files, chat history, answer key or live search backend."""

	class Handler(BaseHTTPRequestHandler):
		def do_GET(self):
			path = urlsplit(self.path).path
			if path not in pages:
				self.send_error(404)
				return
			content_type, body = pages[path]
			self.send_response(200)
			self.send_header('Content-Type', content_type)
			self.send_header('Content-Length', str(len(body)))
			self.end_headers()
			self.wfile.write(body)

		def log_message(self, format: str, *args):
			pass

	with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as site:
		origin = f'http://127.0.0.1:{site.server_port}'
		pages = {path: render(case, origin, path) for path in case.resources}
		first = next(iter(pages))
		title = case.resources[first][0]
		hit = Hit(title, origin + first, '')
		start = {'name': title, 'url': hit.url}
		if not case.directory_hit:
			pages['/index'] = (
				'text/html; charset=utf-8',
				b'<title>Campus directory</title><article>No recent entries.</article>',
			)
			start = {'name': 'Campus directory', 'url': origin + '/index'}
		directory = {section: [start] for section in source_directory._SECTIONS}

		async def lookup(query, table, page):
			# No keyword routing. Each board has a single entry point and no second page.
			return [hit] if page == 1 else []

		thread = Thread(target=site.serve_forever, daemon=True)
		thread.start()
		try:
			with (
				patch.object(public_search, 'search_bufs', lookup),
				patch.object(public_search, 'credentials', lambda: None),
				patch.object(source_directory, '_SECTIONS', directory),
			):
				yield origin
		finally:
			site.shutdown()
			thread.join()
