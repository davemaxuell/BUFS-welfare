"""One portal page as the model may see it. Pure functions over what the browser described."""

import re
from collections import Counter
from functools import lru_cache
from unicodedata import normalize
from urllib.parse import unquote, urlsplit

from .catalog import REPORTS, Access, Report, page_at

PART_CHARS = 7000
PART_LINES = 120
LINE_CHARS = 500
LABEL_CHARS = 80
# The question of a form place can be a whole sentence, and its end can turn it around.
QUESTION_CHARS = 300
MAX_CONTROLS = 60
MAX_OPTIONS = 120
MAX_NOTICES = 6
MAX_TYPED = 40
# An answer the student gives for a form, such as a comment. A long place, such as a study plan, takes several paragraphs.
MAX_ANSWER = 500
MAX_LONG = 4000
# The most entries listed for the student before they send a form.
MAX_FILLED = 200
UNCHANGED = '눌러도 화면이 바뀌지 않았어요.'
ELSEWHERE = '이 버튼은 열 수 없는 다른 화면으로 이어져요.'
UNREAD_PRINT = '인쇄용 문서를 끝까지 읽지 못해 내용을 사용하지 않았어요.'
NOT_FOUND = '찾는 말이 모두 들어 있는 줄이 이 화면에 없어요.'
UNREAD_FILE = '이 파일의 글자를 읽지 못했어요. 파일은 직접 열어 볼 수 있어요.'
NO_SUCH_PAGE = '이 파일에 그런 쪽이 없어요.'
NEAREST_PAGE = '그 쪽에서 시작하는 글이 없어서 가장 가까운 쪽을 보여요. 앞쪽의 표가 이어지는 쪽일 수 있어요.'
# A part can start with the heading it continues, and hiding a value can lengthen a line.
REPLY_CHARS = PART_CHARS + 3 * LINE_CHARS

# Controls the reader adds itself to move within what it already opened.
MORE = 'more'
BACK = 'back'
FIND = 'find'
WHOLE = 'whole'
GOTO = 'goto'
ADDED = (MORE, BACK, FIND, WHOLE, GOTO)
READ_ON = '다음 내용 계속 읽기'
FIND_HERE = '이 화면 전체에서 찾기'
FIND_IN_FILE = '이 파일 전체에서 찾기'
SEE_ALL = '찾은 줄만 보지 않고 전체 보기'
GO_BACK = '이전 화면으로 돌아가기'
PORTAL = 'https://m.bufs.ac.kr'
# The kinds of file that can be read. What a file really is, its own bytes decide.
READABLE = ('.pdf', '.hwp', '.hwpx', '.docx', '.xlsx', '.pptx')
PAGE_KINDS = ('tab', 'button', 'link', 'choice', 'field', 'file')
KINDS = (*PAGE_KINDS, *ADDED)
# What a field of a form takes, when it is more than a short text.
TYPES = ('long', 'number', 'date', 'month', 'time', 'datetime-local')

DATE = re.compile(r'(?<!\d)((?:19|20)\d\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)')
# Facts about the person rather than their studies. Certificates space the letters out.
# The value sits beside the caption or in the next cell, sometimes after a postcode of its own.
# A caption may carry a bullet, a number or a required mark, and › leads from a group heading to its parts.
# This list stays short on purpose. What a page may reveal is decided by its access setting,
# and the student's own name and number are hidden by value wherever they appear.
_NAMES = '성명 이름 영문성명 영문이름 영문명 한자성명 한자명'.split()
_CAPTIONS = '성별 국적 생년월일 주민등록번호 외국인등록번호 여권번호 주소 예금주 계좌번호'.split()


def _spaced(names):
	return '|'.join(r'\s*'.join(name) for name in names)


# A bullet or a number before a caption.
_LEAD = r'(?:(?:\d\d?\.|[^\w\s·|›#])\s*)?'
_CAPTION = rf'{_LEAD}(?:{_spaced((*_NAMES, *_CAPTIONS))})(?![가-힣A-Za-z])'
# One caption is never the value of another. It means that the value between them is blank.
_NEXT = rf'(?! {_CAPTION})'


def _captioned(names):
	spaced = _spaced(names)
	return re.compile(
		rf'(?:^|(?<=[·|›] )){_LEAD}(?:{spaced})(?![가-힣A-Za-z])(?:\s*\([^)]*\))?(?:\s*[*※\])])?'
		rf'(?:[\s:]*+›[^·|]*+)?(?:[\s:]*·{_NEXT})?[\s:]*(?:\d{{5}}\s*·{_NEXT}\s*)?(?:[^·|]*› (?={_CAPTION})|([^·|]*))'
	)


