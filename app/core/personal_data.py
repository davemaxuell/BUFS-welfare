"""Finds personal data in a line of text. The server and the portal container hide the same things."""

import re

LINE_CHARS = 500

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


def split(line: str) -> list[str]:
	"""Break an overlong paragraph between words so that each piece can be cited."""
	pieces = []
	while len(line) > LINE_CHARS:
		cut = line.rfind(' ', LINE_CHARS // 2, LINE_CHARS)
		cut = cut if cut > 0 else LINE_CHARS
		pieces.append(line[:cut].strip())
		line = line[cut:].strip()
	return [*pieces, line] if line else pieces
