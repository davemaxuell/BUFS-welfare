"""Every style takes its colours, text sizes, corners, shadows and times by name from app/frontend/styles/tokens.css.

So all screens look alike in both themes, and a value changes in one place. docs/architecture/frontend.md explains the names.
"""

import re
from pathlib import Path

from tests.architecture import project
from tests.architecture.project import tree

VALUES = 'app/frontend/styles/tokens.css'
PLACES = ('app/frontend', 'components', 'scripts/research_inspector/static', 'app/core/browser/display')
BUILT = {'app/frontend/components/sign_in/permission-grant.css'}  # made from components/permission-grant.css
# Where a value of its own is right: in a rule whose selector holds one of these words, or under such a name.
OWN = {
	'colour': {
		'.campus': 'a drawing has its own paint',
		'.google': 'Google prescribes how its button looks',
		'--tone-': 'the inspector tells four outcomes apart, and their colours were measured as a set',
	},
	'time': {
		'#welcome': 'the conversation that opens the tour has a pace of its own',
		'.campus': 'the drawing stirs for two seconds and rests',
	},
}
WIDTHS = {480, 768, 1280, 1440}  # where SEED's sizes of a screen begin. One less ends the size before.
COLOUR = re.compile(
	r'#[\da-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(|(?<![\w-])(?:black|white|gr[ae]y|red|gold)(?![\w-])', re.I
)
TIME = re.compile(r'(?<![\w.-])(?:\d*\.)?\d*[1-9]\d*m?s\b')
CORNER = re.compile(r'(?:(?:var\(--(?:r\d+|full|[\w-]*corner)\)|0|50%|inherit)[\s/]*)+')
TEXT = re.compile(r'inherit|.*var\(--text-[\w-]+\).*')
SIZE = re.compile(r'inherit|(?:\d*\.)?\d+(?:em|%)')
NAME = re.compile(r'var\((--[\w-]+)')
MADE = re.compile(r'(--[\w-]+)\s*:')


def rules(text: str):
	"""The selector and the declarations of each rule. Around a rule stands the @media that it belongs to, which is no rule."""
	for selector, body in re.findall(r'([^{}]*)\{([^{}]*)\}', re.sub(r'/\*.*?\*/', '', text, flags=re.S)):
		declared = re.findall(r'([\w-]+)\s*:\s*((?:[^;()]|\((?:[^()]|\([^()]*\))*\))+)', body)
		yield ' '.join(selector.split(';')[-1].split()), declared


def problem(name: str, value: str) -> str:
	"""Which kind of value is written out here although it has a name, or nothing."""
	value = value.replace('!important', '').strip()
	if COLOUR.search(value) and 'mask' not in name:  # a mask only says where something shows
		return 'colour'
	if TIME.search(value):
		return 'time'
	if name.startswith('border') and name.endswith('radius') and not CORNER.fullmatch(value):
		return 'corner'
	if (name == 'font' and not TEXT.fullmatch(value)) or (name == 'font-size' and not SIZE.fullmatch(value)):
		return 'text size'
	if name == 'box-shadow' and any(blurred(shadow) for shadow in re.split(r',(?![^(]*\))', value)):
		return 'shadow'
	return ''


def blurred(shadow: str) -> bool:
	"""A shadow without a blur is a line, and a line may stand anywhere."""
	lengths = re.findall(r'(?<![\w-])-?(?:\d*\.)?\d+(?:px|em|rem)?(?![\w-])', re.sub(r'\w+\([^()]*\)', '', shadow))
	return len(lengths) > 2 and float(re.sub(r'[a-z]', '', lengths[2])) > 0


def named(part: str) -> bool:
	"""Whether a part of a selector says a class, an id, an attribute or a tag."""
	return bool(re.search(r'[.#\[]|(?<![\w:-])[a-z]', part))


def nameless(selector: str) -> bool:
	"""Whether a rule is for "every other part" behind a :has(), as in `.menu:has([open]) > :not(.box)`.

	The browser works such parts out again each time the :has() may have changed. It looks for them by their name. Without one it
	takes everything, up to the whole page.
	"""
	plain = re.sub(r'\[[^\]]*\]', '[]', selector)
	while bracket := re.search(r':([\w-]+)\(([^()]*)\)', plain):
		kind, inside = bracket.groups()
		choices = inside.split(',') if kind in ('is', 'where') else ['']
		asks = ':has' if kind == 'has' or ':has' in inside else ''
		plain = plain.replace(bracket[0], min(choices, key=named).strip() + asks, 1)
	return any(':has' in ' '.join(parts[:-1]) and not named(parts[-1]) for parts in map(str.split, plain.split(',')))