NAMED = _captioned(_NAMES)
PERSONAL = _captioned((*_NAMES, *_CAPTIONS))
PRIVATE = (
	(re.compile(r'(?<![^\s@])[^\s@]+@[^\s@]+\.[^\s@]+'), '[이메일]'),
	(re.compile(r'(?<!\d)\(?0\d{1,2}\)?[-. ]?\d{3,4}[-. ]\d{4}(?!\d)'), '[전화번호]'),
	(re.compile(r'(?<!\d)\d{6}-\d[\d*]{6}'), '[번호]'),
	(re.compile(r'(?<!\d)\d(?:-?\d){8,}(?![\d원])'), '[번호]'),
	(re.compile(r'(?<![\d.,])\d{7,}(?![\d원])'), '[번호]'),
)

# Staff type their contacts in a syllabus by hand, with spaces, brackets, other dashes or only an extension, and a
# printed document can split them over boxes. These patterns are wide, so they are for such documents only.
_DASH = '[-‐-―−－]'
_GAP = '[^0-9a-z가-힣]'
_AREA = r'0(?:1[016-9]|[3-6][1-5]|[578]0)'
_AT = r'(?:[@＠]|[(\[{<_]at[)\]}>_]|\(?골뱅이\)?)'
_DOT = r'(?:\s?\.\s?|\s?[(\[{<]dot[)\]}>]\s?| dot )'
_DOMAIN = rf'[a-z0-9-]+(?:{_DOT}[a-z0-9-]+)*{_DOT}[a-z]{{2,}}'
_REACH = r'(?:내선|교내|구내|연락처|전화|휴대폰|핸드폰|☎|☏|(?<![a-z])(?:ext|tel|phone|h\.?p))'
STAFF = tuple(
	(re.compile(pattern, re.IGNORECASE), name)
	for pattern, name in (
		(rf'(?<![^\s@＠·|])[^\s@＠·|]*?(?:\s| · )?{_AT}(?:\s| · )?{_DOMAIN}', '[이메일]'),
		(rf'(?<![\w.+-])[\w.+-]+ at (?=\S*(?:\.ac\.kr|mail|naver|daum|nate|outlook)|\S+ dot ){_DOMAIN}', '[이메일]'),
		(r'(?<![\w.+-])[\w.+-]+[@＠](?:[\w.,-]+|(?=\s|$))', '[이메일]'),
		(r'(?:이메일|(?<![a-z])e-?mail)\s?[:：]\s?[a-z][\w.-]{3,}', '[이메일]'),
		(rf'\+\s?82{_GAP}{{0,3}}(?:0\)?)?{_GAP}?\d{{1,2}}{_GAP}{{0,3}}\d{{3,4}}{_GAP}{{1,3}}\d{{4}}(?!\d)', '[전화번호]'),
		(rf'(?<!\d)\(?0\d{{1,2}}\)?\s?(?:{_DASH}|\.)?\s?\d{{3,4}}\s?(?:{_DASH}|\.)\s?\d{{4}}(?!\d)', '[전화번호]'),
		(rf'(?<![\d-])\(?{_AREA}{_GAP}{{1,7}}\d{{3,4}}{_GAP}{{1,7}}\d{{4}}(?!\d)', '[전화번호]'),
		(rf'(?<![\d-])(?:{_AREA}|02(?={_DASH}))(?=[\d\s]{{0,16}}{_DASH})(?:\s?{_DASH}?\s?\d){{7,8}}(?!\d)', '[전화번호]'),
		(rf'(?<![\d-])(?:{_AREA}\)?{_DASH}\d{{3,4}}(?:{_DASH}|(?!\d))|02\)?{_DASH}\d{{3,4}}{_DASH}(?!\d))', '[전화번호]'),
		# Without an area code. A range of round amounts, such as 500-1000, and a span of years are not one.
		(
			rf'(?<![\d-])(?!\d+[05]0\s?{_DASH}\s?\d+[05]0(?!\d))(?!(?:19|20)\d\d\s?{_DASH})[2-9]\d{{2,3}}\s?{_DASH}\s?\d{{4}}(?![\d-])',
			'[전화번호]',
		),
		(r'(?<![\d.,-])[2-9]\d\d(?:\.|\s(?!(?:19|20)\d\d))\d{4}(?![\d.,-])', '[전화번호]'),
		(
			rf'{_REACH}[\s:：.)·]{{0,3}}(?:번호)?[\s:：.(·]{{0,3}}\d{{3,5}}(?!\d|\s?(?:년|학년|회|명|원|점|자|시간|석|통|개|%))',
			'[전화번호]',
		),
		(r'(?<!\d)\d{3,5}\s?[(\[]\s?(?:내선|교내|구내|ext)', '[전화번호] ('),
		(
			r'(?:카톡\s?(?:id|아이디)?|(?:카카오톡|kakao\s?talk|kakao)\s?(?:id|아이디|[:：]))[\s:：]{0,3}[a-z][\w.-]{2,}',
			'[메신저]',
		),
	)
)

