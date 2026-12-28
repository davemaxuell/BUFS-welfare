"""Made-up classes in the shape that the portal prints them."""

import json
from dataclasses import dataclass, replace
from urllib.parse import parse_qs, urlsplit

from app.features.student_portal.reasoning import Access, Reading, Reply
from app.features.student_portal.research import Meant

from .portal import Planner, page

KEY = 'syllabus'
VAGUE = "What's Professor Michael's English speaking class like?"
LINES = [
	'과목코드 GCE107 · 분반 01 · 과목명 College English: Speaking A2 · 강의시간 월1,2 · 담당교수 마이클',
	'과목코드 GCE107 · 분반 02 · 과목명 College English: Speaking A2 · 강의시간 화1,2 · 담당교수 마이클',
]
LABELS = ['College English: Speaking A2 · 분반 01 · 월1,2 · 마이클', 'College English: Speaking A2 · 분반 02 · 화1,2 · 마이클']
WHICH = 'Which of these classes do you mean?'
ASK = {'move': 'ask', 'text': WHICH, 'choices': [1, 2], 'labels': LABELS}
PLAN = '교과목 개요 · Students hold weekly debates.'


def syllabus_page(*lines, **extra):
	return page(*lines, key=KEY, **extra)


class Talker(Planner):
	"""Also says what kind of request each message is."""

	def __init__(self, *moves, kinds=(), meant=(), intent='Class', **extra):
		super().__init__(*moves, **extra)
		self.meant = list(meant)
		self.source, self.kinds, self.intent = KEY, list(kinds), intent
		self.reading = Reading(result='Direct', evidence=[1], reply='The class holds weekly debates.')

	async def structured(self, messages, schema, **kwargs):
		if schema is Reply:
			self.inputs.append(('Reply', json.loads(messages[-1]['content'])))
			return Reply(kind=self.kinds.pop(0))
		if schema is Meant:
			self.inputs.append(('Meant', json.loads(messages[-1]['content'])))
			return Meant(meant=self.meant.pop(0))
		if schema is Access and self.intent:
			self.inputs.append(('Access', json.loads(messages[-1]['content'])))
			return Access(intent=self.intent)
		return await super().structured(messages, schema, **kwargs)


LIST = '/LESN/LESN2010.ASPX'
OFFERED = '/LESN/LESN6010.ASPX'
WINDOW = '/MRD/LESN/LESN2010P_RD.aspx'
PRINT_SERVICE = 'https://rdserver.bufs.ac.kr:8443/ReportingServer/service'
PHONE, EMAIL = '010-2222-3333', 'professor@example.test'
FIELDS = ('이수구분', '이수학년', '과목코드', '분반', '과목명', '학점', '강의시간', '담당교수', '평점', '강의계획서')
PARTS = ('출석', '중간고사', '기말고사', '퀴즈', '과제수행', '토의토론', '발표', '기타')


@dataclass(frozen=True)
class Class:
	code: str
	section: str
	name: str
	time: str
	professor: str
	rating: str = ''
	# One share per part of the grade, where None is a blank cell.
	grading: tuple = (20, 30, 30, None, 20, None, None, None)
	about: str = '이 과목은 해당 분야의 기초 개념을 배우고 사례로 익힙니다.'
	book: str = '강의 자료 배부'
	room: str = 'B201'


def _named():
	speaking = Class(
		'GCE107',
		'01',
		'College English: Speaking A2',
		'월1,2',
		'마이클',
		'4.31',
		(20, 20, 20, None, None, None, 40, None),
		'Students practise everyday conversation in small groups and give two short talks.',
		'Speak Out 2 (Pearson)',
		'C301',
	)
	yield speaking
	yield replace(
		speaking,
		section='02',
		time='화1,2',
		grading=(10, 25, 25, None, None, 15, 25, None),
		about='Students hold weekly debates on campus topics and record one interview.',
		room='C305',
	)
	yield replace(speaking, section='03', time='수2,3', grading=(20, 30, 30, None, None, None, 20, None), room='C307')
	yield replace(speaking, section='04', time='목3,4', professor='사라', rating='4.05')
	yield Class(
		'EEC305',
		'01',
		'영어토론입문',
		'토7,8',
		'에드몬드',
		'4.52',
		(20, 20, 20, None, None, None, 20, 20),
		'영어로 의견을 말하고 논리적으로 반박하는 연습을 합니다.',
		'NA',
		'D405',
	)
	yield Class(
		'BIG218',
		'01',
		'빅데이터개론',
		'화4,5,6',
		'박서준',
		'4.10',
		(20, 30, 30, None, 10, None, 10, None),
		'자료 수집, 그래프, 평균과 산포, 확률의 기초를 R 실습과 함께 배웁니다.',
		'R로 배우는 데이터 분석 (한빛출판)',
		'I217',
	)
	yield Class('BIG301', '01', '데이터베이스시스템', '목5,6,7', '김민재', '3.98', room='I301')
	yield Class('SPA110', '01', '스페인어회화(1)', '월3,4', '카를로스', '4.44', room='A110')
	yield Class('SPA110', '02', '스페인어회화(1)', '수3,4', '카를로스', '4.40', room='A112')
	for i, professor in enumerate(
		('이도윤', '최하준', '정예은', '한지우', '오서연', '강민석', '윤채원', '임건우', '송다은', '배현우', '서지훈', '문가영')
	):
		yield Class(
			'BUS101', f'{i + 1:02}', '경영학원론', f'{"월화수목금"[i % 5]}{i % 6 + 1},{i % 6 + 2}', professor, f'3.{60 + i}'
		)