def style_problems(folder: Path) -> tuple[list[str], set[tuple[str, str]]]:
	"""What is wrong, and the exceptions that no rule needs."""
	sheets = {
		p.relative_to(folder).as_posix(): p.read_text(encoding='utf-8')
		for place in PLACES
		for p in project.files(folder / place, '*.css')
	}
	# A small page can hold its rules itself.
	for page in (p for place in PLACES for p in project.files(folder / place, '*.html')):
		if own := ''.join(re.findall(r'<style>(.*?)</style>', page.read_text(encoding='utf-8'), re.S)):
			sheets[page.relative_to(folder).as_posix()] = own
	scripts = ''.join(
		p.read_text(encoding='utf-8')
		for place in PLACES
		for p in project.files(folder / place, '*.js') + project.files(folder / place, '*.ts*')
	)
	known = {name for text in sheets.values() for name in MADE.findall(text)} | set(
		re.findall(r"""['"](--[\w-]+)['"]""", scripts)
	)
	problems, needed = [], set()
	for sheet, text in sheets.items():
		if sheet in BUILT or sheet == VALUES:
			continue
		for selector, declared in rules(text):
			if nameless(selector):
				problems.append(f'{sheet} makes the browser work out the whole page again: {selector}. Name what it is for.')
			for name, value in declared:
				kind = problem(name, value)
				excuses = {(kind, word) for word in OWN.get(kind, ()) if word in f'{selector} {name}'}
				needed |= excuses
				if kind and not excuses:
					problems.append(
						f'{sheet} writes out a {kind}: {selector} {{ {name}: {value.strip()} }}. Use a name of {VALUES}.'
					)
		problems += [f'{sheet} uses {name}, and nobody gives it a value.' for name in sorted(set(NAME.findall(text)) - known)]
		for query in re.findall(r'@media([^{]*)\{', text):
			for side, width in re.findall(r'(min|max)-width:\s*([\d.]+)px', query):
				if float(width) + (side == 'max') not in WIDTHS:
					problems.append(f'{sheet} changes at {side}-width {width}px. Screens change at {sorted(WIDTHS)} only.')
	return problems, {(kind, word) for kind in OWN for word in OWN[kind]} - needed


def test_every_style_sheet_takes_its_values_by_name():
	problems, unused = style_problems(project.ROOT)
	assert not problems, '\n' + '\n'.join(problems)
	assert not unused, f'No rule needs these exceptions any more: {unused}'


def test_a_rule_behind_has_names_what_it_is_for():
	slow = [
		'.menu:has([open]) > *',
		'.menu:has(> details[open]) > main > :not(.box)',
		'.menu:not(:has(.a)) > ::before',
		'.a, .menu:has(.b) :is(.c, :first-child)',
	]
	assert [one for one in slow if not nameless(one)] == []
	quick = [
		'.menu:has([open]) > :is(.a, #b, nav)',
		'.menu:has(:is(.a, .b) > *)::before',
		'.menu:not(:has(.a)) .b:not(:has(.c, .d))',
		'.menu:has([aria-label="a > b"]) [data-c="d e"]:first-child',
		'.menu > *',
	]
	assert [one for one in quick if nameless(one)] == []


def test_a_value_that_is_written_out_is_named(tmp_path):
	sheet = """
		/* #fff in a comment is no colour */
		.a { color: #1a1c20; background: var(--bg); mask-image: linear-gradient(black, transparent); }
		.b { font: 700 17px/1.2 sans-serif; border-radius: 7px; transition: opacity 0.3s; }
		@media (max-width: 767px) { .c { box-shadow: inset 0 -1px var(--bg); font-size: 0.9em; border-radius: var(--r2) 0; } }
		@media (max-width: 800px) { .d { box-shadow: 0 2px 9px var(--bg); color: var(--gone); } }
	"""
	page = '<p style="top: 1px">red</p><style>.e { border-radius: 9px; }</style>'
	folder = tree(
		tmp_path,
		{
			VALUES: ':root { --bg: #fff; --r2: 8px; }',
			'app/frontend/features/a.css': sheet,
			'app/core/browser/display/index.html': page,
		},
	)
	problems, _ = style_problems(folder)
	assert [re.split(r'\. (?:Use|Screens) ', line)[0].removeprefix('app/frontend/features/a.css ') for line in problems] == [
		'writes out a colour: .a { color: #1a1c20 }',
		'writes out a text size: .b { font: 700 17px/1.2 sans-serif }',
		'writes out a corner: .b { border-radius: 7px }',
		'writes out a time: .b { transition: opacity 0.3s }',
		'writes out a shadow: .d { box-shadow: 0 2px 9px var(--bg) }',
		'uses --gone, and nobody gives it a value.',
		'changes at max-width 800px',
		'app/core/browser/display/index.html writes out a corner: .e { border-radius: 9px }',
	]