# A bank account on a bill, with spaces, dots or dashes anywhere between its digits. A date is never a part of one.
_DAY = r'(?:19|20)\d\d\s?[-./]\s?\d{1,2}\s?[-./]\s?\d{1,2}(?!\d)'
ACCOUNT = re.compile(rf'(?<!\d)(?<!\d[-.,])(?!{_DAY})\d(?:[-‐-―−－.\s]{{0,3}}(?!{_DAY})\d){{8,}}(?!\d|,\d|\s?원)')


def names_in(lines: list[str]) -> set[str]:
	"""The student's name in Latin letters, learned from its caption. The portal header has only the Korean one."""
	# A name can also be a heading cell itself, right under its caption.
	texts = [text for line in lines for text in (line, line.replace(' › ', ' · '))]
	found = (value.strip() for text in texts for value in NAMED.findall(text))
	return {name for name in found if re.fullmatch(r"[A-Za-z][A-Za-z .,'-]{3,60}", name)}


def mask(text: str, public: bool = False, identity: tuple[str, ...] = ()) -> str:
	"""Hide who the student is and how to reach or pay them. Everything academic stays."""
	for own in sorted(identity, key=len, reverse=True):
		text = re.sub(re.escape(own), '[본인]', text, flags=re.IGNORECASE)
	if public:
		return text
	text = PERSONAL.sub('[개인정보] ', text).rstrip()
	text = DATE.sub(r'\1-\2-\3', text)
	for pattern, name in PRIVATE:
		text = pattern.sub(name, text)
	return text


def mask_lines(lines: list[str], public: bool = False, identity: tuple[str, ...] = ()) -> list[str]:
	"""Mask whole lines. A caption alone on its line belongs to the next one, because a blank or an input is marked."""
	hidden, waiting = [], False
	for line in lines:
		alone = not public and (found := PERSONAL.fullmatch(line)) is not None and not found[1]
		value = waiting and not alone and not line.startswith('# ')
		hidden.append('[개인정보]' if value else mask(line, public, identity))
		# A postcode comes before the rest of its address.
		waiting = alone or (value and re.fullmatch(r'\d{5}', line) is not None)
	return hidden


def without_accounts(text: str, report: Report) -> str:
	"""Hide where to pay on a bill. The student sees it on the page itself."""
	return ACCOUNT.sub('[번호]', DATE.sub(r'\1-\2-\3', text)) if report.accounts else text


def without_contacts(lines: list[str], report: Report, inner: bool) -> list[str]:
	"""Hide how to reach a member of staff in a printed document: what stands beside its caption, and what looks like it."""
	if not (inner and report.contacts):
		return lines
	names, after = _spaced(report.contacts), '|'.join(map(re.escape, report.after_contacts))
	beside = re.compile(rf'(^(?:{names})(?:[\s/,및]*(?:{names}))*[\s및]*· )(?!{after}).+?(?= · (?:{after})|$)', re.IGNORECASE)
	hidden = []
	for line in lines:
		line = beside.sub(r'\1[개인정보]', line)
		for pattern, name in STAFF:
			line = pattern.sub(name, line)
		hidden.append(line)
	return hidden