def _filler():
	fields = '한국사 세계사 철학 윤리학 심리학 사회학 정치학 경제학 통계학 물리학 화학 생물학 천문학 지리학 인류학 미술사 음악사 관광학 무역학 회계학'.split()
	kinds = '입문 기초 심화 특강 실습 연구 이해 산책 탐구 세미나'.split()
	names = '김가온 이나래 박다솜 최라온 정마루 강바다 조아라 윤자람 장차오름 임하늘'.split()
	for i in range(1200):
		field, kind = fields[i % 20], kinds[i // 20 % 10]
		yield Class(
			f'GEN{100 + i // 6}',
			f'{i % 6 + 1:02}',
			f'{field}{kind}',
			f'{"월화수목금"[i % 5]}{i % 7 + 1}',
			names[i * 7 % 10],
			f'3.{i % 90 + 10}',
		)


_filled = list(_filler())
CLASSES = [*_filled[:700], *_named(), *_filled[700:]]


def rows(name='') -> str:
	found = [(i, c) for i, c in enumerate(CLASSES) if name in c.name or name in c.code]
	return ''.join(
		'<tr>'
		+ ''.join(f'<td>{v}</td>' for v in ('전공선택', '2', c.code, c.section, c.name, '3.0', c.time, c.professor, c.rating))
		+ f'<td><a href="javascript:show({i})">보기</a></td></tr>'
		for i, c in found
	)


def listing() -> str:
	head = ''.join(f'<th>{name}</th>' for name in FIELDS)
	return f"""<!doctype html><html lang="ko"><meta charset="utf-8"><body><div id="content">
<h2>수업계획서 / 수업평가 결과 조회</h2>
<table><tr><td>학년도</td><td><select><option>2025</option><option selected>2026</option></select></td>
<td>학기</td><td><select><option>1학기</option><option selected>2학기</option></select></td>
<td>과목명/코드</td><td><input type="text" id="name"></td></tr></table>
<button type="button" onclick="find()">조회</button>
<table id="list"><thead><tr>{head}</tr></thead><tbody>{rows()}</tbody></table></div>
<script>
const post = async data => (await fetch(location.href, {{ method: 'POST', body: new URLSearchParams(data) }})).text();
async function find() {{ document.querySelector('#list tbody').innerHTML = await post({{ name: document.querySelector('#name').value }}); }}
async function show(i) {{ window.open(await post({{ open: i }})); }}
</script></body></html>"""


def offered() -> str:
	"""The other list of the portal that names classes. It has rooms, but no rating and no syllabus."""
	head = ''.join(
		f'<th>{name}</th>' for name in ('이수학년', '분반', '과목코드', '과목명', '담당교수', '수업시간', '호실', '학점')
	)
	body = ''.join(
		'<tr>' + ''.join(f'<td>{v}</td>' for v in ('2', c.section, c.code, c.name, c.professor, c.time, c.room, '3.0')) + '</tr>'
		for c in CLASSES
	)
	return f"""<!doctype html><html lang="ko"><meta charset="utf-8"><body><div id="content"><h2>개설교과목 조회</h2>
<table><tr><td>학년도</td><td><select><option>2025</option><option selected>2026</option></select></td>
<td>학기</td><td><select><option>1학기</option><option selected>2학기</option></select></td></tr></table>
<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div></body></html>"""


def _sheets(c: Class) -> list[list[tuple]]:
	"""Words with their place on the sheet: left edge, top, width, text. A blank cell leaves nothing."""
	at = [235 + 53 * i for i in range(9)]
	shares = [(at[i], 860, 30, f'{share}%') for i, share in enumerate(c.grading) if share is not None]
	marks = [(at[i], 830, 30, 'O') for i, share in enumerate(c.grading) if share is not None]
	first = [
		(300, 60, 220, '2026학년도 2학기 수업계획서'),
		*(
			(80, 100, 60, '과목명'),
			(175, 100, 230, c.name),
			(420, 100, 60, '과목번호(분반)'),
			(520, 100, 90, f'{c.code}({c.section})'),
		),
		*((80, 130, 60, '담당교수'), (175, 130, 90, c.professor), (420, 130, 60, '수업시간'), (520, 130, 90, c.time)),
		*((80, 160, 60, '강의실'), (175, 160, 60, c.room), (420, 160, 60, '학점'), (520, 160, 30, '3.0')),
		*((80, 190, 90, '연락처 및 E-mail'), (190, 190, 110, PHONE), (420, 190, 160, EMAIL)),
		*((80, 260, 80, '교과목 개요'), (175, 260, 560, c.about)),
		*((300, 760, 90, '정기평가(%)'), (480, 760, 110, '수행기반 평가(%)'), (at[0], 775, 30, '출석'), (at[8], 775, 30, '계')),
		*((at[i] - 6, 788, 42, name) for i, name in enumerate(PARTS) if i),
		*((165, 830, 45, '사용여부'), *marks, (at[8], 830, 30, 'O')),
		*((165, 860, 45, '비율(%)'), *shares, (at[8], 860, 34, '100%')),
	]
	second = [
		*((80, 60, 160, '교재 및 참고자료'), (80, 90, 40, '서명'), (175, 90, 360, c.book)),
		(80, 140, 160, '주별수업계획'),
		*(
			word
			for w in range(1, 16)
			for word in ((80, 140 + 30 * w, 50, f'제{w}주'), (175, 140 + 30 * w, 300, f'{c.name} {w}단원'))
		),
	]
	return [first, second]


def syllabus(query: str) -> str:
	"""The viewer fills the whole page and draws one sheet at a time, after the print server has replied."""
	asked = parse_qs(query)
	c = next(c for c in CLASSES if [c.code, c.section] == [asked['code'][0], asked['section'][0]])
	return f"""<!doctype html><html lang="ko"><meta charset="utf-8"><body>
<ul class="viewer-toolbar"><li class="viewer-toolbar-item"><button title="앞 페이지로 이동">‹</button></li>
<li class="viewer-toolbar-item"><button title="뒷 페이지로 이동">›</button></li><li class="viewer-toolbar-item"><button title="저장">저장</button></li></ul>
<div id="page" style="position:relative;width:800px;height:1130px"></div>
<script>
const sheets = {json.dumps(_sheets(c), ensure_ascii=False)}; let now = 0;
const [back, next] = document.querySelectorAll('button');
function draw() {{
  document.querySelector('#page').innerHTML = sheets[now].map(([x, y, w, t]) =>
    `<div style="position:absolute;white-space:pre;left:${{x}}px;top:${{y}}px;width:${{w}}px;text-align:${{w > 100 ? 'left' : 'center'}};font:12px/14px sans-serif">${{t}}</div>`).join('');
  back.disabled = !now; next.disabled = now === sheets.length - 1;
}}
back.onclick = () => {{ now--; draw(); }}; next.onclick = () => {{ now++; draw(); }};
fetch('{PRINT_SERVICE}', {{ method: 'POST', body: 'x' }}).then(r => r.ok && draw());
</script></body></html>"""


def reply(method: str, url: str, data: str = '') -> str | None:
	"""What the made-up portal answers, or None for an address that it does not have."""
	address = urlsplit(url)
	if url == PRINT_SERVICE:
		return 'ok' if method == 'POST' else None
	if address.path.lower() == WINDOW.lower():
		return syllabus(address.query)
	if address.path.lower() == OFFERED.lower() and method == 'GET':
		return offered()
	if address.path.lower() != LIST.lower():
		return None
	if method != 'POST':
		return listing()
	asked = parse_qs(data)
	if 'open' in asked:
		c = CLASSES[int(asked['open'][0])]
		return f'{WINDOW}?year=2026&code={c.code}&section={c.section}'
	return rows(asked.get('name', [''])[0])