def split(line: str) -> list[str]:
	"""Break an overlong paragraph between words so that each piece can be cited."""
	pieces = []
	while len(line) > LINE_CHARS:
		cut = line.rfind(' ', LINE_CHARS // 2, LINE_CHARS)
		cut = cut if cut > 0 else LINE_CHARS
		pieces.append(line[:cut].strip())
		line = line[cut:].strip()
	return [*pieces, line] if line else pieces


def destination(href: str, here: str, limited: bool = False, windows: tuple[str, ...] = ()) -> str | None:
	"""The catalog entry that governs a link in the page, or None when it stays closed.

	Another known page opens only when it is a public guide. Any other personal page
	needs the student's approval. An unlisted page beside this one belongs to it. Asking
	this page for something else is a lookup, so a limited page leaves it to the student.
	"""
	try:
		url = urlsplit(href)
	except ValueError:
		return None
	if url.scheme != 'https' or url.netloc != 'm.bufs.ac.kr' or '%' in url.path:
		return None
	own = urlsplit(here).path.lower()
	path = url.path.lower()
	if path == own:
		return None if limited else ''
	if not path.endswith('.aspx'):
		return None
	if path in map(str.lower, windows):
		return ''
	if key := page_at(path):
		return key if REPORTS[key].public else None
	return '' if path.rsplit('/', 1)[0] == own.rsplit('/', 1)[0] else None


def file_at(href: str) -> str | None:
	"""The address of a file on the portal. One that carries a question or leads around the portal is none."""
	try:
		url = urlsplit(href)
		path = unquote(url.path, errors='strict')
	except ValueError:
		return None
	if (url.scheme, url.netloc, url.query, url.fragment) != ('https', 'm.bufs.ac.kr', '', '') or len(path) > 300:
		return None
	if not path.isprintable() or any(mark in path for mark in ('%', '\\', '..', '//', '?', '#')):
		return None
	return path if path.lower().endswith(READABLE) else None


def as_file(item: dict, public: bool) -> dict:
	"""A link to a file is called by the name of the file, because the page often says no more than download.

	On a personal page that name could be the student's, so there only the words of the page are kept.
	"""
	if item['kind'] not in ('link', 'file') or (path := file_at(item.get('href', ''))) is None:
		return item
	if not public:
		return {**item, 'kind': 'file'}
	name = normalize('NFC', path.rsplit('/', 1)[-1])
	label = item['label'] if name in item['label'] else f'{item["label"][: LABEL_CHARS // 2]} ({name})'
	return {**item, 'kind': 'file', 'label': label}


def as_form(report: Report, filling: bool) -> bool:
	"""Whether this page is opened as a form, to fill it in or to search the list on it."""
	return filling and report.access is Access.FILL


def restricted(report: Report, inner: bool, filling: bool = False) -> bool:
	"""Nobody has reviewed a page the catalog does not list, so it can only be read.

	A form the agent may fill in often opens as such a page. There the student sends it themselves.
	"""
	return not as_form(report, filling) and (inner or report.access is not Access.OPEN)


def usable(item: dict, here: str, limited: bool, windows: tuple[str, ...] = (), public: bool = False) -> bool:
	if item.get('locked'):
		return False
	if item['kind'] == 'file':
		# On a personal page a file could hold personal details that nobody has reviewed.
		return public and file_at(item.get('href', '')) is not None
	if item['kind'] == 'tab':
		return True
	if item['kind'] == 'link':
		return destination(item['href'], here, limited, windows) is not None
	return item['kind'] in ('button', 'choice', 'field') and not limited


def parts(lines: list[str], held: list[int] = (), room: int = MAX_CONTROLS) -> list[tuple[int, int]]:
	"""Cut a long page into readable parts, never in the middle of a line or away from its buttons."""
	cuts, start, size, buttons = [], 0, 0, 0
	for i, line in enumerate(lines):
		more = held[i] if held else 0
		if i > start and (size + len(line) > PART_CHARS or i - start >= PART_LINES or buttons + more > room):
			cuts.append((start, i))
			start, size, buttons = i, 0, 0
		size += len(line)
		buttons += more
	return [*cuts, (start, len(lines))]


def cells_under(names: list[str], line: str) -> tuple[str, ...]:
	"""A row of a table taken apart again by the names of its columns, or nothing when it does not follow them."""
	cells, last = [''] * len(names), -1
	for piece in line.split(' · '):
		# The reader puts the name before each value and leaves blank cells out. The longest name that fits is meant.
		fitting = [i for i in range(last + 1, len(names)) if names[i] and piece.startswith(names[i] + ' ')]
		if fitting:
			last = max(fitting, key=lambda i: (len(names[i]), -i))
			cells[last] = piece[len(names[last]) + 1 :]
		elif last < 0:
			return ()
		else:
			cells[last] += ' · ' + piece
	return tuple(cells)


def matching(lines: list[str], sought: str) -> list[int]:
	"""The lines that hold every word sought, as a person would find them. Spaces and capitals do not matter."""

	def plain(text):
		return ''.join(text.casefold().split())

	words = [plain(word) for word in sought.split()]
	return [i for i, line in enumerate(lines) if all(word in plain(line) for word in words)]


def fit(text: str, size: int, public: bool, identity: tuple[str, ...] = ()) -> str:
	"""Mask before cutting, so that no half of a name or number is left behind."""
	return mask(mask(text, public, identity)[:size], public)[:size].strip()


def writable(text: str, size: int, lines: bool = False) -> bool:
	"""Whether a text can be typed into a place. Only a long one takes more than one line."""
	return 0 < len(text) <= size and all(map(str.isprintable, text.split('\n') if lines else [text]))


def _account(match) -> str:
	"""In the student's own words, several terms, scores or hours can stand in a row like the parts of an account. The same goes for
	the numbers of classes, such as 205-1001, which have a dash of their own."""
	years = r'(?:19|20)\d\d'
	apart = match[0].split()
	if len(apart) > 1 and all(re.fullmatch(r'(?!\d{4}-\d{4})\d{2,4}-\d{1,4}', number) for number in apart):
		return match[0]
	return (
		'[번호]' if any(len(group) > 3 and not re.fullmatch(years, group) for group in re.findall(r'\d+', match[0])) else match[0]
	)


def withhold(text: str, amount: bool = False) -> str:
	"""Hide numbers and addresses in the student's own words. Their other words stay as they are."""
	text = DATE.sub(r'\1-\2-\3', text)
	# After the phone numbers, which look the same, and before the rules that would take out only a part of an account.
	for pattern, name in (*PRIVATE[:2], (ACCOUNT, _account), *PRIVATE[2 : -1 if amount else None]):
		text = pattern.sub(name, text)
	return text


def personal(text: str, amount: bool = False) -> bool:
	"""Whether a text holds a number or an address that only the student enters. A date in figures is none, and neither is an
	amount where one is asked for."""
	text = DATE.sub('', text)
	return withhold(text, amount) != text


# A long number, in whatever way it is spaced or grouped.
_BETWEEN = r'[-./,()· ]{0,3}'
_LONG = re.compile(rf'\d(?:{_BETWEEN}\d){{4,}}')
# The portal may write out the year, the month and the day of a date.
_DAYS = re.compile(r'(?<!\d)((?:19|20)\d\d)\D{0,3}(\d\d?)\D{0,3}(\d\d?)(?!\d)')
# Words that a list shows only the beginning of.
CUT_OFF = re.compile(r'(\s*(?:…|\.{3}))')
# The first letters of a long text find it again, also where a list shows only its beginning.
OPENING = 15


@lru_cache(maxsize=4)
def _hiding(own: frozenset[str]) -> re.Pattern | None:
	"""Everything the student typed in one pattern, however the portal writes it."""
	found = set()
	for value in {normalize('NFC', line).strip() for entry in own for line in entry.splitlines()}:
		for number in _LONG.findall(value):
			if re.fullmatch(r'20\d\d\D{0,3}(?:0?[1-9]|1[0-2])', number):
				# A term or a month.
				continue
			digits = _BETWEEN.join(filter(str.isdigit, number))
			found.add(rf'(?<!\d){digits}(?!\d)')
		for year, *rest in _DAYS.findall(value):
			found.add(rf'(?<!\d){year}' + ''.join(rf'\D{{1,3}}0?{int(part)}' for part in rest) + r'(?!\d)')
		letters = ''.join(filter(str.isalnum, value))
		# A year, a grade or a number of hours says nothing about who someone is.
		if letters.isdigit() or len(letters) < 2:
			continue
		if len(letters) > 40:
			# In a printed document it can go on over several lines, which break anywhere.
			whole = r'\s*'.join(map(re.escape, ''.join(value.split())))
			opening = r'[\W_]{0,3}'.join(letters[:OPENING])
			found.add(f'(?:{whole}|{opening}[^·|\n]*)')
			continue
		# Between the letters of a name, a space or a comma can come and go. What stands beside it can be left out. The unit of a
		# short number, such as 3학점, is no word of theirs.
		for text in {value, *re.split(r'[^\w\s]+|(?<!\d)\d{1,4}[^\W\d_]{1,3}(?![^\W_])|\d+', value)}:
			own_letters = ''.join(filter(str.isalnum, text))
			if len(own_letters) > 2:
				found.add(r'[\W_]{0,3}'.join(own_letters))
			elif len(own_letters) == 2:
				# Two letters are a part of too many other words.
				found.add(r'(?<![^\W_])' + r'\s?'.join(map(re.escape, text.split())))
	return re.compile('|'.join(sorted(found, key=len, reverse=True)), re.IGNORECASE) if found else None


def concealed(text: str, own) -> str:
	"""Hide what the student typed on the page themselves, however the portal spaces it."""
	pattern = _hiding(frozenset(own)) if own else None
	if not pattern:
		return text
	pieces = CUT_OFF.split(normalize('NFC', text))
	if len(pieces) > 1:
		starts = {''.join(filter(str.isalnum, normalize('NFC', line))).casefold() for entry in own for line in entry.splitlines()}
		# Every other piece is the mark itself.
		for i in range(0, len(pieces) - 1, 2):
			pieces[i] = _without_beginning(pieces[i], starts)
	return pattern.sub('[개인정보]', ''.join(pieces))


def _without_beginning(text: str, starts: set[str]) -> str:
	"""What a list cuts off is still the beginning of what was typed. A caption can stand before it."""
	cell = max(text.rfind('·'), text.rfind('|')) + 1
	words = text[cell:].split()[-OPENING * 2 :]
	for i in range(len(words)):
		letters = ''.join(filter(str.isalnum, ''.join(words[i:]))).casefold()
		if len(letters) > 3 and any(start.startswith(letters) for start in starts):
			return ' '.join([text[:cell].rstrip(), *words[:i], '[개인정보]']).strip()
	return text


def places(raw: dict) -> list[tuple]:
	"""What tells every control of a page apart: its section, its words, and which of several equal ones it is."""
	found, seen = [], Counter()
	for item in raw['controls']:
		section = next((line[2:] for line in reversed(raw['lines'][: item['at']]) if line.startswith('# ')), '')
		name = (section, item['kind'], item['label'])
		seen[name] += 1
		found.append((*name, seen[name]))
	return found


def _told(value: str, identity: tuple[str, ...] = ()) -> str:
	"""An entry in the list that only the student sees. They check an amount or a date there, so it stays in figures."""
	return value if re.fullmatch(r'\d{7,8}', value) else fit(value, MAX_ANSWER, False, identity)


def entered(raw: dict, made: dict[tuple, str], identity: tuple[str, ...]) -> list[dict]:
	"""What was filled in and still stands on the page, named so that the student finds it."""
	names = [(item['label'], item['kind']) for item in raw['controls']]
	found = []
	for place, item in zip(places(raw), raw['controls'], strict=True):
		if item['kind'] == 'choice':
			now = item['options'][item['selected']] if 0 <= item['selected'] < len(item['options']) else ''
		else:
			now = item.get('value', '')
		if not now or made.get(place) != now:
			continue
		label = item['label'] or item.get('row', '')
		if place[0] and names.count((item['label'], item['kind'])) > 1:
			label = f'{place[0]} · {label}'
		label, now = (''.join(filter(str.isprintable, ' '.join(text.split()))) for text in (label, now))
		value = _told(now, identity)
		if len(now) > MAX_ANSWER:
			value = value[: MAX_ANSWER - 1] + '…'
		found.append({'label': fit(label, LINE_CHARS, False, identity), 'value': value})
	return found[:MAX_FILLED]


def checked_entries(filled) -> list[dict] | None:
	"""The same list once more on the trusted side."""
	if not isinstance(filled, list) or len(filled) > MAX_FILLED:
		return None
	for item in filled:
		if not isinstance(item, dict) or item.keys() != {'label', 'value'}:
			return None
		if not _text(item['label'], LINE_CHARS) or not _text(item['value'], MAX_ANSWER):
			return None
	return [{'label': fit(item['label'], LINE_CHARS, False), 'value': _told(item['value'])} for item in filled]


def _cut(lines, near, always):
	room = MAX_CONTROLS - len(always)
	if room < MAX_CONTROLS // 3:
		# So many filters are always in view that cutting by buttons would leave a line or two per part.
		return parts(lines)
	held = [0] * len(lines)
	for at, _ in near:
		if at < len(lines):
			held[at] += 1
	return parts(lines, held, room)


def compose(
	raw: dict,
	key: str,
	here: str,
	*,
	part: int = 0,
	sought: str = '',
	nested: bool = False,
	inner: bool = False,
	entry: int = 0,
	turn: int = 0,
	born=(),
	notices=(),
	filling: bool = False,
) -> tuple[dict, list[dict]]:
	"""The page for the model, and beside it the same controls as the browser knows them."""
	limited = restricted(REPORTS[key], inner, filling)
	form = as_form(REPORTS[key], filling)
	public = REPORTS[key].public and not inner
	identity = tuple(raw['identity'])

	def printable(text):
		return without_accounts(''.join(filter(str.isprintable, text.replace('\n', ' '))), REPORTS[key])

	def clean(text, size):
		return fit(printable(text), size, public, identity)

	lines, moved, came = [], [], []
	for i, line in enumerate(mask_lines([printable(line) for line in raw['lines']], public, identity)):
		moved.append(len(lines))
		pieces = split(line)
		lines += pieces
		came += [born[i] if born else turn] * len(pieces)
	moved.append(len(lines))
	lines = without_contacts(mask_lines(lines, public), REPORTS[key], inner)

	near, always = [], []
	for index, item in enumerate(raw['controls']):
		placed = {**as_file(item, public), 'index': index}
		# A filter stays in view on every part, because it says what the page is set to.
		# The answers of a form belong to their own questions instead.
		if 'row' not in item or (item['kind'] in ('choice', 'field') and not form):
			always.append(placed)
		else:
			near.append((moved[item['at']], placed))
	long = len(cut := _cut(lines, near, always)) > 1
	# Only what the page shows after hiding can be found, so finding never confirms a hidden value.
	hits = matching(lines, sought) if sought else []
	if sought and not hits:
		notices = [*notices, NOT_FOUND]
	if hits:
		place = {old: new for new, old in enumerate(hits)}
		lines, came = [lines[i] for i in hits], [came[i] for i in hits]
		near = [(place[at], item) for at, item in near if at in place]
		cut = _cut(lines, near, always)
	part = min(part, len(cut) - 1)
	start, end = cut[part]
	heading = next((i for i in reversed(range(start)) if lines[i].startswith('# ')), None)
	shown_lines = [i for i in ([] if heading is None else [heading]) + list(range(start, end)) if lines[i]]
	number = {i: n for n, i in enumerate(shown_lines, 1)}
	# Rows can start with the same words, so a button names the exact line it belongs to.
	# A tab stands before what it opens, so its panel says more than the line after it.
	near = [{**item, 'line': None if item['kind'] == 'tab' else number.get(at)} for at, item in near if start <= at < max(end, 1)]
	found = [*always, *near]
	if form:
		# Its questions are answered in the order of the page.
		found.sort(key=lambda item: item['index'])
	shown = found[:MAX_CONTROLS]
	notices = [clean(text, LINE_CHARS) for text in notices]
	if len(found) > len(shown):
		notices.append(f'이 부분의 버튼 {len(found)}개 중 {len(shown)}개만 표시했어요.')

	controls = []
	for item in shown:
		view = {
			'kind': item['kind'],
			'label': clean(item['label'], QUESTION_CHARS if form and item['kind'] in ('choice', 'field') else LABEL_CHARS),
			'usable': usable(item, here, limited, () if inner else REPORTS[key].windows, public),
		}
		if item.get('row'):
			view['row'] = clean(item['row'], LABEL_CHARS)
		if item.get('line'):
			view['line'] = item['line']
		if item['kind'] == 'tab':
			view['active'] = item['active']
		if item['kind'] == 'choice':
			view['options'] = [clean(option, LABEL_CHARS) for option in item['options'][:MAX_OPTIONS]]
			view['selected'] = item['selected']
		if item['kind'] == 'field' and item.get('value'):
			view['value'] = clean(item['value'], MAX_ANSWER)
		if form:
			view |= {name: item[name] for name in ('type', 'size', 'blank') if name in item}
		controls.append(view)
	added = {
		MORE: part + 1 < len(cut) and READ_ON,
		FIND: long and FIND_HERE,
		WHOLE: bool(hits) and SEE_ALL,
		BACK: nested and GO_BACK,
	}
	for kind, label in added.items():
		if label:
			shown.append({'kind': kind})
			controls.append({'kind': kind, 'label': label, 'usable': True})
	view = {
		'page': key,
		'inner': inner,
		'entry': entry,
		'turn': turn,
		'lines': [lines[i] for i in shown_lines],
		'born': [came[i] for i in shown_lines],
		'controls': controls,
		'part': [part + 1, len(cut)],
		'sought': sought if hits else '',
		'notices': notices[:MAX_NOTICES],
	}
	return view, shown


def _text(value, size) -> bool:
	return isinstance(value, str) and len(value) <= size and value.isprintable()


def _checked_control(item, report, limited, form, public, count) -> dict | None:
	if not isinstance(item, dict) or item.get('kind') not in KINDS or type(item.get('usable')) is not bool:
		return None
	extra = {
		'tab': {'active'},
		'choice': {'options', 'selected'} | ({'blank'} & item.keys()),
		'field': {'value', 'type', 'size'} & item.keys(),
	}.get(item['kind'], set())
	if not form and {'type', 'size', 'blank'} & item.keys():
		return None
	if item.keys() != {'kind', 'label', 'usable'} | extra | ({'row', 'line'} & item.keys()):
		return None
	if 'line' in item and not (type(item['line']) is int and 1 <= item['line'] <= count):
		return None
	size = QUESTION_CHARS if form and item['kind'] in ('choice', 'field') else LABEL_CHARS
	if not _text(item['label'], size) or not _text(item.get('row', ''), LABEL_CHARS):
		return None
	if item['usable'] and item['kind'] in ('button', 'choice', 'field') and limited:
		return None
	if item['usable'] and item['kind'] == 'file' and not public:
		return None

	def hidden(text, size=LABEL_CHARS):
		return fit(without_accounts(text, report), size, public)

	safe = {name: hidden(item[name], size) for name in ('label', 'row') if name in item}
	# A page with named tabs shows those and what folds open inside them.
	if item['kind'] == 'tab' and (
		type(item['active']) is not bool or (report.tabs and not {item['label'], item.get('row')} & set(report.tabs))
	):
		return None
	if 'value' in item and not (isinstance(item['value'], str) and re.fullmatch(r'(?:19|20)\d\d', item['value'])):
		# On a form it can also be what the assistant typed there itself.
		if not form or not _text(item['value'], MAX_ANSWER):
			return None
		safe['value'] = fit(item['value'], MAX_ANSWER, public)
	if item['kind'] == 'choice':
		options = item['options']
		if not isinstance(options, list) or len(options) > MAX_OPTIONS or not all(_text(name, LABEL_CHARS) for name in options):
			return None
		if type(item['selected']) is not int or not -1 <= item['selected'] < MAX_OPTIONS * 10:
			return None
		if 'blank' in item and not (type(item['blank']) is int and 0 <= item['blank'] < len(options)):
			return None
		safe['options'] = [hidden(name) for name in options]
	if item.get('type', TYPES[0]) not in TYPES or not (type(item.get('size', 1)) is int and item.get('size', 1) > 0):
		return None
	return {**item, **safe}


def checked_view(view, key: str, filling: bool = False) -> dict | None:
	"""Check a page again on the trusted side. The browser process is not taken at its word.

	A shape or permission that cannot occur is refused. Text is masked once more, never trusted.
	"""
	names = {'page', 'inner', 'entry', 'turn', 'lines', 'born', 'controls', 'part', 'sought', 'notices'}
	if not isinstance(view, dict) or view.keys() != names or type(view['inner']) is not bool:
		return None
	if type(view['entry']) is not int or type(view['turn']) is not int or not 0 <= view['entry'] <= view['turn'] < 10**6:
		return None
	page = view['page']
	if not isinstance(page, str) or page not in REPORTS or not (page == key or REPORTS[page].public):
		return None
	report, lines, controls, part, notices = REPORTS[page], view['lines'], view['controls'], view['part'], view['notices']
	if not all(isinstance(value, list) for value in (lines, controls, part, notices, view['born'])):
		return None
	if len(view['born']) != len(lines) or not all(
		type(n) is int and (n == -1 or view['entry'] <= n <= view['turn']) for n in view['born']
	):
		return None
	if (
		len(lines) > PART_LINES + 1
		or len(controls) > MAX_CONTROLS + len(ADDED)
		or not _text(view['sought'], MAX_TYPED)
		or len(notices) > MAX_NOTICES
		or not all(_text(line, LINE_CHARS + LABEL_CHARS) for line in (*lines, *notices))
		or sum(map(len, lines)) > REPLY_CHARS
		or len(part) != 2
		or not all(type(n) is int for n in part)
		or not 1 <= part[0] <= part[1]
	):
		return None
	public = report.public and not view['inner']
	limited, form = restricted(report, view['inner'], filling), as_form(report, filling)
	found = [_checked_control(item, report, limited, form, public, len(lines)) for item in controls]
	if None in found:
		return None
	lines, notices = ([without_accounts(text, report) for text in texts] for texts in (lines, notices))
	lines = without_contacts(mask_lines(lines, public), report, view['inner'])
	return {**view, 'lines': lines, 'controls': found, 'notices': [mask(text, public) for text in notices]}
